"""Integrated diagnostic orchestration.

Sequences the existing diagnostic engines against one repair Case so they
operate on a shared :class:`~eda.engine_registry.CaseContext` instead of as
isolated utilities. This realizes the workflow from the integration spec:

  identify device/symptoms -> power sequence -> enter measurements ->
  measurement validation -> hypotheses -> topology/datasheet context ->
  next best test -> perform test -> update context -> re-run as needed ->
  repair -> verify -> close.

Properties:

* Every engine call goes through :func:`eda.engine_registry.run_case`, which
  validates inputs, records the execution (``engine_executions``), validates
  the output envelope, and never raises. One failed engine returns a
  structured error and the sequence continues; it never corrupts the case.
* Measurement provenance is preserved (actual/calculated/datasheet-ref/
  estimated/hypothesis) and engine outputs reference the measurements and
  evidence that produced them.
* The deterministic rule engine (:mod:`eda.reasoning`) is always run as a
  cross-check alongside the engine sequence.
* No engine is replaced with a mock; this layer only orchestrates the
  existing implementations.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from . import case_management as CM
from . import engine_registry as ER
from . import measurements as M
from . import reasoning
from . import sessions
from .schemas import EngineResult


@dataclass
class StepResult:
    engine: str
    method: str
    ok: bool
    error: str
    value_summary: str
    provenance: str

    @classmethod
    def from_result(cls, r: EngineResult) -> "StepResult":
        return cls(
            engine=r.engine, method=r.method, ok=r.ok,
            error=(r.error.message if r.error else ""),
            value_summary=_summarize(r.value),
            provenance=r.provenance or "",
        )


def _summarize(v: Any, limit: int = 160) -> str:
    if v is None:
        return ""
    s = str(v)
    return s if len(s) <= limit else s[:limit] + "…"


@dataclass
class DiagnosticSummary:
    case_id: int
    steps: List[StepResult] = field(default_factory=list)
    hypotheses: List[Dict[str, Any]] = field(default_factory=list)
    next_test: Optional[Dict[str, Any]] = None
    rule_engine_text: str = ""
    references: List[Dict[str, Any]] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "case_id": self.case_id,
            "steps": [s.__dict__ for s in self.steps],
            "hypotheses": self.hypotheses,
            "next_test": self.next_test,
            "rule_engine_text": self.rule_engine_text,
            "references": self.references,
            "notes": self.notes,
        }

    @property
    def failed_engines(self) -> List[str]:
        return [s.engine for s in self.steps if not s.ok]


# ---------------------------------------------------------------------------
# Sequence
# ---------------------------------------------------------------------------

def _has_voltage(ctx: ER.CaseContext) -> bool:
    return any(m.unit in ("V", "mV") for m in ctx.measurements)


def _has_resistance(ctx: ER.CaseContext) -> bool:
    return any(m.unit in ("Ω", "kΩ", "ohm") for m in ctx.measurements)


def _part_numbers(ctx: ER.CaseContext) -> List[str]:
    """Extract candidate part numbers from the device components."""
    out = []
    device = getattr(ctx, "device", None)
    if device is not None:
        for comp in getattr(device, "components", []) or []:
            pn = (comp.get("part_number") or "").strip()
            if pn:
                out.append(pn)
    return out


def run_diagnostic_sequence(case_id: int) -> DiagnosticSummary:
    """Run the integrated engine sequence against a case.

    The sequence is tolerant: each engine is run independently; a failure
    is recorded as a step error and the next engine still runs. The case
    status is not silently advanced to a terminal state by engines.
    """
    case = CM.get_case(case_id)
    if case is None:
        return DiagnosticSummary(case_id=case_id, notes=["Case not found"])
    ctx = ER.CaseContext.for_case(case_id)
    ctx.device = case.device

    summary = DiagnosticSummary(case_id=case_id)
    # 1) Deterministic rule engine cross-check (always runs).
    try:
        summary.rule_engine_text = reasoning.analyze(
            case_id, ctx.symptoms, ctx.measurements).to_text()
    except Exception as e:
        summary.notes.append(f"Rule engine unavailable: {e}")

    # 2) Power-sequence analysis (only meaningful with voltage readings).
    if _has_voltage(ctx):
        r = ER.run_case("power_sequence", "analyze", ctx)
        summary.steps.append(StepResult.from_result(r))
    else:
        summary.notes.append("Power-sequence skipped: no voltage measurements yet.")

    # 3) Measurement validation review.
    r = ER.run_case("measurement_validation", "session_review", ctx)
    summary.steps.append(StepResult.from_result(r))

    # 4) Topology checks (only meaningful with resistance readings).
    if _has_resistance(ctx):
        for m in ("find_shorts", "find_opens"):
            r = ER.run_case("topology", m, ctx)
            summary.steps.append(StepResult.from_result(r))

    # 5) Datasheet lookups for any identified part numbers.
    for pn in _part_numbers(ctx):
        r = ER.run_case("datasheet", "lookup",
                        ctx, {"part_number": pn})
        summary.steps.append(StepResult.from_result(r))

    # 6) Hypotheses.
    r = ER.run_case("hypotheses", "analyze", ctx)
    summary.steps.append(StepResult.from_result(r))
    if r.ok and isinstance(r.value, dict):
        summary.hypotheses = r.value.get("hypotheses") or []
    elif r.ok and hasattr(r.value, "hypotheses"):
        summary.hypotheses = [getattr(h, "__dict__", h) for h in r.value.hypotheses]

    # 7) Next best test.
    r = ER.run_case("next_best_test", "recommend", ctx)
    summary.steps.append(StepResult.from_result(r))
    if r.ok and r.value is not None:
        v = r.value
        if hasattr(v, "to_dict"):
            v = v.to_dict()
        summary.next_test = v if isinstance(v, dict) else {"value": _summarize(v, 300)}

    # 8) Supporting references (linked study/knowledge material).
    try:
        from . import case_references as CR
        summary.references = CR.list_for_case(case_id)
    except Exception:
        pass

    return summary


def recommended_next_step(case_id: int) -> Dict[str, Any]:
    """Return the recommended next test plus the evidence/engines behind it."""
    summ = run_diagnostic_sequence(case_id)
    return {
        "case_id": case_id,
        "next_test": summ.next_test,
        "active_hypotheses": [h for h in summ.hypotheses
                              if (h.get("status") or "").lower()
                              not in ("rejected", "confirmed")],
        "supporting_engines": [s.engine for s in summ.steps if s.ok],
        "failed_engines": summ.failed_engines,
        "references": summ.references,
        "rule_engine_text": summ.rule_engine_text,
    }


def full_history(case_id: int) -> Dict[str, Any]:
    """Return the full, persistent diagnostic history of a case."""
    case = CM.get_case(case_id)
    return {
        "case": (case.__dict__ if case else None),
        "measurements": [m.__dict__ for m in M.list_for(case_id)],
        "engine_executions": ER.execution_history(case_id),
        "timeline": sessions.timeline(case_id),
    }

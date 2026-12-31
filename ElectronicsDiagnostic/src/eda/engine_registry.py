"""Unified Engine Registry, Case Context, and Orchestration Adapter.

This module sits *on top of* the existing Tool Router
(:mod:`eda.engines.base`) and adds the integration layer the original
codebase lacked, without rewriting any working engine:

* :class:`CaseContext` — the diagnostic context handed to engines: the
  active case id, its measurements, symptoms, device, hypotheses and
  references. Host engines that take ``session_id`` keep reading the DB
  by id; the context carries the id (and a ready measurement/symptom
  view) so the orchestrator never has to reconstruct it.
* :class:`EngineDescriptor` — a uniform (engine_id, version, capabilities,
  input_schema, output_schema, status) description derived from the live
  registry, plus pack-engine shims registered as first-class engines.
* Execution history — every engine call against a case is recorded in the
  ``engine_executions`` table (inputs, result, provenance, duration).
* :func:`run_case` — validate inputs, call the engine, validate the
  output envelope, record the execution, and return the
  :class:`~eda.schemas.EngineResult`. One failed engine never corrupts
  the case (engines never raise; failures become structured errors).

The existing ``eda.engines.base.call`` remains the low-level dispatch;
this module wraps it with context, history and output validation.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from . import database
from . import sessions
from . import measurements as M
from .engines import base as E
from .engines.base import Engine, MethodSpec, register
from .schemas import EngineResult, EngineError, ErrorCode


# ---------------------------------------------------------------------------
# Case context
# ---------------------------------------------------------------------------

@dataclass
class CaseContext:
    """The diagnostic context for one case, passed to engines."""
    session_id: int
    symptoms: List[str] = field(default_factory=list)
    measurements: List[M.Measurement] = field(default_factory=list)
    device: Any = None           # case_management.Device
    hypotheses: List[Dict[str, Any]] = field(default_factory=list)
    references: List[Dict[str, Any]] = field(default_factory=list)
    extra: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def for_case(cls, session_id: int) -> "CaseContext":
        sid = int(session_id)
        return cls(
            session_id=sid,
            symptoms=sessions.symptoms(sid),
            measurements=M.list_for(sid),
        )

    def measurement_values(self) -> Dict[str, Any]:
        """Latest {name: (value, unit)} for engines that take raw values."""
        return M.all_named(self.session_id)


# ---------------------------------------------------------------------------
# Execution history
# ---------------------------------------------------------------------------

def record_execution(session_id: int, engine: str, method: str,
                     version: str, inputs: Dict[str, Any],
                     result: EngineResult, duration_ms: int) -> int:
    """Persist one engine execution to the engine_executions table."""
    value_summary = ""
    if result.value is not None:
        try:
            value_summary = json.dumps(result.value, ensure_ascii=False, default=str)[:500]
        except (TypeError, ValueError):
            value_summary = str(result.value)[:500]
    err = result.error
    cur = database.execute(
        """INSERT INTO engine_executions(
            session_id, engine, method, version, inputs_json, ok,
            error_code, error_msg, value_summary, provenance,
            executed_at, duration_ms)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (session_id, engine, method or "", version or "",
         json.dumps(inputs, ensure_ascii=False, default=str)[:2000],
         1 if result.ok else 0,
         err.code.value if err else None,
         err.message if err else None,
         value_summary, result.provenance or "",
         database.now_iso(), int(duration_ms)),
    )
    return int(cur.lastrowid)


def execution_history(session_id: int, limit: int = 100) -> List[Dict[str, Any]]:
    return database.query_all(
        """SELECT engine, method, version, ok, error_code, error_msg,
                  value_summary, provenance, executed_at, duration_ms
           FROM engine_executions WHERE session_id=?
           ORDER BY id DESC LIMIT ?""",
        (session_id, limit),
    )


# ---------------------------------------------------------------------------
# Output validation (lightweight, non-breaking)
# ---------------------------------------------------------------------------

def _validate_output(result: Any) -> Optional[EngineError]:
    """Best-effort output envelope check. Returns an error if the engine
    returned something that is not a valid EngineResult."""
    if not isinstance(result, EngineResult):
        return EngineError(ErrorCode.INTERNAL,
                           f"engine returned {type(result).__name__}, not EngineResult")
    if result.error is not None and not isinstance(result.error, EngineError):
        return EngineError(ErrorCode.INTERNAL,
                           "engine result.error is not an EngineError")
    if not isinstance(result.metadata, dict):
        return EngineError(ErrorCode.INTERNAL,
                           "engine result.metadata is not a dict")
    return None


# ---------------------------------------------------------------------------
# Case-aware engine call
# ---------------------------------------------------------------------------

def run_case(engine_name: str, method: str, ctx: CaseContext,
             inputs: Optional[Dict[str, Any]] = None) -> EngineResult:
    """Run one engine method against a case context.

    ``inputs`` are merged on top of context-derived defaults (``session_id``
    is always supplied for DB-coupled engines). The call is recorded in
    ``engine_executions``. Failures become structured ``EngineResult``
    errors; they never raise and never corrupt the case.
    """
    merged: Dict[str, Any] = {"session_id": ctx.session_id}
    if inputs:
        merged.update(inputs)
    t0 = time.time()
    result = E.call(engine_name, method, merged)
    duration = int((time.time() - t0) * 1000)
    # Output validation (non-breaking: if it fails, wrap into an error).
    verr = _validate_output(result)
    if verr is not None and result.ok:
        result = EngineResult(
            engine=engine_name, method=method, inputs=merged, error=verr,
        )
    version = ""
    try:
        version = getattr(E.get(engine_name), "version", "")
    except Exception:
        pass
    try:
        record_execution(ctx.session_id, engine_name, method, version,
                         merged, result, duration)
    except Exception:
        # History must never break a diagnosis.
        pass
    return result


# ---------------------------------------------------------------------------
# Engine descriptors (uniform catalog)
# ---------------------------------------------------------------------------

@dataclass
class EngineDescriptor:
    engine_id: str
    version: str
    summary: str
    capabilities: List[str]               # method names
    input_schema: Dict[str, Dict[str, Any]]  # method -> {arg: (type, required)}
    output: Dict[str, str]                # method -> output description
    status: str                           # "available" | "unavailable"
    dependencies: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "engine_id": self.engine_id, "version": self.version,
            "summary": self.summary, "capabilities": self.capabilities,
            "input_schema": self.input_schema, "output": self.output,
            "status": self.status, "dependencies": self.dependencies,
        }


def _engine_status(name: str) -> str:
    try:
        E.get(name)
        return "available"
    except Exception:
        return "unavailable"


def descriptors() -> List[EngineDescriptor]:
    """Build uniform descriptors for every registered engine."""
    out: List[EngineDescriptor] = []
    for name in E.available():
        try:
            eng = E.get(name)
        except Exception:
            out.append(EngineDescriptor(
                engine_id=name, version="", summary="",
                capabilities=[], input_schema={}, output={},
                status="unavailable"))
            continue
        caps: List[str] = []
        inschema: Dict[str, Dict[str, Any]] = {}
        outdesc: Dict[str, str] = {}
        for m, spec in getattr(eng, "methods", {}).items():
            caps.append(m)
            inschema[m] = {k: {"type": t, "required": r}
                           for k, (t, r) in spec.input_schema.items()}
            outdesc[m] = spec.output
        out.append(EngineDescriptor(
            engine_id=name, version=getattr(eng, "version", ""),
            summary=getattr(eng, "summary", ""),
            capabilities=caps, input_schema=inschema, output=outdesc,
            status="available",
            dependencies=[d for d in _dependencies(name)]))
    return out


def _dependencies(name: str) -> List[str]:
    """Heuristic dependency list per engine (for display only)."""
    table = {
        "measurement_validation": ["measurements"],
        "power_sequence": ["measurements", "sessions"],
        "hypotheses": ["measurements", "sessions", "reasoning", "knowledge_base"],
        "next_best_test": ["hypotheses", "measurements", "sessions", "safety"],
        "topology": ["database"],
        "datasheet": ["documents", "retrieval", "database"],
        "expansion_pack": ["ExpansionPack adapter"],
    }
    return table.get(name, [])


# ---------------------------------------------------------------------------
# Pack-engine shims — register the Expansion Pack engines as first-class
# tools so they appear in the host registry/catalog alongside the host
# engines. Each shim tunnels through the existing expansion_pack bridge;
# no pack engine logic is duplicated.
# ---------------------------------------------------------------------------

_PACK_ENGINES = {
    "motherboard": "Motherboard power-rail / power-on-sequence diagnosis",
    "power_supply": "ATX/charger PSU topology diagnosis",
    "circuit": "Circuit-analysis & netlist tracing",
    "identify": "Component identification",
    "replacement": "Replacement-part evaluation",
    "measurement": "Measurement-intelligence review",
    "repair_case": "Failure-pattern / prior-repair-case search",
    "knowledge": "Pack knowledge retrieval",
    "netlist": "Netlist structure & power-path trace",
}


class PackEngineShim(Engine):
    """A host engine that delegates to one Expansion Pack engine via the
    existing ``expansion_pack.dispatch`` bridge.

    Subclasses set ``pack_name``/``summary`` as class attributes and are
    registered with :func:`eda.engines.base.register`; the base Tool Router
    instantiates them with no arguments, so ``__init__`` must be no-arg.
    """

    pack_name: str = ""
    summary: str = ""
    name: str = ""
    version: str = "1.5.1"           # bridge version
    provenance: str = "expansion_pack bridge"
    methods: Dict[str, MethodSpec] = {}

    def __init__(self):
        self.name = self.pack_name
        self.provenance = f"expansion_pack bridge -> {self.pack_name}"
        self.methods = {
            "diagnose": MethodSpec(
                name="diagnose",
                summary=self.summary,
                input_schema={
                    "session_id": ("number", False),
                    "payload": ("dict", False),
                    "platform": ("string", False),
                },
                output="AdapterResponse / EngineConclusion from the pack",
            ),
        }

    def run(self, method: str, inputs: Dict[str, Any]) -> EngineResult:
        if method != "diagnose":
            return self._err(method, ErrorCode.NOT_APPLICABLE,
                             f"Pack engine '{self.pack_name}' only supports 'diagnose'")
        payload = inputs.get("payload") or {}
        bridge_inputs: Dict[str, Any] = {
            "engine_name": self.pack_name,
            "payload_json": json.dumps(payload, ensure_ascii=False),
        }
        if inputs.get("session_id") is not None:
            bridge_inputs["session_id"] = int(inputs["session_id"])
        if inputs.get("platform"):
            bridge_inputs["platform"] = str(inputs["platform"])
        return E.call("expansion_pack", "dispatch", bridge_inputs)


def _make_shim_class(pack_name: str, summary: str):
    """Build a no-arg subclass of PackEngineShim for one pack engine."""
    cls = type(f"PackShim_{pack_name}", (PackEngineShim,),
               {"pack_name": pack_name, "summary": summary})
    return cls


# Build the shim classes and attach them to this module so the lazy import
# in engines.base.get("eda.engine_registry", "<ClassName>") can find them.
import sys as _sys
_SHIM_CLASSES = {}
for _name, _summary in _PACK_ENGINES.items():
    _cls = _make_shim_class(_name, _summary)
    _SHIM_CLASSES[_name] = _cls
    setattr(_sys.modules[__name__], _cls.__name__, _cls)


def register_pack_shims() -> None:
    """Register the Expansion Pack engines as first-class host engines.

    Idempotent. Opt-in: the host registry is unchanged until this is called
    (by the integration layer / TUI), so existing tests and the LLM tool
    catalog are unaffected unless integration is explicitly used.
    """
    for name, cls in _SHIM_CLASSES.items():
        if name not in E._REGISTRY:
            register(name, "eda.engine_registry", cls.__name__)

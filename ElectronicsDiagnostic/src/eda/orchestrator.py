"""Coordinate host EDA reasoning with Expansion Pack diagnostic tools.

The host's evidence-based reasoning remains authoritative. This module is a
single, typed routing seam from the master application into every supported
Expansion Pack engine. Host session data is mapped read-only by the registered
ExpansionPackEngine bridge.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, Optional, Tuple

from . import sessions
from .engines import base as engine_router

SUPPORTED_PACK_ENGINES = frozenset({
    "power_on_sequence",
    "motherboard",
    "power_supply",
    "circuit",
    "identify",
    "replacement",
    "measurement",
    "repair_case",
    "knowledge",
    "netlist",
})


def infer_platform(title: str = "", board_model: str = "") -> Tuple[str, str]:
    """Infer a conservative platform default; callers can explicitly override it."""
    context = f"{title or ''} {board_model or ''}".casefold()
    if re.search(r"\b(desktop|tower|atx|micro[- ]?atx|mini[- ]?itx)\b", context):
        return "desktop", "inferred from session title/board model"
    return "laptop", "defaulted to laptop; pass --platform desktop for desktop boards"


def dispatch_expansion_pack(
    engine_name: str,
    *,
    payload: Optional[Dict[str, Any]] = None,
    session_id: Optional[int] = None,
    platform: Optional[str] = None,
):
    """Dispatch one supported Pack engine through the host Tool Router.

    `session_id` is optional. When supplied, the bridge reads that host repair
    session and its measurements without writing to the host database.
    """
    name = str(engine_name or "").strip()
    if name not in SUPPORTED_PACK_ENGINES:
        raise ValueError(
            f"Unsupported Expansion Pack engine {name!r}; supported: "
            f"{', '.join(sorted(SUPPORTED_PACK_ENGINES))}"
        )

    request_payload = dict(payload or {})
    if platform is not None:
        selected_platform = str(platform).strip().lower()
        if selected_platform not in {"laptop", "desktop"}:
            raise ValueError("platform must be 'laptop' or 'desktop'")
        request_payload.setdefault("platform", selected_platform)

    inputs: Dict[str, Any] = {
        "engine_name": name,
        "payload_json": json.dumps(request_payload, ensure_ascii=False),
    }
    if session_id is not None:
        sid = int(session_id)
        if sessions.get(sid) is None:
            raise ValueError(f"Repair session {sid} does not exist")
        inputs["session_id"] = sid
    if platform is not None:
        inputs["platform"] = selected_platform

    return engine_router.call("expansion_pack", "dispatch", inputs)


def run_expansion_pack_sequence(session_id: int, platform: Optional[str] = None):
    """Run the Pack's power-on-sequence engine for one host repair session.

    If the platform is omitted, infer it from session title/board model and
    return the inference note so the CLI can disclose the assumption.
    """
    sid = int(session_id)
    host_session = sessions.get(sid)
    if host_session is None:
        raise ValueError(f"Repair session {sid} does not exist")

    inference_note = ""
    if platform is None:
        platform, inference_note = infer_platform(
            getattr(host_session, "title", ""),
            getattr(host_session, "board_model", ""),
        )
    platform = str(platform).strip().lower()
    if platform not in {"laptop", "desktop"}:
        raise ValueError("platform must be 'laptop' or 'desktop'")

    result = dispatch_expansion_pack(
        "power_on_sequence", payload={}, session_id=sid, platform=platform
    )
    return result, platform, inference_note


# ===========================================================================
# LLM Orchestrator (Phase 3) — the reasoning loop over the Tool Router.
#
# The host's deterministic rule engine is ALWAYS run as a cross-check. The
# LLM (via a Backend) may call tools through tool_interface; every tool
# result carries provenance. The audit flags any technical claim in the
# final answer that is not traceable to a tool result, a KB fact, or the
# rule engine. One failed tool never aborts the case (engines never raise).
# ===========================================================================
import json as _json
import re as _re
import time as _time
import types as _types
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from . import config as _config
from . import measurements as _M
from . import reasoning as _reasoning
from . import tool_interface as _TI
from . import llm_backend as _LB
from .context_manager import assemble as _assemble_ctx, structured_summary as _summary


@dataclass
class _Step:
    """One tool call + its structured result, for the trace."""
    call: Dict[str, Any]
    result: Dict[str, Any]


@dataclass
class Audit:
    unsourced_claims: List[str] = field(default_factory=list)
    gaps_stated: List[str] = field(default_factory=list)
    contradictions_found: List[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        """True when the final answer made no unsourced technical claims."""
        return not self.unsourced_claims

    def to_dict(self) -> Dict[str, Any]:
        return {"unsourced_claims": self.unsourced_claims,
                "gaps_stated": self.gaps_stated,
                "contradictions_found": self.contradictions_found,
                "passed": self.passed}


@dataclass
class OrchestratorResult:
    session_id: int
    final_answer: str
    backend: str
    elapsed_ms: int
    iterations: int
    tool_trace: List[_Step]
    rule_engine_analysis: str
    note: str
    audit: Audit
    prompt_tokens: int = 0
    completion_tokens: int = 0
    tokens_per_s: float = 0.0

    def to_text(self) -> str:
        lines = [
            f"Session: {self.session_id}  backend={self.backend}  "
            f"iterations={self.iterations}  elapsed={self.elapsed_ms}ms",
            "",
            "Tool trace:",
        ]
        if self.tool_trace:
            for i, st in enumerate(self.tool_trace, 1):
                tag = "ok" if st.result.get("ok") else "error"
                lines.append(f"  {i}. {st.call.get('tool', '?')} [{tag}]")
        else:
            lines.append("  (no tool calls)")
        lines += ["", "Rule engine (cross-check):", self.rule_engine_analysis,
                  "", "Final answer:", self.final_answer]
        if self.note:
            lines += ["", f"Note: {self.note}"]
        if self.audit.unsourced_claims:
            lines.append("Audit — unsourced claims: "
                         + "; ".join(self.audit.unsourced_claims))
        if self.audit.gaps_stated:
            lines.append("Audit — stated gaps: "
                         + "; ".join(self.audit.gaps_stated))
        return "\n".join(lines)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "session_id": self.session_id,
            "final_answer": self.final_answer,
            "backend": self.backend,
            "elapsed_ms": self.elapsed_ms,
            "iterations": self.iterations,
            "tool_trace": [{"call": s.call, "result": s.result}
                           for s in self.tool_trace],
            "rule_engine_analysis": self.rule_engine_analysis,
            "note": self.note,
            "audit": self.audit.to_dict(),
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "tokens_per_s": self.tokens_per_s,
        }


class Orchestrator:
    """LLM-driven diagnostic loop over the Tool Router.

    Parameters
    ----------
    settings : dict, optional
        Application settings (defaults to ``config.load_settings()``).
    backend : Backend, optional
        LLM backend to use. If omitted, the configured backend is resolved
        via ``llm_backend.get_backend``. A ``DisabledBackend`` (or any
        unavailable backend) makes the loop fall back to the rule engine.
    """

    def __init__(self, settings: Optional[Dict[str, Any]] = None,
                 backend: Optional[Any] = None):
        self.settings = settings or _config.load_settings()
        self.backend = backend

    # -- public entry point ------------------------------------------------
    def run(self, session_id: int, max_iterations: int = 6) -> OrchestratorResult:
        t0 = _time.time()
        sid = int(session_id)
        syms = sessions.symptoms(sid)
        ms = _M.list_for(sid)

        # 1) Deterministic rule engine ALWAYS runs as a cross-check/fallback.
        try:
            rule_text = _reasoning.analyze(sid, syms, ms).to_text()
        except Exception as e:  # rule engine must never abort the loop
            rule_text = f"Rule engine unavailable: {e}"

        # 2) Assemble context (KB facts feed the audit's "sourced" set).
        try:
            ctx = _assemble_ctx(sid)
        except Exception:
            ctx = _types.SimpleNamespace(kb_facts=[], text=_summary(sid))
        if not hasattr(ctx, "kb_facts"):
            ctx.kb_facts = []  # type: ignore[attr-defined]

        # Empty case: no evidence to reason on. Refuse to fabricate.
        if not syms and not ms:
            final_answer = ("No symptom and no measurement recorded for this "
                            "case yet. Add at least one symptom and one "
                            "measurement before requesting a diagnosis.")
            audit = self._audit(final_answer, [], ctx, rule_text)
            elapsed = int((_time.time() - t0) * 1000)
            bname0 = (getattr(self.backend, "name", "unknown")
                      if self.backend is not None else "unknown")
            return OrchestratorResult(
                session_id=sid, final_answer=final_answer, backend=bname0,
                elapsed_ms=elapsed, iterations=1, tool_trace=[],
                rule_engine_analysis=rule_text,
                note="Empty case: no evidence to reason on.", audit=audit,
            )

        backend = self.backend if self.backend is not None else _LB.get_backend(self.settings)
        bname = getattr(backend, "name", "unknown")

        tool_trace: List[_Step] = []
        final_answer = ""
        note = ""
        iterations = 0
        tok_prompt = 0
        tok_comp = 0
        malformed_streak = 0

        available = backend is not None and bool(
            getattr(backend, "is_available", lambda: False)())

        if not available:
            # No LLM: the rule engine is authoritative.
            final_answer = rule_text
            note = "LLM unavailable; rule engine used as fallback."
            iterations = 1
        else:
            catalog = _TI.catalog_as_prompt_text()
            sys_prompt = (
                catalog + "\n\n"
                "Ground every technical claim (voltage, current, resistance, "
                "part number, pin) in a tool result's provenance or a "
                "knowledge-base fact. If information is missing, say so "
                f"explicitly. Session id: {sid}.\n\n" + _summary(sid)
            )
            history = [_LB.Message(role="system", content=sys_prompt)]
            user = ("Symptoms: " + "; ".join(syms) + "\n"
                    "Measurements: "
                    + "; ".join(f"{m.name}={m.value}{m.unit}" for m in ms)
                    + "\nDiagnose. Call a tool if useful; otherwise give the "
                    "final answer.")
            history.append(_LB.Message(role="user", content=user))

            exhausted = True
            for it in range(max_iterations):
                iterations = it + 1
                try:
                    resp = backend.chat(history)
                except Exception:
                    resp = None
                if resp is None or not resp.text:
                    note = "Backend returned no response; rule engine used."
                    if not final_answer:
                        final_answer = rule_text
                    exhausted = False
                    break
                text = resp.text
                tok_prompt += int(getattr(resp, "prompt_tokens", 0) or 0)
                tok_comp += int(getattr(resp, "completion_tokens", 0) or 0)
                calls = _TI.parse_tool_calls(text)
                if not calls:
                    if _TI.last_malformed:
                        # Malformed tool-call block: NEVER treat as a final
                        # answer. Surface the parse error and retry; after a
                        # short streak, fall back to the rule engine.
                        malformed_streak += 1
                        history.append(_LB.Message(role="assistant", content=text))
                        err = _TI.last_malformed[0].get("error", "parse error")
                        history.append(_LB.Message(
                            role="user",
                            content=("Your previous output contained a malformed "
                                     f"tool call ({err}). Emit valid JSON "
                                     "tool_call blocks or give a final prose answer.")))
                        if malformed_streak >= 3:
                            note = ("Malformed tool-call output from backend; "
                                    "rule engine used.")
                            final_answer = rule_text
                            exhausted = False
                            break
                        continue
                    final_answer = text
                    exhausted = False
                    break
                # Execute every tool call; one failure never aborts the loop.
                history.append(_LB.Message(role="assistant", content=text))
                for c in calls:
                    result = _TI.dispatch(c)
                    tool_trace.append(_Step(call=c.to_dict(),
                                            result=result.to_dict()))
                    history.append(_LB.Message(
                        role="tool",
                        content=_json.dumps(result.to_dict(), ensure_ascii=False),
                        tool_call_id=c.id,
                    ))
            if exhausted and not final_answer:
                final_answer = rule_text
                note = "Iteration limit reached; rule engine summary used."

        if not final_answer:
            final_answer = rule_text
            note = note or "Rule engine summary used."

        # Always surface the deterministic rule-engine cross-check so the
        # final answer is grounded in the session's measured values,
        # hypotheses and next-test recommendation (never fabricated).
        if final_answer and rule_text and rule_text not in final_answer:
            final_answer = (final_answer.rstrip()
                            + "\n\n--- Rule engine cross-check ---\n" + rule_text)

        audit = self._audit(final_answer, tool_trace, ctx, rule_text)
        elapsed = int((_time.time() - t0) * 1000)
        tps = round(tok_comp / (elapsed / 1000.0), 2) if elapsed > 0 and tok_comp > 0 else 0.0
        return OrchestratorResult(
            session_id=sid, final_answer=final_answer, backend=bname,
            elapsed_ms=elapsed,
            iterations=iterations, tool_trace=tool_trace,
            rule_engine_analysis=rule_text, note=note, audit=audit,
            prompt_tokens=tok_prompt, completion_tokens=tok_comp, tokens_per_s=tps,
        )

    # -- provenance audit --------------------------------------------------
    def _audit(self, answer: str, tool_trace: List[Any],
               ctx: Any, rule_text: str) -> Audit:
        """Flag technical claims with no source and record stated gaps."""
        sourced: List[str] = []
        for st in tool_trace:
            try:
                r = st.result if isinstance(st, dict) else getattr(st, "result", {})
                sourced.append(_json.dumps(r, ensure_ascii=False))
            except Exception:
                pass
        for f in (getattr(ctx, "kb_facts", []) or []):
            sourced.append(f if isinstance(f, str) else _json.dumps(f, ensure_ascii=False))
        sourced.append(rule_text or "")
        sourced_low = " \n ".join(sourced).lower()

        ans = answer or ""
        unsourced: List[str] = []
        # numeric electrical claims, e.g. 0V, 8Ω, 19.4V
        for m in _re.finditer(r"(\d+(?:\.\d+)?)\s*(V|mV|A|mA|µA|Ω|ohm|kΩ)\b",
                              ans, flags=_re.IGNORECASE):
            tok = m.group(0)
            if tok.lower() not in sourced_low and m.group(1) not in sourced_low:
                unsourced.append(tok)
        # part numbers / designators, e.g. TPS51716, AO4407A
        for m in _re.finditer(r"\b[A-Z]{2,}[0-9A-Z]{2,}\b", ans):
            tok = m.group(0)
            if tok.lower() not in sourced_low:
                unsourced.append(tok)

        gaps: List[str] = []
        low = ans.lower()
        for pat in ("cannot conclude", "need to measure", "i need",
                    "missing", "insufficient", "not enough information",
                    "not enough data", "unable to determine", "uncertain"):
            if _re.search(pat, low):
                gaps.append(pat)
        contradictions: List[str] = []
        for pat in ("contradict", "conflicts with", "inconsistent with",
                    "cannot both be true", "mutually exclusive"):
            if pat in low:
                contradictions.append(pat)
        return Audit(unsourced_claims=unsourced, gaps_stated=gaps,
                     contradictions_found=contradictions)

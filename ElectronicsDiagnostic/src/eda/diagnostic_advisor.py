"""Diagnostic Advisor — turns engine outputs into actionable guidance.

Aggregates ``hypotheses.analyze``, ``next_best_test.recommend``,
``power_sequence.analyze``, ``measurement_validation.session_review`` and the
rule engine into one answer to the technician's real question:

    "What is most likely wrong, and exactly where should I check next?"

Presentation/aggregation only — it never invents values. Every number, expected
value and provenance comes from an engine result or a recorded measurement;
anything not yet measured is labelled as a gap.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List

from . import case_management as CM
from . import engine_registry as ER
from . import reasoning
from . import engine_selector as ES
from . import built_in_knowledge as BK


@dataclass
class HypothesisView:
    rank: int
    description: str
    status: str
    confidence_basis: str
    suggested_test: str
    required_evidence: List[str]
    supporting: List[str]
    contradicting: List[str]


@dataclass
class RailNode:
    node_key: str
    display_name: str
    nominal_voltage: str
    status: str
    state: str
    enable_signal: str
    power_good_signal: str


@dataclass
class DiagnosticAdvice:
    case_id: int
    likely_fault: Dict[str, Any] = field(default_factory=dict)
    check_next: Dict[str, Any] = field(default_factory=dict)
    outcomes: List[Dict[str, str]] = field(default_factory=list)
    hypotheses: List[HypothesisView] = field(default_factory=list)
    power_rails: List[RailNode] = field(default_factory=list)
    validation: Dict[str, Any] = field(default_factory=dict)
    rule_summary: str = ""
    failed_engines: List[str] = field(default_factory=list)
    measurements_count: int = 0
    symptoms: List[str] = field(default_factory=list)
    fault_category: str = "unknown"
    selected_engines: List[Dict[str, str]] = field(default_factory=list)
    decision_tree: List[Dict[str, str]] = field(default_factory=list)
    fault_tree: Dict[str, Any] = field(default_factory=dict)
    fault_tree_top: Dict[str, Any] = field(default_factory=dict)
    timestamp: str = ""
    note: str = ""

    @property
    def has_evidence(self) -> bool:
        return self.measurements_count > 0 or bool(self.symptoms)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "case_id": self.case_id, "likely_fault": self.likely_fault,
            "check_next": self.check_next, "outcomes": self.outcomes,
            "hypotheses": [h.__dict__ for h in self.hypotheses],
            "power_rails": [r.__dict__ for r in self.power_rails],
            "validation": self.validation, "rule_summary": self.rule_summary,
            "failed_engines": self.failed_engines,
            "measurements_count": self.measurements_count,
            "symptoms": self.symptoms, "fault_category": self.fault_category,
            "selected_engines": self.selected_engines,
            "decision_tree": self.decision_tree,
            "fault_tree": self.fault_tree, "fault_tree_top": self.fault_tree_top,
            "timestamp": self.timestamp, "note": self.note,
        }


def _as_dict(v: Any) -> Dict[str, Any]:
    if isinstance(v, dict):
        return v
    if hasattr(v, "to_dict"):
        try:
            d = v.to_dict()
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    if hasattr(v, "__dict__"):
        return dict(vars(v))
    return {}


def _split(v: Any) -> List[str]:
    if isinstance(v, list):
        return [str(x) for x in v if x]
    if isinstance(v, str):
        return [s for s in (x.strip() for x in v.split(" | ")) if s]
    return []


def advise(case_id: int) -> DiagnosticAdvice:
    """Run the full diagnostic sequence and return actionable advice."""
    case = CM.get_case(case_id)
    if case is None:
        return DiagnosticAdvice(case_id=case_id, note="Case not found.")
    ctx = ER.CaseContext.for_case(case_id)
    advice = DiagnosticAdvice(
        case_id=case_id, measurements_count=len(ctx.measurements),
        symptoms=ctx.symptoms, timestamp=time.strftime("%Y-%m-%d %H:%M:%S"),
    )

    try:
        analysis = reasoning.analyze(case_id, ctx.symptoms, ctx.measurements)
        advice.rule_summary = analysis.to_text()
    except Exception as e:
        advice.note = (advice.note + " " + f"Rule engine unavailable: {e}").strip()

    # Auto-select the relevant engines for this fault category (instead of
    # running every engine in a fixed order). Falls back to the full set when
    # the category is unknown.
    try:
        sel = ES.select_for_case(case_id)
    except Exception:
        sel = {"category": "unknown", "engines": ES.select("unknown"),
               "symptoms": ctx.symptoms, "measurements": len(ctx.measurements)}
    advice.fault_category = sel.get("category", "unknown")
    advice.selected_engines = sel.get("engines", []) or []
    advice.decision_tree = BK.decision_tree(advice.fault_category)

    def _run(name: str, action: str, inputs: Dict[str, Any] | None = None):
        try:
            r = ER.run_case(name, action, ctx, inputs=inputs)
            if r.ok:
                return _as_dict(r.value)
            advice.failed_engines.append(name)
        except Exception:
            advice.failed_engines.append(name)
        return {}

    def bad_rail_names() -> List[str]:
        """Rails whose recorded readings are out of spec (for fault-tree boost)."""
        bad: List[str] = []
        try:
            for m in ctx.measurements:
                from . import built_in_knowledge as _BK
                j = _BK.judge(m.name, m.value) if hasattr(m, "name") else None
                if j and j.get("status") == "bad":
                    bad.append(m.name)
        except Exception:
            pass
        return bad

    def good_rail_names() -> List[str]:
        """Rails whose recorded readings are in spec (evidence against causes)."""
        good: List[str] = []
        try:
            for m in ctx.measurements:
                from . import built_in_knowledge as _BK
                j = _BK.judge(m.name, m.value) if hasattr(m, "name") else None
                if j and j.get("status") == "good":
                    good.append(m.name)
        except Exception:
            pass
        return good

    for entry in advice.selected_engines:
        name = entry["engine"]
        if name == "hypotheses":
            hv = _run("hypotheses", "analyze")
            for h in hv.get("hypotheses", []) or []:
                req = h.get("required_evidence")
                if isinstance(req, list):
                    req = [s for s in req if isinstance(s, str)]
                elif req:
                    req = [str(req)]
                else:
                    req = []
                advice.hypotheses.append(HypothesisView(
                    rank=int(h.get("rank") or 0),
                    description=h.get("description") or "",
                    status=h.get("status") or "",
                    confidence_basis=h.get("confidence_basis") or "",
                    suggested_test=h.get("suggested_test") or "",
                    required_evidence=req,
                    supporting=_split(h.get("supporting")),
                    contradicting=_split(h.get("contradicting")),
                ))
        elif name == "next_best_test":
            cn = _run("next_best_test", "recommend")
            if cn:
                advice.check_next = cn
                advice.outcomes = cn.get("outcomes", []) or []
        elif name == "power_sequence":
            seq = _run("power_sequence", "analyze")
            for n in seq.get("nodes", []) or []:
                advice.power_rails.append(RailNode(
                    node_key=n.get("node_key") or "",
                    display_name=n.get("display_name") or "",
                    nominal_voltage=n.get("nominal_voltage") or "",
                    status=n.get("status") or "",
                    state=n.get("state") or "",
                    enable_signal=n.get("enable_signal") or "",
                    power_good_signal=n.get("power_good_signal") or "",
                ))
        elif name == "measurement_validation":
            advice.validation = _run("measurement_validation", "session_review")
        elif name == "topology":
            _run("topology", "analyze")  # surfaced via hypotheses/validation
        elif name == "fault_discovery":
            # The user's merged fault-tree engine: probable causes with
            # probabilities + confirmatory tests, refined by good/bad rails.
            fd = _run("fault_discovery", "analyze",
                      inputs={"symptoms": ctx.symptoms,
                              "bad_rails": bad_rail_names(),
                              "good_rails": good_rail_names()})
            if fd.get("status") == "PROBABLE_CAUSES_FOUND":
                advice.fault_tree = fd
                # merge the top cause into likely_fault when it is stronger
                advice.fault_tree_top = fd.get("top_cause", {})

    # Likely fault: from the top active hypothesis; fall back to the built-in
    # symptom->fault mapping so there is always a named starting point.
    active = [h for h in advice.hypotheses if h.status not in ("rejected", "contradicted")]
    if active:
        top = sorted(active, key=lambda h: h.rank)[:1][0]
        advice.likely_fault = {
            "description": top.description, "status": top.status,
            "confidence_basis": top.confidence_basis,
            "suggested_test": top.suggested_test,
            "required_evidence": top.required_evidence,
        }
    elif advice.hypotheses:
        top = advice.hypotheses[0]
        advice.likely_fault = {"description": top.description, "status": top.status,
                               "confidence_basis": top.confidence_basis}
    else:
        lf_desc = ""
        for s in ctx.symptoms:
            f = BK.likely_fault_for(s)
            if f:
                lf_desc = f["fault"]
                advice.likely_fault = {"description": lf_desc, "status": "suspected",
                                       "suggested_test": f["first_test"],
                                       "confidence_basis": "built-in symptom->fault map"}
                break
        if not lf_desc:
            advice.likely_fault = {"description": "", "status": "no-hypothesis"}

    return advice


def advise_text(case_id: int) -> str:
    """A plain-text actionable summary (for the CLI / reports)."""
    a = advise(case_id)
    lines = [f"DIAGNOSTIC ADVICE — case #{a.case_id}  ({a.timestamp})"]
    lf = a.likely_fault
    if lf.get("description"):
        lines += ["", f"LIKELY FAULT: {lf['description']}  [{lf.get('status','?')}]"]
        if lf.get("confidence_basis"):
            lines.append(f"  confidence basis: {lf['confidence_basis']}")
        if lf.get("required_evidence"):
            lines.append(f"  to confirm: {', '.join(lf['required_evidence'])}")
    else:
        lines += ["", "LIKELY FAULT: not enough evidence yet — record more measurements."]
    cn = a.check_next
    if cn:
        lines += ["", f"CHECK NEXT: {cn.get('test','?')}",
                  f"  where:      {cn.get('where','?')}",
                  f"  instrument: {cn.get('instrument','?')}",
                  f"  expected:   {cn.get('expected','?')}",
                  f"  reference:  {cn.get('reference','?')}"]
    if a.outcomes:
        lines.append("  DECISION TREE:")
        for o in a.outcomes:
            lines.append(f"    - {o.get('condition','?')} -> {o.get('implication','?')}")
    if a.power_rails:
        lines += ["", "POWER RAILS:"]
        for r in a.power_rails:
            lines.append(f"  {r.display_name:<28} {r.nominal_voltage:<8} {r.status}")
    if a.hypotheses:
        lines += ["", "RANKED HYPOTHESES:"]
        for h in a.hypotheses[:6]:
            lines.append(f"  {h.rank}. [{h.status}] {h.description}")
            if h.suggested_test:
                lines.append(f"       -> {h.suggested_test}")
    if a.failed_engines:
        lines.append(f"\n(note: engines unavailable: {', '.join(a.failed_engines)})")
    return "\n".join(lines)

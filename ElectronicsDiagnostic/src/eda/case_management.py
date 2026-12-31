"""Unified Repair Case Management.

A *Case* is the persistent unit of one repair job. It wraps the existing
``sessions`` row (which already owns symptoms, measurements, documents,
hypotheses, timeline) and extends it with structured device information,
a reported-problem record, a repair record, and a rich case-status state
machine.

Design rules (matching the project contract):

* The existing ``sessions`` table and ``sessions`` module are NOT replaced.
  ``sessions.create`` is still the way a row is born; ``case_management``
  layers the structured Case fields on top via the 1:1 ``case_meta`` table
  (migration v3) and manages ``sessions.case_status``.
* Status transitions are validated against an explicit matrix. A transition
  that is not logically valid is refused (returns False) rather than silently
  applied.
* The active case is persisted (``Config/app_state.json``) so it survives
  restarts; the technician never has to reconstruct the diagnostic context.
* Existing user data is preserved: a session created before this module
  simply has no ``case_meta`` row yet and is treated as a Case with empty
  device/repair fields and ``case_status='New'``.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import config
from . import database
from . import sessions


# ---------------------------------------------------------------------------
# Case status enum + transition matrix
# ---------------------------------------------------------------------------

class CaseStatus(str, Enum):
    NEW = "New"
    TRIAGE = "Triage"
    DIAGNOSING = "Diagnosing"
    AWAITING_MEASUREMENT = "Awaiting Measurement"
    AWAITING_PARTS = "Awaiting Parts"
    REPAIR_IN_PROGRESS = "Repair in Progress"
    VERIFICATION = "Verification"
    RESOLVED = "Resolved"
    UNRESOLVED = "Unresolved"
    ARCHIVED = "Archived"


# Allowed forward transitions. A status may always stay (self-transition).
# Resolved/Unresolved/Archived are terminal-ish but can be reopened to
# Diagnosing (a reopened case is never silently marked Resolved).
_TRANSITIONS: Dict[str, set] = {
    CaseStatus.NEW.value: {"New", "Triage", "Diagnosing", "Awaiting Measurement",
                           "Awaiting Parts", "Archived"},
    CaseStatus.TRIAGE.value: {"Triage", "Diagnosing", "Awaiting Measurement",
                              "Awaiting Parts", "Archived"},
    CaseStatus.DIAGNOSING.value: {"Diagnosing", "Awaiting Measurement",
                                  "Awaiting Parts", "Repair in Progress",
                                  "Unresolved", "Archived"},
    CaseStatus.AWAITING_MEASUREMENT.value: {"Awaiting Measurement", "Diagnosing",
                                            "Awaiting Parts", "Unresolved"},
    CaseStatus.AWAITING_PARTS.value: {"Awaiting Parts", "Repair in Progress",
                                      "Diagnosing", "Unresolved"},
    CaseStatus.REPAIR_IN_PROGRESS.value: {"Repair in Progress", "Verification",
                                          "Unresolved"},
    CaseStatus.VERIFICATION.value: {"Verification", "Resolved", "Unresolved",
                                    "Repair in Progress"},
    CaseStatus.RESOLVED.value: {"Resolved", "Verification", "Archived"},
    CaseStatus.UNRESOLVED.value: {"Unresolved", "Diagnosing", "Archived"},
    CaseStatus.ARCHIVED.value: {"Archived", "Diagnosing"},
}

# Statuses that mean the case is closed/terminal.
TERMINAL = {CaseStatus.RESOLVED.value, CaseStatus.UNRESOLVED.value,
            CaseStatus.ARCHIVED.value}


def allowed_transitions(status: str) -> set:
    s = status or CaseStatus.NEW.value
    return set(_TRANSITIONS.get(s, {s}))


def is_valid_transition(old: str, new: str) -> bool:
    if old == new:
        return True
    return new in allowed_transitions(old)


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------

@dataclass
class Device:
    """Identifies the device under repair."""
    device_category: str = ""       # laptop / desktop / monitor / PSU / other
    manufacturer: str = ""
    model: str = ""
    board_model: str = ""           # mirrored on sessions.board_model for legacy code
    board_revision: str = ""
    chipset: str = ""
    cpu_gpu: str = ""
    components: List[Dict[str, str]] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, raw: str) -> "Device":
        if not raw:
            return cls()
        try:
            return cls(**json.loads(raw))
        except (json.JSONDecodeError, TypeError):
            return cls()


@dataclass
class ReportedProblem:
    complaint: str = ""
    initial_symptoms: List[str] = field(default_factory=list)
    fault_description: str = ""
    operating_conditions: str = ""
    prior_attempts: str = ""
    tech_observations: str = ""

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, raw: str) -> "ReportedProblem":
        if not raw:
            return cls()
        try:
            return cls(**json.loads(raw))
        except (json.JSONDecodeError, TypeError):
            return cls()


@dataclass
class RepairRecord:
    identified_fault: str = ""
    repair_actions: str = ""
    replaced_components: List[str] = field(default_factory=list)
    rework: str = ""
    verification_procedure: str = ""
    final_condition: str = ""
    outcome: str = ""               # fixed / no-fix / pending / ...
    repair_notes: str = ""

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, raw: str) -> "RepairRecord":
        if not raw:
            return cls()
        try:
            return cls(**json.loads(raw))
        except (json.JSONDecodeError, TypeError):
            return cls()


@dataclass
class Case:
    """A repair case = session + structured device/problem/repair + status."""
    id: int
    title: str
    board_model: str
    created_at: str
    updated_at: str
    status: str                     # legacy open/closed
    notes: str
    case_status: str
    device: Device = field(default_factory=Device)
    problem: ReportedProblem = field(default_factory=ReportedProblem)
    repair: RepairRecord = field(default_factory=RepairRecord)

    @property
    def is_terminal(self) -> bool:
        return self.case_status in TERMINAL


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

_META_COLUMNS = (
    "device_category", "manufacturer", "model", "board_revision", "chipset",
    "cpu_gpu", "components_json", "complaint", "initial_symptoms_json",
    "fault_description", "operating_conditions", "prior_attempts",
    "tech_observations", "identified_fault", "repair_actions",
    "replaced_components_json", "rework", "verification_procedure",
    "final_condition", "outcome", "repair_notes", "updated_at",
)


def _ensure_meta(session_id: int) -> None:
    """Insert an empty case_meta row if one does not exist."""
    database.execute(
        "INSERT OR IGNORE INTO case_meta(session_id, updated_at) VALUES(?,?)",
        (session_id, database.now_iso()),
    )


def _meta_row(session_id: int) -> Optional[Dict[str, Any]]:
    return database.query_one("SELECT * FROM case_meta WHERE session_id=?",
                              (session_id,))


def get_case(case_id: int) -> Optional[Case]:
    """Load a Case by id (session id). Returns None if it does not exist."""
    sess = sessions.get(case_id)
    if sess is None:
        return None
    meta = _meta_row(case_id) or {}
    device = Device(
        device_category=meta.get("device_category") or "",
        manufacturer=meta.get("manufacturer") or "",
        model=meta.get("model") or "",
        board_model=sess.board_model,
        board_revision=meta.get("board_revision") or "",
        chipset=meta.get("chipset") or "",
        cpu_gpu=meta.get("cpu_gpu") or "",
        components=json.loads(meta["components_json"]) if meta.get("components_json") else [],
    )
    problem = ReportedProblem(
        complaint=meta.get("complaint") or "",
        initial_symptoms=json.loads(meta["initial_symptoms_json"])
        if meta.get("initial_symptoms_json") else [],
        fault_description=meta.get("fault_description") or "",
        operating_conditions=meta.get("operating_conditions") or "",
        prior_attempts=meta.get("prior_attempts") or "",
        tech_observations=meta.get("tech_observations") or "",
    )
    repair = RepairRecord(
        identified_fault=meta.get("identified_fault") or "",
        repair_actions=meta.get("repair_actions") or "",
        replaced_components=json.loads(meta["replaced_components_json"])
        if meta.get("replaced_components_json") else [],
        rework=meta.get("rework") or "",
        verification_procedure=meta.get("verification_procedure") or "",
        final_condition=meta.get("final_condition") or "",
        outcome=meta.get("outcome") or "",
        repair_notes=meta.get("repair_notes") or "",
    )
    cs_row = database.query_one("SELECT case_status FROM sessions WHERE id=?", (case_id,))
    case_status = (cs_row or {}).get("case_status") or CaseStatus.NEW.value
    return Case(
        id=sess.id, title=sess.title, board_model=sess.board_model,
        created_at=sess.created_at, updated_at=sess.updated_at,
        status=sess.status, notes=sess.notes,
        case_status=case_status,
        device=device, problem=problem, repair=repair,
    )


def list_cases(status: str = "", include_archived: bool = False) -> List[Case]:
    """List cases, optionally filtered by case_status."""
    rows = database.query_all(
        "SELECT id FROM sessions ORDER BY updated_at DESC")
    out = []
    for r in rows:
        c = get_case(int(r["id"]))
        if c is None:
            continue
        if status and c.case_status != status:
            continue
        if not include_archived and c.case_status == CaseStatus.ARCHIVED.value:
            continue
        out.append(c)
    return out


def create_case(title: str, board_model: str = "",
                device: Optional[Device] = None,
                problem: Optional[ReportedProblem] = None) -> Case:
    """Create a new repair case (session + case_meta + initial status)."""
    sess = sessions.create(title, board_model)
    _ensure_meta(sess.id)
    # Set initial case_status explicitly (default 'New').
    database.execute(
        "UPDATE sessions SET case_status=? WHERE id=?",
        (CaseStatus.NEW.value, sess.id),
    )
    case = get_case(sess.id)
    assert case is not None
    if device is not None:
        update_device(sess.id, device)
    if problem is not None:
        update_problem(sess.id, problem)
    return get_case(sess.id) or case


def _update_meta(case_id: int, **fields) -> None:
    _ensure_meta(case_id)
    allowed = set(_META_COLUMNS) - {"updated_at"}
    sets, vals = [], []
    for k, v in fields.items():
        if k in allowed:
            sets.append(f"{k}=?")
            vals.append(v)
    if not sets:
        return
    sets.append("updated_at=?")
    vals.append(database.now_iso())
    vals.append(case_id)
    database.execute(
        f"UPDATE case_meta SET {', '.join(sets)} WHERE session_id=?", tuple(vals)
    )
    database.touch_session(case_id)


def update_device(case_id: int, device: Device) -> bool:
    if sessions.get(case_id) is None:
        return False
    _update_meta(
        case_id,
        device_category=device.device_category,
        manufacturer=device.manufacturer,
        model=device.model,
        board_revision=device.board_revision,
        chipset=device.chipset,
        cpu_gpu=device.cpu_gpu,
        components_json=json.dumps(device.components, ensure_ascii=False),
    )
    # Keep legacy sessions.board_model in sync if a board model is given.
    if device.board_model:
        database.execute(
            "UPDATE sessions SET board_model=?, updated_at=? WHERE id=?",
            (device.board_model, database.now_iso(), case_id),
        )
    return True


def update_problem(case_id: int, problem: ReportedProblem) -> bool:
    if sessions.get(case_id) is None:
        return False
    _update_meta(
        case_id,
        complaint=problem.complaint,
        initial_symptoms_json=json.dumps(problem.initial_symptoms, ensure_ascii=False),
        fault_description=problem.fault_description,
        operating_conditions=problem.operating_conditions,
        prior_attempts=problem.prior_attempts,
        tech_observations=problem.tech_observations,
    )
    # Mirror initial symptoms into the symptoms table for the engines.
    for sym in problem.initial_symptoms:
        sessions.add_symptom(case_id, sym)
    return True


def update_repair(case_id: int, repair: RepairRecord) -> bool:
    if sessions.get(case_id) is None:
        return False
    _update_meta(
        case_id,
        identified_fault=repair.identified_fault,
        repair_actions=repair.repair_actions,
        replaced_components_json=json.dumps(repair.replaced_components, ensure_ascii=False),
        rework=repair.rework,
        verification_procedure=repair.verification_procedure,
        final_condition=repair.final_condition,
        outcome=repair.outcome,
        repair_notes=repair.repair_notes,
    )
    return True


def set_status(case_id: int, new_status: str, reason: str = "") -> Tuple[bool, str]:
    """Validate and apply a status transition. Returns (ok, message)."""
    case = get_case(case_id)
    if case is None:
        return False, f"Case {case_id} not found"
    new = new_status.strip()
    valid = {s.value for s in CaseStatus}
    if new not in valid:
        return False, f"Unknown status '{new}'. Valid: {sorted(valid)}"
    old = case.case_status
    if not is_valid_transition(old, new):
        return (False,
                f"Invalid transition '{old}' -> '{new}'. Allowed from "
                f"'{old}': {sorted(allowed_transitions(old))}")
    database.execute(
        "UPDATE sessions SET case_status=?, updated_at=? WHERE id=?",
        (new, database.now_iso(), case_id),
    )
    database.add_timeline(case_id, "case_status",
                          f"{old} -> {new}" + (f" ({reason})" if reason else ""))
    return True, f"{old} -> {new}"


def add_component(case_id: int, designator: str, part_number: str = "",
                  role: str = "") -> bool:
    case = get_case(case_id)
    if case is None:
        return False
    case.device.components.append({"designator": designator,
                                   "part_number": part_number, "role": role})
    return update_device(case_id, case.device)


# ---------------------------------------------------------------------------
# Active case persistence (survives restarts)
# ---------------------------------------------------------------------------

def _state_path() -> Path:
    return config.app_dir("Config") / "app_state.json"


def _load_state() -> Dict[str, Any]:
    p = _state_path()
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    return {}


# v1.1.15 (round-10): per-case mutation lock. Two writers touching the
# SAME case (measurements, symptoms, meta) are serialized so one cannot
# erase the other's rows mid-flight; different cases run concurrently.
import threading as _threading

_CASE_LOCKS: "Dict[int, threading.RLock]" = {}
_CASE_LOCKS_GUARD = _threading.Lock()


def case_lock(case_id):
    """Context manager serializing writes for ONE case (v1.1.15)."""
    import contextlib
    if case_id is None:
        return contextlib.nullcontext()
    with _CASE_LOCKS_GUARD:
        lock = _CASE_LOCKS.setdefault(case_id, _threading.RLock())

    @contextlib.contextmanager
    def _cm():
        with lock:
            yield
    return _cm()


def _save_state(state: Dict[str, Any]) -> None:
    from .config import atomic_write_text
    atomic_write_text(_state_path(),
                      json.dumps(state, indent=2, ensure_ascii=False))


def set_active_case(case_id: Optional[int]) -> None:
    state = _load_state()
    state["active_case_id"] = case_id
    _save_state(state)


def get_active_case_id() -> Optional[int]:
    cid = _load_state().get("active_case_id")
    if cid is None:
        return None
    # Verify the case still exists; clear if it was deleted.
    if get_case(int(cid)) is None:
        set_active_case(None)
        return None
    return int(cid)


def get_active_case() -> Optional[Case]:
    cid = get_active_case_id()
    return get_case(cid) if cid is not None else None


# ---------------------------------------------------------------------------
# Searchable repair history
# ---------------------------------------------------------------------------

def search_history(query: str, limit: int = 50) -> List[Case]:
    """Search case titles, board model, device, fault and outcome text."""
    q = (query or "").strip()
    if not q:
        return list_cases(include_archived=True)
    like = f"%{q}%"
    rows = database.query_all(
        """SELECT s.id FROM sessions s
           LEFT JOIN case_meta m ON m.session_id = s.id
           WHERE s.title LIKE ? OR s.board_model LIKE ? OR s.notes LIKE ?
              OR m.manufacturer LIKE ? OR m.model LIKE ? OR m.chipset LIKE ?
              OR m.identified_fault LIKE ? OR m.outcome LIKE ?
              OR m.complaint LIKE ?
           ORDER BY s.updated_at DESC LIMIT ?""",
        (like, like, like, like, like, like, like, like, like, limit),
    )
    out = []
    for r in rows:
        c = get_case(int(r["id"]))
        if c is not None:
            out.append(c)
    return out

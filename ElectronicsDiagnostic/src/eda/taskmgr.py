"""Task manager — drive every EDS feature in parallel (v1.1, Req 4).

A single flat task list that spans the whole workbench. Each task may be
linked to the feature it belongs to (``context_kind`` / ``context_id``):
a repair case, a repair-bench job, a learning lesson, a PDF study plan or
free work. The :func:`board` overview is the parallel dashboard: what is
open in every feature right now plus the tasks due today.

Pure stdlib + the shared SQLite layer; no engine imports so it stays
cheap to call from the CLI, the TUI and the natural-language path.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from . import database

# Statuses and their display order (done/dropped are terminal).
STATUSES = ["todo", "doing", "blocked", "done", "dropped"]
OPEN_STATUSES = ["todo", "doing", "blocked"]

# Priorities, lowest first.
PRIORITIES = ["low", "normal", "high", "urgent"]

_CONTEXTS = {
    "case": "Repair case",
    "repair": "Repair bench job",
    "lesson": "Learning lesson",
    "study": "PDF study plan",
    "board": "Boardwork (general)",
    "other": "Other",
}


def _now() -> str:
    return database.now_iso()


def normalize_priority(word: str) -> str:
    w = (word or "").strip().lower()
    alias = {"-": "low", "med": "normal", "medium": "normal", "+": "high",
             "crit": "urgent", "critical": "urgent", "!": "high", "!!": "urgent"}
    w = alias.get(w, w)
    return w if w in PRIORITIES else "normal"


def normalize_status(word: str) -> str:
    w = (word or "").strip().lower()
    alias = {"open": "todo", "in_progress": "doing", "progress": "doing",
             "started": "doing", "wait": "blocked", "waiting": "blocked",
             "completed": "done", "complete": "done", "cancel": "dropped",
             "cancelled": "dropped", "closed": "done"}
    w = alias.get(w, w)
    return w if w in STATUSES else "todo"


def add(title: str, detail: str = "", context_kind: str = "",
        context_id: Optional[int] = None, priority: str = "normal",
        due_at: str = "") -> int:
    """Create a task; returns its id."""
    title = (title or "").strip()
    if not title:
        raise ValueError("task title is required")
    ck = (context_kind or "").strip().lower()
    if ck and ck not in _CONTEXTS:
        ck = "other"
    now = _now()
    cur = database.execute(
        """INSERT INTO tasks(title, detail, context_kind, context_id,
           priority, status, due_at, created_at, updated_at)
           VALUES(?,?,?,?,?,?,?,?,?)""",
        (title, detail, ck or None, context_id, normalize_priority(priority),
         "todo", due_at or None, now, now),
    )
    return int(cur.lastrowid)


def get(task_id: int) -> Optional[Dict[str, Any]]:
    return database.query_one("SELECT * FROM tasks WHERE id=?", (task_id,))


def set_status(task_id: int, status: str) -> bool:
    st = normalize_status(status)
    row = get(task_id)
    if not row:
        return False
    completed = _now() if st == "done" else None
    database.execute(
        "UPDATE tasks SET status=?, completed_at=?, updated_at=? WHERE id=?",
        (st, completed, _now(), task_id),
    )
    return True


def edit(task_id: int, *, title: Optional[str] = None,
         detail: Optional[str] = None, priority: Optional[str] = None,
         due_at: Optional[str] = None, context_kind: Optional[str] = None,
         context_id: Optional[int] = None) -> bool:
    row = get(task_id)
    if not row:
        return False
    fields, params = [], []
    if title is not None and title.strip():
        fields.append("title=?")
        params.append(title.strip())
    if detail is not None:
        fields.append("detail=?")
        params.append(detail)
    if priority is not None:
        fields.append("priority=?")
        params.append(normalize_priority(priority))
    if due_at is not None:
        fields.append("due_at=?")
        params.append(due_at or None)
    if context_kind is not None:
        ck = context_kind.strip().lower()
        fields.append("context_kind=?")
        params.append(ck if ck in _CONTEXTS else None)
    if context_id is not None:
        fields.append("context_id=?")
        params.append(int(context_id))
    if not fields:
        return True
    fields.append("updated_at=?")
    params.append(_now())
    params.append(task_id)
    database.execute(f"UPDATE tasks SET {', '.join(fields)} WHERE id=?", params)
    return True


def delete(task_id: int) -> bool:
    row = get(task_id)
    if not row:
        return False
    database.execute("DELETE FROM tasks WHERE id=?", (task_id,))
    return True


def note(task_id: int, text: str) -> bool:
    """Append a note line to the task detail."""
    row = get(task_id)
    if not row:
        return False
    sep = "" if not row["detail"] else "\n"
    return edit(task_id, detail=f"{row['detail']}{sep}{text.strip()}")


def list_tasks(status: str = "open", context_kind: str = "",
               priority: str = "", *, context_id: Optional[int] = None) -> List[Dict[str, Any]]:
    """status: open (todo/doing/blocked) | todo | doing | blocked | done |
    all. Optional context and priority filters."""
    where, params = [], []
    st = (status or "open").lower()
    if st == "open":
        where.append("status IN (?,?,?)")
        params += OPEN_STATUSES
    elif st in STATUSES:
        where.append("status=?")
        params.append(st)
    elif st != "all":
        where.append("status IN (?,?,?)")
        params += OPEN_STATUSES
    if context_kind:
        where.append("context_kind=?")
        params.append(context_kind.lower())
    if context_id is not None:
        where.append("context_id=?")
        params.append(context_id)
    if priority:
        where.append("priority=?")
        params.append(normalize_priority(priority))
    sql = "SELECT * FROM tasks"
    if where:
        sql += " WHERE " + " AND ".join(where)
    # urgent first, then doing, then by priority weight, oldest first
    sql += (" ORDER BY CASE priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1"
            " WHEN 'normal' THEN 2 ELSE 3 END,"
            " CASE status WHEN 'doing' THEN 0 WHEN 'todo' THEN 1 ELSE 2 END,"
            " id")
    return database.query_all(sql, params)


def due_today() -> List[Dict[str, Any]]:
    """Open tasks whose due date is today or overdue."""
    today = _now()[:10]
    return database.query_all(
        "SELECT * FROM tasks WHERE status IN ('todo','doing','blocked')"
        " AND due_at IS NOT NULL AND due_at <= ?"
        " ORDER BY due_at, id", (today + " 23:59:59",))


# ---------------------------------------------------------------------------
# The parallel board — one screen that shows what every feature is doing
# ---------------------------------------------------------------------------

def board() -> Dict[str, Any]:
    """Snapshot of all workbenches for parallel work."""
    out: Dict[str, Any] = {"tasks": list_tasks("open"),
                           "due": due_today()}
    # Active repair case
    try:
        from . import case_management as CM
        ac = CM.get_active_case()
        out["active_case"] = ({"id": ac.id, "title": ac.title,
                               "status": ac.case_status} if ac else None)
    except Exception:
        out["active_case"] = None
    # Repair bench state (boardview / fault game)
    try:
        from .tools import repair_scenario as RS
        out["repair_bench"] = RS.status()
    except Exception:
        out["repair_bench"] = None
    # Learning: due spaced reviews + campus streak summary + math-path
    # position (the unified study track — v1.1.2)
    try:
        from .learning_system import db as LDB
        from .learning_system import SpacedReview
        prof = LDB.get_or_create_profile()
        out["due_reviews"] = len(SpacedReview(prof["id"]).due_now())
    except Exception:
        out["due_reviews"] = 0
    try:
        from . import edu
        out["campus"] = edu.streak_summary()
        nk = edu.math_path_next()
        if nk is not None:
            prog = edu.course_progress()
            n_done = sum(1 for l in edu.COURSES[edu.MATH_PATH]["lessons"]
                         if prog.get(l["key"], {}).get("status") == "completed")
            out["math_path"] = (f"stage {n_done + 1}/8 → edu lesson {nk}")
        else:
            out["math_path"] = "complete 🏅"
    except Exception:
        out["math_path"] = None
    # Open quiz sessions (parallel workbench: BOTH activities can be
    # open at once — list them with their activity kind, not just one)
    try:
        rows = database.query_all(
            "SELECT quiz_state.set_id AS set_id, quiz_state.cursor AS cursor, "
            "quiz_sets.generator AS gen, quiz_sets.title AS title "
            "FROM quiz_state JOIN quiz_sets ON quiz_sets.id = quiz_state.set_id "
            "ORDER BY quiz_state.set_id")
        out["open_quiz"] = [
            {"set_id": int(r["set_id"]), "cursor": int(r["cursor"]),
             "kind": ("edu-lesson" if r["gen"] == "edu-lesson" else
                      "edu-placement" if r["gen"] == "edu-placement" else "pdf"),
             "title": r["title"] or ""}
            for r in rows]
    except Exception:
        out["open_quiz"] = []
    return out


def render_board(b: Optional[Dict[str, Any]] = None) -> str:
    """Plain-text rendering of :func:`board` (CLI + TUI reuse)."""
    b = b or board()
    L: List[str] = []
    L.append("WORKBENCH BOARD — parallel status")
    L.append("=" * 46)
    ac = b.get("active_case")
    L.append(f"Repair case : #{ac['id']} {ac['title']} [{ac['status']}]"
             if ac else "Repair case : none — 'case new <title>' to open one")
    rb = b.get("repair_bench")
    if rb:
        first = str(rb).strip().splitlines()[0] if str(rb).strip() else ""
        L.append(f"Repair bench: {first.strip()}")
    else:
        L.append("Repair bench: no job — 'repair load <board>' / 'repair random'")
    L.append(f"Campus      : {b.get('campus') or '—'}")
    mp = b.get("math_path")
    if mp:
        L.append(f"Math path   : {mp}  ('edu path' / 'study')")
    L.append(f"Reviews due : {b.get('due_reviews', 0)}  ('learning review')")
    oq = b.get("open_quiz") or []
    if oq:
        parts = [f"#{r['set_id']} [{r['kind']}] {r['cursor']} answered"
                 for r in oq]
        L.append("Open quiz   : " + " · ".join(parts))
    else:
        L.append("Open quiz   : none — 'pdfquiz start <set>' / 'edu lesson <key>'")
    tasks = b.get("tasks", [])
    L.append("-" * 46)
    if not tasks:
        L.append("No open tasks. Add one:  task add <title> [--case <id>]")
    for t in tasks:
        due = f" · due {t['due_at'][:10]}" if t["due_at"] else ""
        ctx = f" · {t['context_kind']}#{t['context_id']}" if t["context_kind"] else ""
        L.append(f"  [{t['status'].upper():<7}] #{t['id']} ({t['priority'].upper()}) "
                 f"{t['title']}{ctx}{due}")
    if b.get("due"):
        L.append("-" * 46)
        L.append("Due today / overdue:")
        for t in b["due"]:
            L.append(f"  #{t['id']} {t['title']} (due {t['due_at'][:10]})")
    return "\n".join(L)


def parse_args(args: List[str]) -> Dict[str, Any]:
    """Parse ``--case 3 --prio high --due 2026-12-10 --ctx lesson --ctxid 4``
    out of a task argument list; returns (rest, options).

    Single-dash short flags are accepted too (``-n 10`` / ``-n=10``):
    pdfquiz's help documents ``-n``, but the old parser only matched
    ``--word`` — ``-n 5`` fell into the positional words, the flag value
    never reached the generator, and the flag itself could reach the
    doc lookup as garbage.
    """
    opts: Dict[str, Any] = {}
    rest: List[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        m = re.match(r"^--?([A-Za-z]\w*)(?:=(.*))?$", a)
        if m:
            key, val = m.group(1), m.group(2)
            if val is None and i + 1 < len(args) and not args[i + 1].startswith("-"):
                val = args[i + 1]
                i += 1
            if key in ("case", "ctxid", "id"):
                opts["context_id"] = int(val) if val and val.isdigit() else None
                opts.setdefault("context_kind", "case" if key == "case" else "lesson")
            elif val is None:
                # v1.1.10: a BARE flag ('--save' with no '=value' and no
                # following token) means PRESENCE — it used to become ''
                # and 'pdf notes … --save' displayed but never saved.
                opts[key] = True
            else:
                opts[key] = val
        else:
            rest.append(a)
        i += 1
    return {"rest": rest, "opts": opts}

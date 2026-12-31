"""Parallel-workbench regression (audit item 4 — reviewer-reproduced).

Opening a PDF quiz and a campus lesson at the same time shared one
UNSCOPED quiz_state lookup: `edu answer` graded the PDF quiz's current
question, `pdfquiz answer` could grade a lesson question, and both stop
commands wiped BOTH sessions. Routing is now scoped through
quiz_sets.generator — the campus marker 'edu-lesson'.
"""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import pytest

from eda import config, database


@pytest.fixture()
def fresh_db():
    tmp = Path(tempfile.mkdtemp())
    (tmp / "Knowledge").mkdir()
    for f in Path("Knowledge").glob("*.json"):
        (tmp / "Knowledge" / f.name).write_bytes(f.read_bytes())
    old_root = config.app_root
    config.app_root = lambda: tmp
    database._connections.clear()
    database.init_db()
    yield
    config.app_root = old_root
    shutil.rmtree(tmp, ignore_errors=True)


def _make_pdf_set(title: str) -> int:
    """Fabricate a PDF-style quiz set (same schema pdfstudy.make writes)."""
    now = database.now_iso()
    cur = database.execute(
        "INSERT INTO quiz_sets(doc_id, title, page_lo, page_hi, n_questions, "
        "generator, created_at) VALUES(NULL, ?, 1, 2, 2, 'pdfstudy-v1', ?)",
        (title, now))
    set_id = int(cur.lastrowid)
    for i, (stem, correct) in enumerate([
            ("PDF stem A — 10 kOhm equals?", "10000 ohms"),
            ("PDF stem B — 100 nF equals?", "0.1 uF")]):
        database.execute(
            "INSERT INTO quiz_questions(set_id, idx, kind, stem, "
            "options_json, correct_idx, explanation, source_page) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (set_id, i, "fact", stem,
             json.dumps(["wrong", correct, "wrong2", "wrong3"]),
             1, f"page p{i + 1} explains it", 2))
    return set_id


def _lesson_key() -> str:
    from eda import edu
    return sorted(edu.LESSONS)[0]


def _lesson_set_id() -> int:
    return int(database.query_one(
        "SELECT id FROM quiz_sets WHERE generator='edu-lesson' "
        "ORDER BY id DESC LIMIT 1")["id"])


def _attempts(set_id: int) -> int:
    return int(database.query_one(
        "SELECT COUNT(*) AS n FROM quiz_attempts WHERE set_id=?",
        (set_id,))["n"])


def _cursor(set_id: int):
    row = database.query_one(
        "SELECT cursor FROM quiz_state WHERE set_id=?", (set_id,))
    return None if row is None else int(row["cursor"])


def test_answers_route_to_own_session(fresh_db):
    from eda import edu, pdfstudy
    # reviewer reproduction: PDF quiz open, THEN the campus lesson
    pdf_set = _make_pdf_set("pdf-audit")
    pdfstudy.start(pdf_set)
    edu.lesson_start(_lesson_key())
    lesson_set = _lesson_set_id()
    # a lesson answer must land on the LESSON set and leave PDF state alone
    edu.lesson_answer(1)
    assert _attempts(lesson_set) == 1
    assert _attempts(pdf_set) == 0
    assert _cursor(pdf_set) == 0
    # a PDF answer must land on the PDF set and leave lesson state alone
    out = pdfstudy.answer(2)
    assert "✔ Correct" in out
    assert _attempts(pdf_set) == 1
    assert _cursor(pdf_set) == 1
    assert _cursor(lesson_set) == 1
    # and the task board labels BOTH open sessions
    from eda import taskmgr
    oq = taskmgr.board()["open_quiz"]
    kinds = {r["kind"] for r in oq}
    assert kinds == {"edu-lesson", "pdf"}
    assert {r["set_id"] for r in oq} == {pdf_set, lesson_set}


def test_round_trip_switching_between_two_activities(fresh_db):
    from eda import edu, pdfstudy
    edu.lesson_start(_lesson_key())            # lesson first this time
    pdf_set = _make_pdf_set("pdf-second")
    pdfstudy.start(pdf_set)
    lesson_set = _lesson_set_id()
    for _ in range(2):                          # alternate back and forth
        edu.lesson_answer(1)
        pdfstudy.answer(2)
    assert _attempts(lesson_set) == 2
    assert _attempts(pdf_set) == 2
    # the 2-question PDF session is done and closed; the (longer) lesson
    # session is still open at question 3 — each advanced independently
    assert _cursor(pdf_set) is None
    assert _cursor(lesson_set) == 2
    # and the lesson's third answer still routes to the lesson, not PDF
    out = edu.lesson_answer(1)
    assert _attempts(lesson_set) == 3
    assert _attempts(pdf_set) == 2


def test_stop_closes_only_its_own_session(fresh_db):
    from eda import cli, edu, pdfstudy
    pdf_set = _make_pdf_set("pdf-stop")
    pdfstudy.start(pdf_set)
    edu.lesson_start(_lesson_key())
    lesson_set = _lesson_set_id()
    # real CLI handlers, not hand-copied SQL
    assert "closed" in cli.cmd_edu(["stop"]).lower()
    assert _cursor(lesson_set) is None          # lesson session closed
    assert _cursor(pdf_set) == 0                # PDF session survived
    assert "closed" in cli.cmd_pdfquiz(["stop"]).lower()
    assert _cursor(pdf_set) is None


def test_answer_without_open_session_is_honest(fresh_db):
    from eda import edu, pdfstudy
    pdf_set = _make_pdf_set("pdf-only")
    pdfstudy.start(pdf_set)
    # no lesson open → lesson answerer must NOT grab the PDF session
    assert "No open lesson quiz" in edu.lesson_answer(1)
    assert _attempts(pdf_set) == 0
    assert _cursor(pdf_set) == 0


def test_second_start_closes_previous_of_same_type(fresh_db):
    """Audit round 3: ONE active session per activity TYPE. The old
    behaviour kept both sessions and routed answers to the lower set_id
    while DISPLAYING the new session's question — incoherent."""
    from eda import edu, pdfstudy
    # two PDF sets, opened back to back — the auditor's exact repro
    pdf_a = _make_pdf_set("pdf-a")
    pdfstudy.start(pdf_a)
    pdf_b = _make_pdf_set("pdf-b")
    out_b = pdfstudy.start(pdf_b)
    assert "closed the previous open quiz session" in out_b
    assert _cursor(pdf_a) is None               # session A closed…
    assert _cursor(pdf_b) == 0                  # …B is the active one
    pdfstudy.answer(2)                          # displayed Q1 of B is graded
    assert _attempts(pdf_b) == 1
    assert _attempts(pdf_a) == 0
    # same rule for two lessons
    keys = sorted(_LESSONS())
    edu.lesson_start(keys[0])
    edu.lesson_answer(1)
    out2 = edu.lesson_start(keys[1])
    assert "closed the previous open lesson session" in out2
    assert _cursor(_lesson_set_id()) == 0       # fresh session for keys[1]


def test_answer_refuses_legacy_multi_session(fresh_db):
    """Defence in depth: if two same-type sessions somehow exist
    (legacy DB), answer must REFUSE and list them — never guess."""
    from eda import edu, pdfstudy
    pdf_a = _make_pdf_set("pdf-legacy-a")
    pdf_b = _make_pdf_set("pdf-legacy-b")
    # bypass start() to simulate legacy state with two open rows
    for sid in (pdf_a, pdf_b):
        database.execute(
            "INSERT INTO quiz_state(set_id, cursor, correct_count, started_at) "
            "VALUES(?,0,0,?)", (sid, database.now_iso()))
    out = pdfstudy.answer(1)
    assert "Several quiz sessions are open" in out
    assert f"#{pdf_a}" in out and f"#{pdf_b}" in out
    assert _attempts(pdf_a) == 0 and _attempts(pdf_b) == 0
    assert _cursor(pdf_a) == 0 and _cursor(pdf_b) == 0


def test_pdfquiz_start_refuses_lesson_set(fresh_db):
    """Audit round 4: `pdfquiz start <lesson-id>` must be a pure NO-OP.
    The type check happens BEFORE any session state is touched, so it
    must neither close the open PDF session nor reset the lesson's
    answering state (the auditor's repro: PDF closed, lesson reset to
    Q1, its question rendered here, then `pdfquiz answer` found
    nothing)."""
    from eda import edu, pdfstudy
    pdf_set = _make_pdf_set("pdf-open")
    pdfstudy.start(pdf_set)
    lkey = sorted(_LESSONS())[0]
    edu.lesson_start(lkey)
    edu.lesson_answer(1)                    # lesson now has progress
    lesson_set = _lesson_set_id()
    assert _cursor(lesson_set) == 1 and _attempts(lesson_set) == 1
    out = pdfstudy.start(lesson_set)        # wrong-side id
    assert "lesson quiz" in out and "edu lesson" in out
    # NOTHING changed: PDF session still open at Q1, lesson state intact
    assert _cursor(pdf_set) == 0
    assert _attempts(pdf_set) == 0
    assert _cursor(lesson_set) == 1
    assert _attempts(lesson_set) == 1
    # the PDF answerer still grades the untouched session
    pdfstudy.answer(2)
    assert _attempts(pdf_set) == 1
    assert _attempts(lesson_set) == 1       # lesson untouched


def _LESSONS():
    from eda import edu
    return edu.LESSONS

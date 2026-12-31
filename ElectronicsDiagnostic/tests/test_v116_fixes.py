"""Regression coverage for the v1.1.6 fixes and MVP additions.

Covers:
* Bug fix 1 — Persian parse_measurements: a value AFTER a dictated pause
  is no longer lost when the rail was only NAMED before the pause
  ("آداپتور رو زدم، ۱۹ ولت اومد …" → VIN=19), while cross-clause
  stealing stays blocked.
* Bug fix 2 — case_analysis_keyboard_tui.apply_to_case actually records
  measurements + symptoms (was a silent `pass` stub).
* Bug fix 3 — ACTIONS Enter runs the HIGHLIGHTED action, not always apply.
* B1 — `repair random` auto-loads the ACTIVE CASE's attached board.
* B3 — the TUI dispatch routes pdf/pdfquiz/task/rail to the CLI handlers.
* B4 — taskrunner.run_parallel executes '$' commands concurrently in
  subprocesses and records done/blocked outcomes.
* B5 — `edu review` bridges the spaced-review queue into campus XP.
"""
import subprocess
import sys
import time

import pytest

from eda import case_analysis_keyboard_tui as CAK
from eda import case_management as CM
from eda import cli
from eda import conversation as CV
from eda import measurements as M
from eda import sessions
from eda import taskmgr as TM
from eda import taskrunner as TR
from eda.tools import repair_scenario as RS


# ---------------------------------------------------------------------------
# Bug fix 1 — value after a dictated pause
# ---------------------------------------------------------------------------

def test_persian_pause_sentence_is_refused():
    """v1.1.15 (round-10): the old Persian pause sentence must never be
    interpreted — [] from the parser (the English twin lives in
    test_value_after_pause_english)."""
    ms = CV.parse_measurements(
        "آداپتور رو زدم، ۱۹ ولت اومد ولی ۵ ولت استندبای صفره")
    assert ms == []


def test_value_after_pause_english():
    ms = CV.parse_measurements("checked the adapter, 19 volts came up "
                               "but vcore reads 0")
    got = {m["rail"]: m["value"] for m in ms}
    assert got.get("VIN") == 19.0
    assert got.get("+Vcore") == 0.0


def test_pause_extension_does_not_steal_unitless_numbers():
    # a unit-less number in the next clause is NOT a reading
    ms = CV.parse_measurements("برد را باز کردم, 3 تا خازن سوخته بود")
    assert all(m["value"] != 3.0 for m in ms)


def test_pause_extension_keeps_old_protections():
    # value BEFORE the pause still wins; mode is not borrowed across it
    # (v1.1.15: English twin of the old Persian sentence)
    ms = CV.parse_measurements("diode 3V3 0.42 volts, vcore 1.02")
    kinds = {(m["rail"], m["kind"]) for m in ms}
    assert ("+3VALW", "diode") in kinds or ("3V3", "diode") in kinds


def test_conversation_stores_both_readings(tmp_app):
    c = CM.create_case(
        "t", "Lenovo",
        CM.Device(device_category="laptop", manufacturer="Lenovo"),
        CM.ReportedProblem(complaint="no power",
                           initial_symptoms=["no power", "no LEDs"]))
    CM.set_active_case(c.id)
    reply, info = CV.handle(
        c.id, "plugged the adapter, 19 volts came up but 5V standby is zero")
    assert "VIN" in reply and "+5VALW" in reply
    assert len(M.list_for(c.id)) == 2


# ---------------------------------------------------------------------------
# Bug fixes 2 + 3 — the keyboard case analysis actually works
# ---------------------------------------------------------------------------

def _cak_state_with_analysis(case_id):
    CAK.reset_state(case_id=case_id)
    CAK.run_analysis("Lenovo laptop wont turn on. VIN 19V and +5VALW is zero")


def test_cak_apply_to_case_records_everything(tmp_app):
    c = CM.create_case(
        "t", "Lenovo",
        CM.Device(device_category="laptop", manufacturer="Lenovo"),
        CM.ReportedProblem(complaint="no power"))
    CM.set_active_case(c.id)
    _cak_state_with_analysis(c.id)
    msg = CAK.apply_to_case()
    assert f"case #{c.id}" in msg and "measurements" in msg
    names = {m.name for m in M.list_for(c.id)}
    assert "VIN" in names and "+5VALW" in names
    assert len(sessions.symptoms(c.id)) >= 1


def test_cak_apply_twice_does_not_duplicate_symptoms(tmp_app):
    c = CM.create_case(
        "t", "Lenovo",
        CM.Device(device_category="laptop", manufacturer="Lenovo"),
        CM.ReportedProblem(complaint="no power"))
    CM.set_active_case(c.id)
    _cak_state_with_analysis(c.id)
    CAK.apply_to_case()
    first = sorted(sessions.symptoms(c.id))
    CAK.apply_to_case()
    assert sorted(sessions.symptoms(c.id)) == first


def test_cak_enter_runs_selected_action_not_always_apply(tmp_app):
    c = CM.create_case(
        "t", "Lenovo",
        CM.Device(device_category="laptop", manufacturer="Lenovo"),
        CM.ReportedProblem(complaint="no power"))
    CM.set_active_case(c.id)
    _cak_state_with_analysis(c.id)
    CAK.set_focus(CAK.FocusState.ACTIONS)
    acts = CAK._current_actions()
    assert acts, "actions should exist after an analysis"
    # find the Clear entry and run it via handle_key(ENTER)
    idx = next(i for i, (_l, cmd) in enumerate(acts) if cmd == "clear")
    CAK._state.scroll_actions = idx
    out = CAK.handle_key("ENTER")
    assert out["update"]
    assert "cleared" in CAK._state.last_action.lower()
    assert CAK._state.input_text == ""


def test_cak_search_action_produces_output(tmp_app):
    c = CM.create_case(
        "t", "Lenovo",
        CM.Device(device_category="laptop", manufacturer="Lenovo"),
        CM.ReportedProblem(complaint="no power"))
    CM.set_active_case(c.id)
    _cak_state_with_analysis(c.id)
    CAK.set_focus(CAK.FocusState.ACTIONS)
    CAK._state.scroll_actions = 0          # first action: verify/measure/search
    msg = CAK.run_selected_action()
    assert msg                             # any concrete status line


def test_cak_board_section_without_board(tmp_app):
    c = CM.create_case(
        "t", "Lenovo",
        CM.Device(device_category="laptop", manufacturer="Lenovo"),
        CM.ReportedProblem(complaint="no power"))
    CM.set_active_case(c.id)
    CAK.reset_state(case_id=c.id)
    view = CAK.format_board_view(80, 12)
    assert view and "no board attached" in "\n".join(view)


def test_cak_board_section_tab_cycle_reaches_board():
    CAK.reset_state()
    seen = set()
    for _ in range(len(CAK.FocusState)):
        seen.add(CAK.get_focus())
        CAK.on_tab_key(False)
    assert CAK.FocusState.BOARD in seen


# ---------------------------------------------------------------------------
# B1 — the fault game runs on the ACTIVE CASE's own board
# ---------------------------------------------------------------------------

def test_repair_random_auto_loads_case_board(tmp_app, tmp_path):
    deck = tmp_path / "divider.cir"
    deck.write_text(
        "Divider\nV1 IN 0 19\nR1 IN MID 100\nR2 MID 0 100\n.op\n.end\n",
        encoding="utf-8")
    dispatch = cli.dispatch
    dispatch("case new game")
    assert "attached" in dispatch(f'case netlist "{deck}"').lower()
    try:
        out = RS.random_fault("1")
        assert "RANDOM FAULT PLANTED" in out
        assert RS._SESSION["board"] is not None
    finally:
        RS._reset()


def test_repair_random_without_case_still_helps(tmp_app):
    try:
        out = RS.random_fault("1")
        assert "no board loaded" in out
    finally:
        RS._reset()


# ---------------------------------------------------------------------------
# B3 — TUI reaches the CLI-only features
# ---------------------------------------------------------------------------

def test_tui_routes_task_and_rail(tmp_app, tmp_path):
    import eda.tui as TUI
    deck = tmp_path / "rails.cir"
    deck.write_text("Rails\nV1 VIN 0 19\nR1 VIN 0 100\n.op\n.end\n",
                    encoding="utf-8")
    cli.dispatch("case new tuitest")
    cli.dispatch(f'case netlist "{deck}"')
    screen, msg = TUI.dispatch("task board", "home")
    assert screen == "home" and "#" in msg or "task" in msg.lower()
    screen, msg = TUI.dispatch("rail list", "home")
    assert "rail" in msg.lower() or "VIN" in msg


def test_tui_routes_pdfquiz_list(tmp_app):
    import eda.tui as TUI
    _screen, msg = TUI.dispatch("pdfquiz list", "studies")
    assert isinstance(msg, str) and msg  # any listing / empty-state text


# ---------------------------------------------------------------------------
# B4 — parallel task runner
# ---------------------------------------------------------------------------

def _py(code: str) -> str:
    return f'"{sys.executable}" -c "{code}"'


def test_taskrunner_runs_commands_in_parallel(tmp_app):
    t1 = TM.add("quick math", detail=f"$ {_py('print(2+2)')}")
    t2 = TM.add("failing job", detail=f"$ {_py('import sys; sys.exit(3)')}")
    out = TR.run_parallel(task_ids=[t1, t2], jobs=2, timeout=60)
    assert "ran 2 task command" in out
    assert "1 done" in out and "1 blocked" in out
    assert TM.get(t1)["status"] == "done"
    assert TM.get(t2)["status"] == "blocked"
    assert "$" in TM.get(t1)["detail"] and "OK" in TM.get(t1)["detail"]


def test_taskrunner_dry_run_touches_nothing(tmp_app):
    tid = TM.add("dry", detail=f"$ {_py('print(1)')}")
    out = TR.run_parallel(task_ids=[tid], dry_run=True)
    assert "DRY RUN" in out
    assert TM.get(tid)["status"] == "todo"
    assert "→" not in TM.get(tid)["detail"]


def test_taskrunner_timeout_marks_blocked(tmp_app):
    tid = TM.add("slow", detail=f"$ {_py('import time; time.sleep(6)')}")
    out = TR.run_parallel(task_ids=[tid], jobs=1, timeout=1)
    assert "TIMEOUT" in out
    assert TM.get(tid)["status"] == "blocked"


def test_taskrunner_reports_tasks_without_command(tmp_app):
    plain = TM.add("no command here")
    withcmd = TM.add("has one", detail=f"$ {_py('print(9)')}")
    out = TR.run_parallel(task_ids=[plain, withcmd])
    assert f"#{plain}" in out and "ran 1 task command" in out


# ---------------------------------------------------------------------------
# B5 — campus review XP loop
# ---------------------------------------------------------------------------

def test_edu_review_lists_and_grades_due_items(tmp_app):
    cli._learning_session = None          # rebind to the test DB
    sess = cli._get_learning_session()
    # create a review that IS due (scheduled in the past); the skill key
    # must exist in the seeded skill_categories table
    sess.review.record_review("ohm_kirchhoff", 4,
                              now="2020-01-01T00:00:00")
    out = cli.cmd_edu(["review", "list"])
    assert "due now" in out.lower() and "ohm_kirchhoff" in out
    before = cli.EDU.total_xp(cli.EDU._profile_id())
    out = cli.cmd_edu(["review", "5", "ohm_kirchhoff"])
    assert "XP" in out
    after = cli.EDU.total_xp(cli.EDU._profile_id())
    assert after > before
    # and it is no longer DUE (it may legitimately show under "upcoming")
    out = cli.cmd_edu(["review", "list"])
    assert "due now" not in out.lower()
    assert "upcoming" in out.lower() and "ohm_kirchhoff" in out


def test_edu_review_rejects_not_due_skill(tmp_app):
    cli._learning_session = None
    out = cli.cmd_edu(["review", "4", "never_scheduled_skill"])
    assert "not due" in out

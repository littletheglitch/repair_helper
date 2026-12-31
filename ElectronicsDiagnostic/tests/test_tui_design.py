"""Regression tests for the terminal-native EDS workspaces."""
from eda import case_management as CM
from eda import database, measurements as M, sessions, tui


def test_primary_screens_render_as_framed_terminal_workspaces(tmp_app):
    for screen, expected in (
        ("home", "SYSTEM OVERVIEW"),
        ("open_case", "OPEN CASE // WORKSPACE"),
        ("studies", "STUDIES // PERSONAL KNOWLEDGE SYSTEM"),
    ):
        rendered = tui.render_screen(screen, 150)
        # Every screen carries the EDS identity (frame title in the classic
        # theme: ▓▒░ EDS ░▒▓ ELECTRONICS DIAGNOSTIC SUITE), the navigation
        # sidebar, the screen's own workspace and the OFFLINE marker.
        assert "ELECTRONICS DIAGNOSTIC SUITE" in rendered
        assert "EDS" in rendered
        assert "NAVIGATION" in rendered
        assert expected in rendered
        assert "OFFLINE" in rendered


def test_open_case_screen_shows_real_case_measurements_and_hypotheses(tmp_app):
    case = CM.create_case("UI regression Lenovo T480", board_model="NM-B501")
    CM.set_active_case(case.id)
    sessions.add_symptom(case.id, "No power, no LEDs")
    for raw in (
        "measure VIN = 19V @ DC jack",
        "measure +3VALW = 3.3V @ standby rail",
        "measure +5VALW = 0V @ standby coil",
    ):
        parsed = M.parse_line(raw)
        assert parsed is not None
        M.add(case.id, parsed)

    rendered = tui.render_screen("open_case", 150)
    assert "UI regression Lenovo T480" in rendered
    assert "No power, no LEDs" in rendered
    assert "VIN" in rendered
    assert "+3VALW" in rendered
    assert "+5VALW" in rendered
    assert "MEASUREMENT REGISTER" in rendered
    assert "ACTIVE HYPOTHESES" in rendered
    assert "NEXT BEST TEST" in rendered


def test_studies_screen_uses_local_learning_and_knowledge_records(tmp_app):
    from eda import knowledge_base

    knowledge_base.load_builtin()
    rendered = tui.render_screen("studies", 150)
    assert "SKILL MAP" in rendered
    assert "LIBRARY / EXERCISES" in rendered
    assert "READING AREA" in rendered or "LEARNING DESK" in rendered
    assert "Electrical math" in rendered
    assert "Knowledge facts" in rendered or "CURRENT KNOWLEDGE ENTRY" in rendered


def test_layout_is_responsive_at_common_terminal_widths(tmp_app):
    for width in (100, 120, 150, 180):
        for screen in ("home", "open_case", "studies"):
            rendered = tui.render_screen(screen, width)
            assert rendered
            assert "EDS" in rendered
            assert max(tui._visible_width(line) for line in rendered.splitlines()) <= width


def test_tui_dispatch_records_symptoms_and_measurements(tmp_app):
    screen, message = tui.dispatch('new "Dispatch UI Case"', "home")
    assert screen == "open_case"
    case = CM.get_active_case()
    assert case is not None

    screen, message = tui.dispatch("symptom no power", screen)
    assert "symptom" in message
    screen, message = tui.dispatch("measure VIN = 19V @ adapter jack", screen)
    assert "measurement" in message
    assert M.list_for(case.id)[0].name == "VIN"


def test_tui_analyze_and_next_test_run_against_active_case(tmp_app):
    case = CM.create_case("TUI next-test Lenovo", board_model="TEST-BOARD")
    CM.set_active_case(case.id)
    sessions.add_symptom(case.id, "No power, no LEDs")
    for raw in (
        "measure VIN = 19V @ adapter input",
        "measure +3VALW = 3.3V @ standby rail",
        "measure +5VALW = 0V @ standby rail",
    ):
        M.add(case.id, M.parse_line(raw))

    screen, message = tui.dispatch("analyze", "open_case")
    assert screen == "open_case"
    assert "analysis complete" in message
    screen, message = tui.dispatch("next-test", screen)
    assert screen == "open_case"
    assert "NEXT TEST:" in message
    assert database.query_one(
        "SELECT 1 AS n FROM next_tests WHERE session_id=? LIMIT 1", (case.id,)
    ) is not None


def test_studies_search_and_open_local_knowledge_entry(tmp_app):
    from eda import knowledge_base

    knowledge_base.load_builtin()
    screen, message = tui.dispatch("search +5VALW", "studies")
    assert screen == "studies"
    assert "local knowledge match" in message
    rendered = tui.render_screen("studies", 150)
    assert "SEARCH  search +5VALW" in rendered

    rows = database.query_all(
        "SELECT id, fact FROM knowledge_facts WHERE topic LIKE ? OR fact LIKE ? LIMIT 1",
        ("%5VALW%", "%5VALW%"),
    )
    assert rows, "built-in knowledge should contain a +5VALW reference"
    fact_id = int(rows[0]["id"])
    screen, message = tui.dispatch(f"study-open {fact_id}", "studies")
    assert screen == "studies"
    assert f"opened local knowledge entry #{fact_id}" == message

    rendered = tui.render_screen("studies", 150)
    assert "CURRENT KNOWLEDGE ENTRY" in rendered
    assert str(rows[0]["fact"])[:24] in rendered

    tui.dispatch("study-clear", "studies")

"""Tests for the /c text-analysis flow and the retro/neon TUI mode."""
from __future__ import annotations

import builtins

from eda import text_analyzer as TX
from eda import conversation as CV
from eda import tui
from eda import case_management as CM
from eda import measurements as M


# ----------------------- text_analyzer -----------------------

def test_analyze_persian_refused():
    """v1.1.15 (round-10): Persian is not analyzed — an English refusal,
    no measurements, no case side effects."""
    a = TX.analyze("لپتاپ لنوو روشن نمیشه، هیچ چراغی هم نمیزنه. "
                   "آداپتور رو زدم ۱۹ ولت اومد ولی ۵ ولت استندبای صفره")
    assert a.get("error") and "not supported" in a["error"]
    assert a["measurements"] == [] and a["bad_rails"] == []


def test_analyze_english_fault_extracts_everything():
    """The English twin of the old Persian test — same expectations."""
    a = TX.analyze("Lenovo laptop wont turn on, no lights at all. "
                   "plugged the adapter, 19 volts came up "
                   "but 5V standby is zero")
    assert a["device_category"] == "laptop"
    assert a["brand"] == "Lenovo"
    assert a["fault_category"] == "power"
    assert "no power" in a["symptoms"]
    assert a["subsystem"]  # derived
    rails = {m["rail"]: m["value"] for m in a["measurements"]}
    assert rails.get("VIN") == 19.0 and rails.get("+5VALW") == 0.0
    assert "+5VALW" in a["bad_rails"]


def test_analyze_english_report_extracts_everything():
    report = ("Lenovo ThinkPad T480, no POST. VIN 19.2V at jack OK. "
              "+3VALW reads 3.3V OK but +5VALW is 0V. "
              "R-to-GND on +5VALW is 3.2 ohm (hard short). "
              "ACOK is high, PGOOD stays low. "
              "Q12 and U33 area gets hot. C5 looks burnt. "
              "POST code 0x42 stuck. error PNP0C50 reported. CPU temp 78C.")
    a = TX.analyze(report)
    assert a["brand"] == "Lenovo"
    assert a["fault_category"] == "no-post"
    assert "ACOK" in a["signals"] and "PGOOD" in a["signals"]
    comps = set(a["components"])
    assert {"Q12", "U33", "C5"}.issubset(comps)
    assert "0X42" in a["post_codes"]
    assert "PNP0C50" in a["error_codes"]
    assert 78 in a["temperatures"]
    # measurements: VIN good, +5VALW dead, R-to-GND +5VALW hard short
    by_rail = {(m["rail"], m["kind"]): m["value"] for m in a["measurements"]}
    assert by_rail[("+5VALW", "voltage")] == 0.0
    assert by_rail[("+5VALW", "resistance")] == 3.2
    # ACOK must NOT be mis-typed as resistance (no numeric reading for it)
    acok = [m for m in a["measurements"] if m["rail"] == "ACOK"]
    assert acok == [], "ACOK 'is high' has no number — should be skipped"
    assert "+5VALW" in a["bad_rails"]


def test_analyze_format_report_runs():
    a = TX.analyze("laptop wont turn on, VIN 19V")
    r = TX.format_report(a)
    assert "ANALYZED" in r and "VIN" in r


def test_analyze_empty():
    assert TX.analyze("")["error"]


# ----------------------- /c dispatch -----------------------

def test_c_command_single_line_creates_case(tmp_app):
    sc, msg = tui.dispatch(
        "/c Lenovo laptop wont turn on, adapter 19V but 5V standby is zero",
        "home")
    assert sc == "open_case"
    assert "case #" in msg
    ac = CM.get_active_case()
    assert ac is not None
    # measurements recorded
    assert len(M.list_for(ac.id)) >= 2


def test_c_command_persian_refused_no_case(tmp_app):
    """v1.1.15 (round-10): /c with Persian text refuses in English and
    creates NO case and NO measurements."""
    before = len(CM.list_cases())
    sc, msg = tui.dispatch(
        "/c لپتاپ لنوو روشن نمیشه، آداپتور ۱۹ ولت ولی ۵ ولت استندبای صفره",
        "home")
    assert "not supported" in msg
    assert len(CM.list_cases()) == before        # no case created
    ac = CM.get_active_case()
    if ac is not None:
        assert len(M.list_for(ac.id)) == 0       # nothing recorded


def test_c_command_multiline_paste(tmp_app):
    report = ("Lenovo no POST. +5VALW is 0V.\n"
              "R-to-GND +5VALW 3 ohm.\nQ12 hot.\n.")
    inputs = iter(report.split("\n"))
    orig = builtins.input
    builtins.input = lambda *a, **k: next(inputs)
    try:
        sc, msg = tui.dispatch("/c", "home")
    finally:
        builtins.input = orig
    assert sc == "open_case"
    assert "case #" in msg
    ac = CM.get_active_case()
    assert ac is not None


def test_c_command_cancels_on_empty(tmp_app):
    # "/c" with no arg enters multiline paste mode; an immediate empty line
    # (or EOF) cancels.
    inputs = iter([""])
    orig = builtins.input
    builtins.input = lambda *a, **k: next(inputs)
    try:
        sc, msg = tui.dispatch("/c", "home")
    finally:
        builtins.input = orig
    assert "no text" in msg.lower() or "cancel" in msg.lower()


# ----------------------- themes: classic (default) / neon / modern -------
def test_theme_classic_is_default_and_framed():
    import eda.tui as T
    T._set_theme("classic")
    assert T._THEME == "classic" and T._RETRO is False
    out = T.render_screen("home", 100)
    # double-line outer frame, section title embedded in the top border,
    # scanline shading, inverse-video status bar row (space-padded inside).
    assert "╔" in out and "║" in out and "╡" in out
    assert "▓▒░" in out
    assert "TAB" in out.replace("\x1b", "")  # status-bar key hints present


def test_theme_modern_single_line():
    import eda.tui as T
    T._set_theme("modern")
    assert T._H == "─"
    out = T.render_screen("home", 100)
    assert "┌" in out and "╔" not in out, "modern theme must be single-line"
    T._set_theme("classic")


def test_theme_command_and_retro_toggle_compat():
    import eda.tui as T
    T._set_theme("classic")
    # `theme <name>` switches
    sc, msg = T.dispatch("theme neon", "home")
    assert T._THEME == "neon" and T._RETRO is True
    assert "RETRO" not in msg  # it is the plain theme-switch message
    assert T._H == "═"
    # the old `retro` command still toggles neon on/off (compat)
    sc, msg = T.dispatch("retro", "home")
    assert T._RETRO is False and T._THEME == "classic"
    sc, msg = T.dispatch("retro", "home")
    assert T._RETRO is True and "RETRO" in msg.upper()
    out = T.render_screen("home", 100)
    assert "╔" in out and "▓▒░" in out
    # unknown theme refused
    sc, msg = T.dispatch("theme bogus", "home")
    assert "unknown theme" in msg
    T._set_theme("classic")


def test_theme_persists_across_screens():
    import eda.tui as T
    T._set_theme("classic")
    for screen in ("home", "open_case", "engines"):
        out = T.render_screen(screen, 100)
        assert "═" in out, f"retro border missing on {screen}"
    T._set_theme("classic")


# ----------------------- parser robustness (report context) -----------------------

def test_parser_does_not_steal_component_numbers():
    # Q12 / U33 / C5 must not become measurement values
    ms = CV.parse_measurements("ACOK is high. Q12 and U33 hot. C5 burnt.")
    assert ms == [], "component designators should not yield readings"


def test_parser_handles_repeated_rail_mentions():
    ms = CV.parse_measurements("+5VALW is 0V. R-to-GND on +5VALW is 3.2 ohm.")
    by_kind = {(m["rail"], m["kind"]): m["value"] for m in ms}
    assert by_kind[("+5VALW", "voltage")] == 0.0
    assert by_kind[("+5VALW", "resistance")] == 3.2

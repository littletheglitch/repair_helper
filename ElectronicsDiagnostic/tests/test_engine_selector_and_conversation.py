"""Tests for engine auto-selector, built-in knowledge, and conversation flow."""
from __future__ import annotations

import builtins

from eda import built_in_knowledge as BK
from eda import engine_selector as ES
from eda import conversation as CV
from eda import diagnostic_advisor as DA
from eda import case_management as CM
from eda import measurements as M
from eda import tui


# --------------------------- built-in knowledge ---------------------------

def test_bk_judge_good_and_bad():
    assert BK.judge("VIN", 19.4)["status"] == "good"
    assert BK.judge("+5VALW", 0.0)["status"] == "bad"
    assert "dead" in BK.judge("+5VALW", 0.0)["verdict"].lower()


def test_bk_judge_unknown_rail():
    j = BK.judge("flux_capacitor", 1.0)
    assert j["status"] == "unknown"


def test_bk_resistance_alias():
    # R-to-GND aliases should resolve to a resistance entry (low = short).
    j = BK.judge("R-to-GND +3VALW", 5.0)
    assert j["status"] == "bad"


def test_bk_power_sequence_present():
    assert BK.POWER_SEQUENCE[0] == "VIN"
    assert "+3VALW" in BK.POWER_SEQUENCE


def test_bk_decision_tree_for_power():
    tree = BK.decision_tree("power")
    assert tree and any("+3VALW" in b["if"] or "+5VALW" in b["if"] for b in tree)


def test_bk_symptom_to_fault():
    f = BK.likely_fault_for("no power")
    assert f and "converter" in f["fault"]


# --------------------------- engine selector ---------------------------

def test_selector_power_picks_power_sequence_first():
    sel = ES.select("power")
    assert sel[0]["engine"] == "power_sequence"
    assert all("reason" in e for e in sel)


def test_selector_unknown_falls_back_to_full_set():
    sel = ES.select("unknown")
    names = [e["engine"] for e in sel]
    assert "power_sequence" in names and "hypotheses" in names


def test_selector_for_case_uses_symptoms(tmp_app):
    c = CM.create_case(
        "no display", "Dell",
        CM.Device(device_category="laptop", manufacturer="Dell"),
        CM.ReportedProblem(complaint="screen black no image",
                            initial_symptoms=["no display"]))
    CM.set_active_case(c.id)
    sel = ES.select_for_case(c.id)
    assert sel["category"] == "display"
    names = [e["engine"] for e in sel["engines"]]
    assert "topology" in names  # display -> topology


# --------------------------- conversation ---------------------------

def test_conversation_extracts_multiple_measurements():
    ms = CV.extract_measurements("VIN 19.4V, +5VALW 0V, R-to-GND +3VALW is 5 ohm")
    names = [m["rail"] for m in ms]
    assert "VIN" in names and "+5VALW" in names
    # resistance reading on +3VALW
    res = [m for m in ms if m["kind"] == "resistance"]
    assert res and res[0]["rail"] == "+3VALW" and res[0]["value"] == 5.0


def test_conversation_handle_records_and_judges(tmp_app):
    c = CM.create_case(
        "no power", "Lenovo",
        CM.Device(device_category="laptop", manufacturer="Lenovo"),
        CM.ReportedProblem(complaint="no power", initial_symptoms=["no power"]))
    CM.set_active_case(c.id)
    reply, info = CV.handle(c.id, "VIN 19.4V, +5VALW 0V")
    assert len(info["recorded"]) == 2
    assert any(j["status"] == "bad" for j in info["judged"])
    assert "BAD" in reply  # judgment surfaced
    assert len(M.list_for(c.id)) == 2


def test_conversation_no_measurements_keeps_help(tmp_app):
    c = CM.create_case("x", "x")
    CM.set_active_case(c.id)
    reply, info = CV.handle(c.id, "nothing measurable here")
    assert info["recorded"] == []
    assert "measure" in reply.lower() or "d" in reply.lower()


# --------------------------- advisor with selector ---------------------------

def _power_case(tmp_app):
    c = CM.create_case(
        "no power", "Lenovo G50-80",
        CM.Device(device_category="laptop", manufacturer="Lenovo"),
        CM.ReportedProblem(complaint="no power, no LEDs",
                            initial_symptoms=["no power", "no LEDs"]))
    CM.set_active_case(c.id)
    M.add(c.id, {"name": "VIN", "value": 19.4, "unit": "V", "point": "jack"})
    M.add(c.id, {"name": "+5VALW", "value": 0.0, "unit": "V", "point": "rail"})
    return c


def test_advisor_surfaces_category_and_selected_engines(tmp_app):
    c = _power_case(tmp_app)
    a = DA.advise(c.id)
    assert a.fault_category == "power"
    assert a.selected_engines
    assert a.selected_engines[0]["engine"] == "power_sequence"
    assert a.decision_tree  # built-in tree attached


def test_advisor_likely_fault_named(tmp_app):
    c = _power_case(tmp_app)
    a = DA.advise(c.id)
    assert a.likely_fault.get("description")


def test_advisor_text_lists_engines(tmp_app):
    c = _power_case(tmp_app)
    txt = DA.advise_text(c.id)
    assert "DIAGNOSTIC ADVICE" in txt


# --------------------------- TUI: diagnosis screen + conversation ---------------------------

def test_tui_diagnosis_screen_shows_engines_panel(tmp_app):
    c = _power_case(tmp_app)
    tui.dispatch("diagnose", "open_case")
    out = tui.render_screen("diagnosis", 120)
    assert "ENGINES & REASONING" in out
    assert "fault category" in out.lower() or "fault category" in out


def test_tui_free_text_routes_to_conversation(tmp_app):
    c = _power_case(tmp_app)
    screen, msg = tui.dispatch("VIN 19.4V, +5VALW 0V", "open_case")
    assert screen == "open_case"
    assert "VIN" in msg and "BAD" in msg  # judgment surfaced (any language)
    assert len(M.list_for(c.id)) >= 3  # original 2 + new readings


def test_tui_intake_wizard_then_conversation_then_diagnose(tmp_app):
    # Full text-driven flow: intake -> free-text readings -> diagnose.
    inputs = iter(["lenovo laptop wont turn on no leds", "",
                   "VIN 19.4V, +5VALW 0V", ""])
    orig = builtins.input
    builtins.input = lambda *a, **k: next(inputs)
    try:
        tui._intake_wizard()
        ac = CM.get_active_case()
        assert ac is not None
        screen, msg = tui.dispatch("VIN 19.4V, +5VALW 0V", "open_case")
        assert "BAD" in msg  # +5VALW dead is judged BAD (reply is bilingual)
        screen, msg = tui.dispatch("d", "open_case")
        assert screen == "diagnosis"
    finally:
        builtins.input = orig

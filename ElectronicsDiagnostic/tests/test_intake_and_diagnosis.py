"""Tests for the conversational intake parser + diagnostic advisor + TUI nav."""
from __future__ import annotations

import builtins

import pytest

from eda import case_management as CM
from eda import measurements as M
from eda import symptom_parser as SP
from eda import diagnostic_advisor as DA
from eda import tui


# --------------------------- symptom parser ---------------------------

def test_parser_power_symptom():
    p = SP.parse("lenovo laptop wont turn on, no LEDs, was working yesterday")
    assert "no power" in p["symptoms"]
    assert "no LEDs" in p["symptoms"]
    assert p["device_category"] == "laptop"
    assert p["brand"] == "Lenovo"
    assert p["fault_category"] == "power"


def test_parser_display_symptom():
    p = SP.parse("screen is black, no image but power is on")
    assert "no display" in p["symptoms"]
    assert p["fault_category"] == "display"


def test_parser_liquid_damage():
    p = SP.parse("spilled coffee on it, corrosion near the ports")
    assert "liquid damage" in p["symptoms"]
    assert p["fault_category"] == "liquid"


def test_parser_recommends_measurements_for_category():
    p = SP.parse("no power")
    assert p["recommended_measurements"]
    names = " ".join(m["name"] for m in p["recommended_measurements"])
    assert "VIN" in names  # power category starts at the input


def test_parser_unknown_keeps_words():
    p = SP.parse("something weird with the flux capacitor")
    assert p["symptoms"]  # never empty — keeps the raw words
    assert p["fault_category"] == "unknown"


def test_parser_recommend_text_lists_steps():
    p = SP.parse("dell desktop no post")
    txt = SP.recommend_text(p)
    assert "Recommended first measurements" in txt
    assert "measure" in txt


# --------------------------- diagnostic advisor ---------------------------

def _power_case(tmp_app):
    c = CM.create_case(
        "no power", "Lenovo G50-80",
        CM.Device(device_category="laptop", manufacturer="Lenovo", chipset="HM81"),
        CM.ReportedProblem(complaint="no power, no LEDs",
                            initial_symptoms=["no power", "no LEDs"]))
    CM.set_active_case(c.id)
    M.add(c.id, {"name": "VIN", "value": 19.4, "unit": "V", "point": "jack"})
    M.add(c.id, {"name": "+5VALW", "value": 0.0, "unit": "V", "point": "rail"})
    return c


def test_advisor_names_likely_fault(tmp_app):
    c = _power_case(tmp_app)
    a = DA.advise(c.id)
    assert a.likely_fault.get("description")
    low = a.likely_fault["description"].lower()
    assert "converter" in low or "standby" in low or "always-on" in low


def test_advisor_gives_where_to_check(tmp_app):
    c = _power_case(tmp_app)
    a = DA.advise(c.id)
    assert a.check_next.get("where")
    assert a.check_next.get("expected")


def test_advisor_decision_tree(tmp_app):
    c = _power_case(tmp_app)
    a = DA.advise(c.id)
    assert a.outcomes
    assert any("if" in o.get("condition", "").lower() for o in a.outcomes)


def test_advisor_power_rails(tmp_app):
    c = _power_case(tmp_app)
    a = DA.advise(c.id)
    assert a.power_rails
    assert "vin" in " ".join(r.display_name for r in a.power_rails).lower()


# --------------------------- TUI: diagnosis + nav ---------------------------

def test_tui_diagnosis_screen_renders(tmp_app):
    c = _power_case(tmp_app)
    out = tui.render_screen("diagnosis", 120)
    assert "DIAGNOSTIC ADVISOR" in out
    assert "CHECK NEXT" in out
    assert "LIKELY FAULT" in out


def test_tui_diagnose_command(tmp_app):
    c = _power_case(tmp_app)
    screen, msg = tui.dispatch("diagnose", "open_case")
    assert screen == "diagnosis"
    assert "diagnosed" in msg


def test_tui_open_case_next_step_hint(tmp_app):
    c = _power_case(tmp_app)
    out = tui.render_screen("open_case", 120)
    assert "NEXT STEP" in out


def test_screen_index_and_key_fallback():
    assert tui._screen_index("open_case") == 1  # second nav item
    assert tui._screen_index("diagnosis") == 0  # not in nav -> fallback 0
    # Without a raw tty (tests), _read_key signals line-input fallback.
    assert tui._read_key() == "LINE"


def test_intake_wizard_creates_case_with_symptoms(tmp_app):
    inputs = iter(["lenovo laptop wont turn on no leds", ""])
    orig = builtins.input
    builtins.input = lambda *a, **k: next(inputs)
    try:
        screen, msg = tui._intake_wizard()
    finally:
        builtins.input = orig
    assert screen == "open_case"
    assert "created" in msg
    ac = CM.get_active_case()
    assert ac is not None
    from eda import sessions
    syms = sessions.symptoms(ac.id)
    assert "no power" in syms

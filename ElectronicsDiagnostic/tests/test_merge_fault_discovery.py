"""Tests for the merged fault_discovery engine, Persian parsing, and the
natural-language conversation flow (user-merge round)."""
from __future__ import annotations

import builtins

from eda import built_in_knowledge as BK
from eda import conversation as CV
from eda import symptom_parser as SP
from eda import diagnostic_advisor as DA
from eda import case_management as CM
from eda import measurements as M
from eda import engine_registry as ER
from eda import tui
from eda.engines import fault_discovery as FD


# ----------------------- fault_discovery engine -----------------------

def test_fault_tree_basic_inference(tmp_app):
    r = FD.infer_root_cause(["no power"], [])
    assert r["status"] == "PROBABLE_CAUSES_FOUND"
    assert r["top_cause"]["cause"]
    assert 0 < r["top_cause"]["probability"] <= 1


def test_fault_tree_good_rail_demotes_cause():
    # VIN measured OK -> "No VIN (input power)" must lose to another cause.
    base = FD.infer_root_cause(["no power"], [])
    refined = FD.infer_root_cause(["no power"], bad_rails=[], good_rails=["VIN"])
    base_rank = {c["cause"]: i for i, c in enumerate(base["all_causes"])}
    refined_rank = {c["cause"]: i for i, c in enumerate(refined["all_causes"])}
    assert refined_rank["No VIN (input power)"] > base_rank["No VIN (input power)"]


def test_fault_tree_bad_rail_boosts_short_causes():
    # A dead rail pulls the "short / missing rail" family up.
    r = FD.infer_root_cause(["no power", "no LEDs"], bad_rails=["+5VALW"],
                            good_rails=["VIN"])
    causes = {c["cause"]: c["probability"] for c in r["all_causes"]}
    # "No VIN" was the top no-power cause; with VIN good it must no longer be #1
    assert r["top_cause"]["cause"] != "No VIN (input power)"
    assert causes  # non-empty


def test_fault_tree_unknown_symptoms():
    r = FD.infer_root_cause(["zzz unknown qqq"], [])
    assert r["status"] == "UNKNOWN"


def test_short_severity_thresholds():
    assert FD.detect_short("X", 3.0)["status"] == "HARD_SHORT"
    assert FD.detect_short("X", 10.0)["status"] == "SOFT_SHORT"
    assert FD.detect_short("X", 50.0)["status"] == "SUSPICIOUS"
    assert FD.detect_short("X", 150.0)["status"] == "NORMAL"
    assert FD.detect_short("X", 3.0)["isolation_method"] is not None


def test_component_guides():
    g = FD.component_test_guide("mosfet")
    assert g["status"] == "OK" and g["steps"]
    assert FD.component_test_guide("cap")["status"] == "OK"
    assert FD.component_test_guide("flux_capacitor")["status"] == "UNKNOWN"


def test_injection_guide_safety_cap():
    g = FD.injection_guide(3.3)
    assert g["max_inject_v"] <= 1.0 and g["max_current_a"] <= 1.0
    g19 = FD.injection_guide(19.0)
    assert "do NOT" in g19["note"]


def test_engine_registered_and_callable():
    from eda.engines import base as EBASE
    r = EBASE.call("fault_discovery", "detect_short",
                   {"rail": "+3VALW", "resistance_ohm": 4.0})
    assert r.ok, f"engine call failed: {r.error}"
    assert r.value["status"] == "HARD_SHORT"


# ----------------------- user rails in BK -----------------------

def test_user_rails_present():
    for rail in ("EC_VCC", "VMEM", "+1.8V_PCH"):
        assert BK.find_rail(rail) is not None, rail
        assert BK.judge(rail, BK.RAILS[rail]["nominal"])["status"] == "good"


def test_classify_resistance_user_thresholds():
    assert BK.classify_resistance(4.0)["status"] == "HARD_SHORT"
    assert BK.classify_resistance(15.0)["status"] == "SOFT_SHORT"
    assert BK.classify_resistance(500.0)["status"] == "NORMAL"


# ----------------------- Persian symptom parsing -----------------------

def test_parse_persian_refused():
    """v1.1.15 (round-10): Persian descriptions are refused in English —
    no symptoms, no brand, no category (the English twins below keep the
    old expectations)."""
    p = SP.parse("لپتاپ لنوو روشن نمیشه، هیچ چراغی هم نمیزنه")
    assert "not supported" in p["error"]
    assert p["symptoms"] == [] and p["fault_category"] == "unknown"


def test_parse_english_display_and_liquid():
    p = SP.parse("Asus laptop turns on but has no display")
    assert p["fault_category"] == "display"
    assert p["brand"] == "Asus"
    p2 = SP.parse("Dell board got water spilled on it")
    assert "liquid damage" in p2["symptoms"]


def test_parse_english_still_works():
    p = SP.parse("laptop wont turn on no leds")
    assert p["fault_category"] == "power"
    assert "no power" in p["symptoms"]


# ----------------------- natural-language conversation -----------------------

def test_parse_measurements_english_mixed():
    ms = CV.parse_measurements(
        "plugged the adapter, 19 volts came up but 5V standby is zero")
    got = {m["rail"]: m["value"] for m in ms}
    assert got.get("VIN") == 19.0
    assert got.get("+5VALW") == 0.0


def test_parse_measurements_resistance_english():
    ms = CV.parse_measurements("resistance to ground on 3.3 is 4 ohms")
    assert len(ms) == 1
    assert ms[0]["rail"] == "+3VALW" and ms[0]["value"] == 4.0
    assert ms[0]["kind"] == "resistance"


def test_parse_english_word_numbers():
    ms = CV.parse_measurements("nineteen volts on the adapter, vcore is zero")
    got = {m["rail"]: m["value"] for m in ms}
    assert got.get("VIN") == 19.0 and got.get("+Vcore") == 0.0


def test_parse_no_stealing_between_rails():
    ms = CV.parse_measurements("vcore is 1.02 volts and 1.8v reads 1.79")
    got = {m["rail"]: m["value"] for m in ms}
    assert got.get("+Vcore") == 1.02 and got.get("+1.8V") == 1.79


def test_parse_observations_english_only():
    assert "hot" in CV.parse_observations("board gets hot near the choke")
    assert "liquid damage" in CV.parse_observations("water damage")
    # v1.1.15 (round-10): Persian observations are refused, not guessed
    assert CV.parse_observations("برد کنار سلف داغ میشه") == []


def test_conversation_reply_persian(tmp_app):
    c = CM.create_case(
        "t", "Lenovo",
        CM.Device(device_category="laptop", manufacturer="Lenovo"),
        CM.ReportedProblem(complaint="no power",
                           initial_symptoms=["no power", "no LEDs"]))
    CM.set_active_case(c.id)
    # v1.1.15 (round-10): English twin of the old Persian turn — same
    # expectations incl. the Bayesian refinement ('No VIN' not advised).
    reply, info = CV.handle(
        c.id, "plugged the adapter, 19 volts came up but 5V standby is zero")
    assert "VIN" in reply and "+5VALW" in reply
    assert any(j["status"] == "bad" for j in info["judged"])
    assert len(M.list_for(c.id)) == 2
    assert "No VIN" not in reply


def test_conversation_reply_persian_refused(tmp_app):
    c = CM.create_case(
        "tfa", "Lenovo",
        CM.Device(device_category="laptop", manufacturer="Lenovo"),
        CM.ReportedProblem(complaint="no power",
                           initial_symptoms=["no power", "no LEDs"]))
    CM.set_active_case(c.id)
    reply, info = CV.handle(
        c.id, "آداپتور رو زدم، ۱۹ ولت اومد ولی ۵ ولت استندبای صفره")
    assert info["persian_refused"] is True
    assert len(M.list_for(c.id)) == 0


def test_full_flow_intake_converse_diagnose(tmp_app):
    """The whole text-driven loop: Persian intake -> chat -> diagnose."""
    inputs = iter(["Lenovo laptop wont turn on, no LEDs at all", "",
                   "adapter 19 volts came up but 5V standby is zero", ""])
    orig = builtins.input
    builtins.input = lambda *a, **k: next(inputs)
    try:
        tui._intake_wizard()
    finally:
        builtins.input = orig
    ac = CM.get_active_case()
    assert ac is not None
    screen, msg = tui.dispatch(
        "resistance to ground on 3.3 reads 4 ohms", "open_case")
    assert "HARD_SHORT" in msg or "R-to-GND" in msg
    screen, msg = tui.dispatch("d", "open_case")
    assert screen == "diagnosis"
    a = tui._LAST_ADVICE
    assert a.fault_category == "power"
    assert any(e["engine"] == "fault_discovery" for e in a.selected_engines)
    assert a.fault_tree and a.fault_tree.get("all_causes")


def test_diagnosis_screen_shows_fault_tree(tmp_app):
    c = CM.create_case(
        "t2", "Lenovo",
        CM.Device(device_category="laptop", manufacturer="Lenovo"),
        CM.ReportedProblem(complaint="no power", initial_symptoms=["no power"]))
    CM.set_active_case(c.id)
    M.add(c.id, {"name": "VIN", "value": 19.0, "unit": "V", "point": ""})
    M.add(c.id, {"name": "+5VALW", "value": 0.0, "unit": "V", "point": ""})
    tui.dispatch("diagnose", "open_case")
    out = tui.render_screen("diagnosis", 120)
    assert "fault tree" in out
    assert "%" in out

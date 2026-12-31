"""Regression coverage for the v1.1.13 fixes (verification round 8).

Round 8 confirmed v1.1.12 and reported four new defects:

1. `repair load` on the bundled MNT Reform 2 motherboard sample
   crashed with 'list' object has no attribute 'any' — the numpy-free
   fallback of `points_in_polygon_np` returns a bare list while its
   only caller (`zone_touches`, pour connectivity) called `.any()` on
   it. Pour-heavy boards hit that path; the training board does not.
   The fallback now returns a `_BoolMask` (list subclass) honoring the
   ndarray contract.
2. "CUSTOM_RAIL is 2 volts" — free speech naming a net of the ATTACHED
   circuit was not parsed as a measurement (the mention finder only
   knew the built-in rail families), while the explicit `rail check`
   accepted the same rail. `parse_measurements` now takes the case's
   net names (`extra_rails`) and `reply` passes them.
3. A "-5 V" sentence masked as "-___" but the marked answer was the
   unsigned "5 V" — the sign belongs to the answer: the mask now covers
   sign+digits and the correct option is "-5 V" (distractors keep the
   sign; `_perturb` perturbs by magnitude and never crosses zero; a
   range hyphen "4.75-5.25 V" is still not a sign).
4. "50%" never matched `_NUM_UNIT` at all — the trailing `\b` can never
   exist after a non-word unit character, so percentages could not
   seed a value question. The tail is now a lookahead.
"""
from __future__ import annotations

import builtins
import random

from eda import case_management as CM
from eda import conversation as CONV
from eda import database
from eda import pdfstudy as PS
from eda.cli import dispatch
from eda.dbspice import connectivity as CX

MNT = "vendor/deadboard/public/demos/demo-mnt-reform2-mb30.pcbfix.json"

CUSTOM_DECK = ("Custom rail deck\nV1 N001 0 5\nR0 N001 CUSTOM_RAIL 0.1\n"
               "R1 CUSTOM_RAIL 0 100\n.op\n.end\n")


# ---------------------------------------------------------------------------
# 1. the pour-zone crash (no-numpy path)
# ---------------------------------------------------------------------------

ZONE_BOARD = {
    "w": 50, "h": 50,
    "components": [{"id": "c1", "ref": "R1", "kind": "resistor",
                    "at": [0, 0],
                    "pads": [
                        {"name": "1", "net": "NETX", "at": [5.0, 5.0],
                         "layers": "F", "size": [1.0, 1.0]},
                        {"name": "2", "net": "NETY", "at": [40.0, 40.0],
                         "layers": "F", "size": [1.0, 1.0]}]}],
    "zones": [{"net": "NETZ", "layer": "F",
               "points": [[0, 0], [20, 0], [20, 20], [0, 20]]}],
    "traces": [], "vias": [],
}


def test_zone_connectivity_without_numpy(tmp_app):
    """Exactly the round-8 crash: numpy unavailable + a pour zone."""
    real_import = builtins.__import__

    def _no_numpy(name, *a, **k):
        if name == "numpy":
            raise ImportError("numpy blocked for this test")
        return real_import(name, *a, **k)

    builtins.__import__ = _no_numpy
    try:
        conn = CX.build_connectivity(ZONE_BOARD)   # used to raise
        # the pad at (5,5) sits inside the zone: its net merges with the
        # zone's net; the far pad keeps its own net
        assert conn.net_count >= 2
        mask = CX.points_in_polygon_np(
            [(5.0, 5.0), (50.0, 50.0)],
            [(0, 0), [10, 0], [10, 10], [0, 10]])
        assert hasattr(mask, "any") and mask.any()   # list fallback too
    finally:
        builtins.__import__ = real_import


def test_repair_load_motherboard_sample(tmp_app):
    """The bundled motherboard sample loads into the repair game (with
    numpy) — the round-8 report never even reached fault planting."""
    from eda.tools import repair_scenario as RS
    out = RS.load(MNT)
    assert "boardview loaded — MNT Reform 2" in out, out[:200]
    assert "objectives:" in out


# ---------------------------------------------------------------------------
# 2. free speech names a net of the attached circuit
# ---------------------------------------------------------------------------

def _attach_custom(tmp_path):
    deck = tmp_path / "custom.cir"
    deck.write_text(CUSTOM_DECK, encoding="utf-8")
    c = CM.create_case("custom")
    CM.set_active_case(c.id)
    assert "attached" in dispatch(f'case netlist "{deck}"').lower()
    return c


def test_conversation_knows_case_nets(tmp_app, tmp_path):
    c = _attach_custom(tmp_path)
    meas = CONV.parse_measurements(
        "CUSTOM_RAIL is 2 volts",
        extra_rails=CONV._case_net_names(c.id))
    assert len(meas) == 1, meas
    assert meas[0]["rail"] == "CUSTOM_RAIL"
    assert meas[0]["value"] == 2.0 and meas[0]["unit"] == "V"
    assert meas[0]["kind"] == "voltage"


def test_conversation_reply_records_case_net_reading(tmp_app, tmp_path):
    c = _attach_custom(tmp_path)
    reply, info = CONV.reply(c.id, "CUSTOM_RAIL is 2 volts")
    assert "CUSTOM_RAIL" in reply and "2.0" in reply, reply
    assert "couldn't find a number" not in reply


def test_builtin_aliases_still_work_alone(tmp_app):
    """extra_rails is additive — the built-in families parse unchanged."""
    meas = CONV.parse_measurements("adapter 19V, 5V standby is zero")
    assert any(m["rail"] == "VIN" and m["value"] == 19.0 for m in meas)
    assert any(m["rail"] == "+5VALW" and m["value"] == 0.0 for m in meas)


# ---------------------------------------------------------------------------
# 3. the sign belongs to the answer
# ---------------------------------------------------------------------------

def test_negative_value_question_sign_in_answer(tmp_app):
    rng = random.Random(7)
    q = PS._make_value_q(
        rng, 1, "The negative rail reads -5 V in the normal working "
                "state of the unit.")
    assert q is not None
    assert q["options"][q["correct"]] == "-5 V"
    # the mask covers the sign too — the stem never says "-___"
    assert "-___" not in q["stem"] and "___" in q["stem"]
    # distractors keep the sign (never cross zero)
    assert all(o.startswith("-") for o in q["options"])


def test_range_hyphen_is_not_a_sign(tmp_app):
    rng = random.Random(7)
    q = PS._make_value_q(
        rng, 1, "The pass band is 4.75-5.25 V in the normal working "
                "state of the unit.")
    assert q is not None
    assert q["options"][q["correct"]] in ("4.75 V", "5.25 V")


# ---------------------------------------------------------------------------
# 4. percentages seed value questions
# ---------------------------------------------------------------------------

def test_percent_value_question(tmp_app):
    rng = random.Random(7)
    q = PS._make_value_q(
        rng, 1, "The efficiency of the converter is 50% in the normal "
                "working state.")
    assert q is not None
    assert q["options"][q["correct"]] == "50 %"
    assert "___" in q["stem"]


def test_percent_unit_matches_in_scan(tmp_app):
    """_NUM_UNIT must MATCH a percentage at all (it never did before)."""
    assert PS._NUM_UNIT.search("efficiency is 50% here") is not None
    assert PS._NUM_UNIT.search("efficiency is 50% here").group(2) == "%"
    # units followed by a letter still refuse a partial match
    assert PS._NUM_UNIT.search("reads 5 Volts") is None

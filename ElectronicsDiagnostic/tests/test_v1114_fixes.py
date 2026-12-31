"""Regression coverage for the v1.1.14 fix (verification round 9).

Round 9 verified v1.1.13 (MNT load, numpy-free pour zones, CUSTOM_RAIL
conversation, -5 V sign, 50% questions) and reported ONE new defect:

In a netlist where VIN and VIN-SENSE are two separate nets, the
sentence "VIN-SENSE is 2 volts" registered as VIN = 2 V and the
assistant warned about a droop on VIN — while the explicit
`rail check VIN-SENSE 2` picked the right net.

Root cause: the rail-mention finder's pseudo word boundary did not
treat '-' as an identifier character, so the built-in "vin" alias fired
INSIDE "vin-sense", and the extra-rails overlap rule (built-in first)
then dropped the longer full-name mention. Fix (as the reviewer
specified): full-name matching takes priority over partial matching —
the boundary is now hyphen-aware on both sides, and candidate mentions
from built-in aliases AND case net names are merged longest-span-first,
so a longer exact net name always beats a shorter partial match over
the same characters.
"""
from __future__ import annotations

from eda import case_management as CM
from eda import conversation as CONV
from eda.cli import dispatch

VIN_DECK = ("VIN bench deck\nV1 VIN 0 19.4\nR0 VIN VIN-SENSE 0.1\n"
            "R1 VIN-SENSE 0 100\n.op\n.end\n")


def _attach_vin(tmp_path):
    deck = tmp_path / "vin.cir"
    deck.write_text(VIN_DECK, encoding="utf-8")
    c = CM.create_case("vin")
    CM.set_active_case(c.id)
    assert "attached" in dispatch(f'case netlist "{deck}"').lower()
    return c


def test_full_net_name_beats_partial_match(tmp_app, tmp_path):
    """The round-9 repro: VIN-SENSE must never register to VIN."""
    c = _attach_vin(tmp_path)
    nets = CONV._case_net_names(c.id)
    assert "VIN" in nets and "VIN-SENSE" in nets
    meas = CONV.parse_measurements("VIN-SENSE is 2 volts", extra_rails=nets)
    assert len(meas) == 1, meas
    assert meas[0]["rail"] == "VIN-SENSE", meas
    assert meas[0]["value"] == 2.0 and meas[0]["unit"] == "V"


def test_plain_vin_still_matches(tmp_app, tmp_path):
    c = _attach_vin(tmp_path)
    nets = CONV._case_net_names(c.id)
    meas = CONV.parse_measurements("VIN is 19.4 volts", extra_rails=nets)
    assert len(meas) == 1 and meas[0]["rail"] == "VIN"
    assert meas[0]["value"] == 19.4


def test_both_nets_in_one_sentence(tmp_app, tmp_path):
    """'VIN 19.4 and VIN-SENSE 2' — two readings, each on its own net."""
    c = _attach_vin(tmp_path)
    nets = CONV._case_net_names(c.id)
    meas = CONV.parse_measurements("VIN 19.4 and VIN-SENSE 2",
                                   extra_rails=nets)
    got = {m["rail"]: m["value"] for m in meas}
    assert got == {"VIN": 19.4, "VIN-SENSE": 2.0}, meas


def test_persian_sentence_is_refused_not_interpreted(tmp_app, tmp_path):
    """v1.1.15 (round-10): Persian input is not processed — nothing is
    recorded, an English refusal is returned (by product decision the
    whole Persian parsing layer is gone; see test_v1115_fixes.py)."""
    c = _attach_vin(tmp_path)
    nets = CONV._case_net_names(c.id)
    meas = CONV.parse_measurements("ولتاژ VIN-SENSE دو ولت است",
                                   extra_rails=nets)
    assert meas == []                    # never interpreted
    reply, info = CONV.reply(c.id, "ولتاژ VIN-SENSE دو ولت است")
    assert info["persian_refused"] is True
    assert "not supported" in reply
    from eda import measurements as M
    assert len(M.list_for(c.id)) == 0     # nothing persisted


def test_conversation_reply_uses_right_net(tmp_app, tmp_path):
    """End-to-end turn: no false droop warning on VIN; parts listed."""
    c = _attach_vin(tmp_path)
    reply, _ = CONV.reply(c.id, "VIN-SENSE is 2 volts")
    assert "VIN-SENSE" in reply and "2.0" in reply
    assert "droop" not in reply.lower()          # the old wrong verdict
    assert "R0" in reply or "R1" in reply        # parts on the real net


def test_boundary_is_hyphen_aware_for_builtin_aliases(tmp_app):
    """The finder itself: 'vin' must not fire inside 'vin-sense'."""
    spans = CONV._find_rail_mentions(CONV.normalize_text("VIN-SENSE is 2"))
    assert all(canon != "VIN" for canon, _s, _e in spans), spans
    spans2 = CONV._find_rail_mentions(CONV.normalize_text("VIN is 19"))
    assert any(canon == "VIN" for canon, _s, _e in spans2)


def test_rail_check_still_resolves_exact_net(tmp_app, tmp_path):
    """The explicit path the reviewer used as the correct reference."""
    from eda import board_assist as BA
    c = _attach_vin(tmp_path)
    out = BA.check_input(c.id, "VIN-SENSE", "2 v")
    assert "VIN-SENSE" in out

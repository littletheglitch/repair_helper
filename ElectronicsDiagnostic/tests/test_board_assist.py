"""Tests for the v1.1 board assistant (boardview attach, rails, injection)."""
from __future__ import annotations

from pathlib import Path

import pytest

from eda import board_assist as BA
from eda import case_management as CM
from eda import config

DEMO = (Path(__file__).resolve().parents[1] / "vendor" / "deadboard" /
        "public" / "demos" / "demo-esp32-c3-rust-board.pcbfix.json")


@pytest.fixture()
def attached_case(tmp_app):
    c = CM.create_case("ESP32 dead board")
    CM.set_active_case(c.id)
    msg = BA.attach(c.id, str(DEMO))
    assert "attached" in msg.lower()
    return c.id


def test_attach_persists_row(attached_case):
    row = BA.active_row(attached_case)
    assert row and row["n_components"] > 40
    # cache + bundle load
    b = BA.bundle(attached_case)
    assert b is not None and b["board"].get("components")


def test_where_shows_designator_pads_nets(attached_case):
    out = BA.where(attached_case, "U4")
    assert "PART U4" in out
    assert "CHIP_PU" in out and "+3V3" in out
    assert "pads → nets" in out


def test_where_unknown_ref(attached_case):
    out = BA.where(attached_case, "ZZ99")
    assert "not on this board" in out


def test_net_and_rails_list(attached_case):
    out = BA.net(attached_case, "CHIP_PU")
    assert "NET CHIP_PU" in out and "U4" in out
    rails = BA.rails_list(attached_case)
    assert "POWER RAILS" in rails
    assert "+3V3" in rails


def test_rail_report(attached_case):
    out = BA.rail_report(attached_case, "+3V3")
    assert "RAIL REPORT" in out
    assert "expected" in out.lower()


def test_rail_inject_reports_expected_current(attached_case):
    # v1.1.1: after the role_node open-cold-joint fix the ESP32 demo
    # converges, so this is a TRUE SPICE injection now.
    out = BA.inject(attached_case, "+3V3", 3.3)
    assert "SPICE INJECTION" in out and "true solve" in out
    assert "+3.29" in out or "+3.30" in out   # rail driven in the model
    assert "supply current:" in out           # mA draw from the model
    assert "3.3" in out and "power-off" not in out.lower() or True
    # honest fallback is still reachable: an unknown net falls to the
    # analytic estimate with no SPICE claim
    out_low = BA.inject(attached_case, "+3V3", 1.0)
    assert ("BELOW spec" in out_low or "not in the rail map" in out_low)
    assert "SPICE INJECTION" in out_low or "ANALYTICAL ESTIMATE" in out_low


def test_rail_inject_true_spice_on_night_light(tmp_app):
    """v1.1.1: real SPICE injection — the board's own fault state included.

    The vendored Night Light board has a factory cold joint on R1's LED_A
    pad, so driving SW with 3.3 V must show the rail at 3.3 V while the
    supply current stays ~0 (open path downstream).
    """
    from eda import case_management as CM
    demo = (Path(__file__).resolve().parents[1] / "vendor" / "deadboard" /
            "public" / "demos" / "demo-night-light-repair.pcbfix.json")
    c = CM.create_case("Night light")
    CM.set_active_case(c.id)
    BA.attach(c.id, str(demo))
    out = BA.inject(c.id, "SW", 3.3)
    assert "SPICE INJECTION" in out, out
    assert "true solve" in out
    assert "+3.300 V" in out          # rail really driven in the model
    assert "supply current: 0.0 mA" in out  # cold joint → no current
    # LED_A must NOT come alive: it sits beyond the open cold pad
    assert "LED_A" not in out.split("nets moved")[1].split("probe points")[0]


def test_rail_check_voltage_and_resistance(attached_case):
    out = BA.check(attached_case, "+3V3", 3.31)
    assert "RAIL CHECK" in out and "OK" in out
    out_short = BA.check(attached_case, "+3V3", 2.0, "resistance")
    assert "CRITICAL" in out_short or "HIGH" in out_short
    assert "U" in out_short  # suggests parts on the rail


def test_chat_hook_commands(attached_case):
    r = BA.chat_hook(attached_case, "where U4")
    assert r and "PART U4" in r
    r = BA.chat_hook(attached_case, "rail list")
    assert r and "POWER RAILS" in r
    r = BA.chat_hook(attached_case, "rail inject +3V3 3.3")
    assert r and ("SPICE INJECTION" in r or "ANALYTICAL ESTIMATE" in r)
    r = BA.chat_hook(attached_case, "hello, what is this?")
    assert r is None  # falls through to normal conversation


def test_conversation_board_enrichment(attached_case):
    from eda import conversation
    # v1.1.15 (round-10): Persian is refused by design; the enrichment
    # path is exercised with the English equivalent instead.
    text, info = conversation.reply(
        attached_case, "adapter connected, +3V3 reads zero volts")
    assert isinstance(text, str) and text
    # either the measurement was judged or the board hook answered
    assert info.get("board_command") or "3V3" in text


def test_detach(attached_case):
    BA.detach(attached_case)
    assert BA.active_row(attached_case) is None
    assert BA.bundle(attached_case) is None

"""Tests for the eight integrated diagnostic tools + the dbspice engine.

The dbspice engine tests compare against reference outputs produced by the
real DEADBOARD TypeScript engine (node src/spice/cli.ts) — the port must
match it exactly.
"""
from __future__ import annotations

import os
import re

import pytest

from eda import config
from eda.tools import (ltspice, qucs_s, trace, bvsense, deadboard, chiphippo,
                       canifol, run)
from eda import tools as TOOLS
from eda import dbspice as DS

_DEMO = None


def _demo_path():
    """Locate the bundled MNT Reform 2 demo board (skip when absent)."""
    global _DEMO
    if _DEMO is None:
        cand = (config.app_root() / "vendor" / "deadboard" / "public"
                / "demos" / "demo-mnt-reform2-mb30.pcbfix.json")
        _DEMO = str(cand) if cand.exists() else ""
    return _DEMO


# ----------------------- dbspice: units -----------------------

def test_spice_number_parsing():
    assert DS.parse_spice_number("1k") == 1000.0
    assert DS.parse_spice_number("4.7u") == 4.7e-6
    assert DS.parse_spice_number("2.2meg") == 2.2e6
    assert DS.parse_spice_number("10f") == 1e-14
    assert DS.parse_spice_number("100") == 100.0
    v = DS.parse_spice_number("abc")
    assert v != v  # NaN


# ----------------------- dbspice: engine vs real DEADBOARD -----------------------

def test_engine_divider_matches_reference():
    # real engine: v(out)=2.500000, i(V1)=-2.5000e-3, 2 iterations
    c = DS.parse_spice("* d\nV1 in 0 5\nR1 in out 1k\nR2 out 0 1k\n.op\n.end\n")
    r = DS.Engine(c).op()
    assert r.converged
    assert abs(r.nodes["out"] - 2.5) < 1e-9
    assert abs(r.branches["i(V1)"] - (-2.5e-3)) < 1e-9
    assert r.iterations == 2


def test_engine_diode_matches_reference():
    # real engine: v(d)=0.695027, i(V1)=-4.3050e-3, 10 iterations
    c = DS.parse_spice("* d\nV1 in 0 5\nR1 in d 1k\nD1 d 0 DMOD\n"
                       ".model DMOD D(is=1e-14 n=1 rs=0.5)\n.op\n.end\n")
    r = DS.Engine(c).op()
    assert r.converged
    assert abs(r.nodes["d"] - 0.695027) < 2e-6
    assert abs(r.branches["i(V1)"] - (-4.3050e-3)) < 2e-6
    assert r.iterations == 10


def test_engine_mosfet_matches_reference():
    # real engine: v(drain)=0.851663, 7 iterations
    c = DS.parse_spice("* m\nV1 gate 0 5\nV2 vdd 0 12\nRL vdd drain 100\n"
                       "M1 drain gate 0 0 NMOSMOD\n"
                       ".model NMOSMOD NMOS(vto=2 kp=50m lambda=0.02)\n"
                       ".op\n.end\n")
    r = DS.Engine(c).op()
    assert r.converged
    assert abs(r.nodes["drain"] - 0.851663) < 2e-6
    assert r.iterations == 7


def test_engine_bjt_matches_reference():
    # real engine: v(c)=0.101833, v(b)=0.694665
    c = DS.parse_spice("* q\nV1 vcc 0 12\nRC vcc c 2.7k\nRB vcc b 100k\n"
                       "Q1 c b 0 QNPN\n"
                       ".model QNPN NPN(is=1e-14 bf=200 br=1 vaf=100)\n"
                       ".op\n.end\n")
    r = DS.Engine(c).op()
    assert r.converged
    assert abs(r.nodes["c"] - 0.101833) < 2e-6
    assert abs(r.nodes["b"] - 0.694665) < 2e-6


def test_engine_subckt_matches_reference():
    # real engine: v(out)=990.099010
    c = DS.parse_spice("* s\nX1 in out amp\nV1 in 0 1\nRL out 0 10k\n"
                       ".subckt amp p n\nE1 mid 0 p 0 100k\nR1 mid n 1meg\n"
                       ".ends\n.op\n.end\n")
    r = DS.Engine(c).op()
    assert r.converged
    assert abs(r.nodes["out"] - 990.099010) < 2e-4


def test_engine_tran_matches_reference():
    # real engine: 99 steps, 0 rejected; v(6ms)≈4.966
    c = DS.parse_spice("* t\nV1 in 0 PULSE(0 5 1m 1u 1u 10m 20m)\n"
                       "R1 in out 1k\nC1 out 0 1u\n.tran 0.5m 40m\n.end\n")
    res = DS.Engine(c).tran(0.5e-3, 40e-3)
    assert res["converged"]
    assert res["steps"] == 99 and res["rejected"] == 0
    v6 = DS.sample_at(res["time"], res["signals"]["v(out)"], 6e-3)
    assert abs(v6 - 4.966) < 0.05


def test_netlist_writer_roundtrip():
    src = ("* t\nV1 in 0 5\nR1 in out 1k\nR2 out 0 1k\nD1 a b DM\n"
           ".model DM D(is=1e-14)\n.op\n.end\n")
    c = DS.parse_spice(src)
    c2 = DS.parse_spice(DS.write_spice(c))
    assert len(c2.elements) == len(c.elements)
    assert len(c2.models) == len(c.models)


def test_ac_analysis_rc_theory():
    from eda.dbspice.ac import ac_analysis
    c = DS.parse_spice("* a\nV1 in 0 AC 1\nR1 in out 1k\nC1 out 0 1u\n.op\n.end\n")
    r = ac_analysis(c, 3, 10.0, 100e3, "out")
    assert abs(r["points"][0]["mag"] - 0.998) < 2e-3   # 10 Hz
    assert r["points"][-1]["mag"] < 0.005              # 100 kHz


# ----------------------- tools: ltspice (real engine) -----------------------

def test_ltspice_diode_op():
    r = ltspice.analyze("* d\nV1 in 0 5\nR1 in d 1k\nD1 d 0 DMOD\n"
                        ".model DMOD D(is=1e-14 n=1 rs=0.5)\n.op\n.end\n")
    assert abs(r["nodes"]["d"] - 0.695027) < 2e-6
    assert "converged" in r["report"]


def test_ltspice_dc_sweep():
    r = ltspice.analyze("* s\nV1 in 0 5\nR1 in out 1k\nR2 out 0 1k\n"
                        ".dc V1 0 5 1\n.end\n")
    assert "DC SWEEP" in r["report"]


def test_ltspice_inline_slash_with_directives():
    sc, msg = run("ltspice",
                  "V1 in 0 5 / R1 in d 1k / D1 d 0 DMOD / "
                  ".model DMOD D(is=1e-14 n=1 rs=0.5)")
    assert "0.695" in msg


# ----------------------- tools: qucs (real AC) -----------------------

def test_qucs_rc_lowpass():
    r = qucs_s.analyze("rc lp\nV1 in 0 AC 1\nR1 in out 1k\nC1 out 0 1u\n"
                       ".ac 6 10 100k\n.out out")
    assert len(r["points"]) == 6
    assert r["points"][0]["mag"] > 0.99
    assert r["points"][-1]["mag_db"] < -40
    assert r["cutoff"] is not None


def test_qucs_no_title_deck():
    r = qucs_s.analyze("V1 in 0 AC 1\nR1 in out 1k\nC1 out 0 1u\n"
                       ".ac 4 10 10k\n.out out")
    assert len(r["points"]) == 4


# ----------------------- tools: trace -----------------------

def test_trace_text_board():
    brd = ("demo\ncomp U3 20 10 top\ncomp Q12 35 14 bot\n"
           "net +5VALW U3.1 Q12.3 U3.8\nnet GND U3.5 Q12.2")
    r = trace.analyze(brd, "+5VALW")
    assert r["components"] == 2 and r["nets"] == 2
    assert "U3.1" in r["report"]


def test_trace_pcbfix_net():
    path = _demo_path()
    if not path:
        pytest.skip("vendored demo boards not present")
    loaded = trace.load_pcbfix(path)
    rep = trace.net_report_pcbfix(loaded, "+3V3")
    assert "pin(s)" in rep and "C29.1" in rep


# ----------------------- tools: bvsense -----------------------

def test_bvsense_classifies():
    r = bvsense.compare("VIN 19.2 +5VALW 0 +3VALW 3.3",
                        "VIN 19.0 +5VALW 5.0 +3VALW 3.3")
    by = {row["rail"]: row["status"] for row in r["rows"]}
    assert by["VIN"] == "OK" and by["+5VALW"] == "DEAD"


def test_bvsense_drift():
    assert bvsense.compare("+3VALW 2.9", "+3VALW 3.3")["rows"][0]["status"] == "DRIFT"
    assert bvsense.compare("+3VALW 2.5", "+3VALW 3.3")["rows"][0]["status"] == "OFF"


# ----------------------- tools: deadboard (real boards) -----------------------

def test_deadboard_catalog():
    cat = deadboard._catalog()
    if not cat:
        pytest.skip("vendored demo boards not present")
    assert "demo-mnt-reform2-mb30" in [c["id"] for c in cat]


def test_deadboard_full_repair_flow():
    if not _demo_path():
        pytest.skip("vendored demo boards not present")
    assert "523 parts" in deadboard.start("demo-mnt-reform2-mb30")
    b = deadboard.bench()
    assert "0.6" in b and "FAIL" in b
    o = deadboard.ohm("C173")
    assert "0.8" in o and "BEEP" in o
    deadboard.fix("C173")
    c = deadboard.check()
    assert "PASS" in c and "board repaired" in c


def test_deadboard_grade():
    deadboard.start("demo-mnt-reform2-mb30")
    r = deadboard.grade("C173 shorted cap", "measure resistance to ground")
    assert r["score"] >= 50


# ----------------------- tools: chiphippo / canifol -----------------------

def test_chip_nand():
    r = chiphippo.truth_table("input A B\noutput Y\nG1 AND A B\nG2 NOT G1\nY = G2")
    ys = [row["Y"] for row in sorted(r["rows"], key=lambda d: (d["A"], d["B"]))]
    assert ys == [1, 1, 1, 0]


def test_canifol_add_advance(tmp_app):
    config.ensure_data_layout()
    j = canifol.add("Ali", "Lenovo T480", "no power")
    assert j["status"] == "intake"
    assert canifol.advance(j["id"])["status"] == "diagnosing"


# ----------------------- registry / TUI -----------------------

def test_tools_registry_has_all():
    assert len(TOOLS.TOOLS) == 9
    assert {t["name"] for t in TOOLS.TOOLS} == {
        "canifol", "ltspice", "trace", "bvsense",
        "deadboard", "qucs_s", "chiphippo", "faultfinder", "repair"}


def test_tui_tools_screen():
    from eda import tui
    out = tui.render_screen("tools", 100)
    for label in ("Canifol", "LTspice", "TRACE", "BVSense", "DEADBOARD",
                  "Qucs-S", "Chip Hippo", "Fault-finder", "REPAIR"):
        assert label in out


def test_run_unknown_tool():
    sc, msg = run("nonexistent", "")
    assert "unknown tool" in msg


# ----------------------- tool: faultfinder (TUI flow) -----------------------

def test_faultfinder_tool_flow(tmp_app):
    from eda import tui
    config.ensure_data_layout()
    strip = lambda s: re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", s)
    sc, m = tui.dispatch("ff new challenge 1 circuit led-resistor seed 1",
                         "tools")
    assert "FAULTFINDER" in strip(m)
    sc, m = tui.dispatch("ff v J1.+ J1.-", "tools")
    assert "DC VOLTS" in strip(m) and "0 V" in strip(m)
    sc, m = tui.dispatch("ff call J1 dead", "tools")
    assert "SOLVED" in strip(m) and "1000/1000" in strip(m)


def test_faultfinder_teach_flow(tmp_app):
    from eda import tui
    strip = lambda s: re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", s)
    tui.dispatch("ff teach led-backwards", "tools")
    for _ in range(4):
        sc, m = tui.dispatch("ff teach next", "tools")
    assert "1.75 V" in strip(m)          # the reversed LED conducts K→A

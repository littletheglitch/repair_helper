"""Tests for edaff — the fault-finding trainer port (engine + game)."""
from __future__ import annotations

import math

import pytest

from eda.edaff import library as L
from eda.edaff.en import parse, fmt, spice
from eda.edaff.model import model, build_netlist
from eda.edaff.sim import dc_op, transient, ac_sweep, currents, SimError
from eda.edaff.faults import faults, inject, KINDS
from eda.edaff.meter import (Sim, measure, resistance, diode_test,
                             volts, good_sim, evaluate)
from eda.edaff.game import (new_game, judge, score, record, expert_path,
                            voltage_table, scenario_game, step_readings,
                            complaint, PAR, empty_progress)
from eda.edaff.pcb import route, pcb_connectivity, board_faults


# ---------------- EN ----------------

def test_en_parse():
    assert parse("4k7") == 4700.0
    assert parse("2.2µ") == 2.2e-6
    assert parse("1M") == 1e6
    assert parse("10mA") == 0.01
    assert parse("3V3") == 3.3
    assert parse("1meg") == 1e6
    assert parse("100") == 100.0


def test_en_fmt():
    assert fmt(9.0, "V", 3) == "9 V"
    assert fmt(1.9022160337263354, "V", 3) == "1.9 V"
    assert fmt(2200.0, "Ω", 3) == "2.2 kΩ"
    assert spice(4700) == "4.7k"
    assert spice(1e-6) == "1u"


# ---------------- library ----------------

def test_all_81_circuits_load():
    cs = L.list_circuits()
    assert len(cs) == 81
    groups = {c["group"] for c in cs}
    assert len(groups) == 11


def test_circuit_validation():
    for c in L.list_circuits():
        assert not L.validate(c), f"{c['id']} invalid"


# ---------------- model + solver ----------------

def test_led_resistor_dc():
    c = L.get("led-resistor")
    M = model(c)
    net = build_netlist(M)
    op = dc_op(net)
    cur = currents(net, op.x, {"mode": "dc"})
    assert abs(cur["R1"] - 0.0104) < 0.0005   # ~10 mA
    # the good circuit's own expectations pass
    r = L.simulate(c, net)
    for chk in L.checks(c, r):
        assert chk["ok"], f"{c['id']}: {chk['why']}"


def test_voltage_divider_dc():
    c = L.get("voltage-divider")
    M = model(c)
    net = build_netlist(M)
    op = dc_op(net)
    pn = L.pin_nets(c)
    v = op.x[net.node(pn["R1.2"]) - 1]
    r1 = parse(next(p for p in c["parts"] if p["ref"] == "R1")["value"])
    r2 = parse(next(p for p in c["parts"] if p["ref"] == "R2")["value"])
    rl = parse(str(next(p for p in c["parts"]
                        if p.get("sim") and "r" in p["sim"])["sim"]["r"]))
    vin = 9.0
    expect = vin * (r2 * rl / (r2 + rl)) / (r1 + r2 * rl / (r2 + rl))
    assert abs(v - expect) < 1e-6   # gmin + solver round-off
    # and the circuit's own stated expectation (no load, 1 % tolerance)
    r = L.simulate(c, net)
    for chk in L.checks(c, r):
        assert chk["ok"], f"{c['id']}: {chk['why']}"


def test_555_transient_oscillates():
    c = L.get("555-astable-led")
    M = model(c)
    net = build_netlist(M)
    r = L.simulate(c, net)
    assert r["tran"] is not None
    for chk in L.checks(c, r):
        assert chk["ok"], f"{c['id']}: {chk['why']}"


def test_ac_sweep_runs():
    c = next(x for x in L.list_circuits()
             if (x.get("analysis") or {}).get("fstart"))
    M = model(c)
    r = L.simulate(c, build_netlist(M))
    assert r["ac"] is not None and len(r["ac"]["f"]) > 3


# ---------------- faults + game ----------------

def test_fault_catalog_covers_part_kinds():
    c = L.get("led-resistor")
    fs = faults(c, "pcb")
    ids = {f["id"] for f in fs}
    assert "R1:open" in ids and "R1:short" in ids
    assert "D1:reversed" in ids and "D1:open" in ids
    assert "J1:dead:J1" in ids        # a supply fault carries its unit key
    assert any(f["kind"] == "bridge" for f in fs)
    assert any(f["kind"] == "track" for f in fs)


def test_inject_reversed_led():
    c = L.get("led-resistor")
    M0 = model(c)
    M = inject(M0, {"kind": "reversed", "ref": "D1"})
    u = next(u for u in M.units if u.ref == "D1")
    # the unit's pins now sit on each other's pads
    assert u.internal == {0: "GND", 1: "LED_A"}


def test_new_game_deals_visible_fault():
    g = new_game({"circuit": "led-resistor", "build": "pcb",
                  "fault": "D1:reversed", "seed": 1})
    assert g["fault"]["ref"] == "D1"
    assert g["diffs"] and g["symptoms"]
    assert "doesn't light" in complaint(g)


def test_judge_right_and_wrong():
    g = new_game({"circuit": "led-resistor", "build": "pcb",
                  "fault": "D1:reversed", "seed": 1})
    assert judge(g, {"ref": "D1", "kind": "reversed"})["ok"]
    assert judge(g, {"ref": "R1", "kind": "reversed"}) == \
        {"ok": False, "part": False}
    assert judge(g, {"ref": "D1", "kind": "open"}) == \
        {"ok": False, "part": True}


def test_scoring():
    assert score(3, 0) == 1000
    assert score(1, 0) == 1000          # at or under par
    assert score(4, 0) == round(1000 * 0.92)
    assert score(3, 1) == 600
    assert score(3, 0, "practice") == 500
    assert score(3, 0, "teach") == 0
    assert score(3, 0, solved=False) == 0


def test_record_progress():
    p = empty_progress()
    p = record(p, {"circuit": "led-resistor", "kind": "reversed",
                   "solved": True, "probes": 4, "time": 5, "points": 800,
                   "mode": "challenge"})
    assert p["played"] == 1 and p["solved"] == 1 and p["points"] == 800
    assert p["byCircuit"]["led-resistor"]["best"] == 800


def test_expert_path_and_voltage_table():
    g = new_game({"circuit": "led-resistor", "build": "pcb",
                  "fault": "D1:reversed", "seed": 1})
    steps = expert_path(g)
    assert any("supply" in s.lower() for s in steps)
    assert g["fault"]["desc"]          # the reveal exists
    table = voltage_table(g)
    assert any(t["wrong"] for t in table)


# ---------------- PCB ----------------

def test_route_and_connectivity():
    c = L.get("led-resistor")
    R = route(c)
    assert not R["unrouted"]
    conn = pcb_connectivity(c, R)
    assert conn["R1.1"] == conn["J1.+"]
    assert conn["R1.2"] == conn["D1.A"]
    assert conn["D1.K"] == conn["J1.-"]
    assert conn["R1.1"] != conn["R1.2"]


def test_board_faults_generated():
    bf = board_faults(L.get("led-resistor"))
    kinds = {f["kind"] for f in bf}
    assert "bridge" in kinds and "track" in kinds


# ---------------- teach-me ----------------

def test_teach_me_scenarios():
    for s in ("led-backwards", "bjt-open-base", "555-dry-cap"):
        g = scenario_game(s)
        assert g is not None, s
        for step in g["scenario"]["steps"]:
            if not step.get("measure"):
                continue
            rd = step_readings(g, step)
            assert rd is not None and rd["r"], s
            assert "{r}" in step["after"]


def test_teach_me_led_readings():
    g = scenario_game("led-backwards")
    rds = [step_readings(g, st) for st in g["scenario"]["steps"]]
    # step 1: the battery is fine
    assert "9 V" in rds[0]["r"]
    # step 4: reversed — cathode-to-anode conducts (~1.75 V)
    assert "1.75" in rds[3]["r"] or "1.7" in rds[3]["r"]


# ---------------- meter edge cases ----------------

def test_ohms_open_and_short():
    g = new_game({"circuit": "led-resistor", "build": "pcb",
                  "fault": "R1:open", "seed": 1})
    m = measure(g, {"mode": "ohms", "red": "R1.1", "black": "R1.2"})
    assert math.isinf(m["value"]) and m["text"] == "OL"
    g2 = new_game({"circuit": "led-resistor", "build": "pcb",
                   "fault": "R1:short", "seed": 1})
    m2 = measure(g2, {"mode": "ohms", "red": "R1.1", "black": "R1.2"})
    assert abs(m2["value"] - 0.05) < 0.01


def test_continuity_beeps_on_short():
    g = new_game({"circuit": "led-resistor", "build": "pcb",
                  "fault": "R1:short", "seed": 1})
    m = measure(g, {"mode": "cont", "red": "R1.1", "black": "R1.2"})
    assert m["beep"] and "beep" in m["text"]


def test_diode_test_good_led():
    c = L.get("led-resistor")
    M = model(c)
    v = diode_test(M, "D1.A", "D1.K")
    assert 1.5 < v < 2.2              # a red LED's forward drop
    r = diode_test(M, "D1.K", "D1.A")
    assert math.isinf(r)               # and OL the other way

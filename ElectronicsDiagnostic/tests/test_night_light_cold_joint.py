"""Night Light cold-joint regression (v1.1.1).

The deadboard starter-kit "Night light" board ships with a FACTORY cold
joint on R1 (pad 2, no ``coldOhms`` entry). Before the fix,
``board.role_node`` returned ``None`` for that pad (``cold_joint_node``
returns None when no joint resistance is declared), so the solver was
handed ``R1 ['SW', None]`` and crashed with
``AttributeError: 'NoneType' object has no attribute 'lower'`` — even
without any injected fault.

Contract after the fix: a cold joint WITH a declared resistance models a
joint resistor; a cold joint WITHOUT one is a pure OPEN pad and floats
it (exactly what ``pad_node`` already did and what the module docstring
promises: "cold joints float their pad").
"""
from __future__ import annotations

from pathlib import Path

import pytest

from eda.dbspice.pcbfix import load_file
from eda.dbspice.solver import solve_board

NIGHT_LIGHT = (Path(__file__).resolve().parents[1] / "vendor" / "deadboard"
               / "public" / "demos" / "demo-night-light-repair.pcbfix.json")


def _element_terminals(circuit) -> list:
    return [n for e in circuit.elements for n in e.n]


def _pad(name: str, net: str, x: float) -> dict:
    """Minimal real-shaped pad (connectivity needs geometry)."""
    return {"name": name, "net": net, "at": [x, 0.0], "size": [1.0, 1.0],
            "rot": 0, "shape": "roundrect", "layers": "FB"}


def test_night_light_factory_cold_joint_solves_without_crash():
    """Golden solve of the shipped board must not crash or return None nodes."""
    sc = load_file(str(NIGHT_LIGHT))
    bs = solve_board(sc["board"], {"powerState": "S0"})
    assert bs.op.converged, "Night Light golden solve did not converge"
    terms = _element_terminals(bs.netlist.circuit)
    assert all(t is not None for t in terms), \
        "solver received a None node (cold joint not modeled as open)"
    # R1's cold pad (LED_A side, no coldOhms) must float as an open pad,
    # not carry the LED_A net
    r1 = next(e for e in bs.netlist.circuit.elements
              if e.kind == "R" and e.name.upper().startswith("R1"))
    nc_nodes = [n for n in r1.n if str(n).startswith("NC_")]
    assert len(nc_nodes) == 1, f"R1 nodes {r1.n}: cold pad not floating"
    # sanity of the scenario: LED stays dark
    assert abs(bs.op.nodes.get("LED_A", 0.0)) < 0.5


def test_cold_joint_without_ohms_is_open_circuit():
    """A minimal cold-joint board (no coldOhms) must model an OPEN pad."""
    board = {
        "w": 20, "h": 10, "thickness": 1.6, "color": "green",
        "components": [
            {"ref": "BT1", "kind": "battery", "value": 3.0, "at": [0, 0],
             "pins": {"+": "+", "-": "-"},
             "pads": [_pad("+", "VBAT", 0), _pad("-", "GND", 3)],
             "state": {"populated": True}},
            {"ref": "R1", "kind": "resistor", "value": 1000, "at": [0, 0],
             "pins": {"1": "1", "2": "2"},
             "pads": [_pad("1", "VBAT", 6), _pad("2", "LED_A", 9)],
             "state": {"populated": True, "reversed": False, "burnt": False,
                        "cold": [1]}},
        ],
        "traces": [], "vias": [], "blobs": [], "jumpers": [], "zones": [],
        "silk": [], "texts": [], "hiddenCopperNets": [],
    }
    bs = solve_board(board, {"powerState": "S0"})
    assert bs.op.converged
    terms = _element_terminals(bs.netlist.circuit)
    assert all(t is not None for t in terms)
    r1 = next(e for e in bs.netlist.circuit.elements
              if e.kind == "R" and e.name.upper().startswith("R1"))
    assert any(str(n).startswith("NC_") for n in r1.n), \
        f"R1 nodes {r1.n}: open cold pad did not float"


def test_cold_joint_with_ohms_still_models_joint_resistor():
    """A declared coldOhms value must keep the explicit R_COLD element."""
    board = {
        "w": 20, "h": 10, "thickness": 1.6, "color": "green",
        "components": [
            {"ref": "BT1", "kind": "battery", "value": 3.0, "at": [0, 0],
             "pins": {"+": "+", "-": "-"},
             "pads": [_pad("+", "VBAT", 0), _pad("-", "GND", 3)],
             "state": {"populated": True}},
            {"ref": "R1", "kind": "resistor", "value": 1000, "at": [0, 0],
             "pins": {"1": "1", "2": "2"},
             "pads": [_pad("1", "VBAT", 6), _pad("2", "LED_A", 9)],
             "state": {"populated": True, "reversed": False, "burnt": False,
                        "cold": [1], "coldOhms": {"1": 4.7}}},
        ],
        "traces": [], "vias": [], "blobs": [], "jumpers": [], "zones": [],
        "silk": [], "texts": [], "hiddenCopperNets": [],
    }
    bs = solve_board(board, {"powerState": "S0"})
    assert bs.op.converged
    cold_r = [e for e in bs.netlist.circuit.elements
              if "COLD" in e.name.upper()]
    assert cold_r, "declared coldOhms no longer models a joint resistor"
    assert any(abs((e.value or 0) - 4.7) < 1e-9 for e in cold_r)


def test_repair_bench_night_light_end_to_end(tmp_app, capsys):
    """The repair bench loads, benches and probes the Night Light board."""
    from eda.tools import repair_scenario as RS
    RS.load(str(NIGHT_LIGHT))
    bench = RS.bench()
    assert "golden solve failed" not in bench
    assert "faulty solve failed" not in bench
    assert "REPAIR · BENCH" in bench
    probe = RS.probe("R1", "1")
    assert probe and "R1" in probe
    status = RS.status()
    assert "Night light" in status or "injected" in status

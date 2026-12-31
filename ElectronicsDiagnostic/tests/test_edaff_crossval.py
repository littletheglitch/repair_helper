"""Cross-validation: the Python port vs the original engine (node).

Runs the original ffcore.js through node for the same circuit/fault/
measurement and compares readings, complaint text and the offered-fault
list. Skipped automatically when node or the bundle is unavailable.
"""
from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from eda.edaff import library as L
from eda.edaff.game import new_game, complaint
from eda.edaff.meter import measure, evaluate

NODE = "node"
HARNESS = "/home/z/my-project/scripts/ff_validate.cjs"


def _run_js(circuit, fault, mode, red=None, black=None):
    args = [NODE, HARNESS, circuit, fault, mode]
    if red:
        args.append(red)
    if black:
        args.append(black)
    try:
        p = subprocess.run(args, capture_output=True, text=True,
                           timeout=120)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if p.returncode != 0:
        return None
    return json.loads(p.stdout)


def _close(a, b, tol=0.02):
    # JSON cannot carry Infinity: the JS side reports None for OL readings
    if b is None:
        return isinstance(a, float) and math.isinf(a)
    if a is None:
        return isinstance(b, float) and math.isinf(b)
    if isinstance(a, float) and math.isinf(a):
        return isinstance(b, float) and math.isinf(b)
    if isinstance(b, float) and math.isinf(b):
        return False
    return abs(a - b) <= tol + 0.02 * max(abs(a), abs(b))


CASES = [
    # (circuit, fault, mode, red, black)
    ("led-resistor", "D1:reversed", "volts", "D1.A", "J1.-"),
    ("led-resistor", "D1:reversed", "diode", "D1.A", "D1.K"),
    ("led-resistor", "D1:reversed", "diode", "D1.K", "D1.A"),
    ("led-resistor", "D1:reversed", "ohms", "R1.1", "R1.2"),
    ("led-resistor", "R1:open", "volts", "D1.A", "J1.-"),
    ("led-resistor", "R1:short", "ohms", "R1.1", "R1.2"),
    ("voltage-divider", "R2:open", "volts", "R1.2", "J1.-"),
    ("voltage-divider", "R1:high", "volts", "R1.2", "J1.-"),
]


@pytest.mark.parametrize("circuit,fault,mode,red,black", CASES)
def test_reading_matches_original(circuit, fault, mode, red, black):
    js = _run_js(circuit, fault, mode, red, black)
    if js is None:
        pytest.skip("original engine unavailable")
    g = new_game({"circuit": circuit, "build": "pcb", "fault": fault,
                  "seed": 1})
    m = measure(g, {"mode": mode, "red": red, "black": black})
    assert _close(m["value"], js["bad"]["value"]), \
        f"{circuit}/{fault}/{mode} {red}-{black}: py={m['value']} js={js['bad']['value']}"
    good = measure({"M": g["good"].M, "r": g["good"]},
                   {"mode": mode, "red": red, "black": black})
    assert _close(good["value"], js["good"]["value"]), \
        f"good circuit: py={good['value']} js={js['good']['value']}"


def test_complaint_matches_original():
    js = _run_js("led-resistor", "D1:reversed", "volts", "D1.A", "J1.-")
    if js is None:
        pytest.skip("original engine unavailable")
    g = new_game({"circuit": "led-resistor", "build": "pcb",
                  "fault": "D1:reversed", "seed": 1})
    assert complaint(g) == js["complaint"]


def test_offered_faults_match_original():
    """The dealing filter (visible + symptomatic) agrees with the original."""
    p = subprocess.run([NODE, HARNESS, "led-resistor", "x", "faults"],
                       capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        pytest.skip("original engine unavailable")
    js = {f["id"]: f["ok"] for f in json.loads(p.stdout)}
    c = L.get("led-resistor")
    from eda.edaff.faults import faults
    mine = {}
    for f in faults(c, "pcb"):
        ev = evaluate(c, f)
        mine[f["id"]] = ev["ok"]
    assert set(js) == set(mine)
    for fid in js:
        assert js[fid] == mine[fid], \
            f"fault {fid}: original offers={js[fid]}, port offers={mine[fid]}"

"""Tests for the REPAIR virtual repair-bench scenario builder."""
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from eda.tools import repair_scenario as R

# A minimal SPICE deck for the schematic path
_SCHEMATIC = """\
LED blinker test
V1 1 0 9
R1 1 2 470
D1 2 0 DIODE
.model DIODE D(Is=1e-15 N=1)
.op
"""

_BOARDVIEW = os.path.join(
    os.path.dirname(__file__), "..", "vendor", "deadboard", "public", "demos",
    "demo-rana-tadpole-v1.pcbfix.json")


@pytest.fixture(autouse=True)
def _clean():
    R._reset()
    yield
    R._reset()


def _schematic_path():
    f = tempfile.NamedTemporaryFile(mode="w", suffix=".cir", delete=False)
    f.write(_SCHEMATIC)
    f.close()
    return f.name


# --- load ---------------------------------------------------------------

def test_load_schematic_detects_kind():
    p = _schematic_path()
    try:
        out = R.load(p)
        assert "schematic loaded" in out
        assert R._SESSION["source"] == "schematic"
        assert R._SESSION["board"] is not None
        assert len(R._SESSION["board"]["components"]) == 3
    finally:
        os.unlink(p)


def test_load_boardview_detects_kind():
    if not os.path.exists(_BOARDVIEW):
        pytest.skip("boardview demo not bundled")
    out = R.load(_BOARDVIEW)
    assert "boardview loaded" in out
    assert R._SESSION["source"] == "boardview"
    assert len(R._SESSION["board"]["components"]) > 10


def test_load_missing_file_reports_error():
    out = R.load("/nonexistent/board.json")
    assert "not found" in out
    assert R._SESSION["board"] is None


# --- inject -------------------------------------------------------------

def test_inject_burnt_schematic():
    p = _schematic_path()
    try:
        R.load(p)
        out = R.inject("R1 burnt")
        assert "burnt on R1" in out
        assert len(R._SESSION["injected"]) == 1
        assert R._SESSION["injected"][0]["kind"] == "burnt"
    finally:
        os.unlink(p)


def test_inject_leak_with_ohms():
    p = _schematic_path()
    try:
        R.load(p)
        out = R.inject("R1 leak 220")
        assert "leak on R1" in out and "220" in out
    finally:
        os.unlink(p)


def test_inject_unknown_kind_returns_help():
    p = _schematic_path()
    try:
        R.load(p)
        out = R.inject("R1 frobnicate")
        assert "unknown fault kind" in out
    finally:
        os.unlink(p)


def test_inject_requires_ref_and_kind():
    p = _schematic_path()
    try:
        R.load(p)
        out = R.inject("R1")
        assert "usage" in out
    finally:
        os.unlink(p)


# --- bench + diagnose + fix (schematic) ---------------------------------

def test_schematic_full_flow_burnt():
    p = _schematic_path()
    try:
        R.load(p)
        R.inject("R1 burnt")
        bench = R.bench()
        assert "BENCH" in bench
        assert R._SESSION["golden"] is not None
        assert R._SESSION["faulty"] is not None
        # burnt R1 → node 2 collapses toward 0 (D1 still conducts a little)
        g2 = R._SESSION["golden"].op.nodes.get("2", 0)
        f2 = R._SESSION["faulty"].op.nodes.get("2", 0)
        assert abs(g2 - f2) > 0.05
        # diagnose correct
        out = R.diagnose("R1", "burnt")
        assert "CORRECT" in out
        assert R._SESSION["solved"] is True
        # fix restores objectives
        fix = R.fix("R1")
        assert "healthy" in fix or "cleared" in fix
    finally:
        os.unlink(p)


def test_diagnose_wrong_call_increments_counter():
    p = _schematic_path()
    try:
        R.load(p)
        R.inject("R1 burnt")
        R.bench()
        out = R.diagnose("R1", "leak")
        assert "WRONG" in out
        assert R._SESSION["wrong"] == 1
        # then correct
        out2 = R.diagnose("R1", "burnt")
        assert "CORRECT" in out2
    finally:
        os.unlink(p)


def test_random_fault_plants_something():
    p = _schematic_path()
    try:
        R.load(p)
        out = R.random_fault("3")
        # game mode: identity hidden, but exactly one fault is planted
        # in session state (diagnose/solve still score it)
        assert "RANDOM FAULT PLANTED" in out
        assert "fault planted" not in out
        assert len(R._SESSION["injected"]) == 1
    finally:
        os.unlink(p)


def test_solve_reveals_fault():
    p = _schematic_path()
    try:
        R.load(p)
        R.inject("R1 drift 2")
        out = R.solve()
        assert "SOLUTION" in out
        assert "drift" in out
        assert R._SESSION["gave_up"] is True
    finally:
        os.unlink(p)


# --- boardview flow -----------------------------------------------------

def test_boardview_probe_and_fix():
    if not os.path.exists(_BOARDVIEW):
        pytest.skip("boardview demo not bundled")
    R.load(_BOARDVIEW)
    R.inject("C4 leak 100")
    bench = R.bench()
    assert "BENCH" in bench
    # probe should return a voltage or a clear message
    pv = R.probe("C4", "1")
    assert "DMM VDC" in pv or "not found" in pv or "pads:" in pv
    # ohm should show the leak resistance
    ohm = R.ohm("C4", "1", "2")
    assert "DMM Ω" in ohm
    # diagnose correct
    out = R.diagnose("C4", "leak")
    assert "CORRECT" in out


def test_status_when_empty():
    out = R.status()
    assert "no board loaded" in out


def test_help_lists_commands():
    out = R.help_text()
    assert "load" in out and "inject" in out and "diagnose" in out

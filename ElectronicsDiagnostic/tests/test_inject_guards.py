"""Injection guards (v1.1.1 addendum 2).

Regression for the reviewer-reported edge case: `rail inject GND 3.3`
used to print a SPICE INJECTION title with a bogus 33000 mA "hard short"
verdict, although solve_board never added a source to node "0" (ground).

Contract now:
- the solver CONFIRMS an added source via BoardSolve.injected (None =
  nothing added),
- board_assist rejects the ground reference and node-less nets
  explicitly ("INJECTION NOT POSSIBLE"),
- the "SPICE INJECTION" title appears ONLY through that confirmation,
- nets already driven by a stiff source (battery/supply) are labeled as
  source-vs-source conflict instead of "hard short".
"""
from __future__ import annotations

from pathlib import Path

import pytest

from eda import config, database
from eda.dbspice.pcbfix import load_file
from eda.dbspice.solver import solve_board

NIGHT_LIGHT = (Path(__file__).resolve().parents[1] / "vendor" / "deadboard"
               / "public" / "demos" / "demo-night-light-repair.pcbfix.json")


@pytest.fixture(scope="module")
def nl_case():
    tmp = Path(__import__("tempfile").mkdtemp())
    (tmp / "Knowledge").mkdir()
    for f in Path("Knowledge").glob("*.json"):
        (tmp / "Knowledge" / f.name).write_bytes(f.read_bytes())
    old_root = config.app_root
    config.app_root = lambda: tmp
    database._connections.clear()
    database.init_db()
    from eda import board_assist as BA, case_management as CM
    c = CM.create_case("Inject guards")
    CM.set_active_case(c.id)
    BA.attach(c.id, str(NIGHT_LIGHT))
    yield BA, c.id
    config.app_root = old_root
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)


def test_solver_injected_flag_confirms_source():
    sc = load_file(str(NIGHT_LIGHT))
    # ground: no source may be added, injected must be None
    gnd = solve_board(sc["board"], {"powerState": "S0",
                                    "inject": {"net": "GND", "volts": 3.3}})
    assert gnd.injected is None, \
        "solver must NOT claim an injection on the ground net"
    # a real rail: source added and confirmed
    sw = solve_board(sc["board"], {"powerState": "S0",
                                   "inject": {"net": "SW", "volts": 3.3}})
    assert sw.injected and sw.injected["node"] == "SW"
    assert any(e.name == "V_BENCH_INJ" for e in sw.netlist.circuit.elements)
    assert abs(dict(sw.op.nodes).get("SW", 0.0) - 3.3) < 0.05


def test_inject_ground_is_rejected_with_reason(nl_case):
    BA, case_id = nl_case
    out = BA.inject(case_id, "GND", 3.3)
    assert "INJECTION NOT POSSIBLE" in out
    assert "0 V ground reference" in out
    # none of the misleading claims may appear
    assert "SPICE INJECTION" not in out
    assert "33000" not in out
    assert "hard short" not in out
    assert "no source was added to the circuit" in out


def test_inject_spice_title_only_with_source_confirmation(nl_case):
    BA, case_id = nl_case
    out = BA.inject(case_id, "SW", 3.3)
    assert "SPICE INJECTION" in out
    assert "MODEL" in out and "bench measurements" in out
    assert "supply current: 0.0 mA" in out


def test_inject_on_battery_net_warns_instead_of_short_verdict(nl_case):
    BA, case_id = nl_case
    out = BA.inject(case_id, "VBAT", 3.3)
    assert "stiff source" in out and "BT1" in out
    assert "hard short" not in out
    assert "isolate the rail" in out


# --- reviewer pass 3: ground rejection must not depend on convergence ----

def test_inject_ground_rejected_when_base_solve_fails(nl_case, monkeypatch):
    """If the BASE solve does not converge, ground must STILL be rejected
    explicitly ("INJECTION NOT POSSIBLE") — never an ANALYTICAL ESTIMATE
    and never a SPICE claim. Net validation runs before the convergence
    gate (the netlist is built ahead of the numeric solve)."""
    BA, case_id = nl_case
    import eda.dbspice.solver as SOL
    real = SOL.solve_board

    def flaky_base(board, opts=None):
        bs = real(board, opts)
        if not (opts or {}).get("inject"):
            bs.op.converged = False          # simulate failed base solve
        return bs

    monkeypatch.setattr(SOL, "solve_board", flaky_base)
    out = BA.inject(case_id, "GND", 3.3)
    assert "INJECTION NOT POSSIBLE" in out
    assert "0 V ground reference" in out
    assert "ANALYTICAL ESTIMATE" not in out
    assert "SPICE INJECTION" not in out
    assert "hard short" not in out and "33000" not in out


def test_inject_real_net_with_failed_base_falls_back_honestly(nl_case,
                                                              monkeypatch):
    """A real (non-ground) net with a non-converged base solve keeps the
    honest ANALYTICAL ESTIMATE fallback — no SPICE claim either."""
    BA, case_id = nl_case
    import eda.dbspice.solver as SOL
    real = SOL.solve_board

    def flaky_base(board, opts=None):
        bs = real(board, opts)
        if not (opts or {}).get("inject"):
            bs.op.converged = False
        return bs

    monkeypatch.setattr(SOL, "solve_board", flaky_base)
    out = BA.inject(case_id, "SW", 3.3)
    assert "ANALYTICAL ESTIMATE" in out
    assert "SPICE INJECTION" not in out
    assert "not a circuit solution" in out


# --- reviewer pass 4: ground rejection must not depend on the solver
# succeeding at all — a RAISED exception must not skip the name guard ----

def test_inject_ground_rejected_when_solver_raises(nl_case, monkeypatch):
    """If solve_board RAISES (no netlist at all), ground must still be
    rejected explicitly via the semantic ground-name check — never an
    ANALYTICAL ESTIMATE and never a SPICE claim."""
    BA, case_id = nl_case
    import eda.dbspice.solver as SOL

    def boom(board, opts=None):
        raise RuntimeError("engine exploded before building a netlist")

    monkeypatch.setattr(SOL, "solve_board", boom)
    out = BA.inject(case_id, "GND", 3.3)
    assert "INJECTION NOT POSSIBLE" in out
    assert "0 V ground reference" in out
    assert "ANALYTICAL ESTIMATE" not in out
    assert "SPICE INJECTION" not in out
    assert "hard short" not in out and "33000" not in out


def test_inject_real_net_when_solver_raises_falls_back_honestly(nl_case,
                                                                monkeypatch):
    """A real (non-ground) net when solve_board raises keeps the honest
    ANALYTICAL ESTIMATE fallback — no SPICE claim either."""
    BA, case_id = nl_case
    import eda.dbspice.solver as SOL

    def boom(board, opts=None):
        raise RuntimeError("engine exploded")

    monkeypatch.setattr(SOL, "solve_board", boom)
    out = BA.inject(case_id, "SW", 3.3)
    assert "ANALYTICAL ESTIMATE" in out
    assert "SPICE INJECTION" not in out
    assert "not a circuit solution" in out

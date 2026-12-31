"""repair random — game-mode regression (audit rounds 2–3).

Round 2 fixes (already covered): fresh RNG per call + hidden identity.
Round 3 fixes (this file now locks them):
3. ONE fresh round per call — the previous mystery is cleared, exactly
   one fault is planted, score counters reset.
4. VALID (part, fault) pairs only — `reversed` is never planted on a
   resistor (a silent no-op the auditor reproduced on a divider deck).
5. PROVEN EFFECT — the fault is announced only after a golden-vs-faulty
   solve shows a measurable change; and the device baseline is ON
   (switches closed) so downstream faults are actually visible in DC.
6. netlist `drift` really scales the SPICE value (1k, 4.7u …) — the old
   decimal-only regex left `1k` untouched and appended only a comment.
"""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pytest

from eda import config, database

NIGHT_LIGHT = (Path(__file__).resolve().parents[1] / "vendor" / "deadboard"
               / "public" / "demos" / "demo-night-light-repair.pcbfix.json")

_DIVIDER = """\
divider audit deck (two-resistor divider, OUT node 2)
V1 1 0 9
R1 1 2 470
R2 2 0 470
.op
"""


def _fresh_env(tmp: Path):
    (tmp / "Knowledge").mkdir()
    for f in Path("Knowledge").glob("*.json"):
        (tmp / "Knowledge" / f.name).write_bytes(f.read_bytes())
    old_root = config.app_root
    config.app_root = lambda: tmp
    database._connections.clear()
    database.init_db()
    return old_root


@pytest.fixture()
def bench(tmp_path):
    old_root = _fresh_env(tmp_path)
    from eda.tools import repair_scenario as R
    R._reset()
    R.load(str(NIGHT_LIGHT))
    yield R
    config.app_root = old_root
    shutil.rmtree(tmp_path, ignore_errors=True)


@pytest.fixture()
def divider(tmp_path):
    old_root = _fresh_env(tmp_path)
    from eda.tools import repair_scenario as R
    deck = tmp_path / "divider.cir"
    deck.write_text(_DIVIDER)
    R._reset()
    R.load(str(deck))
    yield R
    config.app_root = old_root
    shutil.rmtree(tmp_path, ignore_errors=True)


def test_random_fault_identity_is_hidden(bench):
    R = bench
    out = R.random_fault("")
    assert "RANDOM FAULT PLANTED" in out
    assert "identity hidden" in out
    # no leak of the inject() announcement or any planted identity
    assert "fault planted" not in out
    for kind in ("burnt", "leak", "cold", "reversed", "drift"):
        # the kinds list in the help line is allowed; a planted
        # "<kind> on <ref>" announcement is not
        assert f"{kind} on " not in out


def test_random_fault_picks_fresh_every_call(bench):
    R = bench
    identities = []
    for _ in range(24):
        R.random_fault("3")            # each call = a fresh round
        identities.append((R._SESSION["injected"][-1]["ref"],
                           R._SESSION["injected"][-1]["kind"]))
    assert len(identities) == 24
    assert len(set(identities)) > 1    # not the same pick again


def test_random_starts_a_fresh_round(bench):
    R = bench
    R.random_fault("3")
    planted = R._SESSION["injected"][-1]
    R.diagnose(planted["ref"], planted["kind"])
    assert R._SESSION["solved"] is True
    R.random_fault("3")                # new round wipes the old mystery
    assert len(R._SESSION["injected"]) == 1
    assert R._SESSION["solved"] is False
    assert R._SESSION["probes"] == 0 and R._SESSION["wrong"] == 0


def test_diagnose_still_scores_the_hidden_fault(bench):
    R = bench
    R.random_fault("2")
    planted = R._SESSION["injected"][-1]
    out = R.diagnose(planted["ref"], planted["kind"])
    assert "DIAGNOSIS CORRECT" in out


def test_random_fault_moves_the_circuit(divider):
    R = divider
    out = R.random_fault("3")
    assert "RANDOM FAULT PLANTED" in out       # proven effective before
    R.bench()                                  # announced
    g, f = R._SESSION["golden"], R._SESSION["faulty"]
    moved = max((abs(f.op.nodes.get(n, 0.0) - v)
                 for n, v in g.op.nodes.items()), default=0.0)
    assert moved > 0.01 or not f.op.converged


def test_manual_drift_scales_netlist_value(divider):
    """Regression for the silent no-op drift: `R1 1 2 470` drift ×0.2
    must give OUT = 9·470/(94+470) ≈ 7.5 V, not leave the deck at 4.5 V."""
    R = divider
    R.inject("R1 drift 0.2")
    R.bench()
    f = R._SESSION["faulty"]
    assert abs(f.op.nodes.get("2", 0.0) - 7.5) < 0.05


def test_reversed_never_planted_on_resistor(divider):
    R = divider
    for _ in range(24):
        R.random_fault("3")
        planted = R._SESSION["injected"][-1]
        assert not (planted["ref"].upper().startswith("R")
                    and planted["kind"] == "reversed")


# --- audit round 4: the effect proof must be strict ----------------------

class _FakeOp:
    def __init__(self, nodes, converged=True):
        self.nodes = nodes
        self.converged = converged


class _FakeSolve:
    def __init__(self, nodes, converged=True):
        self.op = _FakeOp(nodes, converged)


def test_effect_proof_is_strict(bench, monkeypatch):
    """Solver errors and non-convergent baselines are NOT success; a
    changed node SET alone (a 0 V node appearing) is not measurable."""
    R = bench
    fault = {"ref": "R1", "kind": "drift", "params": ["0.5"]}
    board = R._SESSION["board"]

    def pair(golden, faulty, converged_first=True, converged_second=True):
        """solve_board stub: 1st call = golden, 2nd = faulty."""
        state = {"n": 0}

        def solve(b, o):
            state["n"] += 1
            if state["n"] % 2:
                return _FakeSolve(golden, converged=converged_first)
            return _FakeSolve(faulty, converged=converged_second)
        return solve

    # 1. solver crash → nothing verified → not effective
    def boom(b, o):
        raise RuntimeError("simulated solver failure")
    monkeypatch.setattr(R.S, "solve_board", boom)
    assert R._fault_effective(board, fault) is False
    # 2. golden does not converge → no trustworthy baseline
    monkeypatch.setattr(
        R.S, "solve_board",
        pair({"1": 9.0, "2": 0.0}, {"1": 9.0, "2": 0.0}, converged_first=False))
    assert R._fault_effective(board, fault) is False
    # 3. faulty does not converge → unattributable, not proven
    monkeypatch.setattr(
        R.S, "solve_board",
        pair({"1": 9.0, "2": 4.5}, {"1": 9.0, "2": 4.5}, converged_second=False))
    assert R._fault_effective(board, fault) is False
    # 4. node set changed but every shared voltage identical → NOT effective
    monkeypatch.setattr(
        R.S, "solve_board",
        pair({"1": 9.0, "2": 0.0}, {"1": 9.0, "2": 0.0, "NC_x": 0.0}))
    assert R._fault_effective(board, fault) is False
    # 5. a shared node really moves → effective
    monkeypatch.setattr(
        R.S, "solve_board",
        pair({"1": 9.0, "2": 4.5}, {"1": 9.0, "2": 1.5}))
    assert R._fault_effective(board, fault) is True


def test_random_announces_only_proven_faults(bench, monkeypatch):
    """End-to-end: with a broken solver, `repair random` must NEVER say
    RANDOM FAULT PLANTED — it falls through to the honest message."""
    R = bench
    def boom(b, o):
        raise RuntimeError("simulated solver failure")
    monkeypatch.setattr(R.S, "solve_board", boom)
    out = R.random_fault("3")
    assert "RANDOM FAULT PLANTED" not in out
    assert "no measurable fault could be planted" in out
    assert R._SESSION["injected"] == []     # nothing left behind


_COMMENTED_DECK = """\
divider with inline comments
V1 1 0 9  ; main rail
R1 1 2 1k ; top leg
R2 2 0 1k ! bottom leg
.op
"""


def test_drift_scales_value_with_inline_comment(tmp_path):
    """Round 4: the value token may carry a trailing inline comment —
    `R1 1 2 1k ; top leg` drift ×0.2 → 200 Ω → OUT = 9·1000/1200 = 7.5 V
    (the last-token-only rescaler skipped such lines entirely)."""
    old_root = _fresh_env(tmp_path)
    from eda.tools import repair_scenario as R
    deck = tmp_path / "commented.cir"
    deck.write_text(_COMMENTED_DECK)
    R._reset()
    R.load(str(deck))
    try:
        R.inject("R1 drift 0.2")
        R.bench()
        f = R._SESSION["faulty"]
        assert abs(f.op.nodes.get("2", 0.0) - 7.5) < 0.05
    finally:
        config.app_root = old_root
        shutil.rmtree(tmp_path, ignore_errors=True)


_ATTACHED_DECK = """\
divider with attached comments
V1 1 0 9
R1 1 2 1k;top
R2 2 0 1k!bottom
.op
"""


def test_drift_scales_attached_comment_value(tmp_path):
    """Round 5: the comment may be GLUED to the value — `1k;top` and
    `1k!bottom` (no space). The rescaler must cut the comment, scale the
    value and re-attach it: drift ×0.2 → OUT = 9·1000/1200 = 7.5 V."""
    old_root = _fresh_env(tmp_path)
    from eda.tools import repair_scenario as R
    deck = tmp_path / "attached.cir"
    deck.write_text(_ATTACHED_DECK)
    R._reset()
    R.load(str(deck))
    R.bench()                          # golden OUT = 4.5 V
    assert abs(R._SESSION["golden"].op.nodes.get("2", 0.0) - 4.5) < 0.05
    try:
        R.inject("R1 drift 0.2")
        R.bench()
        f = R._SESSION["faulty"]
        assert abs(f.op.nodes.get("2", 0.0) - 7.5) < 0.05
    finally:
        config.app_root = old_root
        shutil.rmtree(tmp_path, ignore_errors=True)


def test_removed_nonzero_node_is_not_voltage_change(bench, monkeypatch):
    """Round 5 (reviewer's priority repro): the faulty solve DROPS a 9 V
    node while every shared node keeps its voltage. The old
    `get(n, 0.0)` scored the missing node as a 9 V swing and announced
    the plant — the comparison must run on the INTERSECTION only."""
    R = bench
    fault = {"ref": "R1", "kind": "drift", "params": ["0.5"]}
    board = R._SESSION["board"]
    state = {"n": 0}

    def solve(b, o):
        state["n"] += 1
        if state["n"] % 2:             # golden
            return _FakeSolve({"IN": 9.0, "2": 4.5})
        return _FakeSolve({"2": 4.5})  # faulty: IN (9 V) vanished
    monkeypatch.setattr(R.S, "solve_board", solve)
    assert R._fault_effective(board, fault) is False
    # sanity: a real shared-node move is still proven effective
    state["n"] = 0

    def solve2(b, o):
        state["n"] += 1
        if state["n"] % 2:
            return _FakeSolve({"IN": 9.0, "2": 4.5})
        return _FakeSolve({"IN": 9.0, "2": 1.5})
    monkeypatch.setattr(R.S, "solve_board", solve2)
    assert R._fault_effective(board, fault) is True


_COLD_DECK = """\
divider cold model
V1 1 0 9
R1 1 2 1k
R2 2 0 1k
.op
"""


def test_cold_is_series_at_pad_not_shunt(tmp_path):
    """Round 5: schematic-path `cold` must be a SERIES resistance at the
    pad (pin → internal node → Rcold → node), not a resistor from the
    node to GROUND. Divider, cold on R2's OUT-side pad (1k): series
    model → OUT = 9·2000/3000 = 6 V; the old shunt model gave 3 V."""
    old_root = _fresh_env(tmp_path)
    from eda.tools import repair_scenario as R
    deck = tmp_path / "cold.cir"
    deck.write_text(_COLD_DECK)
    R._reset()
    R.load(str(deck))
    try:
        R.inject("R2 cold 1")
        R.bench()
        f = R._SESSION["faulty"]
        assert abs(f.op.nodes.get("2", 0.0) - 6.0) < 0.05
        ftext = R._apply_faults_to_netlist(
            R._SESSION["netlist_text"],
            [{"ref": "R2", "kind": "cold", "params": ["1"]}])
        r2 = [l.strip() for l in ftext.splitlines()
              if l.strip().lower().startswith("r2 ")]
        cold = [l.strip() for l in ftext.splitlines() if "Rcold" in l]
        # R2's OUT pin now sits on an internal node behind the joint
        assert len(r2) == 1 and "NCOLD_R2_1" in r2[0]
        # the joint bridges node 2 → internal node (series), NOT node → 0
        assert len(cold) == 1 and "2 NCOLD_R2_1" in cold[0]
        assert "Rcold_R2_1 2 0" not in cold[0]
    finally:
        config.app_root = old_root
        shutil.rmtree(tmp_path, ignore_errors=True)


# --- audit round 6: unique internal nodes, absent-node bench, commas -----

_COLLISION_DECK = """\
collision deck (NCOLD_R2_1 already exists, held at 1 V)
V1 1 0 9
R1 1 2 1k
R2 2 0 1k
VH NCOLD_R2_1 0 1
RL NCOLD_R2_1 0 1k
.op
"""


def test_cold_internal_node_name_is_unique(tmp_path):
    """Round 6: the cold rewrite must not rewire the pad onto a
    pre-existing `NCOLD_R2_1` node (held at 1 V here) — the joint needs
    its OWN internal node: OUT = 9·2000/3000 = 6 V, not the buggy 5 V."""
    old_root = _fresh_env(tmp_path)
    from eda.tools import repair_scenario as R
    deck = tmp_path / "collision.cir"
    deck.write_text(_COLLISION_DECK)
    R._reset()
    R.load(str(deck))
    R.bench()
    assert abs(R._SESSION["golden"].op.nodes.get("2", 0.0) - 4.5) < 0.05
    try:
        R.inject("R2 cold 1")
        R.bench()
        f = R._SESSION["faulty"]
        assert abs(f.op.nodes.get("2", 0.0) - 6.0) < 0.05
        ftext = R._apply_faults_to_netlist(
            R._SESSION["netlist_text"],
            [{"ref": "R2", "kind": "cold", "params": ["1"]}])
        r2 = [l.strip() for l in ftext.splitlines()
              if l.strip().lower().startswith("r2 ")]
        cold = [l.strip() for l in ftext.splitlines() if "Rcold" in l]
        # a NEW internal name — the deck's own NCOLD_R2_1 stays untouched
        assert len(r2) == 1 and "NCOLD_R2_1_2" in r2[0]
        assert "R2 NCOLD_R2_1 0" not in r2[0] + " "
        assert len(cold) == 1 and "2 NCOLD_R2_1_2" in cold[0]
        # the 1 V node is still held by its own source line, unmodified
        assert any(l.strip().startswith("VH NCOLD_R2_1 0 1")
                   for l in ftext.splitlines())
    finally:
        config.app_root = old_root
        shutil.rmtree(tmp_path, ignore_errors=True)


_TAP_DECK = """\
tap deck (TAP is an unloaded 9 V branch)
V1 1 0 9
R1 1 2 1k
R2 2 0 1k
RTAP 1 TAP 10k
.op
"""


def test_bench_shows_absent_for_missing_node(tmp_path):
    """Round 6: after `RTAP burnt` the faulty solve has no TAP node at
    all — the bench must show absent for the faulty value and Δ, not a
    fabricated "9.000 → 0.000, Δ = -9.000"."""
    old_root = _fresh_env(tmp_path)
    from eda.tools import repair_scenario as R
    deck = tmp_path / "tap.cir"
    deck.write_text(_TAP_DECK)
    R._reset()
    R.load(str(deck))
    try:
        R.inject("RTAP burnt")
        out = R.bench()
        assert "absent" in out
        assert "-9.000" not in out
        tap_row = [l for l in out.splitlines() if l.strip().startswith("TAP")]
        assert len(tap_row) == 1
        assert "9.000 V" in tap_row[0] and "absent" in tap_row[0]
        # sanity: the healthy divider rows still print numeric deltas
        assert "4.500 V" in out
    finally:
        config.app_root = old_root
        shutil.rmtree(tmp_path, ignore_errors=True)


_COMMA_DECK = """\
comma deck (fields separated by commas)
V1 1,0 9
R1 1,2 1k
R2 2,0 1k
.op
"""

_COMMA_DIODE_DECK = """\
comma diode deck
V1 1,0 9
R1 1,2 1k
D1 2,0 DIODE
.MODEL DIODE D
.op
"""


def test_rewrites_follow_parser_field_rules(tmp_path):
    """Round 6: the parser accepts commas as field separators
    (`R2 2,0 1k` has nodes 2 and 0). cold / drift / reversed must use
    the same rule — the old split() saw "2,0" as ONE token, dropped the
    ground node from the cold rewrite (faulty solve: too few fields)
    and swapped the VALUE into a node position for reversed."""
    old_root = _fresh_env(tmp_path)
    from eda.tools import repair_scenario as R
    deck = tmp_path / "comma.cir"
    deck.write_text(_COMMA_DECK)
    R._reset()
    R.load(str(deck))
    R.bench()
    assert abs(R._SESSION["golden"].op.nodes.get("2", 0.0) - 4.5) < 0.05
    try:
        R.inject("R2 cold 1")
        R.bench()
        f = R._SESSION["faulty"]
        assert f.op.converged
        assert abs(f.op.nodes.get("2", 0.0) - 6.0) < 0.05   # series 1k
        r2 = [l.strip() for l in R._SESSION["_faulty_text"].splitlines()
              if l.strip().lower().startswith("r2 ")]
        assert r2 == ["R2 NCOLD_R2_1,0 1k"]      # comma separator kept
        cold = [l.strip() for l in R._SESSION["_faulty_text"].splitlines()
                if "Rcold" in l]
        assert cold == ["Rcold_R2_1 2 NCOLD_R2_1 1000.0  ! cold joint"]

        R._reset()
        R.load(str(deck))
        R.inject("R1 drift 0.2")
        R.bench()
        f = R._SESSION["faulty"]
        assert abs(f.op.nodes.get("2", 0.0) - 7.5) < 0.05   # R1 → 200 Ω

        ddeck = tmp_path / "comma_diode.cir"
        ddeck.write_text(_COMMA_DIODE_DECK)
        R._reset()
        R.load(str(ddeck))
        R.inject("D1 reversed")
        R.bench()
        f = R._SESSION["faulty"]
        assert f.op.converged
        assert abs(f.op.nodes.get("2", 0.0) - 9.0) < 0.05   # reverse-biased
        d1 = [l.strip() for l in R._SESSION["_faulty_text"].splitlines()
              if l.strip().lower().startswith("d1 ")]
        assert d1 == ["D1 0,2 DIODE  ! reversed"]           # comma kept
    finally:
        config.app_root = old_root
        shutil.rmtree(tmp_path, ignore_errors=True)


# --- audit round 7: bridge-name uniqueness, case-folded bench, full commas

_BRIDGE_COLLISION_DECK = """\
bridge name collision deck (rcold_r2_1 already exists, lowercase)
V1 1 0 9
R1 1 2 1k
R2 2 0 1k
rcold_r2_1 3 4 1k
V2 3 0 1
.op
"""


def test_cold_bridge_element_name_is_unique(tmp_path):
    """Round 7: the cold bridge's ELEMENT name must be unique against
    the deck too — a pre-existing `rcold_r2_1` (any case) made the
    faulty deck die with "Duplicate element name". Renamed bridge →
    series model intact: OUT = 6 V."""
    old_root = _fresh_env(tmp_path)
    from eda.tools import repair_scenario as R
    deck = tmp_path / "bridge_collision.cir"
    deck.write_text(_BRIDGE_COLLISION_DECK)
    R._reset()
    R.load(str(deck))
    try:
        R.inject("R2 cold 1")
        out = R.bench()
        f = R._SESSION["faulty"]
        assert f.op.converged
        assert "Duplicate element name" not in out
        assert abs(f.op.nodes.get("2", 0.0) - 6.0) < 0.05
        bridge = [l.strip() for l in R._SESSION["_faulty_text"].splitlines()
                  if "Rcold_R2_1" in l and l.strip().lower().startswith("rcold")]
        assert bridge == ["Rcold_R2_1_2 2 NCOLD_R2_1 1000.0  ! cold joint"]
    finally:
        config.app_root = old_root
        shutil.rmtree(tmp_path, ignore_errors=True)


def test_bench_matches_node_names_case_insensitively(bench, monkeypatch):
    """Round 7: SPICE node names ignore letter case — golden OUT vs
    faulty out is the SAME node. The bench must print the numeric
    faulty value and Δ, not a fabricated absent row."""
    R = bench
    R._SESSION["objectives"] = []          # fake nodes: skip objective check
    state = {"n": 0}

    def solve(b, o):
        state["n"] += 1
        if state["n"] % 2:
            return _FakeSolve({"OUT": 4.5, "VBAT": 9.0})
        return _FakeSolve({"out": 1.5, "VBAT": 9.0})
    monkeypatch.setattr(R.S, "solve_board", solve)
    out = R.bench()
    row = [l for l in out.splitlines() if l.strip().startswith("OUT")]
    assert len(row) == 1
    assert "4.500 V" in row[0] and "1.500 V" in row[0]
    assert "-3.000" in row[0]
    assert "absent" not in out
    # same rule inside the proven-effect gate: same voltages, different
    # case — the folded intersection has no movement → NOT effective
    fault = {"ref": "R1", "kind": "drift", "params": ["0.5"]}
    state["n"] = 0

    def solve_same(b, o):
        state["n"] += 1
        if state["n"] % 2:
            return _FakeSolve({"OUT": 4.5})
        return _FakeSolve({"out": 4.5})
    monkeypatch.setattr(R.S, "solve_board", solve_same)
    assert R._fault_effective(R._SESSION["board"], fault) is False
    state["n"] = 0

    def solve2(b, o):
        state["n"] += 1
        if state["n"] % 2:
            return _FakeSolve({"OUT": 4.5})
        return _FakeSolve({"out": 1.5})
    monkeypatch.setattr(R.S, "solve_board", solve2)
    assert R._fault_effective(R._SESSION["board"], fault) is True


_COMMA_FULL_DECK = """\
comma everywhere deck (every field separator is a comma)
V1,1,0,9
R1,1,2,1k
R2,2,0,1k
.op
"""


def test_comma_only_lines_are_rewritten(tmp_path):
    """Round 7: `R2,A,0,1k`-style decks — the per-line element name must
    come from the parser's field rule; plain split() saw one glued
    token, matched no fault and left the netlist untouched."""
    old_root = _fresh_env(tmp_path)
    from eda.tools import repair_scenario as R
    deck = tmp_path / "comma_full.cir"
    deck.write_text(_COMMA_FULL_DECK)
    R._reset()
    R.load(str(deck))
    R.bench()
    assert abs(R._SESSION["golden"].op.nodes.get("2", 0.0) - 4.5) < 0.05
    try:
        R.inject("R2 cold 1")
        R.bench()
        f = R._SESSION["faulty"]
        assert f.op.converged
        assert abs(f.op.nodes.get("2", 0.0) - 6.0) < 0.05
        r2 = [l.strip() for l in R._SESSION["_faulty_text"].splitlines()
              if l.strip().lower().startswith("r2")]
        assert r2 == ["R2,NCOLD_R2_1,0,1k"]

        R._reset()
        R.load(str(deck))
        R.inject("R1 drift 0.2")
        R.bench()
        f = R._SESSION["faulty"]
        assert abs(f.op.nodes.get("2", 0.0) - 7.5) < 0.05   # R1 → 200 Ω
    finally:
        config.app_root = old_root
        shutil.rmtree(tmp_path, ignore_errors=True)


_SPACED_COMBO = """\
combo spaced deck
V1 1 0 9
R1 1 2 1k
R2 2 0 1k
R3 3 0 1k
.op
"""

_COMMA_COMBO = """\
combo comma deck
V1,1,0,9
R1,1,2,1k
R2,2,0,1k
R3,3,0,1k
.op
"""


def test_short_and_cold_combo_spaced_vs_comma_parity(tmp_path):
    """Round 7: two colds + one short — the short's global node rename
    must work on every legal field layout. The old space-delimited text
    replace matched nothing on comma decks and merged only part of the
    net (comma circuit 4.5 V vs spaced 3 V on the auditor's deck).
    Here both layouts must give the SAME merged result:
    legs 2k ∥ 2k under 1k → OUT = 9·1000/2000 = 4.5 V."""
    old_root = _fresh_env(tmp_path)
    from eda.tools import repair_scenario as R
    vals = {}
    for tag, txt in (("spaced", _SPACED_COMBO), ("comma", _COMMA_COMBO)):
        deck = tmp_path / f"combo_{tag}.cir"
        deck.write_text(txt)
        R._reset()
        R.load(str(deck))
        R.inject("R2 cold 1")
        R.inject("R3 cold 1")
        R.inject("R2 short R3")
        R.bench()
        f = R._SESSION["faulty"]
        assert f.op.converged, tag
        vals[tag] = f.op.nodes.get("2", 0.0)
        assert abs(vals[tag] - 4.5) < 0.05, tag
    assert abs(vals["spaced"] - vals["comma"]) < 1e-9
    config.app_root = old_root
    shutil.rmtree(tmp_path, ignore_errors=True)


# --- audit round 8: value-safe short rename, parenthesized fields -------

_SHORT_HAZARD_DECK = """\
short value hazard deck (kill node 1 also appears as a bare value)
V1 2 0 9
Rtop 2 3 1
Rbot 3 0 1
Rstub 1 3 1
I1 1 0 1
.op
"""


def test_short_rename_touches_node_fields_only(tmp_path):
    """Round 8: the short merge must rename only the fields the parser
    treats as NODES — `Rtop short I1` merges node 1 into node 2, and the
    value token 1 (Rtop = 1 Ω, Rbot = 1 Ω, Rstub = 1 Ω, I1 = 1 A) must
    survive. The old rename-every-field rewrite turned `Rtop 2 3 1`
    into Rtop = 2 Ω (auditor: rewritten deck 4.5 V vs control 6 V).
    Here: golden 4.0 V, correctly merged 6.0 V — the value-corrupting
    rewrite gives 5.4 V."""
    old_root = _fresh_env(tmp_path)
    from eda.tools import repair_scenario as R
    deck = tmp_path / "short_hazard.cir"
    deck.write_text(_SHORT_HAZARD_DECK)
    R._reset()
    R.load(str(deck))
    R.bench()
    assert abs(R._SESSION["golden"].op.nodes.get("3", 0.0) - 4.0) < 0.05
    try:
        R.inject("Rtop short I1")
        R.bench()
        f = R._SESSION["faulty"]
        assert f.op.converged
        assert abs(f.op.nodes.get("3", 0.0) - 6.0) < 0.05
        ftext = R._SESSION["_faulty_text"]
        def line_of(pref):
            ls = [l.strip() for l in ftext.splitlines()
                  if l.strip().startswith(pref)]
            assert len(ls) == 1, (pref, ls)
            return ls[0]
        assert line_of("Rstub") == "Rstub 2 3 1"    # node renamed,
        assert line_of("I1") == "I1 2 0 1"          # …values intact
        assert line_of("Rtop") == "Rtop 2 3 1"      # value 1 NOT "2"
        assert line_of("Rbot") == "Rbot 3 0 1"
        assert line_of("V1") == "V1 2 0 9"
    finally:
        config.app_root = old_root
        shutil.rmtree(tmp_path, ignore_errors=True)


_PAREN_DECK = """\
paren deck
V1 1 0 9
R1 1 OUT 1k
R2(OUT,0),1k
.op
"""

_PAREN_DIODE_DECK = """\
paren diode deck
V1 1 0 9
R1 1 2 1k
D1(2,0),DIODE
.MODEL DIODE D
.op
"""

_PAREN_SHORT_DECK = """\
paren short deck (mixed layouts)
V1,2,0,9
Rtop 2 3 1
Rbot 3 0 1
Rstub 1,3,1
.op
"""


def test_parenthesized_fields_are_rewritten(tmp_path):
    """Round 8: the parser accepts parenthesized field groups —
    `R2(OUT,0),1k` tokenizes to [R2, OUT, 0, 1k]. The rewriter saw one
    glued name token `R2(OUT`, matched no fault and left the netlist
    untouched; every rewrite (cold/drift/reversed/short) must follow
    the parser's rule and keep the punctuation in place."""
    old_root = _fresh_env(tmp_path)
    from eda.tools import repair_scenario as R
    deck = tmp_path / "paren.cir"
    deck.write_text(_PAREN_DECK)
    R._reset()
    R.load(str(deck))
    R.bench()
    assert abs(R._SESSION["golden"].op.nodes.get("OUT", 0.0) - 4.5) < 0.05
    try:
        R.inject("R2 cold 1")
        R.bench()
        f = R._SESSION["faulty"]
        assert f.op.converged
        assert abs(f.op.nodes.get("OUT", 0.0) - 6.0) < 0.05
        ftext = R._SESSION["_faulty_text"]
        assert "R2(NCOLD_R2_1,0),1k" in ftext        # parens preserved
        assert "Rcold_R2_1 OUT NCOLD_R2_1 1000.0  ! cold joint" in ftext

        R._reset()
        R.load(str(deck))
        R.inject("R1 drift 0.2")
        R.bench()
        f = R._SESSION["faulty"]
        assert abs(f.op.nodes.get("OUT", 0.0) - 7.5) < 0.05  # R1 → 200 Ω

        ddeck = tmp_path / "paren_diode.cir"
        ddeck.write_text(_PAREN_DIODE_DECK)
        R._reset()
        R.load(str(ddeck))
        R.inject("D1 reversed")
        R.bench()
        f = R._SESSION["faulty"]
        assert f.op.converged
        assert abs(f.op.nodes.get("2", 0.0) - 9.0) < 0.05    # reverse-biased
        assert "D1(0,2),DIODE  ! reversed" in \
            R._SESSION["_faulty_text"]

        sdeck = tmp_path / "paren_short.cir"
        sdeck.write_text(_PAREN_SHORT_DECK)
        R._reset()
        R.load(str(sdeck))
        R.inject("Rtop short Rstub")
        R.bench()
        f = R._SESSION["faulty"]
        assert f.op.converged
        assert abs(f.op.nodes.get("3", 0.0) - 6.0) < 0.05
        sft = R._SESSION["_faulty_text"]
        assert "Rstub 2,3,1" in sft        # node merged, comma + value kept
        assert "Rtop 2 3 1" in sft         # value 1 survived
    finally:
        config.app_root = old_root
        shutil.rmtree(tmp_path, ignore_errors=True)

"""High-level board solver: the 'spice-power' flow.

Port of src/spice/adapter.ts (simulateSpice): builds the netlist from the
board + connectivity, attaches behavioral converters discovered from the
power tree, loads each rail with its estimated consumption (decoupling
proxy), then runs the DC operating point. This is what makes a real
imported board (MNT Reform2, Jetson Nano) come up on the bench.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from .pcbfix import load_file, parse_scenario
from .connectivity import build_connectivity, Conn
from .board import board_to_circuit, BoardNetlist
from .powertree import (discover_power_tree, power_tree_devices,
                        instantiate_converters, estimate_rail_loads,
                        enables_for_state, STATE_ACTIVITY, is_ground_name)
from .types import Element, WaveDC, Circuit
from .engine import Engine, OpResult
from .devices import Device


class BoardSolve:
    """Result of solving a board."""

    def __init__(self, op: OpResult, netlist: BoardNetlist, tree,
                 converters, loads, engine, injected: Optional[dict] = None):
        self.op = op
        self.netlist = netlist
        self.tree = tree
        self.converters = converters
        self.loads = loads
        self.engine = engine
        # Confirmation that a bench-injection source was REALLY added to
        # the circuit (None = no source added: ground/unresolvable net/
        # invalid values). Consumers must treat this as the only proof of
        # a true injection solve — never infer it from convergence alone.
        self.injected = injected


def _add_load(circuit: Circuit, node: str, amps: float, v: float):
    """A rail load as a resistor drawing `amps` at the rail's nominal `v`.

    A resistor (unlike an I source) always leaves a DC path to ground, so
    a rail whose converter is dead or disabled does not float to a huge
    voltage through gshunt.
    """
    if amps <= 0 or v <= 0:
        return
    r = v / amps
    safe = node.replace("+", "P").replace("-", "M")
    safe = "".join(ch if ch.isalnum() or ch in "._" else "_" for ch in safe)
    circuit.elements.append(Element("R", f"R_LOAD_{safe}",
                                    [node, "0"], value=r,
                                    note=f"rail load ≈{amps*1e3:.1f} mA"))


def solve_board(board: dict, opts: Optional[dict] = None) -> BoardSolve:
    """Load → connectivity → circuit + power tree → DC operating point."""
    opts = opts or {}
    conn = build_connectivity(board)
    nl = board_to_circuit(board, conn, {
        "unmodeled": opts.get("unmodeled", "stub"),
        "sources": opts.get("sources", True),
        "title": opts.get("title") or "pcbfix board",
    })
    circuit = nl.circuit
    tree = discover_power_tree(board, conn)

    # node lookup by net name
    name_to_node: Dict[str, str] = {}
    for net, node in nl.net_node.items():
        nm = conn.net_names[net]
        if nm not in name_to_node:
            name_to_node[nm] = node

    def node_of(n):
        return name_to_node.get(n)

    # behavioral converters + emulated power controller (adapter.ts flow)
    power_state = opts.get("powerState")
    ec_index = 0
    if opts.get("powerTree", True):
        specs, report = power_tree_devices(
            tree, node_of,
            min_confidence=opts.get("minConfidence", "medium"),
            setpoints=opts.get("setpoints"))
        if power_state:
            # enables the controller manages: driven push-pull (3.3 V / 0 V
            # through 50 Ω); asserted exactly when this state needs them
            on = {d["net"] for d in enables_for_state(tree, power_state)}
            managed = {d["net"] for d in enables_for_state(tree, "S0SW")}
            for d in enables_for_state(tree, "S0SW"):
                n = node_of(d["net"])
                if not n or n == "0":
                    continue
                high = (d["net"] in on) == (d["level"] == "high")
                ec_index += 1
                circuit.elements.append(Element(
                    "V", f"V_EC{ec_index}", [f"ec{ec_index}", "0"],
                    wave=WaveDC(3.3 if high else 0.0),
                    note=f"controller drives {d['net']}"))
                circuit.elements.append(Element(
                    "R", f"R_EC{ec_index}", [f"ec{ec_index}", n], value=50.0,
                    note="controller push-pull output"))
            # enables with no node of their own (hi-Z stub nets): follow the
            # controller's decision for the state (enableAsserted)
            def enable_asserted(net: str):
                if net in managed:
                    return net in on
                return None
            for sp in specs:
                if sp["en"] is None and sp.get("enable_net"):
                    dec = enable_asserted(sp["enable_net"])
                    if dec is not None:
                        sp["forced_on"] = dec
    else:
        specs, report = [], []

    # rail loads (state activity × decoupling estimate)
    state = opts.get("powerState", "S0")
    loads = estimate_rail_loads(board, conn, tree)
    load_scale = opts.get("loadScale", 1.0)
    if opts.get("loads", True):
        for ld in loads:
            node = node_of(ld["rail"])
            if not node or node == "0":
                continue
            watts = ld["watts"] * STATE_ACTIVITY.get(state, 1.0) * load_scale
            amps = watts / ld["v"]
            _add_load(circuit, node, amps, ld["v"])

    # bench-supply injection (v1.1.1): drive the requested net from an
    # external source through a small output impedance — a TRUE solve of
    # the board under injection, not an estimate. opts["inject"] =
    # {"net": <net name>, "volts": <V>, "seriesOhms": <R, default 0.1>}
    # Ground (node "0") and nets without a resolvable node are REJECTED:
    # no source element is created and BoardSolve.injected stays None so
    # callers cannot mistake the solve for an injected one.
    injected = None
    inj = opts.get("inject")
    if inj:
        n_inj = node_of(str(inj.get("net") or ""))
        if n_inj and n_inj != "0":
            try:
                v_inj = float(inj.get("volts", 0.0))
                r_inj = float(inj.get("seriesOhms", 0.1)) or 0.1
                circuit.elements.append(Element(
                    "V", "V_BENCH_INJ", ["bench_inj", "0"],
                    wave=WaveDC(v_inj),
                    note="bench supply injection"))
                circuit.elements.append(Element(
                    "R", "R_BENCH_INJ", ["bench_inj", n_inj], value=r_inj,
                    note="bench output impedance"))
                injected = {"net": str(inj.get("net")), "node": n_inj,
                            "volts": v_inj, "series_ohms": r_inj}
            except (TypeError, ValueError):
                pass

    # v1.1.15 (round-10): opts["cancelCheck"] — cooperative hook checked
    # at every Newton iteration; a tracked job's cancel/timeout abandons
    # the solve and NOTHING is written (caller treats it as no result).
    # Falls back to the thread's tracked-job hook when the caller did
    # not pass one explicitly.
    hook = opts.get("cancelCheck")
    if hook is None:
        from .. import jobs as _jobs
        hook = _jobs.current_hook()
    engine = Engine(circuit, cancel_check=hook)
    devices = instantiate_converters(engine, specs)
    engine.x = [0.0] * engine.size
    op = engine.op()
    return BoardSolve(op, nl, tree, report, loads, engine, injected)


# ---------------- objectives ----------------

def _switch_key(sw: Optional[dict]) -> str:
    """Canonical key for a switch setting (None = board's own states)."""
    if not sw:
        return ""
    return ",".join(f"{k}:{'1' if v else '0'}"
                    for k, v in sorted(sw.items()))


def _solve_with_switches(board: dict, sw: Optional[dict]) -> "BoardSolve":
    """Solve the board AS-IS (faults included) with the objective's switch
    setting applied on top: every switch named in the map gets that state;
    switches NOT in the map keep their current board state."""
    import copy as _copy
    b = _copy.deepcopy(board)
    for c in b.get("components", []):
        if c.get("kind") == "switch" and c.get("ref") in (sw or {}):
            c.setdefault("state", {})["closed"] = bool(sw[c["ref"]])
    return solve_board(b, {"powerState": "S0"})


def check_objectives(board: dict, solve: BoardSolve) -> List[dict]:
    """Evaluate a scenario's objectives against solves.

    voltage: a=<ref> → the net of the part's first populated pad;
    led: ref on/off → the LED's current through the netlist device.

    Objectives may carry a ``switches`` map ({ref: closed}) — a bench test
    like "LED on with SW1 pressed, LED off with SW1 released". Mirroring
    the DEADBOARD evaluator (verify.ts: one solve per switch setting the
    tests use), each distinct setting gets its OWN solve of the board
    (faults included); objectives without a map use the passed ``solve``.
    A single shared solve would make the released-switch objective
    unpassable even on a healthy board (1/2 forever).
    """
    conn = build_connectivity(board)
    out = []
    sims: Dict[str, Optional[BoardSolve]] = {}
    for o in board.get("_objectives", []) or []:
        t = o.get("type")
        sw = o.get("switches")
        key = _switch_key(sw)
        if key not in sims:
            if sw:
                try:
                    sims[key] = _solve_with_switches(board, sw)
                except Exception:
                    sims[key] = None
            else:
                sims[key] = solve
        s = sims[key] or solve
        if t == "voltage":
            ref = o.get("a")
            v = _ref_voltage(board, conn, s, ref)
            ok = v is not None and o["min"] <= v <= o["max"]
            out.append({"type": "voltage", "ref": ref, "value": v,
                        "min": o["min"], "max": o["max"], "pass": bool(ok),
                        "switches": sw})
        elif t == "led":
            ref = o.get("ref")
            lit = _led_lit(s, ref)
            ok = (lit == o.get("on"))
            out.append({"type": "led", "ref": ref, "lit": lit,
                        "want": o.get("on"), "pass": bool(ok),
                        "switches": sw})
    return out


def _ref_voltage(board: dict, conn: Conn, solve: BoardSolve, ref: str):
    """Voltage on the first non-ground net of part `ref`."""
    c = next((x for x in board.get("components", []) if x["ref"] == ref),
             None)
    if not c:
        return None
    idx = conn.pad_item.get(ref)
    if not idx:
        return None
    cold = set((c.get("state") or {}).get("cold") or [])
    for pi, p in enumerate(c.get("pads", [])):
        if pi in cold:
            continue
        net = conn.net[idx[pi]]
        node = solve.netlist.net_node.get(net)
        if node and node != "0":
            v = solve.op.nodes.get(node)
            if v is not None:
                return v
    return None


def _led_lit(solve: BoardSolve, ref: str) -> bool:
    dev = solve.engine.device_by_name.get(ref.lower())
    if dev is None:
        return False
    r = dev.report(solve.op.x)
    return abs(r.i) > 1e-3


# ---------------- repair operations (ops.ts subset) ----------------

def remove_fault(board: dict, ref: str) -> bool:
    """Clear every fault flag on a part (repair = new part / cleaned)."""
    c = next((x for x in board.get("components", []) if x["ref"] == ref),
             None)
    if not c:
        return False
    st = c.setdefault("state", {})
    st.pop("leak", None)
    st.pop("burnt", None)
    st["cold"] = []
    st.pop("drift", None)
    st["reversed"] = False
    return True


def inject_leak(board: dict, ref: str, ohms: float,
                a: str = "1", b: str = "2") -> bool:
    """Plant a leak fault (shorted cap / liquid residue)."""
    c = next((x for x in board.get("components", []) if x["ref"] == ref),
             None)
    if not c:
        return False
    c.setdefault("state", {})["leak"] = {"ohms": ohms, "a": a, "b": b}
    return True


def inject_burnt(board: dict, ref: str) -> bool:
    c = next((x for x in board.get("components", []) if x["ref"] == ref),
             None)
    if not c:
        return False
    c.setdefault("state", {})["burnt"] = True
    return True

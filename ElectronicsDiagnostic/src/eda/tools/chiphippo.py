"""Chip Hippo: digital logic simulator.

Parses a gate-level netlist and evaluates it for given inputs, producing
a truth table (combinational) or a multi-cycle waveform (with flip-flops).

Netlist format (one gate per line):

    input A B CLK        ; declare primary inputs
    output Y             ; declare primary outputs
    G1 AND A B           ; G1 = A AND B
    G2 OR G1 C           ; G2 = G1 OR C
    G3 NOT G2            ; G3 = NOT G2
    D1 DFF CLK G2        ; D1 clocks G2 on rising edge of CLK
    Y = D1               ; output assignment

Supported gates: AND OR NOT NAND NOR XOR XNOR BUF. Flip-flops: DFF
(rising-edge), with an implicit Q output named after the gate. The
evaluator resolves combinational gates topologically; DFFs hold state
across cycles.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

_GATES = {
    "AND": lambda a, b: a & b,
    "OR": lambda a, b: a | b,
    "NAND": lambda a, b: 1 - (a & b),
    "NOR": lambda a, b: 1 - (a | b),
    "XOR": lambda a, b: a ^ b,
    "XNOR": lambda a, b: 1 - (a ^ b),
    "BUF": lambda a, b: a,
    "NOT": lambda a, b: 1 - a,
}


class Net:
    """A logic netlist: inputs, outputs, gates, dffs."""

    def __init__(self):
        self.inputs: List[str] = []
        self.outputs: List[str] = []
        # gate name -> (op, [input nets])  op in _GATES or 'DFF'
        self.gates: Dict[str, Tuple[str, List[str]]] = {}
        # net driven by gate (gate name == output net name by convention)


def parse(text: str) -> Net:
    net = Net()
    for raw in text.splitlines():
        line = raw.split(";", 1)[0].split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        head = parts[0].upper()
        # gate line: NAME OP in1 [in2]  — the OP is parts[1], not parts[0].
        op_token = parts[1].upper() if len(parts) > 1 else ""
        if head == "INPUT":
            net.inputs += parts[1:]
        elif head == "OUTPUT":
            net.outputs += parts[1:]
        elif "=" in line:
            # Y = D1   (output alias)
            lhs, rhs = [p.strip() for p in line.split("=", 1)]
            net.gates[lhs] = ("BUF", [rhs])
            if lhs not in net.outputs:
                net.outputs.append(lhs)
        elif op_token in _GATES:
            # G1 AND A B  (output=parts[0], op=parts[1], inputs=parts[2:])
            if len(parts) < 3:
                continue
            ins = parts[2:]
            net.gates[parts[0]] = (op_token, ins)
        elif op_token == "DFF":
            # D1 DFF CLK D   → D1 latches D on rising CLK
            if len(parts) < 4:
                continue
            net.gates[parts[0]] = ("DFF", parts[2:4])
        # else: ignore unknown lines
    return net


def _topo_order(net: Net) -> List[str]:
    """Topological sort of combinational gates (DFFs excluded; their inputs
    are read from the previous cycle's state)."""
    order: List[str] = []
    seen: set = set()
    visiting: set = set()

    def visit(name: str):
        if name in seen or name in net.inputs:
            return
        if name in visiting:  # combinational loop — bail
            return
        visiting.add(name)
        op, ins = net.gates.get(name, ("", []))
        if op != "DFF":
            for i in ins:
                visit(i)
        visiting.discard(name)
        seen.add(name)
        order.append(name)

    for g in net.gates:
        visit(g)
    return order


def evaluate(net: Net, input_vals: Dict[str, int],
             dff_state: Dict[str, int]) -> Dict[str, int]:
    """Evaluate one cycle. Returns all net values. ``dff_state`` is the
    previous-cycle DFF state (mutated in place for the next cycle)."""
    vals: Dict[str, int] = {}
    vals.update(input_vals)
    # DFF outputs use their previous state this cycle
    for name, (op, ins) in net.gates.items():
        if op == "DFF":
            vals[name] = dff_state.get(name, 0)
    for name in _topo_order(net):
        op, ins = net.gates[name]
        if op == "DFF":
            continue
        a = vals.get(ins[0], 0) if ins else 0
        b = vals.get(ins[1], 0) if len(ins) > 1 else 0
        vals[name] = _GATES[op](a, b)
    # update DFF state for the NEXT cycle (rising edge of CLK)
    for name, (op, ins) in net.gates.items():
        if op == "DFF":
            clk = vals.get(ins[0], 0)
            d = vals.get(ins[1], 0)
            if clk:
                dff_state[name] = d  # latch on rising edge
    return vals


def truth_table(text: str) -> Dict[str, Any]:
    """Build a truth table for a combinational netlist."""
    net = parse(text)
    if not net.inputs:
        return {"error": "no inputs declared"}
    dff_state: Dict[str, int] = {}
    n = len(net.inputs)
    rows: List[Dict[str, int]] = []
    for combo in range(2 ** n):
        iv = {net.inputs[i]: (combo >> i) & 1 for i in range(n)}
        vals = evaluate(net, iv, dff_state)
        row = dict(iv)
        for o in net.outputs:
            row[o] = vals.get(o, 0)
        rows.append(row)
    report = _tt_format(net, rows)
    return {"inputs": net.inputs, "outputs": net.outputs, "rows": rows,
            "report": report, "elements": len(net.gates)}


def waveform(text: str, cycles: int = 8,
             clock: str = "CLK") -> Dict[str, Any]:
    """Run a multi-cycle waveform with a free-running clock."""
    net = parse(text)
    if clock not in net.inputs:
        net.inputs.append(clock)
    dff_state: Dict[str, int] = {}
    # other inputs held at 1 (or toggled); we toggle clock each cycle
    rows: List[Dict[str, int]] = []
    for c in range(cycles):
        iv = {inp: 1 for inp in net.inputs if inp != clock}
        iv[clock] = c % 2
        vals = evaluate(net, iv, dff_state)
        row = dict(iv)
        for o in net.outputs:
            row[o] = vals.get(o, 0)
        # also record every DFF state for visibility
        for name, (op, _) in net.gates.items():
            if op == "DFF":
                row[name] = vals.get(name, 0)
        rows.append(row)
    report = _wf_format(net, rows, clock)
    return {"inputs": net.inputs, "outputs": net.outputs, "rows": rows,
            "cycles": cycles, "report": report, "elements": len(net.gates)}


def _tt_format(net, rows) -> str:
    cols = net.inputs + net.outputs
    L = [" CHIP HIPPO · TRUTH TABLE"]
    L.append("  " + "─" * 54)
    L.append("  " + " ".join(f"{c:>3}" for c in cols))
    L.append("  " + " ".join("---" for _ in cols))
    for r in rows:
        L.append("  " + " ".join(f"{r.get(c,0):>3}" for c in cols))
    return "\n".join(L)


def _wf_format(net, rows, clock) -> str:
    cols = [clock] + [i for i in net.inputs if i != clock] + net.outputs
    L = [" CHIP HIPPO · WAVEFORM"]
    L.append("  " + "─" * 54)
    # header
    L.append("  cyc " + " ".join(f"{c:>4}" for c in cols))
    for i, r in enumerate(rows):
        L.append(f"  {i:>3} " + " ".join(f"{r.get(c,0):>4}" for c in cols))
    return "\n".join(L)


def analyze(text: str, mode: str = "tt") -> Dict[str, Any]:
    if mode in ("wf", "wave", "waveform"):
        return waveform(text)
    return truth_table(text)

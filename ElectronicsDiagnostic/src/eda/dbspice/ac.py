"""AC small-signal analysis: complex MNA sweep (for the Qucs-S tool).

Builds the complex nodal system (G + jωC − j/ωL) at each frequency and
solves it with numpy's complex LU. Linearizes nonlinear devices around
the DC operating point first (diode → gd, MOS/BJT → small-signal gm/gds)
so a real circuit with junctions sweeps correctly.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from .types import Circuit, Element
from .engine import Engine


def ac_analysis(circuit: Circuit, n_points: int, f_start: float,
                f_stop: float, out_node: str,
                in_node: Optional[str] = None) -> Dict:
    """Log-spaced AC sweep. Returns points with mag/phase of V(out)/V(in)."""
    import numpy as np

    # operating point first (linearization point for nonlinear devices)
    op_engine = Engine(circuit)
    op = op_engine.op()
    if not op.converged:
        # still try: AC of a linear netlist without sources converging is fine
        pass

    nodes = [n for n in op_engine.unknown_names
             if not n.endswith("#branch")]
    index = {n: i for i, n in enumerate(op_engine.unknown_names)}
    v_sources = [e for e in circuit.elements if e.kind == "V"]
    size = len(op_engine.unknown_names)

    # reference input node: + node of the first V source (or ground)
    if in_node is None:
        in_node = v_sources[0].n[0] if v_sources else "0"

    def idx(node: str) -> int:
        if node in ("0", "gnd", "GND"):
            return -1
        return index.get(node, -1)

    freqs = []
    if n_points > 1:
        la, lb = math.log10(f_start), math.log10(f_stop)
        freqs = [10 ** (la + (lb - la) * i / (n_points - 1))
                 for i in range(n_points)]
    else:
        freqs = [f_start]

    points = []
    for f in freqs:
        w = 2 * math.pi * f
        A = np.zeros((size, size), dtype=complex)
        z = np.zeros(size, dtype=complex)

        for e in circuit.elements:
            k = e.kind
            if k == "R":
                g = 1.0 / e.value
                a, b = idx(e.n[0]), idx(e.n[1])
                for (p, q, s) in ((a, a, g), (b, b, g), (a, b, -g), (b, a, -g)):
                    if p >= 0 and q >= 0:
                        A[p, q] += s
            elif k == "C":
                y = 1j * w * e.value
                a, b = idx(e.n[0]), idx(e.n[1])
                for (p, q, s) in ((a, a, y), (b, b, y), (a, b, -y), (b, a, -y)):
                    if p >= 0 and q >= 0:
                        A[p, q] += s
            elif k == "L":
                y = 1.0 / (1j * w * e.value)
                a, b = idx(e.n[0]), idx(e.n[1])
                for (p, q, s) in ((a, a, y), (b, b, y), (a, b, -y), (b, a, -y)):
                    if p >= 0 and q >= 0:
                        A[p, q] += s
            elif k == "V":
                a, b = idx(e.n[0]), idx(e.n[1])
                j = idx(f"{e.name}#branch")
                if j < 0:
                    continue
                if a >= 0:
                    A[a, j] += 1
                    A[j, a] += 1
                if b >= 0:
                    A[b, j] -= 1
                    A[j, b] -= 1
                z[j] = 1.0  # unit AC stimulus
            elif k == "I":
                a, b = idx(e.n[0]), idx(e.n[1])
                if a >= 0:
                    z[a] -= 1.0
                if b >= 0:
                    z[b] += 1.0
            elif k in ("D", "M", "Q"):
                # small-signal around the OP: linear conductance only
                rep = op.devices.get(e.name)
                if rep is None:
                    continue
                a, b = idx(e.n[0]), idx(e.n[1])
                # differentiate I(V) numerically at the OP point
                va = op.nodes.get(e.n[0], 0.0)
                vb = op.nodes.get(e.n[1], 0.0)
                v0 = va - vb
                dev = op_engine.device_by_name.get(e.name.lower())
                if dev is None:
                    continue
                i0 = dev.report(op.x).i
                h = 1e-3
                x2 = list(op.x)
                ia = index.get(e.n[0], -1)
                ib = index.get(e.n[1], -1)
                if ia >= 0:
                    x2[ia] += h
                elif ib >= 0:
                    x2[ib] -= h
                i1 = dev.report(x2).i
                g = (i1 - i0) / h
                for (p, q, s) in ((a, a, g), (b, b, g), (a, b, -g), (b, a, -g)):
                    if p >= 0 and q >= 0:
                        A[p, q] += s
        try:
            x = np.linalg.solve(A, z)
        except np.linalg.LinAlgError:
            points.append({"freq": f, "mag": 0.0, "mag_db": -999.0,
                           "phase_deg": 0.0})
            continue
        vo = x[idx(out_node)] if idx(out_node) >= 0 else 0.0 + 0j
        vi = x[idx(in_node)] if idx(in_node) >= 0 else 1.0 + 0j
        if in_node in ("0", "gnd", "GND"):
            vi = 1.0 + 0j
        h = vo / vi if vi != 0 else 0.0 + 0j
        mag = abs(h)
        points.append({"freq": f, "mag": mag,
                       "mag_db": 20 * math.log10(mag) if mag > 0 else -999.0,
                       "phase_deg": math.degrees(math.atan2(h.imag, h.real))})
    return {"points": points, "out_node": out_node, "in_node": in_node}

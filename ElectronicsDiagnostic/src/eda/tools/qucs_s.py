"""Qucs-S-style AC analysis, powered by the real complex-MNA sweep
(eda.dbspice.ac): transfer function H(jω) over a log frequency sweep,
with nonlinear devices linearized around the DC operating point.

Netlist directives: ``.ac <n> <fstart> <fstop>`` and ``.out <node>``
(fall back: the last non-ground node, or the node furthest from the
first source).
"""
from __future__ import annotations

import math
from typing import Any, Dict, List

from .. import dbspice as DS
from ..dbspice.ac import ac_analysis


def analyze(text: str) -> Dict[str, Any]:
    """Run an AC sweep over a SPICE deck."""
    # SPICE convention: the first line is the title. A bare deck without
    # one would silently lose its first element to the title, so prepend a
    # title unless the first line clearly is one (comment/asterisk or not
    # an element letter).
    lines = [l for l in text.splitlines() if l.strip()]
    first = lines[0].lstrip() if lines else ""
    looks_element = (first and first[0].upper() in "VICRLDQMEXGSB"
                     and len(first.split()) >= 3)
    # a bare deck (no title line) would lose its first element to the
    # title: prepend one in that case
    if looks_element:
        circuit = DS.parse_spice("* ac\n" + text)
    else:
        circuit = DS.parse_spice(text)
    title = circuit.title
    out_node = ""
    # .out directive (tool extension)
    for line in text.splitlines():
        parts = line.split()
        if parts and parts[0].lower() == ".out" and len(parts) > 1:
            out_node = parts[1]
    # .ac analysis card from the parser
    ac_args = None
    for a in circuit.analyses:
        if a.type == "ac":
            ac_args = (int(a.step), a.start, a.stop)
            break
    if not out_node:
        non_gnd = [n for e in circuit.elements for n in e.n
                   if n not in ("0", "gnd")]
        out_node = non_gnd[-1] if non_gnd else "0"
    if not ac_args:
        ac_args = (10, 10.0, 100e3)
    n, f_start, f_stop = ac_args
    if f_start <= 0:
        f_start = 1.0
    if f_stop <= f_start:
        f_stop = f_start * 1000
    result = ac_analysis(circuit, n, f_start, f_stop, out_node)
    points = result["points"]
    cutoff = None
    if points:
        passband = max(p["mag_db"] for p in points)
        for p in points:
            if p["mag_db"] <= passband - 3:
                cutoff = p["freq"]
                break
    report = _format(title, points, cutoff, out_node)
    return {"title": title, "points": points, "cutoff": cutoff,
            "out_node": out_node, "in_node": result["in_node"],
            "report": report, "elements": len(circuit.elements)}


def _format(title: str, points: List[Dict], cutoff, out_node) -> str:
    L = [f" QUCS-S · AC ANALYSIS — {title} "]
    L.append(f"  output node: v({out_node}) / v(input source)")
    L.append("  " + "─" * 54)
    L.append(f"  {'freq':>10}  {'|H|':>10}  {'mag(dB)':>9}  {'phase':>8}")
    for p in points:
        f = p["freq"]
        fs = f"{f/1e6:.2f}M" if f >= 1e6 else (f"{f/1e3:.2f}k" if f >= 1e3 else f"{f:.1f}")
        L.append(f"  {fs:>10}  {p['mag']:>10.4f}  {p['mag_db']:>9.2f}"
                 f"  {p['phase_deg']:>7.1f}°")
    if cutoff:
        cf = (f"{cutoff/1e6:.2f} MHz" if cutoff >= 1e6
              else f"{cutoff/1e3:.2f} kHz" if cutoff >= 1e3
              else f"{cutoff:.1f} Hz")
        L.append("")
        L.append(f"  −3 dB cutoff ≈ {cf}")
    return "\n".join(L)

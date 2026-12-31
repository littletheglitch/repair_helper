"""LTspice-style circuit analysis, powered by the real DEADBOARD SPICE
engine (eda.dbspice): DC operating point with full Newton–Raphson,
nonlinear diode/BJT/MOS models, subcircuits, plus .dc sweeps and .tran.
"""
from __future__ import annotations

from typing import Any, Dict, List

from .. import dbspice as DS


def analyze(text: str) -> Dict[str, Any]:
    """Analyze a SPICE deck: run every analysis card it declares."""
    circuit = DS.parse_spice(text)
    engine = DS.Engine(circuit)
    analyses = engine.run()
    nodes: Dict[str, float] = {}
    currents: List[Dict[str, Any]] = []
    tran_info: List[Dict[str, Any]] = []
    power = 0.0
    report_lines = [f" LTSPICE · {circuit.title} "]
    report_lines.append("  " + "─" * 54)
    for kind, res in analyses:
        if kind == "op":
            report_lines.append(
                "  DC OPERATING POINT"
                + (f" — NOT CONVERGED ({res.strategy})"
                   if not res.converged
                   else f" (converged via {res.strategy} in {res.iterations} iters)"))
            report_lines.append("  " + "─" * 54)
            for n in sorted(res.nodes):
                report_lines.append(f"    v({n}) = {res.nodes[n]:.6f}")
                nodes[n] = res.nodes[n]
            for b in sorted(res.branches):
                report_lines.append(f"    {b} = {res.branches[b]:.4e}")
                currents.append({"name": b, "current": res.branches[b]})
            for name, dev in sorted(res.devices.items()):
                p = dev.p
                if abs(p) > 1e-9:
                    power += p
            report_lines.append(f"  total device power ≈ {power*1000:.3f} mW")
        elif kind == "dc":
            report_lines.append(f"  DC SWEEP of {res['src']}")
            report_lines.append("  " + "─" * 54)
            for v, p in zip(res["values"], res["points"]):
                sample = ", ".join(f"v({n})={p.nodes[n]:.4f}"
                                   for n in sorted(p.nodes)[:4])
                report_lines.append(f"    {v:>10.4f} V → {sample}")
            if res["points"]:
                nodes.update(res["points"][-1].nodes)
        elif kind == "tran":
            report_lines.append(
                f"  TRANSIENT: {res['steps']} steps"
                + (f", {res['rejected']} rejected" if res["rejected"] else "")
                + ("" if res["converged"] else " — FAILED: " + str(res.get("message"))))
            report_lines.append("  " + "─" * 54)
            keys = sorted(res["signals"])
            if keys:
                report_lines.append("  t→    " + "  ".join(f"{k:>12}" for k in keys[:5]))
                step = max(1, len(res["time"]) // 12)
                for i in range(0, len(res["time"]), step):
                    row = f"  {res['time'][i]:>7.2e}  " + "  ".join(
                        f"{res['signals'][k][i]:>12.4f}" for k in keys[:5])
                    report_lines.append(row)
                tran_info = [{"key": k, "time": res["time"], "values": v}
                             for k, v in res["signals"].items()]
    title = circuit.title
    return {"title": title, "nodes": nodes, "currents": currents,
            "power": power, "elements": len(circuit.elements),
            "tran": tran_info, "report": "\n".join(report_lines),
            "netlist": circuit}


def format_netlist(text: str) -> str:
    """Echo a parsed deck back as canonical SPICE (writer round-trip)."""
    circuit = DS.parse_spice(text)
    return DS.write_spice(circuit)

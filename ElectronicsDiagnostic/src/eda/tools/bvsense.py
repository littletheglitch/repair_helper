"""BVSense: compare real board measurements against a known-good reference.

The technician records measured voltages on a (faulty) board and supplies
a reference set (known-good board / boardview "good" values). BVSense
pairs each measurement with its reference, computes the delta, and gives
a verdict per rail:

    OK       within ±5% of nominal (or ±0.1V for small rails)
    DRIFT    5–15% off
    OFF      >15% off but nonzero
    DEAD     measured ≈ 0 on a rail that should be live
    REVERSED measured opposite polarity
    MISSING  no measurement for a reference rail
    EXTRA    measured rail not in reference

The reference can be inline text ("+5VALW 5.0 / +3VALW 3.3 / VIN 19.0"),
a known-good case, or — new — a .pcbfix.json board pair: solve both with
the real DEADBOARD engine and diff every rail (BVSense A/B).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

from .. import built_in_knowledge as BK


def _parse_rails(text: str) -> Dict[str, float]:
    """Parse 'rail value' pairs from free text (also reuses the rail
    aliases via the measurement parser)."""
    from .. import conversation as CV
    out: Dict[str, float] = {}
    for m in CV.parse_measurements(text):
        if m["kind"] == "voltage":
            out[m["rail"]] = m["value"]
    # also catch bare "VIN 19.0" / "+5VALW 5V" pairs the alias table covers
    return out


def _verdict(rail: str, measured: float, ref: float) -> Dict[str, Any]:
    if ref == 0 and measured == 0:
        status, note = "OK", "both zero"
    elif measured == 0 and ref > 0:
        status, note = "DEAD", "rail dead (should be live)"
    elif ref == 0 and measured != 0:
        status, note = "EXTRA", "rail live but reference is 0"
    else:
        delta = measured - ref
        rel = abs(delta) / abs(ref) if ref else 0.0
        # polarity reversal
        if (ref > 0) != (measured > 0) and abs(measured) > abs(ref) * 0.1:
            status, note = "REVERSED", f"polarity flipped ({delta:+.2f}V)"
        elif rel <= 0.05 or abs(delta) <= 0.1:
            status, note = "OK", f"Δ={delta:+.3f}V ({rel*100:.1f}%)"
        elif rel <= 0.15:
            status, note = "DRIFT", f"Δ={delta:+.3f}V ({rel*100:.1f}%)"
        else:
            status, note = "OFF", f"Δ={delta:+.3f}V ({rel*100:.1f}%)"
    return {"rail": rail, "measured": measured, "reference": ref,
            "status": status, "note": note}


def compare(measured_text: str, reference_text: str) -> Dict[str, Any]:
    """Compare measured voltages against a known-good reference."""
    meas = _parse_rails(measured_text)
    ref = _parse_rails(reference_text)
    rows: List[Dict[str, Any]] = []
    all_rails = list(dict.fromkeys(list(ref.keys()) + list(meas.keys())))
    for rail in all_rails:
        if rail in meas and rail in ref:
            rows.append(_verdict(rail, meas[rail], ref[rail]))
        elif rail in ref:
            rows.append({"rail": rail, "measured": None, "reference": ref[rail],
                         "status": "MISSING", "note": "not measured"})
        else:
            rows.append({"rail": rail, "measured": meas[rail], "reference": None,
                         "status": "EXTRA", "note": "not in reference"})
    # rank: DEAD > REVERSED > OFF > DRIFT > MISSING > EXTRA > OK
    rank = {"DEAD": 0, "REVERSED": 1, "OFF": 2, "DRIFT": 3,
            "MISSING": 4, "EXTRA": 5, "OK": 6}
    suspicious = sorted([r for r in rows if r["status"] != "OK"],
                        key=lambda r: rank.get(r["status"], 9))
    summary = {s: sum(1 for r in rows if r["status"] == s)
               for s in ["OK", "DRIFT", "OFF", "DEAD", "REVERSED",
                         "MISSING", "EXTRA"]}
    report = _format(rows, suspicious, summary)
    return {"rows": rows, "suspicious": suspicious, "summary": summary,
            "report": report}


def _format(rows, suspicious, summary) -> str:
    L = [" BVSENSE · MEASUREMENT vs KNOWN-GOOD"]
    L.append("  " + "─" * 54)
    L.append(f"  {'rail':<10} {'meas':>8} {'ref':>8}  {'status':<10} note")
    for r in sorted(rows, key=lambda d: d["rail"]):
        m = f"{r['measured']:.2f}" if r["measured"] is not None else "—"
        ref = f"{r['reference']:.2f}" if r["reference"] is not None else "—"
        L.append(f"  {r['rail']:<10} {m:>8} {ref:>8}  {r['status']:<10} "
                 f"{r['note']}")
    L.append("")
    s = " · ".join(f"{k}={v}" for k, v in summary.items() if v)
    L.append(f"  summary: {s}")
    if suspicious:
        L.append("")
        L.append("  chase in this order:")
        for i, r in enumerate(suspicious[:5], 1):
            L.append(f"    {i}. {r['rail']} — {r['status']} ({r['note']})")
    return "\n".join(L)


# ---------------- A/B board comparison (real solver) ----------------

def compare_boards(faulty_path: str, good_path: str) -> Dict[str, Any]:
    """Solve two .pcbfix.json boards and diff every named rail.

    The good board can be the same file with faults cleared (pass the same
    path twice: the reference is then the fault-repaired board).
    """
    from ..dbspice.pcbfix import load_file
    from ..dbspice import solver as S
    import copy

    sc_bad = load_file(faulty_path)
    sc_good = load_file(good_path)
    if faulty_path == good_path:
        # reference = the same board with every fault cleared
        board = copy.deepcopy(sc_good["board"])
        for c in board.get("components", []):
            st = c.setdefault("state", {})
            st.pop("leak", None)
            st.pop("burnt", None)
            st["cold"] = []
            st.pop("drift", None)
            st["reversed"] = False
        sc_good["board"] = board
    s_bad = S.solve_board(sc_bad["board"], {"powerState": "S0"})
    s_good = S.solve_board(sc_good["board"], {"powerState": "S0"})

    # named rails present in either solve
    def rails_of(solve):
        out = {}
        for n, v in solve.op.nodes.items():
            if re.match(r"^(\+|\d|V)", n) and any(
                    ch.isdigit() for ch in n) and len(n) < 20:
                out[n] = v
        return out

    bad_rails, good_rails = rails_of(s_bad), rails_of(s_good)
    rows = []
    for rail in sorted(set(bad_rails) | set(good_rails)):
        m = bad_rails.get(rail)
        r = good_rails.get(rail)
        if m is None or r is None:
            continue
        if abs(r) < 0.05 and abs(m) < 0.05:
            continue  # unpowered / silent nets
        rows.append(_verdict(rail, m, r))
    suspicious = sorted([x for x in rows if x["status"] != "OK"],
                        key=lambda x: {"DEAD": 0, "REVERSED": 1, "OFF": 2,
                                       "DRIFT": 3, "MISSING": 4,
                                       "EXTRA": 5, "OK": 6}.get(x["status"], 9))
    report = _format_ab(sc_bad["meta"]["title"], rows, suspicious)
    return {"rows": rows, "suspicious": suspicious, "report": report}


def _format_ab(title, rows, suspicious) -> str:
    L = [f" BVSENSE · A/B BOARD DIFF — {title[:44]} "]
    L.append("  (both boards solved with the SPICE+PWR engine)")
    L.append("  " + "─" * 54)
    L.append(f"  {'rail':<16} {'faulty':>8} {'good':>8}  {'status':<8}")
    for r in rows:
        L.append(f"  {r['rail']:<16} {r['measured']:>8.3f} {r['reference']:>8.3f}"
                 f"  {r['status']:<8}")
    if suspicious:
        L.append("")
        L.append("  chase in this order:")
        for i, r in enumerate(suspicious[:5], 1):
            L.append(f"    {i}. {r['rail']} — {r['status']} ({r['note']})")
    else:
        L.append("")
        L.append("  all rails match — the fault is not on a power rail")
    return "\n".join(L)

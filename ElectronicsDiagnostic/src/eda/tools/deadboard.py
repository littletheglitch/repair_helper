"""DEADBOARD: real fault-finding practice on real boards.

Powered by the native port of the DEADBOARD engine (eda.dbspice): loads
the real .pcbfix.json scenarios shipped with the suite (MNT Reform 2,
Antmicro Jetson Nano — hundreds of parts, real copper geometry), puts
the board on a simulated bench, and lets the technician:

  list                 — scenarios bundled with the suite
  start <id>           — load the faulty board (deep copy)
  bench                — power it up: rail voltages + objectives status
  probe <ref> [pad]    — DMM on a part (volts at power-up)
  ohm <ref> [pad pad]  — resistance between two pads (supply off)
  diode <ref>          — diode-mode reading across a part
  fix <ref>            — replace/clean a part (clears its faults)
  check                — run the test bench (objectives)
  hint                 — the scenario's hints
  guess <fault> | <test> — scored diagnosis

Solving is real: connectivity → netlist → behavioral converters →
Newton-Raphson. A shorted cap folds the rail back exactly as the real
DEADBOARD does.
"""
from __future__ import annotations

import copy
import json
import os
from typing import Any, Dict, List, Optional

from .. import config
from ..dbspice.pcbfix import load_file, parse_scenario
from ..dbspice import solver as S
from ..dbspice.connectivity import build_connectivity
from ..dbspice import dmm as DMM


def _file() -> str:
    return str(config.runtime_dir() / "deadboard_progress.json")


# ---------------- bundled scenarios ----------------

def _demo_dir() -> Optional[str]:
    """Directory of bundled .pcbfix.json demo boards (read-only resource)."""
    from .. import config as cfg
    root = cfg.app_root()
    rsrc = cfg.resource_root()
    for cand in (rsrc / "vendor" / "deadboard" / "public" / "demos",
                 rsrc / "vendor" / "deadboard" / "demos",
                 root / "vendor" / "deadboard" / "public" / "demos",
                 root / "vendor" / "deadboard" / "demos",
                 root / "demos"):
        if cand.is_dir() and any(cand.glob("*.pcbfix.json")):
            return str(cand)
    return None


def _catalog() -> List[Dict[str, Any]]:
    """All bundled scenarios (id, title, difficulty, faults, parts)."""
    import glob
    out = []
    demo = _demo_dir()
    if demo:
        for path in sorted(glob.glob(os.path.join(demo, "*.pcbfix.json"))):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                meta = raw.get("meta", {})
                faults = []
                for c in raw.get("board", {}).get("components", []):
                    st = c.get("state", {})
                    if st.get("burnt"):
                        faults.append(f"{c['ref']} burnt")
                    elif st.get("leak"):
                        faults.append(f"{c['ref']} leak {st['leak']['ohms']}Ω")
                    elif st.get("cold"):
                        faults.append(f"{c['ref']} cold joint")
                    elif st.get("reversed"):
                        faults.append(f"{c['ref']} reversed")
                out.append({
                    "id": raw.get("id") or os.path.basename(path),
                    "path": path,
                    "title": meta.get("title", "?"),
                    "difficulty": meta.get("difficulty", 2),
                    "parts": len(raw.get("board", {}).get("components", [])),
                    "faults": faults,
                    "objectives": len(raw.get("objectives", [])),
                    "hints": meta.get("hints", []),
                    "description": meta.get("description", ""),
                })
            except (json.JSONDecodeError, KeyError, OSError):
                continue
    return out


def _load_progress() -> Dict[str, Any]:
    if not os.path.exists(_file()):
        return {"completed": {}, "scores": {}}
    try:
        with open(_file(), "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {"completed": {}, "scores": {}}


def _save_progress(p: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(_file()), exist_ok=True)
    with open(_file(), "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False, indent=2)


# ---------------- the active bench (module state) ----------------

_BENCH: Dict[str, Any] = {"scenario": None, "board": None, "conn": None,
                          "solve": None}


def _start(id_or_path: str) -> Optional[Dict]:
    cat = _catalog()
    entry = next((c for c in cat if c["id"] == id_or_path
                  or os.path.basename(c["path"]) == id_or_path), None)
    if entry is None and os.path.exists(id_or_path):
        entry = {"id": os.path.basename(id_or_path), "path": id_or_path,
                 "title": id_or_path}
    if entry is None:
        return None
    sc = load_file(entry["path"])
    sc["_objectives"] = sc["objectives"]
    _BENCH["scenario"] = sc
    _BENCH["board"] = sc["board"]  # the faulty board (mutable)
    _BENCH["board"]["_objectives"] = sc["objectives"]
    _BENCH["conn"] = None
    _BENCH["solve"] = None
    return sc


def _bench() -> Dict[str, Any]:
    board = _BENCH["board"]
    if board is None:
        return {}
    conn = _BENCH.get("conn") or build_connectivity(board)
    _BENCH["conn"] = conn
    solve = S.solve_board(board, {"powerState": "S0"})
    _BENCH["solve"] = solve
    return {"solve": solve, "conn": conn, "board": board}


# ---------------- commands ----------------

def list_scenarios() -> str:
    p = _load_progress()
    cat = _catalog()
    L = [" DEADBOARD · FAULT-FINDING PRACTICE (real boards, real solver)"]
    L.append("  " + "─" * 54)
    if not cat:
        L.append("  (no bundled .pcbfix.json boards found)")
        L.append("  drop boards into vendor/deadboard/public/demos/")
        return "\n".join(L)
    for s in cat:
        done = "✓" if s["id"] in p.get("completed", {}) else " "
        best = p.get("scores", {}).get(s["id"], "—")
        L.append(f"  [{done}] {s['id'][:28]:<28} {s['title'][:40]}")
        L.append(f"        {s['parts']} parts · {s['objectives']} objectives"
                 f" · difficulty {s['difficulty']}/5 · best {best}/100")
    L.append("")
    L.append("  start <id> → bench → probe/ohm/diode → fix <ref> → check")
    L.append("  guess <fault> | <first test> to score the diagnosis")
    return "\n".join(L)


def start(id_or_path: str) -> str:
    sc = _start(id_or_path)
    if sc is None:
        return f" scenario '{id_or_path}' not found — try 'deadboard list'"
    L = [f" DEADBOARD · {sc['id']} — {sc['meta']['title']}"]
    L.append("  " + "─" * 54)
    L.append(f"  board: {len(sc['board']['components'])} parts,"
             f" {len(sc['board']['traces'])} traces,"
             f" {len(sc['board']['vias'])} vias")
    desc = sc["meta"]["description"]
    L.append("  " + (desc[:100] + "…" if len(desc) > 100 else desc))
    L.append("")
    L.append("  commands: bench · probe <ref> · ohm <ref> · diode <ref>")
    L.append("            fix <ref> · check · hint · guess <fault> | <test>")
    return "\n".join(L)


def bench() -> str:
    if _BENCH["board"] is None:
        return " no scenario loaded — 'deadboard start <id>' first"
    b = _bench()
    solve = b["solve"]
    sc = _BENCH["scenario"]
    L = [" DEADBOARD · BENCH (power up, SPICE + PWR)"]
    L.append("  " + "─" * 54)
    if not solve.op.converged:
        L.append("  ⚠ solve did not converge")
    # rails: named voltage rails
    rails = sorted((n, v) for n, v in solve.op.nodes.items()
                   if n.startswith(("+", "3", "5", "1", "30")) or "_V" in n
                   or n in ("VIN", "VSYS"))
    shown = 0
    for n, v in rails:
        if shown >= 10:
            break
        L.append(f"  v({n}) = {v:.3f} V")
        shown += 1
    results = S.check_objectives(_BENCH["board"], solve)
    if results:
        L.append("")
        L.append("  test bench:")
        for r in results:
            ok = "PASS" if r["pass"] else "FAIL"
            v = r.get("value")
            vs = f"{v:.3f} V" if isinstance(v, (int, float)) else "?"
            L.append(f"    [{ok}] {r['type']}@{r['ref']}: {vs}"
                     + (f" (want {r['min']}–{r['max']} V)"
                        if r["type"] == "voltage" else ""))
    return "\n".join(L)


def probe(ref: str, pad: Optional[str] = None) -> str:
    if _BENCH["board"] is None:
        return " no scenario loaded"
    b = _bench()
    solve, conn = b["solve"], b["conn"]
    board = _BENCH["board"]
    net = DMM.net_of_pad(board, conn, ref, pad or "1")
    if net < 0:
        c = next((x for x in board["components"] if x["ref"] == ref), None)
        if c is None:
            return f" part {ref} not found"
        pads = [p["name"] for p in c["pads"]]
        return f" {ref} pads: {', '.join(pads)} — probe <ref> <pad>"
    node = solve.netlist.net_node.get(net)
    v = solve.op.nodes.get(node) if node else None
    return (f" DMM VDC at {ref}.{pad or '1'} → {v:.3f} V"
            if isinstance(v, (int, float)) else f" node not energized")


def ohm(ref: str, pad_a: str = "1", pad_b: str = "2") -> str:
    if _BENCH["board"] is None:
        return " no scenario loaded"
    board, conn = _BENCH["board"], _BENCH["conn"] or build_connectivity(_BENCH["board"])
    _BENCH["conn"] = conn
    a = DMM.net_of_pad(board, conn, ref, pad_a)
    bnet = DMM.net_of_pad(board, conn, ref, pad_b)
    if a < 0 or bnet < 0:
        return f" {ref}.{pad_a}/{pad_b} not probeable"
    r = DMM.measure_ohms(board, conn, a, bnet)
    beep = " · CONTINUITY BEEP" if r.beep else ""
    sub = f" ({r.sub})" if r.sub else ""
    return f" DMM Ω {ref}.{pad_a}↔{ref}.{pad_b} → {r.text}{beep}{sub}"


def diode(ref: str) -> str:
    if _BENCH["board"] is None:
        return " no scenario loaded"
    board, conn = _BENCH["board"], _BENCH["conn"] or build_connectivity(_BENCH["board"])
    _BENCH["conn"] = conn
    a = DMM.net_of_pad(board, conn, ref, "1")
    b = DMM.net_of_pad(board, conn, ref, "2")
    if a < 0 or b < 0:
        return f" {ref} not probeable"
    fwd = DMM.measure_diode(board, conn, a, b)
    rev = DMM.measure_diode(board, conn, b, a)
    return (f" DMM diode {ref}: fwd {fwd.text} · rev {rev.text}")


def fix(ref: str) -> str:
    if _BENCH["board"] is None:
        return " no scenario loaded"
    ok = S.remove_fault(_BENCH["board"], ref)
    _BENCH["conn"] = None  # connectivity may change
    return (f" replaced/cleaned {ref} — faults cleared" if ok
            else f" part {ref} not found")


def check() -> str:
    if _BENCH["board"] is None:
        return " no scenario loaded"
    b = _bench()
    results = S.check_objectives(_BENCH["board"], b["solve"])
    if not results:
        return " scenario has no objectives"
    L = [" DEADBOARD · TEST BENCH"]
    L.append("  " + "─" * 54)
    all_pass = True
    for r in results:
        ok = r["pass"]
        all_pass &= ok
        v = r.get("value")
        vs = f"{v:.3f} V" if isinstance(v, (int, float)) else "?"
        L.append(f"  [{'PASS' if ok else 'FAIL'}] {r['type']}@{r['ref']}: {vs}"
                 + (f" (want {r['min']}–{r['max']} V)"
                    if r["type"] == "voltage" else ""))
    if all_pass:
        L.append("")
        L.append("  ✔ board repaired — all objectives pass")
        try:
            from .. import edu as _EDU
            b = _EDU.award(_EDU.XP["repair_solved"], "deadboard solved",
                           "deadboard", None)
            L.append(f"  campus: +{_EDU.XP['repair_solved']} XP · "
                     f"{_EDU.streak_summary()}")
            if b["badges"]:
                L.append("  🏅 New badge(s): " + ", ".join(
                    _EDU.BADGES[k]["name"] for k in b["badges"]))
        except Exception:
            pass
    return "\n".join(L)


def hint(id_or_path: str = "") -> str:
    sc = _BENCH["scenario"]
    if sc is None:
        return " no scenario loaded"
    L = [f" DEADBOARD · HINTS — {sc['id']}"]
    L.append("  " + "─" * 54)
    for i, h in enumerate(sc["meta"].get("hints") or [], 1):
        L.append(f"  {i}. {h}")
    return "\n".join(L)


def grade(fault_text: str, test_text: str) -> Dict[str, Any]:
    """Score a diagnosis against the scenario's planted faults."""
    sc = _BENCH["scenario"]
    if sc is None:
        return {"error": "no scenario loaded"}
    cat = _catalog()
    entry = next((c for c in cat if c["id"] == sc["id"]), None)
    ft, tt = fault_text.lower(), test_text.lower()
    fault_score, fault_feedback = 0, "fault not identified"
    if entry and entry["faults"]:
        # any planted fault whose ref + kind appears in the guess
        for f in entry["faults"]:
            ref = f.split()[0]
            kind = ("short" if "leak" in f else
                    "open" if "burnt" in f or "cold" in f else
                    "reversed" if "reversed" in f else "?")
            if ref.lower() in ft and (kind in ft or "leak" in ft
                                      or "fault" in ft):
                fault_score = 50
                fault_feedback = f"fault matched: {f}"
                break
            if ref.lower() in ft:
                fault_score = 25
                fault_feedback = f"partial: found {ref}, but the fault kind was {kind}"
                break
    else:
        # no catalog faults (custom board): accept any concrete ref+fault
        if ft.strip():
            fault_score = 25
            fault_feedback = "noted (custom board has no planted faults)"
    test_score, test_feedback = 0, "first test not on the expected path"
    good_tests = ("ohm", "resistance", "r-to-gnd", "diode", "volt",
                  "voltage", "probe", "measure")
    for k in good_tests:
        if k in tt:
            test_score = 50
            test_feedback = f"first test on track: '{k}'"
            break
    total = fault_score + test_score
    p = _load_progress()
    sid = sc["id"]
    p.setdefault("completed", {})[sid] = True
    p.setdefault("scores", {})
    if total > p["scores"].get(sid, 0):
        p["scores"][sid] = total
    _save_progress(p)
    report = _grade_format(sid, total, fault_feedback, test_feedback)
    return {"score": total, "report": report, "passed": total >= 75}


def _grade_format(sid, total, ff, tf) -> str:
    L = [f" DEADBOARD · GRADE — {sid}"]
    L.append("  " + "─" * 54)
    L.append(f"  score: {total}/100  " + ("PASS" if total >= 75 else "RETRY"))
    L.append(f"  fault: {ff}")
    L.append(f"  test:  {tf}")
    return "\n".join(L)


# ---------------- legacy API (used by the TUI dispatcher) ----------------

def show(id_or_path: str) -> str:
    return start(id_or_path)


def scenario(id_or_path: str) -> Optional[Dict[str, Any]]:
    return None  # scenarios are files now; catalog() lists them

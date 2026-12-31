"""FAULTFINDER: the repair-bench game (geekychris's fault-finder trainer,
natively ported — see eda.edaff).

One of the 81 bundled circuits secretly gets a fault. Probe it with the
meter (every reading costs time units), then call it: name the part and
its defect. Score 1000 at par (3 time units) or less; 8 % off per unit
over, 40 % per wrong call. Practice shows the reference voltages,
Challenge shows nothing but your readings, Teach-me walks three
hand-written jobs step by step.

Commands:
  ff list [group|query]          the circuit library (81 circuits)
  ff new [practice|challenge] [level 1-3] [circuit <id>] [seed N]
  ff teach [led-backwards|bjt-open-base|555-dry-cap]
  ff teach next                  advance the guided steps
  ff v|ohm|dio|cont <ref>.<pin> [<ref>.<pin>]   measurements
  ff scope <ref>.<pin>           the waveform (2 units)
  ff table                       the expected-voltage table (practice)
  ff call <ref> <kind> [nets A B | net N]       call it
  ff reveal                      give up: the fault + the expert's path
  ff score                       your progress
"""
from __future__ import annotations

import json
import os
from typing import Dict, List, Optional

from .. import config
from ..edaff import library as L
from ..edaff.en import parse, fmt
from ..edaff.game import (new_game, judge, score as score_fn, record,
                          expert_path, voltage_table, complaint,
                          scenario_game, step_readings, empty_progress,
                          average_probes, KINDS)
from ..edaff.faults import pin_label
from ..edaff.meter import measure, COST, MODES

# ---------------- progress ----------------

def _file() -> str:
    return str(config.runtime_dir() / "faultfinder_progress.json")


def _load_progress() -> Dict:
    if not os.path.exists(_file()):
        return empty_progress()
    try:
        with open(_file(), "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return empty_progress()


def _save_progress(p: Dict) -> None:
    os.makedirs(os.path.dirname(_file()), exist_ok=True)
    with open(_file(), "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False, indent=1)


# ---------------- the active game (module state) ----------------

_S: Dict[str, object] = {"game": None, "mode": "challenge",
                         "time": 0, "wrong": 0, "probes": 0,
                         "teach_i": 0, "over": False}


def _pins_of(ref: str) -> List[str]:
    g = _S["game"]
    part = next((p for p in g["c"]["parts"] if p["ref"] == ref), None)
    if not part:
        return []
    return L.pins_of(part)


def _parse_pin(tok: str) -> Optional[str]:
    """Accept 'R1.2', 'Q1.B', 'J1.+' ('.' inside the pin name too)."""
    g = _S["game"]
    if not g:
        return None
    ref = tok.split(".", 1)[0]
    for p in g["c"]["parts"]:
        if p["ref"] == ref and ("." + p["ref"] + ".") not in tok:
            for pin in L.pins_of(p):
                if tok == f"{ref}.{pin}":
                    return tok
    return None


# ---------------- commands ----------------

def list_circuits(query: str = "") -> str:
    lines = [" FAULTFINDER · THE CIRCUIT LIBRARY",
             "  (one of these secretly gets a fault)"]
    lines.append("  " + "─" * 54)
    cs = L.search(query) if query else L.list_circuits()
    if not cs:
        return f" no circuit matches '{query}'"
    groups: Dict[str, List] = {}
    for c in cs:
        groups.setdefault(c["group"], []).append(c)
    for gname, circs in groups.items():
        g = next(x for x in L.group_list() if x["id"] == gname)
        lines.append(f"  ▸ {g['title']}  ({len(circs)})")
        for c in circs[:8]:
            lines.append(f"      {c['id']:<28} {c['title'][:38]}")
        if len(circs) > 8:
            lines.append(f"      … +{len(circs) - 8} more")
    lines.append("")
    lines.append(f"  {len(cs)} circuits · ff new challenge 2 [circuit <id>]")
    return "\n".join(lines)


def new(mode: str = "challenge", level: int = 2, circuit: str = "",
        seed: Optional[int] = None) -> str:
    import random
    opts = {"build": "pcb", "level": level}
    if circuit:
        opts["circuit"] = circuit
    if seed:
        opts["seed"] = seed
    else:
        opts["seed"] = random.randrange(1, 2 ** 31)
    try:
        g = new_game(opts)
    except RuntimeError:
        return " no visible fault found — try another circuit or level"
    _S.update(game=g, mode=mode, time=0, wrong=0, probes=0,
              teach_i=0, over=False)
    c = g["c"]
    L_ = [" FAULTFINDER · NEW JOB"]
    L_.append("  " + "─" * 54)
    L_.append(f"  circuit:  {c['title']}  ({c['id']}, level "
              f"{c.get('level', 1)})")
    if c.get("summary"):
        L_.append(f"  what it is: {c['summary'][:80]}")
    L_.append(f"  build:     routed PCB · parts: "
              + ", ".join(f"{p['ref']}({p['type']})" for p in c["parts"][:8])
              + ("…" if len(c["parts"]) > 8 else ""))
    L_.append("")
    L_.append(f"  the complaint: {_cap_first(complaint(g))}")
    L_.append("")
    if mode == "practice":
        L_.append("  PRACTICE — the expected voltages are shown (ff table)")
    else:
        L_.append("  CHALLENGE — only your readings; call it when ready")
    L_.append("  meter: ff v|ohm|dio|cont|scope <ref>.<pin> [black] "
              "(each costs time)")
    L_.append("         ff call <ref> <kind> · ff reveal")
    return "\n".join(L_)


def _cap_first(s: str) -> str:
    return s[0].upper() + s[1:] if s else s


def teach(which: str = "") -> str:
    if which in ("", "list"):
        L_ = [" FAULTFINDER · TEACH ME",
              "  " + "─" * 54]
        from ..edaff.game import SCENARIOS
        for s in SCENARIOS:
            L_.append(f"  ff teach {s['id']:<16} {s['title']}")
        L_.append("")
        L_.append("  ff teach <id> starts; ff teach next advances")
        return "\n".join(L_)
    if which == "next":
        g = _S["game"]
        if not g or "scenario" not in g:
            return " no teach-me job running — ff teach <id>"
        s = g["scenario"]
        i = _S["teach_i"]
        if i >= len(s["steps"]):
            _S["over"] = True
            return _finish(reveal=False, solved=False, note="")
        step = s["steps"][i]
        _S["teach_i"] = i + 1
        L_ = [f" TEACH · {s['title']} — step {i + 1} of {len(s['steps'])}"]
        L_.append("  " + "─" * 54)
        L_.append("  " + step["text"])
        rd = step_readings(g, step)
        if rd:
            after = step["after"].replace("{r}", rd["r"]).replace("{g}", rd["g"])
            L_.append("")
            L_.append(f"  ► reading: {rd['r']}   (a good one reads {rd['g']})")
            L_.append("  " + after)
        else:
            L_.append("")
            L_.append("  " + step.get("after", ""))
        if _S["teach_i"] < len(s["steps"]):
            L_.append("")
            L_.append("  ff teach next →")
        else:
            L_.append("")
            L_.append("  that's the diagnosis. ff teach <id> for another.")
            _S["over"] = True
        return "\n".join(L_)
    g = scenario_game(which)
    if g is None:
        return f" unknown scenario '{which}' — ff teach list"
    _S.update(game=g, mode="teach", time=0, wrong=0, probes=0,
              teach_i=0, over=False)
    s = g["scenario"]
    return (f" TEACH · {s['title']}\n  {'─' * 54}\n"
            f"  {_cap_first(complaint(g))}.\n"
            f"  guided: ff teach next walks the expert's steps.")


def _measure(mode: str, red: str, black: Optional[str] = "") -> str:
    g = _S["game"]
    if not g or _S["over"]:
        return " no job running — ff new / ff teach <id>"
    if black == "":
        black = None
    for pin in (red, black):
        if pin and not _parse_pin(pin):
            ref = pin.split(".")[0]
            pins = _pins_of(ref)
            if not pins:
                return f" no part {ref} on this board"
            return f" {ref} pins: {', '.join(f'{ref}.{p}' for p in pins)}"
    mode = {"v": "volts", "ohm": "ohms", "dio": "diode",
            "cont": "cont", "scope": "scope"}[mode]
    spec = {"mode": mode, "red": red}
    if black:
        spec["black"] = black
    m = measure(g, spec)
    _S["time"] += m["cost"]
    _S["probes"] += 1
    verb = {"volts": "DC VOLTS", "ohms": "OHMS (power off)",
            "diode": "DIODE TEST (power off)",
            "cont": "CONTINUITY (power off)",
            "scope": "SCOPE"}[mode]
    bl = f" ↔ {black}" if black else " ↔ GND"
    L_ = [f" FAULTFINDER · {verb} — {red}{bl}"]
    L_.append("  " + "─" * 54)
    L_.append(f"  {m['text']}")
    if mode == "scope" and m.get("stats"):
        st = m["stats"]
        if st["pp"] >= 0.05:
            extra = (f"  pp {fmt(st['pp'], 'V')} · avg {fmt(st['avg'], 'V')}"
                     + (f" · {fmt(st['freq'], 'Hz')}"
                        if st["freq"] == st["freq"] else ""))
            L_.append(extra)
    L_.append("")
    L_.append(f"  time spent: {_S['time']} units · "
              f"probe moves: {_S['probes']}")
    return "\n".join(L_)


def volts(red: str, black: str = "") -> str:
    return _measure("v", red, black)


def ohms(red: str, black: str = "") -> str:
    return _measure("ohm", red, black)


def diode(red: str, black: str = "") -> str:
    return _measure("dio", red, black)


def continuity(red: str, black: str = "") -> str:
    return _measure("cont", red, black)


def scope(red: str, black: str = "") -> str:
    return _measure("scope", red, black)


def table() -> str:
    g = _S["game"]
    if not g:
        return " no job running"
    rows = voltage_table(g)
    L_ = [" FAULTFINDER · EXPECTED VOLTAGES (the good circuit)",
          "  " + "─" * 54]
    for t in rows[:14]:
        good = t["good"]
        gs = (f"{fmt(good['min'], 'V')}…{fmt(good['max'], 'V')}"
              if good["pp"] > 0.2 else fmt(good["avg"], "V"))
        mark = "  " if not t["wrong"] else "× "
        L_.append(f"  {mark}{t['net']:<14} {gs:>14}"
                  f"   ({', '.join(t['pins'][:3])})")
    if len(rows) > 14:
        L_.append(f"  … +{len(rows) - 14} more nets")
    return "\n".join(L_)


def call(ref: str, kind: str, arg1: str = "", arg2: str = "") -> str:
    g = _S["game"]
    if not g or _S["over"]:
        return " no job running"
    if kind not in KINDS:
        kinds = ", ".join(sorted(KINDS))
        return f" unknown fault kind '{kind}'\n kinds: {kinds}"
    guess = {"ref": ref, "kind": kind}
    if arg1 and arg2:
        guess["nets"] = [arg1, arg2]
    elif arg1:
        guess["net"] = arg1
    r = judge(g, guess)
    if r["ok"]:
        return _finish(reveal=True, solved=True)
    _S["wrong"] += 1
    _S["time"] += 1
    if not r["part"]:
        return (f" ✗ wrong part — {ref} is not it. "
                f"({_S['wrong']} wrong call{'s' if _S['wrong'] > 1 else ''}, "
                f"−40 % each)")
    return (f" ✗ right part, wrong defect on {ref}. "
            f"({_S['wrong']} wrong call{'s' if _S['wrong'] > 1 else ''})")


def reveal() -> str:
    g = _S["game"]
    if not g:
        return " no job running"
    return _finish(reveal=True, solved=False)


def _finish(reveal: bool, solved: bool, note: str = "") -> str:
    g = _S["game"]
    f = g["fault"]
    pts = score_fn(_S["time"], _S["wrong"], _S["mode"], solved) \
        if solved else 0
    _S["over"] = True
    # progress
    p = _load_progress()
    p = record(p, {"circuit": g["c"]["id"], "kind": f["kind"],
                   "solved": solved, "probes": _S["probes"],
                   "time": _S["time"], "points": pts, "mode": _S["mode"],
                   "at": 0})
    _save_progress(p)
    L_ = [" FAULTFINDER · " + ("SOLVED" if solved else "REVEALED")]
    L_.append("  " + "─" * 54)
    if f.get("nets"):
        fault_line = f"{f['desc']} ({'+'.join(f['nets'])})"
    elif f.get("net"):
        fault_line = f"{f['desc']} (net {f['net']})"
    else:
        fault_line = f["desc"]
    L_.append(f"  the fault: {fault_line}")
    if solved:
        L_.append(f"  score: {pts}/1000  (time {_S['time']} units, "
                  f"{_S['probes']} probes, {_S['wrong']} wrong)")
    else:
        L_.append(f"  score: 0 (unsolved) · time {_S['time']} units, "
                  f"{_S['probes']} probes")
    L_.append("")
    L_.append("  the expert's path:")
    for i, s in enumerate(expert_path(g), 1):
        L_.append(f"   {i}. {s}")
    L_.append("")
    L_.append("  ff new for another job · ff teach for a guided one")
    return "\n".join(L_)


def score_report() -> str:
    p = _load_progress()
    L_ = [" FAULTFINDER · YOUR PROGRESS", "  " + "─" * 54]
    if not p.get("played"):
        L_.append("  no jobs yet — ff new")
        return "\n".join(L_)
    L_.append(f"  jobs played {p['played']} · solved {p['solved']} "
              f"· points {p['points']}")
    if p["solved"]:
        L_.append(f"  average probes per fix: "
                  f"{average_probes(p):.1f} · time per fix: "
                  f"{p['time'] / p['solved']:.1f} units")
    byk = sorted(p.get("byKind", {}).items(),
                 key=lambda kv: -kv[1]["played"])[:6]
    if byk:
        L_.append("  by fault kind:")
        for k, v in byk:
            L_.append(f"    {KINDS.get(k, (k,))[0]:<34} "
                      f"{v['solved']}/{v['played']}")
    return "\n".join(L_)

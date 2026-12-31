"""Integrated diagnostic tools for Electronics Diagnostic Suite.

Seven offline tools, each a self-contained module exposed through the TUI:

  canifol    integrated repair-shop queue (customer/job/status)
  ltspice    circuit DC operating-point analysis (MNA solver)
  trace      BoardView parser + ASCII render + net search
  bvsense    measured-vs-known-good comparison
  deadboard  fault-finding practice scenarios (scored)
  qucs_s     AC sweep (transfer function H(jω))
  chiphippo  digital logic simulator (truth table / waveform)

Every tool returns a dict with at least ``report`` (human-readable,
ANSI-safe plain text for the TUI). The ``run`` dispatcher routes a tool
name + argument string to the right module.
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from . import (canifol, ltspice, qucs_s, trace, bvsense, deadboard,
               chiphippo, faultfinder, repair_scenario)

# (name, label, category, description, invoke)
TOOLS: List[Dict[str, str]] = [
    {"name": "canifol", "label": "Canifol", "category": "shop",
     "desc": "Integrated repair-shop queue",
     "invoke": "canifol list  ·  canifol add <cust>:<dev>:<fault>  ·  canifol advance <id>"},
    {"name": "ltspice", "label": "LTspice", "category": "circuit",
     "desc": "Circuit DC operating-point analysis",
     "invoke": "ltspice <netlist or @file.cir>"},
    {"name": "trace", "label": "TRACE", "category": "boardview",
     "desc": "BoardView parser + ASCII render + net search",
     "invoke": "trace <board file>  ·  trace <file> net <name>"},
    {"name": "bvsense", "label": "BVSense", "category": "compare",
     "desc": "Measured vs known-good comparison",
     "invoke": "bvsense <measured> / <reference>"},
    {"name": "deadboard", "label": "DEADBOARD", "category": "training",
     "desc": "Fault-finding practice (scored)",
     "invoke": "deadboard list  ·  start <id>  ·  hint <id>  ·  guess <fault> | <test>"},
    {"name": "qucs_s", "label": "Qucs-S", "category": "circuit",
     "desc": "AC sweep (transfer function)",
     "invoke": "qucs <netlist or @file.cir>"},
    {"name": "chiphippo", "label": "Chip Hippo", "category": "digital",
     "desc": "Digital logic simulator (truth table / waveform)",
     "invoke": "chip <netlist>  ·  chip <netlist> wf"},
    {"name": "faultfinder", "label": "Fault-finder", "category": "training",
     "desc": "The repair-bench game: 81 circuits, one gets a fault — probe it and call it",
     "invoke": "ff list  ·  ff new [practice|challenge]  ·  ff v/ohm/dio/cont/scope <pin>  ·  ff call <ref> <kind>  ·  ff teach <id>"},
    {"name": "repair", "label": "REPAIR", "category": "training",
     "desc": "Virtual repair bench: drag-drop a schematic/boardview, inject a fault, walk the board with all engines",
     "invoke": "repair load <path>  ·  inject <ref> <kind>  ·  random  ·  bench  ·  probe/ohm/diode <ref>  ·  diagnose <ref> <kind>  ·  fix <ref>"},
]


def names() -> List[str]:
    return [t["name"] for t in TOOLS]


def info(name: str) -> Dict[str, str]:
    n = name.lower()
    for t in TOOLS:
        if t["name"] == n:
            return t
    raise KeyError(name)


def run(name: str, args: str) -> Tuple[str, str]:
    """Dispatch a tool by name with an argument string.

    Returns ``(screen, report_text)``. The screen is the TUI screen to
    return to (usually ``tools``). Unknown tools or bad args return an
    error message instead of raising.
    """
    n = name.lower().replace("-", "_")
    a = (args or "").strip()
    try:
        if n == "canifol":
            return _canifol(a)
        if n == "ltspice":
            return ("tools", _load_or_inline(a, ltspice.analyze))
        if n == "qucs_s" or n == "qucs":
            return ("tools", _load_or_inline(a, qucs_s.analyze))
        if n == "trace":
            return _trace(a)
        if n == "bvsense":
            return _bvsense(a)
        if n == "deadboard":
            return _deadboard(a)
        if n == "chiphippo" or n == "chip":
            return ("tools", _load_or_inline_chip(a))
        if n == "faultfinder" or n == "ff":
            return _faultfinder(a)
        if n == "repair":
            return _repair(a)
        return ("tools", f"unknown tool: {name}  (try one of: "
                         f"{', '.join(names())})")
    except Exception as e:
        return ("tools", f"{n} error: {e}")


def _faultfinder(args: str) -> Tuple[str, str]:
    parts = args.split()
    sub = parts[0].lower() if parts else "help"
    rest = parts[1:]
    F = faultfinder
    if sub in ("list", "search"):
        return ("tools", F.list_circuits(" ".join(rest)))
    if sub == "new":
        mode = "challenge"
        level = 2
        circuit = ""
        seed = None
        it = iter(rest)
        for tok in it:
            if tok.lower() in ("practice", "challenge"):
                mode = tok.lower()
            elif tok.isdigit():
                level = max(1, min(3, int(tok)))
            elif tok.lower() == "circuit":
                circuit = next(it, "")
            elif tok.lower() == "seed":
                seed = int(next(it, "0")) or None
        return ("tools", F.new(mode, level, circuit, seed))
    if sub == "teach":
        return ("tools", F.teach(" ".join(rest)))
    if sub in ("v", "volts"):
        return ("tools", F.volts(rest[0], rest[1] if len(rest) > 1 else "")
                if rest else "usage: ff v <ref>.<pin> [black]")
    if sub in ("ohm", "ohms"):
        return ("tools", F.ohms(rest[0], rest[1] if len(rest) > 1 else "")
                if rest else "usage: ff ohm <ref>.<pin> [black]")
    if sub in ("dio", "diode"):
        return ("tools", F.diode(rest[0], rest[1] if len(rest) > 1 else "")
                if rest else "usage: ff dio <ref>.<pin> [black]")
    if sub in ("cont", "continuity"):
        return ("tools", F.continuity(rest[0],
                                      rest[1] if len(rest) > 1 else "")
                if rest else "usage: ff cont <ref>.<pin> [black]")
    if sub == "scope":
        return ("tools", F.scope(rest[0], rest[1] if len(rest) > 1 else "")
                if rest else "usage: ff scope <ref>.<pin> [black]")
    if sub == "table":
        return ("tools", F.table())
    if sub == "call":
        if len(rest) < 2:
            return ("tools", "usage: ff call <ref> <kind> [nets A B | net N]")
        return ("tools", F.call(rest[0], rest[1],
                                rest[2] if len(rest) > 2 else "",
                                rest[3] if len(rest) > 3 else ""))
    if sub == "reveal":
        return ("tools", F.reveal())
    if sub in ("score", "progress"):
        return ("tools", F.score_report())
    return ("tools", (F.__doc__ or "faultfinder").strip())


def _repair(args: str) -> Tuple[str, str]:
    """Dispatch a repair-scenario subcommand.

    Every dispatch is followed by RS._persist() — the bench round is
    snapshotted to the DB so it survives closing the app (v1.1.2). An
    explicit 'new' clears the saved round."""
    R = repair_scenario
    out = _repair_route(args)
    sub = (args.split(None, 1) or ["status"])[0].lower()
    R._persist(clear=sub in ("new", "reset", "clear"))
    return ("tools", out)


def _repair_route(args: str) -> str:
    R = repair_scenario
    parts = args.split(None, 1)
    sub = parts[0].lower() if parts else "status"
    rest = parts[1] if len(parts) > 1 else ""

    def _owner(out: str) -> str:
        # v1.1.9: read-only mid-round commands warn when the board belongs
        # to another case (never silently read the old case's board)
        note = R.case_ownership_note()
        return ((note + "\n") if note else "") + out

    if sub in ("status", ""):
        return R.status()
    if sub in ("help", "?"):
        return R.help_text()
    if sub == "new":
        return (R._reset() or "repair bench cleared")
    if sub == "resume":
        return R.resume()
    if sub == "load":
        return R.load(rest)
    if sub == "inject":
        return (R.inject(rest))
    if sub in ("random", "rand"):
        return (R.random_fault(rest))
    if sub == "bench":
        # v1.1.15 (round-10): flags pass through — 'repair bench --job' /
        # '--timeout N' run the heavy solve through the tracked-job system.
        return (R.bench(rest))
    if sub in ("map", "render"):
        return (R.render_map())
    if sub == "parts":
        return (R.parts())
    if sub == "net":
        return (R.net_report(rest))
    if sub == "probe":
        toks = rest.split()
        return _owner(R.probe(toks[0], toks[1] if len(toks) > 1 else "1")
                      if toks else "usage: repair probe <ref> [pad]")
    if sub == "ohm":
        toks = rest.split()
        return _owner(R.ohm(*toks[:3]) if toks
                      else "usage: repair ohm <ref> [pad_a pad_b]")
    if sub == "diode":
        return _owner(R.diode(rest.strip()) if rest
                      else "usage: repair diode <ref>")
    if sub == "scope":
        return _owner(R.scope(rest.strip()) if rest
                      else "usage: repair scope <node|ref.pad> [real <vpp> <freq_hz>]")
    if sub == "ac":
        return _owner(R.ac_sweep())
    if sub == "logic":
        return _owner(R.logic(rest.strip()))
    if sub == "compare":
        return _owner(R.compare(rest.strip()) if rest
                      else "usage: repair compare <ref>")
    if sub == "diagnose":
        toks = rest.split()
        return _owner(R.diagnose(toks[0], toks[1]) if len(toks) >= 2
                      else "usage: repair diagnose <ref> <kind>")
    if sub == "fix":
        ok, note = R.case_ownership_block("replacing a part")
        if not ok:
            return note
        return (R.fix(rest.strip()) if rest
                else "usage: repair fix <ref>")
    if sub == "check":
        return (R.check())
    if sub == "solve":
        return (R.solve())
    if sub == "teach":
        return (R.teach())
    return (f"unknown repair subcommand: {sub}  (try 'repair help')")


def _inline_deck(args: str) -> str:
    """Inline netlist: `` / `` (or `` | ``) separates lines; a dot-directive
    always starts a new line even when its separator is missing. A bare deck
    (first line an element, not a title) gets a title prepended so the first
    element is not swallowed by the SPICE title-line convention."""
    text = args.replace(" / ", "\n").replace(" | ", "\n")
    lines = []
    for chunk in text.split("\n"):
        chunk = chunk.strip()
        while chunk:
            dot = chunk.find(" .", 1)
            if chunk.startswith("."):
                nxt = chunk.find(" .", 1)
                if nxt < 0:
                    lines.append(chunk)
                    chunk = ""
                else:
                    lines.append(chunk[:nxt])
                    chunk = chunk[nxt + 1:]
            elif dot > 0:
                lines.append(chunk[:dot])
                chunk = chunk[dot + 1:]
            else:
                lines.append(chunk)
                chunk = ""
    if lines:
        first = lines[0].lstrip()
        looks_element = (first[0].upper() in "VICRLDQMEXGSB"
                         and len(first.split()) >= 3)
        if looks_element:
            lines.insert(0, "* inline")
    return "\n".join(lines)


def _load_or_inline(args: str, fn) -> str:
    """If args start with '@', read the file; else treat as inline netlist."""
    if args.startswith("@"):
        with open(args[1:], "r", encoding="utf-8") as f:
            text = f.read()
    else:
        text = _inline_deck(args)
    if not text.strip():
        return "(empty netlist — pass a netlist inline or @file.cir)"
    return fn(text)["report"]


def _load_or_inline_chip(args: str) -> str:
    """Chip Hippo: 'wf' flag selects waveform mode; `` / `` separates lines."""
    mode = "tt"
    if args.lower().startswith("wf "):
        mode = "wf"
        args = args[3:]
    elif args.lower() == "wf":
        return "(waveform mode needs a netlist)"
    if args.startswith("@"):
        with open(args[1:], "r", encoding="utf-8") as f:
            text = f.read()
    else:
        text = _inline_deck(args)
    if not text.strip():
        return "(empty netlist — pass gates inline or @file.net)"
    return chiphippo.analyze(text, mode)["report"]


def _canifol(args: str) -> Tuple[str, str]:
    parts = args.split(None, 1)
    sub = parts[0].lower() if parts else "list"
    rest = parts[1] if len(parts) > 1 else ""
    if sub in ("list", ""):
        return ("tools", canifol.render(rest or None))
    if sub == "add":
        fields = rest.split(":")
        if len(fields) < 2:
            return ("tools", "usage: canifol add <customer>:<device>[:<fault>]")
        cust = fields[0].strip()
        dev = fields[1].strip()
        fault = fields[2].strip() if len(fields) > 2 else ""
        job = canifol.add(cust, dev, fault)
        return ("tools", canifol.render() +
                f"\n  → added job #{job['id']} ({cust} / {dev})")
    if sub == "advance":
        try:
            jid = int(rest)
        except ValueError:
            return ("tools", "usage: canifol advance <id>")
        job = canifol.advance(jid)
        if not job:
            return ("tools", f"job #{jid} not found")
        return ("tools", canifol.render() +
                f"\n  → job #{job['id']} → {job['status']}")
    if sub == "status":
        sp = rest.split(None, 1)
        try:
            jid = int(sp[0])
            st = sp[1] if len(sp) > 1 else ""
        except ValueError:
            return ("tools", "usage: canifol status <id> <new-status>")
        job = canifol.set_status(jid, st)
        if not job:
            return ("tools", f"job #{jid} not found or bad status '{st}'")
        return ("tools", f"job #{jid} status → {st}")
    return ("tools", f"unknown canifol subcommand: {sub}")


def _trace(args: str) -> Tuple[str, str]:
    # trace <file.pcbfix.json|board.txt> [net <name>]
    parts = args.split(None, 2)
    if not parts or not parts[0]:
        return ("tools", "usage: trace <board file> [net <name>]")
    fname = parts[0]
    try:
        with open(fname, "r", encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        return ("tools", f"cannot read board file: {e}")
    query = ""
    if len(parts) >= 3 and parts[1].lower() == "net":
        query = parts[2]
    if fname.lower().endswith(".pcbfix.json") or '"pcbfix/1"' in text[:200]:
        # real board: connectivity + true net search
        try:
            loaded = trace.load_pcbfix(fname)
        except Exception as e:
            return ("tools", f"pcbfix load error: {e}")
        if query:
            return ("tools", trace.net_report_pcbfix(loaded, query))
        return ("tools", trace.render_pcbfix(loaded))
    return ("tools", trace.analyze(text, query)["report"])


def _bvsense(args: str) -> Tuple[str, str]:
    # bvsense <measured> / <reference>   OR   bvsense board <file.pcbfix.json>
    if args.strip().startswith("board ") or args.strip().startswith("ab "):
        path = args.split(None, 1)[1].strip() if " " in args.strip() else ""
        if not path:
            return ("tools", "usage: bvsense board <file.pcbfix.json>")
        import os
        if not os.path.exists(path):
            return ("tools", f"cannot read board file: {path}")
        return ("tools", bvsense.compare_boards(path, path)["report"])
    if "/" not in args:
        return ("tools", "usage: bvsense <measured readings> / <reference>\n"
                        "       bvsense board <file.pcbfix.json>  (A/B diff)")
    meas, ref = args.split("/", 1)
    return ("tools", bvsense.compare(meas.strip(), ref.strip())["report"])


def _deadboard(args: str) -> Tuple[str, str]:
    parts = args.split(None, 1)
    sub = parts[0].lower() if parts else "list"
    rest = parts[1] if len(parts) > 1 else ""
    if sub in ("list", ""):
        return ("tools", deadboard.list_scenarios())
    if sub == "start":
        return ("tools", deadboard.start(rest))
    if sub == "bench":
        return ("tools", deadboard.bench())
    if sub == "probe":
        toks = rest.split()
        return ("tools", deadboard.probe(toks[0], toks[1] if len(toks) > 1 else None)
                if toks else ("usage: deadboard probe <ref> [pad]"))
    if sub == "ohm":
        toks = rest.split()
        return ("tools", deadboard.ohm(*toks[:3]) if toks
                else ("usage: deadboard ohm <ref> [pad_a pad_b]"))
    if sub == "diode":
        return ("tools", deadboard.diode(rest.strip()) if rest
                else "usage: deadboard diode <ref>")
    if sub == "fix":
        return ("tools", deadboard.fix(rest.strip()) if rest
                else "usage: deadboard fix <ref>")
    if sub == "check":
        return ("tools", deadboard.check())
    if sub == "hint":
        return ("tools", deadboard.hint(rest))
    if sub == "guess":
        # guess <fault> | <first test>
        if "|" not in rest:
            return ("tools", "usage: deadboard guess <fault> | <first test>")
        fault, test = rest.split("|", 1)
        r = deadboard.grade(fault.strip(), test.strip())
        if "error" in r:
            return ("tools", r["error"])
        return ("tools", r["report"])
    return ("tools", f"unknown deadboard subcommand: {sub}")

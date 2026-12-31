"""REPAIR — virtual repair-bench scenario builder.

Drop in a schematic or a boardview, inject a fault, then walk the board
with a DMM / scope and diagnose it the way you would on a real bench.
Every engine in the suite is orchestrated here:

  * ``trace``      — boardview render + net report
  * dbspice engine — golden (known-good) and faulty DC / transient solves
  * ``bvsense``    — measured-vs-golden deviation (the "it should read X")
  * ``deadboard``  — DMM measurement primitives (V / Ω / diode)
  * ``qucs_s``     — AC sweep when the board has an AC stimulus
  * ``chiphippo``  — truth table when digital nets are present
  * ``faultfinder``— scoring model + teach explanations keyed to fault kind
  * ``canifol``    — logs the repair job to the shop queue

Two board sources, one bench:

  * **Boardview** (``.pcbfix.json``) — solved by the board solver; faults
    are planted on component ``state`` (burnt / leak / cold / reversed /
    drift) exactly as the bundled DEADBOARD scenarios are.
  * **Schematic** (``.cir`` / ``.net`` / ``.spice``) — parsed by the
    SPICE netlist reader and solved by the engine; faults are netlist
    edits (open = drop the line, leak = add a shunt resistor, short =
    merge two nodes, drift = scale a value).

Commands (routed as ``repair <sub> ...``):

    load <path>            drag-drop a .pcbfix.json or a SPICE deck
    load case [id]         pull the case's attached boardview / netlist
    resume                 reload the saved bench round (after a restart)
    inject <ref> <kind> [args]   plant a fault (see INJECT HELP)
    random [difficulty]    auto-plant a hidden random fault (fresh every call)
    bench                  power up: solve golden + faulty, show rails
    map                    ASCII boardview (trace.render_pcbfix)
    parts                  list components
    net <name>             every pin on a copper net
    probe <ref> [pad]      DMM VDC (faulty reading; golden hidden)
    ohm <ref> [a b]        resistance (power off)
    diode <ref>            diode test (power off)
    scope <node>           transient capture
    scope <node> real <vpp> <hz>   compare a REAL bench capture with the model
    ac                     AC sweep (if an AC source is present)
    logic [node]           truth table of digital nets
    compare <ref>          reveal golden vs faulty at a part (BVSense)
    diagnose <ref> <kind>  call the fault — scored
    fix <ref>              replace the part, re-solve, check objectives
    check                  run the test-bench objectives
    solve                  give up — reveal the injected fault
    teach                  faultfinder teach-card for the fault kind
    new                    clear the bench
    help                   this list
"""
from __future__ import annotations

import copy
import json
import os
import random
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from .. import config
from .. import tools as TOOLS_PKG
from ..dbspice import solver as S
from ..dbspice import connectivity as CONN
from ..dbspice import dmm as DMM
from ..dbspice import netlist as NL


# ---------------------------------------------------------------------------
# session state
# ---------------------------------------------------------------------------

_SESSION: Dict[str, Any] = {
    "source": None,        # "boardview" | "schematic"
    "path": None,
    "case_id": None,       # case the board was loaded FROM (v1.1.7);
                           # None = pinned to a raw file, never switched
    "title": "",
    "board": None,         # pcbfix board dict (boardview path)
    "conn": None,          # connectivity (boardview path)
    "netlist_text": None,  # raw SPICE deck (schematic path)
    "objectives": [],      # [{a, type, min, max}] or auto-derived
    "injected": [],        # [{ref, kind, params}]
    "golden": None,        # solve of the good board/deck
    "faulty": None,        # solve after injection
    "probes": 0,           # probe count (for scoring)
    "wrong": 0,            # wrong diagnose calls
    "solved": False,
    "gave_up": False,
    "job_logged": False,
}


def _has_placeholder_values() -> bool:
    """v1.1.15 (round-10): does the loaded board carry PLACEHOLDER
    (valueGuessed) parts? Every rendered result repeats the warning —
    absolute numbers are estimates, not real-board measurements."""
    board = _SESSION.get("board") or {}
    return any(c.get("valueGuessed")
               for c in board.get("components", []))


def _sim_footer() -> str:
    """The standard simulation-disclaimer footer (v1.1.15, round-10):
    results are SIMULATED on the modeled board, placeholder values are
    called out, and returning to the baseline is NOT a health verdict
    for a real board."""
    lines = ["  ── SIMULATED bench model — not a measurement of your"
             " physical board."]
    if _has_placeholder_values():
        lines.append("  ── ⚠ PLACEHOLDER part values present (no BOM): "
                     "absolute numbers are estimates.")
    lines.append("  ── returning to the baseline here does NOT certify "
                 "the real board is healthy.")
    return "\n".join(lines)


def _converged_note(solve) -> str:
    """v1.1.15 (round-10): a non-converged solve's node values are NOT
    valid readings — never print numbers from it as if they were."""
    if solve is None:
        return ""
    if not getattr(solve.op, "converged", True):
        return ("  ⚠ solve did NOT converge — the numbers above are NOT"
                "\n     valid readings (a hard short can do this); do not"
                "\n     treat any node value as measured.")
    return ""


def _reset() -> None:
    keep = ["job_logged"]
    saved = {k: _SESSION[k] for k in keep}
    _SESSION.update({
        "source": None, "path": None, "case_id": None, "title": "",
        "board": None,
        "conn": None, "netlist_text": None, "objectives": [], "injected": [],
        "golden": None, "faulty": None, "probes": 0, "wrong": 0,
        "solved": False, "gave_up": False, "pristine_board": None,
    })
    _SESSION.update(saved)


# ---------------------------------------------------------------------------
# load — drag-drop a boardview or a schematic
# ---------------------------------------------------------------------------

_BOARDVIEW_EXT = (".pcbfix.json", ".pcbfix", ".brd")
_SCHEMATIC_EXT = (".cir", ".net", ".spc", ".spice", ".ckt")


def _detect_kind(path: str) -> str:
    p = path.lower()
    if p.endswith(_BOARDVIEW_EXT) or p.endswith(".json"):
        return "boardview"
    if p.endswith(_SCHEMATIC_EXT):
        return "schematic"
    # peek at the content
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            head = f.read(2048)
        if '"components"' in head and '"traces"' in head:
            return "boardview"
        if any(head.lstrip().startswith(c) for c in
               ("*", "V", "I", "R", "C", "L", "D", "Q", "M", ".")):
            return "schematic"
    except OSError:
        pass
    return "schematic"


def _unsupported_raw_hint(path: str) -> Optional[str]:
    """Honest message for raw formats the bench does not parse itself.
    A half-converted board would silently mis-wire — refuse instead."""
    p = path.lower()
    if p.endswith((".tvw", ".fz", ".fzz", ".kicad_pcb", ".bom")):
        from ..dbspice.brd import raw_board_hint
        return raw_board_hint(p.rsplit(".", 1)[-1])
    return None


def load(path: str) -> str:
    """Load a boardview (.pcbfix.json) or a SPICE deck (.cir/.net) — or the
    ACTIVE CASE's attached circuit with ``load case`` / ``load case <id>``:
    the bench and the case assistant then share the same boardview or
    netlist (one pipeline, not two disconnected ones)."""
    path = path.strip().strip('"').strip("'")
    # drag-drop on some terminals leaves a trailing space or quotes
    if not path:
        return " usage: repair load <path>  — drag a .pcbfix.json or .cir file in"
    if path.lower() == "case" or path.lower().startswith("case "):
        return _load_from_case(path)
    if not os.path.exists(path):
        return (f" file not found: {path}\n"
                f" drag the file into the terminal and try again, or use a full path")
    hint = _unsupported_raw_hint(path)
    if hint:
        return hint
    _reset()
    kind = _detect_kind(path)
    _SESSION["source"] = kind
    _SESSION["path"] = os.path.abspath(path)
    try:
        if kind == "boardview":
            return _load_boardview(path)
        return _load_schematic(path)
    except Exception as e:
        _reset()
        return f" load failed: {e}"


def _load_from_case(arg: str) -> str:
    """`repair load case [id]` — pull the case's attached boardview or
    SPICE netlist into the bench (same files the case chat uses)."""
    from .. import board_assist as BA
    from .. import case_management as case_mgmt
    cid = None
    toks = arg.split()
    if len(toks) > 1 and toks[1].isdigit():
        cid = int(toks[1])
    if cid is None:
        ac = case_mgmt.get_active_case()
        if ac is None:
            return (" no active case — open one first:  case open <id>\n"
                    "   or load a file directly:  repair load <path>")
        cid = ac.id
    row = BA.active_row(cid)
    nrow = BA.active_netlist_row(cid)
    if row:
        out = load(row["path"])
        if _SESSION["path"]:
            _SESSION["case_id"] = cid    # v1.1.7: remember the owner case
        return out
    if nrow:
        out = load(nrow["path"])
        if _SESSION["path"]:
            _SESSION["case_id"] = cid
        return out
    return (f" case #{cid} has no boardview or netlist attached.\n"
            "  attach one:  case boardview <path.pcbfix.json>\n"
            "             case netlist <path.cir>")


def sync_active_case(action: str = "") -> Tuple[bool, Optional[str]]:
    """v1.1.7/1.1.8: keep the bench on the ACTIVE CASE's board.

    A bench loaded from a case ('repair load case' or the random-fault
    fallback) followed the case that was active AT THAT MOMENT — switching
    the active case afterwards left the OLD case's board in _SESSION, so
    'repair random' planted faults on the wrong board and the user had to
    remember 'repair load case' by hand. The round-start commands
    (random / inject / bench) now re-sync: when the loaded board came
    from a case and a DIFFERENT case is active, the new case's board is
    loaded first. A raw-file load ('repair load <path>') pins the bench
    to that file and is never switched.

    Returns ``(ok, note)``. ``ok=False`` means the caller MUST refuse:
    the active case has no board of its own while the loaded round
    belongs to another case (round-3 audit: switching to a board-less
    case kept planting faults silently on the previous case's board)."""
    from .. import case_management as case_mgmt
    ac = case_mgmt.get_active_case()
    if ac is None:
        return True, None
    if _SESSION["board"] is None:
        _load_from_case(f"case {ac.id}")
        if _SESSION["board"] is not None:
            return True, (" auto-loaded the active case's board"
                          + (f" before {action}" if action else ""))
        return False, (
            f" active case #{ac.id} has no boardview or netlist attached —\n"
            "  attach one first:  case boardview <path.pcbfix.json>\n"
            "                      case netlist <path.cir>")
    if _SESSION["case_id"] is not None and _SESSION["case_id"] != ac.id:
        _load_from_case(f"case {ac.id}")
        if _SESSION["case_id"] == ac.id:
            return True, (f" active case changed — the bench now plays case "
                          f"#{ac.id}'s board"
                          + (f" before {action}" if action else ""))
        # v1.1.8: the NEW case has no board — refuse instead of silently
        # continuing the round on the PREVIOUS case's board.
        return False, (
            f" active case #{ac.id} has no boardview or netlist attached, while\n"
            f"  the loaded board belongs to case #{_SESSION['case_id']}. Refusing to\n"
            f"  run {action or 'a round'} on the wrong board — attach one to case #{ac.id}:\n"
            "    case boardview <path.pcbfix.json>  /  case netlist <path.cir>")
    return True, None


def case_ownership_note() -> Optional[str]:
    """v1.1.9 (round-4 audit): warning for READ-ONLY mid-round commands
    ('repair probe' etc.) when the loaded round belongs to a DIFFERENT
    case than the active one. Unlike the round-start commands they do not
    re-sync (a probe must not silently swap the board mid-diagnosis), but
    they must never read the old board SILENTLY either — the audit saw
    'repair probe' keep reading case #1's board after switching to a
    board-less case #2."""
    from .. import case_management as case_mgmt
    ac = case_mgmt.get_active_case()
    if ac is None or _SESSION["case_id"] is None \
            or _SESSION["case_id"] == ac.id:
        return None
    return (f" ⚠ board-ownership: the loaded round belongs to case "
            f"#{_SESSION['case_id']}, while case #{ac.id} is active —\n"
            f"  this command reads case #{_SESSION['case_id']}'s board. "
            f"Switch first:  repair load case {ac.id}")


def case_ownership_block(action: str) -> Tuple[bool, Optional[str]]:
    """v1.1.9: mid-round MUTATING commands (part replacement / fix) must
    not run on a board owned by another case — refuse with the switch
    hint, like the round-start commands do."""
    from .. import case_management as case_mgmt
    ac = case_mgmt.get_active_case()
    if ac is None or _SESSION["case_id"] is None \
            or _SESSION["case_id"] == ac.id:
        return True, None
    return False, (
        f" ⚠ the loaded round belongs to case #{_SESSION['case_id']} while "
        f"case #{ac.id} is active — refusing to {action} on the wrong board.\n"
        f"  switch first:  repair load case {ac.id}")


def _load_boardview(path: str) -> str:
    # raw .brd boardviews (TopTest / OpenBoardView / BRD2) are parsed by
    # the same importer the case assistant uses (v1.1.3)
    if str(path).lower().endswith(".brd"):
        from ..dbspice import brd as _BRD
        sc = _BRD.parse_brd(str(path))
    else:
        from ..dbspice.pcbfix import load_file
        sc = load_file(path)
    board = sc["board"]
    _SESSION["board"] = board
    _SESSION["pristine_board"] = copy.deepcopy(board)  # for a fresh round
    _SESSION["conn"] = CONN.build_connectivity(board)
    _SESSION["title"] = sc["meta"].get("title", os.path.basename(path))
    _SESSION["objectives"] = list(sc.get("objectives", []) or [])
    board["_objectives"] = list(_SESSION["objectives"])  # solver reads this
    n_c = len(board.get("components", []))
    n_t = len(board.get("traces", []))
    guessed = sum(1 for c in board.get("components", [])
                  if c.get("valueGuessed"))
    warn = (f"\n  ⚠ {guessed} parts carry PLACEHOLDER values (imported from a "
            f"raw boardview: no BOM was attached).\n"
            "    probe results reflect the placeholders — treat absolute "
            "numbers as estimates") if guessed else ""
    return (f" REPAIR · boardview loaded — {_SESSION['title']}\n"
            f"  ────────────────────────────────────────────────────\n"
            f"  {n_c} parts · {n_t} traces ·"
            f" {_SESSION['conn'].net_count} copper islands\n"
            f"  objectives: {len(_SESSION['objectives'])}\n"
            f"  source: {_SESSION['path']}{warn}\n\n"
            f"  next: 'repair inject <ref> <kind>' or 'repair random'\n"
            f"        then 'repair bench' to power up")


def _load_schematic(path: str) -> str:
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    _SESSION["netlist_text"] = text
    circuit = NL.parse_spice(text)
    _SESSION["title"] = circuit.title or os.path.basename(path)
    # synthesize a pcbfix-style board so the board solver + DMM work
    board = _synth_board_from_netlist(circuit)
    _SESSION["board"] = board
    _SESSION["pristine_board"] = copy.deepcopy(board)  # for a fresh round
    _SESSION["conn"] = _build_schematic_conn(board)
    _SESSION["objectives"] = _derive_objectives(board, _SESSION["conn"])
    board["_objectives"] = list(_SESSION["objectives"])  # solver reads this
    n_c = len(board.get("components", []))
    n_n = _SESSION.get("_node_count", 0)
    return (f" REPAIR · schematic loaded — {_SESSION['title']}\n"
            f"  ────────────────────────────────────────────────────\n"
            f"  {n_c} elements · {n_n} nodes ·"
            f" {_SESSION['conn'].net_count} nets\n"
            f"  objectives: {len(_SESSION['objectives'])} (auto from rails)\n"
            f"  source: {_SESSION['path']}\n\n"
            f"  next: 'repair inject <ref> <kind>' or 'repair random'\n"
            f"        then 'repair bench' to power up")


def _synth_board_from_netlist(circuit) -> Dict[str, Any]:
    """Build a pcbfix-style board dict from a parsed SPICE circuit so the
    board solver + DMM primitives work uniformly on a schematic too.

    Each SPICE element → a component; its node list → pads; shared node
    names define the copper connectivity (traces are implicit — pads on
    the same node name share a net)."""
    comps: List[Dict[str, Any]] = []
    nid = 1000
    all_nodes: set = set()
    for dev in circuit.elements:
        ref = dev.name or f"X{nid}"
        pads = []
        for i, node in enumerate(getattr(dev, "n", []) or []):
            pads.append({
                "name": str(i + 1), "net": node,
                "at": [i * 1.0, 0.0], "layers": "F",
                "shape": "roundrect", "size": [0.5, 0.5], "rot": 0,
            })
            all_nodes.add(node)
        kind = _device_kind(dev)
        val = _device_value(dev)
        comps.append({
            "id": f"c{nid}", "ref": ref, "kind": kind,
            "label": ref, "value": val,
            "at": [nid % 40, nid // 40], "rot": 0, "side": "F",
            "body": {"w": 1, "h": 0.5, "z": 0.3, "shape": "box"},
            "footprint": "synth", "pins": {str(i + 1): str(i + 1)
                                           for i in range(len(pads))},
            "pads": pads,
            "state": {"burnt": False, "cold": [], "populated": True,
                      "reversed": False},
        })
        nid += 1
    _SESSION["_node_count"] = len(all_nodes)
    # v1.1.12: elements the parser LEFT OUT (unknown prefixes are recorded
    # only in circuit.comments) and .subckt instances (solved as a block —
    # their INTERNAL parts are not addressable by where/net) are recorded
    # on the board, so rail verdicts can disclose a REDUCED model instead
    # of presenting a partial solve as the full circuit (round-7 audit).
    dropped: List[Dict[str, Any]] = []
    for note in getattr(circuit, "comments", None) or []:
        m = re.search(r"unsupported element (\S+)", note)
        if m:
            dropped.append({"ref": m.group(1),
                            "note": "unsupported element — left out at parse",
                            "nets": []})
        m = re.search(r"unsupported model type .*?\((\S+)\)", note)
        if m:
            dropped.append({"ref": m.group(1),
                            "note": "unsupported model — left out at parse",
                            "nets": []})
    opaque: List[Dict[str, Any]] = [
        {"ref": dev.name, "subckt": getattr(dev, "subckt", ""),
         "nets": list(getattr(dev, "n", []) or [])}
        for dev in circuit.elements
        if (dev.kind or "").upper() == "X"]
    return {
        "w": 60, "h": 40, "thickness": 1.6,
        "components": comps, "traces": [], "vias": [], "blobs": [],
        "jumpers": [], "zones": [], "silk": [], "texts": [],
        "dropped": dropped, "opaque": opaque,
        "nextId": nid + 1,
    }


def _device_kind(dev) -> str:
    t = (dev.name or "").upper()[:1]
    return {"R": "resistor", "C": "capacitor", "L": "inductor",
            "D": "diode", "Q": "transistor", "M": "transistor",
            "V": "source", "I": "source", "U": "ic", "J": "connector"}.get(t, "generic")


def _device_value(dev) -> float:
    try:
        v = float(dev.value)
        return v
    except (TypeError, ValueError, AttributeError):
        return 1.0


def _build_schematic_conn(board: Dict[str, Any]):
    """Build a Conn for a synthesized schematic board by grouping pads on
    their ``net`` field (the SPICE node name). The geometric
    ``build_connectivity`` needs real traces + pad coordinates; a synth
    board has neither, so we wire connectivity explicitly from node names.
    """
    from ..dbspice.connectivity import Conn
    items = []          # flat list of (ref, pad_name, net_name)
    net = []            # item index → net ID
    pad_item: Dict[str, List[int]] = {}
    name_to_id: Dict[str, int] = {}
    net_names: List[str] = []
    net_items: Dict[int, List[int]] = {}
    for c in board.get("components", []):
        idxs = []
        for p in c.get("pads", []):
            nm = p.get("net", "?")
            if nm not in name_to_id:
                name_to_id[nm] = len(net_names)
                net_names.append(nm)
                net_items[name_to_id[nm]] = []
            nid = name_to_id[nm]
            i = len(items)
            items.append((c["ref"], p["name"], nm))
            net.append(nid)
            net_items[nid].append(i)
            idxs.append(i)
        pad_item[c["ref"]] = idxs
    return Conn(
        items=items, net=net, net_names=net_names, net_items=net_items,
        grid=None, pad_item=pad_item, trace_item={}, via_item={},
        blob_item={}, net_count=len(net_names),
    )


def _derive_objectives(board: Dict[str, Any], conn) -> List[Dict[str, Any]]:
    """Auto test-bench: one objective per non-ground rail, keyed by the
    first part on that rail. The target voltage comes from a golden solve.
    check_objectives resolves ref → net → node → voltage, so objectives
    must be keyed by ref."""
    if _SESSION.get("source") == "schematic":
        try:
            solve, _ = _solve_schematic(_SESSION["netlist_text"], conn)
        except Exception:
            return []
    else:
        import copy as _copy
        clean = _copy.deepcopy(board)
        for c in clean["components"]:
            c["state"] = {"burnt": False, "cold": [], "populated": True,
                          "reversed": False}
            c.pop("drift", None)
        clean.pop("_objectives", None)
        try:
            solve = S.solve_board(clean, {"powerState": "S0"})
        except Exception:
            return []
    seen_nets: set = set()
    out: List[Dict[str, Any]] = []
    for c in board.get("components", []):
        if c.get("kind") == "source":
            continue
        idx = conn.pad_item.get(c["ref"])
        if not idx:
            continue
        for pi, p in enumerate(c.get("pads", [])):
            net = conn.net[idx[pi]]
            if net in seen_nets:
                continue
            node = solve.netlist.net_node.get(net)
            if not node or node == "0":
                continue
            v = solve.op.nodes.get(node)
            if v is None or abs(v) < 0.05:
                continue
            seen_nets.add(net)
            tol = max(abs(v) * 0.2, 0.5)
            out.append({"a": c["ref"], "type": "voltage",
                        "min": v - tol, "max": v + tol})
            break  # one objective per rail
    return out[:8]  # keep the test bench readable


# ---------------------------------------------------------------------------
# inject — plant a fault
# ---------------------------------------------------------------------------

_INJECT_HELP = (
    " INJECT · fault kinds\n"
    "  ────────────────────────────────────────────────────\n"
    "  burnt <ref>              part is open (burnt / blown)\n"
    "  leak <ref> <ohms>        leaky cap / liquid bridge (shunt)\n"
    "  cold <ref> <pad>         cold solder joint on one pad\n"
    "  reversed <ref>           polarized part installed backwards\n"
    "  drift <ref> <factor>     value drifted (e.g. 0.5 = half, 2 = double)\n"
    "  short <ref_a> <ref_b>    two parts' nets shorted together\n"
    "  dead <ref>               supply dead (0 V output)\n"
    "  e.g.  repair inject C4 leak 100\n"
    "        repair inject R1 drift 2")


def inject(args: str) -> str:
    """Inject a fault — after re-syncing the bench with the ACTIVE CASE
    (v1.1.7, see sync_active_case)."""
    ok, note = sync_active_case("injecting a fault")
    if not ok:
        return note
    return ((note + "\n") if note else "") + _inject_run(args)


def _inject_run(args: str) -> str:
    if _SESSION["board"] is None:
        return " no board loaded — 'repair load <path>' first"
    toks = args.split()
    if not toks:
        return _INJECT_HELP
    # syntax: inject <ref> <kind> [params]
    if len(toks) < 2:
        return (" usage: repair inject <ref> <kind> [args]\n\n" + _INJECT_HELP)
    ref = toks[0]
    kind = toks[1].lower()
    rest = toks[2:]
    if kind in ("help", "?", "list"):
        return _INJECT_HELP
    board = _SESSION["board"]
    try:
        if kind == "burnt":
            ok = S.inject_burnt(board, ref)
        elif kind == "leak":
            ohms = float(rest[0])
            ok = S.inject_leak(board, ref, ohms)
        elif kind == "cold":
            pad = rest[0] if rest else "1"
            ok = _inject_cold(board, ref, pad)
        elif kind == "reversed":
            ok = _inject_reversed(board, ref)
        elif kind == "drift":
            factor = float(rest[0])
            ok = _inject_drift(board, ref, factor)
        elif kind == "short":
            ref_b = rest[0]
            ok = _inject_short(board, ref, ref_b)
        elif kind == "dead":
            ok = _inject_dead(board, ref)
        else:
            return f" unknown fault kind: {kind}\n\n{_INJECT_HELP}"
    except (IndexError, ValueError) as e:
        return f" usage: repair inject <ref> <kind> [args] — {e}\n\n{_INJECT_HELP}"
    if not ok:
        return f" could not inject '{kind}' on {ref} — part not found?"
    _SESSION["injected"].append({"ref": ref, "kind": kind, "params": rest})
    _SESSION["faulty"] = None  # invalidate; re-solve on next bench
    return (f" fault planted: {kind} on {ref}"
            + (f" ({' '.join(rest)})" if rest else "")
            + "\n  run 'repair bench' to power up the faulty board")


def _inject_cold(board, ref, pad) -> bool:
    c = next((x for x in board["components"] if x["ref"] == ref), None)
    if not c:
        return False
    pads = c.get("pads", [])
    pi = next((i for i, p in enumerate(pads) if p["name"] == pad), 0)
    st = c.setdefault("state", {})
    cold = list(st.get("cold", []))
    if pi not in cold:
        cold.append(pi)
    st["cold"] = cold
    return True


def _inject_reversed(board, ref) -> bool:
    c = next((x for x in board["components"] if x["ref"] == ref), None)
    if not c:
        return False
    c.setdefault("state", {})["reversed"] = True
    return True


def _inject_drift(board, ref, factor) -> bool:
    c = next((x for x in board["components"] if x["ref"] == ref), None)
    if not c:
        return False
    if "value" in c and isinstance(c["value"], (int, float)):
        c["value"] = c["value"] * factor
    c.setdefault("state", {})["drift"] = factor
    return True


def _inject_short(board, ref_a, ref_b) -> bool:
    """Merge two parts' first nets into one (a copper short)."""
    ca = next((x for x in board["components"] if x["ref"] == ref_a), None)
    cb = next((x for x in board["components"] if x["ref"] == ref_b), None)
    if not ca or not cb or not ca.get("pads") or not cb.get("pads"):
        return False
    net = ca["pads"][0]["net"]
    cb["pads"][0]["net"] = net  # short: cb pad joins ca's net
    _SESSION["conn"] = CONN.build_connectivity(board)
    return True


def _inject_dead(board, ref) -> bool:
    """A supply that outputs 0 V — modelled as burnt + value 0."""
    c = next((x for x in board["components"] if x["ref"] == ref), None)
    if not c:
        return False
    c["value"] = 0.0
    c.setdefault("state", {})["burnt"] = True
    return True


# ---------------------------------------------------------------------------
# random fault
# ---------------------------------------------------------------------------

# fault kinds that make SENSE per part family — the random generator only
# picks from these. `reversed` on a resistor, for example, changes nothing
# in the circuit (the reviewer reproduced exactly that silent no-op);
# manual `repair inject` stays unrestricted — it is an explicit action.
_VALID_KINDS = {
    "R": ("burnt", "cold", "drift", "leak", "dead"),
    "C": ("leak", "cold", "drift", "dead"),
    "L": ("burnt", "cold", "drift", "dead"),
    "D": ("burnt", "cold", "reversed", "leak", "dead"),
    "Q": ("cold", "dead", "burnt"),
    "U": ("cold", "dead", "burnt"),
    "J": ("cold", "dead"),
    "V": ("dead", "drift"),
}

# SPICE value suffix → multiplier (for the netlist drift edit)
_SPICE_MULT = {"t": 1e12, "g": 1e9, "meg": 1e6, "k": 1e3, "": 1.0,
               "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15}


def _healthy_state(c: Dict[str, Any]) -> Dict[str, Any]:
    """The canonical fault-free component state — switches CLOSED.

    The game's premise is a powered device with one hidden fault; the
    Night Light demo ships with its switch open, which made every
    downstream fault invisible in the DC solve (the auditor's 'planted
    but no effect'). Both golden and faulty solves must see the SAME
    healthy baseline, so the golden build uses this helper too.

    ``populated`` is NOT forced True: a DNP part (a design variant, like
    the Night Light's unpopulated R2) stays unpopulated in the healthy
    baseline. Forcing it True silently installs a parallel current path
    that MASKS real faults (a burnt R1 still lit the LED through the
    "healthy" R2 — the bench could never see that fault).
    """
    st: Dict[str, Any] = {"burnt": False, "cold": [], "populated": True,
                          "reversed": False}
    prev = c.get("state") or {}
    if not prev.get("populated", True):
        st["populated"] = False
    if c.get("kind") == "switch":
        st["closed"] = True
    return st


def _rescale_last_value(line: str, factor: float) -> Optional[str]:
    """Scale the SPICE value token (470, 1k, 4.7u, 2MEG …) of an element
    line by *factor*, leaving any trailing inline comment intact.

    The value sits AFTER name + two nodes (position 3); decks may carry
    an inline comment behind it — with or WITHOUT a separating space:
    "R1 1 2 1k ! load", "R1 1 2 1k;load", "R1 1 2 1k!load" — so the line
    is first cut at the earliest ';' or '!', the value is located in the
    code part by position + pattern, and the comment is re-attached
    verbatim. Returns the rewritten line, or None when there is no
    scalable value."""
    import re as _re
    cut = len(line)
    for ch in ";!":
        i = line.find(ch)
        if i != -1 and i < cut:
            cut = i
    code, comment = line[:cut].rstrip(), line[cut:]
    if comment and not comment[:1].isspace():
        comment = " " + comment     # "1k;load" → "200 ;load"
    # parser-faithful spans (commas AND parentheses separate fields) —
    # `R1 1,2 1k` and `R2(OUT,0),1k` both put their value at token 3
    spans = _split_fields(code)
    if len(spans) < 4:
        return None
    pat = _re.compile(r"^(\d+\.?\d*(?:[eE][+-]?\d+)?)([A-Za-z]*)$")

    def _try(idx: int) -> Optional[str]:
        t, a, b = spans[idx]
        core = t.rstrip(",;")
        m = pat.match(core)
        if not m:
            return None
        suf = m.group(2).lower()
        if suf.endswith("ohm"):
            suf = suf[:-3]
        if suf not in _SPICE_MULT:
            return None
        val = float(m.group(1)) * _SPICE_MULT[suf] * factor
        scaled = ((str(int(val)) if val.is_integer() else repr(val))
                  + t[len(core):])
        # patch the value span, keep every separator/paren in place
        return code[:a] + scaled + code[b:] + comment

    new = _try(3)
    if new is not None:
        return new
    # "V1 1 0 DC 9" — a bare keyword may sit between the nodes and the value
    if len(spans) > 4 and _re.fullmatch(r"[A-Za-z]+", spans[3][0]):
        return _try(4)
    return None


def _clear_faults_in_place() -> None:
    """Restore the loaded board to its fault-free state, IN PLACE (so the
    connectivity/DMM references stay valid), and reset the round state —
    the basis of 'one fresh mystery per repair random call'. Switches
    come back closed: the device is ON for the fresh round."""
    pristine = _SESSION.get("pristine_board")
    board = _SESSION.get("board")
    if board is None or pristine is None:
        return
    board["components"][:] = copy.deepcopy(pristine["components"])
    for c in board["components"]:
        c["state"] = _healthy_state(c)
        c.pop("drift", None)
    if _SESSION["objectives"]:
        board["_objectives"] = list(_SESSION["objectives"])
    _SESSION["injected"] = []
    _SESSION["faulty"] = None
    _SESSION["golden"] = None


def _fault_effective(board, fault) -> bool:
    """True iff the planted fault is PROVEN to move the circuit: BOTH the
    golden and the faulty solve converge, and some SHARED node voltage
    moves by >10 mV.

    Strict on purpose (audit rounds 4–5): a solver error or a
    non-convergent golden model means there is no trustworthy baseline —
    that is NOT a success. The voltage comparison runs on the
    INTERSECTION of the two solves' node sets only: `get(n, 0.0)` would
    score a REMOVED 9 V node as a 9 V swing even though every shared
    node is unchanged (round-5 repro), and a changed node SET alone is
    a clue, not a measurable difference.
    """
    try:
        if _SESSION["source"] == "schematic":
            text, conn = _SESSION["netlist_text"], _SESSION["conn"]
            g, _ = _solve_schematic(text, conn)
            ftext = _apply_faults_to_netlist(text, [fault])
            f, _ = _solve_schematic(ftext, conn)
        else:
            gb = copy.deepcopy(board)
            for c in gb["components"]:
                c["state"] = _healthy_state(c)
                c.pop("drift", None)
            g = S.solve_board(gb, {"powerState": "S0"})
            f = S.solve_board(board, {"powerState": "S0"})
    except Exception:
        return False               # solver crash — nothing was verified
    if not getattr(g.op, "converged", False):
        return False               # no trustworthy golden baseline
    if not getattr(f.op, "converged", False):
        return False               # unattributable — not a proven effect
    # case-insensitive node matching: golden OUT vs faulty out is the
    # same node — a case-sensitive intersection would reject a fault
    # that actually moved the circuit (round 7)
    gfold, ffold = _node_lookup(g.op.nodes), _node_lookup(f.op.nodes)
    shared = gfold.keys() & ffold.keys()
    return any(abs(ffold[n] - gfold[n]) > 0.01 for n in shared)


def random_fault(args: str) -> str:
    """Auto-plant a random fault — a GAME, not a demo.

    v1.1.15 (round-10) heavy-op flags: 'repair random --job' and
    '--timeout N' behave like the bench flags — the hunt stops at the
    next checkpoint. The already-planted fault stays (session state the
    game announced); no bench result is written for an abandoned hunt."""
    try:
        rest, job_mode, timeout = _split_job_flags(args)
    except ValueError as e:
        return f" {e}"
    if timeout is not None and timeout <= 0:
        return " --timeout needs a positive number of seconds"
    if job_mode:
        return _start_heavy_job(
            "random", "repair random — proven-effect fault hunt",
            lambda _j: random_sync(rest),
            "  (interface stays free; the hunt runs in the job)")
    return _run_heavy_sync(lambda: random_sync(rest), timeout)


def random_sync(args: str) -> str:
    """Auto-plant a random fault — synchronous body.

    Guarantees (audit rounds 2–3):
    1. FRESH ROUND every call: the previous mystery is cleared first —
       one fault per round, score counters reset.
    2. FRESH pick every call: the RNG is re-seeded from OS entropy.
    3. VALID (part, fault) pairs only: `reversed` is never planted on a
       resistor and similar no-op combos are excluded.
    4. PROVEN EFFECT: the fault is announced only after a golden-vs-faulty
       solve shows a measurable change. Ineffective plants are undone and
       the next combo is tried; if nothing works, the tool says so.
    The injected identity stays hidden until diagnose/solve.
    """
    # QoL (v1.1.6) upgraded in v1.1.7: play on the ACTIVE CASE's own
    # board AND re-sync when the active case changed — the old code kept
    # the previous case's board in _SESSION, so 'repair random' planted
    # faults on the wrong board after a case switch and the user had to
    # remember 'repair load case' by hand.
    ok, note = sync_active_case("planting a random fault")
    if not ok:
        return note     # v1.1.8: refuse — see sync_active_case
    if _SESSION["board"] is None:
        return " no board loaded — 'repair load <path>' first"
    toks = args.split()
    diff, seed = 3, None
    if toks and toks[0].isdecimal():
        diff = int(toks.pop(0))
    if toks:
        if len(toks) != 2 or toks[0] != "--seed":
            return " Usage: repair random [1-5] [--seed <replay-key>]"
        seed = toks[1]
    if not 1 <= diff <= 5:
        return " Difficulty must be 1–5."
    # --- a NEW ROUND: clear the previous mystery and its score --------
    _clear_faults_in_place()
    _SESSION["probes"] = 0
    _SESSION["wrong"] = 0
    _SESSION["solved"] = False
    _SESSION["gave_up"] = False
    board = _SESSION["board"]
    candidates = [c for c in board["components"]
                  if c.get("state", {}).get("populated", True)
                  and c.get("pads") and c["ref"][:1] in _VALID_KINDS]
    if not candidates:
        return " no injectable parts on this board"
    rng = random.Random(seed)       # OS entropy unless replay was requested
    kinds = ["burnt", "leak", "cold", "reversed", "drift"]
    # weight by difficulty: higher diff → more subtle (drift/cold/leak)
    weights = ([3, 3, 2, 1, 1] if diff <= 2 else
               [2, 3, 3, 2, 3] if diff <= 4 else [1, 3, 3, 3, 4])
    for _attempt in range(16):
        target = rng.choice(candidates)
        vk = [k for k in kinds if k in _VALID_KINDS[target["ref"][:1]]]
        kind = rng.choices(vk, weights=[weights[kinds.index(k)] for k in vk],
                           k=1)[0]
        ref = target["ref"]
        if kind == "leak":
            raw = inject(f"{ref} leak {rng.choice([10, 47, 100, 220, 470, 1000])}")
        elif kind == "cold":
            pad = rng.choice([p["name"] for p in target.get("pads",
                                                            [{"name": "1"}])])
            raw = inject(f"{ref} cold {pad}")
        elif kind == "drift":
            raw = inject(f"{ref} drift {rng.choice([0.2, 0.5, 0.8, 1.5, 2.0, 3.0])}")
        else:
            raw = inject(f"{ref} {kind}")
        fault = _SESSION["injected"][-1] if _SESSION["injected"] else None
        if fault is None or fault["ref"] != ref:
            continue               # injection refused — try another combo
        if _fault_effective(board, fault):
            head = (note + "\n") if note else ""
            return (head + "🎲 RANDOM FAULT PLANTED — difficulty "
                    f"{diff}  (identity hidden until you diagnose)\n"
                    "  the board is faulty now; the ref and kind are NOT revealed.\n"
                    "  power up : repair bench\n"
                    "  probe    : repair probe <ref>  ·  repair ohm <ref>  ·  "
                    "repair diode <ref>\n"
                    "  call it  : repair diagnose <ref> <kind>"
                    "   (kinds: burnt leak cold reversed drift)\n"
                    "  give up  : repair solve")
        # no measurable effect → undo the plant, try the next combo
        _clear_faults_in_place()
    head = (note + "\n") if note else ""
    return (head + " no measurable fault could be planted on this board —\n"
            "  the tools cannot make it misbehave in a detectable way.\n"
            "  try another difficulty, or load a different deck")


# ---------------------------------------------------------------------------
# bench — solve golden + faulty
# ---------------------------------------------------------------------------

class _Op:
    """Duck-typed operating point so board + schematic solves share an API."""
    def __init__(self, nodes: Dict[str, float], converged: bool):
        self.nodes = nodes
        self.converged = converged


class _NetlistMap:
    """Exposes ``net_node``: net-index → node name. For a synthesized
    schematic board the net name IS the SPICE node name, sourced from
    ``conn.net_names``."""
    def __init__(self, conn):
        # net ID → net name (== SPICE node for schematics)
        self.net_node = {i: conn.net_names[i]
                         for i in range(len(conn.net_names))}


class _SchematicSolve:
    """A solve shaped like BoardSolve: ``.op.nodes``, ``.op.converged``,
    ``.netlist.net_node``. Lets probe/compare/check_objectives work on a
    SPICE deck without a board solver."""
    def __init__(self, op_nodes, converged, conn, deck_text: str = ""):
        self.op = _Op(op_nodes, converged)
        self.netlist = _NetlistMap(conn)
        self.deck_text = deck_text
        self._tran_cache: Optional[Dict[str, Any]] = None

    def transient(self, node: str) -> Optional[Dict[str, Any]]:
        """True transient of the (fault-edited) deck via the netlist
        engine's .tran — returns {"time": [...], "values": [...]} for one
        node, or None when the deck has no dynamic elements / fails.
        Honors a .tran directive in the deck; otherwise defaults to
        1 ms at 1 µs steps (enough for switch-node-scale demos)."""
        import re as _re
        if self._tran_cache is None:
            try:
                from ..dbspice import engine as _ENG
                tstep, tstop = 1e-6, 1e-3
                m = _re.search(r"\.tran\s+([\d.]+m?)\s+([\d.]+m?)",
                               self.deck_text or "", _re.I)
                if m:
                    from ..dbspice import netlist as _NL2
                    tstep = _NL2.parse_spice_number(m.group(1))
                    tstop = _NL2.parse_spice_number(m.group(2))
                eng = _ENG.Engine(NL.parse_spice(self.deck_text))
                res = eng.tran(tstep, tstop)
                self._tran_cache = res if res.get("converged", False) else {}
            except Exception:
                self._tran_cache = {}
        sigs = self._tran_cache.get("signals") or {}
        for key in (f"v({node})", f"v({node.lower()})", f"v({node.upper()})"):
            if key in sigs:
                return {"time": self._tran_cache.get("time", []),
                        "values": sigs[key]}
        # case-insensitive sweep
        for k, v in sigs.items():
            if k.lower() == f"v({node.lower()})":
                return {"time": self._tran_cache.get("time", []),
                        "values": v}
        return None


def _check_objectives(board, conn, solve):
    """Branch check_objectives by source: schematics use the explicit
    net-name conn (geometric conn doesn't apply to a synth board)."""
    if _SESSION.get("source") == "schematic":
        return _check_schematic(board, conn, solve, _SESSION["objectives"])
    return S.check_objectives(board, solve)


def _solve_schematic(text: str, conn) -> Tuple["_SchematicSolve", Any]:
    from ..dbspice import engine as _ENG
    circ = NL.parse_spice(text)
    eng = _ENG.Engine(circ)
    runs = eng.run()
    op = next((r for k, r in runs if k == "op"), None)
    nodes = dict(op.nodes) if op and hasattr(op, "nodes") else {}
    conv = bool(op and getattr(op, "converged", False))
    return _SchematicSolve(nodes, conv, conn, deck_text=text), circ


def _ref_voltage_schematic(board, conn, solve, ref):
    """Voltage on the first non-ground net of part `ref` (schematic path).

    Mirrors solver._ref_voltage but uses the explicit net-name conn built
    by _build_schematic_conn, since check_objectives rebuilds a geometric
    conn that doesn't apply to a synthesized board."""
    c = next((x for x in board.get("components", []) if x["ref"] == ref), None)
    if not c:
        return None
    idx = conn.pad_item.get(ref)
    if not idx:
        return None
    for pi, p in enumerate(c.get("pads", [])):
        net = conn.net[idx[pi]] if pi < len(idx) else -1
        if net < 0:
            continue
        node = solve.netlist.net_node.get(net)
        if node and node not in ("0", "GND", "gnd"):
            v = solve.op.nodes.get(node)
            if v is not None:
                return v
    return None


def _check_schematic(board, conn, solve, objectives):
    """Evaluate objectives against a schematic solve (see _ref_voltage_schematic)."""
    out = []
    for o in objectives:
        if o.get("type") != "voltage":
            continue
        v = _ref_voltage_schematic(board, conn, solve, o.get("a"))
        ok = v is not None and o["min"] <= v <= o["max"]
        out.append({"type": "voltage", "ref": o.get("a"), "value": v,
                    "min": o["min"], "max": o["max"], "pass": bool(ok)})
    return out


def _split_fields(line: str):
    """Token spans matching the PARSER's field rule exactly
    (``netlist._tokenize``: whitespace and ``,()`` all separate fields —
    `R2 2,0 1k` and `R2(OUT,0),1k` both yield [R2, n1, n2, 1k]).
    Returns (text, start, end) spans into the ORIGINAL line; a token
    glued inside parentheses carries its own span, so a rewrite can
    patch only the tokens it changes and leave the surrounding
    punctuation untouched (rounds 6–8)."""
    out = []
    i, n = 0, len(line)
    while i < n:
        if line[i].isspace() or line[i] in ",()":
            i += 1
            continue
        j = i
        while j < n and not (line[j].isspace() or line[j] in ",()"):
            j += 1
        out.append((line[i:j], i, j))
        i = j
    return out


def _swap_node_fields(line: str) -> Optional[str]:
    """Swap the two node fields of an element line (for `reversed`),
    preserving the original separators — `R2 2,0 1k` → `R2 0,2 1k`,
    `D1(2,0),DIODE` → `D1(0,2),DIODE`."""
    fields = _split_fields(line)
    if len(fields) < 3:
        return None
    (ta, a1, b1), (tb, a2, b2) = fields[1], fields[2]
    # rebuild from segments so the two spans never overlap ambiguously
    return line[:a1] + tb + line[b1:a2] + ta + line[b2:]


def _short_rename_line(line: str, kill: str, keep: str, elmap: dict) -> str:
    """Short-pass line rewrite: rename ONLY the fields the parser treats
    as the element's NODES (positions 1..len(dev.n); field 0 is the name,
    everything past the nodes is value/model/keyword and must survive).
    Renaming every field after the name silently rewrote VALUE tokens
    that happened to equal the merged node number — `Rtop VIN 2 1`
    became Rtop = 2 Ω when node 1 merged into node 2 (round 8). Lines
    the elmap doesn't know (commented-out elements: name at field 1
    behind the "*", appended cold/leak bridges) are node-count-limited
    the same way."""
    s = line.strip()
    if not s or s.startswith("."):
        return line
    fields = _split_fields(line)
    off = 1 if s.startswith("*") else 0        # "* R2 …" → name at field 1
    if len(fields) < off + 2:
        return line
    dev = elmap.get(fields[off][0].lower())
    ncount = len(getattr(dev, "n", []) or []) if dev is not None else 2
    segs, last, hit = [], 0, False
    for i, (t, a, b) in enumerate(fields):
        if off < i < off + 1 + ncount and \
                t.casefold() == kill.casefold():
            segs.append(line[last:a])
            segs.append(keep)
            last = b
            hit = True
    if not hit:
        return line
    segs.append(line[last:])
    return "".join(segs)


def _unique_internal_node(base: str, taken: set) -> str:
    """Return `base` or base_2, base_3 … — case-insensitively free of
    every name in `taken`. SPICE node names are case-insensitive, so a
    deck that already has node NCOLD_R2_1 must never get a cold joint
    rewired onto that existing node (audit round 6)."""
    inner, k = base, 1
    while inner.lower() in taken:
        k += 1
        inner = f"{base}_{k}"
    return inner


def _apply_faults_to_netlist(text: str, faults: List[Dict[str, Any]]) -> str:
    """Rewrite a SPICE deck to reflect injected faults (schematic path).

    burnt   → comment the element line out (open)
    dead    → set a V source's value to 0
    drift   → scale the element's numeric value by <factor>
    leak    → add a shunt resistor across the part's first two nodes
    short   → merge ref_b's first node into ref_a's first node
    cold    → series resistor at the pad: the pin is renamed to a UNIQUE
              internal node and bridged from the original node
    reversed→ swap the element's first two nodes
    Field handling follows the parser's rule — commas and parentheses
    separate fields (`R2 2,0 1k` and `R2(OUT,0),1k` both have nodes
    2/OUT and 0), so rewrites never drop a node and never touch a
    value/model token (the short merge renames node fields only).
    """
    import re as _re
    lines = text.splitlines()
    # index elements by name for node lookup
    circ = NL.parse_spice(text)
    elmap = {e.name.lower(): e for e in circ.elements}
    # every node name the deck already defines (case-insensitive) — the
    # pool a cold joint's internal name must stay clear of
    used_nodes = set()
    for e in circ.elements:
        for nn in getattr(e, "n", []) or []:
            used_nodes.add(str(nn).lower())
    used_nodes.update(n for n in ("0", "gnd"))
    # every element name the deck already defines (case-insensitive) —
    # synthesized bridges (Rcold_/Rleak_…) must not collide either, or
    # the faulty deck dies with "Duplicate element name" (round 7)
    used_elems = {str(e.name).lower() for e in circ.elements}
    out = []
    nid = 0
    for line in lines:
        s = line.strip()
        if not s or s.startswith("*") or s.startswith("."):
            out.append(line)
            continue
        line_fields = _split_fields(s)
        if not line_fields:
            out.append(line)
            continue
        # parser's field rule — `R2,A,0,1k` has element name R2; plain
        # split() saw "R2,A,0,1k" and matched no fault at all
        name = line_fields[0][0]
        fault = next((f for f in faults if f["ref"].lower() == name.lower()), None)
        if not fault:
            out.append(line)
            continue
        kind = fault["kind"]
        dev = elmap.get(name.lower())
        nodes = getattr(dev, "n", []) if dev else []
        if kind == "burnt":
            out.append("* " + line + "  ! burnt (open)")
        elif kind == "dead" and name.upper().startswith("V"):
            # Vname n+ n- <value>  → set value to 0
            out.append(_re.sub(r"\b(\d+\.?\d*)\s*$", "0", line) + "  ! dead supply")
        elif kind == "drift":
            factor = float(fault["params"][0]) if fault["params"] else 1.0
            # scale the trailing SPICE value token (470, 1k, 4.7u, 2MEG …).
            # The old decimal-only regex could not match "1k" (the \b
            # before the suffix fails), so the line was left intact and
            # only the annotation said drift — a silent no-op fault.
            new = _rescale_last_value(line, factor)
            if new is None:
                out.append(line + f"  ! drift ×{factor} (no scalable value)")
            else:
                out.append(new + f"  ! drift ×{factor}")
        elif kind == "reversed" and len(nodes) >= 2:
            # swap the two NODE fields with the parser's field rule —
            # plain split() glued "2,0" into one token and swapped the
            # VALUE into a node position on comma-separated decks
            swapped = _swap_node_fields(line)
            out.append((swapped or line) + "  ! reversed")
        elif kind == "leak" and len(nodes) >= 2:
            ohms = float(fault["params"][0]) if fault["params"] else 100.0
            nid += 1
            rname = _unique_internal_node(f"Rleak_{name}_{nid}", used_elems)
            used_elems.add(rname.lower())
            out.append(line)
            out.append(f"{rname} {nodes[0]} {nodes[1]} {ohms}")
        elif kind == "cold" and len(nodes) >= 1:
            # A cold joint is a SERIES resistance AT the pad: the pin no
            # longer reaches its node directly. Rename THIS line's node
            # field to an internal node and bridge original→internal with
            # Rcold (same semantics as boardview's cold_joint_node).
            # The old model put a resistor from the node to GROUND — that
            # is a shunt (leak-like) fault: it moved the voltage for the
            # wrong reason (divider OUT 4.5→3 V instead of the series
            # model's 6 V; audit round 5).
            pad = fault["params"][0] if fault["params"] else "1"
            pi = int(pad) - 1 if pad.isdigit() else 0
            pi = min(pi, len(nodes) - 1)
            node = nodes[pi]
            ohms = 1000.0
            nid += 1
            fields = _split_fields(line)          # parser's field rule:
            tok_i = 1 + pi                        # name, then nodes
            if tok_i < len(fields) and \
                    fields[tok_i][0].lower() == str(node).lower():
                base = f"NCOLD_{name}_{pi + 1}"
                # unique against every deck node AND every internal name
                # chosen earlier in this pass — a pre-existing NCOLD_R2_1
                # node in the deck must NOT capture the pin (round 6)
                inner = _unique_internal_node(base, used_nodes)
                used_nodes.add(inner.lower())
                # the bridge's ELEMENT name must be unique too: a deck
                # that already defines rcold_r2_1 (any case) would make
                # the faulty deck unparseable — "Duplicate element name"
                rname = _unique_internal_node(f"Rcold_{name}_{nid}",
                                              used_elems)
                used_elems.add(rname.lower())
                _, a, b = fields[tok_i]
                out.append(line[:a] + inner + line[b:])
                out.append(f"{rname} {node} {inner} {ohms}"
                           "  ! cold joint")
            else:
                out.append(line)
        elif kind == "short":
            # handled in a second pass (rename across all lines)
            out.append(line)
        else:
            out.append(line)
    # short: merge ref_b's first node into ref_a's first node
    for f in faults:
        if f["kind"] != "short":
            continue
        da = elmap.get(f["ref"].lower())
        db = elmap.get(f["params"][0].lower()) if f["params"] else None
        if da and db and getattr(da, "n", []) and getattr(db, "n", []):
            keep = da.n[0]
            kill = db.n[0]
            if keep != kill and kill != "0":
                # node-FIELDS-ONLY span rename with the parser's field
                # rule — the " kill " text replace missed comma decks
                # (round 7) and renaming every field after the name
                # corrupted VALUE tokens that equaled the node number
                # (`Rtop VIN 2 1` → Rtop = 2 Ω, round 8)
                out = [_short_rename_line(o, kill, keep, elmap) for o in out]
    return "\n".join(out)


def _node_lookup(nodes) -> dict:
    """Case-insensitive view of a solve's node map. SPICE names ignore
    letter case: golden OUT vs faulty out is the SAME node — a
    case-sensitive lookup printed a fabricated absent (round 7)."""
    out = {}
    for k, v in nodes.items():
        out.setdefault(str(k).casefold(), v)
    return out


def _bench_node_row(name: str, gv, fv) -> Optional[str]:
    """One row of the bench node table. When a solve no longer CONTAINS
    the node (an unloaded branch was cut, an island detached), printing
    "0.000 V" would be a lie — the DMM reads open there — so the missing
    side and Δ are shown as absent (audit round 6)."""
    if gv is None and fv is None:
        return None
    if gv is None or fv is None:
        gs = f"{gv:>8.3f} V" if gv is not None else f"{'absent':>10}"
        fs = f"{fv:>8.3f} V" if fv is not None else f"{'absent':>10}"
        return f"  {name[:12]:<12} {gs} {fs}   absent ⚠"
    if abs(gv) < 0.01 and abs(fv) < 0.01:
        return None
    d = fv - gv
    flag = " ⚠" if abs(d) > max(0.1, abs(gv) * 0.1) else ""
    return f"  {name[:12]:<12} {gv:>8.3f} V {fv:>8.3f} V {d:>+7.3f}{flag}"


def _split_job_flags(args: str) -> Tuple[str, bool, Optional[float]]:
    """v1.1.15 (round-10): parse --job / --timeout N off a heavy
    command's argument string; everything else passes through unchanged.
    Raises ValueError on a malformed --timeout."""
    toks = (args or "").split()
    job_mode = False
    timeout: Optional[float] = None
    rest: List[str] = []
    i = 0
    while i < len(toks):
        t = toks[i]
        if t == "--job":
            job_mode = True
        elif t == "--timeout" and i + 1 < len(toks):
            timeout = float(toks[i + 1])   # may raise ValueError
            i += 1
        else:
            rest.append(t)
        i += 1
    return " ".join(rest), job_mode, timeout


def _deadline_hook(timeout: float):
    """Synchronous --timeout mode: abandon the solve at the deadline.
    The raised JobCancelled becomes the honest no-numbers message."""
    from .. import jobs as JOBS
    deadline = time.time() + timeout

    def hook():
        if time.time() > deadline:
            raise JOBS.JobCancelled(f"timeout after {timeout:g}s")
    return hook


def _run_heavy_sync(fn, timeout: Optional[float]) -> str:
    """Run fn() synchronously with an optional deadline (round-10). A
    cancelled/timed-out solve leaves NOTHING written: bench solves are
    assigned only after both complete."""
    from .. import jobs as JOBS
    if timeout is None:
        return fn()
    JOBS.set_hook(_deadline_hook(timeout))
    try:
        return fn()
    except JOBS.JobCancelled as e:
        return (" solve abandoned: " + str(e) + "\n"
                "  NO valid numbers are shown; previous bench results\n"
                "  and stored data are untouched.\n"
                "  (run the command with --job to keep the interface free)")
    finally:
        JOBS.set_hook(None)


def _job_case_id() -> str:
    try:
        from .. import case_management as case_mgmt
        ac = case_mgmt.get_active_case()
        return f"case#{ac.id}" if ac else "no-case"
    except Exception:
        return "no-case"


def _start_heavy_job(kind: str, label: str, fn, usage: str) -> str:
    from .. import jobs as JOBS
    try:
        job = JOBS.start(kind, label, _job_case_id(), fn)
    except ValueError as e:
        return f" {e}"
    except RuntimeError as e:
        return f" {e}"
    return (f" JOB {job.id} started: {label}\n"
            f"  progress: 'task jobs' · cancel: 'task cancel {job.id}' ·"
            f" the result appears in the job when done\n{usage}")


def bench(args: str = "") -> str:
    """Solve golden + faulty — after re-syncing the bench with the ACTIVE
    CASE (v1.1.7, see sync_active_case).

    v1.1.15 (round-10) heavy-op flags:
      repair bench --job        tracked background job ('task jobs' /
                                'task cancel Jnnn' — cancel writes nothing)
      repair bench --timeout N  synchronous, abandoned at the deadline
                                (no valid numbers, previous data intact)"""
    try:
        rest, job_mode, timeout = _split_job_flags(args)
    except ValueError as e:
        return f" {e}"
    if timeout is not None and timeout <= 0:
        return " --timeout needs a positive number of seconds"
    if job_mode:
        return _start_heavy_job(
            "bench", "repair bench — golden+faulty solve",
            lambda _j: bench_sync(rest),
            "  (interface stays free; the board keeps solving)")
    return _run_heavy_sync(lambda: bench_sync(rest), timeout)


def bench_sync(args: str = "") -> str:
    ok, note = sync_active_case("powering the bench")
    if not ok:
        return note
    return ((note + "\n") if note else "") + _bench_run()


def _bench_run() -> str:
    if _SESSION["board"] is None:
        return " no board loaded — 'repair load <path>' first"
    board = _SESSION["board"]
    if _SESSION["source"] == "schematic":
        return _bench_schematic()
    # boardview path
    golden_board = copy.deepcopy(board)
    for c in golden_board["components"]:
        c["state"] = _healthy_state(c)
        c.pop("drift", None)
    # v1.1.15 (round-10): both solves complete BEFORE anything is
    # assigned — a cancel/timeout mid-way leaves the session untouched.
    try:
        g_solve = S.solve_board(golden_board, {"powerState": "S0"})
    except Exception as e:
        from .. import jobs as JOBS
        if isinstance(e, JOBS.JobCancelled):
            raise                      # abandon: nothing written
        return f" golden solve failed: {e}"
    f_solve = _SESSION["faulty"]
    if f_solve is None:
        try:
            f_solve = S.solve_board(board, {"powerState": "S0"})
        except Exception as e:
            from .. import jobs as JOBS
            if isinstance(e, JOBS.JobCancelled):
                raise                  # abandon: nothing written
            return (f" faulty solve failed: {e}\n"
                    f"  (the injected fault may make the board unsolvable —\n"
                    f"   that itself is a diagnostic clue: a hard short)")
    _SESSION["golden"], _SESSION["faulty"] = g_solve, f_solve
    g, f = _SESSION["golden"], _SESSION["faulty"]
    L = [f" REPAIR · BENCH — {_SESSION['title']}"]
    L.append("  " + "─" * 54)
    if not f.op.converged:
        L.append("  ⚠ faulty solve did not converge — likely a hard short")
    # rails: nodes that look like supply rails
    rail_names = sorted(set(list(g.op.nodes)[:12]))
    ffold = _node_lookup(f.op.nodes)
    rails = [n for n in rail_names
             if n.casefold() not in ("0", "gnd")
             and abs(g.op.nodes.get(n, 0)) > 0.01]
    L.append("  node         golden     faulty     Δ")
    L.append("  " + "─" * 54)
    for n in rails[:12]:
        # faulty lookup is case-insensitive: golden OUT vs faulty out
        # is the same node, not "absent" (round 7)
        row = _bench_node_row(n, g.op.nodes.get(n),
                              ffold.get(n.casefold()))
        if row:
            L.append(row)
    if _SESSION["injected"]:
        L.append("")
        L.append(f"  injected faults: {len(_SESSION['injected'])} (hidden until diagnose/solve)")
    if _SESSION["objectives"]:
        res = S.check_objectives(board, f) if _SESSION["source"] != "schematic" else _check_schematic(board, _SESSION["conn"], f, _SESSION["objectives"])
        npass = sum(1 for r in res if r["pass"])
        L.append(f"  test bench: {npass}/{len(res)} objectives passing"
                 + ("  ← board is broken" if npass < len(res) else ""))
    note = _converged_note(_SESSION["faulty"])
    if note:
        L.append(note)
    L.append(_sim_footer())
    L.append("")
    L.append("  next: 'repair map' · 'repair probe <ref>' · 'repair diagnose <ref> <kind>'")
    return "\n".join(L)


def _bench_schematic() -> str:
    """Schematic bench: solve the original deck (golden) and the
    fault-edited deck (faulty) with the netlist engine."""
    conn = _SESSION["conn"]
    text = _SESSION["netlist_text"]
    try:
        _SESSION["golden"], _ = _solve_schematic(text, conn)
    except Exception as e:
        return f" golden solve failed: {e}"
    faulty_text = _apply_faults_to_netlist(text, _SESSION["injected"])
    _SESSION["_faulty_text"] = faulty_text
    try:
        _SESSION["faulty"], _ = _solve_schematic(faulty_text, conn)
    except Exception as e:
        return (f" faulty solve failed: {e}\n"
                f"  (the injected fault may make the deck unsolvable)")
    g, f = _SESSION["golden"], _SESSION["faulty"]
    L = [f" REPAIR · BENCH — {_SESSION['title']}"]
    L.append("  " + "─" * 54)
    if not f.op.converged:
        L.append("  ⚠ faulty solve did not converge — likely a hard short")
    rail_names = sorted(n for n in g.op.nodes
                        if n.casefold() not in ("0", "gnd"))
    ffold = _node_lookup(f.op.nodes)
    L.append("  node         golden     faulty     Δ")
    L.append("  " + "─" * 54)
    for n in rail_names[:12]:
        # faulty lookup is case-insensitive: golden OUT vs faulty out
        # is the same node, not "absent" (round 7)
        row = _bench_node_row(n, g.op.nodes.get(n),
                              ffold.get(n.casefold()))
        if row:
            L.append(row)
    if _SESSION["injected"]:
        L.append("")
        L.append(f"  injected faults: {len(_SESSION['injected'])} (hidden until diagnose/solve)")
    if _SESSION["objectives"]:
        res = _check_schematic(_SESSION["board"], _SESSION["conn"], f,
                               _SESSION["objectives"])
        npass = sum(1 for r in res if r["pass"])
        L.append(f"  test bench: {npass}/{len(res)} objectives passing"
                 + ("  ← board is broken" if npass < len(res) else ""))
    note = _converged_note(_SESSION["faulty"])
    if note:
        L.append(note)
    L.append(_sim_footer())
    L.append("")
    L.append("  next: 'repair probe <ref>' · 'repair diagnose <ref> <kind>'")
    return "\n".join(L)


# ---------------------------------------------------------------------------
# navigation
# ---------------------------------------------------------------------------

def render_map() -> str:
    if _SESSION["board"] is None:
        return " no board loaded"
    from . import trace as TR
    loaded = {"board": _SESSION["board"], "conn": _SESSION["conn"],
              "title": _SESSION["title"]}
    return TR.render_pcbfix(loaded, width=64, height=20)


def parts() -> str:
    if _SESSION["board"] is None:
        return " no board loaded"
    comps = sorted(_SESSION["board"]["components"], key=lambda c: c["ref"])
    L = [f" REPAIR · PARTS — {len(comps)} on the board"]
    L.append("  " + "─" * 54)
    for c in comps[:40]:
        val = c.get("label") or c.get("ref")
        nets = ",".join(p.get("net", "?") for p in c.get("pads", [])[:3])
        L.append(f"  {c['ref']:<8} {c.get('kind','?'):<11} {str(val)[:10]:<10} nets:{nets}")
    if len(comps) > 40:
        L.append(f"  … +{len(comps)-40} more")
    return "\n".join(L)


def net_report(name: str) -> str:
    if _SESSION["board"] is None:
        return " no board loaded"
    from . import trace as TR
    loaded = {"board": _SESSION["board"], "conn": _SESSION["conn"],
              "title": _SESSION["title"]}
    return TR.net_report_pcbfix(loaded, name.strip())


# ---------------------------------------------------------------------------
# measurement — DMM + scope, via deadboard primitives + dbspice DMM
# ---------------------------------------------------------------------------

def _ensure_solved() -> bool:
    if _SESSION["faulty"] is None:
        bench()
    return _SESSION["faulty"] is not None


def probe(ref: str, pad: str = "1") -> str:
    if _SESSION["board"] is None:
        return " no board loaded"
    if not _ensure_solved():
        return " board not solved — run 'repair bench' first"
    board, conn = _SESSION["board"], _SESSION["conn"]
    solve = _SESSION["faulty"]
    net = DMM.net_of_pad(board, conn, ref, pad)
    if net < 0:
        c = next((x for x in board["components"] if x["ref"] == ref), None)
        if c is None:
            return f" part {ref} not found"
        pads = [p["name"] for p in c.get("pads", [])]
        return f" {ref} pads: {', '.join(pads)} — probe <ref> <pad>"
    if not getattr(solve.op, "converged", True):
        # v1.1.15 (round-10): a non-converged solve has no valid
        # readings — show NO number instead of a plausible one.
        return (" probe unavailable: the last solve did NOT converge —"
                " run 'repair bench' and treat it as a diagnostic clue"
                " (a hard short); no valid voltage can be shown.")
    node = solve.netlist.net_node.get(net)
    v = solve.op.nodes.get(node) if node else None
    _SESSION["probes"] += 1
    if not isinstance(v, (int, float)):
        return f" DMM VDC at {ref}.{pad} → (node not energized)"
    out = (f" DMM VDC at {ref}.{pad} → {v:.3f} V"
           + ("  ⚠ floating" if abs(v) < 0.001 and ref[:1] != "J" else ""))
    if _has_placeholder_values():
        out += "\n  ⚠ PLACEHOLDER part values present (no BOM) — estimate, not a real-board measurement."
    out += "\n  (SIMULATED bench model)"
    return out


def ohm(ref: str, pad_a: str = "1", pad_b: str = "2") -> str:
    if _SESSION["board"] is None:
        return " no board loaded"
    board, conn = _SESSION["board"], _SESSION["conn"]
    a = DMM.net_of_pad(board, conn, ref, pad_a)
    b = DMM.net_of_pad(board, conn, ref, pad_b)
    if a < 0 or b < 0:
        return f" {ref}.{pad_a}/{pad_b} not probeable"
    r = DMM.measure_ohms(board, conn, a, b)
    beep = " · CONTINUITY BEEP" if r.beep else ""
    return f" DMM Ω {ref}.{pad_a}↔{ref}.{pad_b} → {r.text}{beep}"


def diode(ref: str) -> str:
    if _SESSION["board"] is None:
        return " no board loaded"
    board, conn = _SESSION["board"], _SESSION["conn"]
    a = DMM.net_of_pad(board, conn, ref, "1")
    b = DMM.net_of_pad(board, conn, ref, "2")
    if a < 0 or b < 0:
        return f" {ref} not probeable"
    fwd = DMM.measure_diode(board, conn, a, b)
    rev = DMM.measure_diode(board, conn, b, a)
    return f" DMM diode {ref}: fwd {fwd.text} · rev {rev.text}"


def scope(node: str) -> str:
    """Transient capture at a node — uses the ltspice transient solver
    on the (faulty) board's netlist.

    ``repair scope <node> real <vpp> <freq_hz>`` enters the technician's
    REAL bench capture (V peak-to-peak, frequency) and compares it with
    the MODEL waveform side by side — a deviation points at the fault."""
    import re as _re
    rest = node.strip()
    real_m = _re.match(r"^(?P<target>\S+)\s+(?:--real|real)\s+"
                      r"(?P<vpp>[\d.]+)\s+(?P<freq>-?[\d.]+)\s*$", rest,
                      _re.I)
    if real_m:
        return _scope_compare(real_m.group("target"),
                              float(real_m.group("vpp")),
                              float(real_m.group("freq")))
    return _scope_capture(rest)


def _scope_capture(target: str) -> str:
    """Model-only transient capture (the old `scope` behaviour)."""
    if _SESSION["board"] is None:
        return " no board loaded"
    if not _ensure_solved():
        return " run 'repair bench' first"
    solve = _SESSION["faulty"]
    # map a node name or ref.pad to a circuit node
    n = target.strip()
    if "." in n:
        ref, pad = n.split(".", 1)
        net = DMM.net_of_pad(_SESSION["board"], _SESSION["conn"], ref, pad)
        if net < 0:
            return f" {n} not found"
        n = solve.netlist.net_node.get(net, n)
    # schematic solves carry transient=None (no transient engine) — a
    # hasattr check alone would call None and crash.
    transient = getattr(solve, "transient", None)
    sig = transient(n) if callable(transient) else None
    if sig is None:
        # fall back: report the DC value with a note
        v = solve.op.nodes.get(n)
        if v is None:
            key = next((k for k in solve.op.nodes if k.lower() == n.lower()), None)
            if key is None:
                return f" {target} not found in the solved model"
            v = solve.op.nodes[key]
        return (f" SCOPE @ {target} → DC {v:.3f} V (no transient stimulus;\n"
                f"   add an AC/pulse source to the netlist for a waveform)")
    return _format_scope(target, sig)


def _scope_compare(target: str, real_vpp: float, real_freq: float) -> str:
    """Overlay the technician's REAL capture (vpp + frequency) with the
    MODEL transient at the same node — the missing link between the
    simulated scope and the real bench scope."""
    model = _scope_capture(target)
    L = [f" SCOPE COMPARE — {target}  (model vs real bench)"]
    L.append("  " + "─" * 54)
    if not (model.startswith(" SCOPE @") or model.startswith(" SCOPE —")):
        L.append("  model      : no transient available at this node")
        L.append("               " + model.strip())
        L.append(f"  real       : {real_vpp:g} Vpp · {real_freq:g} Hz")
        L.append("  verdict    : cannot compare — the model has no waveform")
        L.append("               (add an AC/pulse source, or compare DC")
        L.append("                levels with 'repair probe' instead)")
        return "\n".join(L)
    # parse the model's own numbers back out of its formatted report
    import re as _re
    mv = _re.search(r"([+-]?[\d.]+) V … ([+-]?[\d.]+) V", model)
    mf = _re.search(r"~([\d.eE+-]+) Hz", model)
    if not mv:
        # model solved but is DC (no transient stimulus)
        tail = model.split("\n", 1)
        L.append("              " + (tail[1].strip() if len(tail) > 1
                                 else tail[0].strip()))
        L.append(f"  real       : {real_vpp:.3f} Vpp · {real_freq:g} Hz")
        L.append("  verdict    : the MODEL is DC but the real node carries a "
                 "waveform —")
        L.append("               the model lacks the stimulus that drives "
                 "it (add an")
        L.append("               AC/pulse source), or you are probing a "
                 "node the model")
        L.append("               does not energise. Compare DC levels with "
                 "'repair probe'.")
        return "\n".join(L)
    v_min, v_max = float(mv.group(1)), float(mv.group(2))
    m_vpp = v_max - v_min
    L.append(f"  model      : {m_vpp:.3f} Vpp"
             + (f" · ~{float(mf.group(1)):g} Hz" if mf else " (DC)"))
    L.append(f"  real       : {real_vpp:.3f} Vpp · {real_freq:g} Hz")
    verdicts = []
    if real_freq <= 0:
        verdicts.append("real frequency must be > 0 (Hz)")
    elif mf is None:
        verdicts.append("model is DC but the real node oscillates — "
                        "the model is missing the stimulus that drives it")
    else:
        m_freq = float(mf.group(1))
        if real_freq < m_freq / 2 or real_freq > m_freq * 2:
            verdicts.append(f"frequency far off (model ~{m_freq:g} Hz vs real "
                            f"{real_freq:g} Hz) — check the timing components "
                            "around this node")
        else:
            verdicts.append(f"frequency close (model ~{m_freq:g} Hz) — OK")
    if real_vpp > m_vpp * 1.5 + 0.05:
        verdicts.append(f"amplitude far ABOVE the model ({m_vpp:.3f} Vpp) — "
                        "ringing / overshoot the model does not show, or a "
                        "different operating point")
    elif real_vpp < m_vpp * 0.5:
        verdicts.append(f"amplitude far BELOW the model ({m_vpp:.3f} Vpp) — "
                        "the driver is weak or the load drags the node down")
    else:
        verdicts.append(f"amplitude matches the model ({m_vpp:.3f} Vpp) — OK")
    for v in verdicts:
        L.append("  · " + v)
    return "\n".join(L)


def _format_scope(node: str, sig) -> str:
    L = [f" SCOPE — {node}"]
    L.append("  " + "─" * 54)
    times = sig.get("time", [])
    vals = sig.get("values", [])
    if not times:
        return "\n".join(L) + "\n  (no data)"
    vmax, vmin = max(vals), min(vals)
    freq = ""
    if len(vals) > 4 and vmax - vmin > 0.01:
        # crude frequency estimate: zero crossings
        crossings = sum(1 for i in range(1, len(vals))
                        if (vals[i - 1] - (vmax + vmin) / 2) *
                        (vals[i] - (vmax + vmin) / 2) < 0)
        if crossings >= 2:
            dur = times[-1] - times[0]
            freq = f" · ~{crossings / 2 / dur:.6g} Hz"
    L.append(f"  {vmin:.3f} V … {vmax:.3f} V{freq}")
    L.append(f"  pp {vmax - vmin:.3f} V · avg {sum(vals)/len(vals):.3f} V")
    return "\n".join(L)


def ac_sweep() -> str:
    """AC sweep via qucs_s, if the board/netlist has an AC source."""
    if _SESSION["netlist_text"] is None and _SESSION["board"] is not None:
        return (" AC sweep needs a SPICE netlist with an AC source.\n"
                "  load a .cir with an 'V… AC 1' line.")
    from . import qucs_s as Q
    return Q.analyze(_SESSION["netlist_text"])["report"]


def logic(node: str = "") -> str:
    """Truth table of digital nets via chiphippo (best-effort)."""
    from . import chiphippo as CH
    # re-use the netlist if it parses as logic, else hint
    if _SESSION["netlist_text"]:
        try:
            return CH.analyze(_SESSION["netlist_text"], "tt")["report"]
        except Exception:
            pass
    return (" LOGIC · no digital nets detected on this board.\n"
            "  chiphippo works on gate-level netlists (AND/OR/NOT/DFF).")


# ---------------------------------------------------------------------------
# compare — BVSense reveals golden vs faulty at a part
# ---------------------------------------------------------------------------

def compare(ref: str) -> str:
    if _SESSION["board"] is None:
        return " no board loaded"
    if _SESSION["golden"] is None or _SESSION["faulty"] is None:
        bench()
    g, f = _SESSION["golden"], _SESSION["faulty"]
    if not getattr(f.op, "converged", True):
        # v1.1.15 (round-10): no valid numbers from a failed solve.
        return (" compare unavailable: the faulty solve did NOT "
                "converge — no valid golden-vs-faulty numbers can be "
                "shown (a hard short can do this).")
    board, conn = _SESSION["board"], _SESSION["conn"]
    c = next((x for x in board["components"] if x["ref"] == ref), None)
    if not c:
        return f" part {ref} not found"
    L = [f" BVSense · {ref} — golden vs faulty"]
    L.append("  " + "─" * 54)
    for p in c.get("pads", []):
        net = DMM.net_of_pad(board, conn, ref, p["name"])
        gnode = g.netlist.net_node.get(net)
        fnode = f.netlist.net_node.get(net)
        gv = g.op.nodes.get(gnode) if gnode else None
        fv = f.op.nodes.get(fnode) if fnode else None
        if gv is None and fv is None:
            continue
        d = (fv - gv) if isinstance(gv, (int, float)) and isinstance(fv, (int, float)) else 0
        flag = " ⚠" if abs(d) > max(0.05, abs(gv or 0) * 0.1) else " ok"
        L.append(f"  pad {p['name']} ({p.get('net','?')[:12]:<12})"
                 f"  golden {gv if gv is None else f'{gv:.3f} V':>9}"
                 f"  faulty {fv if fv is None else f'{fv:.3f} V':>9}  {flag}")
    L.append("  (SIMULATED golden vs faulty — golden = all-healthy model of the SAME board, not a real healthy board)")
    return "\n".join(L)


# ---------------------------------------------------------------------------
# diagnose — call the fault, scored
# ---------------------------------------------------------------------------

def diagnose(ref: str, kind: str) -> str:
    if _SESSION["board"] is None:
        return " no board loaded"
    if not _SESSION["injected"]:
        return " no fault injected yet — 'repair inject …' or 'repair random'"
    injected = _SESSION["injected"]
    # match: same ref, same kind (params ignored for scoring tolerance)
    matches = [x for x in injected if x["ref"].lower() == ref.lower()
               and x["kind"].lower() == kind.lower()]
    if matches:
        _SESSION["solved"] = True
        _log_job(solved=True)
        score = _score(True)
        return (f" REPAIR · DIAGNOSIS CORRECT  ✓\n"
                f"  ────────────────────────────────────────────────────\n"
                f"  {ref} is {kind} — confirmed.\n"
                f"  score: {score}/1000  ({_SESSION['probes']} probes,"
                f" {_SESSION['wrong']} wrong calls)\n"
                f"  run 'repair fix {ref}' to replace the part and verify")
    _SESSION["wrong"] += 1
    # helpful hint: is the ref right but kind wrong?
    ref_match = [x for x in injected if x["ref"].lower() == ref.lower()]
    if ref_match:
        actual = ref_match[0]["kind"]
        return (f" REPAIR · WRONG CALL  ✗\n"
                f"  {ref} is faulty, but not '{kind}'.\n"
                f"  (you're on the right part — keep measuring.)\n"
                f"  probes so far: {_SESSION['probes']} · wrong: {_SESSION['wrong']}")
    # is the kind right but on the wrong part?
    kind_match = [x for x in injected if x["kind"].lower() == kind.lower()]
    if kind_match:
        return (f" REPAIR · WRONG CALL  ✗\n"
                f"  there IS a {kind} on this board, but not at {ref}.\n"
                f"  probes so far: {_SESSION['probes']} · wrong: {_SESSION['wrong']}")
    return (f" REPAIR · WRONG CALL  ✗\n"
            f"  no {kind} at {ref}. Keep probing.\n"
            f"  probes so far: {_SESSION['probes']} · wrong: {_SESSION['wrong']}")


def _score(correct: bool) -> int:
    if not correct:
        return 0
    base = 1000
    # deduct for probes and wrong calls, floor at 200
    penalty = _SESSION["probes"] * 30 + _SESSION["wrong"] * 150
    return max(200, base - penalty)


# ---------------------------------------------------------------------------
# fix + check
# ---------------------------------------------------------------------------

def fix(ref: str) -> str:
    if _SESSION["board"] is None:
        return " no board loaded"
    was = next((x for x in _SESSION["injected"] if x["ref"].lower() == ref.lower()), None)
    if was is None and not _SESSION["injected"]:
        return f" no fault was injected — nothing to fix on {ref}"
    # remove the fault from the injected list (source of truth for both paths)
    _SESSION["injected"] = [x for x in _SESSION["injected"]
                            if x["ref"].lower() != ref.lower()]
    if _SESSION["source"] != "schematic":
        ok = S.remove_fault(_SESSION["board"], ref)
        if not ok and was is None:
            return f" part {ref} not found"
        # A replaced part is a NEW part: restore its electrical value from
        # the pristine board too. `remove_fault` clears the state flags but
        # leaves a drifted `value` scaled by the fault (drift ×3 kept R1 at
        # 204 Ω after the "repair" — the board never recovered).
        pristine_c = next((x for x in _SESSION.get("pristine_board", {})
                          .get("components", []) if x.get("ref", "").lower()
                          == ref.lower()), None)
        cur = next((x for x in _SESSION["board"]["components"]
                    if x["ref"].lower() == ref.lower()), None)
        if cur is not None and pristine_c is not None:
            for field in ("value", "valueGuessed"):
                if field in pristine_c:
                    cur[field] = copy.deepcopy(pristine_c[field])
                else:
                    cur.pop(field, None)
        _SESSION["conn"] = CONN.build_connectivity(_SESSION["board"])
    _SESSION["faulty"] = None  # re-solve on next bench/check
    bench()
    f = _SESSION["faulty"]
    res = _check_objectives(_SESSION["board"], _SESSION["conn"], f)
    npass = sum(1 for r in res if r["pass"])
    L = [f" REPAIR · FIX — replaced {ref}"]
    L.append("  " + "─" * 54)
    L.append(f"  re-solved · test bench: {npass}/{len(res)} objectives pass")
    if was:
        L.append(f"  the fault was: {was['kind']}"
                 + (f" ({' '.join(was['params'])})" if was['params'] else ""))
    if res and npass == len(res):
        # Success is tied to the performance criteria: the board is only
        # healthy when EVERY test-bench objective passes.
        L.append("  ✓ board is healthy again — all objectives pass")
        _log_job(solved=True)
        _award_repair_xp(L)
    elif res:
        # Objectives still failing → the board is NOT confirmed healthy,
        # no XP, no solved-claim (even with no faults left in the list).
        L.append(f"  ⚠ {len(res) - npass} objective(s) still FAIL — the board "
                 "is not confirmed healthy")
        if _SESSION["injected"]:
            L.append("  there is still an injected fault on the board")
        else:
            L.append("  the injected fault is cleared but the board still "
                     "misbehaves — look for a second fault or a switch "
                     "state the test expects (run 'repair check')")
    else:
        # No objectives at all: nothing to verify health against.
        L.append("  no test-bench objectives on this board — nothing to "
                 "verify the repair against")
        if not _SESSION["injected"]:
            L.append("  (all injected faults are cleared)")
    return "\n".join(L)


def _award_repair_xp(L: List[str]) -> None:
    """Campus XP for solving a repair-bench job (best-effort, never raises)."""
    try:
        from .. import edu as _EDU
        b = _EDU.award(_EDU.XP["repair_solved"], "repair bench solved",
                       "repair", None)
        L.append(f"  campus: +{_EDU.XP['repair_solved']} XP · "
                 f"{_EDU.streak_summary()}")
        if b["badges"]:
            L.append("  🏅 New badge(s): " + ", ".join(
                _EDU.BADGES[k]["name"] for k in b["badges"]))
    except Exception:
        pass


def check() -> str:
    if _SESSION["board"] is None:
        return " no board loaded"
    if not _ensure_solved():
        return " run 'repair bench' first"
    res = _check_objectives(_SESSION["board"], _SESSION["conn"], _SESSION["faulty"])
    if not res:
        return " no test-bench objectives on this board"
    if not getattr(_SESSION["faulty"].op, "converged", True):
        return (" check unavailable: the last solve did NOT converge — "
                "objective states cannot be evaluated reliably.")
    L = [" REPAIR · TEST BENCH"]
    L.append("  " + "─" * 54)
    npass = 0
    for r in res:
        ok = "PASS" if r["pass"] else "FAIL"
        npass += 1 if r["pass"] else 0
        ref = r.get("ref") or r.get("a") or "?"
        sw = r.get("switches")
        sw_s = (" · " + ",".join(f"{k} {'closed' if v else 'open'}"
                                 for k, v in sw.items())) if sw else ""
        if r["type"] == "led":
            lit_s = "lit" if r.get("lit") else "dark"
            want_s = "lit" if r.get("want") else "dark"
            L.append(f"  [{ok}] led@{ref}{sw_s}: {lit_s} (want {want_s})")
        else:
            v = r.get("value")
            vs = f"{v:.3f} V" if isinstance(v, (int, float)) else "?"
            L.append(f"  [{ok}] {r['type']}@{ref}{sw_s}: {vs}"
                     + (f" (want {r['min']:.2f}–{r['max']:.2f} V)"
                        if r["type"] == "voltage" else ""))
    L.append(f"  ── {npass}/{len(res)} objectives pass"
             + ("  ← board is NOT healthy yet" if npass < len(res)
                else "  ← board is healthy"))
    return "\n".join(L)


def solve() -> str:
    """Give up — reveal the injected faults."""
    if not _SESSION["injected"]:
        return " no fault was injected"
    _SESSION["gave_up"] = True
    _log_job(solved=False)
    L = [" REPAIR · SOLUTION REVEALED"]
    L.append("  " + "─" * 54)
    for x in _SESSION["injected"]:
        L.append(f"  {x['ref']:>8}  {x['kind']}"
                 + (f" ({' '.join(x['params'])})" if x['params'] else ""))
    L.append("")
    L.append(f"  probes used: {_SESSION['probes']} · wrong calls: {_SESSION['wrong']}")
    L.append("  run 'repair teach' for the underlying theory")
    return "\n".join(L)


def teach() -> str:
    """faultfinder teach-card keyed to the injected fault kind."""
    if not _SESSION["injected"]:
        return " inject a fault first, or 'repair random'"
    kind = _SESSION["injected"][0]["kind"]
    from . import faultfinder as FF
    # map repair fault kinds to faultfinder teach ids
    teach_map = {"burnt": "led-backwards", "dead": "led-backwards",
                 "leak": "led-backwards", "cold": "led-backwards",
                 "reversed": "led-backwards", "drift": "led-backwards",
                 "short": "led-backwards"}
    return FF.teach(teach_map.get(kind, "led-backwards"))


# ---------------------------------------------------------------------------
# canifol job logging (orchestration)
# ---------------------------------------------------------------------------

def _log_job(solved: bool) -> None:
    if _SESSION.get("job_logged"):
        return
    if not _SESSION["path"]:
        return
    try:
        from . import canifol as CN
        CN.add("virtual-bench", os.path.basename(_SESSION["path"]),
               fault=", ".join(f"{x['ref']}:{x['kind']}" for x in _SESSION["injected"]))
        _SESSION["job_logged"] = True
    except Exception:
        pass


# ---------------------------------------------------------------------------
# help + status
# ---------------------------------------------------------------------------

def help_text() -> str:
    return __doc__.split("Commands")[1].strip() if __doc__ else "(no help)"


# ---------------------------------------------------------------------------
# bench persistence (v1.1.2) — the round survives closing the app
# ---------------------------------------------------------------------------

def _persist(clear: bool = False) -> None:
    """Best-effort snapshot of the bench round into repair_bench_state.

    Saved after EVERY repair subcommand (by the tool dispatcher), so a
    bench game in progress survives closing the app: `repair resume`
    reloads the board, re-plants the same faults deterministically and
    restores the score counters.

    ``clear=True`` (explicit 'repair new') drops the saved round. With an
    EMPTY session the function touches NOTHING — a fresh process running
    'repair status' / 'repair resume' must not delete the round it is
    about to offer."""
    try:
        from .. import database
        if clear:
            database.execute("DELETE FROM repair_bench_state")
            return
        if _SESSION["board"] is None or not _SESSION["path"]:
            return
        database.execute("DELETE FROM repair_bench_state")
        database.execute(
            "INSERT INTO repair_bench_state(source, path, title, "
            "injected_json, probes, wrong, solved, gave_up, updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (_SESSION["source"], _SESSION["path"], _SESSION["title"],
             json.dumps(_SESSION["injected"]), int(_SESSION["probes"]),
             int(_SESSION["wrong"]), 1 if _SESSION["solved"] else 0,
             1 if _SESSION["gave_up"] else 0, database.now_iso()))
    except Exception:
        pass


def saved_row() -> Optional[Dict[str, Any]]:
    """The persisted bench round, if one was saved."""
    try:
        from .. import database
        return database.query_one(
            "SELECT * FROM repair_bench_state ORDER BY id DESC LIMIT 1")
    except Exception:
        return None


def resume() -> str:
    """Reload the saved bench round (after an app restart)."""
    row = saved_row()
    if not row:
        return (" no saved bench job — start one:  repair load <path>  /  "
                "repair random")
    out = load(row["path"])
    if "loaded" not in out:
        return f" could not reload the saved board:\n{out}"
    saved = json.loads(row["injected_json"] or "[]")
    for f in saved:
        args = " ".join([f["ref"], f["kind"]] + list(f.get("params") or []))
        inject(args)
    _SESSION["probes"] = int(row["probes"] or 0)
    _SESSION["wrong"] = int(row["wrong"] or 0)
    _SESSION["solved"] = bool(row["solved"])
    _SESSION["gave_up"] = bool(row["gave_up"])
    n = len(_SESSION["injected"])
    L = [f" REPAIR · RESUMED — {row['title']}",
         "  " + "─" * 54,
         f"  source:  {row['source']} — {row['path']}",
         f"  faults:  {n}"
         + (" (identity hidden — keep diagnosing)" if n and not
            (_SESSION["solved"] or _SESSION["gave_up"]) else ""),
         f"  probes: {_SESSION['probes']} · wrong: {_SESSION['wrong']}",
         f"  saved:   {str(row['updated_at'])[:16]}"]
    if n and not (_SESSION["solved"] or _SESSION["gave_up"]):
        L.append("\n  continue: repair bench  ·  repair probe <ref>  ·  "
                 "repair diagnose <ref> <kind>")
    elif _SESSION["solved"]:
        L.append("\n  round already SOLVED — 'repair random' for a fresh one")
    elif _SESSION["gave_up"]:
        L.append("\n  round was given up — 'repair random' for a fresh one")
    else:
        L.append("\n  next: 'repair random' or 'repair inject <ref> <kind>'")
    return "\n".join(L)


def status() -> str:
    if _SESSION["board"] is None:
        saved = None
        try:
            saved = saved_row()
        except Exception:
            saved = None
        if saved:
            return (" REPAIR · no board loaded — but a saved job is "
                    f"waiting: '{saved['title']}'\n"
                    "  continue it:  repair resume\n"
                    f"  or start fresh:  repair load <path>  ·  repair random")
        return (" REPAIR · no board loaded\n"
                "  'repair load <path>' — drag a .pcbfix.json or .cir file in")
    L = [f" REPAIR · {_SESSION['title']}"]
    L.append("  " + "─" * 54)
    L.append(f"  source:   {_SESSION['source']} — {_SESSION['path']}")
    L.append(f"  parts:    {len(_SESSION['board']['components'])}")
    L.append(f"  injected: {len(_SESSION['injected'])}"
             + (" (hidden)" if _SESSION["injected"] and not _SESSION["solved"]
                and not _SESSION["gave_up"] else ""))
    L.append(f"  probes:   {_SESSION['probes']} · wrong: {_SESSION['wrong']}")
    if _SESSION["solved"]:
        L.append("  status:   SOLVED ✓")
    elif _SESSION["gave_up"]:
        L.append("  status:   gave up")
    elif _SESSION["injected"]:
        L.append("  status:   on the bench — diagnose when ready")
    else:
        L.append("  status:   ready — inject a fault or 'repair random'")
    return "\n".join(L)

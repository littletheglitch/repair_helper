"""Board assistant — the repair-chat digital twin (v1.1, Req 3 + Req 7).

Attaches a real boardview (``.pcbfix.json`` — the DEADBOARD/OpenBoardView
export format this project already uses) OR a SPICE netlist
(``.cir`` / ``.net`` / ``.spice``) to a repair case and lets the
technician work ON the actual circuit while chatting:

* ``where <ref>`` / ``part <ref>``  — designator, type, LCSC, footprint,
  state, and every pad → net (shown digitally, per Req 3).
* ``net <name>``                    — every part+pad sitting on a net.
* ``rail list``                     — the board's power rails with expected
  voltages and the converter feeding each one.
* ``rail <name>``                   — full rail report: spec, source path,
  loads, recorded measurements with verdicts.
* ``rail inject <name> <volts>``    — Req 7: SIMULATED voltage injection on
  the chosen rail — expected rail voltage vs injected, estimated current
  draw (from the discovered power tree), downstream rails that should come
  alive, switch-node signal guidance, and an optional SPICE cross-check
  when the numeric solver converges. The outcome is STORED on the case so
  a later `rail check` compares the technician's real bench readings
  against THIS injection's own numbers.
* ``rail check <name> <value> [v|ohm|diode|a]`` — compare an entered
  reading (live V / Ω / diode drop / supply current) against the rail
  spec AND the stored injection model.

Everything is deterministic and offline. Net names come from the board
pads or the netlist nodes; expected values come from
``built_in_knowledge.RAILS`` and the discovered power tree — never
invented.
"""
from __future__ import annotations

import copy
import math
import re
import json
from typing import Any, Dict, List, Optional, Tuple

from . import database

_CACHE: Dict[int, Dict[str, Any]] = {}   # case_id → loaded board bundle

# net-name → rail-ish heuristics
_RAIL_RX = re.compile(
    r"^(\+?V(BUS|BAT|IN|CC|DD|CORE|MAIN|SYS|AUX|BACKLIGHT|3P3|5P0)?)"
    r"|(^\+?\d+(?:[._]\d+)?V[0-9A-Z_]*$)"
    r"|(^\d+(?:[._]\d+)?V[0-9A-Z_]*$)"
    r"|(ALW|S5|S3|S0|SUS|DUAL)$", re.I)
_V_NUM_RX = re.compile(r"(\d+(?:[.,]\d+)?)")


# ---------------------------------------------------------------------------
# Loading + caching
# ---------------------------------------------------------------------------

def attach(case_id: int, path: str) -> str:
    """Attach a .pcbfix.json boardview — or a raw .brd boardview (v1.1.3) —
    to a case (parsed immediately)."""
    from .tools import trace
    low = str(path).lower()
    if low.endswith((".tvw", ".fz", ".fzz", ".kicad_pcb", ".bom")):
        from .dbspice.brd import raw_board_hint
        return raw_board_hint(low.rsplit(".", 1)[-1])
    try:
        loaded = trace.load_pcbfix(path)
    except Exception as e:
        return (f"Could not parse '{path}' as a boardview: {e}\n"
                "Convert with the DEADBOARD export or drag the JSON here.")
    board = loaded["board"]
    n_comp = len(board.get("components", []))
    nets = _net_set(board)
    # v1.1.15 (round-10): a boardview with no components or no nets is
    # INCOMPLETE — reject it with the file name and the reason instead
    # of attaching a useless 0-part board (round-10 audit requirement).
    if n_comp == 0 or not nets:
        why = ("no components found in the file"
               if n_comp == 0 else "no electrical nets could be derived "
               "(no pads/traces)")
        return (f"REJECTED: '{path}' is an incomplete boardview — {why}.\n"
                "  Nothing was attached. Export the boardview again with "
                "components and pads, or attach a SPICE netlist instead "
                "(case netlist <path>).")
    now = database.now_iso()
    cur = database.execute(
        "INSERT INTO case_boardviews(case_id, path, title, n_components, "
        "n_nets, attached_at) VALUES(?,?,?,?,?,?)",
        (case_id, str(path), loaded.get("title") or "", n_comp, len(nets), now))
    database.add_timeline(case_id, "boardview",
                          f"Attached boardview '{path}' ({n_comp} parts, "
                          f"{len(nets)} nets)")
    _CACHE.pop(case_id, None)
    bid = int(cur.lastrowid)
    # v1.1.8: raw boardviews without a BOM carry PLACEHOLDER part values —
    # disclose that on attach (the repair bench already does; round-3 audit)
    guessed = sum(1 for c in board.get("components", [])
                  if c.get("valueGuessed"))
    warn = (f"  ⚠ {guessed} parts carry PLACEHOLDER values (raw boardview "
            "import, no BOM) —\n  model numbers built on them are estimates, "
            "not the real schematic's values.\n") if guessed else ""
    return (f"Boardview attached to case #{case_id} (row #{bid}).\n"
            f"  title: {loaded.get('title')}\n"
            f"  parts: {n_comp} · nets: {len(nets)}\n"
            + warn
            + "Try:  rail list  ·  rail +3V3  ·  where U1  ·  net CHIP_PU")


def active_row(case_id: int) -> Optional[Dict[str, Any]]:
    return database.query_one(
        "SELECT * FROM case_boardviews WHERE case_id=? ORDER BY id DESC LIMIT 1",
        (case_id,))


def active_netlist_row(case_id: int) -> Optional[Dict[str, Any]]:
    return database.query_one(
        "SELECT * FROM case_netlists WHERE case_id=? ORDER BY id DESC LIMIT 1",
        (case_id,))


def detach(case_id: int) -> str:
    database.execute("DELETE FROM case_boardviews WHERE case_id=?", (case_id,))
    _CACHE.pop(case_id, None)
    return f"Boardview detached from case #{case_id}."


# ---------------------------------------------------------------------------
# SPICE netlist attachment — the SAME case, the SAME rail commands
# ---------------------------------------------------------------------------

_NETLIST_EXT = (".cir", ".net", ".spc", ".spice", ".ckt")


def attach_netlist(case_id: int, path: str) -> str:
    """Attach a SPICE deck to the case (one pipeline for boardview AND
    netlist: `rail inject/check` below work on both). The deck is parsed
    immediately; a synth board is derived so where/net/parts work too."""
    from .tools import repair_scenario as RS
    import os
    p = path.strip().strip('"').strip("'")
    if not p:
        return " usage: case netlist <path.cir|.net|.spice>"
    if not os.path.exists(p):
        return f" file not found: {p}"
    if not p.lower().endswith(_NETLIST_EXT):
        return (" that does not look like a SPICE deck — expected one of: "
                + " ".join(_NETLIST_EXT))
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
        circuit = RS.NL.parse_spice(text)
        board = RS._synth_board_from_netlist(circuit)
        conn = RS._build_schematic_conn(board)
    except Exception as e:
        return (f"REJECTED: could not parse '{p}' as a SPICE netlist: "
                f"{e}\n"
                "  Nothing was attached. Check the deck syntax (element "
                "lines like R1 N1 N2 1k, and .end) and try again.")
    if not circuit.elements:
        # v1.1.15 (round-10): a deck with ZERO elements parses but is
        # content-free — refuse it (the old code printed success with
        # "elements: 0").
        return (f"REJECTED: '{p}' contains no circuit elements — only "
                f"{len(circuit.comments)} comment/unsupported lines.\n"
                "  Nothing was attached. A usable deck has element lines "
                "(R/L/C/V/I...) and .end.")
    if not text.strip():
        return (f"REJECTED: '{p}' is empty — nothing was attached.")
    now = database.now_iso()
    cur = database.execute(
        "INSERT INTO case_netlists(case_id, path, title, n_elements, "
        "n_nodes, attached_at) VALUES(?,?,?,?,?,?)",
        (case_id, os.path.abspath(p), circuit.title or os.path.basename(p),
         len(circuit.elements), RS._SESSION.get("_node_count", 0), now))
    database.add_timeline(case_id, "netlist",
                          f"Attached SPICE netlist '{p}' "
                          f"({len(circuit.elements)} elements)")
    _CACHE.pop(case_id, None)
    # v1.1.12: disclose what the parser LEFT OUT (unsupported elements)
    # and what is solved as an opaque block (.subckt internals are not
    # addressable by where/net) — a reduced solve must never present
    # itself as the full file (round-7 audit).
    msg = (f"SPICE netlist attached to case #{case_id} (row #{cur.lastrowid}).\n"
           f"  title: {circuit.title or os.path.basename(p)}\n"
           f"  elements: {len(circuit.elements)} · "
           f"nodes: {RS._SESSION.get('_node_count', 0)}\n")
    if board.get("dropped"):
        drefs = ", ".join(str(d["ref"]) for d in board["dropped"][:8])
        msg += (f"  ⚠ REDUCED MODEL: {len(board['dropped'])} element(s) "
                f"left OUT of the model at parse ({drefs}) — solves and "
                "rail verdicts are NOT a full-circuit claim.\n")
    if board.get("opaque"):
        orefs = ", ".join(f"{o['ref']} (.subckt {o['subckt']})"
                          for o in board["opaque"][:5])
        msg += (f"  ⚠ OPAQUE BLOCKS: {orefs} — solved as a whole; their "
                "INTERNAL parts are not addressable by where/net.\n")
    msg += "Try:  rail list  ·  rail inject <net> <volts>  ·  where <ref>"
    return msg


def detach_netlist(case_id: int) -> str:
    database.execute("DELETE FROM case_netlists WHERE case_id=?", (case_id,))
    _CACHE.pop(case_id, None)
    return f"Netlist detached from case #{case_id}."


def _net_set(board: dict) -> List[str]:
    nets: List[str] = []
    for c in board.get("components", []):
        for p in c.get("pads", []):
            n = p.get("net")
            if n and n not in nets:
                nets.append(n)
    return nets


def bundle(case_id: int) -> Optional[Dict[str, Any]]:
    """Loaded circuit + connectivity + power tree for the case (cached).

    One pipeline, two sources (boardview first, SPICE netlist second):
    ``source`` is "boardview" or "netlist"; a netlist bundle carries the
    raw deck text in ``netlist_text`` and its nodes are the net names."""
    if case_id in _CACHE:
        return _CACHE[case_id]
    row = active_row(case_id)
    nrow = active_netlist_row(case_id)
    # v1.1.15 (round-10): when BOTH a boardview and a netlist are
    # attached, the boardview is used (physical geometry wins) — but the
    # choice is ANNOUNCED, never silent; callers surface ``both_note``.
    # A CONFLICT CHECK names the nets that exist in only ONE source —
    # the sources are never merged and the note never picks silently.
    both = row is not None and nrow is not None
    if row:
        try:
            from .tools import trace
            loaded = trace.load_pcbfix(row["path"])
        except Exception:
            return None
        board = loaded["board"]
        conflict_note = ""
        if both:
            try:
                from .tools import repair_scenario as RS
                with open(nrow["path"], "r", encoding="utf-8",
                          errors="replace") as f:
                    _circuit = RS.NL.parse_spice(f.read())
                _synth = RS._synth_board_from_netlist(_circuit)
                gndish = {"0", "gnd", "ground", ""}
                nl_nets = {str(p.get("net", "")).casefold()
                           for c in _synth["components"]
                           for p in c.get("pads", [])} - gndish
                bv_nets = {str(p.get("net", "")).casefold()
                           for c in board["components"]
                           for p in c.get("pads", [])} - gndish
                only_nl = sorted(nl_nets - bv_nets)
                only_bv = sorted(bv_nets - nl_nets)
                if only_nl or only_bv:
                    def _ex(lst):
                        tail = (f" (+{len(lst) - 4} more)"
                                if len(lst) > 4 else "")
                        return ", ".join(lst[:4]) + tail
                    conflict_note = (
                        f" CONFLICT CHECK: {len(only_nl)} net name(s) "
                        f"appear only in the netlist ({_ex(only_nl)}); "
                        f"{len(only_bv)} net name(s) only in the "
                        f"boardview ({_ex(only_bv)}). The sources were "
                        f"NOT merged — results use the BOARDVIEW alone, "
                        f"and netlist-only nets cannot be measured "
                        f"from it.")
            except Exception:
                conflict_note = ""
        b = {"row": row, "board": board, "conn": loaded["conn"],
             "title": loaded.get("title") or row["title"] or row["path"],
             "tree": None, "source": "boardview", "netlist_text": None,
             "both_note": ((f"NOTE: both a boardview and a SPICE netlist "
                            f"are attached — results below come from the "
                            f"BOARDVIEW; the netlist is not merged "
                            f"(separate attachment slots).")
                           + conflict_note) if both else None}
        try:
            from .dbspice.powertree import discover_power_tree
            b["tree"] = discover_power_tree(board, loaded["conn"])
        except Exception:
            b["tree"] = None
        _CACHE[case_id] = b
        return b
    if nrow:
        from .tools import repair_scenario as RS
        try:
            with open(nrow["path"], "r", encoding="utf-8",
                      errors="replace") as f:
                text = f.read()
            circuit = RS.NL.parse_spice(text)
            board = RS._synth_board_from_netlist(circuit)
            conn = RS._build_schematic_conn(board)
        except Exception:
            return None
        b = {"row": nrow, "board": board, "conn": conn,
             "title": nrow["title"] or nrow["path"], "tree": None,
             "source": "netlist", "netlist_text": text,
             "both_note": None}
        _CACHE[case_id] = b
        return b
    return None


# ---------------------------------------------------------------------------
# Lookup helpers
# ---------------------------------------------------------------------------

def _comp_by_ref(board: dict, ref: str) -> Optional[dict]:
    ref = ref.upper().strip()
    for c in board.get("components", []):
        if str(c.get("ref", "")).upper() == ref:
            return c
    return None


# Unicode dash variants (U+2212 minus, U+2013/2014 dashes, fullwidth minus)
# normalize to the ASCII hyphen so 'rail check −5V −5' and a net stored as
# '−5V' behave exactly like '-5V' (v1.1.8: the Unicode-minus name used to
# fall back to the POSITIVE rail spec again).
_MINUS_TRANS = str.maketrans({0x2212: "-", 0x2013: "-", 0x2014: "-",
                              0xFE63: "-", 0xFF0D: "-"})


def norm_sign(s: str) -> str:
    """Normalize Unicode minus/dash variants to the ASCII hyphen."""
    return (s or "").translate(_MINUS_TRANS)


def _fuzzy_net_candidates(board: dict, name: str,
                          strict: bool = False) -> List[str]:
    """All nets matching `name` at the strongest matching tier (exact →
    case-insensitive → compact → canonical voltage). A board can carry
    both 'PP3V3' and '3V3_S5': both canonicalize to '3.3v', and v1.1.3
    silently picked the first — which can change a diagnosis.

    strict=True (rail inject / rail check, v1.1.5): the canonical
    voltage tier is DISABLED for diagnosis-changing commands — it
    matched by shared number alone, so '3V' resolved to a net named
    'IO3' (on a deck with no 3V rail) and the injection ran on the
    wrong net. Exact names only there; 'rail list' shows them.

    The canon tier is number-strict now too: the digits must be glued
    to a V ('3v3' → '3v'), never lifted from anywhere in the name
    ('io3' stays 'io3'), so display lookups cannot cross-match on a
    shared digit either (v1.1.5 audit finding)."""
    name = norm_sign(name.strip())
    nets = _net_set(board)
    if not nets:
        return []
    # v1.1.8: compare with Unicode-minus variants normalized on BOTH sides,
    # so a net stored as '−5V' still resolves for 'rail check -5V' (and
    # vice versa); the board's ORIGINAL net name is returned for display.
    nnets = {norm_sign(n): n for n in nets}
    if name in nnets:
        return [nnets[name]]
    low = {norm_sign(n).lower(): n for n in nets}
    if name.lower() in low:
        return [low[name.lower()]]
    compact = name.lower().replace(" ", "").replace("_", "")
    cands = [orig for k, orig in nnets.items()
             if k.lower().replace("_", "").replace(" ", "") == compact]
    if cands or strict:
        return sorted(set(cands))
    # e.g. "3V" ≈ "3v" ≈ "PP3V" (display lookups only)
    def _canon(s: str) -> str:
        s = s.lower().replace(" ", "")
        m = re.search(r"(\d+(?:[.,]\d+)?)v", s)
        return f"{m.group(1).replace(',', '.')}v" if m else s
    target = _canon(name)
    return sorted({orig for k, orig in nnets.items() if _canon(k) == target})


def _fuzzy_net(board: dict, name: str) -> Optional[str]:
    """The net `name` refers to, ONLY when that is unambiguous."""
    cands = _fuzzy_net_candidates(board, name)
    return cands[0] if len(cands) == 1 else None


def _resolve_net(b: Dict[str, Any], name: str, strict: bool = False):
    """(net, None) when unambiguous; (None, user message) otherwise.
    Ambiguous names are REJECTED with the candidate list — never silently
    mapped to one of them (audit v1.1.3: 'ambiguous rail name was mapped
    to one of the options without confirmation').

    strict=True (v1.1.5 audit): exact net names only — used by the
    commands that can change a diagnosis (rail inject / rail check)."""
    cands = _fuzzy_net_candidates(b["board"], name, strict=strict)
    if not cands:
        if strict:
            return None, (
                f"'{name}' is not an exact net name on this board.\n"
                "  Fuzzy matching is off for inject/check — a wrong net "
                "would change the diagnosis.\n"
                "  See 'rail list' and retry with the full net name.")
        return None, (f"No net '{name}' on this board. See 'rail list'.")
    if len(cands) > 1:
        return None, (
            f"AMBIGUOUS NET '{name}' — {len(cands)} nets match:\n"
            + "\n".join(f"  rail {c}" for c in cands)
            + "\nName one explicitly — a silent pick would risk the "
            "diagnosis on the wrong rail.")
    return cands[0], None


def expected_for_net(name: str) -> Optional[Dict[str, Any]]:
    """Best-match rail spec from built_in_knowledge.RAILS for a net name."""
    from . import built_in_knowledge as BK
    rails = BK.RAILS
    name = norm_sign(name)   # v1.1.8: '−5V' (U+2212) == '-5V' for spec lookup
    if name in rails:
        return {**rails[name], "key": name}
    n = name.upper().replace(" ", "")
    # +3V3 / 3V3 / +3.3V / 3.3VALW / +3V3_ALW → try voltage+class match.
    # The digits must be immediately followed by a V/v token, so IO1 or
    # unconnected-(U3-Pad4) never match a rail by accident.
    # v1.1.7: the SIGN is part of the identity — "-5V" must never fall
    # back to the +5V spec (it used to report a correct -5V reading LOW).
    negative = bool(re.match(r"^(PP)?-", n))
    vm = re.search(r"(\d+(?:[.,]\d+)?)V", n)
    want_v = float(vm.group(1).replace(",", ".")) if vm else None
    if want_v is not None and negative:
        want_v = -want_v
    alw = "ALW" in n or "STBY" in n or "SUS" in n
    best, best_d = None, 9e9
    for key, spec in rails.items():
        km = _V_NUM_RX.search(key)
        kv = float(km.group(1)) if km else None
        if kv is None or want_v is None:
            continue
        if bool(re.match(r"^(PP)?-", key.upper())) != negative:
            continue                    # never match across the sign
        d = abs(kv - want_v)
        is_alw = "ALW" in key or "DUAL" in key or "RTC" in key
        d += 0.0 if (alw == is_alw) else 0.4   # prefer class match
        if d < best_d:
            best, best_d = {**spec, "key": key}, d
    if best and best_d <= 0.6:
        return best
    return None


def _is_rail_name(name: str, tree) -> bool:
    low = name.lower()
    if low.startswith("unconnected-") or low.startswith("net-("):
        return False
    if expected_for_net(name):
        return True
    if tree is not None:
        if name in getattr(tree, "rails", {}):
            return True
        for s in getattr(tree, "sources", []):
            if s.output == name or s.input == name:
                return True
    return bool(_RAIL_RX.search(name)) and "unconnected" not in name.lower()


def _pad_count(board: dict, net: str) -> int:
    n = 0
    for c in board.get("components", []):
        for p in c.get("pads", []):
            if p.get("net") == net:
                n += 1
    return n


def _parts_on_net(board: dict, net: str) -> List[Tuple[dict, dict]]:
    out = []
    for c in board.get("components", []):
        for p in c.get("pads", []):
            if p.get("net") == net:
                out.append((c, p))
    return out


def _probe_order(refs: List[str]) -> List[str]:
    """Probe-worthy order: ICs and transistors first, then inductors,
    then passives (a shorted-rail suspect list led by the big parts)."""
    def rank(ref: str) -> Tuple[int, str]:
        r = ref.upper()
        head = re.sub(r"\d.*$", "", r) or "?"
        order = {"U": 0, "IC": 0, "PMIC": 0, "Q": 1, "M": 1,
                 "L": 2, "D": 3}.get(head, 4)
        return (order, r)
    return sorted(refs, key=rank)


def _high_draw_note(i_amps: float, expected_amps: Optional[float],
                    volts: Optional[float] = None,
                    what: str = "draw") -> List[str]:
    """v1.1.10: a HIGH DRAW is an observation, not a verdict. When the
    model itself predicts this load, a big current is the modeled circuit
    behaving as designed — never a short call (round-5 repro: the deck's
    healthy 4.7 Ω load was labeled 'hard short' by a generic >500 mA
    threshold that outranked the model's own evidence). Without a model
    reference the implied resistance decides the phrasing: near-zero
    impedance stays a short SUSPICION, resistor-scale draw is the deck's
    own load."""
    ma = abs(i_amps) * 1000.0
    if expected_amps is not None and expected_amps > 0:
        exp_ma = expected_amps * 1000.0
        if abs(ma - exp_ma) <= max(50.0, 0.35 * exp_ma):
            return [f"  → {ma:.0f} mA matches the model's expected load "
                    f"(≈{exp_ma:.0f} mA) — the modeled circuit behaving "
                    "as designed; NOT a short verdict."]
        if ma > exp_ma * 3 and ma > 500:
            return [f"  → {ma:.0f} mA far above the model's expected load "
                    f"(≈{exp_ma:.0f} mA): excess draw — a short is LIKELY "
                    "(split the rail to confirm)."]
        return [f"  → {ma:.0f} mA vs the model's expected ≈{exp_ma:.0f} mA "
                "— high draw; re-check the model's loads before calling "
                "it a short."]
    r_implied = (abs(volts) / abs(i_amps)) if (volts and i_amps) else None
    if r_implied is not None and r_implied >= 1.0:
        return [f"  → high {what} ({ma:.0f} mA) — OBSERVATION, not a "
                f"verdict: the implied load is ≈{r_implied:g} Ω, "
                "resistor-scale — this is the modeled circuit's own load, "
                "not a diagnosed short. (The 'high draw = hard short' rule "
                "of thumb applies to REAL boards, not to the model's own "
                "solution.)"]
    return [f"  → high {what} ({ma:.0f} mA) — OBSERVATION, not a verdict: "
            "a hard short is POSSIBLE (the implied load is near-zero); "
            "split the rail / compare R-to-GND against a known-good board "
            "to decide."]


def _rail_resistor_network_ohms(board: dict, net: str) -> Optional[float]:
    """v1.1.11/12: the deck's own two-terminal resistance between a rail
    and ground, computed by eliminating every intermediate node of the
    passive power-off network (star-mesh elimination). Series, parallel
    and mixed layouts all reduce correctly — the round-6 repro had TWO
    4.7 Ω branches in parallel and the rail total is 2.35 Ω; treating
    one branch's value as the rail reference let a half-broken rail pass
    as 'model-consistent'. Sources are removed (open), not shorted: a
    deck's voltage source models a regulator, not a physical short, so
    its series impedance must not join the load reference (dangling
    source feed resistors vanish during elimination).
    v1.1.12: INDUCTORS are merged as DC shorts — an ohmmeter sees the
    winding as ~0 Ω, so a load reached through an inductor IS part of
    the power-off rail resistance (round-7 repro: 100 Ω direct plus a
    1 Ω branch through an inductor solved to 0.99 Ω, but the
    resistors-only network claimed 100 Ω and overrode the valid passive
    reference). Returns None when ground is unreachable through the
    merged network or no resistance value is usable."""
    gnd_names = ("0", "gnd", "ground", "earth")
    parent: Dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    graph: Dict[str, Dict[str, float]] = {}

    def _res_ohms(raw: Any) -> Optional[float]:
        if isinstance(raw, (int, float)) and raw > 0:
            return float(raw)
        m = re.fullmatch(r"([\d.]+)\s*([kKmM])?", str(raw or "").strip())
        if not m:
            return None
        mult = {"k": 1e3, "K": 1e3, "m": 1e-3, "M": 1e6}.get(m.group(2) or "", 1.0)
        r = float(m.group(1)) * mult
        return r if r > 0 else None

    for c in board.get("components", []):
        kind = (c.get("kind") or "").lower()
        pads = c.get("pads") or []
        nets = [str(p.get("net") or "").strip() for p in pads]
        if len(nets) != 2 or not nets[0] or nets[0].lower() == nets[1].lower():
            continue
        a, bn = nets[0].lower(), nets[1].lower()
        if kind in ("inductor", "ind", "l"):
            union(a, bn)   # DC short: the ohmmeter sees the winding as ~0 Ω
        elif kind in ("resistor", "res"):
            r = _res_ohms(c.get("value"))
            if r is None:
                continue
            g = 1.0 / r
            ra, rb = find(a), find(bn)
            graph.setdefault(ra, {})
            graph.setdefault(rb, {})
            graph[ra][rb] = graph[ra].get(rb, 0.0) + g
            graph[rb][ra] = graph[rb].get(ra, 0.0) + g
    src = find(net.lower())
    gnd_keys = {find(n) for n in gnd_names if n in parent}
    gndn = next((n for n in graph if n in gnd_keys), None)
    if gndn is None or src not in graph or src == gndn:
        return None
    # eliminate every non-terminal node (exact for resistive networks)
    for k in [n for n in graph if n not in (src, gndn)]:
        nbrs = graph.pop(k, None)
        if not nbrs:
            continue
        gsum = sum(nbrs.values())
        if gsum <= 0:
            continue
        for a, ga in nbrs.items():
            for bnode, gb in nbrs.items():
                if a == bnode:
                    continue
                graph.setdefault(a, {})
                graph[a][bnode] = graph[a].get(bnode, 0.0) + ga * gb / gsum
        for a in nbrs:
            graph.get(a, {}).pop(k, None)
    g_total = graph.get(src, {}).get(gndn, 0.0)
    if g_total <= 0:
        return None
    return 1.0 / g_total


def _model_resistance_references(b: dict, net: str,
                                 inj: Optional[dict]) -> List[dict]:
    """v1.1.11: structured load-to-GND references the model itself
    provides, so a generic <5 Ω table can never outrank the model's own
    evidence (round-5 repro: the deck's healthy 4.7 Ω load, with the
    solved current matching the model, got a HARD_SHORT verdict).
    Candidates:
    - ``injection`` — the stored injection of THIS rail (R = |V| / |I|);
    - ``powertree`` — the power model's draw at nominal;
    - ``rail_total`` — the deck's own rail→GND resistor-network
      EQUIVALENT (series/parallel/mixed reduce correctly);
    - ``branch`` — a single rail→GND resistor's own value, kept ONLY
      when two or more branches exist and SEPARATE from the rail total:
      round 6 showed a branch value being accepted as the rail
      reference, which is exactly the signature of an open sibling
      branch, not of a healthy rail."""
    refs: List[dict] = []
    if inj is not None:
        v = inj.get("injected_v")
        i = inj.get("supply_current_ma")
        if v is not None and i is not None and abs(float(i)) > 0.05:
            refs.append({"r": abs(float(v)) / (abs(float(i)) / 1000.0),
                         "kind": "injection",
                         "detail": "the stored injection of this rail "
                                   "(R = |V| / |I|)"})
    tree = b.get("tree")
    if tree is not None:
        spec = expected_for_net(net)
        if spec and spec.get("nominal"):
            v_nom = float(spec["nominal"])
            a = _load_amps(b["board"], b["conn"], tree, net, v_nom)
            if a and a > 0:
                refs.append({"r": v_nom / a, "kind": "powertree",
                             "detail": "the power model's draw at nominal"})
    # the deck's own rail→GND resistors (direct netlist evidence)
    branches: List[Tuple[str, float]] = []
    for c, _p in _parts_on_net(b["board"], net):
        if (c.get("kind") or "").lower() not in ("resistor", "res"):
            continue
        nets = [str(p.get("net") or "") for p in (c.get("pads") or [])]
        if len(nets) == 2 and net in nets and any(
                n.lower() in ("0", "gnd", "ground", "earth") for n in nets):
            if isinstance(c.get("value"), (int, float)) and c["value"] > 0:
                branches.append((c.get("ref", "?"), float(c["value"])))
            else:
                m = re.fullmatch(r"([\d.]+)\s*([kK])?",
                                 str(c.get("value") or "").strip())
                if m:
                    branches.append((c.get("ref", "?"),
                                     float(m.group(1))
                                     * (1000.0 if m.group(2) else 1.0)))
    eq = _rail_resistor_network_ohms(b["board"], net)
    if eq is not None:
        detail = "the deck's own rail→GND load"
        if len(branches) >= 2:
            detail = ("the deck's own rail→GND network ("
                      + " ∥ ".join(f"{ref}={r:g} Ω" for ref, r in branches)
                      + " = parallel equivalent)")
        refs.append({"r": eq, "kind": "rail_total", "detail": detail})
    if len(branches) >= 2:
        for ref, r in branches:
            refs.append({"r": r, "kind": "branch",
                         "detail": f"{ref}'s own value — one branch, not "
                                   "the rail total"})
    return [c for c in refs if c["r"] > 0]


def _load_amps(board: dict, conn, tree, net: str,
               volts: Optional[float] = None) -> Optional[float]:
    """Estimated current draw on a rail at ``volts`` (resistive scaling)."""
    v_nom = None
    r = getattr(tree, "rails", {}).get(net) if tree else None
    if r and r.get("v"):
        v_nom = float(r["v"])
    spec = expected_for_net(net)
    if v_nom is None and spec:
        v_nom = float(spec["nominal"])
    if v_nom is None:
        v_nom = volts or 0
    watts = 0.0
    if tree is not None:
        try:
            from .dbspice.powertree import estimate_rail_loads
            for load in estimate_rail_loads(board, conn, tree):
                if load["rail"] == net:
                    watts += float(load.get("watts", 0.0))
        except Exception:
            pass
    if watts <= 0 or v_nom <= 0:
        return None
    r_eq = v_nom * v_nom / watts
    use_v = volts if volts else v_nom
    return use_v / r_eq


# ---------------------------------------------------------------------------
# Board parts / nets / rails
# ---------------------------------------------------------------------------

def where(case_id: int, ref: str) -> str:
    b = bundle(case_id)
    if not b:
        return ("No circuit attached. Use:  case boardview <path.pcbfix.json>\n"
                "                or:  case netlist <path.cir>")
    comp = _comp_by_ref(b["board"], ref)
    if not comp:
        # v1.1.12: a part living INSIDE a .subckt is a real designator the
        # assistant cannot address — say where it went instead of a bare
        # 'not on this board' (round-7 audit: X1's internal R2).
        opaque = b["board"].get("opaque") or []
        if opaque:
            names = ", ".join(f"{o.get('ref')} (.subckt {o.get('subckt')})"
                              for o in opaque[:4])
            return (f"'{ref}' is not addressable on this board. This deck "
                    f"has opaque .subckt blocks ({names}) that are solved "
                    "as a whole — their INTERNAL parts (like subckt-local "
                    "resistors) are not individual components here. "
                    "Attach a flattened deck to probe inside a subckt.")
        return (f"'{ref}' is not on this board. Try: net <name> or rail list, "
                "or check the designator (e.g. U3, Q1, D6, C22, R8, L2, J1).")
    state = comp.get("state") or {}
    state_s = ""
    if state:
        bits = []
        if state.get("burnt"):
            bits.append("burnt")
        if state.get("reversed"):
            bits.append("reversed")
        if not state.get("populated", True):
            bits.append("NOT populated")
        if state.get("cold"):
            bits.append(f"cold joints on pads {state['cold']}")
        state_s = f"  state: {', '.join(bits) or 'normal'}" if bits else ""
    L = [f"PART {comp.get('ref')} — kind: {comp.get('kind')} · "
         f"value: {comp.get('value') or comp.get('label') or '—'}"
         + (f" · LCSC {comp['lcsc']}" if comp.get("lcsc") else "")
         + (f" · {comp['footprint']}" if comp.get("footprint") else "")
         + state_s]
    pads = comp.get("pads", [])
    if pads:
        L.append("  pads → nets:")
        for p in pads:
            rail_mark = ""
            if _is_rail_name(p.get("net") or "", b["tree"]):
                rail_mark = "  (rail)"
            L.append(f"    pin {p.get('name')}: {p.get('net')}{rail_mark}")
    n = f" ({len(pads)} pins)" if pads else ""
    if len(pads) == 2:
        L.append(f"  topology: {pads[0].get('net') or '?'} ──[{comp.get('ref')}]── {pads[1].get('net') or '?'}")
    if b.get("source") == "netlist":
        L.append(f"  SPICE connectivity only — physical position unavailable{n}")
    else:
        at = comp.get("at") or (0, 0)
        if len(at) >= 2:
            L.append(f"  position: x={at[0]:.1f} y={at[1]:.1f}{n}")
    L.append("next:  net <name> · rail <name> · repair probe " + comp.get("ref", ""))
    return "\n".join(L)


def net(case_id: int, name: str) -> str:
    b = bundle(case_id)
    if not b:
        return ("No circuit attached. Use:  case boardview <path.pcbfix.json>\n"
                "                or:  case netlist <path.cir>")
    found, err = _resolve_net(b, name)
    if err:
        return err
    parts = _parts_on_net(b["board"], found)
    rail = _is_rail_name(found, b["tree"])
    L = [f"NET {found}" + ("  — power rail" if rail else "") +
         f" · {len(parts)} pads"]
    spec = expected_for_net(found)
    if rail and spec:
        L.append(f"  expected ≈ {spec['nominal']} {spec['unit']} "
                 f"(tol ±{int(spec['tol']*100)}%) — {spec.get('desc','')}")
    seen = set()
    for c, p in parts:
        ref = c.get("ref")
        if ref in seen:
            continue
        seen.add(ref)
        pinlist = [str(pp["name"]) for cc, pp in parts
                   if cc.get("ref") == ref]
        L.append(f"    {ref:<5} {c.get('kind','?'):<10} "
                 f"value={c.get('value') or '—'} pins={','.join(pinlist[:6])}")
    return "\n".join(L)


def rails_list(case_id: int) -> str:
    b = bundle(case_id)
    if not b:
        return ("No circuit attached. Use:  case boardview <path.pcbfix.json>\n"
                "                or:  case netlist <path.cir>")
    tree = b["tree"]
    rows: List[Tuple[str, str, str]] = []
    seen = set()
    for n in _net_set(b["board"]):
        if not _is_rail_name(n, tree) or n in seen:
            continue
        seen.add(n)
        spec = expected_for_net(n)
        v = (spec and f"{spec['nominal']} V") or (
            tree.rails.get(n, {}).get("v") if tree else None) or "?"
        src = ""
        if tree:
            for s in tree.sources:
                if s.output == n:
                    src = f"{s.kind} {s.ref}"
                    break
        rows.append((n, str(v), src))
    L = [f"POWER RAILS — {b['title']}  ({len(rows)} rails)", "═" * 56]
    for n, v, s in rows:
        L.append(f"  {n:<18} {v:<8} via {s or '—'}")
    L.append("\nnext: rail <name>  ·  rail inject <name> <volts>  ·  "
             "rail check <name> <value>")
    return "\n".join(L)


# ---------------------------------------------------------------------------
# Rail report / injection / checks (Req 7)
# ---------------------------------------------------------------------------

def rail_report(case_id: int, name: str) -> str:
    name = norm_sign(name)
    b = bundle(case_id)
    if not b:
        return ("No circuit attached. Use:  case boardview <path.pcbfix.json>\n"
                "                or:  case netlist <path.cir>")
    found, err = _resolve_net(b, name)
    if err:
        return err
    spec = expected_for_net(found)
    tree = b["tree"]
    src_lines = []
    if tree:
        for s in tree.sources:
            if s.output == found:
                en = f", enable={s.enable}" if s.enable else ""
                pg = f", pgood={s.pgood}" if s.pgood else ""
                src_lines.append(f"{s.kind} {s.ref} "
                                 f"({s.input} → {s.output}{en}{pg}, "
                                 f"confidence {s.confidence})")
    parts = _parts_on_net(b["board"], found)
    refs = sorted({c.get("ref", "?") for c, _p in parts})
    L = [f"RAIL REPORT — {found}", "═" * 56]
    if spec:
        lo, hi = sorted((spec["nominal"] * (1 - spec["tol"]),
                         spec["nominal"] * (1 + spec["tol"])))
        L.append(f"  expected : {spec['nominal']} {spec['unit']} "
                 f"(pass {lo:.2f}–{hi:.2f}) · class: {spec.get('class')}")
        L.append(f"  enable   : {spec.get('enable')} · pgood: {spec.get('pg')}")
        L.append(f"  desc     : {spec.get('desc')}")
    else:
        L.append("  expected : not in the built-in rail map — judge from the "
                 "converter's feedback divider or the PMIC datasheet.")
    L.append(f"  source   : " + ("; ".join(src_lines) if src_lines
                                    else "unknown (no converter found upstream)"))
    amps = _load_amps(b['board'], b['conn'], tree, found)
    if amps:
        L.append(f"  load est : ≈{amps * 1000:.0f} mA at nominal "
                 f"(decoupling proxy)")
    ordered = _probe_order(refs)
    L.append(f"  parts    : {len(refs)} → {', '.join(ordered[:14])}"
             + (" …" if len(refs) > 14 else ""))
    # recorded measurements for this case
    meas = database.query_all(
        "SELECT name, value, unit, point, taken_at FROM measurements "
        "WHERE session_id=? AND (name=? OR name=?) ORDER BY id DESC LIMIT 8",
        (case_id, found, f"R_GND_{found}"))
    if meas:
        from . import built_in_knowledge as BK
        L.append("  recorded readings:")
        for m in meas:
            if str(m["name"]).startswith("R_GND_"):
                cls = BK.classify_resistance(float(m["value"] or 0))
                verdict = cls["status"]
            elif str(m["name"]).startswith("DIODE_"):
                v = m["value"]
                if v is None:
                    verdict = "OL (open)"
                elif float(v) <= 0.05:
                    verdict = "SHORT"
                elif float(v) <= 0.9:
                    verdict = "normal junction"
                else:
                    verdict = "high drop"
            else:
                j = BK.judge(str(m["name"]), float(m["value"] or 0))
                verdict = j["status"]
            L.append(f"    {m['name']} = {m['value']}{m['unit'] or ''} "
                     f"→ {verdict}  ({m['taken_at'][:16]})")
    L.append("\ncommands: rail inject " + found + " <volts>  ·  rail check " +
             found + " <value[ohm]>  ·  measure " + found + " = <v>V")
    return "\n".join(L)


def _spice_inject(b: Dict[str, Any], net_name: str, volts: float,
                  series_ohms: float = 0.1) -> Dict[str, Any]:
    """TRUE SPICE injection, with explicit source-adding confirmation.

    Returns one of:
      {"status": "ok", "base": nodes, "inj": nodes,
       "injected": {...solver confirmation..., "stiff": [V-names]}
      {"status": "rejected", "reason": str}   — no source added, no claim
      {"status": "error"}                     — solver missing/no converge

    Rejections: the 0 V ground reference and nets with no solvable node.
    Net validation runs BEFORE the convergence gate — the netlist is
    built ahead of the numeric solve, so even a non-converged base solve
    still resolves nets; and if solve_board fails outright (returns None
    OR raises), a ground name is still caught via is_ground_name. Ground
    rejection therefore never depends on solver convergence or success.
    The ONLY path to status "ok" runs through BoardSolve.injected (the
    solver's own confirmation that V_BENCH_INJ/R_BENCH_INJ really joined
    the circuit) plus convergence of both solves. The board is solved in
    its CURRENT state (faults included). Never raises.
    """
    try:
        from .dbspice.solver import solve_board
        from .dbspice.powertree import is_ground_name
    except Exception:
        return {"status": "error"}
    board = copy.deepcopy(b["board"])
    # The base solve may fail outright — return None or RAISE. Capture
    # that outcome separately: the net validation below must run in
    # every case, so ground is always rejected by name even with no
    # netlist at all (a raise must not skip past the guards into the
    # analytic fallback).
    base = None
    try:
        base = solve_board(board, {"powerState": "S0"})
    except Exception:
        base = None
    try:
        nl = getattr(base, "netlist", None) if base is not None else None
        # --- net validation FIRST (independent of convergence) ---------
        # The ground net carries node "0" and is absent from net_node,
        # so match it by name via netlist.ground_net as well; with no
        # netlist at all (base solve raised or returned None), fall back
        # to the semantic ground-name check.
        node_of: Dict[str, str] = {}
        gnd_names: set = set()
        if nl is not None:
            for net, nd in nl.net_node.items():
                node_of.setdefault(b["conn"].net_names[net], nd)
            gnd = getattr(nl, "ground_net", None)
            if gnd is not None and gnd >= 0:
                gnd_names.add(str(b["conn"].net_names[gnd]).upper())
        node = node_of.get(net_name)
        if (node == "0" or str(net_name).upper() in gnd_names
                or (nl is None and is_ground_name(net_name))):
            return {"status": "rejected", "reason":
                    f"'{net_name}' is the 0 V ground reference. A supply "
                    "clipped onto it is just shorted to its own reference "
                    "— there is nothing to simulate. For ground integrity "
                    "use: rail check " + net_name + " <ohm>."}
        if nl is not None and node is None:
            return {"status": "rejected", "reason":
                    f"'{net_name}' has no solvable node in the model "
                    "(isolated copper with no reference to the solved "
                    "circuit) — no source can be attached."}
        # --- only now the convergence gate ------------------------------
        if base is None or not base.op.converged:
            return {"status": "error"}
        inj = solve_board(board, {"powerState": "S0",
                                  "inject": {"net": net_name,
                                             "volts": float(volts),
                                             "seriesOhms": series_ohms}})
        if not inj.op.converged or not inj.injected:
            return {"status": "error"}
        # nets already driven by a stiff source in the model: on these the
        # ΔV/R current is source-vs-source conflict, not board behavior —
        # must be labeled, not diagnosed as a short. Catch both ideal V
        # elements on the node AND battery/supply parts on the net (their
        # model is source + internal R, so the V element sits on an
        # internal node, not the rail).
        stiff = sorted({e.name for e in base.netlist.circuit.elements
                        if e.kind == "V" and node in e.n}
                       | {c.get("ref", "?") for c, _p in
                          _parts_on_net(board, net_name)
                          if c.get("kind") in ("battery", "supply")})
        return {"status": "ok", "base": dict(base.op.nodes),
                "inj": dict(inj.op.nodes), "injected": dict(inj.injected),
                "stiff": stiff}
    except Exception:
        return {"status": "error"}


def _model_hash(b: Dict[str, Any]) -> str:
    """Fingerprint of the exact circuit a case carries right now (the
    netlist text, or the serialized boardview). Stored with each rail
    injection so `rail check` can REFUSE to compare readings against a
    model the case no longer has (audit v1.1.3: after swapping the
    netlist, rail check still compared against the old model)."""
    import hashlib
    if b.get("source") == "netlist" and b.get("netlist_text"):
        data = b["netlist_text"].encode("utf-8", "replace")
    else:
        board = b["board"]
        core = {"components": board.get("components"),
                "vias": board.get("vias"),
                "traces": board.get("traces")}
        data = json.dumps(core, sort_keys=True,
                          default=str).encode("utf-8", "replace")
    return hashlib.sha1(data).hexdigest()[:16]


def _store_injection(case_id: int, net: str, volts: float,
                     rail_voltage: Optional[float],
                     current_ma: Optional[float], method: str,
                     stiff: str = "", model_hash: str = "") -> None:
    """Persist an injection outcome so a later `rail check` can compare the
    technician's REAL bench readings against THIS prediction (same net,
    same model — model_hash pins the exact circuit it was computed from),
    not just the generic rail spec."""
    try:
        database.execute(
            "INSERT INTO case_rail_injections(case_id, net, injected_v, "
            "rail_voltage, supply_current_ma, method, stiff_sources, "
            "created_at, model_hash) VALUES(?,?,?,?,?,?,?,?,?)",
            (case_id, net, float(volts),
             None if rail_voltage is None else float(rail_voltage),
             None if current_ma is None else float(current_ma),
             method, stiff, database.now_iso(), model_hash))
    except Exception:
        pass


def last_injection(case_id: int, net: str) -> Optional[Dict[str, Any]]:
    row = database.query_one(
        "SELECT * FROM case_rail_injections WHERE case_id=? AND net=? "
        "ORDER BY id DESC LIMIT 1", (case_id, net))
    return row


def _netlist_inject(text: str, net_name: str, volts: float,
                    series_ohms: float = 0.1) -> Dict[str, Any]:
    """TRUE bench injection on an attached SPICE deck: the source elements
    (V_BENCH_INJ + R_BENCH_INJ) are appended to the deck itself and both
    decks (base / injected) are solved by the netlist engine.

    Same outcome contract as _spice_inject:
      {"status": "ok", "base": nodes, "inj": nodes, "i_ma": float,
       "rail_v": float, "node": str}
      {"status": "rejected", "reason": str}  — ground / unknown node
      {"status": "error"}                    — solver did not converge
    """
    from .dbspice import netlist as NL
    from .dbspice import engine as ENG
    try:
        circ = NL.parse_spice(text)
        nodes = set()
        for e in circ.elements:
            nodes.update(n for n in (getattr(e, "n", None) or []) if n)
        target = net_name
        if target not in nodes:
            low = {n.lower(): n for n in nodes}
            target = low.get(net_name.lower())
            if target is None:
                return {"status": "rejected", "reason":
                        f"'{net_name}' is not a node in this deck"}
        if str(target) in ("0", "gnd", "GND"):
            return {"status": "rejected", "reason":
                    f"'{net_name}' is the 0 V ground reference. A supply "
                    "clipped onto it is shorted to its own reference — "
                    "there is nothing to simulate. For ground integrity "
                    f"use: rail check {net_name} <ohm>."}
        if "bench_inj_int" in {n.lower() for n in nodes} or any(
                e.name.lower() in ("v_bench_inj", "r_bench_inj") for e in circ.elements):
            return {"status": "rejected", "reason": "Injection identifiers already used in the deck."}
        own = [str(getattr(e, "name", "") or "")
               for e in circ.elements
               if str(getattr(e, "name", "") or "").upper().startswith("V")
               and target in (getattr(e, "n", None) or [])]
        base_op = ENG.Engine(circ).op()
        if base_op is None or not getattr(base_op, "converged", False):
            return {"status": "error"}
        inj_deck = (text.rstrip() + "\n"
                    + f"V_BENCH_INJ bench_inj_int 0 DC {volts:g}\n"
                    + f"R_BENCH_INJ bench_inj_int {target} {series_ohms:g}\n")
        # has_title stays True: line 1 of the original deck is its title.
        inj_circ = NL.parse_spice(inj_deck)
        inj_op = ENG.Engine(inj_circ).op()
        if inj_op is None or not getattr(inj_op, "converged", False):
            return {"status": "error"}
        # current through the bench source = (V - v_node) / R
        v_node = float(inj_op.nodes.get(target, 0.0))
        i = (volts - v_node) / series_ohms
        return {"status": "ok", "base": dict(base_op.nodes),
                "inj": dict(inj_op.nodes), "i_ma": i * 1000.0,
                "rail_v": v_node, "node": target, "stiff": own}
    except Exception:
        return {"status": "error"}


def _inject_netlist_report(case_id: int, b: Dict[str, Any], found: str,
                           volts: float, spec: Optional[Dict[str, Any]],
                           nominal: Optional[float], lo: Optional[float],
                           hi: Optional[float],
                           amps: Optional[float]) -> str:
    """rail inject on a SPICE-deck case: the bench source is appended to
    the deck itself, both decks are solved, and the outcome is STORED for
    `rail check` — the netlist path and the boardview path now report the
    same way on the same case."""
    sim = _netlist_inject(b["netlist_text"], found, volts)
    if sim.get("status") == "rejected":
        return (f"INJECTION NOT POSSIBLE — no bench injection on '{found}'\n"
                + "═" * 56 + "\n"
                + f"  reason      : {sim['reason']}\n"
                "  model state : no source was added to the deck — no "
                "simulation claim is made here.")
    L = [f"SPICE INJECTION — bench supply on '{found}' at {volts:g} V "
         "(true solve of the attached netlist)",
         "═" * 56,
         "  ⚠ on the real bench, current-limit the supply first and "
         "never inject above the rail's rating. These are MODEL "
         "results, not bench measurements."]
    if sim.get("status") != "ok":
        # honest analytic fallback for the deck
        L = [f"ANALYTICAL ESTIMATE — bench supply on '{found}' at {volts:g} V",
             "  (the netlist engine did not converge for this deck — the "
             "numbers below are estimates, not a circuit solution)",
             "═" * 56]
        if nominal:
            mark = ("OK — matches the rail spec" if lo <= volts <= hi else
                    "ABOVE spec" if volts > hi else "BELOW spec")
            L.append(f"  spec        : {nominal} V (pass {lo:.2f}–{hi:.2f}) "
                     f"→ injected: {mark}")
        if amps:
            L.append(f"  current est : ≈{amps * 1000:.0f} mA at {volts:g} V")
        _store_injection(case_id, found, volts, None,
                         (amps * 1000) if amps else None, "analytic")
        L.append("\nnext: rail check " + found + " <v>  ·  repair load case "
                 "to plant a fault and practice")
        return "\n".join(L)
    rail_v = float(sim["rail_v"])
    i_ma = float(sim["i_ma"])
    base, inj = sim["base"], sim["inj"]
    L.append(f"  rail voltage: '{found}' solves to {rail_v:+.3f} V under "
             f"injection (was {base.get(sim['node'], 0.0):+.3f} V)")
    stiff = sim.get("stiff") or []
    L.append(f"  supply current: {i_ma:.1f} mA (= ΔV / 0.1 Ω bench "
             "impedance)")
    if stiff:
        L.append(f"  ⚠ '{found}' is already fed by its own source in "
                 f"this deck ({', '.join(stiff[:3])}): a near-zero "
                 "BENCH current is source-vs-source sharing, not an "
                 "open path. Isolate the rail from its own supply "
                 "before judging the draw.")
    elif abs(i_ma) < 1.0:
        L.append("  → near-zero draw — this is an OBSERVATION, not a "
                 "diagnosis. Possible causes: a light/standby load, "
                 "a gated enable, or an open path downstream. Tell "
                 "them apart: probe the downstream nets / PGOOD "
                 "before calling it a break.")
    elif i_ma > 500:
        # v1.1.10: model-aware — a big bench current on the model's own
        # load is not a short verdict (round-5 HARD_SHORT false positive)
        L.extend(_high_draw_note(
            i_ma / 1000.0,
            _load_amps(b["board"], b["conn"], b["tree"], found, volts)
            or None, volts=volts, what="bench draw"))
    if nominal:
        ok = lo <= volts <= hi
        mark = "OK — matches the rail spec" if ok else (
            "ABOVE spec" if volts > hi else "BELOW spec")
        L.append(f"  spec        : {nominal} V ±{int(spec['tol']*100)}% "
                 f"(pass {lo:.2f}–{hi:.2f}) → injected: {mark}")
    moved = [(n, base.get(n, 0.0), v2) for n, v2 in inj.items()
             if n not in ("0", "bench_inj_int") and n != sim["node"]
             and abs(v2 - base.get(n, 0.0)) > 0.01]
    moved.sort(key=lambda x: -abs(x[2] - x[1]))
    if moved:
        L.append("  nets moved  :")
        for n, v1, v2 in moved[:10]:
            L.append(f"    {n[:22]:<22} {v1:+.3f} → {v2:+.3f} V")
    else:
        L.append("  nets moved  : none — injection stays on this node "
                 "alone (downstream path is open or gated).")
    # v1.1.12: store the source-conflict flag — an injection onto a rail
    # already fed by the deck's own source measured source-vs-source
    # circulation, and that current must never serve as a 'matches the
    # model' load reference in rail check (round-7 repro: a 1 V deck
    # injected at 2 V showed 10 A between sources and was called a
    # match).
    _store_injection(case_id, found, volts, rail_v, i_ma, "spice",
                     stiff=", ".join(stiff[:3]),
                     model_hash=_model_hash(b))
    L.append("\nnext: rail check " + found + f" <v>  ·  rail check "
             + found + " <a> 0.015 (real supply draw)  ·  repair load case")
    return "\n".join(L)


def inject(case_id: int, name: str, volts: float) -> str:
    """Req 7 — bench-supply injection onto a rail.

    Three honest outcomes:
    1. The solver converges AND confirms the source joined the circuit
       (BoardSolve.injected) → "SPICE INJECTION" with model results.
    2. The net is the ground reference or has no solvable node →
       "INJECTION NOT POSSIBLE", no source, no claim.
    3. The solver does not converge for this board → "ANALYTICAL
       ESTIMATE" with no simulation claim.
    """
    b = bundle(case_id)
    if not b:
        return ("No circuit attached. Use:  case boardview <path.pcbfix.json>\n"
                "                or:  case netlist <path.cir>")
    name = norm_sign(name)   # v1.1.8: Unicode minus on an injected rail name
    found, err = _resolve_net(b, name, strict=True)
    if err:
        return err
    spec = expected_for_net(found)
    nominal = spec["nominal"] if spec else None
    tree = b["tree"]
    amps = _load_amps(b['board'], b['conn'], tree, found, volts)
    lo = hi = None
    if nominal:
        tol = spec["tol"]
        lo, hi = sorted((nominal * (1 - tol), nominal * (1 + tol)))
    # --- SPICE-deck source: true netlist injection ----------------------------
    if b.get("source") == "netlist" and b.get("netlist_text"):
        return _inject_netlist_report(case_id, b, found, volts, spec,
                                      nominal, lo, hi, amps)
    # --- real injection first -------------------------------------------------
    sim = _spice_inject(b, found, volts)
    if sim.get("status") == "rejected":
        L = [f"INJECTION NOT POSSIBLE — no bench injection on '{found}'",
             "═" * 56,
             f"  reason      : {sim['reason']}",
             "  model state : no source was added to the circuit — no "
             "simulation claim is made here."]
        refs = _probe_order(sorted({c.get("ref", "?") for c, _p in
                                    _parts_on_net(b["board"], found)}))
        if refs:
            L.append(f"  probe points: {', '.join(refs[:12])}"
                     + (" …" if len(refs) > 12 else ""))
        L.append("\nnext: pick a rail to inject (rail list)  ·  rail check "
                 + found + " <ohm>")
        return "\n".join(L)
    if sim.get("status") == "ok":
        base, inj_nodes = sim["base"], sim["inj"]
        v_node = inj_nodes.get(found, 0.0)
        i_inj = (volts - v_node) / sim["injected"]["series_ohms"]
        stiff = sim.get("stiff") or []
        L = [f"SPICE INJECTION — bench supply on '{found}' at {volts:g} V "
             "(true solve of the board in its current fault state)",
             "═" * 56,
             "  ⚠ on the real bench, current-limit the supply first and "
             "never inject above the rail's rating. These are MODEL "
             "results, not bench measurements."]
        if nominal:
            ok = lo <= volts <= hi
            mark = "OK — matches the rail spec" if ok else (
                "ABOVE spec" if volts > hi else "BELOW spec")
            L.append(f"  spec        : {nominal} V ±{int(spec['tol']*100)}% "
                     f"(pass {lo:.2f}–{hi:.2f}) → injected: {mark}")
        else:
            L.append(f"  spec        : not in the rail map — compare with "
                     "the converter's feedback target.")
        L.append(f"  rail voltage: '{found}' solves to {v_node:+.3f} V "
                 f"under injection (was {base.get(found, 0.0):+.3f} V)")
        cur_note = f"(= ΔV / {sim['injected']['series_ohms']:g} Ω bench impedance)"
        if stiff:
            L.append(f"  supply current: {i_inj * 1000:.1f} mA {cur_note}")
            L.append(f"  ⚠ '{found}' is already driven by a stiff source in "
                     f"the model ({', '.join(stiff[:3])}): this current is "
                     "source-vs-source conflict, not board behavior. On "
                     "the real bench, isolate the rail from its own "
                     "supply before injecting.")
        else:
            L.append(f"  supply current: {i_inj * 1000:.1f} mA {cur_note}")
            if abs(i_inj) < 0.001:
                L.append("  → near-zero draw — an OBSERVATION, not a "
                         "diagnosis. Possible causes: a light/standby "
                         "load, a gated enable, or an open path "
                         "downstream. Tell them apart: probe downstream "
                         "nets / PGOOD before calling it a break.")
            elif abs(i_inj) > 0.5:
                L.extend(_high_draw_note(
                    i_inj,
                    _load_amps(b["board"], b["conn"], b["tree"], found,
                               volts) or None,
                    volts=volts, what="bench draw"))
        # nets that came alive / moved under injection
        moved = []
        for n, v2 in inj_nodes.items():
            v1 = base.get(n, 0.0)
            if n.startswith("NC_") or n.startswith("bench_"):
                continue
            if abs(v2 - v1) > 0.01 and n != found:
                moved.append((n, v1, v2))
        moved.sort(key=lambda x: -abs(x[2] - x[1]))
        if moved:
            L.append("  nets moved  :")
            for n, v1, v2 in moved[:10]:
                L.append(f"    {n[:22]:<22} {v1:+.3f} → {v2:+.3f} V")
        else:
            L.append("  nets moved  : none — injection stays on this net "
             "alone (downstream path is open or gated).")
        # parts on the net (where to probe)
        refs = _probe_order(sorted({c.get("ref", "?") for c, _p in
                                    _parts_on_net(b["board"], found)}))
        L.append(f"  probe points: {', '.join(refs[:12])}"
                 + (" …" if len(refs) > 12 else ""))
        _store_injection(case_id, found, volts, v_node, i_inj * 1000,
                         "spice", ", ".join(stiff[:3]),
                         model_hash=_model_hash(b))
        L.append("\nnext: measure " + found + f" = <v>V  ·  rail check "
                 f"{found} <v>  ·  repair load <same board> to plant a "
                 "fault and practice")
        return "\n".join(L)
    # --- honest analytic fallback ---------------------------------------------
    L = [f"ANALYTICAL ESTIMATE — bench supply on '{found}' at {volts:g} V",
         "  (no true SPICE injection: the numeric solver does not converge",
         "   for this board — the numbers below are power-tree estimates,",
         "   not a circuit solution)",
         "═" * 56,
         "  ⚠ current-limit the supply first (e.g. 100 mA) and never inject "
         "above the rail's rating."]
    if nominal:
        ok = lo <= volts <= hi
        mark = "OK — matches the rail spec" if ok else (
            "ABOVE spec" if volts > hi else "BELOW spec")
        L.append(f"  spec        : {nominal} V ±{int(spec['tol']*100)}% "
                 f"(pass {lo:.2f}–{hi:.2f}) → injected: {mark}")
    else:
        L.append(f"  spec        : not in the rail map — compare with the "
                 "converter's feedback target.")
    if amps:
        L.append(f"  current est : ≈{amps * 1000:.0f} mA draw at {volts:g} V "
                 "(decoupling-proxy estimate)")
        L.append("                if the supply trips its current limit: a "
                 "short is SUSPECTED, not proven — a big low-ohm load "
                 "trips a tight limit too. Split the rail to decide.")
    # downstream rails that this injection should enable
    if tree:
        downs = []
        for s in tree.sources:
            if s.input == found:
                downs.append(f"{s.output} ({s.kind} {s.ref}"
                             + (f", enable {s.enable}" if s.enable else "") + ")")
        if downs:
            L.append("  downstream  : " + "; ".join(downs))
            L.append("                with the rail alive, these outputs "
                     "should now rise — probe them next.")
    # power-off signature expectations
    L.append("  power-off   : diode/ohm to GND after discharging — healthy "
             "rail: not near 0 Ω; ≈0 Ω → short; OL both directions on the "
             "converter output → open path.")
    # signal guidance (Req 7 'signal' row)
    if tree:
        for s in tree.sources:
            if s.output == found and s.switch_node:
                L.append(f"  signal      : switch node '{s.switch_node}' "
                         f"({s.kind} {s.ref}) should show switching "
                         "activity — scope it: square-ish PWM at the "
                         "converter's clock, duty ≈ Vout/Vin (buck).")
    # parts on the net (where to probe)
    refs = _probe_order(sorted({c.get("ref", "?") for c, _p in
                                _parts_on_net(b["board"], found)}))
    L.append(f"  probe points: {', '.join(refs[:12])}"
             + (" …" if len(refs) > 12 else ""))
    _store_injection(case_id, found, volts, None,
                     (amps * 1000) if amps else None, "analytic",
                     model_hash=_model_hash(b))
    L.append("\nnext: measure " + found + f" = <v>V  ·  rail check {found} <v>"
             "  ·  repair load <same board> to plant a fault and practice")
    return "\n".join(L)


def check_signal(case_id: int, name: str, vpp: float, hz: float,
                 mode: str = "") -> str:
    """Compare bench Vpp/frequency to an explicit transient in the attached deck."""
    if not all(math.isfinite(v) and v >= 0 for v in (vpp, hz)):
        return "Vpp and frequency must be finite and nonnegative."
    b = bundle(case_id)
    if not b or not b.get("netlist_text"):
        return "Signal comparison needs an attached SPICE netlist with a .tran card."
    from .dbspice import engine, netlist
    from .dbspice.types import Element, WaveDC
    try:
        circuit = netlist.parse_spice(b["netlist_text"])
        nodes = {n.lower(): n for e in circuit.elements for n in e.n}
        target = nodes.get((mode or name).lower())
        if target is None:
            return f"Signal node {mode or name} not found in the SPICE model."
        if mode:
            rail = nodes.get(name.lower())
            inj = last_injection(case_id, rail) if rail else None
            if not inj or inj.get("model_hash") != _model_hash(b):
                return "Run rail inject on this attached netlist first."
            if "bench_inj_int" in nodes or any(e.name.lower() in ("v_bench_inj", "r_bench_inj") for e in circuit.elements):
                return "Injection identifiers are already used in the deck."
            circuit.elements.extend([
                Element("V", "V_BENCH_INJ", ["bench_inj_int", "0"], wave=WaveDC(inj["injected_v"])),
                Element("R", "R_BENCH_INJ", ["bench_inj_int", rail], value=0.1),
            ])
        tran = next((a for a in circuit.analyses if a.type == "tran"), None)
        if tran is None:
            return "No .tran card in the attached netlist; cannot compare waveforms."
        out = engine.Engine(circuit).run([tran])[0][1]
        data = out["signals"].get(f"v({target})")
        times = out["time"]
        if not out.get("converged") or not data or len(data) < 3:
            return "No converged waveform at this node; cannot compare."
    except Exception as exc:
        return f"Signal simulation failed: {exc}"
    low, high = min(data), max(data)
    mv = high - low
    mid = (high + low) / 2
    crossings = [a + (b - a) * (mid - x) / (y - x)
                 for a, b, x, y in zip(times, times[1:], data, data[1:])
                 if x < mid <= y]
    mhz = ((len(crossings) - 1) / (crossings[-1] - crossings[0])
           if len(crossings) > 1 and mv > 1e-6 else None)
    amplitude = "close" if abs(mv - vpp) <= max(0.02, mv * 0.15) else "differs"
    frequency = ("undetermined (need more cycles)" if mhz is None else
                 f"model ~{mhz:g} Hz — " + ("close" if abs(mhz - hz) <= mhz * 0.15 else "differs"))
    label = f"injection at {rail}" if mode else "base model, not injection"
    return (f"SIGNAL CHECK — {target} ({label})\n"
            f"  Vpp: model {mv:g} V vs bench {vpp:g} V — {amplitude}\n"
            f"  Frequency: bench {hz:g} Hz; {frequency}\n"
            "  Compare under identical power, load and stimulus conditions.")


def _passive_reference(b: Dict[str, Any], name: str, kind: str,
                       polarity: str, milliamps: Optional[float],
                       ) -> Tuple[str, Optional[float]]:
    """v1.1.12: solve the attached passive SPICE deck POWER-OFF and
    return (status, modeled reading) — Ω to ground for resistance,
    forward drop in V for diode. status: "ok", "no_deck", "needs_dir"
    (diode without direction/test current), "unsupported" (not a
    passive deck), "no_node", "unsolved". The VERDICT branches must
    judge against THIS number (round-7 audit: the diode branch printed
    the reference but judged on fixed silicon bands, so 0.2 V vs a
    modeled 0.715 V came out 'normal junction'; the reverse direction
    got an OK with no solved reference at all)."""
    if not b.get("netlist_text"):
        return "no_deck", None
    if kind == "diode" and (not polarity or milliamps is None):
        return "needs_dir", None
    from .dbspice import engine, netlist
    from .dbspice.types import Element, WaveDC
    try:
        deck = netlist.parse_spice(b["netlist_text"])
        allowed = {"R", "L", "C", "D"} if kind == "diode" else {"R", "L", "C"}
        if any(e.kind.upper() not in allowed for e in deck.elements):
            return "unsupported", None
        nodes = {n.lower(): n for e in deck.elements for n in e.n}
        node = nodes.get(name.lower())
        if node in (None, "0") or "0" not in nodes or \
                any(e.name.lower() == "i_eds_meter" for e in deck.elements):
            return "no_node", None
        current = (milliamps if kind == "diode" else 0.1) / 1000
        orientation = -1 if polarity == "ground-positive" else 1
        deck.elements.append(Element("I", "I_EDS_METER", ["0", node],
                                     wave=WaveDC(current * orientation)))
        op = engine.Engine(deck).op()
        v = op.nodes.get(node) if op.converged else None
        if v is None or not math.isfinite(v) or abs(v) > 10:
            return "unsolved", None
        return "ok", (orientation * v if kind == "diode"
                      else abs(v) / current)
    except Exception:
        return "unsolved", None


def _off_reference(b: Dict[str, Any], name: str, kind: str, value: float,
                   polarity: str, milliamps: Optional[float]) -> str:
    """Text line for the passive-deck reference printed by rail check —
    computed by ``_passive_reference`` so the printed number and the
    verdict number are the SAME solve."""
    status, pred = _passive_reference(b, name, kind, polarity, milliamps)
    if status == "no_deck":
        return "  model comparison unavailable: attach a characterized passive SPICE deck."
    if status == "needs_dir":
        return "  model comparison needs probe direction and meter test current (e.g. rail-positive 1mA)."
    if status == "unsupported":
        return "  model comparison skipped: this is not a supported passive power-off deck."
    if status == "no_node":
        return "  model comparison skipped: no valid modeled test point and ground."
    if status == "unsolved":
        return "  model comparison unavailable: open path, out of range, or solver failure."
    unit = "V drop" if kind == "diode" else "Ω"
    current = (milliamps if kind == "diode" else 0.1)
    delta = value - pred
    dtxt = (f"{delta:+.4g} {unit}" if math.isfinite(delta)
            else "open (OL) — no modeled conduction")
    return (f"  passive deck reference: {pred:.4g} {unit} at {current:g} mA; "
            f"bench − model: {dtxt}. Check meter range and the same "
            "power-off conditions.")


def _reduced_model_caveat(b: Dict[str, Any], net: str) -> List[str]:
    """v1.1.12: when the attached model is REDUCED (elements the parser
    left out at parse time) or the rail runs through an opaque .subckt
    block, no verdict can be a full-circuit claim — disclose it and mark
    the call provisional (round-7 audit: a deck with X1/.subckt solved
    fine, its internal R2 was invisible to `where`, and the reduced
    solve was still presented as the full file)."""
    out: List[str] = []
    board = b.get("board") or {}
    dropped = board.get("dropped") or []
    if dropped:
        refs = ", ".join(str(d.get("ref", "?")) for d in dropped[:8])
        out.append(f"  ⚠ REDUCED MODEL: {len(dropped)} element(s) were left "
                   f"out at parse ({refs}) — this is NOT a full-circuit "
                   "solve; treat the verdict above as provisional.")
    opaque = [o for o in (board.get("opaque") or [])
              if net in (o.get("nets") or [])]
    if opaque:
        names = ", ".join(f"{o.get('ref')} (.subckt {o.get('subckt')})"
                          for o in opaque[:3])
        out.append(f"  ⚠ OPAQUE BLOCK: {names} sits on this rail and is "
                   "solved as a whole — its INTERNAL parts are not "
                   "addressable by where/net; the verdict is provisional.")
    return out


def check_input(case_id: int, net: str, reading: str) -> str:
    from .conversation import normalize_text
    net = norm_sign(net)   # v1.1.8: '−5V' typed with a Unicode minus sign
    raw = normalize_text(reading).replace("−", "-")
    # v1.1.12: 'OL' (open) is a legitimate diode-mode reading — a real
    # meter shows it whenever nothing conducts (round-7 audit: OL was
    # rejected as unparseable input).
    mol = re.fullmatch(r"\s*ol\s*(diode|d)?\s*"
                       r"(?:(rail-positive|ground-positive))?\s*", raw, re.I)
    if mol:
        return check(case_id, net, math.inf, "diode",
                     polarity=(mol.group(2) or "").lower())
    m = re.fullmatch(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*"
                     r"(ohms?|اوم|اهم|Ω|r|volts?|v|diode|d|amps?|a|ma)?"
                     r"(?:\s+(rail-positive|ground-positive))?"
                     r"(?:\s+(\d+(?:\.\d+)?|\.\d+)\s*mA)?",
                     raw, re.I)
    if not m:
        return ("Usage: rail check <net> <value|ol> [v|ohm|diode|a|ma] "
                "[rail-positive|ground-positive] [test-current-mA]\nCurrent convention: + into board; − into supply.")
    number, mode, polarity, test_current = m.groups()
    value = float(number)
    mode = (mode or "v").lower()
    if mode in ("ohm", "ohms", "ω", "r", "اهم", "اوم"):
        kind = "resistance"
    elif mode in ("diode", "d"):
        kind = "diode"
    elif mode in ("amp", "amps", "a", "ma"):
        kind = "current"
        if mode == "ma":
            value /= 1000
    else:
        kind = "voltage"
    if polarity and kind not in ("diode", "resistance"):
        return "Probe polarity applies only to diode and resistance modes."
    milliamps = float(test_current) if test_current is not None else None
    if milliamps is not None and (kind != "diode" or not 0 < milliamps <= 20):
        return "Meter test current is only for diode mode; enter 0 < mA ≤ 20."
    return check(case_id, net, value, kind, polarity=(polarity or "").lower(), milliamps=milliamps)


def check(case_id: int, name: str, value: float,
          kind: str = "voltage", *, polarity: str = "", milliamps: Optional[float] = None) -> str:
    """Compare an entered reading (V / Ω / diode drop / current) against the
    rail spec — and, when an injection was run on this case, against THAT
    injection's own model output (rail voltage, supply current).

    kinds:
      voltage    — live V reading (power-on)
      resistance — Ω to ground (power-off)
      diode      — diode-mode forward drop in VOLTS (power-off)
      current    — real supply current in A (power-on, under injection)
    """
    name = norm_sign(name)   # v1.1.8: Unicode minus in a typed rail name
    if kind not in ("voltage", "resistance", "diode", "current"):
        return "Invalid measurement mode."
    # v1.1.12: +inf is the OL (open) diode reading — every other
    # non-finite value stays invalid; negative readings stay invalid for
    # the power-off modes.
    if not (math.isfinite(value) or (kind == "diode" and value > 0)) or \
            (kind in ("resistance", "diode") and value < 0):
        return "Invalid measurement value for this mode."
    b = bundle(case_id)
    if not b:
        return ("No circuit attached. Use:  case boardview <path.pcbfix.json>\n"
                "                or:  case netlist <path.cir>")
    found, err = _resolve_net(b, name, strict=True)
    if err:
        return err
    from . import built_in_knowledge as BK
    unit_label = {"voltage": "V", "resistance": "Ω", "diode": "V (diode)",
                  "current": "A"}[kind]
    # v1.1.12: OL is a reading in its own right, not a number to format.
    disp = ("OL" if (kind == "diode" and math.isinf(value))
            else f"{value:g} {unit_label}")
    L = [f"RAIL CHECK — {found} · reading {disp}"
         + ("  [power-off]" if kind in ("resistance", "diode") else ""),
         "═" * 56]
    # v1.1.15 (round-10): the result names its SOURCE attachment.
    L.append(f"  source: {b['source']} attachment"
             + (" (boardview)" if b["source"] == "boardview"
                else " (SPICE netlist)"))
    if b.get("both_note"):
        L.append("  " + b["both_note"])
    if kind in ("resistance", "diode"):
        if polarity:
            L.append(f"  probe direction: {polarity} (red probe positive)")
        L.append(_off_reference(b, found, kind, value, polarity, milliamps))
    inj = last_injection(case_id, found)
    inj_stale = False
    if inj is not None:
        old_hash = str(inj["model_hash"]) if "model_hash" in inj.keys() \
            else ""
        if old_hash and old_hash != _model_hash(b):
            inj = None
            inj_stale = True
    if kind == "voltage":
        spec = expected_for_net(found)
        if spec:
            lo, hi = sorted((spec["nominal"] * (1 - spec["tol"]),
                             spec["nominal"] * (1 + spec["tol"])))
            if lo <= value <= hi:
                status, detail = "OK", f"within {spec['nominal']} V ±" \
                                        f"{int(spec['tol']*100)}%"
            elif (value > hi) if float(spec["nominal"]) < 0 else (value < lo):
                # v1.1.8: direction follows the SIGN — on a -5V rail a
                # MORE-negative reading (-7V) is over-voltage (HIGH),
                # not "sagging"; -4V is the sagging/low one.
                status, detail = "LOW", "rail sagging or barely enabled"
            else:
                status, detail = "HIGH", "above spec — check the feedback " \
                                         "divider / regulator"
            L.append(f"  spec {spec['nominal']} V ({lo:.2f}–{hi:.2f}) → "
                     f"{status}: {detail}")
            if status in ("LOW", "HIGH"):
                L.append("  → walk upstream: check the converter's enable "
                         "and the previous PGOOD before touching parts.")
        else:
            j = BK.judge(found, value)
            L.append(f"  no built-in spec for this net — reading judged "
                     f"{j['status'].upper()}: {j['verdict']}")
        if inj_stale:
            L.append("  vs inject  : SKIPPED — the attached circuit changed "
                     "since that injection (netlist swapped / boardview "
                     "re-attached). Re-run  rail inject " + found
                     + " <volts>  before comparing.")
        # Compare with THIS case's own injection when there was one (the
        # model's rail voltage under the injected supply).
        elif inj and inj.get("rail_voltage") is not None:
            mv = float(inj["rail_voltage"])
            dev = value - mv
            if abs(dev) <= max(0.15, 0.05 * abs(mv)):
                L.append(f"  vs inject  : model {mv:+.3f} V at "
                         f"{inj['injected_v']:g} V in → matches "
                         f"(Δ {dev:+.3f} V)")
            else:
                L.append(f"  vs inject  : model {mv:+.3f} V but board reads "
                         f"{value:+.3f} V (Δ {dev:+.3f} V) — the real board "
                         "does not behave like the model: suspect a fault "
                         "the model does not have (load fault, corroded via)")
    elif kind == "resistance":  # power-off!
        # v1.1.10/11: compare against the MODEL's own load reference FIRST
        # — the generic <5 Ω table must not outrank the solved/estimated
        # model (round-5 repro). v1.1.11: the RAIL TOTAL is the reference;
        # a single branch's value is NOT (round-6 repro). v1.1.12:
        # DIRECTION dominates — a reading ABOVE the reference is never a
        # short verdict (round-7 repro: 3.3 Ω against a 2.35 Ω reference
        # — and 4 Ω against 0.5 Ω — were labeled CRITICAL/HARD_SHORT by
        # the generic absolute table even though they were ABOVE the
        # model; a short pulls R DOWN).
        cls = BK.classify_resistance(value)

        def _near(r: float) -> bool:
            return abs(value - r) <= max(0.05, 0.25 * abs(r))

        def _generic_short() -> None:
            L.append(f"  R-to-GND {value:g} Ω → {cls['severity']} — "
                     f"{cls['status']}")
            if info_t is not None:
                L.append(f"  model       : load reference ≈{info_t['r']:g} "
                         f"Ω — your reading is "
                         f"{'above' if value > info_t['r'] else 'below'} it.")
            if cls["severity"] in ("CRITICAL", "HIGH"):
                refs = sorted({c.get("ref", "?") for c, _p in
                               _parts_on_net(b["board"], found)})
                L.append(f"  short likely ON THIS RAIL ({len(refs)} pads): "
                         "split the rail / freeze-spray to find the culprit: "
                         + ", ".join(_probe_order(refs)[:10]))

        cand = _model_resistance_references(b, found, inj)
        totals = [c for c in cand if c["kind"] != "branch"]
        brs = [c for c in cand if c["kind"] == "branch"]
        rail_t = next((c for c in totals if c["kind"] == "rail_total"), None)
        info_t = min(totals, key=lambda c: abs(value - c["r"])) \
            if totals else None
        # v1.1.11: when the deck's own network can be solved, it IS the
        # rail reference — the injection-derived R reflects only the
        # bench's SHARE of the load (a deck that feeds its own rail
        # splits the current between sources, so |V|/|I_bench| ≈ the
        # branch value for two equal branches), and must not mask the
        # network total (round-6 repro).
        best_t = rail_t if rail_t is not None else info_t
        if best_t is not None and _near(best_t["r"]):
            L.append(f"  R-to-GND {value:g} Ω → matches the rail's modeled "
                     f"load reference (≈{best_t['r']:g} Ω — "
                     f"{best_t['detail']}) — consistent with the modeled "
                     "circuit; the generic short verdict does NOT apply "
                     "when the model itself predicts this load (check "
                     "what the model's load actually is).")
            L.append(f"  (generic bench table would call this "
                     f"{cls['status']} — it does not apply here)")
            # v1.1.12: V/I and power-tree references are RUNNING-model
            # numbers, not a power-off R-to-GND — say so (round-7 audit:
            # they must not silently stand in for the ohmmeter reading).
            if best_t["kind"] in ("injection", "powertree"):
                L.append("  (note: this reference is the RUNNING model's "
                         "V/I, not a power-off R-to-GND — diodes and IC "
                         "inputs legitimately read differently power-off)")
        elif brs and best_t is not None and \
                _near(min(brs, key=lambda c: abs(value - c["r"]))["r"]):
            best_b = min(brs, key=lambda c: abs(value - c["r"]))
            rt = rail_t or best_t
            L.append(f"  R-to-GND {value:g} Ω → matches "
                     f"{best_b['detail']} ({best_b['r']:g} Ω), but the "
                     f"rail's modeled load is ≈{rt['r']:g} Ω "
                     f"({rt['detail']}).")
            L.append("  ⚠ a single branch is NOT the rail's total "
                     "reference: a reading equal to one branch while "
                     "the model expects the parallel combination is "
                     "consistent with (but NOT proof of) an OPEN SIBLING "
                     "BRANCH (unsoldered / dead / disabled) — a "
                     "HYPOTHESIS to test, not a diagnosis; this is a "
                     "DISCREPANCY against the model, not a clean pass "
                     "and not a short verdict.")
            L.append("  next: probe the other branch(es) power-off; "
                     "if they read open or far too high, the open branch "
                     "is your fault. Treat this rail as unproven.")
            L.append(f"  (generic bench table would call this "
                     f"{cls['status']}; it does not apply while the "
                     "reading is unexplained by the model)")
        else:
            dir_ref = rail_t or info_t
            if dir_ref is not None and value > dir_ref["r"]:
                L.append(f"  R-to-GND {value:g} Ω → ABOVE the modeled load "
                         f"reference (≈{dir_ref['r']:g} Ω — "
                         f"{dir_ref['detail']}) — NOT a short: a short "
                         "pulls R DOWN and yours is HIGHER. Suspect an "
                         "open or degraded branch, a partly shut load, a "
                         "wrong rail/test point, or probe contact; "
                         "compare power-off against a known-good board.")
                L.append(f"  (generic bench table would call this "
                         f"{cls['status']} — the direction vs the model "
                         "overrides it)")
            else:
                _generic_short()
        L.append("  (note: a diode-mode drop is a DIFFERENT reading — "
                 "enter it with: rail check " + found + " 0.42 diode)")
    elif kind == "diode":
        # v1.1.12: the MODEL's passive reference decides when one exists;
        # fixed silicon bands are a bench rule of thumb, never a verdict
        # (round-7 repro: 0.2 V against a modeled 0.715 V came out
        # 'normal junction'; a reverse reading got OK with NO solved
        # reference; OL was unparseable input).
        pred_status, pred = _passive_reference(b, found, "diode",
                                               polarity, milliamps)
        if math.isinf(value):
            L.append("  diode reading: OL (open — nothing conducts this way)")
            if pred is not None:
                L.append(f"  → OL vs the model's {pred:.3g} V: the modeled "
                         "junction is NOT there — broken trace, wrong test "
                         "point, or the diode itself opened. INVESTIGATE.")
            else:
                L.append("  → no modeled reference; OL alone is not a "
                         "verdict — check the other direction (a healthy "
                         "rail is asymmetric).")
        elif pred is not None:
            tol = max(0.15, 0.25 * abs(pred))
            if value <= 0.05:
                L.append(f"  diode drop {value:g} V → ~0 V = short to ground "
                         "(no junction) — CRITICAL")
            elif abs(value - pred) <= tol:
                L.append(f"  diode drop {value:g} V → matches the model's "
                         f"diode reference ({pred:.3g} V) — OK for THIS "
                         "circuit")
            else:
                L.append(f"  diode drop {value:g} V → DEVIATION from the "
                         f"model ({pred:.3g} V) — NOT 'normal': a much "
                         "lower drop suggests a shorted junction or a "
                         "different path conducting; a higher one an open "
                         "junction or wrong test point. Verify probe "
                         "orientation and test current first.")
        elif polarity == "ground-positive":
            if value <= 0.05:
                L.append(f"  diode drop {value:g} V → ~0 V = short to ground "
                         "(no junction) — CRITICAL")
            else:
                L.append(f"  diode drop {value:g} V in REVERSE, with no "
                         "modeled reverse reference — INDETERMINATE (do "
                         "not read this as OK): verify probe orientation, "
                         "then check the forward direction.")
        else:
            if value <= 0.05:
                L.append(f"  diode drop {value:g} V → ~0 V = short to ground "
                         "(no junction) — CRITICAL")
            elif value <= 0.9:
                L.append(f"  diode drop {value:g} V → inside the silicon "
                         "band (≈0.4–0.7 V) — RULE OF THUMB ONLY: no model "
                         "reference was solved (attach a passive deck and "
                         "give direction + test current for a real verdict)")
            elif value <= 1.5:
                L.append(f"  diode drop {value:g} V → high; a high-side "
                         "junction or early open — suspicious")
            else:
                L.append(f"  diode drop {value:g} V → near-open for a rail "
                         "(healthy rails clamp below ~0.9 V)")
        L.append("  check BOTH probe directions: a healthy rail is "
                 "asymmetric (diode one way, higher/OL the other);")
        L.append("  ~0 V BOTH ways = hard short · OL both ways = open path")
    elif kind == "current":
        amps_entered = value
        if inj_stale:
            L.append("  vs inject  : SKIPPED — the attached circuit changed "
                     "since that injection (netlist swapped / boardview "
                     "re-attached). Re-run  rail inject " + found
                     + " <volts>  first.")
        # v1.1.12: an injection taken while the rail was ALREADY fed by
        # its own deck source stored source-vs-source circulation
        # current, not load draw — that reference is SKIPPED for
        # comparison and flagged, never used for a 'matches the model'
        # call (round-7 repro: 10 A between sources read as a match).
        # Near-zero currents stay with the normal chain: a tiny shared
        # current carries no circulation verdict either way, and the
        # honest 'near-zero is not an open-path verdict' guidance must
        # survive (v1.1.4 lock).
        stiff_src = ((inj.get("stiff_sources") or "").strip()
                     if inj is not None else "")
        if inj is not None and stiff_src and \
                inj.get("supply_current_ma") is not None and \
                abs(float(inj["supply_current_ma"])) >= 0.5:
            L.append(f"  vs inject  : SKIPPED as a load reference — the "
                     f"stored {float(inj['supply_current_ma']):g} mA is "
                     f"bench-vs-deck-source circulation ({stiff_src}); it "
                     "measures source conflict, not load draw. Isolate "
                     "the rail from its own supply and re-run  rail "
                     f"inject {found} <volts>  before comparing.")
        elif inj is not None and inj.get("supply_current_ma") is not None:
            model_ma = float(inj["supply_current_ma"])
            real_ma = amps_entered * 1000
            # v1.1.9: the SIGN of a rail current is a convention. On a
            # NEGATIVE rail (or with a series meter placed the other way)
            # a negative reading is the normal delivery direction — NOT
            # back-feed; the round-4 audit showed a plain resistive load
            # on -5V being called "back into the supply". Only a magnitude
            # mismatch diagnoses; the back-feed wording stays for
            # POSITIVE rails only.
            inj_v = inj.get("injected_v")
            if inj_v is not None:
                neg_rail = float(inj_v) < 0
            else:
                sp = expected_for_net(found) or {}
                neg_rail = float(sp.get("nominal") or 0) < 0
            if model_ma < 0 and not neg_rail:
                L.append(f"  model      : {model_ma:g} mA flows back INTO the virtual supply.")
            elif model_ma < 0:
                L.append(f"  model      : {model_ma:g} mA on a NEGATIVE rail — "
                         "the sign follows the source polarity (normal "
                         "delivery direction); the magnitude is the draw, "
                         "not back-feed.")
            if real_ma * model_ma < 0 and not neg_rail:
                L.append(f"  current direction mismatch: real {real_ma:+g} mA vs "
                         f"model {model_ma:+g} mA (positive = supply → board; "
                         "a series meter placed the other way also flips the "
                         "sign). Verify polarity and that the board has no "
                         "other power source.")
            elif real_ma * model_ma < 0:
                d = abs(abs(real_ma) - abs(model_ma))
                if d <= max(0.5, 0.25 * abs(model_ma)):
                    L.append(f"  vs inject  : |{abs(real_ma):.1f} mA| matches the "
                             f"model's |{abs(model_ma):.1f} mA| — the signs "
                             "differ, which on this negative rail only "
                             "reflects meter orientation / source "
                             "convention, not a fault.")
                else:
                    L.append(f"  vs inject  : |{abs(real_ma):.1f} mA| vs model "
                             f"|{abs(model_ma):.1f} mA| → magnitude mismatch; "
                             "the sign difference alone is meter orientation "
                             "on this rail, not a diagnosis.")
            elif inj.get("method") == "analytic":
                L.append(f"  vs inject  : {model_ma:g} mA is an estimate, "
                         "not a solved reference; no match verdict.")
            elif abs(real_ma) < 0.5 and abs(model_ma) < 0.5:
                L.append(f"  supply current {real_ma:.1f} mA — matches the "
                         f"model ({model_ma:.1f} mA): near-zero draw. That "
                         "alone is NOT an open-path verdict: a light/"
                         "standby load or a gated enable reads the same. "
                         "Probe downstream nets / PGOOD to decide.")
            elif abs(real_ma - model_ma) <= max(0.5, 0.25 * abs(model_ma)):
                L.append(f"  supply current {real_ma:.0f} mA vs model "
                         f"{model_ma:.0f} mA → matches the injection model")
            elif model_ma >= 0 and real_ma > model_ma * 3 and real_ma > 100:
                L.append(f"  supply current {real_ma:.0f} mA vs model "
                         f"{model_ma:.0f} mA → far above the model: "
                         "excess draw on this rail (short / damaged load)")
                refs = sorted({c.get("ref", "?") for c, _p in
                               _parts_on_net(b["board"], found)})
                L.append(f"  suspects ({len(refs)} pads): "
                         + ", ".join(_probe_order(refs)[:10]))
            elif real_ma < 0 and not neg_rail:
                L.append(f"  supply current {real_ma:.0f} mA — NEGATIVE: the "
                         "real rail is backfeeding the bench supply; compare the signed magnitudes.")
            else:
                L.append(f"  supply current {real_ma:.0f} mA vs model "
                         f"{model_ma:.0f} mA → somewhat off; re-check the "
                         "model's assumptions (loads, enable states)")
        else:
            L.append("  no stored injection for this rail — run "
                     f"'rail inject {found} <volts>' first, then compare "
                     "the real supply readout here")
    # v1.1.12: a REDUCED model (elements left out at parse) or an opaque
    # .subckt on this rail makes every verdict above provisional — say
    # so instead of presenting a partial solve as the full circuit.
    if kind in ("resistance", "diode", "current"):
        L.extend(_reduced_model_caveat(b, found))
    tree = b["tree"]
    amps = _load_amps(b['board'], b['conn'], tree, found)
    if kind == "voltage" and amps:
        L.append(f"  expected draw ≈{amps*1000:.0f} mA at nominal — "
                 "compare with your bench supply's readout.")
    return "\n".join(L)


# ---------------------------------------------------------------------------
# Chat hook (Req 3) — board-aware commands inside the conversation
# ---------------------------------------------------------------------------

_CMD_RX = [
    # v1.1.10: refs like 'Rload' / 'Cfilter' (no trailing digits) are valid
    # netlist element names — the old [A-Za-z]+\d+ pattern made
    # 'where Rload' fall through the chat hook and get STORED AS A
    # SYMPTOM even though the part existed in the netlist.
    (re.compile(r"^(?:where|part|کجا|قطعه)\s+([A-Za-z][A-Za-z0-9_-]*)\s*$",
                re.I), "where"),
    (re.compile(r"^(?:net|شبکه)\s+(.+?)\s*$", re.I), "net"),
    (re.compile(r"^(?:rail list|ریل ها|ریل‌ها)\s*$", re.I), "rail_list"),
    (re.compile(r"^(?:rail inject|تزریق)\s+(\S+)\s+([\d.]+)\s*v?\s*$", re.I), "inject"),
    # rail check <net> <value> [mode] — the mode word decides HOW the
    # reading is interpreted (a bare number stays a live voltage):
    #   v|volt  → live voltage · ohm|Ω|r → resistance (power-off)
    #   diode|d → diode-mode forward drop in VOLTS (power-off)
    #   a|ma    → real supply current under injection
    (re.compile(r"^(?:rail check|چک ریل)\s+(\S+)\s+(.+?)\s*$", re.I), "check"),
    (re.compile(r"^(?:rail|ریل)\s+(\S+?)\s*$", re.I), "rail"),
]


def chat_hook(case_id: int, text: str) -> Optional[str]:
    """Handle board-aware chat commands. Returns None to fall through to
    the normal measurement/symptom parsing."""
    if active_row(case_id) is None and active_netlist_row(case_id) is None:
        return None
    t = text.strip()
    for rx, kind in _CMD_RX:
        m = rx.match(t)
        if not m:
            continue
        try:
            if kind == "where":
                return where(case_id, m.group(1))
            if kind == "net":
                return net(case_id, m.group(1))
            if kind == "rail_list":
                return rails_list(case_id)
            if kind == "inject":
                return inject(case_id, m.group(1), float(m.group(2)))
            if kind == "check":
                return check_input(case_id, m.group(1), m.group(2))
            if kind == "rail":
                return rail_report(case_id, m.group(1))
        except Exception as e:
            return f"board command failed: {e}"
    return None


def enrich(case_id: int, rail_name: str) -> Optional[str]:
    """One extra chat line: where this rail comes from on THIS board.

    Ambiguity-safe (v1.1.4): a unique match is used as before; an
    ambiguous name (the canon tier is loose — 'IO3' also canonicalizes
    to '3v') only resolves when exactly ONE candidate is a power-tree
    source output — the thing this line talks about. Otherwise the line
    stays silent rather than decorate a wrong net."""
    b = bundle(case_id)
    if not b:
        return None
    cands = _fuzzy_net_candidates(b["board"], rail_name)
    found = cands[0] if len(cands) == 1 else None
    if found is None and len(cands) > 1 and b.get("tree"):
        outs = {s.output for s in b["tree"].sources}
        hits = [c for c in cands if c in outs]
        if len(hits) == 1:
            found = hits[0]
    if not found:
        return None
    fa = bool(re.search(r"[\u0600-\u06FF]", rail_name))
    tree = b["tree"]
    if tree:
        for s in tree.sources:
            if s.output == found:
                en = f", enable: {s.enable}" if s.enable else ""
                if fa:
                    return (f"روی این برد: {found} از {s.kind} {s.ref} می‌آید "
                            f"({s.input} → {s.output}){en} — "
                            f"برای گزارش کامل بنویس: rail {found}")
                return (f"On this board: {found} comes from {s.kind} {s.ref} "
                        f"({s.input} → {s.output}){en} — "
                        f"type 'rail {found}' for the full report.")
    parts = _parts_on_net(b["board"], found)
    refs = sorted({c.get("ref", "?") for c, _p in parts})[:8]
    if fa:
        return (f"روی این برد شبکه‌ی {found} به این قطعه‌ها می‌رسد: "
                f"{', '.join(refs)}")
    return f"On this board, net '{found}' touches: {', '.join(refs)}"

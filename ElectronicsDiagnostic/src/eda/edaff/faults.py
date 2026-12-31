"""The fault catalog, injection, and the dealing rules.

Port of ffcore's faults()/inject()/evaluate(): every fault a circuit can
have, applied to a copy of the model, and judged — a fault is offered
only when the simulation runs, some reading moves by more than 0.1 V
somewhere (rawDifference), and the user would notice something (an LED,
a probe, a failed expectation).
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Set

from .en import parse, fmt, spice
from .net import Element, Netlist
from .model import Model, Unit, Extra, label_of, model, build_netlist
from .sim import SimError, dc_op, transient
from . import library as L
from .library import TYPES, pins_of, pin_nets, split_pin, value_text

# ---------------- the catalog ----------------

KINDS = {
    "open": ("Open circuit", 1),
    "short": ("Short circuit", 1),
    "high": ("Wrong value — too high", 2),
    "low": ("Wrong value — too low", 2),
    "leaky": ("Leaky", 3),
    "dry": ("Dried out (low capacitance, high ESR)", 3),
    "reversed": ("Fitted backwards", 1),
    "openB": ("Open junction (base)", 2),
    "shortCE": ("Collector–emitter short", 2),
    "openG": ("Open gate", 2),
    "shortDS": ("Drain–source short", 2),
    "deadOut": ("Dead output", 2),
    "deadReg": ("Dead regulator (no output)", 1),
    "wiper": ("Wiper not touching the track", 3),
    "dead": ("Supply dead (0 V)", 1),
    "flat": ("Battery flat", 1),
    "nosignal": ("No input signal", 1),
    "stuck": ("Contacts welded shut", 2),
    "bridge": ("Solder bridge between pads", 3),
    "touch": ("Leads touching", 3),
    "track": ("Broken track", 2),
    "jumper": ("Missing jumper wire", 2),
}

PART_KINDS = {
    "R": ["open", "short", "high", "low"],
    "C": ["open", "short", "leaky"],
    "CP": ["open", "short", "leaky", "dry", "reversed"],
    "D": ["open", "short", "reversed"],
    "ZD": ["open", "short", "reversed"],
    "LED": ["open", "reversed"],
    "NPN": ["openB", "shortCE"], "PNP": ["openB", "shortCE"],
    "NMOS": ["openG", "shortDS"], "PMOS": ["openG", "shortDS"],
    "NE555": ["deadOut"], "OPAMP2": ["deadOut"], "LM386": ["deadOut"],
    "REG78": ["deadReg"], "LM317": ["deadReg"], "POT": ["wiper"],
    "CONN": ["dead", "flat", "nosignal"],
    "L": ["open", "short"], "LDR": ["open", "short"],
    "NTC": ["open", "short"], "PUSH": ["open", "short"],
    "OPTO": ["open", "shortCE"], "RELAY": ["open", "stuck"],
}
BOARD_KINDS = {"pcb": ["bridge", "track"],
               "breadboard": ["touch", "jumper"]}
BOARD = "@board"

LOW_OHM = {"short", "leaky", "reversed", "shortCE", "shortDS", "bridge",
           "touch", "stuck"}
R_SUPPLY, R_SIGNAL = 0.5, 50.0


def part_name(c: dict, ref: str) -> str:
    p = next((q for q in c["parts"] if q["ref"] == ref), None)
    return f"{ref} ({value_text(p)})" if p else ref


def pin_label(c: dict, pin_ref: str) -> str:
    ref, pin = split_pin(pin_ref)
    p = next((q for q in c["parts"] if q["ref"] == ref), None)
    if not p:
        return pin_ref
    pins = pins_of(p)
    T = p["type"]
    if T in ("R", "C"):
        return f"{ref} pin {pin}"
    if T == "CP":
        return f"{ref} {'+' if pin == '+' else '−'}"
    if T in ("LED", "D", "ZD"):
        return f"{ref} {'anode' if pin == 'A' else 'cathode'}"
    if T in ("NPN", "PNP"):
        return f"{ref} " + {"E": "emitter", "B": "base",
                            "C": "collector"}.get(pin, pin)
    if T in ("NMOS", "PMOS"):
        return f"{ref} " + {"G": "gate", "D": "drain", "S": "source"}.get(pin, pin)
    if T == "POT":
        return f"{ref} " + ("wiper" if pin == "W" else f"pin {pin}")
    if TYPES.get(T, {}).get("bb") == "dip":
        return f"{ref} pin {pins.index(pin) + 1} ({pin})"
    return f"{ref} {pin}"


def _scale_value(v: str, k: float) -> str:
    return spice(parse(v) * k)


def faults(c: dict, build: str = "pcb",
           board_faults: Optional[List[dict]] = None) -> List[dict]:
    """Every fault a circuit can have on a build. Board faults (bridge /
    track on the PCB, touch / jumper on a breadboard) are generated from
    the routed board unless passed explicitly."""
    out: List[dict] = []
    M = model(c)
    if board_faults is None and build == "pcb":
        from .pcb import board_faults as pcb_board_faults
        try:
            board_faults = pcb_board_faults(c, "pcb")
        except Exception:
            board_faults = []

    def add(f):
        fid = (f"{f['ref']}:{f['kind']}"
               + (":" + f["unit"] if f.get("unit") else "")
               + (":" + "+".join(f["nets"]) if f.get("nets") else "")
               + (":" + f["net"] + ":" + ",".join(f["pins"])
                  if f.get("net") else ""))
        out.append(dict(f, id=fid, level=KINDS[f["kind"]][1]))

    for p in c["parts"]:
        kinds = PART_KINDS.get(p["type"], [])
        units = [u for u in M.units if u.ref == p["ref"]]
        if not units:
            continue
        name = part_name(c, p["ref"])
        for kind in kinds:
            if p["type"] == "CONN":
                s = p.get("sim") or {}
                if (kind == "dead"
                        and ("dc" in s or "dual" in s)):
                    for u in units:
                        add({"kind": kind, "ref": p["ref"], "unit": u.key,
                             "desc": f"{p['ref']} ({p.get('value') or 'supply'})"
                                     + (" positive rail" if s.get("dual") is not None
                                        and u.key.endswith("P") else
                                        " negative rail" if s.get("dual") is not None
                                        else "") + " is dead — 0 V"})
                if (kind == "flat" and "dc" in s
                        and "batt" in f"{p.get('value', '')} {p.get('desc', '')}".lower()):
                    add({"kind": kind, "ref": p["ref"], "unit": units[0].key,
                         "desc": f"The {p.get('value') or 'battery'} is flat: "
                                 f"about 60 % of its voltage, with a high "
                                 f"internal resistance"})
                if kind == "nosignal" and ("sine" in s or "pulse" in s):
                    add({"kind": kind, "ref": p["ref"], "unit": units[0].key,
                         "desc": f"{p['ref']} ({p.get('value') or 'signal'}) "
                                 f"is not delivering a signal"})
                continue
            if kind == "deadOut":
                for u in units:
                    if any(str(n).startswith("OUT") for n in u.pin_name):
                        add({"kind": kind, "ref": p["ref"], "unit": u.key,
                             "desc": f"{p['ref']}"
                                     + (f" unit {u.key[len(p['ref']):]}"
                                        if len(units) > 1 else "")
                                     + f" ({p.get('value')}) has a dead "
                                       f"output, stuck low"})
                continue
            if kind == "reversed" and p["type"] == "CP":
                add({"kind": kind, "ref": p["ref"],
                     "desc": f"{name} is fitted backwards — an electrolytic "
                             f"the wrong way round conducts and soon fails"})
                continue
            descs = {
                "open": f"{name} is open circuit",
                "short": f"{name} is short circuit",
                "high": f"{p['ref']} is {fmt(parse(str(p.get('value'))) * 10, 'Ω')} "
                        f"instead of {value_text(p)} — the multiplier band "
                        f"read one step too high",
                "low": f"{p['ref']} is {fmt(parse(str(p.get('value'))) / 10, 'Ω')} "
                       f"instead of {value_text(p)} — the multiplier band "
                       f"read one step too low",
                "leaky": f"{name} is leaky: it conducts like a 2.2 kΩ resistor",
                "dry": f"{name} has dried out: about a tenth of its "
                       f"capacitance and 22 Ω of ESR",
                "reversed": f"{name} is fitted backwards",
                "openB": f"{name} has an open base junction",
                "shortCE": f"{name} has a collector–emitter short",
                "openG": f"{name} has an open gate",
                "shortDS": f"{name} has a drain–source short",
                "deadReg": f"{name} is dead: no output",
                "wiper": f"{name}'s wiper has lifted off the track",
                "stuck": f"{name}'s contacts have welded shut: COM stays on "
                         f"NO whatever the coil does",
            }
            special = {
                ("L", "short"): f"{name} has shorted turns — it acts like a piece of wire",
                ("LDR", "open"): f"{name} has cracked: open circuit whatever the light",
                ("LDR", "short"): f"{name} is shorted out",
                ("NTC", "open"): f"{name} has cracked: open circuit whatever the temperature",
                ("NTC", "short"): f"{name} is shorted out",
                ("PUSH", "open"): f"{p['ref']} never makes contact when pressed",
                ("PUSH", "short"): f"{p['ref']} is stuck closed, as if always pressed",
                ("OPTO", "open"): f"{p['ref']}'s LED is open circuit — the output transistor never turns on",
                ("OPTO", "shortCE"): f"{p['ref']}'s output transistor has a collector–emitter short",
                ("RELAY", "open"): f"{p['ref']}'s coil is open circuit — the relay never pulls in",
            }
            add({"kind": kind, "ref": p["ref"],
                 "desc": special.get((p["type"], kind), descs.get(kind, kind))})
    for f in board_faults or []:
        add(f)
    return out


# ---------------- injection ----------------

def _source_resistance(M: Model):
    """Sources get their real internal resistance for low-ohm faults."""
    for u in M.units:
        if u.part_type != "CONN" or u.type != "V" or u.removed:
            continue
        signal = u.props.get("wave") in ("sine", "pulse")
        part = next((p for p in M.c["parts"] if p["ref"] == u.ref), {})
        i = 1 if (part.get("sim") or {}).get("dual") is not None \
            and u.key == u.ref + "N" else 0
        outer = label_of(M, u, i)
        inner = f"{u.key}:rs"
        u.internal[i] = inner
        M.extras.append(Extra(f"XRS_{u.key}", "R",
                              {"value": str(R_SIGNAL if signal else R_SUPPLY)},
                              [inner, outer]))
    return M


def inject(M0: Model, f: dict) -> Model:
    """Apply a fault to a copy of a model (ffcore.inject)."""
    M = M0.clone()
    units = [u for u in M.units if u.ref == f["ref"]
             and (not f.get("unit") or u.key == f["unit"])]
    u = units[0] if units else None

    def L_(uu, i):
        return label_of(M, uu, i)

    def idx(uu, name):
        try:
            return uu.pin_name.index(name)
        except ValueError:
            return -1

    def extra(key, value, a, b):
        M.extras.append(Extra(key, "R", {"value": str(value)}, [a, b]))

    def isolate(uu, i, why):
        uu.internal[i] = f"{uu.ref}:{why}"

    scripted = lambda key: any(e["part"] == key
                               for e in (M.c.get("analysis") or {}).get("events") or [])
    if f["kind"] in LOW_OHM:
        _source_resistance(M)
    k = f["kind"]
    if k == "open":
        if u.type == "POT":
            isolate(u, 1, "open")
        elif u.type == "OPTO":
            isolate(u, idx(u, "A"), "open")
        elif u.type == "RELAY":
            isolate(u, idx(u, "L1"), "open")
        else:
            u.removed = True
    elif k == "short":
        u.removed = True
        extra("XSHORT" if scripted(u.key) else u.key, "0.05",
              L_(u, 0), L_(u, 1))
    elif k == "stuck":
        com = L_(u, idx(u, "COM"))
        isolate(u, idx(u, "COM"), "com")
        extra("XWELD", "0.05", com, L_(u, idx(u, "NO")))
    elif k == "high":
        u.props["value"] = _scale_value(u.props["value"], 10)
    elif k == "low":
        u.props["value"] = _scale_value(u.props["value"], 0.1)
    elif k == "leaky":
        extra("XLEAK", "2.2k", L_(u, 0), L_(u, 1))
    elif k == "dry":
        a = L_(u, 0)
        u.props["value"] = _scale_value(u.props["value"], 0.1)
        u.internal[0] = f"{u.ref}:esr"
        extra("XESR", "22", a, f"{u.ref}:esr")
    elif k == "reversed":
        if u.type == "C":
            u.removed = True
            extra(u.key, "150", L_(u, 0), L_(u, 1))
        else:
            a, b = L_(u, 0), L_(u, 1)
            u.internal[0] = b
            u.internal[1] = a
    elif k == "openB":
        isolate(u, idx(u, "B"), "base")
    elif k == "shortCE":
        extra("XCE", "0.5", L_(u, idx(u, "C")), L_(u, idx(u, "E")))
    elif k == "openG":
        isolate(u, idx(u, "G"), "gate")
    elif k == "shortDS":
        extra("XDS", "0.5", L_(u, idx(u, "D")), L_(u, idx(u, "S")))
    elif k == "deadOut":
        oi = next((i for i, n in enumerate(u.pin_name)
                   if str(n).startswith("OUT")), -1)
        out_label = L_(u, oi)
        isolate(u, oi, "out")
        low_name = "GND" if u.type in ("NE555", "LM386") else "V-"
        li = idx(u, low_name)
        extra("XDEAD", "10" if u.type == "NE555" else "50",
              out_label, L_(u, li) if li >= 0 else M.ground)
    elif k == "deadReg":
        isolate(u, idx(u, "OUT"), "out")
    elif k == "wiper":
        isolate(u, 1, "wiper")
    elif k == "dead":
        u.props["dc"] = "0"
    elif k == "flat":
        u.props["dc"] = str(parse(str(u.props["dc"])) * 0.6)
        a = L_(u, 0)
        u.internal[0] = f"{u.ref}:rint"
        extra("XRINT", "20", f"{u.ref}:rint", a)
    elif k == "nosignal":
        v0 = u.props.get("vo") if u.props.get("wave") == "sine" \
            else u.props.get("v1")
        u.props["wave"] = "dc"
        u.props["dc"] = str(v0 if v0 is not None else 0)
    elif k in ("bridge", "touch"):
        extra("XBRIDGE", "0.02", f["nets"][0], f["nets"][1])
    elif k in ("track", "jumper"):
        for p in f["pins"]:
            M.pad[p] = f"{f['net']}~cut"
    else:
        raise ValueError(f"unknown fault {k}")
    return M

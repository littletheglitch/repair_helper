"""The circuit library: part types, the registry (81 circuits in 11
groups, from the bundle's own data), netlist validation and expectation
checks."""
from __future__ import annotations

import json
import math
import os
import re
from typing import Dict, List, Optional

from .en import parse, fmt
from .net import Element, Netlist
from .sim import (T555_VARIANTS, OPAMPS, VT, SimError, dc_op, transient,
                  ac_sweep, currents)

# ---------------- part types (library TYPES) ----------------

LED_VF = {"red": 1.9, "green": 2.1, "blue": 3.0, "white": 3.0,
          "yellow": 2.0, "orange": 2.0, "infra-red": 1.3, "ir": 1.3}


def _val(p):
    return str(p.get("value") or "")


def _conn_sim(p):
    s = p.get("sim") or {}
    pins = p.get("pins") or ["1", "2"]
    if "dual" in s:
        return [{"unit": "P", "type": "V",
                 "props": {"wave": "dc", "dc": str(s["dual"])},
                 "pins": [pins[0], pins[1]]},
                {"unit": "N", "type": "V",
                 "props": {"wave": "dc", "dc": str(s["dual"])},
                 "pins": [pins[1], pins[2]]}]
    if "dc" in s:
        return [{"type": "V", "props": {"wave": "dc", "dc": str(s["dc"])},
                 "pins": [pins[0], pins[1]]}]
    if "sine" in s:
        si = s["sine"]
        return [{"type": "V",
                 "props": {"wave": "sine",
                           "vo": str(si.get("vo", 0)),
                           "va": str(si.get("va", 1)),
                           "freq": str(si.get("freq", 1000)),
                           "phase": "0", "ac": "1"},
                 "pins": [pins[0], pins[1]]}]
    if "pulse" in s:
        pu = s["pulse"]
        return [{"type": "V",
                 "props": {"wave": "pulse",
                           "v1": str(pu.get("v1", 0)),
                           "v2": str(pu.get("v2", 5)),
                           "td": str(pu.get("td", 0)),
                           "tr": str(pu.get("tr", "1µ")),
                           "tf": str(pu.get("tf", "1µ")),
                           "pw": str(pu.get("pw", "1m")),
                           "per": str(pu.get("per", "2m")),
                           "ac": "0"},
                 "pins": [pins[0], pins[1]]}]
    if "r" in s:
        return [{"type": "R", "props": {"value": str(s["r"])},
                 "pins": [pins[0], pins[1]]}]
    return []


def _snum(v, d):
    x = parse(str("" if v is None else v))
    if math.isfinite(x):
        return x
    return parse(str(d))


def _ldr_r(p, lux=None):
    lux = p.get("lux", 100) if lux is None else lux
    return min(_snum(p.get("rdark"), "1meg"),
               _snum(p.get("r10"), "10k")
               * (max(1e-3, float(lux)) / 10) ** -_snum(p.get("gamma"), "0.7"))


def _ntc_r(p, t=None):
    t = p.get("t", 25) if t is None else t
    return (_snum(p.get("r25", p.get("value")), "10k")
            * math.exp(_snum(p.get("beta"), "3950")
                       * (1 / (float(t) + 273.15) - 1 / 298.15)))


TYPES: Dict[str, dict] = {
    "R": {"label": "Resistor", "pins": ["1", "2"], "bb": "axial"},
    "C": {"label": "Capacitor", "pins": ["1", "2"], "bb": "disc"},
    "CP": {"label": "Electrolytic capacitor", "pins": ["+", "-"], "bb": "can"},
    "LED": {"label": "LED", "pins": ["K", "A"], "bb": "led"},
    "D": {"label": "Diode", "pins": ["K", "A"], "bb": "axial"},
    "ZD": {"label": "Zener diode", "pins": ["K", "A"], "bb": "axial"},
    "NPN": {"label": "NPN transistor", "pins": ["E", "B", "C"], "bb": "to92"},
    "PNP": {"label": "PNP transistor", "pins": ["E", "B", "C"], "bb": "to92"},
    "NMOS": {"label": "N-channel MOSFET", "pins": ["G", "D", "S"], "bb": "to220"},
    "PMOS": {"label": "P-channel MOSFET", "pins": ["G", "D", "S"], "bb": "to220"},
    "POT": {"label": "Potentiometer", "pins": ["1", "W", "3"], "bb": "trimmer"},
    "PUSH": {"label": "Push button", "pins": ["1", "2"], "bb": "button",
             "pads": {"1": ["1", "1"], "2": ["2", "2"]}},
    "NE555": {"label": "555 timer", "pins": ["GND", "TRIG", "OUT", "RESET",
                                             "CTRL", "THR", "DIS", "VCC"],
              "bb": "dip"},
    "OPAMP2": {"label": "Dual op-amp",
               "pins": ["OUTA", "INA-", "INA+", "V-", "INB+", "INB-",
                        "OUTB", "V+"], "bb": "dip"},
    "REG78": {"label": "78xx regulator", "pins": ["IN", "GND", "OUT"], "bb": "to220"},
    "LM317": {"label": "LM317 regulator", "pins": ["ADJ", "OUT", "IN"], "bb": "to220"},
    "OPTO": {"label": "Optocoupler", "pins": ["A", "K", "E", "C"], "bb": "dip"},
    "LM386": {"label": "LM386 audio amplifier",
              "pins": ["GAIN1", "IN-", "IN+", "GND", "OUT", "VS", "BYP",
                       "GAIN8"], "bb": "dip"},
    "RELAY": {"label": "Relay (SPDT)", "pins": ["COM", "L1", "NO", "NC", "L2"],
              "bb": "dip"},
    "CONN": {"label": "Connector", "pins": ["1", "2"], "bb": "leads"},
    "L": {"label": "Inductor", "pins": ["1", "2"], "bb": "can"},
    "LDR": {"label": "Light-dependent resistor", "pins": ["1", "2"], "bb": "disc"},
    "NTC": {"label": "NTC thermistor", "pins": ["1", "2"], "bb": "disc"},
}

BB_KINDS = {"axial": 2, "disc": 2, "can": 2, "led": 2, "to92": 3,
            "to220": 3, "trimmer": 3, "dip": "pins", "button": 4,
            "leads": "pins"}


def pins_of(part: dict) -> List[str]:
    return part.get("pins") or TYPES[part["type"]]["pins"]


def sim_units(part: dict) -> List[dict]:
    """The circuit-sim units of a part (library TYPES[type].sim)."""
    t = part["type"]
    v = _val(part)
    if t == "R":
        return [{"type": "R", "props": {"value": v}, "pins": ["1", "2"]}]
    if t == "C":
        return [{"type": "C", "props": {"value": v, "ic": part.get("ic", "")},
                 "pins": ["1", "2"]}]
    if t == "CP":
        return [{"type": "C", "props": {"value": v, "ic": part.get("ic", "")},
                 "pins": ["+", "-"]}]
    if t == "LED":
        return [{"type": "LED", "props": {"color": part.get("color") or v or "red"},
                 "pins": ["A", "K"]}]
    if t == "D":
        return [{"type": "D", "props": {"is": part.get("is", "2.5n"),
                                        "nf": part.get("nf", "1.75")},
                 "pins": ["A", "K"]}]
    if t == "ZD":
        bv = part.get("bv", parse(v) if parse(v) == parse(v) else 5.1)
        return [{"type": "ZD", "props": {"bv": str(bv)}, "pins": ["A", "K"]}]
    if t in ("NPN", "PNP"):
        return [{"type": t, "props": {"bf": part.get("bf", "200"),
                                      "is": part.get("is", "6.7f")},
                 "pins": ["C", "B", "E"]}]
    if t in ("NMOS", "PMOS"):
        return [{"type": t, "props": {"vth": part.get("vth", "1.8" if t == "NMOS" else "2"),
                                      "kp": part.get("kp", "15" if t == "NMOS" else "5"),
                                      "lambda": part.get("lambda", "0.01")},
                 "pins": ["D", "G", "S"]}]
    if t == "POT":
        return [{"type": "POT", "props": {"value": v,
                                          "pos": str(part.get("pos", 0.5))},
                 "pins": ["1", "W", "3"]}]
    if t == "PUSH":
        return [{"type": "PUSH", "props": {"pressed": "false"},
                 "pins": ["1", "2"]}]
    if t == "NE555":
        variant = ("TLC555" if re.search(r"tlc|7555|lmc",
                                         str(part.get("mpn") or v), re.I)
                   else "NE555")
        return [{"type": "NE555", "props": {"variant": variant},
                 "pins": TYPES["NE555"]["pins"]}]
    if t == "OPAMP2":
        mpn = str(part.get("mpn") or v)
        model = ("LM358" if "358" in mpn else
                 "TL072" if re.search(r"072|TL07", mpn) else
                 "NE5532" if "5532" in mpn else "ideal")
        out = []
        for u in ("A", "B"):
            out.append({"unit": u, "type": "OA5", "props": {"model": model},
                        "pins": [f"IN{u}+", f"IN{u}-", f"OUT{u}", "V+", "V-"]})
        return out
    if t == "REG78":
        m = re.search(r"78(\d\d)", str(part.get("mpn") or v))
        vout = part.get("vout", int(m.group(1)) if m else 5)
        return [{"type": "REG78", "props": {"vout": str(vout)},
                 "pins": ["IN", "GND", "OUT"]}]
    if t == "LM317":
        return [{"type": "LM317", "props": {}, "pins": ["ADJ", "OUT", "IN"]}]
    if t == "OPTO":
        return [{"type": "OPTO", "props": {"ctr": str(part.get("ctr", 1))},
                 "pins": ["A", "K", "E", "C"]}]
    if t == "LM386":
        return [{"type": "LM386", "props": {"gain": str(part.get("gain", 20))},
                 "pins": TYPES["LM386"]["pins"]}]
    if t == "RELAY":
        return [{"type": "RELAY",
                 "props": {"vcoil": str(part.get("vcoil", 5)),
                           "rcoil": str(part.get("rcoil", 70)),
                           "lcoil": str(part.get("lcoil", "20m"))},
                 "pins": ["L1", "L2", "COM", "NO", "NC"]}]
    if t == "CONN":
        return _conn_sim(part)
    if t == "L":
        return [{"type": "L", "props": {"value": v}, "pins": ["1", "2"]}]
    if t == "LDR":
        return [{"type": "R",
                 "props": {"value": str(float(f"{_ldr_r(part):.4g}"))},
                 "pins": ["1", "2"]}]
    if t == "NTC":
        return [{"type": "R",
                 "props": {"value": str(float(f"{_ntc_r(part):.4g}"))},
                 "pins": ["1", "2"]}]
    return []


def split_pin(s: str):
    i = s.index(".")
    return s[:i], s[i + 1:]


def pin_nets(c: dict) -> Dict[str, str]:
    out = {}
    for net, pins in (c.get("nets") or {}).items():
        for p in pins:
            out[p] = net
    return out


def value_text(p: dict) -> str:
    """A part's value as the library writes it ("680 Ω", "red", "9V battery")."""
    v = p.get("value") or ""
    t = p["type"]
    if t == "R":
        return f"{fmt(parse(str(v)), 'Ω', 3)}"
    if t in ("C", "CP"):
        return fmt(parse(str(v)), "F", 3)
    if t == "L":
        return fmt(parse(str(v)), "H", 3)
    return str(v)


def validate(c: dict) -> List[str]:
    errs = []
    refs = set()
    for p in c.get("parts") or []:
        if p["ref"] in refs:
            errs.append(f"part {p['ref']} twice")
        refs.add(p["ref"])
        if p["type"] not in TYPES:
            errs.append(f"{p['ref']}: unknown type {p['type']}")
    if errs:
        return errs
    seen = {}
    for net, pins in (c.get("nets") or {}).items():
        if not pins:
            errs.append(f"net {net} has no pins")
        for pin in pins:
            ref, name = split_pin(pin)
            part = next((p for p in c["parts"] if p["ref"] == ref), None)
            if not part:
                errs.append(f"net {net}: no part {ref}")
                continue
            if name not in pins_of(part):
                errs.append(f"net {net}: {ref} has no pin {name}")
            if pin in seen:
                errs.append(f"{pin} is on {seen[pin]} and {net}")
            seen[pin] = net
    for p in c["parts"]:
        for pin in pins_of(p):
            if f"{p['ref']}.{pin}" not in seen \
                    and pin not in (p.get("nc") or []):
                errs.append(f"{p['ref']}.{pin} is on no net")
    return errs


# ---------------- registry ----------------

_groups: Dict[str, dict] = {}
_circuits: Dict[str, dict] = {}
_loaded = False


def _data_path() -> str:
    """vendor/faultfinder/circuits.json — bundled read-only resource.

    From _MEIPASS when frozen (config.resource_path), else walking up
    from this file to the project root (source checkout / tests with a
    redirected app_root)."""
    from .. import config
    cand = config.resource_path("vendor/faultfinder/circuits.json")
    if cand.exists():
        return str(cand)
    here = os.path.dirname(os.path.abspath(__file__))
    for _ in range(5):
        here = os.path.dirname(here)
        p = os.path.join(here, "vendor", "faultfinder", "circuits.json")
        if os.path.exists(p):
            return p
    return str(cand)


def load() -> None:
    """Load the bundled circuits (idempotent)."""
    global _loaded
    if _loaded:
        return
    with open(_data_path(), "r", encoding="utf-8") as f:
        data = json.load(f)
    for g in data["groups"]:
        _groups[g["id"]] = g
    for c in data["circuits"]:
        errs = validate(c)
        if errs:
            raise ValueError(f"circuit {c['id']}: {'; '.join(errs)}")
        _circuits[c["id"]] = c
    _loaded = True


def group_list() -> List[dict]:
    load()
    return sorted(_groups.values(), key=lambda g: (g.get("order", 100),
                                                   g["id"]))


def list_circuits() -> List[dict]:
    load()
    return sorted(_circuits.values(),
                  key=lambda c: (_groups[c["group"]].get("order", 100),
                                 c.get("order", 50), c["title"]))


def get(cid: str) -> Optional[dict]:
    load()
    return _circuits.get(cid)


def search(q: str) -> List[dict]:
    words = str(q or "").lower().split()
    out = []
    for c in list_circuits():
        g = _groups.get(c["group"], {})
        hay = " ".join([c["title"], c.get("summary", ""), c["group"],
                        g.get("title", ""),
                        *c.get("tags", []),
                        *[f"{p['ref']} {p.get('value') or ''} "
                          f"{p.get('mpn') or ''} "
                          f"{TYPES[p['type']]['label']}"
                          for p in c["parts"]]]).lower()
        if all(w in hay for w in words):
            out.append(c)
    return out


# ---------------- simulation + checks ----------------

def simulate(c: dict, netlist: Optional[Netlist] = None) -> dict:
    """Run a circuit's own analyses (used by checks and the good model)."""
    from .model import build_netlist
    net = netlist if netlist is not None else build_netlist(c)
    an = c.get("analysis") or {}
    tstop = parse(an.get("tstop", "10m"))
    pts = int(an.get("points", 1000))
    op = dc_op(net)
    events = an.get("events") or []
    tran = None
    if tstop > 0:
        tran = transient(net, tstop, tstop / pts,
                         method=an.get("method", "trap"),
                         events=events)
    ac = None
    if an.get("fstart") and an.get("acin"):
        try:
            ac = ac_sweep(net, parse(an["fstart"]), parse(an["fstop"]),
                          ppd=20, input_name=an["acin"])
        except (SimError, ValueError):
            ac = None
    return {"c": c, "net": net, "op": op, "tran": tran, "ac": ac,
            "events": bool(events)}


def frequency(tr: dict) -> float:
    """Frequency from rising crossings of the mid level."""
    v = tr["v"]
    lo = min(v)
    hi = max(v)
    mid = (lo + hi) / 2
    ups = []
    for i in range(1, len(v)):
        if v[i - 1] < mid <= v[i]:
            t0, t1 = tr["t"][i - 1], tr["t"][i]
            v0, v1 = v[i - 1], v[i]
            ups.append(t0 + (mid - v0) / (v1 - v0) * (t1 - t0))
    if len(ups) < 3:
        return float("nan")
    return (len(ups) - 2) / (ups[-1] - ups[1])


def _trace(r: dict, probe: str, from_frac: float = 0.0) -> Optional[dict]:
    n = r["net"].probes.get(probe)
    if r["tran"] is None or n is None:
        return None
    T, V = [], []
    t_end = r["tran"]["t"][-1]
    t0 = t_end * from_frac
    for i, t in enumerate(r["tran"]["t"]):
        if t >= t0:
            T.append(t)
            V.append(r["tran"]["v"][i][n - 1] if n > 0 else 0.0)
    return {"t": T, "v": V}


def checks(c: dict, r: dict) -> List[dict]:
    """Run a circuit's stated expectations."""
    out = []
    for e in c.get("expect") or []:
        got = float("nan")
        try:
            what = e["what"]
            if what == "dc":
                n = r["net"].probes.get(e["probe"])
                got = r["op"].x[n - 1] if n and n > 0 else 0.0
            elif what == "current":
                got = currents(r["net"], r["op"].x,
                               {"mode": "dc"}).get(e["probe"], float("nan"))
            elif what in ("imax", "imin"):
                I = r["tran"]["i"][e["probe"]]
                t0 = r["tran"]["t"][-1] * e.get("from", 0.0)
                v = [abs(x) for i, x in enumerate(I)
                     if r["tran"]["t"][i] >= t0]
                got = max(v) if what == "imax" else min(v)
            elif what == "gain":
                n = r["net"].probes[e["probe"]]
                f = e["f"]
                fi = min(range(len(r["ac"]["f"])),
                         key=lambda i: abs(math.log(r["ac"]["f"][i] / f)))
                x = r["ac"]["x"][fi]
                got = math.hypot(x["re"][n - 1], x["im"][n - 1])
            else:
                tr = _trace(r, e["probe"], e.get("from", 0.5))
                if tr is None:
                    raise KeyError("no trace")
                v = tr["v"]
                if what == "final":
                    got = v[-1]
                elif what == "max":
                    got = max(v)
                elif what == "min":
                    got = min(v)
                elif what == "pp":
                    got = max(v) - min(v)
                elif what == "avg":
                    s = 0.0
                    for i in range(1, len(v)):
                        s += (v[i] + v[i - 1]) / 2 * (tr["t"][i] - tr["t"][i - 1])
                    got = s / (tr["t"][-1] - tr["t"][0])
                elif what == "freq":
                    got = frequency(tr)
                elif what == "duty":
                    lo, hi = min(v), max(v)
                    mid = (lo + hi) / 2
                    on = 0.0
                    for i in range(1, len(v)):
                        if v[i] > mid:
                            on += tr["t"][i] - tr["t"][i - 1]
                    got = on / (tr["t"][-1] - tr["t"][0])
        except (KeyError, IndexError, ZeroDivisionError, ValueError):
            got = float("nan")
        tol_abs = (e["abs"] if "abs" in e
                   else abs(e["value"]) * e.get("tol", 0.05))
        ok = math.isfinite(got) and abs(got - e["value"]) <= tol_abs + 1e-12
        out.append(dict(e, got=got, ok=ok, tolAbs=tol_abs))
    return out


UNIT = {"dc": "V", "final": "V", "max": "V", "min": "V", "pp": "V",
        "avg": "V", "freq": "Hz", "duty": "", "gain": "×", "current": "A",
        "imax": "A", "imin": "A"}


def fmt_expect(e: dict, v: float) -> str:
    if e["what"] == "duty":
        return f"{v * 100:.0f} %"
    if e["what"] == "gain":
        return f"{v:.3g}×"
    return fmt(v, UNIT.get(e["what"], ""), 3)

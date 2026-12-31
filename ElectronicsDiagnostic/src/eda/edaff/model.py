"""The label model: a circuit as labelled units, and its netlist.

Port of ffcore's model()/circuitSchematic(): every part pin has a pad,
the pad sits on a net label; a unit pin connects to its pad's label
unless a fault moved it internally (u.internal). Extras are added
elements (a short, a leak, the source resistance of a bridged supply).
The netlist is built straight from the labels — exactly the connectivity
the original's hub-and-spoke schematic produces.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional

from .en import parse
from .net import Element, Netlist
from . import library as L
from .library import TYPES, pins_of, pin_nets, sim_units, split_pin

DIODE_SEES = {"R", "POT", "SW", "PUSH", "L", "D", "LED", "ZD", "NPN",
              "PNP", "NMOS", "PMOS"}


class Unit:
    __slots__ = ("key", "type", "ref", "part_type", "props", "pin_ref",
                 "pin_name", "internal", "removed")

    def __init__(self, key, type_, ref, part_type, props, pin_ref,
                 pin_name):
        self.key = key
        self.type = type_
        self.ref = ref
        self.part_type = part_type
        self.props = props
        self.pin_ref = pin_ref
        self.pin_name = pin_name
        self.internal: Dict[int, str] = {}
        self.removed = False


class Extra:
    __slots__ = ("key", "type", "props", "labels")

    def __init__(self, key, type_, props, labels):
        self.key = key
        self.type = type_
        self.props = props
        self.labels = labels


class Model:
    def __init__(self, c: dict, pad: Dict[str, str], units: List[Unit],
                 extras: List[Extra]):
        self.c = c
        self.pad = pad          # "R1.2" → label
        self.units = units
        self.extras = extras
        self.ground = c.get("ground") or "GND"

    def clone(self) -> "Model":
        m = Model(self.c, dict(self.pad),
                  [Unit(u.key, u.type, u.ref, u.part_type, dict(u.props),
                        list(u.pin_ref), list(u.pin_name))
                   for u in self.units],
                  [Extra(e.key, e.type, dict(e.props), list(e.labels))
                   for e in self.extras])
        for u, src in zip(m.units, self.units):
            u.internal = dict(src.internal)
            u.removed = src.removed
        return m


def label_of(M: Model, u: Unit, i: int) -> str:
    if i in u.internal:
        return u.internal[i]
    return M.pad[u.pin_ref[i]]


def model(c: dict) -> Model:
    """The circuit as labelled units (ffcore.model)."""
    pn = pin_nets(c)
    pad: Dict[str, str] = {}
    for p in c["parts"]:
        for pin in pins_of(p):
            key = f"{p['ref']}.{pin}"
            pad[key] = pn.get(key, f"nc:{key}")
    units: List[Unit] = []
    for p in c["parts"]:
        for u in sim_units(p):
            key = p["ref"] + (u.get("unit") or "")
            if all(pn.get(f"{p['ref']}.{pin}") is None for pin in u["pins"]):
                continue    # an unused unit
            units.append(Unit(key, u["type"], p["ref"], p["type"],
                              dict(u["props"]),
                              [f"{p['ref']}.{pin}" for pin in u["pins"]],
                              list(u["pins"])))
    return Model(c, pad, units, [])


# ---------------- netlist from the model ----------------

def _prop(u: Unit, name: str, dflt):
    v = u.props.get(name, "")
    if str(v).strip() == "":
        return dflt
    x = parse(str(v))
    return x if math.isfinite(x) else dflt


def build_netlist(M: Model, mode: str = "power",
                  diode: Optional[dict] = None) -> Netlist:
    """The solver netlist of a model.

    mode 'power': the circuit as built (its own analysis hidden — the
    caller drives dcOp/transient itself). mode 'diode': power off, only
    the parts a diode test sees, plus the 3 V / 2.2 kΩ test source.
    """
    net = Netlist()
    ground = M.ground
    if mode == "diode":
        ground = diode["black"]
        net._ground_is_gnd = False
        # the black probe's label is the reference (node 0); "0" is free
        net._idx = {"0": 0, ground.lower(): 0}
        net._labels = [ground]
    else:
        net.node(ground)

    def N(label: str) -> int:
        return net.node(label)

    def place(type_: str, name: str, props: dict, labels: List[str]):
        """One part as netlist element(s) (circuit-sim's netlist())."""
        n = [N(lb) for lb in labels]
        t = type_
        if t == "R":
            r = parse(str(props["value"]))
            if not (r > 0):
                raise ValueError(f"{name}: resistance must be positive")
            net.add(Element("R", name, n, r=r, part=name))
        elif t == "C":
            cv = parse(str(props["value"]))
            if not (cv > 0):
                raise ValueError(f"{name}: capacitance must be positive")
            ic = props.get("ic", "")
            icv = (parse(str(ic)) if str(ic).strip() != "" else None)
            net.add(Element("C", name, n, c=cv,
                            ic=icv if icv is not None and math.isfinite(icv) else None))
        elif t == "L":
            lv = parse(str(props["value"]))
            if not (lv > 0):
                raise ValueError(f"{name}: inductance must be positive")
            net.add(Element("L", name, n, l=lv))
        elif t == "V":
            el = Element("V", name, n, dc=0.0)
            wave = props.get("wave", "dc")
            if wave == "pulse":
                el.wave = {"kind": "pulse",
                           "v1": parse(str(props.get("v1", 0))),
                           "v2": parse(str(props.get("v2", 5))),
                           "td": parse(str(props.get("td", 0))),
                           "tr": max(1e-12, parse(str(props.get("tr", "1µ")))),
                           "tf": max(1e-12, parse(str(props.get("tf", "1µ")))),
                           "pw": parse(str(props.get("pw", "1m"))),
                           "per": parse(str(props.get("per", "2m")))}
            elif wave == "sine":
                el.wave = {"kind": "sine",
                           "vo": parse(str(props.get("vo", 0))),
                           "va": parse(str(props.get("va", 1))),
                           "freq": parse(str(props.get("freq", "1k"))),
                           "phase": parse(str(props.get("phase", 0)))}
            else:
                el.dc = parse(str(props.get("dc", 0)))
            if el.wave:
                from .sim import source_value
                el.dc = source_value(el, 0.0)
            net.add(el)
        elif t == "D":
            is_ = parse(str(props.get("is", "1e-14")))
            nf = parse(str(props.get("nf", "1")))
            net.add(Element("D", name, n, is_=is_, nf=nf))
        elif t == "LED":
            color = props.get("color", "red")
            vf = L.LED_VF.get(color, 2.0)
            is_ = 0.01 / math.exp(vf / (2 * 0.025852))
            net.add(Element("D", name, n, is_=is_, nf=2.0, led=color))
        elif t == "ZD":
            is_ = parse(str(props.get("is", "1e-14")))
            nf = parse(str(props.get("nf", "1")))
            bv = parse(str(props.get("bv", "5.1")))
            net.add(Element("D", name, n, is_=is_, nf=nf, bv=bv,
                            ibv=1e-3, nz=1))
        elif t == "NPN":
            net.add(Element("Q", name, n, bf=parse(str(props.get("bf", "100"))),
                            is_=parse(str(props.get("is", "1e-14")))))
        elif t == "PNP":
            net.add(Element("Q", name, n, pnp=True,
                            bf=parse(str(props.get("bf", "100"))),
                            is_=parse(str(props.get("is", "1e-14")))))
        elif t == "NMOS":
            net.add(Element("M", name, n,
                            vth=parse(str(props.get("vth", "1.8"))),
                            kp=parse(str(props.get("kp", "15"))),
                            lam=parse(str(props.get("lambda", "0.01")))))
        elif t == "PMOS":
            net.add(Element("M", name, n, pnp=False, pmos=True,
                            vth=parse(str(props.get("vth", "2"))),
                            kp=parse(str(props.get("kp", "5"))),
                            lam=parse(str(props.get("lambda", "0.01")))))
        elif t == "POT":
            r = parse(str(props["value"]))
            pos = min(1.0, max(0.0, parse(str(props.get("pos", "0.5")))))
            net.add(Element("R", name + ".a", [n[0], n[1]], r=max(1e-3, r * pos),
                            rtotal=r, role="pa"))
            net.add(Element("R", name + ".b", [n[1], n[2]],
                            r=max(1e-3, r * (1 - pos)), rtotal=r, role="pb"))
        elif t == "PUSH":
            net.add(Element("SW", name, n,
                            closed=str(props.get("pressed", "false")) == "true",
                            push=True))
        elif t == "NE555":
            vv = L.T555_VARIANTS.get(props.get("variant", "NE555"),
                                     L.T555_VARIANTS["NE555"])
            net.add(Element("T555", name, n, lo=net.internal(), q0=0, **vv))
        elif t == "OA5":
            m = L.OPAMPS.get(props.get("model", "ideal"),
                             L.OPAMPS["ideal"])
            net.add(Element("OAS", name, n, gain=m["gain"], gbw=m["gbw"],
                            hh=m["hh"], hl=m["hl"], iq=m["iq"],
                            model=props.get("model")))
        elif t == "REG78":
            net.add(Element("REG", name, n,
                            vref=parse(str(props.get("vout", "5"))),
                            vdo=2.0, iq=5e-3))
        elif t == "LM317":
            net.add(Element("REG", name, [n[2], n[0], n[1]], vref=1.25,
                            vdo=1.7, iq=50e-6))
        elif t == "OPTO":
            is_ = 0.01 / math.exp(1.2 / (2 * 0.025852))
            net.add(Element("D", name + ".D", [n[0], n[1]], is_=is_, nf=2.0))
            net.add(Element("OPT", name, n, is_=is_, nf=2.0,
                            ctr=parse(str(props.get("ctr", "1")))))
        elif t == "LM386":
            net.add(Element("A386", name,
                            [n[2], n[1], n[4], n[5], n[3]],
                            gain=parse(str(props.get("gain", "20"))),
                            iq=4e-3))
        elif t == "RELAY":
            vcoil = parse(str(props.get("vcoil", "5")))
            rcoil = parse(str(props.get("rcoil", "70")))
            lcoil_s = str(props.get("lcoil", "")).strip()
            lcoil = parse(lcoil_s) if lcoil_s else 0.0
            m = n[0]
            if lcoil > 0:
                m = net.internal()
                net.add(Element("L", name + ".L", [n[0], m], l=lcoil))
            net.add(Element("RLY", name, n, m=m, rcoil=rcoil,
                            ipull=0.7 * vcoil / rcoil,
                            idrop=0.3 * vcoil / rcoil, q0=0))

    # unit pins → labels
    for u in M.units:
        if u.removed:
            continue
        if mode == "diode" and u.type not in DIODE_SEES:
            continue
        props = dict(u.props)
        # part-specific defaults a la the schematic parts table
        place(u.type, u.key, props,
              [label_of(M, u, i) for i in range(len(u.pin_ref))])
    for e in M.extras:
        place(e.type, e.key, dict(e.props), e.labels)
    if mode == "diode":
        place("V", "TESTV", {"wave": "dc", "dc": "3"},
              ["@test", diode["black"]])
        place("R", "TESTR", {"value": "2.2k"}, ["@test", diode["red"]])
    # probes
    if mode == "power":
        for pr in M.c.get("probes") or []:
            label = (M.pad[pr["at"]] if pr.get("at")
                     else pr.get("net"))
            if label is not None:
                net.probes[pr["name"]] = net.node(label)
    return net


# PMOS flag on Element (Element has no pmos slot declared in net.py — set it)
def _patch():
    if "pmos" not in Element.__slots__:
        Element.__slots__ = Element.__slots__ + ("pmos",)


_patch()

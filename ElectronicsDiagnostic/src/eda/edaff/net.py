"""Label-based netlist for the fault-finder engine.

The original builds a circuit-sim schematic whose wires make the labels
the connectivity; here the netlist is built straight from labels — a node
index per label, ground always 0 — which is exactly the connectivity the
schematic construction produces (each label hub joins its pins). Element
types are circuit-sim's own device set.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional


class Element:
    """One solver element (circuit-sim's netlist element, label nodes)."""

    __slots__ = ("type", "name", "n", "part", "r", "rtotal", "role", "c",
                 "ic", "l", "dc", "ac", "wave", "closed", "push", "is_",
                 "nf", "bv", "ibv", "nz", "led", "bf", "br", "pnp", "vth",
                 "kp", "lam", "vpos", "vneg", "gain", "gbw", "model", "hh",
                 "hl", "iq", "vref", "vdo", "g", "ctr", "vsat", "vset",
                 "ilim", "q0", "lo", "vdrop", "rout", "rdis", "rcoil",
                 "ipull", "idrop", "m", "ron", "roff",
                 "_k", "_q", "_vd", "_vr", "_vbe", "_vbc", "_v", "_i",
                 "_ic", "_ib", "_id")

    def __init__(self, type_: str, name: str, n: List[Optional[int]],
                 **props):
        self.type = type_
        self.name = name
        self.n = n
        self.part = props.get("part", name)
        self.r = props.get("r")
        self.rtotal = props.get("rtotal")
        self.role = props.get("role")
        self.c = props.get("c")
        self.ic = props.get("ic")
        self.l = props.get("l")
        self.dc = props.get("dc", 0.0)
        self.ac = props.get("ac", 0.0)
        self.wave = props.get("wave")
        self.closed = props.get("closed", False)
        self.push = props.get("push", False)
        self.is_ = props.get("is_")
        self.nf = props.get("nf")
        self.bv = props.get("bv", 0.0)
        self.ibv = props.get("ibv")
        self.nz = props.get("nz")
        self.led = props.get("led")
        self.bf = props.get("bf")
        self.br = props.get("br")
        self.pnp = props.get("pnp", False)
        self.vth = props.get("vth")
        self.kp = props.get("kp")
        self.lam = props.get("lam")
        self.vpos = props.get("vpos")
        self.vneg = props.get("vneg")
        self.gain = props.get("gain")
        self.gbw = props.get("gbw", 0.0)
        self.model = props.get("model")
        self.hh = props.get("hh", 0.0)
        self.hl = props.get("hl", 0.0)
        self.iq = props.get("iq", 0.0)
        self.vref = props.get("vref")
        self.vdo = props.get("vdo")
        self.g = props.get("g")
        self.ctr = props.get("ctr")
        self.vsat = props.get("vsat")
        self.vset = props.get("vset")
        self.ilim = props.get("ilim")
        self.q0 = props.get("q0", 0)
        self.lo = props.get("lo")
        self.vdrop = props.get("vdrop", 1.7)
        self.rout = props.get("rout", 10.0)
        self.rdis = props.get("rdis", 10.0)
        self.rcoil = props.get("rcoil")
        self.ipull = props.get("ipull")
        self.idrop = props.get("idrop")
        self.m = props.get("m")
        self.ron = props.get("ron", 1e-3)
        self.roff = props.get("roff", 1e9)
        # solver state
        self._k = None
        self._q = None
        self._vd = None
        self._vr = None
        self._vbe = None
        self._vbc = None
        self._v = 0.0
        self._i = 0.0
        self._ic = 0.0
        self._ib = 0.0
        self._id = 0.0


class Netlist:
    """Nodes are net labels; ground is always node 0."""

    def __init__(self):
        self.elements: List[Element] = []
        self.probes: Dict[str, int] = {}
        self._labels: List[str] = ["0"]     # index → label (0 = ground)
        self._idx: Dict[str, int] = {"0": 0}
        self._next_internal = 0
        # whether a label literally named "GND" maps to ground: true for the
        # circuit as built, false in diode-test mode (the black probe's net
        # is ground there, and the circuit's own GND is just another label)
        self._ground_is_gnd = True

    # ---- construction ----
    def node(self, label: Optional[str]) -> int:
        if label is None:
            raise ValueError("pin not connected")
        key = label.lower()
        if label == "0" or (key == "gnd" and self._ground_is_gnd):
            return 0
        i = self._idx.get(key)
        if i is None:
            i = len(self._labels)
            self._labels.append(label)
            self._idx[key] = i
        return i

    def internal(self) -> int:
        self._next_internal += 1
        return self.node(f"__i{self._next_internal}")

    def label_of(self, idx: int) -> str:
        return self._labels[idx] if 0 <= idx < len(self._labels) else "?"

    @property
    def nodes(self) -> int:
        return len(self._labels)

    def add(self, el: Element) -> Element:
        self.elements.append(el)
        return el

    def clone(self) -> "Netlist":
        """Deep copy with element state (for diode-mode rebuilds)."""
        out = Netlist()
        out._labels = list(self._labels)
        out._idx = dict(self._idx)
        out._next_internal = self._next_internal
        out.probes = dict(self.probes)
        for el in self.elements:
            p = Element(el.type, el.name, list(el.n))
            for slot in el.__slots__:
                if slot.startswith("_") or slot in ("type", "name", "n"):
                    continue
                setattr(p, slot, getattr(el, slot))
            for slot in ("_k", "_q", "_vd", "_vr", "_vbe", "_vbc", "_v",
                         "_i", "_ic", "_ib", "_id"):
                setattr(p, slot, getattr(el, slot))
            out.elements.append(p)
        return out

"""Shared SPICE netlist parser used by LTspice and Qucs-S tool modules.

Parses a compact netlist (one element per line) into structured elements:

    V1 n1 n0 5          # 5V voltage source between n1 and n0
    R1 n1 n2 1k         # 1k resistor
    C1 n2 n0 1u         # 1uF capacitor
    L1 n2 n3 10u        # 10uH inductor
    D1 n3 n0 1N4148     # diode model name
    Q1 c b e 2N3904     # NPN transistor (c,b,e)
    M1 d g s NMOS       # MOSFET (d,g,s)

Lines starting with ``.`` are directives (``.ac``, ``.dc``, ``.tran``,
``.model``). ``;`` or ``#`` begin comments. Supports SPICE value suffixes
(p=1e-12, n=1e-9, u=1e-6, m=1e-3, k=1e3, meg=1e6, g=1e9, t=1e12, f, h).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

# Value suffixes → multiplier. Order matters: longest first (meg before m).
_SUFFIXES = [
    ("meg", 1e6), ("g", 1e9), ("t", 1e12),
    ("k", 1e3), ("m", 1e-3), ("u", 1e-6),
    ("n", 1e-9), ("p", 1e-12), ("f", 1e-15),
]


def parse_value(token: str) -> Optional[float]:
    """Parse a SPICE value token: '1k', '4.7u', '2.2meg', '100', '5V'."""
    if not token:
        return None
    t = token.strip().lower().rstrip("vahzwr")  # strip unit letters
    m = re.match(r"^[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", t)
    if not m:
        return None
    num = float(m.group(0))
    rest = t[m.end():]
    for suf, mult in _SUFFIXES:
        if rest.startswith(suf):
            return num * mult
    if rest:
        return None
    return num


class Element:
    """A single circuit element: type, name, nodes, value/params."""

    __slots__ = ("kind", "name", "nodes", "value", "model", "params")

    def __init__(self, kind: str, name: str, nodes: List[str],
                 value: Optional[float], model: str = "",
                 params: Optional[Dict[str, Any]] = None):
        self.kind = kind  # V I R C L D Q M
        self.name = name
        self.nodes = nodes
        self.value = value
        self.model = model
        self.params = params or {}

    def __repr__(self) -> str:
        v = self.value if self.value is not None else self.model
        return f"{self.name}({self.kind}) {' '.join(self.nodes)} = {v}"


class Netlist:
    """Parsed netlist: elements + directives."""

    def __init__(self, elements: List[Element],
                 directives: List[Tuple[str, str]],
                 title: str = ""):
        self.elements = elements
        self.directives = directives  # [(.cmd, args), ...]
        self.title = title

    @property
    def nodes(self) -> List[str]:
        seen: List[str] = []
        s = set()
        for e in self.elements:
            for n in e.nodes:
                if n not in s:
                    s.add(n)
                    seen.append(n)
        return seen

    def of(self, kind: str) -> List[Element]:
        return [e for e in self.elements if e.kind == kind]

    def directive(self, cmd: str) -> Optional[str]:
        cmd = cmd.lower()
        for c, a in self.directives:
            if c.lower().lstrip(".") == cmd:
                return a
        return None


def parse(text: str) -> Netlist:
    """Parse a netlist string into a :class:`Netlist`."""
    def _looks_value(toks: List[str]) -> bool:
        # True if the line has a parseable value token (3rd+ token) — used
        # to distinguish a real element line ("V1 in 0 5") from a title
        # that happens to start with an element letter ("voltage divider").
        for t in toks[2:]:
            if parse_value(t) is not None:
                return True
            # diode/transistor model names count as "value-like"
            if re.match(r"^[A-Z]+\d", t, re.I):
                return True
        return False

    elements: List[Element] = []
    directives: List[Tuple[str, str]] = []
    title = ""
    first_data_line = True
    for raw in text.splitlines():
        line = raw.split(";", 1)[0].split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("."):
            parts = line.split(None, 1)
            directives.append((parts[0], parts[1] if len(parts) > 1 else ""))
            continue
        # First non-directive line is the title — BUT only if it does not
        # look like an element line (element letter + ≥3 tokens). This lets
        # users type a bare netlist without a title ("V1 in 0 5 / R1 ...")
        # without the first element being eaten as the title, while a real
        # title like "rc low-pass filter" or "vdiv" is still honored.
        if first_data_line:
            first_data_line = False
            looks_element = (line[0].upper() in "VICRLDQM"
                             and len(line.split()) >= 3
                             and _looks_value(line.split()))
            if not looks_element:
                title = line
                continue
        parts = line.split()
        name = parts[0]
        kind = name[0].upper()
        if kind not in "VICRLDQM":
            continue
        try:
            if kind in "RLC":
                # R1 n1 n2 1k
                nodes = parts[1:3]
                value = parse_value(parts[3]) if len(parts) > 3 else None
                elements.append(Element(kind, name, nodes, value))
            elif kind in "VI":
                # V1 n1 n0 5  / V1 n1 n0 dc 5 / V1 n1 n0 pulse(...)
                nodes = parts[1:3]
                rest = parts[3:]
                # skip 'dc'/'ac' keywords
                rest = [p for p in rest if p.lower() not in ("dc", "ac")]
                value = parse_value(rest[0]) if rest else None
                elements.append(Element(kind, name, nodes, value))
            elif kind == "D":
                # D1 anode cathode 1N4148
                nodes = parts[1:3]
                model = parts[3] if len(parts) > 3 else "D"
                elements.append(Element(kind, name, nodes, None, model))
            elif kind == "Q":
                # Q1 c b e 2N3904  (npn/pnp inferred from model)
                nodes = parts[1:4]
                model = parts[4] if len(parts) > 4 else "QN"
                elements.append(Element(kind, name, nodes, None, model))
            elif kind == "M":
                # M1 d g s NMOS
                nodes = parts[1:4]
                model = parts[4] if len(parts) > 4 else "NMOS"
                elements.append(Element(kind, name, nodes, None, model))
        except (IndexError, ValueError):
            continue
    return Netlist(elements, directives, title)

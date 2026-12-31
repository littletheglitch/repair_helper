"""SPICE deck reader/writer (SPICE3 / ngspice dialect subset).

Port of src/spice/netlist.ts (DEADBOARD).
"""
from __future__ import annotations

import re
from typing import List, Optional, Tuple

from .types import (Analysis, Circuit, Element, Model, Subckt, WaveDC,
                    WavePulse, WaveSin, WavePwl, MODEL_TYPES, empty_circuit)
from .units import parse_spice_number, format_spice_number as fmt


class SpiceParseError(Exception):
    def __init__(self, msg: str, line: int = 0):
        super().__init__(f"line {line}: {msg}")
        self.line = line


# ---------------- writer ----------------

def _wave_text(w) -> str:
    if isinstance(w, WaveDC):
        return f"DC {fmt(w.v)}"
    if isinstance(w, WavePulse):
        vals = [w.v1, w.v2, w.td, w.tr, w.tf, w.pw, w.per]
        return "PULSE(" + " ".join(fmt(x) for x in vals) + ")"
    if isinstance(w, WaveSin):
        vals = [w.vo, w.va, w.freq, w.td, w.theta]
        return "SIN(" + " ".join(fmt(x) for x in vals) + ")"
    if isinstance(w, WavePwl):
        return "PWL(" + " ".join(f"{fmt(t)} {fmt(v)}" for t, v in w.pts) + ")"
    return "DC 0"


def element_card(e: Element) -> str:
    nodes = " ".join(e.n)
    k = e.kind
    if k in ("R",):
        s = f"{e.name} {nodes} {fmt(e.value)}"
    elif k in ("C", "L"):
        s = f"{e.name} {nodes} {fmt(e.value)}"
        if e.ic is not None:
            s += f" IC={fmt(e.ic)}"
    elif k in ("V", "I"):
        s = f"{e.name} {nodes} {_wave_text(e.wave)}"
    elif k == "D":
        s = f"{e.name} {nodes} {e.model}"
        if e.area is not None:
            s += " " + fmt(e.area)
    elif k == "M":
        s = f"{e.name} {nodes} {e.model}"
        if e.w is not None:
            s += f" W={fmt(e.w)}"
        if e.l is not None:
            s += f" L={fmt(e.l)}"
    elif k == "Q":
        s = f"{e.name} {nodes} {e.model}"
        if e.area is not None:
            s += " " + fmt(e.area)
    elif k == "S":
        s = f"{e.name} {nodes} {e.model}" + (" ON" if e.on else " OFF")
    elif k in ("E", "G"):
        s = f"{e.name} {nodes} {fmt(e.gain)}"
    elif k == "X":
        s = f"{e.name} {nodes} {e.subckt}"
    elif k == "B":
        # hoisted out of the f-string: a backslash inside the expression is
        # a SyntaxError on Python <= 3.11 (regex literal lives outside now)
        expr_flat = re.sub(r"\s+", " ", e.expr or "")
        s = f"{e.name} {nodes} {e.mode}={{{expr_flat}}}"
    else:
        s = f"{e.name} {nodes}"
    body = s if k == "B" else _wrap(s)
    if e.note:
        note_flat = re.sub(r"[\r\n]+", " ", e.note)
        body += f" ; {note_flat}"
    return body


def _wrap(line: str, width: int = 110) -> str:
    if len(line) <= width:
        return line
    words = line.split(" ")
    out: List[str] = []
    cur = ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            out.append(cur)
            cur = "+ " + w
        else:
            cur = f"{cur} {w}" if cur else w
    if cur:
        out.append(cur)
    return "\n".join(out)


def _model_card(m: Model) -> str:
    ps = " ".join(f"{k.upper()}={fmt(v)}" for k, v in m.params.items())
    return _wrap(f".model {m.name} {m.type}({ps})")


def _analysis_card(a: Analysis) -> str:
    if a.type == "op":
        return ".op"
    if a.type == "dc":
        return f".dc {a.src} {fmt(a.start)} {fmt(a.stop)} {fmt(a.step)}"
    s = f".tran {fmt(a.tstep)} {fmt(a.tstop)}"
    if a.tstart is not None or a.tmax is not None:
        s += f" {fmt(a.tstart or 0)}"
    if a.tmax is not None:
        s += f" {fmt(a.tmax)}"
    if a.uic:
        s += " UIC"
    return s


def write_spice(c: Circuit) -> str:
    title_flat = re.sub(r"[\r\n]+", " ", c.title)
    L: List[str] = [f"* {title_flat}"]
    L += [f"* {x}" for x in (c.comments or [])]
    if c.options:
        opts = " ".join(f"{k}={fmt(v)}" for k, v in c.options.items())
        L.append(f".option {opts}")
    if c.models:
        L += ["", "* ---- models ----"]
        L += [_model_card(m) for m in c.models]
    for s in c.subckts:
        L.append("")
        if s.note:
            L.append(f"* {s.note}")
        L.append(_wrap(f".subckt {s.name} {' '.join(s.ports)}"))
        L += [_model_card(m) for m in s.models]
        L += [element_card(e) for e in s.elements]
        L.append(f".ends {s.name}")
    L += ["", "* ---- netlist ----"]
    L += [element_card(e) for e in c.elements]
    L.append("")
    L += [_analysis_card(a) for a in c.analyses]
    L += [".end", ""]
    return "\n".join(L)


# ---------------- reader ----------------

def _cards(text: str, has_title: bool):
    raw = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    title = "untitled"
    start = 0
    if has_title and raw:
        title = re.sub(r"^\*\s?", "", raw[0]).strip() or "untitled"
        start = 1
    out: List[Tuple[str, int]] = []
    for i in range(start, len(raw)):
        s = raw[i]
        semi = s.find(";")
        if semi >= 0:
            s = s[:semi]
        s = re.sub(r"\s\$\s.*$", "", s).strip()
        if not s or s.startswith("*"):
            continue
        if s.startswith("+"):
            if out:
                out[-1] = (out[-1][0] + " " + s[1:].strip(), out[-1][1])
            continue
        out.append((s, i + 1))
    return title, out


def _tokenize(s: str) -> List[str]:
    s = re.sub(r"\s*=\s*", "=", s)
    s = re.sub(r"[(),]", " ", s)
    return [t for t in s.split() if t]


def _num(t: Optional[str], line: int, what: str) -> float:
    v = float("nan") if t is None else parse_spice_number(t)
    if v != v or v in (float("inf"), float("-inf")):
        raise SpiceParseError(f'expected number for {what}, got "{t or ""}"',
                              line)
    return v


def _parse_kv(tokens: List[str]) -> dict:
    out = {}
    for t in tokens:
        eq = t.find("=")
        if eq <= 0:
            continue
        v = parse_spice_number(t[eq + 1:])
        if v == v and v not in (float("inf"), float("-inf")):
            out[t[:eq].lower()] = v
    return out


def _parse_wave(tok: List[str], line: int):
    i = 0
    dc = 0.0
    wave = None
    while i < len(tok):
        t = tok[i].lower()
        if t == "dc":
            dc = _num(tok[i + 1] if i + 1 < len(tok) else None, line, "DC value")
            i += 2
        elif t == "ac":
            i += 2
            while i < len(tok) and _isnum(tok[i]):
                i += 1
        elif t in ("pulse", "sin", "pwl"):
            vals: List[float] = []
            i += 1
            while i < len(tok) and _isnum(tok[i]):
                vals.append(parse_spice_number(tok[i]))
                i += 1
            if t == "pulse":
                v = vals + [0.0] * (7 - len(vals))
                wave = WavePulse(*v[:7])
            elif t == "sin":
                v = vals + [0.0] * (5 - len(vals))
                wave = WaveSin(*v[:5])
            else:
                pts = [(vals[k], vals[k + 1]) for k in range(0, len(vals) - 1, 2)]
                wave = WavePwl(pts)
        elif _isnum(tok[i]):
            dc = parse_spice_number(tok[i])
            i += 1
        else:
            i += 1
    return wave if wave is not None else WaveDC(dc)


def _isnum(t: str) -> bool:
    v = parse_spice_number(t)
    return v == v and v not in (float("inf"), float("-inf"))


_B_RE = re.compile(r"^(\S+)\s+(\S+)\s+(\S+)\s+([VI])\s*=\s*(.+)$", re.I)


def parse_spice(text: str, has_title: bool = True) -> Circuit:
    """Parse a SPICE deck. First line is the title unless `has_title` is False."""
    title, cards = _cards(text, has_title)
    c = empty_circuit(title)
    c.comments = []
    model_names = set()
    for s, _ in cards:
        t = _tokenize(s)
        if t and t[0].lower() == ".model" and len(t) > 1:
            model_names.add(t[1].lower())

    sub: Optional[List] = None  # [name, ports, elements, models]
    subckt_defs: List[Subckt] = []

    def els():
        return sub[2] if sub else c.elements

    def models():
        return sub[3] if sub else c.models

    for s, line in cards:
        if re.match(r"^b", s, re.I):
            m = _B_RE.match(s)
            if not m:
                raise SpiceParseError(
                    f'{s.split()[0]}: expected "Bname n+ n- V={{expr}}" or I={{expr}}',
                    line)
            expr = m.group(5).strip()
            if expr.startswith("{") and expr.endswith("}"):
                expr = expr[1:-1]
            els().append(Element(kind="B", name=m.group(1),
                                 n=[m.group(2), m.group(3)],
                                 mode=m.group(4).upper(), expr=expr.strip()))
            continue
        t = _tokenize(s)
        head = t[0]
        lower = head.lower()
        if lower.startswith("."):
            if lower == ".model":
                mtype = MODEL_TYPES.get((t[2] if len(t) > 2 else "").lower())
                if not mtype:
                    c.comments.append(f"unsupported model type {t[2] if len(t) > 2 else ''} ({t[1]})")
                    continue
                models().append(Model(name=t[1], type=mtype,
                                      params=_parse_kv(t[3:])))
            elif lower == ".subckt":
                if sub:
                    raise SpiceParseError("nested .subckt not supported", line)
                ports = [x for x in t[2:] if "=" not in x]
                sub = [t[1], ports, [], []]
            elif lower == ".ends":
                if not sub:
                    raise SpiceParseError(".ends without .subckt", line)
                subckt_defs.append(Subckt(name=sub[0], ports=sub[1],
                                          elements=sub[2], models=sub[3]))
                sub = None
            elif lower == ".op":
                c.analyses.append(Analysis(type="op"))
            elif lower == ".dc":
                c.analyses.append(Analysis(
                    type="dc", src=t[1], start=_num(t[2], line, "start"),
                    stop=_num(t[3], line, "stop"), step=_num(t[4], line, "step")))
            elif lower == ".ac":
                c.analyses.append(Analysis(
                    type="ac", start=_num(t[2], line, "fstart"),
                    stop=_num(t[3], line, "fstop"),
                    step=_num(t[1], line, "npoints")))
            elif lower == ".tran":
                pos = [x for x in t[1:] if x.lower() != "uic"]
                a = Analysis(type="tran", tstep=_num(pos[0], line, "tstep"),
                             tstop=_num(pos[1], line, "tstop"))
                if len(pos) > 2:
                    a.tstart = _num(pos[2], line, "tstart")
                if len(pos) > 3:
                    a.tmax = _num(pos[3], line, "tmax")
                a.uic = any(x.lower() == "uic" for x in t)
                c.analyses.append(a)
            elif lower in (".option", ".options", ".opt"):
                c.options.update(_parse_kv(t[1:]))
            elif lower in (".end", ".control", ".endc", ".print", ".plot",
                           ".probe", ".save", ".title"):
                pass
            else:
                c.comments.append(f"ignored {head}")
            continue

        name = head
        L = name[0].upper()
        need = lambda k: (_need(t, k, name, line))
        if L in ("R", "C", "L"):
            need(4)
            value = _num(t[3], line, f"{name} value")
            kv = _parse_kv(t[4:])
            if L == "R":
                els().append(Element(kind="R", name=name, n=t[1:3], value=value))
            else:
                els().append(Element(kind=L, name=name, n=t[1:3], value=value,
                                     ic=kv.get("ic")))
        elif L in ("V", "I"):
            need(3)
            els().append(Element(kind=L, name=name, n=t[1:3],
                                 wave=_parse_wave(t[3:], line)))
        elif L == "D":
            need(4)
            area = None
            if len(t) > 4 and "=" not in t[4] and _isnum(t[4]):
                area = parse_spice_number(t[4])
            els().append(Element(kind="D", name=name, n=t[1:3], model=t[3],
                                 area=area))
        elif L == "M":
            need(6)
            kv = _parse_kv(t[6:])
            els().append(Element(kind="M", name=name, n=t[1:5], model=t[5],
                                 w=kv.get("w"), l=kv.get("l")))
        elif L == "Q":
            need(5)
            has_sub = (len(t) >= 6 and t[4].lower() not in model_names
                       and t[5].lower() in model_names)
            model = t[5] if has_sub else t[4]
            at = t[6] if (has_sub and len(t) > 6) else (t[5] if len(t) > 5 else None)
            area = None
            if at and "=" not in at and _isnum(at):
                area = parse_spice_number(at)
            els().append(Element(kind="Q", name=name, n=t[1:4], model=model,
                                 area=area))
        elif L == "S":
            need(6)
            els().append(Element(kind="S", name=name, n=t[1:5], model=t[5],
                                 on=(t[6].lower() if len(t) > 6 else "") == "on"))
        elif L in ("E", "G"):
            need(6)
            els().append(Element(kind=L, name=name, n=t[1:5],
                                 gain=_num(t[5], line, f"{name} gain")))
        elif L == "X":
            pos = [x for x in t[1:] if "=" not in x]
            if len(pos) < 2:
                raise SpiceParseError(f"{name}: needs nodes and a subcircuit name",
                                      line)
            els().append(Element(kind="X", name=name, n=pos[:-1], subckt=pos[-1]))
        else:
            c.comments.append(f"unsupported element {name}")
    if sub:
        raise SpiceParseError(f".subckt {sub[0]} has no .ends", line)
    c.subckts = subckt_defs
    return c


def _need(t: List[str], k: int, name: str, line: int):
    if len(t) < k:
        raise SpiceParseError(f"{name}: too few fields", line)

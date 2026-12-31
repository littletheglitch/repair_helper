"""Board (+ connectivity) → SPICE Circuit. Port of src/spice/board.ts.

Honours the game state: burnt parts are open, cold joints float their pad,
reversed parts swap their pins, unpopulated footprints are omitted.
Electrical nodes are the copper islands from buildConnectivity. Boardview
values come from the board model; unmodelled ICs/connectors become hi-Z
stub subcircuits (or are omitted), keeping connectivity visible.
"""
from __future__ import annotations

import math
import re
from typing import Dict, List, Optional, Tuple

from .types import Circuit, Element, Model, Subckt, WaveDC, empty_circuit
from .units import parse_spice_number
from .devices import VT_300K
from .connectivity import Conn, pin_net

# ---------------- LED / diode models ----------------

LED_INFO = {"red": 1.8, "orange": 1.9, "yellow": 2.0, "green": 2.1,
            "blue": 3.0, "white": 3.0}

DIODE_MODEL = Model("DGEN", "D", {"is": 1e-14, "n": 1, "rs": 0.5})


def led_model(color: str) -> Model:
    vf = LED_INFO.get(color, 1.8)
    n, rs = 2, 10.0
    is_ = 1e-3 * math.exp(-(vf + 0.005 - rs * 1e-3) / (n * VT_300K))
    return Model(f"LED_{color.upper()}", "D",
                 {"is": float(f"{is_:.4g}"), "n": n, "rs": rs})


def battery_rint(v: float) -> float:
    return 8.0 if v <= 3.6 else 0.2


_GND_RE = re.compile(r"^(GND|VSS|AGND|DGND|PGND|GND_\w+|0)$", re.I)
_RAIL_RE = re.compile(r"^(PP|VCC|VDD|VBAT|VIN|VBUS|\+?\d+V\d*|P\d+V\d*)", re.I)


def _sanitize(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_.+\-/]", "_", name)
    return s or "N"


def _to_num(v, d: float) -> float:
    if v is None:
        return d
    if isinstance(v, (int, float)):
        return float(v)
    a = parse_spice_number(str(v))
    if a == a and math.isfinite(a):
        return a
    return d


def _is_gnd_name(n: str) -> bool:
    return bool(_GND_RE.match(n or ""))


# ---------------- value inference (boardview placeholders) ----------------

def _base_name(n: str) -> str:
    return re.sub(r"(_R|_RC|_CONN|_C|_F|_FILT|_L|_R\d|_BUF|_ESD)$", "", n,
                  flags=re.I)


def infer_r(a: str, b: str) -> Tuple[float, str]:
    ga, gb = _is_gnd_name(a), _is_gnd_name(b)
    ra, rb = bool(_RAIL_RE.match(a or "")), bool(_RAIL_RE.match(b or ""))
    if (ga and rb) or (gb and ra):
        return 100e3, "rail↔GND bleeder"
    if ra and rb:
        return 0.01, "rail↔rail power-path / sense"
    if ga or gb:
        other = b if ga else a
        if re.search(r"(DIV|FB)", other or "", re.I):
            return 47e3, "divider bottom"
        return 100e3, "pull-down"
    if ra or rb:
        return 100e3, "pull-up"
    if _base_name(a or "") == _base_name(b or "") or (a or "").startswith(b or " ") or (b or "").startswith(a or " "):
        return 33.0, "series termination"
    return 10e3, "signal↔signal"


def infer_c(a: str, b: str) -> Tuple[float, str]:
    ga, gb = _is_gnd_name(a), _is_gnd_name(b)
    ra, rb = bool(_RAIL_RE.match(a or "")), bool(_RAIL_RE.match(b or ""))
    if (ga and rb) or (gb and ra):
        rail = b if ga else a
        if re.search(r"(BUS|VIN|VBAT|DCIN|HV|CHGR)", rail or "", re.I):
            return 10e-6, "bulk decoupling"
        return 1e-6, "decoupling"
    if ga or gb:
        return 1e-9, "signal filter"
    return 100e-9, "AC coupling"


# ---------------- part specs ----------------

class PartSpec:
    def __init__(self, type_, value=None, dcr=None, esr=None, pins=None,
                 model=None, ports=None, spice=None, note=None):
        self.type = type_
        self.value = value
        self.dcr = dcr
        self.esr = esr
        self.pins = pins or {}
        self.model = model
        self.ports = ports
        self.spice = spice
        self.note = note


MODELED = {"resistor", "capacitor", "led", "diode", "battery", "switch",
           "fuse"}


class BoardNetlist:
    def __init__(self, circuit, net_node, ground_net, parts, report,
                 warnings):
        self.circuit = circuit
        self.net_node = net_node    # net index → node name
        self.ground_net = ground_net
        self.parts = parts          # ref → {type, device, roles}
        self.report = report
        self.warnings = warnings


def board_to_circuit(board: dict, conn: Conn, opts: Optional[dict] = None) -> BoardNetlist:
    """Convert a board + connectivity into a SPICE circuit."""
    opts = opts or {}
    library = opts.get("library") or {}
    lib_models = library.get("models") or {}
    lib_parts = library.get("parts") or {}
    circuit = empty_circuit(opts.get("title") or "pcbfix board")
    warnings: List[str] = []
    report: List[Dict] = []
    parts: Dict[str, Dict] = {}
    exclude = set(opts.get("exclude") or [])
    with_sources = opts.get("sources", True)
    diodes_open = bool(opts.get("diodesOpen"))
    do_infer = bool(opts.get("infer"))

    # --- ground net ---
    ground_net = opts.get("groundNet", -1)
    if ground_net is None:
        ground_net = -1
    if ground_net < 0:
        named = next((k for k, n in enumerate(conn.net_names)
                      if re.match(r"^GND$", n or "", re.I)), -1)
        ground_net = named if named >= 0 else next(
            (k for k, n in enumerate(conn.net_names) if _is_gnd_name(n or "")), -1)
    if ground_net < 0:
        for c in board.get("components", []):
            if (c.get("kind") == "battery"
                    and c.get("state", {}).get("populated", True)
                    and "-" in (c.get("pins") or {})):
                n = pin_net(conn, c, "-")
                if n >= 0:
                    ground_net = n
                    break
    if ground_net < 0:
        warnings.append("No GND net or supply found; node voltages are "
                        "referenced to gshunt only.")

    # --- node naming ---
    net_node: Dict[int, str] = {}
    used = {"0", "gnd"}

    def node(net: int) -> str:
        if net == ground_net:
            return "0"
        s = net_node.get(net)
        if s:
            return s
        s = _sanitize(conn.net_names[net] if net < len(conn.net_names)
                      else f"N{net}")
        if s.lower() in used:
            s = f"{s}_n{net}"
        used.add(s.lower())
        net_node[net] = s
        return s

    def floating(c: dict, what: str) -> str:
        s = _sanitize(f"NC_{c['ref']}_{what}")
        name, k = s, 1
        while name.lower() in used:
            name = f"{s}_{k}"
            k += 1
        used.add(name.lower())
        return name

    def comp_state(c: dict) -> dict:
        return c.get("state") or {}

    def role_node(c: dict, role: str) -> str:
        n = pin_net(conn, c, role)
        if n >= 0:
            return node(n)
        if comp_state(c).get("populated", True):
            from .connectivity import _role_pad_name
            pad = _role_pad_name(c, role)
            if pad is not None:
                # A cold joint with no coldOhms entry is a pure OPEN pad:
                # float it (the same fallback pad_node uses — the module
                # docstring says "cold joints float their pad"). Returning
                # None here made the solver receive a None node and crash.
                return cold_joint_node(c, pad, role) or floating(c, pad)
        return floating(c, role)

    def pad_node(c: dict, pad: str) -> str:
        idx = conn.pad_item.get(c["ref"])
        if idx:
            cold = set(comp_state(c).get("cold") or [])
            for pi, p in enumerate(c.get("pads", [])):
                if p["name"] == pad and pi not in cold:
                    return node(conn.net[idx[pi]])
        if not any(p["name"] == pad for p in c.get("pads", [])):
            warnings.append(f"{c['ref']}: library pin refers to missing pad \"{pad}\"")
        return cold_joint_node(c, pad, pad) or floating(c, pad)

    def cold_joint_node(c: dict, pad_name: str, what: str) -> Optional[str]:
        idx = conn.pad_item.get(c["ref"])
        if not idx:
            return None
        cold = comp_state(c).get("cold") or []
        cold_ohms = comp_state(c).get("coldOhms") or {}
        for pi in range(len(c.get("pads", []))):
            if c["pads"][pi]["name"] != pad_name or pi not in cold:
                continue
            ohms = cold_ohms.get(str(pi)) or cold_ohms.get(pi)
            if ohms is None or not ohms > 0:
                continue
            net = conn.net[idx[pi]]
            declared = c["pads"][pi].get("net")
            if len(conn.net_items[net]) == 1 and declared:
                alt = next((k for k, nm in enumerate(conn.net_names)
                            if nm == declared and k != net), -1)
                if alt >= 0:
                    net = alt
            term = floating(c, what)
            els.append(Element("R", el_name("R", c["ref"], f"_COLD{pi}"),
                               [term, node(net)], value=ohms,
                               note=f"{c['ref']} pad {pad_name}: cold joint {ohms} Ω"))
            return term
        return None

    def drift(c: dict) -> float:
        d = comp_state(c).get("drift")
        return d if (d and d > 0) else 1.0

    # --- element naming ---
    names: set = set()

    def el_name(letter: str, ref: str, suffix: str = "") -> str:
        base = _sanitize((ref if ref[:1].upper() == letter else letter + ref) + suffix)
        s, k = base, 1
        while s.lower() in names:
            s = f"{base}_{k}"
            k += 1
        names.add(s.lower())
        return s

    els = circuit.elements
    models: Dict[str, Model] = {}

    def use_model(m: Model) -> str:
        if m.name.lower() not in models:
            models[m.name.lower()] = m
        return m.name

    subckts: Dict[str, Subckt] = {}

    def spec_for(ref: str) -> Optional[PartSpec]:
        p = lib_parts.get(ref)
        if p:
            if isinstance(p, dict):
                return PartSpec(p.get("type"), p.get("value"), p.get("dcr"),
                                p.get("esr"), p.get("pins"), p.get("model"),
                                p.get("ports"), p.get("spice"), p.get("note"))
            return p
        for pat in library.get("patterns") or []:
            if re.search(pat["match"], ref):
                spec = pat["spec"]
                return PartSpec(spec.get("type"), spec.get("value"),
                                spec.get("dcr"), spec.get("esr"),
                                spec.get("pins"), spec.get("model"),
                                spec.get("ports"), spec.get("spice"),
                                spec.get("note"))
        return None

    def stub(c: dict, why: str):
        if opts.get("unmodeled") == "omit":
            report.append({"ref": c["ref"], "as": "omitted",
                           "source": "omitted", "note": why})
            return
        nodes: List[str] = []
        seen: set = set()
        for p in c.get("pads", []):
            nd = pad_node(c, p["name"])
            if nd == "0" or nd.lower() in seen:
                continue
            seen.add(nd.lower())
            nodes.append(nd)
        if not nodes:
            report.append({"ref": c["ref"], "as": "omitted",
                           "source": "omitted", "note": "all pins on ground"})
            return
        sname = f"HIZ{len(nodes)}"
        if sname not in subckts:
            r = opts.get("stubOhms", 100e6)
            subckts[sname] = Subckt(
                name=sname, ports=[f"p{i+1}" for i in range(len(nodes))],
                elements=[Element("R", f"R{i+1}", [f"p{i+1}", "0"], value=r)
                          for i in range(len(nodes))],
                note="High-impedance placeholder for an unmodelled "
                     f"{len(nodes)}-net part")
        els.append(Element("X", el_name("X", c["ref"]), nodes, subckt=sname,
                           note=f"{c['ref']}: {why}"))
        report.append({"ref": c["ref"], "as": sname, "source": "stub",
                       "note": why})

    from .connectivity import two_roles

    for c in board.get("components", []):
        if c["ref"] in exclude:
            continue
        st = comp_state(c)
        if not st.get("populated", True):
            report.append({"ref": c["ref"], "as": "unpopulated",
                           "source": "omitted"})
            continue

        leak = st.get("leak")
        if leak and leak.get("ohms", 0) > 0:
            pads = []
            for p in c.get("pads", []):
                if p["name"] not in pads:
                    pads.append(p["name"])
            pa = leak.get("a") or (pads[0] if pads else None)
            pb = leak.get("b") or (pads[1] if len(pads) > 1 else None)
            if pa and pb and pa != pb:
                els.append(Element("R", el_name("R", c["ref"], "_LEAK"),
                                   [pad_node(c, pa), pad_node(c, pb)],
                                   value=leak["ohms"],
                                   note=f"{c['ref']}: fault, {leak['ohms']} Ω "
                                        f"between pads {pa} and {pb}"))

        spec = spec_for(c["ref"])
        if spec:
            if st.get("burnt"):
                report.append({"ref": c["ref"], "as": "burnt (open)",
                               "source": "omitted"})
                continue
            _emit_spec(c, spec)
            continue

        kind = c.get("kind")
        if kind not in MODELED:
            if kind == "testpoint":
                continue
            stub(c, "IC (no model)" if kind == "ic" else
                 "connector" if kind == "connector" else "unknown part")
            continue
        roles = two_roles(c)
        if not roles:
            stub(c, "missing pin roles")
            continue
        a, b = role_node(c, roles[0]), role_node(c, roles[1])
        note_base = c["ref"]
        if st.get("burnt"):
            report.append({"ref": c["ref"], "as": "burnt (open)",
                           "source": "omitted"})
            parts[c["ref"]] = {"type": "fuse" if kind == "fuse" else "R",
                               "roles": roles}
            continue
        if kind == "resistor":
            if c.get("label") == "Inductor":
                dcr = max(c.get("value", 0), 1e-4)
                mid = el_name("L", c["ref"])
                mid_node = floating(c, "dcr")
                els.append(Element("L", mid, [a, mid_node], value=1e-6,
                                   note=f"{note_base} inductor, L assumed 1uH"))
                els.append(Element("R", el_name("R", c["ref"], "_DCR"),
                                   [mid_node, b], value=dcr,
                                   note=f"{note_base} DCR"))
                parts[c["ref"]] = {"type": "L", "device": mid, "roles": roles}
                report.append({"ref": c["ref"], "as": f"L 1uH + {dcr}Ω DCR",
                               "source": "inferred"})
                continue
            r = max(c.get("value", 0) * drift(c), 1e-3)
            src, why = "board", ""
            if do_infer and c.get("value") == 1000:
                na = conn.net_names[pin_net(conn, c, roles[0])] if pin_net(conn, c, roles[0]) >= 0 else ""
                nb = conn.net_names[pin_net(conn, c, roles[1])] if pin_net(conn, c, roles[1]) >= 0 else ""
                r, why = infer_r(na, nb)
                src = "inferred"
            name = el_name("R", c["ref"])
            els.append(Element("R", name, [a, b], value=r,
                               note=note_base + (f" inferred: {why}" if src == "inferred" else f" {c.get('label') or ''}")))
            parts[c["ref"]] = {"type": "R", "device": name, "roles": roles}
            report.append({"ref": c["ref"], "as": f"R {r}", "source": src,
                           "note": why})
        elif kind == "capacitor":
            v = c.get("value", 0) * drift(c)
            src, why = "board", ""
            if do_infer and abs(c.get("value", 0) - 1e-7) < 1e-12:
                na = conn.net_names[pin_net(conn, c, roles[0])] if pin_net(conn, c, roles[0]) >= 0 else ""
                nb = conn.net_names[pin_net(conn, c, roles[1])] if pin_net(conn, c, roles[1]) >= 0 else ""
                v, why = infer_c(na, nb)
                src = "inferred"
            name = el_name("C", c["ref"])
            els.append(Element("C", name, [a, b],
                               value=v if v > 0 else 1e-12,
                               note=note_base + (f" inferred: {why}" if src == "inferred" else "")))
            parts[c["ref"]] = {"type": "C", "device": name, "roles": roles}
            report.append({"ref": c["ref"], "as": f"C {v}", "source": src,
                           "note": why})
        elif kind == "fuse":
            name = el_name("R", c["ref"])
            els.append(Element("R", name, [a, b], value=0.1,
                               note=f"{note_base} fuse {c.get('value')} A (0.1 Ω cold)"))
            parts[c["ref"]] = {"type": "fuse", "device": name, "roles": roles}
            report.append({"ref": c["ref"], "as": "fuse 0.1Ω", "source": "board"})
        elif kind == "switch":
            closed = (opts.get("switches") or {}).get(
                c["ref"], bool(st.get("closed")))
            parts[c["ref"]] = {"type": "switch", "roles": roles}
            if closed:
                name = el_name("R", c["ref"])
                els.append(Element("R", name, [a, b], value=0.02,
                                   note=f"{note_base} switch closed"))
                parts[c["ref"]]["device"] = name
            elif "NC" in (c.get("pins") or {}):
                name = el_name("R", c["ref"] + "_NC")
                els.append(Element("R", name, [a, role_node(c, "NC")],
                                   value=0.02,
                                   note=f"{note_base} switch released: COM–NC"))
                parts[c["ref"]]["device"] = name
            report.append({"ref": c["ref"], "as": "switch closed (20 mΩ)" if closed else "switch open",
                           "source": "board"})
        elif kind in ("led", "diode"):
            parts[c["ref"]] = {"type": "LED" if kind == "led" else "D",
                               "roles": roles}
            if not diodes_open:
                model = use_model(led_model(c.get("color") or "red")
                                  if kind == "led" else DIODE_MODEL)
                name = el_name("D", c["ref"])
                els.append(Element("D", name, [a, b], model=model,
                                   note=note_base))
                parts[c["ref"]]["device"] = name
                report.append({"ref": c["ref"], "as": f"D {model}",
                               "source": "board"})
        elif kind == "battery":
            parts[c["ref"]] = {"type": "battery", "roles": roles}
            if with_sources:
                rint = battery_rint(c.get("value", 0))
                vname = el_name("V", c["ref"])
                mid = floating(c, "int")
                els.append(Element("R", el_name("R", c["ref"], "_RINT"),
                                   [a, mid], value=rint,
                                   note=f"{note_base} source internal resistance"))
                els.append(Element("V", vname, [mid, b],
                                   wave=WaveDC(c.get("value", 0)),
                                   note=f"{note_base} {c.get('label') or 'supply'}"))
                parts[c["ref"]]["device"] = vname
                report.append({"ref": c["ref"], "as": f"V {c.get('value')} V + {rint} Ω",
                               "source": "board"})

    def _emit_spec(c: dict, spec: PartSpec):
        def pin(role, dflt):
            return pad_node(c, (spec.pins or {}).get(role, dflt))

        note = f"{c['ref']} [library]" + (f" {spec.note}" if spec.note else "")
        t = spec.type
        if t in ("R", "short"):
            v = 1e-3 if t == "short" else _to_num(spec.value, 1e3) * drift(c)
            name = el_name("R", c["ref"])
            els.append(Element("R", name, [pin("1", "1"), pin("2", "2")],
                               value=v, note=note))
            parts[c["ref"]] = {"type": "R", "device": name, "roles": ["1", "2"]}
        elif t == "C":
            name = el_name("C", c["ref"])
            esr = _to_num(spec.esr, 0)
            a, b = pin("1", "1"), pin("2", "2")
            if esr > 0:
                mid = floating(c, "esr")
                els.append(Element("C", name, [a, mid],
                                   value=_to_num(spec.value, 1e-7) * drift(c),
                                   note=note))
                els.append(Element("R", el_name("R", c["ref"], "_ESR"),
                                   [mid, b], value=esr, note=f"{c['ref']} ESR"))
            else:
                els.append(Element("C", name, [a, b],
                                   value=_to_num(spec.value, 1e-7) * drift(c),
                                   note=note))
            parts[c["ref"]] = {"type": "C", "device": name, "roles": ["1", "2"]}
        elif t == "L":
            name = el_name("L", c["ref"])
            dcr = _to_num(spec.dcr, 0)
            b = pin("2", "2")
            if dcr > 0:
                mid = floating(c, "dcr")
                els.append(Element("L", name, [pin("1", "1"), mid],
                                   value=_to_num(spec.value, 1e-6) * drift(c),
                                   note=note))
                els.append(Element("R", el_name("R", c["ref"], "_DCR"),
                                   [mid, b], value=dcr, note=f"{c['ref']} DCR"))
            else:
                els.append(Element("L", name, [pin("1", "1"), b],
                                   value=_to_num(spec.value, 1e-6) * drift(c),
                                   note=note))
            parts[c["ref"]] = {"type": "L", "device": name, "roles": ["1", "2"]}
        elif t in ("D", "LED"):
            name = el_name("D", c["ref"])
            model = use_model(led_model(c.get("color") or "red")
                              if t == "LED" and not spec.model else DIODE_MODEL)
            if spec.model:
                model = _lib_model(spec, "D", c["ref"])
            els.append(Element("D", name,
                               [pin("A", "1") if (spec.pins or {}).get("A") else role_node(c, "A") if "A" in (c.get("pins") or {}) else pin("A", "1"),
                                pin("K", "2")],
                               model=model, note=note))
            parts[c["ref"]] = {"type": t, "device": name, "roles": ["A", "K"]}
        elif t in ("NMOS", "PMOS"):
            name = el_name("M", c["ref"])
            model = _lib_model(spec, t, c["ref"])
            s = pin("S", "3")
            els.append(Element("M", name, [pin("D", "1"), pin("G", "2"), s, s],
                               model=model, note=note))
            parts[c["ref"]] = {"type": t, "device": name, "roles": ["D", "S"]}
        elif t in ("NPN", "PNP"):
            name = el_name("Q", c["ref"])
            model = _lib_model(spec, t, c["ref"])
            els.append(Element("Q", name, [pin("C", "1"), pin("B", "2"),
                                           pin("E", "3")],
                               model=model, note=note))
            parts[c["ref"]] = {"type": t, "device": name, "roles": ["C", "E"]}
        elif t == "V":
            if with_sources:
                name = el_name("V", c["ref"])
                els.append(Element("V", name, [pin("+", "1"), pin("-", "2")],
                                   wave=WaveDC(_to_num(spec.value, 0)),
                                   note=note))
                parts[c["ref"]] = {"type": "V", "device": name,
                                   "roles": ["+", "-"]}
        elif t == "open":
            report.append({"ref": c["ref"], "as": "open", "source": "library"})
            return
        elif t == "stub":
            stub(c, spec.note or "library stub")
            return
        report.append({"ref": c["ref"], "as": spec.type, "source": "library",
                       "note": spec.note})

    def _lib_model(spec: PartSpec, fallback_type: str, ref: str) -> str:
        if isinstance(spec.model, str):
            m = lib_models.get(spec.model)
            if not m:
                warnings.append(f"{ref}: unknown library model \"{spec.model}\", using defaults")
                return use_model(Model(f"{ref}_M", fallback_type, {}))
            params = {k.lower(): v for k, v in (m.get("params") or {}).items()}
            return use_model(Model(_sanitize(spec.model), m.get("type", fallback_type), params))
        params = {k.lower(): v for k, v in (spec.model or {}).items()} \
            if isinstance(spec.model, dict) else {}
        return use_model(Model(_sanitize(f"{ref}_M"), fallback_type, params))

    circuit.models = list(models.values())
    circuit.subckts = list(subckts.values())
    circuit.analyses = opts.get("analyses") or [type("A", (), {"type": "op"})()]
    circuit.options = {"rshunt": 1e12}
    counts: Dict[str, int] = {}
    for r in report:
        counts[r["source"]] = counts.get(r["source"], 0) + 1
    circuit.comments = [
        "Generated by EDS dbspice boardview → SPICE converter "
        "(port of DEADBOARD's; ngspice compatible).",
        f"{len(els)} elements, {len(net_node)} nodes; parts by provenance: "
        + ", ".join(f"{k}={v}" for k, v in counts.items()),
    ] + (opts.get("comments") or [])
    return BoardNetlist(circuit, net_node, ground_net, parts, report, warnings)

"""The PCB side: KiCad footprints, placement, a 2-layer grid maze router
(A* with bend penalty and via cost), the copper's own connectivity, and
the board faults (solder bridges between adjacent pads, broken tracks).

Port of circuit-library-pcb.js (the router and connectivity; the Gerber /
KiCad / BOM exporters are not needed by the trainer).
"""
from __future__ import annotations

import heapq
import math
from typing import Dict, List, Optional, Tuple

from . import library as L
from .library import TYPES, pins_of, pin_nets

V2 = Tuple[float, float]

RULES = {"grid": 0.635, "clearance": 0.25, "edge": 0.5, "track": 0.4,
         "power": 0.6, "via": {"d": 0.8, "drill": 0.4}, "holeGap": 0.5}


def _pad(n, x, y, shape, w, h=None, drill=None):
    return {"n": str(n), "at": [x, y], "shape": shape,
            "size": [w, w if h is None else h], "drill": drill}


def _rect_fp(x0, y0, x1, y1):
    return {"t": "poly", "pts": [[x0, y0], [x1, y0], [x1, y1], [x0, y1],
                                 [x0, y0]]}


MOUNT = "MountingHole:MountingHole_3.2mm_M3"

FP: Dict[str, dict] = {
    "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal": {
        "pads": [_pad(1, 0, 0, "rect", 1.6, 1.6, 0.8),
                 _pad(2, 10.16, 0, "circle", 1.6, 1.6, 0.8)]},
    "Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm": {
        "pads": [_pad(1, 0, 0, "circle", 1.6, 1.6, 0.8),
                 _pad(2, 5, 0, "circle", 1.6, 1.6, 0.8)]},
    "Capacitor_THT:CP_Radial_D5.0mm_P2.00mm": {
        "pads": [_pad(1, 0, 0, "rect", 1.6, 1.6, 0.8),
                 _pad(2, 2, 0, "circle", 1.6, 1.6, 0.8)]},
    "Capacitor_THT:CP_Radial_D6.3mm_P2.50mm": {
        "pads": [_pad(1, 0, 0, "rect", 1.6, 1.6, 0.8),
                 _pad(2, 2.5, 0, "circle", 1.6, 1.6, 0.8)]},
    "Capacitor_THT:CP_Radial_D8.0mm_P3.50mm": {
        "pads": [_pad(1, 0, 0, "rect", 1.6, 1.6, 0.8),
                 _pad(2, 3.5, 0, "circle", 1.6, 1.6, 0.8)]},
    "Capacitor_THT:CP_Radial_D10.0mm_P5.00mm": {
        "pads": [_pad(1, 0, 0, "rect", 2, 2, 1),
                 _pad(2, 5, 0, "circle", 2, 2, 1)]},
    "LED_THT:LED_D5.0mm": {
        "pads": [_pad(1, 0, 0, "rect", 1.8, 1.8, 0.9),
                 _pad(2, 2.54, 0, "circle", 1.8, 1.8, 0.9)]},
    "LED_THT:LED_D3.0mm": {
        "pads": [_pad(1, 0, 0, "rect", 1.8, 1.8, 0.9),
                 _pad(2, 2.54, 0, "circle", 1.8, 1.8, 0.9)]},
    "Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal": {
        "pads": [_pad(1, 0, 0, "rect", 2.2, 2.2, 1.1),
                 _pad(2, 10.16, 0, "oval", 2.2, 2.2, 1.1)]},
    "Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal": {
        "pads": [_pad(1, 0, 0, "rect", 1.6, 1.6, 0.8),
                 _pad(2, 7.62, 0, "oval", 1.6, 1.6, 0.8)]},
    "Package_TO_SOT_THT:TO-92_Inline_Wide": {
        "pads": [_pad(1, 0, 0, "rect", 1.5, 1.5, 0.8),
                 _pad(2, 2.54, 0, "circle", 1.5, 1.5, 0.8),
                 _pad(3, 5.08, 0, "circle", 1.5, 1.5, 0.8)]},
    "Package_TO_SOT_THT:TO-220-3_Vertical": {
        "pads": [_pad(1, 0, 0, "rect", 1.905, 2, 1.1),
                 _pad(2, 2.54, 0, "oval", 1.905, 2, 1.1),
                 _pad(3, 5.08, 0, "oval", 1.905, 2, 1.1)]},
    "Package_DIP:DIP-8_W7.62mm": {
        "pads": ([_pad(i, 0, (i - 1) * 2.54,
                      "rect" if i == 1 else "oval", 1.6, 1.6, 0.8)
                  for i in (1, 2, 3, 4)]
                 + [_pad(i, 7.62, (8 - i) * 2.54, "oval", 1.6, 1.6, 0.8)
                    for i in (5, 6, 7, 8)])},
    "Package_DIP:DIP-4_W7.62mm": {
        "pads": [_pad(1, 0, 0, "rect", 1.6, 1.6, 0.8),
                 _pad(2, 0, 2.54, "oval", 1.6, 1.6, 0.8),
                 _pad(3, 7.62, 2.54, "oval", 1.6, 1.6, 0.8),
                 _pad(4, 7.62, 0, "oval", 1.6, 1.6, 0.8)]},
    "Potentiometer_THT:Potentiometer_Bourns_3296W_Vertical": {
        "pads": [_pad(1, 0, 0, "circle", 1.6, 1.6, 0.8),
                 _pad(2, 2.54, 0, "circle", 1.6, 1.6, 0.8),
                 _pad(3, 5.08, 0, "circle", 1.6, 1.6, 0.8)]},
    "Button_Switch_THT:SW_PUSH_6mm": {
        "pads": [_pad(1, 0, 0, "circle", 2, 2, 1.1),
                 _pad(1, 6.5, 0, "circle", 2, 2, 1.1),
                 _pad(2, 0, 4.5, "circle", 2, 2, 1.1),
                 _pad(2, 6.5, 4.5, "circle", 2, 2, 1.1)]},
    "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical": {
        "pads": [_pad(1, 0, 0, "rect", 1.7, 1.7, 1),
                 _pad(2, 0, 2.54, "oval", 1.7, 1.7, 1)]},
    "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical": {
        "pads": [_pad(1, 0, 0, "rect", 1.7, 1.7, 1),
                 _pad(2, 0, 2.54, "oval", 1.7, 1.7, 1),
                 _pad(3, 0, 5.08, "oval", 1.7, 1.7, 1)]},
    "Relay_THT:Relay_SPDT_SANYOU_SRD_Series_Form_C": {
        # pad 1 COM, 2 and 5 the coil, 3 NO, 4 NC
        "pads": [_pad(1, 0, 0, "circle", 3, 3, 1.3),
                 _pad(2, 1.95, 6.05, "circle", 2.5, 2.5, 1),
                 _pad(3, 14.15, 6.05, "circle", 3, 3, 1.3),
                 _pad(4, 14.2, -6, "circle", 3, 3, 1.3),
                 _pad(5, 1.95, -5.95, "circle", 2.5, 2.5, 1)]},
    MOUNT: {
        "pads": [{"n": "", "at": [0, 0], "shape": "circle",
                  "size": [3.2, 3.2], "drill": 3.2, "npth": True}]},
    "Inductor_THT:L_Radial_D8.7mm_P5.00mm_Fastron_07HCP": {
        "pads": [_pad(1, 0, 0, "circle", 2.6, 2.6, 1.3),
                 _pad(2, 5, 0, "circle", 2.6, 2.6, 1.3)]},
    "OptoDevice:R_LDR_5.1x4.3mm_P3.4mm_Vertical": {
        "pads": [_pad(1, 0, 0, "circle", 1.5, 1.5, 0.8),
                 _pad(2, 3.4, 0, "circle", 1.5, 1.5, 0.8)]},
    "Resistor_THT:R_Axial_DIN0204_L3.6mm_D1.6mm_P2.54mm_Vertical": {
        "pads": [_pad(1, 0, 0, "circle", 1.6, 1.6, 0.8),
                 _pad(2, 0, 2.54, "circle", 1.6, 1.6, 0.8)]},
}

# default footprints per part type (library TYPES[].fp)
TYPE_FP = {
    "R": "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal",
    "C": "Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm",
    "CP": "Capacitor_THT:CP_Radial_D5.0mm_P2.00mm",
    "LED": "LED_THT:LED_D5.0mm",
    "D": "Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal",
    "ZD": "Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal",
    "NPN": "Package_TO_SOT_THT:TO-92_Inline_Wide",
    "PNP": "Package_TO_SOT_THT:TO-92_Inline_Wide",
    "NMOS": "Package_TO_SOT_THT:TO-220-3_Vertical",
    "PMOS": "Package_TO_SOT_THT:TO-220-3_Vertical",
    "POT": "Potentiometer_THT:Potentiometer_Bourns_3296W_Vertical",
    "PUSH": "Button_Switch_THT:SW_PUSH_6mm",
    "NE555": "Package_DIP:DIP-8_W7.62mm",
    "OPAMP2": "Package_DIP:DIP-8_W7.62mm",
    "REG78": "Package_TO_SOT_THT:TO-220-3_Vertical",
    "LM317": "Package_TO_SOT_THT:TO-220-3_Vertical",
    "OPTO": "Package_DIP:DIP-4_W7.62mm",
    "LM386": "Package_DIP:DIP-8_W7.62mm",
    "RELAY": "Relay_THT:Relay_SPDT_SANYOU_SRD_Series_Form_C",
    "CONN": "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
    "L": "Inductor_THT:L_Radial_D8.7mm_P5.00mm_Fastron_07HCP",
    "LDR": "OptoDevice:R_LDR_5.1x4.3mm_P3.4mm_Vertical",
    "NTC": "Resistor_THT:R_Axial_DIN0204_L3.6mm_D1.6mm_P2.54mm_Vertical",
}


def footprint_of(p: dict) -> str:
    if p.get("fp"):
        return p["fp"]
    if p["type"] == "CONN" and len(pins_of(p)) == 3:
        return "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical"
    return TYPE_FP[p["type"]]


def pads_of_pin(part: dict, pin: str) -> List[str]:
    """Pad numbers of one pin (a push button's pin sits on two pads)."""
    T = TYPES[part["type"]]
    pins = pins_of(part)
    i = pins.index(pin)
    if "pads" in T and str(i + 1) in T["pads"]:
        return list(dict.fromkeys(T["pads"][str(i + 1)]))
    return [str(i + 1)]


def _r6(v: float) -> float:
    return round(v * 1e6) / 1e6


def _xform(at, deg):
    c = math.cos(math.radians(deg))
    s = math.sin(math.radians(deg))

    def T(p):
        return [_r6(at[0] + p[0] * c + p[1] * s),
                _r6(at[1] - p[0] * s + p[1] * c)]
    return T


def placement(c: dict) -> dict:
    """Footprints placed from c.pcb → {w, h, fps, pads, holes}."""
    P = c.get("pcb") or {}
    pn = pin_nets(c)
    w, h = P.get("size", [50, 40])
    fps, pads = [], []
    for part in c["parts"]:
        at = (P.get("parts") or {}).get(part["ref"])
        if not at:
            raise ValueError(f"{c['id']}: no PCB position for {part['ref']}")
        fid = footprint_of(part)
        if fid not in FP:
            raise ValueError(f"{c['id']}: {part['ref']}: no geometry for "
                             f"footprint {fid}")
        T = _xform([at[0], at[1]], at[2] or 0)
        rot90 = round((at[2] or 0) / 90) % 2 != 0
        fp_pads = []
        for pd in FP[fid]["pads"]:
            pin = net = None
            for p_ in pins_of(part):
                if pd["n"] in pads_of_pin(part, p_):
                    pin = p_
                    net = pn.get(f"{part['ref']}.{p_}")
                    break
            size = ([pd["size"][1], pd["size"][0]] if rot90
                    else list(pd["size"]))
            fp_pads.append({"kind": "pad", "n": pd["n"], "pin": pin,
                            "net": net, "ref": part["ref"], "at": T(pd["at"]),
                            "shape": pd["shape"], "size": size,
                            "drill": pd["drill"],
                            "npth": bool(pd.get("npth"))})
        fps.append({"ref": part["ref"], "at": [at[0], at[1]],
                    "rot": at[2] or 0, "pads": fp_pads})
        pads += fp_pads
    if P.get("mounting"):
        m = 3.5
        for i, (x, y) in enumerate([(m, m), (w - m, m), (m, h - m),
                                    (w - m, h - m)], 1):
            pads.append({"kind": "pad", "n": "", "pin": None, "net": None,
                         "ref": f"H{i}", "at": [x, y], "shape": "circle",
                         "size": [3.2, 3.2], "drill": 3.2, "npth": True})
    holes = [{"at": p["at"], "d": p["drill"], "npth": p["npth"]}
             for p in pads]
    return {"w": w, "h": h, "fps": fps, "pads": pads, "holes": holes}


def _net_width(c: dict, net: str) -> float:
    P = c.get("pcb") or {}
    import re
    if net in (P.get("thin") or []):
        return RULES["track"]
    if (net in (P.get("power") or [])
            or net == (c.get("ground") or "GND")
            or re.fullmatch(r"(VCC|VDD|VIN|V\+|VS|VBAT|12V|9V|5V)", net,
                            re.I)):
        return RULES["power"]
    return RULES["track"]


# ---------------- copper geometry ----------------

def _seg_pt_dist(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = dx * dx + dy * dy
    t = 0.0
    if L:
        t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _segs_cross(a, b, c, d):
    def o(p, q, r):
        v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return (v > 0) - (v < 0)
    return (o(a, b, c) * o(a, b, d) < 0
            and o(c, d, a) * o(c, d, b) < 0)


def _seg_seg_dist(a, b, c, d):
    if _segs_cross(a, b, c, d):
        return 0.0
    return min(_seg_pt_dist(a, c, d), _seg_pt_dist(b, c, d),
               _seg_pt_dist(c, a, b), _seg_pt_dist(d, a, b))


def _shape_of(o: dict):
    if o.get("_s") is not None:
        return o["_s"]
    if o["kind"] == "track":
        s = {"seg": [o["a"], o["b"]], "r": o["w"] / 2}
    elif o["kind"] == "via":
        s = {"seg": [o["at"], o["at"]], "r": o["d"] / 2}
    else:
        w, h = o["size"]
        if o["shape"] == "circle":
            s = {"seg": [o["at"], o["at"]], "r": w / 2}
        elif o["shape"] == "oval":
            r = min(w, h) / 2
            half = abs(w - h) / 2
            s = ({"seg": [[o["at"][0] - half, o["at"][1]],
                          [o["at"][0] + half, o["at"][1]]], "r": r}
                 if w > h else
                 {"seg": [[o["at"][0], o["at"][1] - half],
                          [o["at"][0], o["at"][1] + half]], "r": r})
        else:
            s = {"box": [o["at"][0] - w / 2, o["at"][1] - h / 2,
                         o["at"][0] + w / 2, o["at"][1] + h / 2]}
    o["_s"] = s
    return s


def _pt_dist(p, o) -> float:
    s = _shape_of(o)
    if "box" in s:
        x0, y0, x1, y1 = s["box"]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        dx = abs(p[0] - cx) - (x1 - x0) / 2
        dy = abs(p[1] - cy) - (y1 - y0) / 2
        return math.hypot(max(dx, 0), max(dy, 0)) + min(max(dx, dy), 0)
    return _seg_pt_dist(p, s["seg"][0], s["seg"][1]) - s["r"]


def _seg_dist(a, b, r, o) -> float:
    s = _shape_of(o)
    if "box" in s:
        x0, y0, x1, y1 = s["box"]
        if _pt_dist(a, o) <= 0 or _pt_dist(b, o) <= 0:
            return -r
        E = [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)),
             ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]
        return min(_seg_seg_dist(a, b, p, q) for p, q in E) - r
    return _seg_seg_dist(a, b, s["seg"][0], s["seg"][1]) - s["r"] - r


def _obj_layers(o):
    return [o["layer"]] if o["kind"] == "track" else ["F", "B"]


def _obj_box(o):
    s = _shape_of(o)
    if "box" in s:
        return s["box"]
    (ax, ay), (bx, by) = s["seg"]
    return [min(ax, bx) - s["r"], min(ay, by) - s["r"],
            max(ax, bx) + s["r"], max(ay, by) + s["r"]]


# ---------------- the router ----------------

class _Heap:
    def __init__(self):
        self.a = []

    def push(self, p, v):
        heapq.heappush(self.a, (p, len(self.a), v))

    def pop(self):
        return heapq.heappop(self.a)[2]

    def __len__(self):
        return len(self.a)


def route(c: dict) -> dict:
    """Route the board (rip-up and retry) → tracks/vias/unrouted."""
    B = placement(c)
    nets = [n for n in (c.get("nets") or {})
            if sum(1 for p in B["pads"] if p["net"] == n) > 1]
    P = c.get("pcb") or {}
    order = ([n for n in (P.get("order") or []) if n in nets]
             + [n for n in nets if n not in (P.get("order") or [])])

    def span(n):
        ps = [p["at"] for p in B["pads"] if p["net"] == n]
        xs = [p[0] for p in ps]
        ys = [p[1] for p in ps]
        return max(xs) - min(xs) + max(ys) - min(ys)

    if not P.get("order"):
        order.sort(key=span)
    best = None
    tried = set()
    for attempt in range(P.get("attempts", 24)):
        key = tuple(order)
        if key in tried:
            break
        tried.add(key)
        r = _route_once(c, B, order)
        if best is None or len(r["unrouted"]) < len(best["unrouted"]):
            best = dict(r, order=list(order), attempts=attempt + 1)
        if not r["unrouted"]:
            break
        order = (r["unrouted"]
                 + [n for n in order if n not in r["unrouted"]])
    best["tracks"] = _split_tees(best["tracks"])
    out = dict(B)
    out.update(best)
    return out


def _split_tees(tracks):
    out = list(tracks)
    for t in tracks:
        for p in (t["a"], t["b"]):
            i = next((k for k, u in enumerate(out)
                      if u is not t and u["net"] == t["net"]
                      and u["layer"] == t["layer"]
                      and math.hypot(p[0] - u["a"][0], p[1] - u["a"][1]) > 1e-4
                      and math.hypot(p[0] - u["b"][0], p[1] - u["b"][1]) > 1e-4
                      and _seg_pt_dist(p, u["a"], u["b"]) < 1e-4), -1)
            if i < 0:
                continue
            u = out[i]
            out[i:i + 1] = [dict(u, b=list(p)), dict(u, a=list(p))]
    return out


def _route_once(c, B, order):
    g = RULES["grid"]
    nx = int(B["w"] / g) + 1
    ny = int(B["h"] / g) + 1
    N = nx * ny
    net_id = {n: i + 1 for i, n in enumerate(c.get("nets") or {})}
    other_id = 100000

    def id_of(o):
        nonlocal other_id
        if o.get("net") is not None and o["net"] in net_id:
            return net_id[o["net"]]
        if "_id" not in o:
            other_id += 1
            o["_id"] = other_id
        return o["_id"]

    def new_field():
        return {"d1": [1e9] * N, "d2": [1e9] * N,
                "n1": [-1] * N, "n2": [-1] * N}

    F = {"F": new_field(), "B": new_field()}
    REACH = (max(RULES["power"] / 2, RULES["via"]["d"] / 2)
             + RULES["clearance"] + 0.5)
    objs = []
    bucket: Dict[str, list] = {}
    BS = 2.54

    def insert(o):
        o["_id2"] = id_of(o)
        objs.append(o)
        x0, y0, x1, y1 = _obj_box(o)
        i0, i1 = int((x0 - 1.2) // BS), int((x1 + 1.2) // BS)
        j0, j1 = int((y0 - 1.2) // BS), int((y1 + 1.2) // BS)
        for i in range(i0, i1 + 1):
            for j in range(j0, j1 + 1):
                bucket.setdefault(f"{i},{j}", []).append(o)
        gi0 = max(0, int((x0 - REACH) // g))
        gi1 = min(nx - 1, int(math.ceil((x1 + REACH) / g)))
        gj0 = max(0, int((y0 - REACH) // g))
        gj1 = min(ny - 1, int(math.ceil((y1 + REACH) / g)))
        for L in _obj_layers(o):
            f = F[L]
            for i in range(gi0, gi1 + 1):
                for j in range(gj0, gj1 + 1):
                    d = _pt_dist([i * g, j * g], o)
                    k = j * nx + i
                    idd = o["_id2"]
                    if idd == f["n1"][k]:
                        if d < f["d1"][k]:
                            f["d1"][k] = d
                    elif idd == f["n2"][k]:
                        if d < f["d2"][k]:
                            f["d2"][k] = d
                            if f["d2"][k] < f["d1"][k]:
                                f["d1"][k], f["d2"][k] = f["d2"][k], f["d1"][k]
                                f["n1"][k], f["n2"][k] = f["n2"][k], f["n1"][k]
                    elif d < f["d1"][k]:
                        f["d2"][k] = f["d1"][k]
                        f["n2"][k] = f["n1"][k]
                        f["d1"][k] = d
                        f["n1"][k] = idd
                    elif d < f["d2"][k]:
                        f["d2"][k] = d
                        f["n2"][k] = idd

    def other_dist(L, k, idd):
        f = F[L]
        return f["d1"][k] if f["n1"][k] != idd else f["d2"][k]

    for p in B["pads"]:
        insert(p)
    holes = [{"at": p["at"], "r": p["drill"] / 2} for p in B["pads"]]
    tracks, vias, unrouted = [], [], []

    def edge_ok(i, j, m):
        x, y = i * g, j * g
        return m <= x and m <= y and B["w"] - x >= m and B["h"] - y >= m

    LAY = ["B", "F"]
    COST = {"B": 1.0, "F": 1.15}
    DIRS = [(1, 0), (-1, 0), (0, 1), (0, -1),
            (1, 1), (1, -1), (-1, 1), (-1, -1)]

    def legal(L, k, idd, T):
        return other_dist(L, k, idd) >= T - 1e-9

    def move_ok(L, ka, kb, idd, hw):
        a = [(ka % nx) * g, (ka // nx) * g]
        b = [(kb % nx) * g, (kb // nx) * g]
        need = hw + RULES["clearance"]
        if (other_dist(L, ka, idd) >= need + 0.46
                and other_dist(L, kb, idd) >= need + 0.46):
            return True
        m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        lst = bucket.get(f"{int(m[0] // BS)},{int(m[1] // BS)}") or []
        for o in lst:
            if o["_id2"] == idd or L not in _obj_layers(o):
                continue
            if _seg_dist(a, b, hw, o) < RULES["clearance"] - 1e-9:
                return False
        return True

    def via_ok(k, idd, VT):
        i, j = k % nx, k // nx
        if not edge_ok(i, j, RULES["via"]["d"] / 2 + RULES["edge"]):
            return False
        if not legal("F", k, idd, VT) or not legal("B", k, idd, VT):
            return False
        p = (i * g, j * g)
        for hl in holes:
            if (math.hypot(p[0] - hl["at"][0], p[1] - hl["at"][1])
                    - hl["r"] - RULES["via"]["drill"] / 2
                    < RULES["holeGap"]):
                return False
        for v in vias:
            if (math.hypot(p[0] - v["at"][0], p[1] - v["at"][1])
                    - RULES["via"]["drill"] < RULES["holeGap"]):
                return False
        return True

    def astar(tree, targets, goal, idd, T, hw, VT):
        def hfun(k):
            x, y = (k % nx) * g, (k // nx) * g
            d = math.inf
            for p in goal:
                dx, dy = abs(p[0] - x) / g, abs(p[1] - y) / g
                d = min(d, max(dx, dy) + 0.414 * min(dx, dy))
            return d

        def S(l, k, d):
            return (k * 2 + l) * 9 + d

        gs: Dict[int, float] = {}
        prev: Dict[int, int] = {}
        heap = _Heap()
        for s in tree:
            L, k = s[0], int(s[2:])
            l = 1 if L == "F" else 0
            i, j = k % nx, k // nx
            if not edge_ok(i, j, hw + RULES["edge"]):
                continue
            st = S(l, k, 8)
            gs[st] = 0.0
            heap.push(hfun(k), st)
        it = 0
        while len(heap) and it < 400000:
            it += 1
            st = heap.pop()
            d = st % 9
            lk = (st - d) // 9
            l = lk % 2
            k = (lk - l) // 2
            L = LAY[l]
            gc = gs.get(st)
            if f"{L}:{k}" in targets and f"{L}:{k}" not in tree:
                out = []
                cur = st
                while True:
                    dd = cur % 9
                    lk2 = (cur - dd) // 9
                    l2 = lk2 % 2
                    out.append({"L": LAY[l2], "k": (lk2 - l2) // 2})
                    if cur not in prev:
                        break
                    cur = prev[cur]
                out.reverse()
                return out
            i, j = k % nx, k // nx
            for nd in range(8):
                dx, dy = DIRS[nd]
                ni, nj = i + dx, j + dy
                if ni < 0 or nj < 0 or ni >= nx or nj >= ny:
                    continue
                nk = nj * nx + ni
                if not edge_ok(ni, nj, hw + RULES["edge"]):
                    continue
                is_t = f"{L}:{nk}" in targets
                if not is_t and not legal(L, nk, idd, T):
                    continue
                if dx and dy and not (legal(L, j * nx + ni, idd, T)
                                      and legal(L, nj * nx + i, idd, T)):
                    continue
                if not move_ok(L, k, nk, idd, hw):
                    continue
                turn = 0.0
                if d != 8 and d != nd:
                    turn = 0.6 if (abs(d - nd) == 1 and d >> 2 == nd >> 2) else 0.35
                cost = gc + (1.414 if dx and dy else 1.0) * COST[L] + turn
                ns = S(l, nk, nd)
                if ns in gs and gs[ns] <= cost:
                    continue
                gs[ns] = cost
                prev[ns] = st
                heap.push(cost + hfun(nk), ns)
            ol = 1 - l
            OL = LAY[ol]
            in_pad = f"{OL}:{k}" in targets or f"{OL}:{k}" in tree
            if in_pad or via_ok(k, idd, VT):
                cost = gc + (0.5 if in_pad else 8.0)
                ns = S(ol, k, 8)
                if ns not in gs or gs[ns] > cost:
                    gs[ns] = cost
                    prev[ns] = st
                    heap.push(cost + hfun(k), ns)
        return None

    def commit(path, net, w):
        Pp = [{"L": s["L"], "x": _r6((s["k"] % nx) * g),
               "y": _r6((s["k"] // nx) * g), "k": s["k"]} for s in path]
        start = 0

        def pad_at(x, y):
            return any(p["net"] == net and _pt_dist([x, y], p) < 0
                       for p in B["pads"])

        for i in range(1, len(Pp) + 1):
            end = i == len(Pp) or Pp[i]["L"] != Pp[start]["L"]
            if not end:
                continue
            run = Pp[start:i]
            pts = [run[0]]
            for q in range(1, len(run)):
                if len(pts) >= 2:
                    a, b, cc = pts[-2], pts[-1], run[q]
                    if ((b["x"] - a["x"] > 0) - (b["x"] - a["x"] < 0)
                            == (cc["x"] - b["x"] > 0) - (cc["x"] - b["x"] < 0)
                            and (b["y"] - a["y"] > 0) - (b["y"] - a["y"] < 0)
                            == (cc["y"] - b["y"] > 0) - (cc["y"] - b["y"] < 0)
                            and abs((b["x"] - a["x"]) * (cc["y"] - b["y"])
                                    - (b["y"] - a["y"]) * (cc["x"] - b["x"]))
                            < 1e-9):
                        pts[-1] = cc
                        continue
                pts.append(run[q])
            for q in range(1, len(pts)):
                t = {"kind": "track", "layer": run[0]["L"],
                     "a": [pts[q - 1]["x"], pts[q - 1]["y"]],
                     "b": [pts[q]["x"], pts[q]["y"]], "w": w, "net": net}
                tracks.append(t)
                insert(t)
            if i < len(Pp) and not pad_at(Pp[i]["x"], Pp[i]["y"]):
                v = {"kind": "via", "at": [Pp[i]["x"], Pp[i]["y"]],
                     "d": RULES["via"]["d"], "drill": RULES["via"]["drill"],
                     "net": net}
                vias.append(v)
                insert(v)
                holes.append({"at": v["at"], "r": v["drill"] / 2})
            start = i

    for net in order:
        idd = net_id[net]
        w = _net_width(c, net)
        hw = w / 2
        T = hw + RULES["clearance"]
        vr = RULES["via"]["d"] / 2
        VT = vr + RULES["clearance"]
        pads = [p for p in B["pads"] if p["net"] == net]

        def pad_cells(p):
            out = []
            x0, y0, x1, y1 = _obj_box(p)
            for i in range(max(0, int(math.ceil(x0 / g))),
                           min(nx - 1, int(x1 // g)) + 1):
                for j in range(max(0, int(math.ceil(y0 / g))),
                               min(ny - 1, int(y1 // g)) + 1):
                    if _pt_dist([i * g, j * g], p) < -0.05:
                        out.append(j * nx + i)
            return out

        terms = [{"key": f"{p['ref']}.{p['pin']}#{i}", "pads": [p]}
                 for i, p in enumerate(pads)]
        tree = set()

        def add_term(t):
            for p in t["pads"]:
                for k in pad_cells(p):
                    tree.add(f"F:{k}")
                    tree.add(f"B:{k}")

        add_term(terms[0])
        todo = terms[1:]
        failed = False
        while todo:
            tree_pts = [int(s[2:]) for s in tree]
            bi, bd = 0, math.inf
            for ti, t in enumerate(todo):
                p = t["pads"][0]["at"]
                step = max(1, len(tree_pts) // 200)
                for q in range(0, len(tree_pts), step):
                    k = tree_pts[q]
                    d = math.hypot(p[0] - (k % nx) * g,
                                   p[1] - (k // nx) * g)
                    if d < bd:
                        bd, bi = d, ti
            t = todo.pop(bi)
            targets = set()
            for p in t["pads"]:
                for k in pad_cells(p):
                    targets.add(f"F:{k}")
                    targets.add(f"B:{k}")
            goal = [p["at"] for p in t["pads"]]
            path = astar(tree, targets, goal, idd, T, hw, VT)
            if not path:
                failed = True
                break
            commit(path, net, w)
            for s in path:
                tree.add(f"{s['L']}:{s['k']}")
            add_term(t)
        if failed:
            unrouted.append(net)
    return {"tracks": tracks, "vias": vias, "unrouted": unrouted}


# ---------------- copper connectivity ----------------

def pcb_connectivity(c: dict, R: Optional[dict] = None) -> Dict[str, str]:
    """Pins joined by copper: {pin: groupId} (union-find over objects)."""
    if R is None:
        R = route(c)
    objs = ([dict(p, kind="pad") for p in R["pads"] if not p.get("npth")]
            + [dict(t, kind="track") for t in R["tracks"]]
            + [dict(v, kind="via") for v in R["vias"]])
    parent = list(range(len(objs)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[ri] = rj

    boxes = [_obj_box(o) for o in objs]
    layers = [_obj_layers(o) for o in objs]
    for i in range(len(objs)):
        for j in range(i + 1, len(objs)):
            if not any(L in layers[j] for L in layers[i]):
                continue
            ax0, ay0, ax1, ay1 = boxes[i]
            bx0, by0, bx1, by1 = boxes[j]
            if ax0 > bx1 or bx0 > ax1 or ay0 > by1 or by0 > ay1:
                continue
            a, b = objs[i], objs[j]
            if a["kind"] == "track":
                d = _seg_dist(a["a"], a["b"], a["w"] / 2, b)
            elif b["kind"] == "track":
                d = _seg_dist(b["a"], b["b"], b["w"] / 2, a)
            elif a["kind"] == "via":
                d = _pt_dist(a["at"], b) - a["d"] / 2
            elif b["kind"] == "via":
                d = _pt_dist(b["at"], a) - b["d"] / 2
            else:
                d = _pt_dist(a["at"], b)
            if d <= 1e-6:
                union(i, j)
    out: Dict[str, int] = {}
    for i, p in enumerate(objs):
        if p["kind"] == "pad" and p.get("pin"):
            key = f"{p['ref']}.{p['pin']}"
            if key in out:
                union(out[key], i)
            out[key] = i
    return {k: find(i) for k, i in out.items()}


# ---------------- board faults ----------------

ADJ_MM = 2.6


def pcb_adjacent(c: dict, R: Optional[dict] = None) -> List[dict]:
    """Adjacent pads of different nets: [{a, b, nets, d, at}] (one per pair)."""
    if R is None:
        R = route(c)
    pads = [p for p in R["pads"] if not p.get("npth") and p.get("pin")
            and p.get("net") is not None]
    best: Dict[str, dict] = {}
    for i in range(len(pads)):
        for j in range(i + 1, len(pads)):
            a, b = pads[i], pads[j]
            if a["net"] == b["net"]:
                continue
            d = math.hypot(a["at"][0] - b["at"][0], a["at"][1] - b["at"][1])
            if d > ADJ_MM:
                continue
            key = "|".join(sorted([a["net"], b["net"]]))
            if key not in best or d < best[key]["d"]:
                best[key] = {"a": f"{a['ref']}.{a['pin']}",
                             "b": f"{b['ref']}.{b['pin']}",
                             "nets": [a["net"], b["net"]], "d": d,
                             "at": [a["at"], b["at"]]}
    return list(best.values())


def _split_off(c: dict, net: str, conn: Dict[str, int]):
    """The pins cut off from the main part of a net (or None)."""
    pins = [p for p in c["nets"][net] if p in conn]
    groups: Dict[int, list] = {}
    for p in pins:
        groups.setdefault(conn[p], []).append(p)
    if len(groups) < 2:
        return None
    parts_by_ref = {p["ref"]: p for p in c["parts"]}

    def is_source(p):
        part = parts_by_ref.get(p.split(".")[0])
        return bool(part and part["type"] == "CONN" and part.get("sim")
                    and any(k in part["sim"]
                            for k in ("dc", "dual", "sine", "pulse")))

    lists = sorted(groups.values(),
                   key=lambda l: (-any(is_source(x) for x in l), -len(l)))
    return sorted(x for l in lists[1:] for x in l)


def pcb_breaks(c: dict, R: Optional[dict] = None) -> List[dict]:
    """Broken-track candidates: each copper segment removed in turn."""
    if R is None:
        R = route(c)
    out, seen = [], set()
    for net in c.get("nets") or {}:
        pads = [p for p in R["pads"] if p["net"] == net and not p.get("npth")]
        tracks = [t for t in R["tracks"] if t["net"] == net]
        vias = [v for v in R["vias"] if v["net"] == net]
        for ti in range(len(tracks)):
            conn = pcb_connectivity(
                c, {"pads": R["pads"],
                    "tracks": tracks[:ti] + tracks[ti + 1:] + [
                        t for t in R["tracks"] if t["net"] != net],
                    "vias": R["vias"]})
            cut = _split_off(c, net, conn)
            if not cut:
                continue
            key = net + ":" + ",".join(cut)
            if key in seen:
                continue
            seen.add(key)
            out.append({"net": net, "pins": cut,
                        "at": [tracks[ti]["a"], tracks[ti]["b"]],
                        "layer": tracks[ti]["layer"]})
    return out


def board_faults(c: dict, build: str = "pcb") -> List[dict]:
    """Bridge / track faults for the PCB build (ffcore.faults' board part)."""
    from .faults import pin_label
    out = []
    if build != "pcb":
        return out       # breadboard faults need the breadboard layout
    try:
        R = route(c)
    except (ValueError, KeyError):
        return out
    for a in pcb_adjacent(c, R):
        nets = sorted(a["nets"])
        out.append({"kind": "bridge", "ref": "@board", "nets": nets,
                    "pins": [a["a"], a["b"]], "at": a["at"], "d": a["d"],
                    "desc": (f"A solder bridge joins {pin_label(c, a['a'])} "
                             f"({a['nets'][0]}) to the neighbouring pad "
                             f"{pin_label(c, a['b'])} ({a['nets'][1]}), "
                             f"{a['d']:.2f} mm apart")})
    for b in pcb_breaks(c, R):
        pins_txt = ", ".join(pin_label(c, p) for p in b["pins"])
        out.append({"kind": "track", "ref": "@board", "net": b["net"],
                    "pins": b["pins"], "at": b["at"],
                    "desc": (f"A hairline crack in a {b['net']} track cuts "
                             f"{pins_txt} off the rest of the net")})
    return out

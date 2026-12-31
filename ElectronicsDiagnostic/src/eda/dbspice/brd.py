"""Raw boardview import — OpenBoardView / TopTest / BRD2 ``.brd`` files.

A faithful Python port of the DEADBOARD web importer
(``deadboard_src/deadboard-main/src/io/brd.ts``), so the repair bench and
the case assistant accept the SAME raw files the web app reads — not only
``.pcbfix.json`` exports:

* **TopTest / OpenBoardView ``.brd``** (obfuscated with the ``23 e2 63 28``
  magic or plain text: ``str_length:`` / ``var_data:`` sections).
* **BRD2** (``BRDOUT:`` + ``NETS:`` + ``PARTS:`` + ``PINS:`` + ``NAILS:``).

A boardview carries parts, pads and net NAMES but no copper routing and no
electrical values — the importer classifies parts by refdes, sizes pads from
pin geometry (marked ``valueGuessed``), and places a bench supply (J_PWR)
between a likely positive rail and GND. The result is a plain ``pcbfix/1``
scenario dict, so everything downstream (``repair load``, ``case
boardview``, connectivity, rail commands) works unchanged.

``.tvw`` (Tebo-ICT binary) and Fritzing ``.fz`` are NOT parsed here — the
DEADBOARD web importer converts both; these give an honest error pointing
there (converting them half-way would silently mis-wire a board).
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

MIL_TO_MM = 0.0254
_MAGIC = (0x23, 0xE2, 0x63, 0x28)
_SECTION = re.compile(r"^([A-Za-z_]+):")


def _to_bytes(data) -> bytes:
    if isinstance(data, (bytes, bytearray)):
        return bytes(data)
    return data.encode("latin-1", errors="replace")


def _has_magic(u: bytes) -> bool:
    return len(u) >= 4 and all(u[i] == m for i, m in enumerate(_MAGIC))


def is_brd_data(data) -> bool:
    """Detect a .brd boardview: obfuscated or plain TopTest, or BRD2."""
    u = _to_bytes(data)[:4096]
    if _has_magic(u):
        return True
    head = u.decode("latin-1")
    t = head.lstrip()
    return (t.startswith("str_length:") or t.startswith("var_data:")
            or ("BRDOUT:" in head and "NETS:" in head))


def decode_brd_text(data) -> str:
    """Text of a .brd: the byte-rotated bitwise-NOT stream is decoded only
    when it carries the obfuscation signature; plain files pass through."""
    src = _to_bytes(data)
    if not _has_magic(src):
        return src.decode("latin-1")
    out = bytearray(len(src))
    for i, c in enumerate(src):
        if c in (0x0D, 0x0A, 0x00):
            out[i] = c
        else:
            out[i] = (~(((c >> 6) & 3) | ((c << 2) & 0xFC))) & 0xFF
    return out.decode("latin-1")


def _norm_net(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    s = raw.strip()
    if not s or s == "NC" or s.startswith("UNCONNECTED"):
        return None
    return s


def _num(v) -> float:
    try:
        f = float(v)
        return f if f == f else float("nan")   # NaN check
    except (TypeError, ValueError):
        return float("nan")


def _read_toptest(lines: List[str]) -> Dict[str, Any]:
    """TopTest / OpenBoardView .brd: Format: outline, Parts:, Pins:, Nails:."""
    outline: List[Tuple[float, float]] = []
    raw_parts: List[Tuple[str, int, int]] = []
    raw_pins: List[Dict[str, Any]] = []
    nails: List[Dict[str, Any]] = []
    sec = ""
    for line in lines:
        t = line.strip()
        if not t:
            continue
        if t.endswith(":") and re.fullmatch(r"[A-Za-z_]+:", t):
            sec = t[:-1]
            continue
        c = t.split()
        if sec == "Format":
            x, y = _num(c[0] if c else None), _num(c[1] if len(c) > 1 else None)
            if len(c) >= 2 and x == x and y == y:
                outline.append((x, y))
        elif sec == "Parts":
            if len(c) >= 3:
                try:
                    tc = int(float(c[1]))
                except ValueError:
                    tc = 0
                try:
                    ep = int(float(c[2]))
                except ValueError:
                    ep = 0
                raw_parts.append((c[0], tc, ep))
        elif sec == "Pins":
            if len(c) >= 2:
                x = _num(c[0]) or 0.0
                y = _num(c[1]) or 0.0
                raw_pins.append({"x": x, "y": y,
                                 "net": _norm_net(c[4]) if len(c) >= 5 else None})
        elif sec == "Nails":
            x = _num(c[1] if len(c) > 1 else None)
            y = _num(c[2] if len(c) > 2 else None)
            if len(c) >= 4 and x == x and y == y:
                nails.append({"x": x, "y": y,
                              "side": "F" if c[3] == "1" else "B",
                              "net": _norm_net(c[4]) if len(c) > 4 else None})
    # each part's third column is the running pin count at its last pin
    parts: List[Dict[str, Any]] = []
    prev_end = 0
    for ref, type_code, end_pin in raw_parts:
        start = prev_end
        end = min(len(raw_pins), max(start, end_pin))
        prev_end = end
        if ref == "..." or start >= end:
            continue
        parts.append({"ref": ref,
                      "side": "F" if 0 < type_code < 8 else "B",
                      "tht": False, "pins": raw_pins[start:end]})
    return {"outline": outline, "parts": parts, "nails": nails}


def _read_brd2(lines: List[str]) -> Dict[str, Any]:
    """BRD2: BRDOUT/NETS/PARTS/PINS/NAILS sections; bottom mirrored."""
    outline: List[Tuple[float, float]] = []
    nets: Dict[float, Optional[str]] = {}
    parts: List[Dict[str, Any]] = []
    pins: List[Dict[str, Any]] = []
    nails_raw: List[Dict[str, Any]] = []
    declared: Dict[str, float] = {}
    net_lines = 0
    max_x = max_y = 0.0
    sec = ""
    for line in lines:
        t = line.strip()
        if not t:
            continue
        m = _SECTION.match(t)
        if m and m.group(1).upper() in ("BRDOUT", "NETS", "PARTS", "PINS", "NAILS"):
            sec = m.group(1).upper()
            h = t[m.end():].strip().split()
            declared[sec] = _num(h[0] if h else None)
            if sec == "BRDOUT":
                max_x = _num(h[1] if len(h) > 1 else None) or 0.0
                max_y = _num(h[2] if len(h) > 2 else None) or 0.0
            continue
        c = t.split()
        if sec == "BRDOUT":
            x, y = _num(c[0] if c else None), _num(c[1] if len(c) > 1 else None)
            if x != x or y != y:
                continue
            outline.append((x, y))
            max_x, max_y = max(max_x, x), max(max_y, y)
        elif sec == "NETS":
            i = _num(c[0] if c else None)
            if i == i:
                nets[i] = _norm_net(" ".join(c[1:]))
                net_lines += 1
        elif sec == "PARTS":
            if len(c) < 7:
                continue
            parts.append({"ref": c[0],
                          "box": [_num(c[1]), _num(c[2]), _num(c[3]), _num(c[4])],
                          "first": _num(c[5]) or 0, "side": _num(c[6])})
        elif sec == "PINS":
            if len(c) < 4:
                continue
            pins.append({"x": _num(c[0]) or 0.0, "y": _num(c[1]) or 0.0,
                         "net": nets.get(_num(c[2])), "side": _num(c[3])})
        elif sec == "NAILS":
            if len(c) < 5:
                continue
            nails_raw.append({"x": _num(c[1]) or 0.0, "y": _num(c[2]) or 0.0,
                              "net": nets.get(_num(c[3])), "side": _num(c[4])})
    for k, n in (("NETS", net_lines), ("PARTS", len(parts)),
                 ("PINS", len(pins)), ("NAILS", len(nails_raw))):
        d = declared.get(k)
        if d is not None and d == d and d != n:
            raise ValueError(f"BRD2 file is incomplete: {k} declares "
                             f"{int(d)} entries, found {n}")
    out: List[Dict[str, Any]] = []
    for i, p in enumerate(parts):
        end = parts[i + 1]["first"] if i + 1 < len(parts) else len(pins)
        own = pins[max(0, int(p["first"])):min(len(pins), int(end))]
        if not own or p["ref"] == "...":
            continue
        side_n = p["side"]
        tht = True if side_n not in (1, 2) else \
            not any(q["side"] == side_n for q in own)
        box = None
        if all(v == v for v in p["box"]):
            box = ([p["box"][0], max_y - p["box"][1],
                    p["box"][2], max_y - p["box"][3]]
                   if side_n == 2 else p["box"])
        out.append({"ref": p["ref"], "side": "B" if side_n == 2 else "F",
                    "tht": tht, "box": box,
                    "pins": [{"x": q["x"],
                              "y": q["y"] if q["side"] == 1 else max_y - q["y"],
                              "net": q["net"]} for q in own]})
    nails = [{"x": n["x"], "y": n["y"] if n["side"] == 1 else max_y - n["y"],
              "side": "F" if n["side"] == 1 else "B", "net": n["net"]}
             for n in nails_raw]
    return {"outline": outline, "parts": out, "nails": nails}


# ---- classification (refdes prefix → kind; boardview carries no values) ----

def _classify(ref: str, n_pads: int, p1: str, p2: str) -> Dict[str, Any]:
    if re.match(r"^F\d", ref) and n_pads >= 2:
        return {"kind": "fuse", "value": 3.0, "pins": {"1": p1, "2": p2},
                "body": ("fuse", 0.9)}
    if re.match(r"^R(?!P)\d", ref) and n_pads >= 2:
        return {"kind": "resistor", "value": 1000,
                "pins": {"1": p1, "2": p2}, "body": ("box", 0.45)}
    if re.match(r"^L\d", ref) and n_pads >= 2:
        return {"kind": "resistor", "value": 0.05,
                "pins": {"1": p1, "2": p2}, "body": ("box", 1.4),
                "label": "Inductor"}
    if re.match(r"^(XW|SL)\d", ref):
        if n_pads >= 2:
            return {"kind": "resistor", "value": 0.01,
                    "pins": {"1": p1, "2": p2}, "body": ("box", 0.22),
                    "label": "0Ω Link"}
        return {"kind": "testpoint", "value": 0, "pins": {"1": p1},
                "body": ("pin", 0.5), "label": None}
    if re.match(r"^D\d", ref):
        if n_pads == 2:
            return {"kind": "diode", "value": 0.65,
                    "pins": {"A": p1, "K": p2}, "body": ("box", 0.65)}
        return {"kind": "ic", "value": 0, "pins": {},
                "body": ("chip", 0.8), "label": None}
    if re.match(r"^C\d", ref):
        return {"kind": "capacitor", "value": 1e-7,
                "pins": ({"1": p1, "2": p2} if n_pads >= 2 else {"1": p1}),
                "body": ("box", 0.55), "label": None}
    if re.match(r"^TP\d", ref):
        return {"kind": "testpoint", "value": 0, "pins": {"1": p1},
                "body": ("pin", 0.7), "label": None}
    if re.match(r"^[UQY]", ref):
        return {"kind": "ic", "value": 0, "pins": {},
                "body": ("chip", 0.95), "label": None}
    if re.match(r"^J", ref):
        return {"kind": "connector", "value": 0, "pins": {},
                "body": ("box", 1.8), "label": None}
    if n_pads > 2:
        return {"kind": "ic", "value": 0, "pins": {},
                "body": ("chip", 0.7), "label": None}
    return {"kind": "generic", "value": 0, "pins": {},
            "body": ("box", 0.7), "label": None}


def _round3(n: float) -> float:
    return round(n * 1000) / 1000


def parse_brd(path: str) -> Dict[str, Any]:
    """Parse a .brd file into a pcbfix/1 scenario dict (via the standard
    normalizer, so every downstream consumer works unchanged)."""
    with open(path, "rb") as f:
        data = f.read()
    txt = decode_brd_text(data)
    lines = re.split(r"\r?\n", txt)
    is_brd2 = "BRDOUT:" in txt and "NETS:" in txt
    raw = _read_brd2(lines) if is_brd2 else _read_toptest(lines)
    if not raw["parts"]:
        raise ValueError(
            "Unrecognised .brd file: no parts or pins found. Supported "
            "boardviews: TopTest / OpenBoardView .brd and BRD2.")
    return _build_boardview(raw, path, "Boardview (BRD2)" if is_brd2
                            else "Boardview (.brd)")


def _build_boardview(raw: Dict[str, Any], path: str,
                     author: str) -> Dict[str, Any]:
    import os
    outline = raw["outline"]
    all_pins = [p for part in raw["parts"] for p in part["pins"]]
    src_pts = outline if len(outline) >= 3 else \
        [(p["x"], p["y"]) for p in all_pins]
    xs = [x * MIL_TO_MM for x, _y in src_pts] or [0]
    ys = [y * MIL_TO_MM for _x, y in src_pts] or [0]
    min_x, min_y, max_x, max_y = min(xs), min(ys), max(xs), max(ys)
    margin = 2.0
    shift_x, shift_y = margin - min_x, margin - min_y
    w = max(20, round(max_x - min_x + margin * 2, 2))
    h = max(20, round(max_y - min_y + margin * 2, 2))

    def to_world(xm: float, ym: float) -> Tuple[float, float]:
        return (_round3(xm * MIL_TO_MM + shift_x),
                _round3(ym * MIL_TO_MM + shift_y))

    board: Dict[str, Any] = {"w": w, "h": h, "thickness": 1.6,
                             "components": [], "traces": [], "vias": []}
    net_pins: Dict[str, list] = {}
    cid = 0
    for part in raw["parts"]:
        ref, side = part["ref"], part["side"]
        pts = [to_world(p["x"], p["y"]) for p in part["pins"]]
        px = [p[0] for p in pts]
        py = [p[1] for p in pts]
        cx, cy = _round3((min(px) + max(px)) / 2), _round3((min(py) + max(py)) / 2)
        # pad sizing from pin geometry (boardviews carry no pad data)
        if len(pts) == 1:
            pad_d, span_w, span_h = 0.42, 0.65, 0.65
        elif len(pts) == 2:
            raw_w, raw_h = max(px) - min(px), max(py) - min(py)
            pin_span = (raw_w ** 2 + raw_h ** 2) ** 0.5
            pad_d = _round3(max(0.18, min(1.2, pin_span * 0.38)))
            perp = max(0.36, min(4.2, pin_span * 0.52))
            span_w = _round3(max(raw_w + pad_d * 1.15,
                                 perp if raw_w < 0.15 else 0.4))
            span_h = _round3(max(raw_h + pad_d * 1.15,
                                 perp if raw_h < 0.15 else 0.4))
        else:
            dists = []
            for k in range(1, len(pts)):
                d = ((pts[k][0] - pts[k - 1][0]) ** 2 +
                     (pts[k][1] - pts[k - 1][1]) ** 2) ** 0.5
                if d > 0.05:
                    dists.append(d)
            min_pin = min(dists) if dists else 1.2
            pad_d = _round3(max(0.16, min(0.68, min_pin * 0.56)))
            span_w = max(0.8, _round3((max(px) - min(px)) + pad_d * 1.25))
            span_h = max(0.8, _round3((max(py) - min(py)) + pad_d * 1.25))
        pads = []
        for pi, (x, y) in enumerate(pts):
            net = part["pins"][pi].get("net")
            if net:
                net_pins.setdefault(net, []).append(((x, y), side))
            pads.append({"name": str(pi + 1),
                         "at": [_round3(x - cx), _round3(y - cy)],
                         "size": [pad_d, pad_d], "rot": 0,
                         "shape": "rect" if pi == 0 else "circle",
                         "layers": "FB" if part.get("tht") else side,
                         "net": net})
        p1 = pads[0]["name"] if pads else "1"
        p2 = pads[1]["name"] if len(pads) > 1 else "2"
        cl = _classify(ref, len(pads), p1, p2)
        body_shape, body_z = cl["body"]
        value = cl["value"]
        cid += 1
        board["components"].append({
            "id": f"c{cid}", "ref": ref, "kind": cl["kind"],
            "value": value,
            **({"valueGuessed": True}
               if cl["kind"] in ("resistor", "capacitor", "fuse", "diode")
               else {}),
            **({"label": cl["label"]} if cl.get("label") else {}),
            "at": [cx, cy], "rot": 0, "side": side, "pads": pads,
            "pins": cl["pins"],
            "body": {"shape": body_shape, "w": span_w, "h": span_h, "z": body_z},
            "state": {"populated": True, "reversed": False,
                      "burnt": False, "cold": []},
        })
    # nails → vias (single-sided ICT test points)
    vid = 0
    for n in raw.get("nails", []):
        if not n.get("net"):
            continue
        vid += 1
        x, y = to_world(n["x"], n["y"])
        board["vias"].append({"id": f"v{vid}", "at": [x, y], "d": 0.34,
                              "drill": 0.12, "side": n["side"],
                              "net": n["net"]})
    # bench supply between a likely positive rail and GND
    gnd = net_pins.get("GND") or net_pins.get("GND_TRACED")
    pos = None
    if gnd:
        for pref in ("PPBUS", "PP3V3", "PP5V", "+5V", "+3V", "VCC", "VDD"):
            for net, lst in net_pins.items():
                if net.startswith(pref) and lst:
                    pos = (net, lst[0])
                    break
            if pos:
                break
    if pos and gnd:
        (px, py), pside = pos[1]
        (gx, gy), gside = gnd[0]
        volts = 3.3 if "3V" in pos[0] else (5.0 if "5V" in pos[0] else 8.6)
        cid += 1
        board["components"].append({
            "id": f"c{cid}", "ref": "J_PWR", "kind": "battery",
            "value": volts, "label": pos[0],
            "at": [px, py], "rot": 0, "side": pside,
            "pads": [
                {"name": "1", "at": [0, 0], "size": [0.2, 0.2], "rot": 0,
                 "shape": "circle", "layers": pside, "net": pos[0]},
                {"name": "2", "at": [_round3(gx - px), _round3(gy - py)],
                 "size": [0.2, 0.2], "rot": 0, "shape": "circle",
                 "layers": gside, "net": "GND"},
            ],
            "pins": {"+": "1", "-": "2"},
            "body": {"shape": "header", "w": 2.5, "h": 2.5, "z": 3.0},
            "state": {"populated": True, "reversed": False,
                      "burnt": False, "cold": []},
        })
    title = os.path.basename(path).rsplit(".", 1)[0]
    n_nets = len(net_pins)
    scenario = {
        "format": "pcbfix/1", "id": "brd-import",
        "meta": {
            "title": title, "author": author, "difficulty": 4,
            "description": (f"Imported {title} ({cid} components, "
                            f"{n_nets} nets) from a raw .brd boardview. "
                            "Part values are placeholders (valueGuessed) — "
                            "attach a BOM to refine them."),
            "hints": ["Net names connect the board (no copper routing in a "
                      "boardview): use 'repair net <name>' and rail list."],
        },
        "board": board, "objectives": [],
    }
    # normalize through the standard pcbfix pipeline
    from .pcbfix import parse_scenario
    return parse_scenario(json.dumps(scenario))


RAW_HINT = ("Convert it with the DEADBOARD web importer "
            "(Open the board in the DEADBOARD app → Author tab → export "
            ".pcbfix.json), then load that file here. '.brd' boardviews "
            "(TopTest / OpenBoardView / BRD2) ARE accepted directly.")


def raw_board_hint(ext: str) -> str:
    """Honest guidance for raw formats this path does not parse."""
    return (f"'.{ext}' is not directly supported by the repair bench.\n"
            f"  {RAW_HINT}")

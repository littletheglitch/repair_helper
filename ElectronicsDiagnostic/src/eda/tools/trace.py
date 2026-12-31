"""TRACE-style BoardView: render a board and search its nets.

Two sources:
  • a real .pcbfix.json scenario (the DEADBOARD demo boards — MNT Reform
    2, Antmicro Jetson Nano): parts at true coordinates, true pad→net
    mapping from real copper geometry (eda.dbspice connectivity)
  • the compact text board format (comp/net lines) for quick sketches

Renders an ASCII board map with component designators at their
coordinates, and searches a net to list every connected pin.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple


# ---------------- compact text format (legacy) ----------------

class Component:
    __slots__ = ("ref", "x", "y", "side", "pins")

    def __init__(self, ref: str, x: int, y: int, side: str = "top"):
        self.ref = ref
        self.x = x
        self.y = y
        self.side = side
        self.pins: List[Tuple[int, str]] = []


class Board:
    def __init__(self, components, nets, title=""):
        self.components = components
        self.nets = nets
        self.title = title

    def net(self, name: str) -> List[str]:
        n = name.lower()
        for k, pins in self.nets.items():
            if k.lower() == n:
                return pins
        return []

    def component(self, ref: str):
        for k, c in self.components.items():
            if k.lower() == ref.lower():
                return c
        raise KeyError(ref)


def parse(text: str) -> Board:
    comps, nets, title = {}, {}, ""
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        head = parts[0].lower()
        if head == "comp" and len(parts) >= 4:
            try:
                x, y = int(parts[2]), int(parts[3])
            except ValueError:
                continue
            comps[parts[1]] = Component(parts[1], x, y,
                                        parts[4].lower() if len(parts) > 4 else "top")
        elif head == "net" and len(parts) >= 2:
            nets[parts[1]] = parts[2:]
        elif not title and head not in ("comp", "net"):
            title = line
    for net_name, pins in nets.items():
        for pin in pins:
            m = re.match(r"^([A-Z]+\d+)\.(\d+)$", pin, re.I)
            if not m:
                continue
            ref, num = m.group(1).upper(), int(m.group(2))
            if ref in comps:
                comps[ref].pins.append((num, net_name))
    return Board(comps, nets, title)


# ---------------- pcbfix boards (real) ----------------

def load_pcbfix(path: str) -> Dict[str, Any]:
    """Load a .pcbfix.json — or a raw .brd boardview (TopTest /
    OpenBoardView / BRD2, v1.1.3) — into {board, conn, title, parts}."""
    from ..dbspice.pcbfix import load_file
    from ..dbspice.connectivity import build_connectivity
    if str(path).lower().endswith(".brd"):
        from ..dbspice import brd as BRD
        sc = BRD.parse_brd(str(path))
    else:
        sc = load_file(path)
    conn = build_connectivity(sc["board"])
    return {"board": sc["board"], "conn": conn,
            "title": sc["meta"]["title"], "scenario": sc}


def render_pcbfix(loaded: Dict[str, Any], width: int = 64,
                  height: int = 20) -> str:
    """ASCII map: parts at true (scaled) coordinates, top + bottom."""
    board = loaded["board"]
    comps = [c for c in board.get("components", [])
             if c.get("kind") in ("ic", "connector", "battery", "switch",
                                  "generic") or re.match(r"^[UQJ]\d", c["ref"])]
    comps = sorted(comps, key=lambda c: (c["at"][0], c["at"][1]))
    # keep the biggest / most spread parts so labels don't overlap
    if len(comps) > 40:
        comps = comps[::len(comps) // 40 + 1]
    if not comps:
        return "(no parts to render)"
    xs = [c["at"][0] for c in board.get("components", [])]
    ys = [c["at"][1] for c in board.get("components", [])]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span_x = max(1.0, max_x - min_x)
    span_y = max(1.0, max_y - min_y)
    grid = [["." for _ in range(width)] for _ in range(height)]
    for c in comps:
        gx = int((c["at"][0] - min_x) / span_x * (width - 10)) + 3
        gy = int((max_y - c["at"][1]) / span_y * (height - 4)) + 1
        gy = min(max(gy, 0), height - 1)
        gx = min(max(gx, 0), width - len(c["ref"]) - 1)
        grid[gy][gx] = "▣"
        row = grid[gy + 1] if gy + 1 < height else None
        if row:
            for i, ch in enumerate(c["ref"][:6]):
                if gx + i < width:
                    row[gx + i] = ch
    out = ["".join(r) for r in grid]
    header = f" TRACE · BOARDVIEW — {loaded['title'][:40]} "
    body = ["  " + "─" * width] + ["  " + ln for ln in out]
    body.append("  " + "─" * width)
    body.append(f"  {len(board.get('components', []))} parts ·"
                f" {loaded['conn'].net_count} copper islands ·"
                f" {len(board.get('traces', []))} traces")
    return header + "\n" + "\n".join(body)


def net_report_pcbfix(loaded: Dict[str, Any], name: str) -> str:
    """Every part pin on a net (real connectivity)."""
    board, conn = loaded["board"], loaded["conn"]
    target = None
    for k, nm in enumerate(conn.net_names):
        if nm.lower() == name.lower():
            target = k
            break
    if target is None:
        # partial match
        for k, nm in enumerate(conn.net_names):
            if name.lower() in nm.lower():
                target = k
                break
    if target is None:
        return f" net '{name}' not found"
    pins = []
    for i in conn.net_items[target]:
        it = conn.items[i]
        if it.kind == "pad" and it.comp:
            pad_name = _pad_name(board, it.comp, it.pi)
            pins.append(f"{it.comp}.{pad_name}")
    refs = sorted({p.split(".")[0] for p in pins})
    L = [f" TRACE · NET '{conn.net_names[target]}' — {len(pins)} pin(s)",
         "  " + "─" * 54]
    line = "  pins: "
    for p in pins[:24]:
        if len(line) > 70:
            L.append(line)
            line = "        "
        line += p + " "
    L.append(line)
    if len(pins) > 24:
        L.append(f"        … +{len(pins) - 24} more")
    L.append(f"  components: {', '.join(refs[:16])}"
             + ("…" if len(refs) > 16 else ""))
    return "\n".join(L)


def _pad_name(board, ref, pi):
    for c in board.get("components", []):
        if c["ref"] == ref and pi < len(c.get("pads", [])):
            return c["pads"][pi]["name"]
    return "?"


# ---------------- legacy render (text boards) ----------------

def render(board: Board, width: int = 50, height: int = 18) -> str:
    if not board.components:
        return "(empty board)"
    xs = [c.x for c in board.components.values()]
    ys = [c.y for c in board.components.values()]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span_x = max(1, max_x - min_x)
    span_y = max(1, max_y - min_y)
    grid = [["." for _ in range(width)] for _ in range(height)]
    labels = []
    for c in board.components.values():
        gx = int((c.x - min_x) / span_x * (width - 8)) + 2
        gy = int((c.y - min_y) / span_y * (height - 3)) + 1
        gy = min(max(gy, 0), height - 1)
        gx = min(max(gx, 0), width - len(c.ref))
        grid[gy][gx] = "▣"
        labels.append((gy, gx, c.ref))
    rows = ["".join(r) for r in grid]
    out = list(rows)
    for gy, gx, ref in labels:
        if gy + 1 < height:
            seg = list(out[gy + 1])
            for i, ch in enumerate(ref):
                if gx + i < width:
                    seg[gx + i] = ch
            out[gy + 1] = "".join(seg)
    header = f" TRACE · BOARDVIEW — {board.title or 'board'} "
    body = ["  " + ("─" * width)]
    body += ["  " + line for line in out]
    body.append("  " + ("─" * width))
    body.append(f"  {len(board.components)} components · {len(board.nets)} nets")
    return header + "\n" + "\n".join(body)


def net_report(board: Board, name: str) -> str:
    pins = board.net(name)
    if not pins:
        return f" net '{name}' not found"
    refs = sorted({re.match(r"^([A-Z]+\d+)", p, re.I).group(1).upper()
                   for p in pins if re.match(r"^([A-Z]+\d+)", p, re.I)})
    L = [f" TRACE · NET '{name.upper()}' — {len(pins)} pin(s)"]
    L.append("  " + "─" * 54)
    L.append("  pins: " + ", ".join(pins))
    L.append(f"  components: {', '.join(refs)}")
    return "\n".join(L)


def analyze(text: str, query: str = "") -> Dict[str, Any]:
    board = parse(text)
    if query:
        return {"board": board, "render": render(board),
                "report": net_report(board, query),
                "components": len(board.components), "nets": len(board.nets)}
    return {"board": board, "render": render(board), "report": render(board),
            "components": len(board.components), "nets": len(board.nets)}

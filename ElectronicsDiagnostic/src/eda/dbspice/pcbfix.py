"""pcbfix/1 scenario file loader (port of src/io/format.ts parseScenario)."""
from __future__ import annotations

import json
from typing import Dict, List, Optional


def parse_scenario(text: str) -> Dict:
    """Parse a .pcbfix.json scenario into a plain dict (python-side model)."""
    raw = json.loads(text)
    if raw.get("format") != "pcbfix/1":
        raise ValueError("Not a pcbfix/1 scenario file")
    if not raw.get("board"):
        raise ValueError("Scenario has no board")
    meta = raw.get("meta") or {}
    board = _normalize_board(raw["board"])
    objectives = [o for o in (raw.get("objectives") or [])
                  if isinstance(o, dict) and o.get("type") in ("led", "voltage")]
    sc = {
        "format": "pcbfix/1",
        "id": str(raw.get("id") or "imported"),
        "meta": {
            "title": str(meta.get("title") or "Untitled board")[:120],
            "author": str(meta.get("author") or "anonymous")[:80],
            "difficulty": min(5, max(1, round(_num(meta.get("difficulty"), 2)))),
            "description": str(meta.get("description") or "")[:4000],
            "hints": [str(h) for h in (meta.get("hints") or [])][:10],
            "par": _num(meta.get("par"), 0) if meta.get("par") is not None else None,
            "credits": (meta.get("credits") or "")[:400] or None,
            "license": (meta.get("license") or "")[:60] or None,
            "source": meta.get("source") if isinstance(meta.get("source"), str)
                      and str(meta.get("source", "")).startswith("https://") else None,
        },
        "board": board,
        "objectives": objectives,
        "solver": raw.get("solver") if raw.get("solver") in
                  ("fast", "spice", "spice-power") else None,
        "lock": raw.get("lock") if isinstance(raw.get("lock"), dict) else None,
    }
    return sc


def _num(v, d):
    if isinstance(v, (int, float)):
        return v
    return d


def _normalize_board(b: dict) -> dict:
    """Normalize a raw board dict (defaults where fields are missing)."""
    board = {
        "w": _num(b.get("w"), 50),
        "h": _num(b.get("h"), 30),
        "thickness": _num(b.get("thickness"), 1.6),
        "color": b.get("color"),
        "components": [_normalize_component(c) for c in (b.get("components") or [])],
        "traces": list(b.get("traces") or []),
        "vias": list(b.get("vias") or []),
        "blobs": list(b.get("blobs") or []),
        "jumpers": list(b.get("jumpers") or []),
        "zones": list(b.get("zones") or []),
        "silk": list(b.get("silk") or []),
        "texts": list(b.get("texts") or []),
        "nextId": _num(b.get("nextId"), 1),
        "hiddenCopperNets": [n for n in (b.get("hiddenCopperNets") or [])
                             if isinstance(n, str)],
        "estimatedPads": b.get("estimatedPads") is True,
    }
    board["nextId"] = max(board["nextId"],
                          1 + len(board["traces"]) + len(board["blobs"])
                          + len(board["jumpers"]) + len(board["components"])) + 1000
    return board


def _normalize_component(c: dict) -> dict:
    if not isinstance(c.get("ref"), str) or not isinstance(c.get("pads"), list):
        raise ValueError("Invalid component")
    st = c.get("state") or {}
    state = {
        "populated": st.get("populated", True),
        "reversed": bool(st.get("reversed")),
        "burnt": bool(st.get("burnt")),
        "cold": [x for x in (st.get("cold") or []) if isinstance(x, int)],
        "closed": bool(st.get("closed")),
    }
    if isinstance(st.get("leak"), dict) and st["leak"].get("ohms", 0) > 0:
        state["leak"] = st["leak"]
    if isinstance(st.get("drift"), (int, float)) and st["drift"] > 0:
        state["drift"] = st["drift"]
    if isinstance(st.get("coldOhms"), dict):
        state["coldOhms"] = {int(k): v for k, v in st["coldOhms"].items()}
    if isinstance(st.get("lifted"), list):
        state["lifted"] = [x for x in st["lifted"] if isinstance(x, int)]
    if isinstance(st.get("netBreak"), list):
        state["netBreak"] = [x for x in st["netBreak"] if isinstance(x, int)]
    out = dict(c)
    out["rot"] = _num(c.get("rot"), 0)
    out["side"] = "B" if c.get("side") == "B" else "F"
    out["pins"] = c.get("pins") or {}
    out["body"] = c.get("body") or {"shape": "box", "w": 2, "h": 2, "z": 1}
    out["state"] = state
    return out


def load_file(path: str) -> Dict:
    with open(path, "r", encoding="utf-8") as f:
        return parse_scenario(f.read())

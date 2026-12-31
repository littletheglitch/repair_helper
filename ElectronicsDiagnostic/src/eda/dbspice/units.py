"""SPICE number syntax: 4.7k, 10u, 1meg, 2.2p, 1e-3, 100mil, trailing unit letters ignored.

Port of src/spice/units.ts (DEADBOARD).
"""
from __future__ import annotations

import math
import re

# (suffix, multiplier) — order matters: meg/mil before m.
_SCALE = [
    ("meg", 1e6), ("mil", 25.4e-6), ("t", 1e12), ("g", 1e9), ("k", 1e3),
    ("m", 1e-3), ("u", 1e-6), ("µ", 1e-6), ("n", 1e-9), ("p", 1e-12),
    ("f", 1e-15), ("a", 1e-18),
]

_NUM_RE = re.compile(r"^([+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?)(.*)$", re.I)
_MANT_RE = re.compile(r"^([^e]*)(?:e([+-]?\d+))?$", re.I)


def parse_spice_number(s: str) -> float:
    """Parse a SPICE number. Returns NaN when `s` does not start with one."""
    m = _NUM_RE.match(s.strip())
    if not m:
        return float("nan")
    base = float(m.group(1))
    rest = m.group(2).lower()
    for suf, k in _SCALE:
        if not rest.startswith(suf):
            continue
        # Scale via a decimal exponent so "10f" is exactly 1e-14 (no binary
        # rounding from 10 * 1e-15).
        p10 = round(math.log10(k))
        if abs(10.0 ** p10 - k) / k < 1e-12:
            em = _MANT_RE.match(m.group(1))
            exp = int(em.group(2)) if em.group(2) else 0
            return float(f"{em.group(1)}e{exp + p10}")
        return base * k
    return base


_PICK = [
    (1e12, "t"), (1e9, "g"), (1e6, "meg"), (1e3, "k"), (1, ""),
    (1e-3, "m"), (1e-6, "u"), (1e-9, "n"), (1e-12, "p"), (1e-15, "f"),
]


def format_spice_number(v: float) -> str:
    """Format compactly with SPICE suffixes (ngspice-compatible: "meg" not "M")."""
    if not math.isfinite(v):
        return "1e30" if v > 0 else ("-1e30" if v < 0 else "0")
    if v == 0:
        return "0"
    a = abs(v)
    for k, suf in _PICK:
        if a >= k * 0.9999999:
            n = v / k
            return f"{float(f'{n:.6g}')}{suf}"
    return re.sub(r"\.?0+e", "e", f"{v:.5e}")

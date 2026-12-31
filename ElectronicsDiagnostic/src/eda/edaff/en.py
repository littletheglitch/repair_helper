"""Engineering notation: parse "4k7", "2.2µ", "100nF", "1M", "10mA", "3V3";
format with SI prefixes. Port of the bundle's EN object."""
from __future__ import annotations

import math

PREFIX = {"f": -15, "p": -12, "n": -9, "u": -6, "µ": -6, "μ": -6,
          "m": -3, "k": 3, "K": 3, "M": 6, "G": 9, "T": 12}
UNITS = ["Ω", "R", "F", "H", "A", "V", "W", "Hz", "s", "C"]

import re

_M1 = re.compile(r"^([+-]?\d+)([pnuµμmkKMGTRV])(\d+)([A-Za-zΩ]*)$")
_M2 = re.compile(r"^([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)([A-Za-zµμΩ]*)$")


def _is_unit(u: str) -> bool:
    return (u == "" or u in UNITS
            or re.fullmatch(r"ohms?", u, re.I) is not None
            or u.lower() == "hz")


def parse(s) -> float:
    """Parse an engineering-notation value; NaN when not a number."""
    if isinstance(s, (int, float)):
        return float(s)
    t = str("" if s is None else s).strip()
    t = re.sub(r"\s+", "", t).replace("_", "")
    if not t:
        return float("nan")
    m = _M1.match(t)
    if m and _is_unit(m.group(4)):
        mult = 0 if m.group(2) in ("R", "V") else PREFIX[m.group(2)]
        return float(f"{m.group(1)}.{m.group(3)}") * 10 ** mult
    m = _M2.match(t)
    if not m:
        return float("nan")
    num = float(m.group(1))
    suf = m.group(2)
    if suf.lower().startswith("meg"):
        return num * 1e6
    if suf == "m":
        return num * 1e-3
    if _is_unit(suf):
        return num
    if suf and suf[0] in PREFIX and _is_unit(suf[1:]):
        return num * 10 ** PREFIX[suf[0]]
    return float("nan")


_PFX = {-15: "f", -12: "p", -9: "n", -6: "µ", -3: "m", 0: "", 3: "k",
        6: "M", 9: "G", 12: "T"}


def fmt(v, unit: str = "", sig: int = 4) -> str:
    """Format a value with SI prefixes ("4.7 kΩ"; JS prints 9, not 9.0)."""
    if v is None:
        return "—"
    if isinstance(v, float) and math.isnan(v):
        return "—"
    if not math.isfinite(v):
        return ("−" if v < 0 else "") + "∞ " + unit
    if abs(v) < 1e-15:
        return f"0 {unit}".strip()
    e = math.floor(math.log10(abs(v)) / 3) * 3
    e = max(-15, min(12, e))
    mant = float(f"{v / 10 ** e:.{sig}g}")
    if abs(mant) >= 1000 and e < 12:
        e += 3
        mant = float(f"{v / 10 ** e:.{sig}g}")
    m = int(mant) if mant == int(mant) else mant
    return f"{m} {_PFX[e]}{unit}".strip()


_S = [(1e12, "T"), (1e9, "G"), (1e6, "meg"), (1e3, "k"), (1.0, ""),
      (1e-3, "m"), (1e-6, "u"), (1e-9, "n"), (1e-12, "p"), (1e-15, "f")]


def spice(v: float) -> str:
    """Compact SPICE form: 4.7k, 100n, 1meg (JS Number precision: 1u)."""
    if not math.isfinite(v):
        return str(v)
    if v == 0:
        return "0"
    for m, p in _S:
        if abs(v) >= m * 0.9999:
            n = float(f"{v / m:.6g}")
            if n == int(n) and abs(n) < 1e15:
                n = int(n)
            return f"{n}{p}"
    return str(v)

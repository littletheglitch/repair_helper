"""Handheld multimeter model. Port of src/spice/dmm.ts (DEADBOARD).

A real meter is not an ideal probe:
  • V: 10 MΩ input (loads high-impedance nodes), auto-ranged counts
  • Ω: a Thevenin test source per range; reports V_terminals / I_test, so
    junctions that conduct below V_oc, capacitors and lead/contact
    resistance all show up as on a bench
  • diode test: ~1 mA source with a compliance limit, OL above it
Deterministic: the same probe placement gives the same reading.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from .connectivity import Conn, build_connectivity
from .board import board_to_circuit
from .types import Element, WaveDC
from .engine import Engine

# ---------------- rng (faults.ts: mulberry32 + fnv1a) ----------------

def _rng(seed: int):
    a = seed & 0xFFFFFFFF

    def next_f():
        nonlocal a
        a = (a + 0x6D2B79F5) & 0xFFFFFFFF
        t = a
        t = ((t ^ (t >> 15)) * (t | 1)) & 0xFFFFFFFF
        t ^= (t + ((t ^ (t >> 7)) * (t | 61)) & 0xFFFFFFFF) & 0xFFFFFFFF
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296.0
    return next_f


def seed_of(s: str) -> int:
    h = 2166136261
    for ch in s:
        h ^= ord(ch)
        h = (h * 16777619) & 0xFFFFFFFF
    return h


def placement_rng(*keys) -> "callable":
    return _rng(seed_of("|".join(str(k) for k in keys)))


# ---------------- profile ----------------

GENERIC_DMM = {
    "name": "generic 6000-count DMM",
    "counts": 6000,
    "vInputOhms": 10e6,
    "vGainError": 0.001,
    "noiseCounts": 1,
    "ohmRanges": [
        {"fullScale": 600, "itest": 0.5e-3, "voc": 1.0},
        {"fullScale": 6e3, "itest": 0.1e-3, "voc": 1.0},
        {"fullScale": 60e3, "itest": 10e-6, "voc": 1.0},
        {"fullScale": 600e3, "itest": 1e-6, "voc": 1.0},
        {"fullScale": 6e6, "itest": 0.1e-6, "voc": 1.0},
        {"fullScale": 60e6, "itest": 10e-9, "voc": 1.0},
    ],
    "leadOhms": 0.2,
    "contactOhms": (0.02, 0.6),
    "beepOhms": 30,
    "diode": {"itest": 1e-3, "voc": 3.0, "olVolts": 2.5},
}


class Reading:
    def __init__(self, text, value=None, range_=None, beep=None, sub=None):
        self.text = text
        self.value = value
        self.range = range_
        self.beep = beep
        self.sub = sub

    def __repr__(self):
        return self.text


def _quantize(v: float, res: float) -> float:
    return round(v / res) * res


def _contact_resistance(p, r) -> float:
    a, b = p["contactOhms"]
    return math.exp(math.log(a) + r() * (math.log(b) - math.log(a)))


def _fmt_ohms(r: float, fs: float, counts: int) -> str:
    res = fs / counts
    q = _quantize(r, res)
    if fs <= 600:
        return f"{q:.1f} Ω"
    if fs <= 600e3:
        return f"{q/1e3:.1f} kΩ"
    return f"{q/1e6:.2f} MΩ"


# ---------------- solve with a meter source ----------------

def _solve_with_source(board, conn, a: int, b: int, voc: float,
                       rsrc: float, rseries: float, cancel_check=None):
    """Solve the board with the supply removed and a meter source between
    nets a (+) and b (COM). ``cancel_check`` — round-10 tracked-job hook:
    checked at every Newton iteration, abandons the solve with nothing
    partial returned."""
    nl = board_to_circuit(board, conn, {"sources": False,
                                        "unmodeled": "omit",
                                        "groundNet": b})
    na = nl.net_node.get(a)
    if not na:
        return None
    # the COM net maps to ground ("0")
    nb = nl.net_node.get(b, "0" if b == nl.ground_net else None)
    if nb is None:
        return None
    circuit = nl.circuit
    circuit.elements.append(Element("V", "V_DMM", ["dmm_oc", "0"],
                                    wave=WaveDC(voc)))
    circuit.elements.append(Element("R", "R_DMM_SRC",
                                    ["dmm_oc", "dmm_tip"], value=rsrc))
    circuit.elements.append(Element("R", "R_DMM_LEADS",
                                    ["dmm_tip", na],
                                    value=max(1e-4, rseries)))
    e = Engine(circuit, {"gshunt": 1e-12}, cancel_check=cancel_check)
    op = e.op()
    if not op.converged:
        return None
    v_tip = e.voltage(op.x, "dmm_tip")
    if v_tip is None:
        return None
    return {"vTerm": v_tip, "i": (voc - v_tip) / rsrc}


# ---------------- measurement functions ----------------

def measure_ohms(board, conn: Conn, a: int, b: int,
                 profile=None, seed=None, cancel_check=None) -> Reading:
    if cancel_check is None:
        from .. import jobs as _jobs          # round-10: tracked-job hook
        cancel_check = _jobs.current_hook()
    p = profile or GENERIC_DMM
    if a < 0 or b < 0:
        return Reading("OL", None, sub="probe not on copper")
    r = placement_rng("ohm", seed or f"{a}-{b}")
    series = p["leadOhms"] + _contact_resistance(p, r) \
        + _contact_resistance(p, r)
    if a == b:
        v = series
        return Reading(_fmt_ohms(v, 600, p["counts"]), v, "600 Ω",
                       beep=v < p["beepOhms"],
                       sub="probes on the same net (lead + contact resistance)")
    for rg in p["ohmRanges"]:
        if cancel_check is not None:
            cancel_check()          # round-10: per-range checkpoint
        rsrc = rg["voc"] / rg["itest"]
        s = _solve_with_source(board, conn, a, b, rg["voc"], rsrc, series,
                               cancel_check=cancel_check)
        if not s:
            return Reading("OL", None)
        if s["i"] <= 0:
            continue
        r_meas = s["vTerm"] / s["i"]
        if r_meas < rg["fullScale"] * 0.999:
            fs = rg["fullScale"]
            rng_txt = (f"{fs/1e6:.0f} MΩ" if fs >= 1e6 else
                       f"{fs/1e3:.0f} kΩ" if fs >= 1e3 else f"{fs:.0f} Ω")
            return Reading(_fmt_ohms(r_meas, fs, p["counts"]), r_meas,
                           rng_txt, beep=r_meas < p["beepOhms"])
    return Reading("OL", None, sub="above 60 MΩ")


def measure_diode(board, conn: Conn, a: int, b: int,
                  profile=None, seed=None, cancel_check=None) -> Reading:
    if cancel_check is None:
        from .. import jobs as _jobs          # round-10: tracked-job hook
        cancel_check = _jobs.current_hook()
    p = profile or GENERIC_DMM
    if a < 0 or b < 0:
        return Reading("OL", None)
    r = placement_rng("diode", seed or f"{a}-{b}")
    series = p["leadOhms"] + _contact_resistance(p, r) \
        + _contact_resistance(p, r)
    if a == b:
        return Reading("0.000 V", 0.0)
    rsrc = (p["diode"]["voc"] - 0.6) / p["diode"]["itest"]
    s = _solve_with_source(board, conn, a, b, p["diode"]["voc"], rsrc,
                           series, cancel_check=cancel_check)
    if not s or s["vTerm"] >= p["diode"]["olVolts"]:
        return Reading("OL", None, sub=f"open or > {p['diode']['olVolts']} V")
    v = _quantize(s["vTerm"], 0.001)
    return Reading(f"{v:.3f} V", v, beep=v < 0.05)


# ---------------- net lookup helpers ----------------

def net_of_pad(board: dict, conn: Conn, ref: str, pad_name: str) -> int:
    """Connectivity net of a part's pad (by pad name)."""
    idx = conn.pad_item.get(ref)
    if not idx:
        return -1
    c = next((x for x in board.get("components", []) if x["ref"] == ref),
             None)
    if not c:
        return -1
    cold = set((c.get("state") or {}).get("cold") or [])
    for pi, p in enumerate(c.get("pads", [])):
        if p["name"] == pad_name and pi not in cold:
            return conn.net[idx[pi]]
    return -1


def net_by_name(conn: Conn, name: str) -> int:
    for k, n in enumerate(conn.net_names):
        if n == name:
            return k
    return -1

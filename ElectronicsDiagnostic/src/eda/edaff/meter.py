"""The meter: DMM readings and the good/faulty simulations.

Port of ffcore's simulate/traceOf/statsOf/volts/resistiveEdges/
networkResistance/resistance/diodeTest/continuity/measure, plus the
pad-diff / symptom machinery the dealing rules use.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional

from .en import parse, fmt as _fmt


def fmt(v, unit="", sig=3):
    """ffcore's fmt: 3 significant digits by default."""
    return _fmt(v, unit, sig)
from .model import Model, label_of, build_netlist
from .sim import SimError, dc_op, transient
from . import library as L
from .library import pin_nets, pins_of, split_pin

FAULT_POINTS = 5
OHMS_OL = 40e6
CONT_OHMS = 30
RAW_MIN = 0.1
COST = {"volts": 1, "scope": 2, "ohms": 2, "diode": 2, "cont": 1}
MODES = {"volts": "DC volts", "scope": "Scope",
         "ohms": "Resistance (power off)", "diode": "Diode test (power off)",
         "cont": "Continuity (power off)"}


class Sim:
    """A model's simulations: DC op, transient, AC (like ffcore.simulate)."""

    def __init__(self, M: Model, max_points: Optional[int] = None):
        self.M = M
        c = M.c
        an = c.get("analysis") or {}
        tstop = parse(an.get("tstop", "10m"))
        pts = int(an.get("points", 1000))
        net = build_netlist(M)
        self.net = net
        self.op = dc_op(net)
        events = an.get("events") or []
        self.events = bool(events)
        self.tran = None
        if tstop > 0:
            self.tran = transient(
                net, tstop, tstop / pts, method=an.get("method", "trap"),
                events=events, max_points=max_points or 12 * pts + 2000,
                paced=bool(max_points))
        self._stats: Dict[str, dict] = {}
        self._node_label: Dict[str, int] = {}
        for i in range(net.nodes):
            self._node_label[net.label_of(i)] = i

    def node_of(self, label: str) -> Optional[int]:
        return self._node_label.get(label)

    def trace_of(self, label: str, from_frac: float = 0.0):
        n = self.node_of(label)
        if self.tran is None or n is None:
            return None
        t_end = self.tran["t"][-1]
        t0 = t_end * from_frac
        T, V = [], []
        for i, t in enumerate(self.tran["t"]):
            if t >= t0:
                T.append(t)
                V.append(self.tran["v"][i][n - 1] if n > 0 else 0.0)
        return {"t": T, "v": V}

    def stats_of(self, label: str) -> dict:
        if label in self._stats:
            return self._stats[label]
        n = self.node_of(label)
        if n is None:
            out = {"avg": 0.0, "min": 0.0, "max": 0.0, "pp": 0.0,
                   "freq": float("nan"), "dc": 0.0, "floating": True}
        else:
            dc = self.op.x[n - 1] if n > 0 else 0.0
            if not self.tran or self.events:
                out = {"avg": dc, "min": dc, "max": dc, "pp": 0.0,
                       "freq": float("nan"), "dc": dc}
            else:
                tr = self.trace_of(label, 0.3)
                v = tr["v"]
                s = 0.0
                for i in range(1, len(v)):
                    s += (v[i] + v[i - 1]) / 2 * (tr["t"][i] - tr["t"][i - 1])
                span = tr["t"][-1] - tr["t"][0]
                lo, hi = min(v), max(v)
                out = {"avg": s / span if span > 0 else dc,
                       "min": lo, "max": hi, "pp": hi - lo,
                       "freq": L.frequency(tr) if hi - lo > 0.2 else float("nan"),
                       "dc": dc}
        self._stats[label] = out
        return out


_good_cache: Dict[str, tuple] = {}


def good_sim(c: dict):
    """The good circuit's model and simulation (cached)."""
    if c["id"] not in _good_cache:
        from .model import model
        M = model(c)
        _good_cache[c["id"]] = (M, Sim(M))
    return _good_cache[c["id"]]


# ---------------- the meter ----------------

def volts(r: Sim, red: str, black: Optional[str]) -> float:
    a = r.stats_of(r.M.pad[red])
    b = r.stats_of(r.M.pad[black]) if black else {"avg": 0.0}
    return a["avg"] - b["avg"]


def resistive_edges(M: Model) -> List[dict]:
    """The resistive network with the power off."""
    E = []
    P = parse
    for u in M.units:
        if u.removed:
            continue

        def Lb(i):
            return label_of(M, u, i)
        if u.type == "R":
            E.append({"a": Lb(0), "b": Lb(1), "r": P(u.props["value"])})
        elif u.type == "POT":
            rt = P(u.props["value"])
            pos = min(1.0, max(0.0, float(u.props.get("pos", 0.5))))
            E.append({"a": Lb(0), "b": Lb(1), "r": max(1e-3, rt * pos)})
            E.append({"a": Lb(1), "b": Lb(2), "r": max(1e-3, rt * (1 - pos))})
        elif u.type == "SW" and str(u.props.get("closed")) != "false":
            E.append({"a": Lb(0), "b": Lb(1), "r": 1e-3})
        elif u.type == "PUSH" and str(u.props.get("pressed")) == "true":
            E.append({"a": Lb(0), "b": Lb(1), "r": 1e-3})
        elif u.type == "L":
            E.append({"a": Lb(0), "b": Lb(1), "r": 0.1})
    for e in M.extras:
        if e.type == "R":
            E.append({"a": e.labels[0], "b": e.labels[1],
                      "r": P(e.props["value"])})
    return [e for e in E if e["a"] != e["b"] and e["r"] > 0
            and math.isfinite(e["r"])]


def network_resistance(edges: List[dict], la: str, lb: str) -> float:
    """Resistance between two labels by nodal analysis (Infinity if apart)."""
    if la == lb:
        return 0.0
    parent: Dict[str, str] = {}

    def find(a):
        if a not in parent:
            parent[a] = a
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for e in edges:
        for x in (e["a"], e["b"]):
            if x not in parent:
                parent[x] = x
    for e in edges:
        ra, rb = find(e["a"]), find(e["b"])
        if ra != rb:
            parent[ra] = rb
    if find(la) != find(lb):
        return math.inf
    root0 = find(la)
    nodes = [n for n in {x for e in edges for x in (e["a"], e["b"])}
             if find(n) == root0 and n != lb]
    idx = {n: i for i, n in enumerate(nodes)}
    N = len(nodes)
    if la not in idx:
        return math.inf
    A = [[0.0] * N for _ in range(N)]
    b = [0.0] * N
    for e in edges:
        g = 1 / e["r"]
        i, j = idx.get(e["a"]), idx.get(e["b"])
        if i is None and j is None:
            continue
        if i is not None:
            A[i][i] += g
        if j is not None:
            A[j][j] += g
        if i is not None and j is not None:
            A[i][j] -= g
            A[j][i] -= g
    b[idx[la]] = 1.0
    # Gaussian elimination with partial pivoting
    for col in range(N):
        p = col
        for r2 in range(col + 1, N):
            if abs(A[r2][col]) > abs(A[p][col]):
                p = r2
        A[col], A[p] = A[p], A[col]
        b[col], b[p] = b[p], b[col]
        d = A[col][col]
        if abs(d) < 1e-300:
            continue
        for r2 in range(col + 1, N):
            f = A[r2][col] / d
            if not f:
                continue
            for k2 in range(col, N):
                A[r2][k2] -= f * A[col][k2]
            b[r2] -= f * b[col]
    x = [0.0] * N
    for i in range(N - 1, -1, -1):
        s = b[i]
        for k2 in range(i + 1, N):
            s -= A[i][k2] * x[k2]
        x[i] = s / A[i][i] if abs(A[i][i]) > 1e-300 else 0.0
    return x[idx[la]]


def resistance(M: Model, red: str, black: str) -> float:
    R = network_resistance(resistive_edges(M), M.pad[red], M.pad[black])
    return math.inf if R > OHMS_OL else R


def diode_test(M: Model, red: str, black: str) -> float:
    la, lb = M.pad[red], M.pad[black]
    if la == lb:
        return 0.0
    net = build_netlist(M, mode="diode", diode={"red": la, "black": lb})
    op = dc_op(net)
    n = net.node(la)
    v = op.x[n - 1] if n > 0 else 0.0
    return math.inf if v > 2.0 else v


def continuity(M: Model, red: str, black: str):
    R = resistance(M, red, black)
    return {"beep": R < CONT_OHMS, "ohms": R}


def measure(g: dict, spec: dict) -> dict:
    """One measurement on a game {M, r}: mode/red/black → value/text/cost."""
    mode, red, black = spec["mode"], spec["red"], spec.get("black")
    out = {"mode": mode, "red": red, "black": black, "cost": COST[mode]}
    if mode == "volts":
        out["value"] = volts(g["r"], red, black)
        out["text"] = fmt(out["value"], "V")
    elif mode == "scope":
        tr = g["r"].trace_of(g["r"].M.pad[red], 0.3)
        st = g["r"].stats_of(g["r"].M.pad[red])
        out["trace"] = tr
        out["stats"] = st
        out["value"] = st["avg"]
        if not tr:
            out["text"] = fmt(st["dc"], "V") + " (no time-varying run)"
        elif st["pp"] < 0.05:
            out["text"] = f"flat at {fmt(st['avg'], 'V')}"
        else:
            freq = f", {fmt(st['freq'], 'Hz')}" if math.isfinite(st["freq"]) else ""
            out["text"] = f"{fmt(st['min'], 'V')} … {fmt(st['max'], 'V')}{freq}"
    elif mode == "ohms":
        out["value"] = resistance(g["M"], red, black)
        out["text"] = fmt(out["value"], "Ω") if math.isfinite(out["value"]) else "OL"
    elif mode == "diode":
        out["value"] = diode_test(g["M"], red, black)
        out["text"] = fmt(out["value"], "V") if math.isfinite(out["value"]) else "OL"
    elif mode == "cont":
        c2 = continuity(g["M"], red, black)
        out["value"] = c2["ohms"]
        out["beep"] = c2["beep"]
        out["text"] = (f"beep ({fmt(c2['ohms'], 'Ω')})" if c2["beep"]
                       else "no beep")
    else:
        raise ValueError(f"unknown meter mode {mode}")
    return out


# ---------------- comparing good and faulty ----------------

def _differs(a: float, b: float, abs_: float = 0.05, rel: float = 0.03):
    return abs(a - b) > abs_ + rel * max(abs(a), abs(b))


def pad_list(c: dict) -> List[str]:
    pn = pin_nets(c)
    return [f"{p['ref']}.{pin}" for p in c["parts"]
            for pin in pins_of(p) if f"{p['ref']}.{pin}" in pn]


def _osc(x: dict) -> bool:
    return x["pp"] > 0.2


def pad_diffs(good: Sim, bad: Sim) -> List[dict]:
    out = []
    for pin in pad_list(good.M.c):
        a = good.stats_of(good.M.pad[pin])
        b = bad.stats_of(bad.M.pad[pin])
        fd = (_osc(a) and _osc(b) and math.isfinite(a["freq"])
              and math.isfinite(b["freq"])
              and abs(b["freq"] - a["freq"]) > 0.05 * a["freq"])
        if _differs(a["avg"], b["avg"]) or _differs(a["pp"], b["pp"], 0.1, 0.1) or fd:
            out.append({"pin": pin, "good": a, "bad": b})
    return out


def raw_difference(good: Sim, bad: Sim) -> float:
    """The largest plain voltage difference at any pad, DC and transient."""
    c = good.M.c
    va = lambda r, n: (r.op.x[n - 1] if n and n > 0 else 0.0)
    worst = 0.0
    seen = set()
    for pin in pad_list(c):
        na = good.node_of(good.M.pad[pin])
        nb = bad.node_of(bad.M.pad[pin])
        key = (na, nb)
        if key in seen or na is None or nb is None:
            continue
        seen.add(key)
        worst = max(worst, abs(va(good, na) - va(bad, nb)))
        if good.tran and bad.tran:
            ta, tb = good.tran["t"], bad.tran["t"]
            j = 0
            for i in range(len(ta)):
                while j < len(tb) - 1 and tb[j + 1] <= ta[i]:
                    j += 1
                ga = good.tran["v"][i][na - 1] if na > 0 else 0.0
                gb = bad.tran["v"][j][nb - 1] if nb > 0 else 0.0
                worst = max(worst, abs(ga - gb))
    return worst


def led_state(r: Sim) -> Dict[str, dict]:
    out = {}
    for u in r.M.units:
        if u.type != "LED":
            continue
        avg = peak = 0.0
        flash = float("nan")
        if u.removed:
            out[u.ref] = {"avg": 0.0, "peak": 0.0, "flash": float("nan")}
            continue
        if r.tran and not r.events:
            I = r.tran["i"].get(u.key, [])
            T = r.tran["t"]
            t0 = T[-1] * 0.5
            v, tt = [], []
            for i, x in enumerate(I):
                if T[i] >= t0:
                    v.append(max(0.0, x))
                    tt.append(T[i])
            if v:
                s = 0.0
                for i in range(1, len(v)):
                    s += (v[i] + v[i - 1]) / 2 * (tt[i] - tt[i - 1])
                span = tt[-1] - tt[0]
                avg = s / span if span > 0 else 0.0
                peak = max(v)
                if peak - min(v) > 1e-3:
                    flash = L.frequency({"t": tt, "v": v})
        else:
            from .sim import currents
            i = currents(r.net, r.op.x, {"mode": "dc"}).get(u.key) or 0.0
            avg = peak = max(0.0, i)
        out[u.ref] = {"avg": avg, "peak": peak, "flash": flash}
    return out


def symptoms(good: Sim, bad: Sim) -> List[dict]:
    """What the user would notice (LEDs, probes, failed expectations)."""
    c = good.M.c
    out = []
    lg, lb = led_state(good), led_state(bad)
    for ref in lg:
        a, b = lg[ref], lb[ref]
        on = lambda x: x["peak"] > 0.5e-3
        flashes = lambda x: math.isfinite(x["flash"])
        if not on(a):
            if on(b):
                out.append({"kind": "led",
                            "text": f"the LED {ref} lights when it should be off"})
            continue
        if not on(b):
            out.append({"kind": "led", "text": f"the LED {ref} doesn't light"})
            continue
        if flashes(a) and not flashes(b):
            out.append({"kind": "led",
                        "text": f"the LED {ref} stays on instead of "
                                f"{'flashing' if a['flash'] < 30 else 'switching'}"})
            continue
        if not flashes(a) and flashes(b) and b["flash"] < 30:
            out.append({"kind": "led", "text": f"the LED {ref} flickers"})
            continue
        if flashes(a) and flashes(b) and abs(b["flash"] - a["flash"]) > 0.1 * a["flash"]:
            word = "fast" if b["flash"] > a["flash"] else "slowly"
            extra = " — it looks steadily on" if b["flash"] > 25 else ""
            out.append({"kind": "led",
                        "text": f"the LED {ref} flashes too {word} "
                                f"({fmt(b['flash'], 'Hz', 2)} instead of "
                                f"{fmt(a['flash'], 'Hz', 2)}){extra}"})
            continue
        if b["avg"] < 0.5 * a["avg"]:
            out.append({"kind": "led", "text": f"the LED {ref} is dim"})
        elif b["avg"] > 1.6 * a["avg"]:
            out.append({"kind": "led",
                        "text": f"the LED {ref} is much brighter than it should be"})
    for pr in c.get("probes") or []:
        label = None if pr.get("at") else pr.get("net")
        a = good.stats_of(label if label is not None else good.M.pad[pr["at"]])
        b = bad.stats_of(label if label is not None else bad.M.pad[pr["at"]])
        t = None
        if _osc(a) and not _osc(b) and _swing_changed(a, b):
            t = f"the {pr['name']} signal is stuck at {fmt(b['avg'], 'V')}"
        elif not _osc(a) and _osc(b) and _swing_changed(a, b):
            t = (f"the {pr['name']} signal oscillates ({fmt(b['freq'], 'Hz', 2)})"
                 if math.isfinite(b["freq"])
                 else f"the {pr['name']} signal wanders") + " when it should be steady"
        elif (_osc(a) and math.isfinite(a["freq"]) and math.isfinite(b["freq"])
              and abs(b["freq"] - a["freq"]) > 0.05 * a["freq"]):
            t = (f"the {pr['name']} signal runs too "
                 f"{'fast' if b['freq'] > a['freq'] else 'slow'}: "
                 f"{fmt(b['freq'], 'Hz', 3)} instead of {fmt(a['freq'], 'Hz', 3)}")
        elif a["pp"] > 0.2 and _differs(a["pp"], b["pp"], 0.1, 0.15):
            t = (f"the {pr['name']} signal swings {fmt(b['pp'], 'V')} peak "
                 f"to peak instead of {fmt(a['pp'], 'V')}")
        elif _differs(a["avg"], b["avg"], 0.1, 0.05):
            t = f"the {pr['name']} reads {fmt(b['avg'], 'V')} instead of {fmt(a['avg'], 'V')}"
        if t:
            out.append({"kind": "probe", "text": t})
    cg = _safe_checks(c, good)
    cb = _safe_checks(c, bad)
    for i, e in enumerate(cb):
        if i >= len(cg) or e["ok"] or not cg[i]["ok"]:
            continue
        got = (L.fmt_expect(e, e["got"])
               if math.isfinite(e.get("got", float("nan")))
               else "nothing (no signal)")
        out.append({"kind": "expect",
                    "text": f"{e['why']}: expected "
                            f"{L.fmt_expect(e, e['value'])}, now {got}"})
    return out


def _swing_changed(a: dict, b: dict) -> bool:
    return (_osc(a) != _osc(b)) and _differs(a["pp"], b["pp"], 0.1, 0.1)


def _safe_checks(c, r):
    try:
        fake = {"net": r.net, "op": r.op, "tran": r.tran, "ac": None}
        return L.checks(c, fake)
    except Exception:
        return []


# ---------------- evaluate a fault ----------------

def evaluate(c: dict, f: dict, board_faults=None) -> dict:
    """Simulate a fault and judge it (ok = offered)."""
    G_M, G_r = good_sim(c)
    from .faults import inject
    try:
        M = inject(G_M, f)
        an = c.get("analysis") or {}
        pts = int(an.get("points", 1000))
        r = Sim(M, max_points=FAULT_POINTS * pts + 2000)
    except (SimError, ValueError, ZeroDivisionError, KeyError) as e:
        return {"ok": False, "fault": f, "error": str(e),
                "diffs": [], "symptoms": []}
    raw = raw_difference(G_r, r)
    diffs = pad_diffs(G_r, r) if raw > RAW_MIN else []
    sy = symptoms(G_r, r) if diffs else []
    return {"ok": bool(diffs) and bool(sy), "fault": f, "M": M, "r": r,
            "diffs": diffs, "symptoms": sy, "raw": raw,
            "invisible": not diffs}

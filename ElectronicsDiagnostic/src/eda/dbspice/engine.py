"""SPICE engine: elaboration (flattening subcircuits), MNA assembly and
Newton–Raphson with gmin-/source-stepping and pseudo-transient fallbacks.

Port of src/spice/engine.ts (DEADBOARD). B sources are not ported (the
engine's expr compiler is JS-specific); boards don't use them.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from .linalg import SparseMatrix, SparseLU
from .types import Circuit, Element, Model, Subckt
from .devices import (Bjt, BjtParams, Capacitor, Diode, DiodeParams,
                      ISource, Inductor, Mosfet, MosParams, Resistor, Switch,
                      SwParams, VCVS, VCCS, VSource, Ctx, DevReport)

DEFAULTS = {"reltol": 1e-3, "abstol": 1e-12, "vntol": 1e-6, "gmin": 1e-12,
            "gshunt": 0.0, "itl1": 150, "itl4": 25}


class SpiceError(Exception):
    pass


def _is_ground(n: str) -> bool:
    return n == "0" or n.lower() == "gnd"


class OpResult:
    __slots__ = ("converged", "iterations", "strategy", "nodes", "branches",
                 "devices", "singular", "x")

    def __init__(self, converged, iterations, strategy, nodes, branches,
                 devices, singular, x):
        self.converged = converged
        self.iterations = iterations
        self.strategy = strategy  # newton | gmin | source | ptran | failed
        self.nodes = nodes        # {node: V}
        self.branches = branches  # {"i(V1)": I}
        self.devices = devices    # {name: DevReport}
        self.singular = singular
        self.x = x


class Engine:
    def __init__(self, circuit: Circuit, opts: Optional[dict] = None,
                 cancel_check=None):
        o = dict(DEFAULTS)
        o.update({k: v for k, v in (circuit.options or {}).items()
                  if k in DEFAULTS})
        if circuit.options.get("rshunt", 0) and circuit.options["rshunt"] > 0:
            o["gshunt"] = 1 / circuit.options["rshunt"]
        if opts:
            o.update(opts)
        self.opts = o
        # v1.1.15 (round-10): cooperative cancellation hook for tracked
        # jobs — called at every Newton iteration so a cancel or timeout
        # abandons the solve PROMPTLY; nothing partial is ever returned
        # (the caller treats the exception as "no valid numbers").
        self.cancel_check = cancel_check
        self.circuit = circuit
        self.devices: List = []
        self.device_by_name: Dict[str, object] = {}
        self.unknown_names: List[str] = []
        self.is_voltage: List[bool] = []
        self._node_idx: Dict[str, int] = {}
        self._branch_of: Dict[str, int] = {}
        self._lu = SparseLU()
        self.x: List[float] = []
        self.warnings: List[str] = []

        models: Dict[str, Model] = {m.name.lower(): m for m in circuit.models}
        subckts: Dict[str, Subckt] = {s.name.lower(): s for s in circuit.subckts}
        self._elaborate(circuit.elements, "", {}, [models], subckts, 0)
        self.x = [0.0] * len(self.unknown_names)

    @property
    def size(self):
        return len(self.unknown_names)

    # ---------- elaboration ----------

    def _node(self, name: str) -> int:
        if _is_ground(name):
            return -1
        key = name.lower()
        k = self._node_idx.get(key)
        if k is None:
            k = len(self.unknown_names)
            self.unknown_names.append(name)
            self.is_voltage.append(True)
            self._node_idx[key] = k
        return k

    def _branch(self, elem: str) -> int:
        k = len(self.unknown_names)
        self.unknown_names.append(elem + "#branch")
        self.is_voltage.append(False)
        self._branch_of[elem.lower()] = k
        return k

    def _elaborate(self, els: List[Element], prefix: str, port_map: Dict[str, str],
                   scopes: List[Dict[str, Model]], subckts: Dict[str, Subckt],
                   depth: int) -> None:
        if depth > 30:
            raise SpiceError("Subcircuit nesting too deep (recursive .subckt?)")

        def map_node(n: str) -> str:
            if _is_ground(n):
                return "0"
            p = port_map.get(n.lower())
            if p is not None:
                return p
            return f"{prefix}.{n}" if prefix else n

        def find_model(name: str) -> Model:
            for sc in reversed(scopes):
                m = sc.get(name.lower())
                if m:
                    return m
            raise SpiceError(f'Unknown model "{name}"')

        for e in els:
            name = f"{prefix}.{e.name}" if prefix else e.name
            N = lambda i: self._node(map_node(e.n[i]))
            k = e.kind
            if k == "R":
                if e.value == 0 or not math.isfinite(e.value):
                    raise SpiceError(f"{name}: resistance must be non-zero")
                dev = Resistor(name, N(0), N(1), e.value)
            elif k == "C":
                dev = Capacitor(name, N(0), N(1), e.value, e.ic)
            elif k == "L":
                dev = Inductor(name, N(0), N(1), self._branch(name), e.value, e.ic)
            elif k == "V":
                dev = VSource(name, N(0), N(1), self._branch(name), e.wave)
            elif k == "I":
                dev = ISource(name, N(0), N(1), e.wave)
            elif k == "E":
                dev = VCVS(name, N(0), N(1), N(2), N(3), self._branch(name), e.gain)
            elif k == "G":
                dev = VCCS(name, N(0), N(1), N(2), N(3), e.gain)
            elif k == "D":
                m = find_model(e.model)
                if m.type != "D":
                    raise SpiceError(f"{name}: model {m.name} is not a diode")
                P = DiodeParams(m.params)
                a = N(0)
                ai = self._node(f"{name}#a") if P.RS > 0 else a
                dev = Diode(name, a, ai, N(1), P, e.area if e.area else 1.0)
            elif k == "M":
                m = find_model(e.model)
                if m.type not in ("NMOS", "PMOS"):
                    raise SpiceError(f"{name}: model {m.name} is not a MOSFET")
                dev = Mosfet(name, N(0), N(1), N(2), m.type == "PMOS",
                             MosParams(m.params, e.w, e.l), N(3))
            elif k == "Q":
                m = find_model(e.model)
                if m.type not in ("NPN", "PNP"):
                    raise SpiceError(f"{name}: model {m.name} is not a BJT")
                dev = Bjt(name, N(0), N(1), N(2), m.type == "PNP",
                          BjtParams(m.params), e.area if e.area else 1.0)
            elif k == "S":
                m = find_model(e.model)
                if m.type != "SW":
                    raise SpiceError(f"{name}: model {m.name} is not a switch")
                dev = Switch(name, N(0), N(1), N(2), N(3), SwParams(m.params), e.on)
            elif k == "X":
                sub = subckts.get(e.subckt.lower())
                if not sub:
                    raise SpiceError(f'{name}: unknown subcircuit "{e.subckt}"')
                if len(sub.ports) != len(e.n):
                    raise SpiceError(f"{name}: {e.subckt} expects "
                                     f"{len(sub.ports)} nodes, got {len(e.n)}")
                pm = {p.lower(): map_node(e.n[i]) for i, p in enumerate(sub.ports)}
                local = {m.name.lower(): m for m in sub.models}
                self._elaborate(sub.elements, name, pm, scopes + [local],
                                subckts, depth + 1)
                continue
            elif k == "B":
                raise SpiceError(f"{name}: behavioral sources are not supported")
            else:
                continue
            if name.lower() in self.device_by_name:
                raise SpiceError(f"Duplicate element name {name}")
            self.devices.append(dev)
            self.device_by_name[name.lower()] = dev

    # ---------- Newton ----------

    def _make_ctx(self, mode="dc", tstep=0.0, tstop=0.0) -> Ctx:
        n = self.size
        ctx = Ctx(SparseMatrix(n), [0.0] * n, self.x, mode, self.opts["gmin"])
        ctx.tstep = tstep
        ctx.tstop = tstop
        return ctx

    def _newton(self, ctx: Ctx, max_iter: int, gshunt: float,
                pt=None) -> Tuple[bool, int, List[int]]:
        n = self.size
        reltol, vntol, abstol = (self.opts["reltol"], self.opts["vntol"],
                                 self.opts["abstol"])
        singular: List[int] = []
        for it in range(1, max_iter + 1):
            if self.cancel_check is not None:
                self.cancel_check()   # raises on cancel/timeout (round-10)
            ctx.A.clear()
            ctx.b = [0.0] * n
            ctx.noncon = False
            for d in self.devices:
                d.load(ctx)
            if gshunt > 0:
                for i in range(n):
                    if self.is_voltage[i]:
                        ctx.A.add(i, i, gshunt)
            if pt is not None:
                for i in range(n):
                    if self.is_voltage[i]:
                        ctx.A.add(i, i, pt[0])
                        ctx.b[i] += pt[0] * pt[1][i]
            xn, singular = self._lu.solve(ctx.A, ctx.b)
            conv = not ctx.noncon
            for i in range(n):
                v = xn[i]
                if not math.isfinite(v):
                    return False, it, singular
                if conv:
                    tol = (reltol * max(abs(v), abs(ctx.x[i]))
                           + (vntol if self.is_voltage[i] else abstol))
                    if abs(v - ctx.x[i]) > tol:
                        conv = False
            ctx.x = xn
            self.x = xn
            if conv and it > 1:
                return True, it, singular
        return False, max_iter, singular

    def _ptran(self, ctx: Ctx, g: float, x0=None):
        """Pseudo-transient continuation: march from rest until settled."""
        ctx.x = list(x0) if x0 else [0.0] * self.size
        self.x = ctx.x
        h = 1e-6
        iters = 0
        cnode = 1e-6
        for _step in range(600):
            x_prev = ctx.x
            ctx.x = list(x_prev)
            r = self._newton(ctx, 30, g, (cnode / h, x_prev))
            iters += r[1]
            if not r[0]:
                ctx.x = x_prev
                h /= 4
                if h < 1e-14:
                    return False, iters, None
                continue
            dmax = 0.0
            for i in range(self.size):
                if self.is_voltage[i]:
                    dmax = max(dmax, abs(ctx.x[i] - x_prev[i]))
            h = min(h * 4 if r[1] <= 6 else h * 1.5 if r[1] <= 12 else h, 1e6)
            if dmax < 1e-4 and h >= 1e-2:
                fin = self._newton(ctx, self.opts["itl1"], g)
                iters += fin[1]
                if fin[0]:
                    return True, iters, fin
        return False, iters, None

    def op(self, initial=None) -> OpResult:
        """DC operating point with gmin- and source-stepping fallbacks."""
        ctx = self._make_ctx("dc")
        if initial is not None and len(initial) == self.size:
            ctx.x = list(initial)
        else:
            ctx.x = [0.0] * self.size
        self.x = ctx.x
        g = self.opts["gshunt"]
        total = 0
        r = self._newton(ctx, self.opts["itl1"], g)
        total += r[1]
        strategy = "newton"
        if not r[0] and len(self.devices) > 200:
            pt = self._ptran(ctx, g, initial)
            total += pt[1]
            if pt[0]:
                r = pt[2]
                strategy = "ptran"
        if not r[0]:
            strategy = "gmin"
            ctx.x = [0.0] * self.size
            ok = True
            gs = 1e-2
            while gs >= max(g, 1e-13):
                r = self._newton(ctx, self.opts["itl1"], max(gs, g))
                total += r[1]
                if not r[0]:
                    ok = False
                    break
                gs /= 10
            if ok:
                r = self._newton(ctx, self.opts["itl1"], g)
                total += r[1]
            if not ok or not r[0]:
                strategy = "source"
                ctx.x = [0.0] * self.size
                f, df = 0.0, 0.1
                ok = True
                while f < 1:
                    nf = min(1, f + df)
                    ctx.srcFact = nf
                    save = ctx.x
                    r = self._newton(ctx, self.opts["itl1"], g)
                    total += r[1]
                    if r[0]:
                        f = nf
                        df = min(df * 2, 0.5)
                    else:
                        ctx.x = save
                        df /= 4
                        if df < 1e-5:
                            ok = False
                            break
                ctx.srcFact = 1.0
                if not ok:
                    pt = self._ptran(ctx, g)
                    total += pt[1]
                    if pt[0]:
                        r = pt[2]
                        ok = True
                        strategy = "ptran"
                    if not ok:
                        strategy = "failed"
        for d in self.devices:
            d.accept(ctx)
        return self._op_result(ctx.x, strategy != "failed" and r[0], total,
                               strategy, r[2])

    def _op_result(self, x, converged, iterations, strategy, singular) -> OpResult:
        nodes: Dict[str, float] = {}
        branches: Dict[str, float] = {}
        for i in range(self.size):
            if self.is_voltage[i]:
                nodes[self.unknown_names[i]] = x[i]
            else:
                key = self.unknown_names[i].replace("#branch", "")
                branches[f"i({key})"] = x[i]
        devices = {d.name: d.report(x) for d in self.devices}
        return OpResult(converged, iterations, strategy, nodes, branches,
                        devices, [self.unknown_names[i] for i in singular],
                        list(x))

    def voltage(self, x: List[float], node: str) -> Optional[float]:
        if _is_ground(node):
            return 0.0
        k = self._node_idx.get(node.lower())
        return x[k] if k is not None else None

    def set_dc(self, name: str, v: Optional[float]) -> None:
        d = self.device_by_name.get(name.lower())
        if not isinstance(d, (VSource, ISource)):
            raise SpiceError(f"No independent source {name}")
        d.dc_override = v

    def has_node(self, node: str) -> bool:
        return _is_ground(node) or node.lower() in self._node_idx

    # ---------- DC sweep ----------

    def dc(self, src: str, start: float, stop: float, step: float):
        dev = self.device_by_name.get(src.lower())
        if not isinstance(dev, (VSource, ISource)):
            raise SpiceError(f".dc source {src} not found")
        if step == 0 or (stop - start > 0) != (step > 0):
            raise SpiceError(".dc: bad step")
        values: List[float] = []
        points: List[OpResult] = []
        count = math.floor((stop - start) / step + 1e-9)
        for kk in range(count + 1):
            v = start + kk * step
            dev.dc_override = v
            values.append(v)
            if kk == 0:
                points.append(self.op())
                continue
            ctx = self._make_ctx("dc")
            ctx.x = list(self.x)
            r = self._newton(ctx, self.opts["itl1"], self.opts["gshunt"])
            if not r[0]:
                points.append(self.op())
                continue
            for d in self.devices:
                d.accept(ctx)
            points.append(self._op_result(ctx.x, r[0], r[1], "newton", r[2]))
        dev.dc_override = None
        return {"src": src, "values": values, "points": points}

    # ---------- transient ----------

    def tran(self, tstep: float, tstop: float, tstart=None, tmax=None,
             uic=False, save=None, max_points=2_000_000):
        if not (tstep > 0 and tstop > 0):
            raise SpiceError(".tran needs positive tstep and tstop")
        tstart = tstart if tstart is not None else 0.0
        hmax = tmax if (tmax and tmax > 0) else min(tstep, (tstop - tstart) / 50)
        hmin = tstop * 1e-12
        ctx = self._make_ctx("tran", tstep, tstop)

        if uic:
            ctx.x = [0.0] * self.size
            self.x = ctx.x
        else:
            op = self.op()
            if not op.converged:
                return {"converged": False,
                        "message": "Operating point failed to converge",
                        "time": [], "signals": {}, "steps": 0, "rejected": 0,
                        "final": op}
            ctx.x = list(op.x)
        ctx.mode = "tran"
        for d in self.devices:
            d.init_tran(ctx, uic)

        save_idx: List[Tuple[str, int]] = []
        wanted = [s.lower() for s in (save or [])]
        for i in range(self.size):
            key = (f"v({self.unknown_names[i]})" if self.is_voltage[i]
                   else f"i({self.unknown_names[i].replace('#branch', '')})")
            if not self.is_voltage[i] and not self.unknown_names[i][:1].lower() in "vl":
                continue
            if self.is_voltage[i] and "#" in self.unknown_names[i]:
                continue
            if wanted and key.lower() not in wanted and self.unknown_names[i].lower() not in wanted:
                continue
            save_idx.append((key, i))
        signals: Dict[str, List[float]] = {k: [] for k, _ in save_idx}
        time: List[float] = []

        def record(t: float):
            if t + 1e-15 < tstart:
                return
            time.append(t)
            for k, i in save_idx:
                signals[k].append(ctx.x[i])

        record(0.0)

        bps = set()
        for d in self.devices:
            for t in d.breakpoints(tstop, tstep):
                bps.add(t)
        bps.add(tstop)
        breakpoints = sorted(bps)
        bpi = 0

        t = 0.0
        h = min(hmax, tstep) / 10
        method = "be"
        steps = 0
        rejected = 0
        while t < tstop * (1 - 1e-12):
            while (bpi < len(breakpoints)
                   and breakpoints[bpi] <= t * (1 + 1e-12) + 1e-18):
                bpi += 1
            next_bp = breakpoints[bpi] if bpi < len(breakpoints) else tstop
            hit_bp = False
            if t + h >= next_bp - hmin:
                h = next_bp - t
                hit_bp = True
            ctx.time = t + h
            ctx.h = h
            ctx.method = method
            x_prev = ctx.x
            ctx.x = list(x_prev)
            r = self._newton(ctx, self.opts["itl4"], self.opts["gshunt"])
            if not r[0]:
                rejected += 1
                ctx.x = x_prev
                self.x = x_prev
                h /= 8
                method = "be"
                if h < hmin:
                    return {"converged": False,
                            "message": f"Timestep too small at t={t:.3e}",
                            "time": time, "signals": signals, "steps": steps,
                            "rejected": rejected, "final": None}
                continue
            for d in self.devices:
                d.accept(ctx)
            t += h
            steps += 1
            record(t)
            if steps > max_points:
                return {"converged": False, "message": "Too many time points",
                        "time": time, "signals": signals, "steps": steps,
                        "rejected": rejected, "final": None}
            if hit_bp:
                method = "be"
                h = min(hmax, tstep) / 10
            else:
                method = "trap"
                if r[1] <= 4:
                    h = min(h * 2, hmax)
                elif r[1] > 12:
                    h /= 2
        final = self._op_result(ctx.x, True, 0, "newton", [])
        return {"converged": True, "time": time, "signals": signals,
                "steps": steps, "rejected": rejected, "final": final}

    # ---------- run all analyses ----------

    def run(self, analyses=None):
        analyses = analyses if analyses else self.circuit.analyses
        if not analyses:
            analyses = [type("A", (), {"type": "op"})()]
        out = []
        for a in analyses:
            if a.type == "op":
                out.append(("op", self.op()))
            elif a.type == "dc":
                out.append(("dc", self.dc(a.src, a.start, a.stop, a.step)))
            else:
                out.append(("tran", self.tran(a.tstep, a.tstop,
                                              getattr(a, "tstart", None),
                                              getattr(a, "tmax", None),
                                              getattr(a, "uic", False))))
        return out


def sample_at(time: List[float], sig: List[float], t: float) -> float:
    """Linear interpolation of a transient signal at time `t`."""
    if not time:
        return float("nan")
    if t <= time[0]:
        return sig[0]
    lo, hi = 0, len(time) - 1
    if t >= time[hi]:
        return sig[hi]
    while hi - lo > 1:
        mid = (lo + hi) >> 1
        if time[mid] <= t:
            lo = mid
        else:
            hi = mid
    f = (t - time[lo]) / (time[hi] - time[lo] or 1)
    return sig[lo] + f * (sig[hi] - sig[lo])

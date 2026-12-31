"""Device models and their MNA stamps. Unknown index -1 denotes ground.

Port of src/spice/devices.ts (DEADBOARD). Conventions follow SPICE3: KCL
rows sum currents *leaving* a node; a branch current of a V/L/E element
flows from its + node through the element to its − node.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from .linalg import SparseMatrix

VT_300K = (1.380649e-23 * 300.15) / 1.602176634e-19  # ≈ 25.86 mV
EXP_MAX = 80.0


class Ctx:
    """Newton iteration context shared by all devices."""

    __slots__ = ("A", "b", "x", "mode", "time", "h", "method", "srcFact",
                 "gmin", "noncon", "tstep", "tstop")

    def __init__(self, A: SparseMatrix, b: List[float], x: List[float],
                 mode: str = "dc", gmin: float = 1e-12):
        self.A = A
        self.b = b
        self.x = x
        self.mode = mode            # 'dc' | 'tran'
        self.time = 0.0
        self.h = 0.0
        self.method = "be"          # 'be' | 'trap'
        self.srcFact = 1.0
        self.gmin = gmin
        self.noncon = False
        self.tstep = 0.0
        self.tstop = 0.0


class DevReport:
    __slots__ = ("i", "p", "v", "extra")

    def __init__(self, i: float = 0.0, p: float = 0.0, v: float = 0.0,
                 extra: Optional[Dict[str, float]] = None):
        self.i = i
        self.p = p
        self.v = v
        self.extra = extra


def _V(x: List[float], i: int) -> float:
    return 0.0 if i < 0 else x[i]


def stamp_g(A: SparseMatrix, a: int, b: int, g: float) -> None:
    A.add(a, a, g); A.add(b, b, g); A.add(a, b, -g); A.add(b, a, -g)


def stamp_i(bv: List[float], a: int, b: int, i: float) -> None:
    """Current `i` leaving node a and entering node b."""
    if a >= 0:
        bv[a] -= i
    if b >= 0:
        bv[b] += i


def stamp_branch(A: SparseMatrix, p: int, m: int, j: int) -> None:
    A.add(p, j, 1); A.add(m, j, -1); A.add(j, p, 1); A.add(j, m, -1)


# ---------- waveforms ----------

def wave_at(w, t: float, tstep: float, tstop: float) -> float:
    kind = type(w).__name__
    if kind == "WaveDC":
        return w.v
    if kind == "WavePulse":
        tr = w.tr if w.tr > 0 else tstep
        tf = w.tf if w.tf > 0 else tstep
        pw = w.pw if w.pw > 0 else tstop
        per = w.per if w.per > 0 else math.inf
        if t < w.td:
            return w.v1
        tt = t - w.td
        if math.isfinite(per):
            tt %= per
        if tt < tr:
            return w.v1 + ((w.v2 - w.v1) * tt) / tr
        if tt < tr + pw:
            return w.v2
        if tt < tr + pw + tf:
            return w.v2 + ((w.v1 - w.v2) * (tt - tr - pw)) / tf
        return w.v1
    if kind == "WaveSin":
        if t < w.td:
            return w.vo
        tt = t - w.td
        return w.vo + w.va * math.sin(2 * math.pi * w.freq * tt) * math.exp(-tt * w.theta)
    if kind == "WavePwl":
        p = w.pts
        if not p:
            return 0.0
        if t <= p[0][0]:
            return p[0][1]
        for i in range(1, len(p)):
            if t <= p[i][0]:
                t0, v0 = p[i - 1]
                t1, v1 = p[i]
                return v1 if t1 == t0 else v0 + ((v1 - v0) * (t - t0)) / (t1 - t0)
        return p[-1][1]
    return 0.0


def wave_breakpoints(w, tstop: float, tstep: float) -> List[float]:
    out: List[float] = []
    kind = type(w).__name__
    if kind == "WavePulse":
        tr = w.tr if w.tr > 0 else tstep
        tf = w.tf if w.tf > 0 else tstep
        pw = w.pw if w.pw > 0 else tstop
        per = w.per if w.per > 0 else math.inf
        base = w.td
        while base < tstop and len(out) < 40000:
            out += [base, base + tr, base + tr + pw, base + tr + pw + tf]
            if not math.isfinite(per):
                break
            base += per
    elif kind == "WavePwl":
        out += [t for t, _ in w.pts]
    elif kind == "WaveSin" and w.td > 0:
        out.append(w.td)
    return [t for t in out if 0 < t < tstop]


# ---------- device base ----------

class Device:
    def __init__(self, name: str):
        self.name = name

    def load(self, ctx: Ctx) -> None: pass
    def accept(self, ctx: Ctx) -> None: pass
    def init_tran(self, ctx: Ctx, uic: bool) -> None: pass
    def breakpoints(self, tstop: float, tstep: float) -> List[float]: return []
    def report(self, x: List[float]) -> DevReport: return DevReport()


# ---------- linear elements ----------

class Resistor(Device):
    def __init__(self, name, a, b, r):
        super().__init__(name)
        self.a, self.b, self.r = a, b, r

    def load(self, ctx):
        stamp_g(ctx.A, self.a, self.b, 1.0 / self.r)

    def report(self, x):
        v = _V(x, self.a) - _V(x, self.b)
        i = v / self.r
        return DevReport(i=i, p=v * i, v=v)


class Capacitor(Device):
    def __init__(self, name, a, b, c, ic=None):
        super().__init__(name)
        self.a, self.b, self.c, self.ic = a, b, c, ic
        self.v_prev = 0.0
        self.i_prev = 0.0
        self.i_now = 0.0

    def load(self, ctx):
        if ctx.mode != "tran" or self.c == 0:
            return
        geq = (2 * self.c) / ctx.h if ctx.method == "trap" else self.c / ctx.h
        ieq = (-geq * self.v_prev - self.i_prev if ctx.method == "trap"
               else -geq * self.v_prev)
        stamp_g(ctx.A, self.a, self.b, geq)
        stamp_i(ctx.b, self.a, self.b, ieq)
        v = _V(ctx.x, self.a) - _V(ctx.x, self.b)
        self.i_now = geq * v + ieq

    def init_tran(self, ctx, uic):
        if uic and self.ic is not None:
            self.v_prev = self.ic
        elif uic:
            self.v_prev = 0.0
        else:
            self.v_prev = _V(ctx.x, self.a) - _V(ctx.x, self.b)
        self.i_prev = 0.0

    def accept(self, ctx):
        if ctx.mode != "tran":
            return
        v = _V(ctx.x, self.a) - _V(ctx.x, self.b)
        geq = (2 * self.c) / ctx.h if ctx.method == "trap" else self.c / ctx.h
        self.i_prev = (geq * (v - self.v_prev) - self.i_prev
                       if ctx.method == "trap" else geq * (v - self.v_prev))
        self.v_prev = v
        self.i_now = self.i_prev

    def report(self, x):
        v = _V(x, self.a) - _V(x, self.b)
        return DevReport(i=self.i_now, p=v * self.i_now, v=v)


class Inductor(Device):
    def __init__(self, name, a, b, j, l, ic=None):
        super().__init__(name)
        self.a, self.b, self.j, self.l, self.ic = a, b, j, l, ic
        self.i_prev = 0.0
        self.v_prev = 0.0

    def load(self, ctx):
        stamp_branch(ctx.A, self.a, self.b, self.j)
        if ctx.mode != "tran":
            return  # DC: short circuit
        req = (2 * self.l) / ctx.h if ctx.method == "trap" else self.l / ctx.h
        ctx.A.add(self.j, self.j, -req)
        if ctx.method == "trap":
            ctx.b[self.j] += -req * self.i_prev - self.v_prev
        else:
            ctx.b[self.j] += -req * self.i_prev

    def init_tran(self, ctx, uic):
        self.i_prev = (self.ic if uic and self.ic is not None
                       else (0.0 if uic else ctx.x[self.j]))
        self.v_prev = 0.0 if uic else _V(ctx.x, self.a) - _V(ctx.x, self.b)

    def accept(self, ctx):
        if ctx.mode != "tran":
            return
        self.i_prev = ctx.x[self.j]
        self.v_prev = _V(ctx.x, self.a) - _V(ctx.x, self.b)

    def report(self, x):
        v = _V(x, self.a) - _V(x, self.b)
        i = x[self.j]
        return DevReport(i=i, p=v * i, v=v)


class VSource(Device):
    def __init__(self, name, p, m, j, wave):
        super().__init__(name)
        self.p, self.m, self.j, self.wave = p, m, j, wave
        self.dc_override: Optional[float] = None

    def value(self, ctx):
        if self.dc_override is not None:
            return self.dc_override * ctx.srcFact
        t = ctx.time if ctx.mode == "tran" else 0.0
        return wave_at(self.wave, t, ctx.tstep, ctx.tstop) * ctx.srcFact

    def load(self, ctx):
        stamp_branch(ctx.A, self.p, self.m, self.j)
        ctx.b[self.j] += self.value(ctx)

    def breakpoints(self, tstop, tstep):
        return wave_breakpoints(self.wave, tstop, tstep)

    def report(self, x):
        v = _V(x, self.p) - _V(x, self.m)
        i = x[self.j]
        return DevReport(i=i, p=-v * i, v=v)


class ISource(Device):
    def __init__(self, name, p, m, wave):
        super().__init__(name)
        self.p, self.m, self.wave = p, m, wave
        self.dc_override: Optional[float] = None
        self.last = 0.0

    def load(self, ctx):
        t = ctx.time if ctx.mode == "tran" else 0.0
        i = ((self.dc_override if self.dc_override is not None
              else wave_at(self.wave, t, ctx.tstep, ctx.tstop)) * ctx.srcFact)
        self.last = i
        stamp_i(ctx.b, self.p, self.m, i)

    def breakpoints(self, tstop, tstep):
        return wave_breakpoints(self.wave, tstop, tstep)

    def report(self, x):
        v = _V(x, self.p) - _V(x, self.m)
        return DevReport(i=self.last, p=-v * self.last, v=v)


class VCVS(Device):
    def __init__(self, name, p, m, cp, cm, j, gain):
        super().__init__(name)
        self.p, self.m, self.cp, self.cm, self.j, self.gain = p, m, cp, cm, j, gain

    def load(self, ctx):
        stamp_branch(ctx.A, self.p, self.m, self.j)
        ctx.A.add(self.j, self.cp, -self.gain)
        ctx.A.add(self.j, self.cm, self.gain)

    def report(self, x):
        v = _V(x, self.p) - _V(x, self.m)
        i = x[self.j]
        return DevReport(i=i, p=-v * i, v=v)


class VCCS(Device):
    def __init__(self, name, p, m, cp, cm, gm):
        super().__init__(name)
        self.p, self.m, self.cp, self.cm, self.gm = p, m, cp, cm, gm

    def load(self, ctx):
        g = self.gm
        ctx.A.add(self.p, self.cp, g); ctx.A.add(self.p, self.cm, -g)
        ctx.A.add(self.m, self.cp, -g); ctx.A.add(self.m, self.cm, g)

    def report(self, x):
        i = self.gm * (_V(x, self.cp) - _V(x, self.cm))
        v = _V(x, self.p) - _V(x, self.m)
        return DevReport(i=i, p=v * i, v=v)


# ---------- junction limiting (SPICE3) ----------

def pnjlim(vnew: float, vold: float, vt: float, vcrit: float) -> Tuple[float, bool]:
    if vnew > vcrit and abs(vnew - vold) > 2 * vt:
        if vold > 0:
            arg = 1 + (vnew - vold) / vt
            vnew = vold + vt * math.log(arg) if arg > 0 else vcrit
        else:
            vnew = vt * math.log(vnew / vt)
        return vnew, True
    return vnew, False


def fetlim(vnew: float, vold: float, vto: float) -> float:
    vtsthi = abs(2 * (vold - vto)) + 2
    vtstlo = vtsthi / 2
    vtox = vto + 3.5
    delv = vnew - vold
    if vold >= vto:
        if vold >= vtox:
            if delv <= 0:
                if vnew >= vtox:
                    if -delv > vtstlo:
                        vnew = vold - vtstlo
                else:
                    vnew = max(vnew, vto + 2)
            elif delv >= vtsthi:
                vnew = vold + vtsthi
        elif delv <= 0:
            vnew = max(vnew, vto - 0.5)
        else:
            vnew = min(vnew, vto + 4)
    elif delv <= 0:
        if -delv > vtsthi:
            vnew = vold - vtsthi
    else:
        vtemp = vto + 0.5
        if vnew <= vtemp:
            if delv > vtstlo:
                vnew = vold + vtstlo
        else:
            vnew = vtemp
    return vnew


def limvds(vnew: float, vold: float) -> float:
    if vold >= 3.5:
        if vnew > vold:
            vnew = min(vnew, 3 * vold + 2)
        elif vnew < 3.5:
            vnew = max(vnew, 2)
    elif vnew > vold:
        vnew = min(vnew, 4)
    else:
        vnew = max(vnew, -0.5)
    return vnew


def safe_exp(u: float) -> Tuple[float, float]:
    """exp() with linear continuation beyond EXP_MAX → (value, derivative)."""
    if u <= EXP_MAX:
        e = math.exp(u)
        return e, e
    e = math.exp(EXP_MAX)
    return e * (1 + u - EXP_MAX), e


def stamp_nl(ctx: Ctx, row: int, i0: float, terms) -> None:
    """Stamp a linearised nonlinear terminal current leaving `row`."""
    if row < 0:
        return
    ieq = i0
    for g, p, m, v0 in terms:
        ctx.A.add(row, p, g)
        ctx.A.add(row, m, -g)
        ieq -= g * v0
    ctx.b[row] -= ieq


# ---------- diode ----------

class DiodeParams:
    __slots__ = ("IS", "N", "RS", "BV", "IBV", "CJO")

    def __init__(self, p: Dict[str, float]):
        self.IS = p.get("is", 1e-14)
        self.N = p.get("n", 1.0)
        self.RS = p.get("rs", 0.0)
        bv = p.get("bv")
        self.BV = bv if bv is not None and bv > 0 else math.inf
        self.IBV = p.get("ibv", 1e-3)
        self.CJO = p.get("cjo", 0.0)


class Diode(Device):
    def __init__(self, name, a, ai, k, P: DiodeParams, area: float = 1.0):
        super().__init__(name)
        self.a, self.ai, self.k, self.P, self.area = a, ai, k, P, area
        self.vd_old = 0.0
        self.id_old = 0.0
        self.gd_old = 0.0
        self.nvt = P.N * VT_300K
        self.vcrit = self.nvt * math.log(self.nvt / (math.sqrt(2) * P.IS * area))
        self.cap: Optional[Capacitor] = None
        if P.CJO > 0:
            self.cap = Capacitor(name + "#cj", ai, k, P.CJO * area)

    def _iv(self, vd: float) -> Tuple[float, float]:
        IS, BV, IBV = self.P.IS, self.P.BV, self.P.IBV
        is_ = IS * self.area
        e, de = safe_exp(vd / self.nvt)
        id_ = is_ * (e - 1)
        gd = (is_ * de) / self.nvt
        if math.isfinite(BV):
            eb, deb = safe_exp(-(vd + BV) / self.nvt)
            id_ -= IBV * self.area * eb
            gd += (IBV * self.area * deb) / self.nvt
        return id_, gd

    def load(self, ctx):
        x = ctx.x
        if self.ai != self.a:
            stamp_g(ctx.A, self.a, self.ai, 1.0 / self.P.RS)
        vd = _V(x, self.ai) - _V(x, self.k)
        # current convergence (ngspice DIOconvTest)
        cdhat = self.id_old + self.gd_old * (vd - self.vd_old)
        cd_now, _ = self._iv(vd)
        if abs(cdhat - cd_now) > 1e-3 * max(abs(cdhat), abs(cd_now)) + 1e-12:
            ctx.noncon = True
        lim = False
        if (math.isfinite(self.P.BV)
                and vd < min(0, -self.P.BV + 10 * self.nvt)):
            vr = -(vd + self.P.BV)
            vr, lim = pnjlim(vr, -(self.vd_old + self.P.BV), self.nvt, self.vcrit)
            vd = -(vr + self.P.BV)
        else:
            vd, lim = pnjlim(vd, self.vd_old, self.nvt, self.vcrit)
        if lim:
            ctx.noncon = True
        self.vd_old = vd
        id_, gd = self._iv(vd)
        self.id_old, self.gd_old = id_, gd
        gd += ctx.gmin
        id_ += ctx.gmin * vd
        stamp_nl(ctx, self.ai, id_, [(gd, self.ai, self.k, vd)])
        stamp_nl(ctx, self.k, -id_, [(-gd, self.ai, self.k, vd)])
        if self.cap:
            self.cap.load(ctx)

    def init_tran(self, ctx, uic):
        if self.cap:
            self.cap.init_tran(ctx, uic)

    def accept(self, ctx):
        if self.cap:
            self.cap.accept(ctx)

    def report(self, x):
        vd = _V(x, self.ai) - _V(x, self.k)
        id_, _ = self._iv(vd)
        v = _V(x, self.a) - _V(x, self.k)
        return DevReport(i=id_, p=v * id_, v=v)


# ---------- MOSFET (Shichman–Hodges level 1) ----------

class MosParams:
    __slots__ = ("VTO", "KP", "LAMBDA", "W", "L", "IS")

    def __init__(self, p, w=None, l=None):
        self.VTO = p.get("vto", 0.0)
        self.KP = p.get("kp", 2e-5)
        self.LAMBDA = p.get("lambda", 0.0)
        self.W = w if w is not None else p.get("w", 1.0)
        self.L = l if l is not None else p.get("l", 1.0)
        self.IS = p.get("is", 1e-14)


class Mosfet(Device):
    def __init__(self, name, d, g, s, pmos: bool, P: MosParams, b=None):
        super().__init__(name)
        self.d, self.g, self.s = d, g, s
        self.b = s if b is None else b
        self.P = P
        self.sign = -1.0 if pmos else 1.0
        self.beta = (P.KP * P.W) / P.L
        self.vto = self.sign * P.VTO
        self.vgs_old = 0.0
        self.vds_old = 0.0
        jp = DiodeParams({"is": P.IS, "n": 1, "rs": 0})
        # bulk junctions (anode → cathode by polarity)
        def junction(t, tag):
            if t == self.b or not (P.IS > 0):
                return None
            if pmos:
                return Diode(f"{name}#{tag}", t, t, self.b, jp)
            return Diode(f"{name}#{tag}", self.b, self.b, t, jp)
        self.bd = junction(d, "bd")
        self.bs = junction(s, "bs")

    def _junction_into(self, j, x):
        if not j:
            return 0.0
        i = j.report(x).i
        return -i if self.sign > 0 else i

    def _ids(self, vgs: float, vds: float):
        vgst = vgs - self.vto
        b = self.beta
        lam = self.P.LAMBDA
        if vgst <= 0:
            return 0.0, 0.0, 0.0
        cl = 1 + lam * vds
        if vds < vgst:
            return (b * vds * (vgst - vds / 2) * cl, b * vds * cl,
                    b * (vgst - vds) * cl + b * lam * vds * (vgst - vds / 2))
        return ((b / 2) * vgst * vgst * cl, b * vgst * cl,
                (lam * b / 2) * vgst * vgst)

    def _eval_at(self, x):
        sg = self.sign
        vgs = sg * (_V(x, self.g) - _V(x, self.s))
        vds = sg * (_V(x, self.d) - _V(x, self.s))
        return vgs, vds

    def load(self, ctx):
        sg = self.sign
        vgs, vds = self._eval_at(ctx.x)
        vgd = vgs - vds
        vgd_old = self.vgs_old - self.vds_old
        vgs0, vds0 = vgs, vds
        if self.vds_old >= 0:
            vgs = fetlim(vgs, self.vgs_old, self.vto)
            vds = vgs - vgd
            vds = limvds(vds, self.vds_old)
            vgd = vgs - vds
        else:
            vgd = fetlim(vgd, vgd_old, self.vto)
            vds = vgs - vgd
            vds = -limvds(-vds, -self.vds_old)
            vgs = vgd + vds
        if abs(vgs - vgs0) > 1e-9 or abs(vds - vds0) > 1e-9:
            ctx.noncon = True
        self.vgs_old, self.vds_old = vgs, vds

        rev = vds < 0
        d_e = self.s if rev else self.d
        s_e = self.d if rev else self.s
        vgs_e = vgd if rev else vgs
        vds_e = -vds if rev else vds
        id_, gm, gds0 = self._ids(vgs_e, vds_e)
        gds = gds0 + ctx.gmin
        i_real = sg * id_ + ctx.gmin * sg * vds_e
        terms = [(gm, self.g, s_e, sg * vgs_e),
                 (gds, d_e, s_e, sg * vds_e)]
        stamp_nl(ctx, d_e, i_real, terms)
        stamp_nl(ctx, s_e, -i_real, [(-g, p, m, v0) for g, p, m, v0 in terms])
        if self.bd:
            self.bd.load(ctx)
        if self.bs:
            self.bs.load(ctx)

    def report(self, x):
        vgs, vds = self._eval_at(x)
        rev = vds < 0
        id_, _1, _2 = self._ids(vgs - vds if rev else vgs, -vds if rev else vds)
        i = self.sign * (-id_ if rev else id_) + self._junction_into(self.bd, x)
        v = _V(x, self.d) - _V(x, self.s)
        return DevReport(i=i, p=v * i, v=v,
                         extra={"vgs": self.sign * vgs, "vds": self.sign * vds})


# ---------- BJT (Ebers–Moll transport + Early) ----------

class BjtParams:
    __slots__ = ("IS", "BF", "BR", "NF", "NR", "VAF")

    def __init__(self, p):
        self.IS = p.get("is", 1e-16)
        self.BF = p.get("bf", 100.0)
        self.BR = p.get("br", 1.0)
        self.NF = p.get("nf", 1.0)
        self.NR = p.get("nr", 1.0)
        vaf = p.get("vaf")
        self.VAF = vaf if vaf is not None and vaf > 0 else math.inf


class Bjt(Device):
    def __init__(self, name, c, b, e, pnp: bool, P: BjtParams, area=1.0):
        super().__init__(name)
        self.c, self.b, self.e = c, b, e
        self.P = P
        self.area = area
        self.sign = -1.0 if pnp else 1.0
        self.vbe_old = 0.0
        self.vbc_old = 0.0

    def _model(self, vbe, vbc):
        IS, BF, BR, NF, NR, VAF = (self.P.IS, self.P.BF, self.P.BR,
                                   self.P.NF, self.P.NR, self.P.VAF)
        is_ = IS * self.area
        vtf = NF * VT_300K
        vtr = NR * VT_300K
        ef, de_f = safe_exp(vbe / vtf)
        er, de_r = safe_exp(vbc / vtr)
        i_f = is_ * (ef - 1)
        gif = (is_ * de_f) / vtf
        i_r = is_ * (er - 1)
        gir = (is_ * de_r) / vtr
        k = max(0.01, 1 - vbc / VAF) if math.isfinite(VAF) else 1.0
        dk = -1 / VAF if (math.isfinite(VAF) and 1 - vbc / VAF > 0.01) else 0.0
        ic = (i_f - i_r) * k - i_r / BR
        ib = i_f / BF + i_r / BR
        return (ic, ib,
                gif * k,
                -gir * k + (i_f - i_r) * dk - gir / BR,
                gif / BF, gir / BR)

    def load(self, ctx):
        sg, x = self.sign, ctx.x
        vbe = sg * (_V(x, self.b) - _V(x, self.e))
        vbc = sg * (_V(x, self.b) - _V(x, self.c))
        vtf = self.P.NF * VT_300K
        vtr = self.P.NR * VT_300K
        vcrit_f = vtf * math.log(vtf / (math.sqrt(2) * self.P.IS * self.area))
        vcrit_r = vtr * math.log(vtr / (math.sqrt(2) * self.P.IS * self.area))
        vbe, l1 = pnjlim(vbe, self.vbe_old, vtf, vcrit_f)
        vbc, l2 = pnjlim(vbc, self.vbc_old, vtr, vcrit_r)
        if l1 or l2:
            ctx.noncon = True
        self.vbe_old, self.vbc_old = vbe, vbc
        ic, ib, a, bc, pbe, pbc = self._model(vbe, vbc)
        g = ctx.gmin
        ic = sg * ic - g * sg * vbc
        ib = sg * ib + g * sg * (vbe + vbc)
        bc -= g
        pbe += g
        pbc += g
        vbe_s = sg * vbe
        vbc_s = sg * vbc
        stamp_nl(ctx, self.c, ic, [(a, self.b, self.e, vbe_s),
                                   (bc, self.b, self.c, vbc_s)])
        stamp_nl(ctx, self.b, ib, [(pbe, self.b, self.e, vbe_s),
                                   (pbc, self.b, self.c, vbc_s)])
        stamp_nl(ctx, self.e, -(ic + ib),
                 [[-(a + pbe), self.b, self.e, vbe_s],
                  [-(bc + pbc), self.b, self.c, vbc_s]])

    def report(self, x):
        sg = self.sign
        vbe = sg * (_V(x, self.b) - _V(x, self.e))
        vbc = sg * (_V(x, self.b) - _V(x, self.c))
        ic, ib, *_ = self._model(vbe, vbc)
        ic, ib = sg * ic, sg * ib
        vce = _V(x, self.c) - _V(x, self.e)
        return DevReport(i=ic,
                         p=vce * ic + (_V(x, self.b) - _V(x, self.e)) * ib,
                         v=vce, extra={"ib": ib, "vbe": sg * vbe})


# ---------- switch (ngspice SW, hysteresis) ----------

class SwParams:
    __slots__ = ("VT", "VH", "RON", "ROFF")

    def __init__(self, p):
        self.VT = p.get("vt", 0.0)
        self.VH = p.get("vh", 0.0)
        self.RON = p.get("ron", 1.0)
        self.ROFF = p.get("roff", 1e12)


class Switch(Device):
    def __init__(self, name, p, m, cp, cm, P: SwParams, on=False):
        super().__init__(name)
        self.p, self.m, self.cp, self.cm, self.P = p, m, cp, cm, P
        self.accepted = on
        self.state = on

    def _decide(self, x):
        vc = _V(x, self.cp) - _V(x, self.cm)
        if vc > self.P.VT + self.P.VH:
            return True
        if vc < self.P.VT - self.P.VH:
            return False
        return self.accepted

    def load(self, ctx):
        s = self._decide(ctx.x)
        if s != self.state:
            self.state = s
            ctx.noncon = True
        stamp_g(ctx.A, self.p, self.m, 1 / (self.P.RON if s else self.P.ROFF))

    def accept(self, ctx):
        self.accepted = self.state = self._decide(ctx.x)

    def report(self, x):
        v = _V(x, self.p) - _V(x, self.m)
        i = v / (self.P.RON if self.state else self.P.ROFF)
        return DevReport(i=i, p=v * i, v=v, extra={"on": 1.0 if self.state else 0.0})

"""The solver: DC operating point, transient, AC sweep.

Port of circuit-sim's SIM: dense MNA with partial-pivot Gaussian
elimination, Newton–Raphson with pnjlim junction limiting, gmin- and
source-stepping fallbacks, stateful parts (555 latch, relay) settled by
re-solve passes, a transient stepper with pulse breakpoints + scripted
events, and a small-signal AC sweep.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional

from .en import fmt
from .net import Element, Netlist

VT = 0.025852          # kT/q at 300 K
GMIN = 1e-12
SQRT2 = math.sqrt(2.0)

T555_VARIANTS = {
    "NE555": {"vdrop": 1.7, "rout": 10.0, "rdis": 10.0, "iq": 3e-3},
    "TLC555": {"vdrop": 0.05, "rout": 40.0, "rdis": 15.0, "iq": 0.2e-3},
}
OPAMPS = {
    "ideal": {"label": "Ideal (rail to rail)", "hh": 0.0, "hl": 0.0,
              "gain": 1e5, "gbw": 1e6, "iq": 0.0},
    "LM358": {"label": "LM358 (single supply)", "hh": 1.5, "hl": 0.02,
              "gain": 1e5, "gbw": 0.7e6, "iq": 0.35e-3},
    "TL072": {"label": "TL072 (JFET input)", "hh": 1.5, "hl": 1.5,
              "gain": 2e5, "gbw": 3e6, "iq": 1.4e-3},
    "NE5532": {"label": "NE5532 (low noise audio)", "hh": 1.2, "hl": 1.2,
               "gain": 1e5, "gbw": 10e6, "iq": 4e-3},
}
STATEFUL = {"T555", "RLY", "PSU"}


class SimError(Exception):
    pass


# ---------------- linear algebra ----------------

def solve(A: List[List[float]], b: List[float]) -> List[float]:
    """Dense Gaussian elimination with partial pivoting."""
    n = len(b)
    A = [row[:] for row in A]
    b = b[:]
    for c in range(n):
        p, best = c, abs(A[c][c])
        for r in range(c + 1, n):
            v = abs(A[r][c])
            if v > best:
                best, p = v, r
        if best < 1e-30:
            raise SimError("singular")
        if p != c:
            A[p], A[c] = A[c], A[p]
            b[p], b[c] = b[c], b[p]
        piv, rowc = A[c][c], A[c]
        for r in range(c + 1, n):
            f = A[r][c] / piv
            if f == 0:
                continue
            row = A[r]
            for j in range(c, n):
                row[j] -= f * rowc[j]
            b[r] -= f * b[c]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        s = b[r]
        row = A[r]
        for j in range(r + 1, n):
            s -= row[j] * x[j]
        x[r] = s / row[r]
    return x


def solve_complex(Ar, Ai, br, bi):
    """Complex dense solve: A = Ar + jAi, b = br + jbi → (xr, xi)."""
    n = len(br)
    Ar = [r[:] for r in Ar]
    Ai = [r[:] for r in Ai]
    br, bi = br[:], bi[:]
    for c in range(n):
        p, best = c, Ar[c][c] ** 2 + Ai[c][c] ** 2
        for r in range(c + 1, n):
            v = Ar[r][c] ** 2 + Ai[r][c] ** 2
            if v > best:
                best, p = v, r
        if best < 1e-60:
            raise SimError("singular")
        if p != c:
            Ar[p], Ar[c] = Ar[c], Ar[p]
            Ai[p], Ai[c] = Ai[c], Ai[p]
            br[p], br[c] = br[c], br[p]
            bi[p], bi[c] = bi[c], bi[p]
        pr, pi = Ar[c][c], Ai[c][c]
        d = pr * pr + pi * pi
        for r in range(c + 1, n):
            ar, ai = Ar[r][c], Ai[r][c]
            if ar == 0 and ai == 0:
                continue
            fr = (ar * pr + ai * pi) / d
            fi = (ai * pr - ar * pi) / d
            for j in range(c, n):
                xr, xi = Ar[c][j], Ai[c][j]
                Ar[r][j] -= fr * xr - fi * xi
                Ai[r][j] -= fr * xi + fi * xr
            xr, xi = br[c], bi[c]
            br[r] -= fr * xr - fi * xi
            bi[r] -= fr * xi + fi * xr
    xr = [0.0] * n
    xi = [0.0] * n
    for r in range(n - 1, -1, -1):
        sr, si = br[r], bi[r]
        for j in range(r + 1, n):
            sr -= Ar[r][j] * xr[j] - Ai[r][j] * xi[j]
            si -= Ar[r][j] * xi[j] + Ai[r][j] * xr[j]
        pr, pi = Ar[r][r], Ai[r][r]
        d = pr * pr + pi * pi
        xr[r] = (sr * pr + si * pi) / d
        xi[r] = (si * pr - sr * pi) / d
    return xr, xi


# ---------------- junction helpers ----------------

def pnjlim(vnew: float, vold: float, nvt: float, vcrit: float):
    if vnew > vcrit and abs(vnew - vold) > 2 * nvt:
        if vold > 0:
            arg = 1 + (vnew - vold) / nvt
            vnew = vold + nvt * math.log(arg) if arg > 0 else vcrit
        else:
            vnew = nvt * math.log(vnew / nvt)
        return vnew, True
    return vnew, False


def _exl(x: float):
    """exp with linear continuation above 80."""
    if x > 80:
        e = math.exp(80)
        return e * (1 + x - 80), e
    e = math.exp(x)
    return e, e


def _softplus(u: float, s: float):
    z = u / s
    if z > 30:
        return u, 1.0
    if z < -30:
        return s * math.exp(z), math.exp(z)
    e = math.exp(z)
    return s * math.log1p(e), e / (1 + e)


def _softmin(a: float, b: float, s: float):
    sp, sg = _softplus(a - b, s)
    return a - sp, 1.0 - sg, sg


# ---------------- the solver ----------------

class Ctx:
    __slots__ = ("mode", "t", "h", "method", "scale", "gmin")

    def __init__(self, mode="dc", t=0.0, h=0.0, method="trap",
                 scale=1.0, gmin=GMIN):
        self.mode = mode
        self.t = t
        self.h = h
        self.method = method
        self.scale = scale
        self.gmin = gmin


def source_value(el: Element, t: float) -> float:
    w = el.wave
    if w is None:
        return el.dc or 0.0
    k = w.get("kind")
    if k == "pulse":
        v1 = w.get("v1", 0.0)
        v2 = w.get("v2", 1.0)
        td = w.get("td", 0.0)
        tr = w.get("tr", 1e-9)
        tf = w.get("tf", 1e-9)
        pw = w.get("pw", 1.0)
        per = w.get("per", math.inf)
        if t < td:
            return v1
        tt = t - td
        if math.isfinite(per) and per > 0:
            tt %= per
        if tt < tr:
            return v1 + (v2 - v1) * tt / tr
        if tt < tr + pw:
            return v2
        if tt < tr + pw + tf:
            return v2 + (v1 - v2) * (tt - tr - pw) / tf
        return v1
    if k == "sine":
        vo = w.get("vo", 0.0)
        va = w.get("va", 1.0)
        freq = w.get("freq", 1000.0)
        td = w.get("td", 0.0)
        phase = w.get("phase", 0.0)
        if t < td:
            return vo + va * math.sin(phase * math.pi / 180)
        return vo + va * math.sin(2 * math.pi * freq * (t - td)
                                  + phase * math.pi / 180)
    return el.dc or 0.0


def _layout(net: Netlist, mode: str) -> int:
    k = net.nodes
    for el in net.elements:
        el._k = None
        if el.type in ("V", "L", "OA", "OAS", "PSU"):
            el._k = k
            k += 1
        elif (el.type == "C" and mode == "dc" and el.ic is not None
                and math.isfinite(el.ic)):
            el._k = k
            k += 1
    return k


class _Builder:
    """Builds the linearised MNA system around x (port of SIM.build)."""

    def __init__(self, net: Netlist, size: int):
        self.net = net
        self.size = size

    def build(self, x: List[float], ctx: Ctx):
        net, size = self.net, self.size
        A = [[0.0] * size for _ in range(size)]
        b = [0.0] * size
        N = net.nodes

        def v(n):
            return x[n - 1] if n and n > 0 else 0.0

        def add(r, c, val):
            if r and r > 0 and c and c > 0:
                A[r - 1][c - 1] += val

        def G(a, c, g):
            add(a, a, g); add(c, c, g); add(a, c, -g); add(c, a, -g)

        def rhs(n, val):
            if n and n > 0:
                b[n - 1] += val

        def Ab(r, c, val):
            A[r][c] += val

        def node_col(n, row_abs, val):
            if n and n > 0:
                A[row_abs][n - 1] += val

        def node_row(n, col_abs, val):
            if n and n > 0:
                A[n - 1][col_abs] += val

        limited = False
        gmin = ctx.gmin
        for i in range(N):
            A[i][i] += gmin
        scale = ctx.scale

        def nlI(p, q, I0, d):
            nonlocal limited
            lin = I0
            for n, g in d:
                lin -= g * v(n)
                if n and n > 0:
                    if p and p > 0:
                        A[p - 1][n - 1] += g
                    if q and q > 0:
                        A[q - 1][n - 1] -= g
            if p and p > 0:
                b[p - 1] -= lin
            if q and q > 0:
                b[q - 1] += lin

        for el in net.elements:
            n = el.n
            a = n[0] if len(n) > 0 else None
            c = n[1] if len(n) > 1 else None
            t = el.type
            if t == "R":
                G(a, c, 1 / el.r)
            elif t == "SW":
                G(a, c, 1 / (el.ron if el.closed else el.roff))
            elif t == "C":
                if ctx.mode == "dc":
                    if el._k is not None:
                        node_row(a, el._k, 1)
                        node_row(c, el._k, -1)
                        node_col(a, el._k, 1)
                        node_col(c, el._k, -1)
                        b[el._k] = el.ic
                else:
                    geq = (1 if ctx.method == "be" else 2) * el.c / ctx.h
                    ieq = (geq * el._v if ctx.method == "be"
                           else geq * el._v + el._i)
                    G(a, c, geq)
                    rhs(a, ieq)
                    rhs(c, -ieq)
            elif t == "L":
                k = el._k
                node_row(a, k, 1); node_row(c, k, -1)
                node_col(a, k, 1); node_col(c, k, -1)
                if ctx.mode == "tran":
                    req = (1 if ctx.method == "be" else 2) * el.l / ctx.h
                    Ab(k, k, -req)
                    b[k] = (-req * el._i if ctx.method == "be"
                            else -req * el._i - el._v)
            elif t == "V":
                k = el._k
                node_row(a, k, 1); node_row(c, k, -1)
                node_col(a, k, 1); node_col(c, k, -1)
                b[k] = scale * source_value(
                    el, ctx.t if ctx.mode == "tran" else 0.0)
            elif t == "PSU":
                k = el._k
                node_row(a, k, 1); node_row(c, k, -1)
                if not el._q:
                    node_col(a, k, 1); node_col(c, k, -1)
                    b[k] = scale * el.vset
                else:
                    Ab(k, k, 1)
                    b[k] = -scale * el.ilim
            elif t == "I":
                iv = scale * source_value(
                    el, ctx.t if ctx.mode == "tran" else 0.0)
                rhs(a, -iv)
                rhs(c, iv)
            elif t == "D":
                nvt = (el.nf if el.nf is not None else 1.0) * VT
                is_ = el.is_ if el.is_ is not None else 1e-14
                vcrit = nvt * math.log(nvt / (SQRT2 * is_))
                vd = v(a) - v(c)
                if el._vd is not None:
                    vd, lim = pnjlim(vd, el._vd, nvt, vcrit)
                    limited = limited or lim
                el._vd = vd
                e, ed = _exl(vd / nvt)
                id_ = is_ * (e - 1)
                gd = is_ * ed / nvt + gmin
                ieq = id_ - gd * vd
                G(a, c, gd)
                rhs(a, -ieq)
                rhs(c, ieq)
                if el.bv and el.bv > 0:
                    nvr = (el.nz if el.nz is not None else 1.0) * VT
                    ibv = el.ibv if el.ibv is not None else 1e-3
                    vcr = nvr * math.log(nvr / (SQRT2 * ibv))
                    w = v(c) - v(a) - el.bv
                    if el._vr is not None:
                        w, lim = pnjlim(w, el._vr, nvr, vcr)
                        limited = limited or lim
                    el._vr = w
                    er, erd = _exl(w / nvr)
                    ir = ibv * (er - math.exp(-el.bv / nvr))
                    gr = ibv * erd / nvr + gmin
                    ieqr = ir - gr * (w + el.bv)
                    G(c, a, gr)
                    rhs(c, -ieqr)
                    rhs(a, ieqr)
            elif t == "OAS":
                k = el._k
                inp, inn, out, vp, vn = el.n
                gain = el.gain if el.gain is not None else 1e5
                vhi = v(vp) - el.hh
                vlo = v(vn) + el.hl
                mid = (vhi + vlo) / 2
                raw_half = (vhi - vlo) / 2
                half = max(1e-3, raw_half)
                vd = v(inp) - v(inn)
                th = math.tanh(gain * vd / half)
                f = mid + half * th
                fp = gain * (1 - th * th)
                dfh = (th - (1 - th * th) * gain * vd / half
                       if raw_half > 1e-3 else 0.0)
                dvp = 0.5 + 0.5 * dfh
                dvn = 0.5 - 0.5 * dfh
                node_row(out, k, -1)
                node_col(out, k, 1)
                node_col(inp, k, -fp)
                node_col(inn, k, fp)
                node_col(vp, k, -dvp)
                node_col(vn, k, -dvn)
                b[k] = f - fp * vd - dvp * v(vp) - dvn * v(vn)
                if el.iq:
                    t2 = math.tanh(v(vp) - v(vn))
                    nlI(vp, vn, el.iq * t2,
                        [[vp, el.iq * (1 - t2 * t2)],
                         [vn, -el.iq * (1 - t2 * t2)]])
            elif t == "REG":
                inn, ref, out = el.n
                g = el.g if el.g is not None else 50.0
                s = 0.001
                T, dTa, dTb = _softmin(v(ref) + el.vref, v(inn) - el.vdo, 0.05)
                I, sg = _softplus(T - v(out), s)
                gs = g * sg
                nlI(inn, out, g * I, [[ref, gs * dTa], [inn, gs * dTb],
                                      [out, -gs]])
                G(out, ref, gmin * 10)
                if el.iq:
                    t2 = math.tanh((v(inn) - v(ref)) / 0.5)
                    nlI(inn, ref, el.iq * t2,
                        [[inn, el.iq * (1 - t2 * t2) / 0.5],
                         [ref, -el.iq * (1 - t2 * t2) / 0.5]])
                el._i = g * I
            elif t == "A386":
                inp, inn, out, vs, gnd = el.n
                gain = el.gain if el.gain is not None else 20.0
                go = 1 / 0.2
                hr = 0.6
                G(inp, gnd, 1 / 50e3)
                G(inn, gnd, 1 / 50e3)
                mid = (v(vs) + v(gnd)) / 2
                raw_half = (v(vs) - v(gnd)) / 2 - hr
                half = max(1e-3, raw_half)
                vd = v(inp) - v(inn)
                u = gain * vd / half
                q4 = 1 + u * u * u * u
                th = u / math.pow(q4, 0.25)
                ds = math.pow(q4, -1.25)
                f = mid + half * th
                fp = gain * ds
                dfh = (th - u * ds) if raw_half > 1e-3 else 0.0
                nlI(vs, out, go * (f - v(out)),
                    [[inp, go * fp], [inn, -go * fp],
                     [vs, go * (0.5 + 0.5 * dfh)],
                     [gnd, go * (0.5 - 0.5 * dfh)], [out, -go]])
                if el.iq:
                    t2 = math.tanh(v(vs) - v(gnd))
                    nlI(vs, gnd, el.iq * t2,
                        [[vs, el.iq * (1 - t2 * t2)],
                         [gnd, -el.iq * (1 - t2 * t2)]])
            elif t == "OPT":
                an_, ka, em, co = el.n
                nvt = (el.nf if el.nf is not None else 2.0) * VT
                is_ = el.is_ if el.is_ is not None else 1e-18
                ctr = el.ctr if el.ctr is not None else 1.0
                vs = el.vsat if el.vsat is not None else 0.15
                e, ed = _exl((v(an_) - v(ka)) / nvt)
                If = max(0.0, is_ * (e - 1))
                dIf = is_ * ed / nvt
                vce = v(co) - v(em)
                th = math.tanh(vce / vs)
                I = ctr * If * th
                dA = ctr * dIf * th
                dC = ctr * If * (1 - th * th) / vs
                nlI(co, em, I, [[an_, dA], [ka, -dA], [co, dC], [em, -dC]])
                G(co, em, gmin * 100)
                el._i = I
            elif t == "T555":
                gnd, _trig, out, _reset, ctrl, _thr, dis, vcc = el.n
                q = 1 if el._q else 0
                ro = el.rout
                G(vcc, ctrl, 1 / 5e3)
                G(ctrl, el.lo, 1 / 5e3)
                G(el.lo, gnd, 1 / 5e3)
                if q:
                    G(vcc, out, 1 / ro)
                    rhs(vcc, el.vdrop / ro)
                    rhs(out, -el.vdrop / ro)
                    G(dis, gnd, 1e-9)
                else:
                    G(out, gnd, 1 / ro)
                    G(dis, gnd, 1 / el.rdis)
                if el.iq:
                    G(vcc, gnd, el.iq / 10)
            elif t == "RLY":
                _l1, c2, com, no, nc = el.n
                G(el.m, c2, 1 / el.rcoil)
                G(com, no, 1 / 0.05 if el._q else 1e-9)
                G(com, nc, 1e-9 if el._q else 1 / 0.05)
            elif t == "OA":
                k = el._k
                out, inp, inn = el.n[2], el.n[0], el.n[1]
                vpos = el.vpos if el.vpos is not None else 12.0
                vneg = el.vneg if el.vneg is not None else -12.0
                gain = el.gain if el.gain is not None else 1e5
                mid = (vpos + vneg) / 2
                half = max(1e-3, (vpos - vneg) / 2)
                vd = v(inp) - v(inn)
                th = math.tanh(gain * vd / half)
                f = mid + half * th
                fp = gain * (1 - th * th)
                node_row(out, k, -1)
                node_col(out, k, 1)
                node_col(inp, k, -fp)
                node_col(inn, k, fp)
                b[k] = f - fp * vd
            elif t == "Q":
                p = -1 if el.pnp else 1
                is_ = el.is_ if el.is_ is not None else 1e-14
                bf = el.bf if el.bf is not None else 100.0
                br = el.br if el.br is not None else 1.0
                vcrit = VT * math.log(VT / (SQRT2 * is_))
                C, B, E = el.n[0], el.n[1], el.n[2]
                vbe = p * (v(B) - v(E))
                vbc = p * (v(B) - v(C))
                if el._vbe is not None:
                    a1, l1 = pnjlim(vbe, el._vbe, VT, vcrit)
                    a2, l2 = pnjlim(vbc, el._vbc, VT, vcrit)
                    vbe, vbc = a1, a2
                    limited = limited or l1 or l2
                el._vbe, el._vbc = vbe, vbc
                ebe, gbeE = _exl(vbe / VT)
                ebc, gbcE = _exl(vbc / VT)
                gbe = is_ * gbeE / VT
                gbc = is_ * gbcE / VT
                ic = is_ * (ebe - ebc) - is_ / br * (ebc - 1)
                ib = is_ / bf * (ebe - 1) + is_ / br * (ebc - 1)
                dIc_be = gbe
                dIc_bc = -gbc - gbc / br
                dIb_be = gbe / bf + gmin
                dIb_bc = gbc / br + gmin
                vber = vbe / p
                vbcr = vbc / p

                def stamp_term(node, I0, dbe, dbc):
                    if not node or node <= 0:
                        return
                    r = node - 1
                    if B and B > 0:
                        A[r][B - 1] += dbe + dbc
                    if E and E > 0:
                        A[r][E - 1] -= dbe
                    if C and C > 0:
                        A[r][C - 1] -= dbc
                    b[r] -= p * I0 - dbe * vber - dbc * vbcr

                stamp_term(C, ic, dIc_be, dIc_bc)
                stamp_term(B, ib, dIb_be, dIb_bc)
                stamp_term(E, -(ic + ib), -(dIc_be + dIb_be),
                           -(dIc_bc + dIb_bc))
                el._ic = p * ic
                el._ib = p * ib
            elif t == "M":
                p = -1 if el.pnp else 1
                vth = el.vth if el.vth is not None else 2.0
                kp = el.kp if el.kp is not None else 0.1
                lam = el.lam if el.lam is not None else 0.01
                D, Gt, S = el.n[0], el.n[1], el.n[2]
                vds = p * (v(D) - v(S))
                if vds < 0:
                    D, S = S, D
                    vds = -vds
                vgs = p * (v(Gt) - v(S))
                vov = vgs - vth
                id_ = gm = gds = 0.0
                if vov > 0:
                    if vds < vov:
                        id_ = kp * (vov * vds - vds * vds / 2) * (1 + lam * vds)
                        gm = kp * vds * (1 + lam * vds)
                        gds = (kp * (vov - vds) * (1 + lam * vds)
                               + kp * (vov * vds - vds * vds / 2) * lam)
                    else:
                        id_ = kp / 2 * vov * vov * (1 + lam * vds)
                        gm = kp * vov * (1 + lam * vds)
                        gds = kp / 2 * vov * vov * lam
                gds += gmin
                vgsr = vgs / p
                vdsr = vds / p

                def stamp(node, sign):
                    if not node or node <= 0:
                        return
                    r = node - 1
                    if Gt and Gt > 0:
                        A[r][Gt - 1] += sign * gm
                    if D and D > 0:
                        A[r][D - 1] += sign * gds
                    if S and S > 0:
                        A[r][S - 1] -= sign * (gm + gds)
                    b[r] -= sign * (p * id_ - gm * vgsr - gds * vdsr)

                stamp(D, 1)
                stamp(S, -1)
                el._id = p * id_ * (1 if D == el.n[0] else -1)
        return A, b, limited


def _newton(net: Netlist, size: int, x0: List[float], ctx: Ctx,
            builder: _Builder, max_iter: int = 200):
    x = list(x0)
    for it in range(max_iter):
        A, b, limited = builder.build(x, ctx)
        try:
            xn = solve(A, b)
        except SimError:
            raise SimError("The circuit matrix is singular — check for "
                           "floating parts, a missing ground, or a loop of "
                           "voltage sources.")
        dmax = 0.0
        for i in range(size):
            if not math.isfinite(xn[i]):
                raise SimError("diverged")
            dmax = max(dmax, abs(xn[i] - x[i]) / (1e-6 + 1e-6 * abs(xn[i])))
        x = xn
        if dmax < 1 and not limited and it > 0:
            return x, it + 1
    raise SimError("Newton–Raphson did not converge")


def _reset_junctions(net: Netlist):
    for el in net.elements:
        el._vd = el._vr = el._vbe = el._vbc = None


def _state_next(el: Element, x: List[float]):
    def v(n):
        return x[n - 1] if n and n > 0 else 0.0

    if el.type == "T555":
        gnd, trig, _out, reset, ctrl, thr = (el.n[0], el.n[1], el.n[2],
                                             el.n[3], el.n[4], el.n[5])
        g = v(gnd)
        vc = v(ctrl) - g
        if v(reset) - g < 0.7:
            return 0
        if v(trig) - g < vc / 2:
            return 1
        if v(thr) - g > vc:
            return 0
        return el._q
    if el.type == "PSU":
        if not el._q and -x[el._k] > el.ilim * (1 + 1e-9):
            return 1
        if el._q and v(el.n[0]) - v(el.n[1]) > el.vset:
            return 0
        return el._q
    if el.type == "RLY":
        i = abs((v(el.m) - v(el.n[1])) / el.rcoil)
        if not el._q and i >= el.ipull:
            return 1
        if el._q and i <= el.idrop:
            return 0
        return el._q
    return None


class OpResult:
    def __init__(self, x, size, iterations=0, method=None):
        self.x = x
        self.size = size
        self.iterations = iterations
        self.method = method


def dc_op(net: Netlist) -> OpResult:
    """DC operating point; stateful parts settle over re-solve passes."""
    stateful = [e for e in net.elements if e.type in STATEFUL]
    for el in stateful:
        if el._q is None:
            el._q = el.q0 or 0
    r = _dc_op1(net)
    for _pass in range(12):
        if not stateful:
            break
        changed = False
        for el in stateful:
            q = _state_next(el, r.x)
            if q != el._q:
                el._q = q
                changed = True
        if not changed:
            break
        r = _dc_op1(net)
    return r


def _dc_op1(net: Netlist) -> OpResult:
    size = _layout(net, "dc")
    _reset_junctions(net)
    builder = _Builder(net, size)
    zero = [0.0] * size
    try:
        x, it = _newton(net, size, zero, Ctx(mode="dc"), builder)
        return OpResult(x, size, it)
    except SimError as e1:
        if "singular" in str(e1):
            raise
        try:
            _reset_junctions(net)
            x = zero
            for g in [1e-2, 1e-3, 1e-4, 1e-5, 1e-6, 1e-7, 1e-8, 1e-9,
                      1e-10, 1e-11, 1e-12]:
                x, _ = _newton(net, size, x, Ctx(mode="dc", gmin=g),
                               builder)
            return OpResult(x, size, -1, "gmin stepping")
        except SimError:
            _reset_junctions(net)
            x = zero
            s = 0.05
            while s <= 1.0001:
                x, _ = _newton(net, size, x,
                               Ctx(mode="dc", scale=min(1.0, s)), builder,
                               300)
                s += 0.05
            return OpResult(x, size, -1, "source stepping")


def currents(net: Netlist, x: List[float], ctx: Optional[Ctx] = None):
    """Branch current of each element (SPICE sign)."""
    def v(n):
        return x[n - 1] if n and n > 0 else 0.0

    out: Dict[str, Optional[float]] = {}
    for el in net.elements:
        a, c = el.n[0], el.n[1]
        i = None
        t = el.type
        if t == "R":
            i = (v(a) - v(c)) / el.r
        elif t == "SW":
            i = (v(a) - v(c)) * (1 / el.ron if el.closed else 1 / el.roff)
        elif t == "C":
            i = (el._i if ctx and ctx.mode == "tran"
                 else (x[el._k] if el._k is not None else 0.0))
        elif t in ("L", "V", "PSU"):
            i = x[el._k]
        elif t == "OA":
            i = -x[el._k]
        elif t == "I":
            i = source_value(el, ctx.t if ctx else 0.0)
        elif t == "D":
            is_ = el.is_ if el.is_ is not None else 1e-14
            nvt = (el.nf if el.nf is not None else 1.0) * VT
            i = is_ * (math.exp(min(80, (v(a) - v(c)) / nvt)) - 1)
            if el.bv and el.bv > 0:
                nvr = (el.nz if el.nz is not None else 1.0) * VT
                ibv = el.ibv if el.ibv is not None else 1e-3
                i -= ibv * (math.exp(min(80, (v(c) - v(a) - el.bv) / nvr))
                            - math.exp(-el.bv / nvr))
        elif t == "Q":
            i = el._ic
        elif t == "M":
            i = el._id
        elif t == "OAS":
            i = -x[el._k]
        elif t in ("REG", "OPT"):
            i = el._i
        elif t == "RLY":
            i = (v(el.m) - v(el.n[1])) / el.rcoil
        if el.name:
            out[el.name] = i
    return out


def set_part(net: Netlist, part: str, st: dict) -> bool:
    """Change a switch / potentiometer / sensor in a built netlist."""
    hit = False
    for el in net.elements:
        if el.part != part:
            continue
        hit = True
        if el.type == "SW":
            if el.role == "a" and "pos" in st:
                el.closed = st["pos"] == "a"
            elif el.role == "b" and "pos" in st:
                el.closed = st["pos"] == "b"
            elif not el.role and "closed" in st:
                el.closed = bool(st["closed"])
            elif not el.role and "pressed" in st:
                el.closed = bool(st["pressed"])
        elif el.type == "R" and el.role and "pos" in st:
            p = min(1.0, max(0.0, float(st["pos"])))
            el.r = max(1e-3, el.rtotal * (p if el.role == "pa" else 1 - p))
        elif el.type == "R" and not el.role and "r" in st and float(st["r"]) > 0:
            el.r = float(st["r"])
    return hit


def breakpoints(net: Netlist, tstop: float, tfrom: float = 0.0,
                events=()):
    """Edges of pulse sources + event times up to tstop."""
    bp = set()
    for el in net.elements:
        w = el.wave
        if not w or w.get("kind") != "pulse":
            continue
        td = w.get("td", 0.0)
        tr = w.get("tr", 1e-9)
        tf = w.get("tf", 1e-9)
        pw = w.get("pw", 1.0)
        per = w.get("per", math.inf)
        periodic = math.isfinite(per) and per > 0
        i0 = max(0, math.floor((tfrom - td) / per)) if periodic else 0
        cnt = (min(20000, math.ceil((tstop - td) / per) + 1)
               if periodic else 1)
        for i in range(i0, cnt):
            t0 = td + i * (per if periodic else 0)
            for t in (t0, t0 + tr, t0 + tr + pw, t0 + tr + pw + tf):
                if tfrom < t < tstop:
                    bp.add(float(f"{t:.14g}"))
    for e in events:
        if tfrom < e["t"] < tstop:
            bp.add(float(f"{e['t']:.14g}"))
    return sorted(bp)


class Stepper:
    """The transient integrator (trap/BE, breakpoints, scripted events)."""

    def __init__(self, net: Netlist, dt: float, method: str = "trap",
                 events=None):
        if not dt > 0:
            raise SimError("Set a stop time and step.")
        self.net = net
        self.dt = dt
        self.method = method
        self.op = dc_op(net)
        x = self.op.x

        def v(xx, n):
            return xx[n - 1] if n and n > 0 else 0.0

        for el in net.elements:
            if el.type == "C":
                el._v = v(x, el.n[0]) - v(x, el.n[1])
                el._i = 0.0
            elif el.type == "L":
                el._i = x[el._k]
                el._v = 0.0
        size = _layout(net, "tran")
        self.size = size
        xt = list(x[:net.nodes]) + [0.0] * (size - net.nodes)
        for el in net.elements:
            if el._k is not None and el.type == "L":
                xt[el._k] = el._i
        self.x = xt
        self.stateful = [e for e in net.elements if e.type in STATEFUL]
        self.pending = sorted(list(events or []), key=lambda e: e["t"])
        self.t = 0.0
        self.steps = 0
        self.rejected = 0
        self._h = dt
        self._use_be = True
        self._hmin = dt * 1e-6
        self._hevent = dt * 1e-3

    def _apply_due(self):
        while self.pending and self.pending[0]["t"] <= self.t * (1 + 1e-12) + 1e-18:
            e = self.pending.pop(0)
            set_part(self.net, e["part"], e.get("state") or {})
            self._use_be = True

    def advance(self, t_end: float, on_point=None):
        net = self.net
        bps = breakpoints(net, t_end + self.dt, self.t, self.pending)
        bi = 0
        self._apply_due()
        while self.t < t_end * (1 - 1e-12):
            t = self.t
            while bi < len(bps) and bps[bi] <= t * (1 + 1e-12):
                bi += 1
            hh = min(self._h, t_end - t)
            hit_bp = False
            if bi < len(bps) and t + hh >= bps[bi] * (1 - 1e-12):
                hh = bps[bi] - t
                hit_bp = True
            m = "be" if self._use_be else self.method
            builder = _Builder(net, self.size)
            try:
                xn, _ = _newton(net, self.size, self.x,
                                Ctx(mode="tran", t=t + hh, h=hh, method=m),
                                builder, 60)
            except SimError as e:
                if "singular" in str(e):
                    raise
                self._h = hh / 4
                if self._h < self._hmin:
                    raise SimError(
                        f"Transient analysis failed to converge at "
                        f"t = {fmt(t, 's')}.")
                self._use_be = True
                continue
            flips = None
            for el in self.stateful:
                q = _state_next(el, xn)
                if q != el._q:
                    flips = (flips or []) + [(el, q)]
            if flips and hh > self._hevent:
                self._h = max(self._hevent * 0.5, hh / 2)
                self.rejected += 1
                continue

            def v(xx, n):
                return xx[n - 1] if n and n > 0 else 0.0

            for el in net.elements:
                if el.type == "C":
                    vn = v(xn, el.n[0]) - v(xn, el.n[1])
                    geq = (1 if m == "be" else 2) * el.c / hh
                    el._i = (geq * (vn - el._v) if m == "be"
                             else geq * (vn - el._v) - el._i)
                    el._v = vn
                elif el.type == "L":
                    el._i = xn[el._k]
                    el._v = v(xn, el.n[0]) - v(xn, el.n[1])
            self.x = xn
            self.t = t + hh
            self.steps += 1
            if on_point:
                on_point(self.t, xn)
            self._use_be = hit_bp
            if flips:
                for el, q in flips:
                    el._q = q
                self._use_be = True
            self._apply_due()
            if self.pending or hit_bp:
                self._use_be = self._use_be or hit_bp
            self._h = (max(self._hevent, min(self.dt, hh * 4)) if flips
                       else min(self.dt, hh * 2))


def transient(net: Netlist, tstop: float, dt: float, method: str = "trap",
              max_points: int = 200000, events=None, paced: bool = False):
    """Transient analysis: {t, v, i, steps, op}."""
    if not (tstop > 0 and dt > 0):
        raise SimError("Set a stop time and step.")
    S = Stepper(net, dt, method, events or [])
    T = [0.0]
    V = [list(S.x[:net.nodes])]
    I: Dict[str, list] = {}
    cur = currents(net, S.x, Ctx(mode="dc", t=0.0))
    for k, val in cur.items():
        I[k] = [val]

    def on_point(t, xx):
        T.append(t)
        V.append(list(xx[:net.nodes]))
        cur = currents(net, xx, Ctx(mode="tran", t=t))
        for k, val in cur.items():
            I.setdefault(k, []).append(val)
        if (len(T) > max_points
                or (paced and len(T) > 2000 + max_points * t / tstop)):
            raise SimError("Too many time points — increase the step.")

    S.advance(tstop, on_point)
    return {"t": T, "v": V, "i": I, "steps": S.steps, "op": S.op}


def ac_sweep(net: Netlist, fstart: float, fstop: float, ppd: int = 20,
             input_name: str = None):
    """Small-signal AC sweep around the DC operating point."""
    if not (fstart > 0 and fstop > fstart):
        raise SimError("Set a start and stop frequency (start > 0).")
    op = dc_op(net)
    x0 = op.x
    size = _layout(net, "ac")
    builder = _Builder(net, op.size)
    builder.build(x0, Ctx(mode="dc"))

    def v0(n):
        return x0[n - 1] if n and n > 0 else 0.0

    nd = max(1, round(math.log10(fstop / fstart) * ppd))
    freqs = [fstart * (fstop / fstart) ** (i / nd) for i in range(nd + 1)]
    JAC = {"OAS", "REG", "A386", "OPT", "T555", "RLY"}

    def is_jac(el):
        return el.type in JAC or (el.type == "D" and el.bv > 0)

    jac_els = [e for e in net.elements if is_jac(e)]
    J = None
    if jac_els:
        sub = Netlist()
        sub._labels = list(net._labels)
        sub._idx = dict(net._idx)
        sub.elements = jac_els
        b2 = _Builder(sub, size)
        A, _b, _l = b2.build(x0, Ctx(mode="dc", gmin=0.0))
        J = A
    out = []
    for f in freqs:
        w = 2 * math.pi * f
        Ar = [[0.0] * size for _ in range(size)]
        Ai = [[0.0] * size for _ in range(size)]
        br = [0.0] * size
        bi = [0.0] * size

        def addR(r, c, val):
            if r and r > 0 and c and c > 0:
                Ar[r - 1][c - 1] += val

        def addI(r, c, val):
            if r and r > 0 and c and c > 0:
                Ai[r - 1][c - 1] += val

        def Gr(a, c, g):
            addR(a, a, g); addR(c, c, g); addR(a, c, -g); addR(c, a, -g)

        def Gi(a, c, g):
            addI(a, a, g); addI(c, c, g); addI(a, c, -g); addI(c, a, -g)

        for i in range(net.nodes):
            Ar[i][i] += GMIN
        if J:
            for i in range(size):
                for j in range(size):
                    Ar[i][j] += J[i][j]
        for el in jac_els:
            if (el.type == "OAS" and el.gbw > 0 and el.n[2] > 0):
                half = max(1e-3, (v0(el.n[3]) - el.hh - v0(el.n[4]) - el.hl) / 2)
                th = math.tanh(el.gain * (v0(el.n[0]) - v0(el.n[1])) / half)
                fp = el.gain * (1 - th * th)
                if fp > 0:
                    Ai[el._k][el.n[2] - 1] += f / (el.gbw / fp)

        def branch(a, c, k):
            if a and a > 0:
                Ar[a - 1][k] += 1
                Ar[k][a - 1] += 1
            if c and c > 0:
                Ar[c - 1][k] -= 1
                Ar[k][c - 1] -= 1

        for el in net.elements:
            if is_jac(el):
                continue
            a, c = el.n[0], el.n[1]
            t = el.type
            if t == "R":
                Gr(a, c, 1 / el.r)
            elif t == "SW":
                Gr(a, c, 1 / (el.ron if el.closed else el.roff))
            elif t == "C":
                Gi(a, c, w * el.c)
            elif t == "L":
                branch(a, c, el._k)
                Ai[el._k][el._k] -= w * el.l
            elif t == "V":
                branch(a, c, el._k)
                br[el._k] = 1.0 if el.name == input_name else 0.0
            elif t == "PSU":
                if not el._q:
                    branch(a, c, el._k)
                    br[el._k] = 1.0 if el.name == input_name else 0.0
                else:
                    if a and a > 0:
                        Ar[a - 1][el._k] += 1
                    if c and c > 0:
                        Ar[c - 1][el._k] -= 1
                    Ar[el._k][el._k] += 1
            elif t == "I":
                if el.name == input_name:
                    if a and a > 0:
                        br[a - 1] -= 1
                    if c and c > 0:
                        br[c - 1] += 1
            elif t == "D":
                is_ = el.is_ if el.is_ is not None else 1e-14
                nvt = (el.nf if el.nf is not None else 1.0) * VT
                Gr(a, c, is_ * math.exp(min(80, (v0(a) - v0(c)) / nvt))
                   / nvt + GMIN)
            elif t == "OA":
                k = el._k
                out2, inp, inn = el.n[2], el.n[0], el.n[1]
                vpos = el.vpos if el.vpos is not None else 12.0
                vneg = el.vneg if el.vneg is not None else -12.0
                gain = el.gain if el.gain is not None else 1e5
                half = max(1e-3, (vpos - vneg) / 2)
                th = math.tanh(gain * (v0(inp) - v0(inn)) / half)
                fp = gain * (1 - th * th)
                if out2 and out2 > 0:
                    Ar[out2 - 1][k] -= 1
                    Ar[k][out2 - 1] += 1
                    if el.gbw > 0 and fp > 0:
                        Ai[k][out2 - 1] += f / (el.gbw / fp)
                if inp and inp > 0:
                    Ar[k][inp - 1] -= fp
                if inn and inn > 0:
                    Ar[k][inn - 1] += fp
            elif t == "Q":
                p = -1 if el.pnp else 1
                is_ = el.is_ if el.is_ is not None else 1e-14
                bf = el.bf if el.bf is not None else 100.0
                br_ = el.br if el.br is not None else 1.0
                C, B, E = el.n[0], el.n[1], el.n[2]
                vbe = p * (v0(B) - v0(E))
                vbc = p * (v0(B) - v0(C))
                gbe = is_ * math.exp(min(80, vbe / VT)) / VT
                gbc = is_ * math.exp(min(80, vbc / VT)) / VT
                dIc_be = gbe
                dIc_bc = -gbc - gbc / br_
                dIb_be = gbe / bf + GMIN
                dIb_bc = gbc / br_ + GMIN

                def st(node, dbe, dbc):
                    if not node or node <= 0:
                        return
                    addR(node, B, dbe + dbc)
                    addR(node, E, -dbe)
                    addR(node, C, -dbc)

                st(C, dIc_be, dIc_bc)
                st(B, dIb_be, dIb_bc)
                st(E, -(dIc_be + dIb_be), -(dIc_bc + dIb_bc))
            elif t == "M":
                p = -1 if el.pnp else 1
                vth = el.vth if el.vth is not None else 2.0
                kp = el.kp if el.kp is not None else 0.1
                lam = el.lam if el.lam is not None else 0.01
                D, Gt, S = el.n[0], el.n[1], el.n[2]
                vds = p * (v0(D) - v0(S))
                if vds < 0:
                    D, S = S, D
                    vds = -vds
                vov = p * (v0(Gt) - v0(S)) - vth
                gm = 0.0
                gds = GMIN
                if vov > 0:
                    if vds < vov:
                        gm = kp * vds * (1 + lam * vds)
                        gds += (kp * (vov - vds) * (1 + lam * vds)
                                + kp * (vov * vds - vds * vds / 2) * lam)
                    else:
                        gm = kp * vov * (1 + lam * vds)
                        gds += kp / 2 * vov * vov * lam

                def stm(node, sign):
                    if not node or node <= 0:
                        return
                    addR(node, Gt, sign * gm)
                    addR(node, D, sign * gds)
                    addR(node, S, -sign * (gm + gds))

                stm(D, 1)
                stm(S, -1)
        xr, xi = solve_complex(Ar, Ai, br, bi)
        out.append({"re": xr[:net.nodes], "im": xi[:net.nodes]})
    return {"f": freqs, "x": out, "op": op}

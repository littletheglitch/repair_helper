// Interactive circuit simulator: a schematic editor on a grid and a Modified Nodal Analysis solver
// with DC operating point, AC sweep, and transient analysis (trapezoidal / backward Euler with
// Newton–Raphson for diodes, LEDs, transistors, and saturating op-amps).
'use strict';

/** Engineering notation: parse "4k7", "2.2µ", "100nF", "1M", "10mA", "3V3"; format with SI prefixes. */
const EN = (() => {
  const PREFIX = { f: -15, p: -12, n: -9, u: -6, 'µ': -6, 'μ': -6, m: -3, k: 3, K: 3, M: 6, G: 9, T: 12 };
  const UNITS = ['Ω', 'R', 'F', 'H', 'A', 'V', 'W', 'Hz', 's', 'C'];
  const isUnit = u => u === '' || UNITS.includes(u) || /^ohms?$/i.test(u) || /^hz$/i.test(u);
  function parse(str) {
    if (typeof str === 'number') return str;
    const s = String(str ?? '').trim().replace(/\s+/g, '').replace(/_/g, '');
    if (!s) return NaN;
    let m = s.match(/^([+-]?\d+)([pnuµμmkKMGTRV])(\d+)([A-Za-zΩ]*)$/);
    if (m && isUnit(m[4])) return parseFloat(`${m[1]}.${m[3]}`) * 10 ** (m[2] === 'R' || m[2] === 'V' ? 0 : PREFIX[m[2]]);
    m = s.match(/^([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)([A-Za-zµμΩ]*)$/);
    if (!m) return NaN;
    const num = parseFloat(m[1]), suf = m[2];
    if (/^meg/i.test(suf)) return num * 1e6;
    if (suf === 'm') return num * 1e-3;
    if (isUnit(suf)) return num;
    if (suf[0] in PREFIX && isUnit(suf.slice(1))) return num * 10 ** PREFIX[suf[0]];
    return NaN;
  }
  const PFX = { '-15': 'f', '-12': 'p', '-9': 'n', '-6': 'µ', '-3': 'm', 0: '', 3: 'k', 6: 'M', 9: 'G', 12: 'T' };
  function fmt(v, unit = '', sig = 4) {
    if (v === null || v === undefined || Number.isNaN(v)) return '—';
    if (!isFinite(v)) return (v < 0 ? '−' : '') + '∞ ' + unit;
    if (Math.abs(v) < 1e-15) return '0 ' + unit;
    let e = Math.floor(Math.log10(Math.abs(v)) / 3) * 3;
    e = Math.max(-15, Math.min(12, e));
    let mant = Number((v / 10 ** e).toPrecision(sig));
    if (Math.abs(mant) >= 1000 && e < 12) { e += 3; mant = Number((v / 10 ** e).toPrecision(sig)); }
    return `${mant} ${PFX[e]}${unit}`.trim();
  }
  /** Compact form for SPICE netlists: 4.7k, 100n, 1meg. */
  function spice(v) {
    if (!isFinite(v)) return String(v);
    if (v === 0) return '0';
    const S = [[1e12, 'T'], [1e9, 'G'], [1e6, 'meg'], [1e3, 'k'], [1, ''], [1e-3, 'm'], [1e-6, 'u'], [1e-9, 'n'], [1e-12, 'p'], [1e-15, 'f']];
    for (const [m, p] of S) if (Math.abs(v) >= m * 0.9999) return Number((v / m).toPrecision(6)) + p;
    return String(v);
  }
  return { parse, fmt, spice };
})();

// =============================================================================================
// Solver
// =============================================================================================
const SIM = (() => {
  const VT = 0.025852; // thermal voltage kT/q at 300 K
  const SIM_VT = VT;
  const GMIN = 1e-12;

  /** Dense Gaussian elimination with partial pivoting. A is an array of Float64Array rows. */
  function solve(A, b) {
    const n = b.length;
    for (let c = 0; c < n; c++) {
      let p = c, best = Math.abs(A[c][c]);
      for (let r = c + 1; r < n; r++) { const v = Math.abs(A[r][c]); if (v > best) { best = v; p = r; } }
      if (best < 1e-30) throw new Error('singular');
      if (p !== c) { const t = A[p]; A[p] = A[c]; A[c] = t; const tb = b[p]; b[p] = b[c]; b[c] = tb; }
      const piv = A[c][c], rowc = A[c];
      for (let r = c + 1; r < n; r++) {
        const f = A[r][c] / piv;
        if (f === 0) continue;
        const row = A[r];
        for (let j = c; j < n; j++) row[j] -= f * rowc[j];
        b[r] -= f * b[c];
      }
    }
    const x = new Float64Array(n);
    for (let r = n - 1; r >= 0; r--) {
      let s = b[r];
      const row = A[r];
      for (let j = r + 1; j < n; j++) s -= row[j] * x[j];
      x[r] = s / row[r];
    }
    return x;
  }

  /** Complex dense solve: A = Ar + jAi, b = br + jbi. */
  function solveComplex(Ar, Ai, br, bi) {
    const n = br.length;
    for (let c = 0; c < n; c++) {
      let p = c, best = Ar[c][c] ** 2 + Ai[c][c] ** 2;
      for (let r = c + 1; r < n; r++) { const v = Ar[r][c] ** 2 + Ai[r][c] ** 2; if (v > best) { best = v; p = r; } }
      if (best < 1e-60) throw new Error('singular');
      if (p !== c) {
        [Ar[p], Ar[c]] = [Ar[c], Ar[p]]; [Ai[p], Ai[c]] = [Ai[c], Ai[p]];
        [br[p], br[c]] = [br[c], br[p]]; [bi[p], bi[c]] = [bi[c], bi[p]];
      }
      const pr = Ar[c][c], pi = Ai[c][c], d = pr * pr + pi * pi;
      for (let r = c + 1; r < n; r++) {
        const ar = Ar[r][c], ai = Ai[r][c];
        if (ar === 0 && ai === 0) continue;
        const fr = (ar * pr + ai * pi) / d, fi = (ai * pr - ar * pi) / d; // f = a / piv
        for (let j = c; j < n; j++) {
          const xr = Ar[c][j], xi = Ai[c][j];
          Ar[r][j] -= fr * xr - fi * xi; Ai[r][j] -= fr * xi + fi * xr;
        }
        const xr = br[c], xi = bi[c];
        br[r] -= fr * xr - fi * xi; bi[r] -= fr * xi + fi * xr;
      }
    }
    const xr = new Float64Array(n), xi = new Float64Array(n);
    for (let r = n - 1; r >= 0; r--) {
      let sr = br[r], si = bi[r];
      for (let j = r + 1; j < n; j++) { sr -= Ar[r][j] * xr[j] - Ai[r][j] * xi[j]; si -= Ar[r][j] * xi[j] + Ai[r][j] * xr[j]; }
      const pr = Ar[r][r], pi = Ai[r][r], d = pr * pr + pi * pi;
      xr[r] = (sr * pr + si * pi) / d; xi[r] = (si * pr - sr * pi) / d;
    }
    return [xr, xi];
  }

  /** SPICE-style p-n junction voltage limiting, keeps Newton–Raphson from overshooting exp(). */
  function pnjlim(vnew, vold, nvt, vcrit) {
    if (vnew > vcrit && Math.abs(vnew - vold) > 2 * nvt) {
      if (vold > 0) {
        const arg = 1 + (vnew - vold) / nvt;
        vnew = arg > 0 ? vold + nvt * Math.log(arg) : vcrit;
      } else {
        vnew = nvt * Math.log(vnew / nvt);
      }
      return [vnew, true];
    }
    return [vnew, false];
  }
  /** exp with linear continuation above x = 80 to avoid overflow. */
  function exl(x) { if (x > 80) { const e = Math.exp(80); return [e * (1 + x - 80), e]; } const e = Math.exp(x); return [e, e]; }
  /** Smooth max(0, u) with knee width s → [value, slope]. */
  function softplus(u, s) {
    const z = u / s;
    if (z > 30) return [u, 1];
    if (z < -30) return [s * Math.exp(z), Math.exp(z)];
    const e = Math.exp(z);
    return [s * Math.log1p(e), e / (1 + e)];
  }
  /** Smooth min(a, b) → [value, d/da, d/db]. */
  function softmin(a, b, s) { const [sp, sg] = softplus(a - b, s); return [a - sp, 1 - sg, sg]; }

  // Op-amp presets: output headroom to each rail (V), open-loop gain, gain-bandwidth (Hz, AC only), quiescent
  // current per amplifier (A). From the TI LM358, TL072 and NE5532 datasheets (typical figures, light load).
  const OPAMPS = {
    ideal: { label: 'Ideal (rail to rail)', hh: 0, hl: 0, gain: 1e5, gbw: 1e6, iq: 0 },
    LM358: { label: 'LM358 (single supply)', hh: 1.5, hl: 0.02, gain: 1e5, gbw: 0.7e6, iq: 0.35e-3 },
    TL072: { label: 'TL072 (JFET input)', hh: 1.5, hl: 1.5, gain: 2e5, gbw: 3e6, iq: 1.4e-3 },
    NE5532: { label: 'NE5532 (low noise audio)', hh: 1.2, hl: 1.2, gain: 1e5, gbw: 10e6, iq: 4e-3 },
  };

  /**
   * Discrete state the next accepted time point would give a stateful part (555 latch, relay armature), or
   * undefined for parts without state. Evaluated between steps, never inside Newton, so it cannot stall it.
   */
  function stateNext(el, x) {
    const v = n => (n > 0 ? x[n - 1] : 0);
    if (el.type === 'T555') {
      const [gnd, trig, , reset, ctrl, thr] = el.n;
      const g = v(gnd), vc = v(ctrl) - g;
      if (v(reset) - g < 0.7) return 0;
      if (v(trig) - g < vc / 2) return 1;      // trigger wins over threshold, as in the NE555
      if (v(thr) - g > vc) return 0;
      return el._q;
    }
    if (el.type === 'PSU') {
      // bench supply: constant voltage until the load asks for more than the limit, then constant current
      if (!el._q && -x[el._k] > el.ilim * (1 + 1e-9)) return 1;
      if (el._q && v(el.n[0]) - v(el.n[1]) > el.vset) return 0;
      return el._q;
    }
    if (el.type === 'RLY') {
      const i = Math.abs((v(el.m) - v(el.n[1])) / el.rcoil);
      if (!el._q && i >= el.ipull) return 1;
      if (el._q && i <= el.idrop) return 0;
      return el._q;
    }
    return undefined;
  }
  const STATEFUL = new Set(['T555', 'RLY', 'PSU']);

  /** Change the interactive state of a part (switch, push button, SPDT, potentiometer) in a built netlist. */
  function setPart(net, part, st) {
    let hit = false;
    for (const el of net.elements) {
      if (el.part !== part) continue;
      hit = true;
      if (el.type === 'SW') {
        if (el.role === 'a' && st.pos !== undefined) el.closed = st.pos === 'a';
        else if (el.role === 'b' && st.pos !== undefined) el.closed = st.pos === 'b';
        else if (!el.role && st.closed !== undefined) el.closed = !!st.closed;
        else if (!el.role && st.pressed !== undefined) el.closed = !!st.pressed;
      } else if (el.type === 'R' && el.role && st.pos !== undefined) {
        const p = Math.min(1, Math.max(0, +st.pos));
        el.r = Math.max(1e-3, el.rtotal * (el.role === 'pa' ? p : 1 - p));
      }
      // a sensor (LDR, thermistor) seen by the light or the temperature changing: a new resistance
      else if (el.type === 'R' && !el.role && st.r !== undefined && +st.r > 0) el.r = +st.r;
    }
    return hit;
  }

  /** Value of an independent source at time t. */
  function sourceValue(el, t) {
    const w = el.wave || { kind: 'dc' };
    if (w.kind === 'pulse') {
      const { v1 = 0, v2 = 1, td = 0, tr = 1e-9, tf = 1e-9, pw = 1, per = Infinity } = w;
      if (t < td) return v1;
      let tt = t - td;
      if (isFinite(per) && per > 0) tt %= per;
      if (tt < tr) return v1 + (v2 - v1) * tt / tr;
      if (tt < tr + pw) return v2;
      if (tt < tr + pw + tf) return v2 + (v1 - v2) * (tt - tr - pw) / tf;
      return v1;
    }
    if (w.kind === 'sine') {
      const { vo = 0, va = 1, freq = 1000, td = 0, phase = 0 } = w;
      if (t < td) return vo + va * Math.sin(phase * Math.PI / 180);
      return vo + va * Math.sin(2 * Math.PI * freq * (t - td) + phase * Math.PI / 180);
    }
    return el.dc ?? 0;
  }

  /** Edges of pulse sources up to tstop, so the time step can land on them. */
  function breakpoints(net, tstop, tfrom = 0, events = []) {
    const bp = new Set();
    for (const el of net.elements) {
      const w = el.wave;
      if (!w || w.kind !== 'pulse') continue;
      const { td = 0, tr = 1e-9, tf = 1e-9, pw = 1, per = Infinity } = w;
      const periodic = isFinite(per) && per > 0;
      const i0 = periodic ? Math.max(0, Math.floor((tfrom - td) / per)) : 0;
      const n = periodic ? Math.min(20000, Math.ceil((tstop - td) / per) + 1) : 1;
      for (let i = i0; i < n; i++) {
        const t0 = td + i * (periodic ? per : 0);
        for (const t of [t0, t0 + tr, t0 + tr + pw, t0 + tr + pw + tf]) if (t > tfrom && t > 0 && t < tstop) bp.add(+t.toPrecision(14));
      }
    }
    for (const e of events) if (e.t > tfrom && e.t < tstop) bp.add(+e.t.toPrecision(14));
    return [...bp].sort((a, b) => a - b);
  }

  /** Assign unknown indices: node voltages 1..N then branch currents for V, L, op-amps, and ICs. */
  function layout(net, mode) {
    let k = net.nodes;
    for (const el of net.elements) {
      el._k = undefined;
      if (el.type === 'V' || el.type === 'L' || el.type === 'OA' || el.type === 'OAS' || el.type === 'PSU') el._k = k++;
      else if (el.type === 'C' && mode === 'dc' && el.ic !== undefined && el.ic !== null && isFinite(el.ic)) el._k = k++;
    }
    return k;
  }

  /**
   * Build the linearised MNA system around x.
   * ctx: {mode: 'dc'|'tran', t, h, method: 'trap'|'be', scale (source stepping), gmin}
   * Returns {A, b, limited}.
   */
  function build(net, size, x, ctx) {
    const A = Array.from({ length: size }, () => new Float64Array(size));
    const b = new Float64Array(size);
    const N = net.nodes;
    const v = n => (n > 0 ? x[n - 1] : 0);
    const add = (r, c, val) => { if (r > 0 && c > 0) A[r - 1][c - 1] += val; };
    const G = (a, c, g) => { add(a, a, g); add(c, c, g); add(a, c, -g); add(c, a, -g); };
    const rhs = (n, val) => { if (n > 0) b[n - 1] += val; };
    // branch row/column helpers use absolute matrix indices
    const Ab = (r, c, val) => { A[r][c] += val; };
    const nodeCol = (n, rowAbs, val) => { if (n > 0) A[rowAbs][n - 1] += val; };
    const nodeRow = (n, colAbs, val) => { if (n > 0) A[n - 1][colAbs] += val; };
    let limited = false;
    const gmin = ctx.gmin ?? GMIN;
    for (let i = 0; i < N; i++) A[i][i] += gmin;
    const scale = ctx.scale ?? 1;
    /** A device current I0 leaving node p and entering node q, linearised: d = [[node, dI/dV], …] at the present x. */
    const nlI = (p, q, I0, d) => {
      let lin = I0;
      for (const [n, g] of d) { lin -= g * v(n); if (n <= 0) continue; if (p > 0) A[p - 1][n - 1] += g; if (q > 0) A[q - 1][n - 1] -= g; }
      if (p > 0) b[p - 1] -= lin;
      if (q > 0) b[q - 1] += lin;
    };

    for (const el of net.elements) {
      const [a, c, d] = el.n;
      switch (el.type) {
        case 'R': G(a, c, 1 / el.r); break;
        case 'SW': G(a, c, el.closed ? 1 / (el.ron ?? 1e-3) : 1 / (el.roff ?? 1e9)); break;
        case 'C': {
          if (ctx.mode === 'dc') {
            if (el._k !== undefined) { // initial condition held by a voltage source during the operating point
              nodeRow(a, el._k, 1); nodeRow(c, el._k, -1); nodeCol(a, el._k, 1); nodeCol(c, el._k, -1); b[el._k] = el.ic;
            }
            break;
          }
          const geq = (ctx.method === 'be' ? 1 : 2) * el.c / ctx.h;
          const ieq = ctx.method === 'be' ? geq * el._v : geq * el._v + el._i;
          G(a, c, geq); rhs(a, ieq); rhs(c, -ieq);
          break;
        }
        case 'L': {
          const k = el._k;
          nodeRow(a, k, 1); nodeRow(c, k, -1); nodeCol(a, k, 1); nodeCol(c, k, -1);
          if (ctx.mode === 'tran') {
            const req = (ctx.method === 'be' ? 1 : 2) * el.l / ctx.h;
            Ab(k, k, -req);
            b[k] = ctx.method === 'be' ? -req * el._i : -req * el._i - el._v;
          }
          break;
        }
        case 'V': {
          const k = el._k;
          nodeRow(a, k, 1); nodeRow(c, k, -1); nodeCol(a, k, 1); nodeCol(c, k, -1);
          b[k] = scale * sourceValue(el, ctx.mode === 'tran' ? ctx.t : 0);
          break;
        }
        case 'PSU': {
          // n = [+, −]: a bench supply — a voltage source (CV) or, past its current limit, a current source (CC)
          const k = el._k;
          nodeRow(a, k, 1); nodeRow(c, k, -1);
          if (!el._q) { nodeCol(a, k, 1); nodeCol(c, k, -1); b[k] = scale * el.vset; } else { Ab(k, k, 1); b[k] = -scale * el.ilim; }
          break;
        }
        case 'I': {
          const iv = scale * sourceValue(el, ctx.mode === 'tran' ? ctx.t : 0);
          rhs(a, -iv); rhs(c, iv);
          break;
        }
        case 'D': {
          const nvt = (el.nf ?? 1) * (el.vt ?? VT);
          const is = el.is ?? 1e-14;
          const vcrit = nvt * Math.log(nvt / (Math.SQRT2 * is));
          let vd = v(a) - v(c);
          if (el._vd !== undefined) { const [vl, lim] = pnjlim(vd, el._vd, nvt, vcrit); vd = vl; limited ||= lim; }
          el._vd = vd;
          const [e, ed] = exl(vd / nvt);
          const id = is * (e - 1);
          const gd = is * ed / nvt + gmin;
          const ieq = id - gd * vd;
          G(a, c, gd); rhs(a, -ieq); rhs(c, ieq);
          if (el.bv > 0) {
            // reverse breakdown (zener): ibv·exp((v(c) − v(a) − bv)/(nz·Vt)) flowing cathode → anode
            const nvr = (el.nz ?? 1) * (el.vt ?? VT), ibv = el.ibv ?? 1e-3, vcr = nvr * Math.log(nvr / (Math.SQRT2 * ibv));
            let w = v(c) - v(a) - el.bv;
            if (el._vr !== undefined) { const [wl, lim] = pnjlim(w, el._vr, nvr, vcr); w = wl; limited ||= lim; }
            el._vr = w;
            const [er, erd] = exl(w / nvr);
            const ir = ibv * (er - Math.exp(-el.bv / nvr)), gr = ibv * erd / nvr + gmin;
            const ieqr = ir - gr * (w + el.bv);
            G(c, a, gr); rhs(c, -ieqr); rhs(a, ieqr);
          }
          break;
        }
        case 'OAS': {
          // n = [in+, in-, out, V+, V-]: op-amp whose output swings between the supply pins less the headroom.
          const k = el._k, [inp, inn, out, vp, vn] = el.n, gain = el.gain ?? 1e5;
          const vhi = v(vp) - (el.hh ?? 0), vlo = v(vn) + (el.hl ?? 0);
          const mid = (vhi + vlo) / 2, rawHalf = (vhi - vlo) / 2, half = Math.max(1e-3, rawHalf);
          const vd = v(inp) - v(inn), th = Math.tanh(gain * vd / half);
          const f = mid + half * th, fp = gain * (1 - th * th);
          const dfh = rawHalf > 1e-3 ? th - (1 - th * th) * gain * vd / half : 0;
          const dvp = 0.5 + 0.5 * dfh, dvn = 0.5 - 0.5 * dfh;
          nodeRow(out, k, -1);
          nodeCol(out, k, 1); nodeCol(inp, k, -fp); nodeCol(inn, k, fp); nodeCol(vp, k, -dvp); nodeCol(vn, k, -dvn);
          b[k] = f - fp * vd - dvp * v(vp) - dvn * v(vn);
          if (el.iq) { const t2 = Math.tanh(v(vp) - v(vn)); nlI(vp, vn, el.iq * t2, [[vp, el.iq * (1 - t2 * t2)], [vn, -el.iq * (1 - t2 * t2)]]); }
          break;
        }
        case 'REG': {
          // n = [in, ref, out]: series regulator holding out at ref + vref, or in − dropout when the input is low.
          // 78xx: ref is the GND pin; LM317: ref is ADJ (vref 1.25 V). The pass device only sources current.
          const [inn, ref, out] = el.n, g = el.g ?? 50, s = 0.001;
          const [T, dTa, dTb] = softmin(v(ref) + el.vref, v(inn) - el.vdo, 0.05);
          const [I, sg] = softplus(T - v(out), s);
          const gs = g * sg;
          nlI(inn, out, g * I, [[ref, gs * dTa], [inn, gs * dTb], [out, -gs]]);
          G(out, ref, gmin * 10);
          if (el.iq) { const t2 = Math.tanh((v(inn) - v(ref)) / 0.5); nlI(inn, ref, el.iq * t2, [[inn, el.iq * (1 - t2 * t2) / 0.5], [ref, -el.iq * (1 - t2 * t2) / 0.5]]); }
          el._i = g * I;
          break;
        }
        case 'A386': {
          // n = [in+, in-, out, Vs, GND]: LM386 — inputs 50 kΩ to ground, output biased at Vs/2, gain el.gain.
          const [inp, inn, out, vs, gnd] = el.n, gain = el.gain ?? 20, go = 1 / (el.rout ?? 0.2), hr = el.headroom ?? 0.6;
          G(inp, gnd, 1 / 50e3); G(inn, gnd, 1 / 50e3);
          // a limiter that stays linear almost to the rails: s(u) = u / (1 + u⁴)^¼ (the gain is open loop)
          const mid = (v(vs) + v(gnd)) / 2, rawHalf = (v(vs) - v(gnd)) / 2 - hr, half = Math.max(1e-3, rawHalf);
          const vd = v(inp) - v(inn), u = gain * vd / half, q4 = 1 + u * u * u * u, th = u / Math.pow(q4, 0.25), ds = Math.pow(q4, -1.25);
          const f = mid + half * th, fp = gain * ds;
          const dfh = rawHalf > 1e-3 ? th - u * ds : 0;
          // output current from the Vs pin into out: go·(f − v(out))
          nlI(vs, out, go * (f - v(out)), [[inp, go * fp], [inn, -go * fp], [vs, go * (0.5 + 0.5 * dfh)], [gnd, go * (0.5 - 0.5 * dfh)], [out, -go]]);
          if (el.iq) { const t2 = Math.tanh(v(vs) - v(gnd)); nlI(vs, gnd, el.iq * t2, [[vs, el.iq * (1 - t2 * t2)], [gnd, -el.iq * (1 - t2 * t2)]]); }
          break;
        }
        case 'OPT': {
          // n = [anode, cathode, emitter, collector]: phototransistor current CTR·I_LED, saturating near Vce = 0.
          const [an_, ka, em, co] = el.n, nvt = (el.nf ?? 2) * (el.vt ?? VT), is = el.is ?? 1e-18, ctr = el.ctr ?? 1, vs = el.vsat ?? 0.15;
          const [e, ed] = exl((v(an_) - v(ka)) / nvt);
          const If = Math.max(0, is * (e - 1)), dIf = is * ed / nvt;
          const vce = v(co) - v(em), th = Math.tanh(vce / vs);
          const I = ctr * If * th, dA = ctr * dIf * th, dC = ctr * If * (1 - th * th) / vs;
          nlI(co, em, I, [[an_, dA], [ka, -dA], [co, dC], [em, -dC]]);
          G(co, em, gmin * 100);
          el._i = I;
          break;
        }
        case 'T555': {
          // n = [GND, TRIG, OUT, RESET, CTRL, THR, DIS, VCC]; el.lo is the internal 1/3 node of the divider.
          const [gnd, , out, , ctrl, , dis, vcc] = el.n, q = el._q ? 1 : 0, ro = el.rout ?? 10;
          G(vcc, ctrl, 1 / 5e3); G(ctrl, el.lo, 1 / 5e3); G(el.lo, gnd, 1 / 5e3);
          if (q) {
            // output high: Vcc − vdrop behind ro, fed from the VCC pin
            G(vcc, out, 1 / ro); rhs(vcc, (el.vdrop ?? 1.7) / ro); rhs(out, -(el.vdrop ?? 1.7) / ro);
            G(dis, gnd, 1e-9);
          } else {
            G(out, gnd, 1 / ro);
            G(dis, gnd, 1 / (el.rdis ?? 10));
          }
          if (el.iq) G(vcc, gnd, el.iq / 10);
          break;
        }
        case 'RLY': {
          // n = [coil+, coil-, COM, NO, NC]; coil resistance from el.m (after the coil inductance) to coil-.
          const [, c2, com, no, nc] = el.n;
          G(el.m, c2, 1 / el.rcoil);
          G(com, no, el._q ? 1 / (el.ron ?? 0.05) : 1e-9);
          G(com, nc, el._q ? 1e-9 : 1 / (el.ron ?? 0.05));
          break;
        }
        case 'OA': {
          // n = [in+, in-, out]; ideal-input op-amp whose output follows a saturating gain.
          const k = el._k, out = el.n[2], inp = el.n[0], inn = el.n[1];
          const vpos = el.vpos ?? 12, vneg = el.vneg ?? -12, gain = el.gain ?? 1e5;
          const mid = (vpos + vneg) / 2, half = Math.max(1e-3, (vpos - vneg) / 2);
          const vd = v(inp) - v(inn);
          const th = Math.tanh(gain * vd / half);
          const f = mid + half * th, fp = gain * (1 - th * th);
          nodeRow(out, k, -1); // source current i flows into the output node
          nodeCol(out, k, 1); nodeCol(inp, k, -fp); nodeCol(inn, k, fp);
          b[k] = f - fp * vd;
          break;
        }
        case 'Q': {
          // n = [collector, base, emitter]; Ebers–Moll transport model.
          const p = el.pnp ? -1 : 1, is = el.is ?? 1e-14, bf = el.bf ?? 100, br = el.br ?? 1, VT = el.vt ?? SIM_VT;
          const vcrit = VT * Math.log(VT / (Math.SQRT2 * is));
          const C = el.n[0], B = el.n[1], E = el.n[2];
          let vbe = p * (v(B) - v(E)), vbc = p * (v(B) - v(C));
          if (el._vbe !== undefined) {
            const [a1, l1] = pnjlim(vbe, el._vbe, VT, vcrit); const [a2, l2] = pnjlim(vbc, el._vbc, VT, vcrit);
            vbe = a1; vbc = a2; limited ||= l1 || l2;
          }
          el._vbe = vbe; el._vbc = vbc;
          const [ebe, gbeE] = exl(vbe / VT), [ebc, gbcE] = exl(vbc / VT);
          const gbe = is * gbeE / VT, gbc = is * gbcE / VT;
          const ic = is * (ebe - ebc) - is / br * (ebc - 1);
          const ib = is / bf * (ebe - 1) + is / br * (ebc - 1);
          const dIc_be = gbe, dIc_bc = -gbc - gbc / br, dIb_be = gbe / bf + gmin, dIb_bc = gbc / br + gmin;
          // In real node voltages: vbe_r = vB − vE, vbc_r = vB − vC (device-space u = p·v_r).
          const vber = vbe / p, vbcr = vbc / p;
          const stampTerm = (node, I0, dbe, dbc) => {
            if (node <= 0) { return; }
            const r = node - 1;
            if (B > 0) A[r][B - 1] += dbe + dbc;
            if (E > 0) A[r][E - 1] -= dbe;
            if (C > 0) A[r][C - 1] -= dbc;
            b[r] -= p * I0 - dbe * vber - dbc * vbcr;
          };
          stampTerm(C, ic, dIc_be, dIc_bc);
          stampTerm(B, ib, dIb_be, dIb_bc);
          stampTerm(E, -(ic + ib), -(dIc_be + dIb_be), -(dIc_bc + dIb_bc));
          el._ic = p * ic; el._ib = p * ib;
          break;
        }
        case 'M': {
          // n = [drain, gate, source]; square-law MOSFET with channel-length modulation.
          const p = el.pmos ? -1 : 1, vth = el.vth ?? 2, kp = el.kp ?? 0.1, lam = el.lambda ?? 0.01;
          let D = el.n[0]; const Gt = el.n[1]; let S = el.n[2];
          let vds = p * (v(D) - v(S));
          if (vds < 0) { [D, S] = [S, D]; vds = -vds; }
          const vgs = p * (v(Gt) - v(S));
          const vov = vgs - vth;
          let id = 0, gm = 0, gds = 0;
          if (vov > 0) {
            if (vds < vov) { id = kp * (vov * vds - vds * vds / 2) * (1 + lam * vds); gm = kp * vds * (1 + lam * vds); gds = kp * (vov - vds) * (1 + lam * vds) + kp * (vov * vds - vds * vds / 2) * lam; }
            else { id = kp / 2 * vov * vov * (1 + lam * vds); gm = kp * vov * (1 + lam * vds); gds = kp / 2 * vov * vov * lam; }
          }
          gds += gmin;
          const vgsr = vgs / p, vdsr = vds / p;
          const stamp = (node, sign) => {
            if (node <= 0) return;
            const r = node - 1;
            if (Gt > 0) A[r][Gt - 1] += sign * gm;
            if (D > 0) A[r][D - 1] += sign * gds;
            if (S > 0) A[r][S - 1] -= sign * (gm + gds);
            b[r] -= sign * (p * id - gm * vgsr - gds * vdsr);
          };
          stamp(D, 1); stamp(S, -1);
          el._id = p * id * (D === el.n[0] ? 1 : -1);
          break;
        }
      }
    }
    return { A, b, limited };
  }

  function newton(net, size, x0, ctx, maxIter = 200) {
    let x = Float64Array.from(x0);
    for (let it = 0; it < maxIter; it++) {
      const { A, b, limited } = build(net, size, x, ctx);
      let xn;
      try { xn = solve(A, b); } catch (e) { throw new Error('The circuit matrix is singular — check for floating parts, a missing ground, or a loop of voltage sources.'); }
      let dmax = 0;
      for (let i = 0; i < size; i++) {
        if (!isFinite(xn[i])) throw new Error('diverged');
        dmax = Math.max(dmax, Math.abs(xn[i] - x[i]) / (1e-6 + 1e-6 * Math.abs(xn[i])));
      }
      x = xn;
      if (dmax < 1 && !limited && it > 0) return { x, iterations: it + 1 };
    }
    throw new Error('Newton–Raphson did not converge');
  }

  function resetJunctions(net) {
    for (const el of net.elements) { el._vd = undefined; el._vbe = undefined; el._vbc = undefined; el._vr = undefined; }
  }

  /**
   * DC operating point with gmin and source stepping as fallbacks. Stateful parts (555 latch, relay) start in
   * their initial state and are re-solved until the state is consistent with the solution (a few passes).
   */
  function dcOp(net) {
    const stateful = net.elements.filter(e => STATEFUL.has(e.type));
    for (const el of stateful) if (el._q === undefined) el._q = el.q0 ?? 0;
    let r = dcOp1(net);
    for (let pass = 0; pass < 12 && stateful.length; pass++) {
      let changed = false;
      for (const el of stateful) { const q = stateNext(el, r.x); if (q !== el._q) { el._q = q; changed = true; } }
      if (!changed) break;
      r = dcOp1(net);
    }
    return r;
  }
  function dcOp1(net) {
    const size = layout(net, 'dc');
    resetJunctions(net);
    const zero = new Float64Array(size);
    try { return { ...newton(net, size, zero, { mode: 'dc' }), size }; } catch (e1) {
      if (/singular/.test(e1.message)) throw e1;
      let x = zero;
      try {
        resetJunctions(net);
        for (const g of [1e-2, 1e-3, 1e-4, 1e-5, 1e-6, 1e-7, 1e-8, 1e-9, 1e-10, 1e-11, 1e-12]) x = newton(net, size, x, { mode: 'dc', gmin: g }).x;
        return { x, iterations: -1, size, method: 'gmin stepping' };
      } catch (e2) {
        resetJunctions(net);
        x = zero;
        for (let s = 0.05; s <= 1.0001; s += 0.05) x = newton(net, size, x, { mode: 'dc', scale: Math.min(1, s) }, 300).x;
        return { x, iterations: -1, size, method: 'source stepping' };
      }
    }
  }

  /** Branch current of each element (SPICE sign: positive from its first terminal through it to the second). */
  function currents(net, x, ctx) {
    const v = n => (n > 0 ? x[n - 1] : 0);
    const out = {};
    for (const el of net.elements) {
      const [a, c] = el.n;
      let i = null;
      switch (el.type) {
        case 'R': i = (v(a) - v(c)) / el.r; break;
        case 'SW': i = (v(a) - v(c)) * (el.closed ? 1 / (el.ron ?? 1e-3) : 1 / (el.roff ?? 1e9)); break;
        case 'C': i = ctx && ctx.mode === 'tran' ? el._i : (el._k !== undefined ? x[el._k] : 0); break;
        case 'L': case 'V': case 'PSU': i = x[el._k]; break;
        case 'OA': i = -x[el._k]; break; // current delivered by the output into the circuit, sign flipped to "out of the op-amp"
        case 'I': i = sourceValue(el, ctx && ctx.t || 0); break;
        case 'D': {
          const is = el.is ?? 1e-14, nvt = (el.nf ?? 1) * (el.vt ?? VT); i = is * (Math.exp(Math.min(80, (v(a) - v(c)) / nvt)) - 1);
          // a zener's reverse breakdown current, as the solver stamps it (cathode → anode, so negative here)
          if (el.bv > 0) { const nvr = (el.nz ?? 1) * (el.vt ?? VT), ibv = el.ibv ?? 1e-3; i -= ibv * (Math.exp(Math.min(80, (v(c) - v(a) - el.bv) / nvr)) - Math.exp(-el.bv / nvr)); }
          break;
        }
        case 'Q': i = el._ic ?? 0; break;
        case 'M': i = el._id ?? 0; break;
        case 'OAS': i = -x[el._k]; break;
        case 'REG': case 'OPT': i = el._i ?? 0; break;
        case 'RLY': i = (v(el.m) - v(el.n[1])) / el.rcoil; break;
      }
      if (el.name) out[el.name] = i;
    }
    return out;
  }

  /**
   * A transient integrator that can be advanced piecewise — the batch analysis below runs it to the stop time,
   * and the page's live mode advances it a little each animation frame while switches are clicked.
   * opts: {dt (largest step), method 'trap'|'be', events: [{t, part, state}] (scripted switch changes)}.
   * Stateful parts (555, relay) change state only between steps; a step across a change is halved until it is
   * shorter than dt/1000, so threshold crossings land within that of the true time.
   */
  function stepper(net, { dt, method = 'trap', events = [] } = {}) {
    if (!(dt > 0)) throw new Error('Set a stop time and step.');
    const op = dcOp(net);
    let x = op.x;
    const v = (xx, n) => (n > 0 ? xx[n - 1] : 0);
    for (const el of net.elements) {
      if (el.type === 'C') { el._v = v(x, el.n[0]) - v(x, el.n[1]); el._i = 0; }
      if (el.type === 'L') { el._i = x[el._k]; el._v = 0; }
    }
    const size = layout(net, 'tran');
    const xt = new Float64Array(size);
    for (let i = 0; i < net.nodes; i++) xt[i] = x[i];
    for (const el of net.elements) if (el._k !== undefined && el.type === 'L') xt[el._k] = el._i;
    x = xt;
    const stateful = net.elements.filter(e => STATEFUL.has(e.type));
    const pending = events.slice().sort((p, q) => p.t - q.t);
    const S = { t: 0, x, op, size, steps: 0, rejected: 0, net };
    let h = dt, useBE = true;
    let hmin = dt * 1e-6, hEvent = dt * 1e-3;
    /** Change the largest step (the bench's timebase) without restarting. */
    S.setDt = d => { if (!(d > 0)) return; dt = d; hmin = dt * 1e-6; hEvent = dt * 1e-3; h = Math.min(h, dt); };
    const applyDue = () => {
      while (pending.length && pending[0].t <= S.t * (1 + 1e-12) + 1e-18) { const e = pending.shift(); setPart(net, e.part, e.state || {}); useBE = true; }
    };
    /** Change a part now (live mode). */
    S.setPart = (part, st) => { const ok = setPart(net, part, st); useBE = true; return ok; };
    /** Advance to tEnd, calling onPoint(t, x) after each accepted step. */
    S.advance = (tEnd, onPoint) => {
      const bps = breakpoints(net, tEnd + dt, S.t, pending);
      let bi = 0;
      applyDue();
      while (S.t < tEnd * (1 - 1e-12)) {
        const t = S.t;
        while (bi < bps.length && bps[bi] <= t * (1 + 1e-12)) bi++;
        let hh = Math.min(h, tEnd - t);
        let hitBP = false;
        if (bi < bps.length && t + hh >= bps[bi] * (1 - 1e-12)) { hh = bps[bi] - t; hitBP = true; }
        const m = useBE ? 'be' : method;
        let res;
        try {
          res = newton(net, size, S.x, { mode: 'tran', t: t + hh, h: hh, method: m }, 60);
        } catch (e) {
          if (/singular/.test(e.message)) throw e;
          h = hh / 4;
          if (h < hmin) throw new Error(`Transient analysis failed to converge at t = ${EN.fmt(t, 's')}.`);
          useBE = true;
          continue;
        }
        const xn = res.x;
        // a stateful part changes within this step: shorten the step to find the crossing
        let flips = null;
        for (const el of stateful) { const q = stateNext(el, xn); if (q !== el._q) (flips ||= []).push([el, q]); }
        if (flips && hh > hEvent) { h = Math.max(hEvent * 0.5, hh / 2); S.rejected++; continue; }
        for (const el of net.elements) {
          if (el.type === 'C') {
            const vn = v(xn, el.n[0]) - v(xn, el.n[1]);
            const geq = (m === 'be' ? 1 : 2) * el.c / hh;
            el._i = m === 'be' ? geq * (vn - el._v) : geq * (vn - el._v) - el._i;
            el._v = vn;
          } else if (el.type === 'L') {
            el._i = xn[el._k]; el._v = v(xn, el.n[0]) - v(xn, el.n[1]);
          }
        }
        S.x = xn; S.t = t + hh; S.steps++;
        if (onPoint) onPoint(S.t, xn);
        useBE = hitBP;
        if (flips) { for (const [el, q] of flips) el._q = q; useBE = true; }
        applyDue();
        if (pending.length || hitBP) useBE = useBE || hitBP;
        h = flips ? Math.max(hEvent, Math.min(dt, hh * 4)) : Math.min(dt, hh * 2);
      }
    };
    return S;
  }

  /**
   * Transient analysis. Returns {t: [], v: [[node voltages]], i: {name: []}}. With paced: true the maxPoints
   * budget is spread over the run (maxPoints · t / tstop, plus 2000 to spare), so a run that is going to need far
   * too many points gives up early instead of at the end of its budget.
   */
  function transient(net, { tstop, dt, method = 'trap', maxPoints = 200000, events = [], paced = false }) {
    if (!(tstop > 0) || !(dt > 0)) throw new Error('Set a stop time and step.');
    const S = stepper(net, { dt, method, events });
    const T = [0], V = [Array.from(S.x.slice(0, net.nodes))], I = {};
    { const cur = currents(net, S.x, { mode: 'dc', t: 0 }); for (const [k2, val] of Object.entries(cur)) I[k2] = [val]; }
    S.advance(tstop, (t, xx) => {
      T.push(t); V.push(Array.from(xx.slice(0, net.nodes)));
      const cur = currents(net, xx, { mode: 'tran', t });
      for (const [k2, val] of Object.entries(cur)) (I[k2] ||= []).push(val);
      if (T.length > maxPoints || (paced && T.length > 2000 + maxPoints * t / tstop)) throw new Error('Too many time points — increase the step.');
    });
    return { t: T, v: V, i: I, steps: S.steps, op: S.op };
  }

  /** Small-signal AC sweep around the DC operating point. `input` names the source driven with 1 V (or 1 A). */
  function acSweep(net, { fstart, fstop, ppd = 20, input }) {
    if (!(fstart > 0 && fstop > fstart)) throw new Error('Set a start and stop frequency (start > 0).');
    const op = dcOp(net);
    const x0 = op.x;
    // linearise nonlinear parts at the operating point by rebuilding once at x0
    build(net, op.size, x0, { mode: 'dc' });
    const size = layout(net, 'ac');
    const v0 = n => (n > 0 ? x0[n - 1] : 0);
    const nd = Math.max(1, Math.round(Math.log10(fstop / fstart) * ppd));
    const freqs = Array.from({ length: nd + 1 }, (_, i) => fstart * (fstop / fstart) ** (i / nd));
    const out = freqs.map(() => null);
    // behavioural parts (and zeners) contribute their DC Jacobian at the operating point
    const JAC = new Set(['OAS', 'REG', 'A386', 'OPT', 'T555', 'RLY']);
    const isJac = el => JAC.has(el.type) || (el.type === 'D' && el.bv > 0);
    const jacEls = net.elements.filter(isJac);
    const J = jacEls.length ? build({ nodes: net.nodes, elements: jacEls }, size, x0, { mode: 'dc', gmin: 0 }).A : null;
    freqs.forEach((f, fi) => {
      const w = 2 * Math.PI * f;
      const Ar = Array.from({ length: size }, () => new Float64Array(size));
      const Ai = Array.from({ length: size }, () => new Float64Array(size));
      const br = new Float64Array(size), bi = new Float64Array(size);
      const addR = (r, c, val) => { if (r > 0 && c > 0) Ar[r - 1][c - 1] += val; };
      const addI = (r, c, val) => { if (r > 0 && c > 0) Ai[r - 1][c - 1] += val; };
      const Gr = (a, c, g) => { addR(a, a, g); addR(c, c, g); addR(a, c, -g); addR(c, a, -g); };
      const Gi = (a, c, g) => { addI(a, a, g); addI(c, c, g); addI(a, c, -g); addI(c, a, -g); };
      for (let i = 0; i < net.nodes; i++) Ar[i][i] += GMIN;
      if (J) for (let i = 0; i < size; i++) for (let j = 0; j < size; j++) Ar[i][j] += J[i][j];
      for (const el of jacEls) if (el.type === 'OAS' && el.gbw > 0 && el.n[2] > 0) {
        // single-pole roll-off as for the plain op-amp
        const half = Math.max(1e-3, (v0(el.n[3]) - (el.hh ?? 0) - v0(el.n[4]) - (el.hl ?? 0)) / 2);
        const th = Math.tanh((el.gain ?? 1e5) * (v0(el.n[0]) - v0(el.n[1])) / half), fp = (el.gain ?? 1e5) * (1 - th * th);
        if (fp > 0) Ai[el._k][el.n[2] - 1] += f / (el.gbw / fp);
      }
      const branch = (a, c, k) => {
        if (a > 0) { Ar[a - 1][k] += 1; Ar[k][a - 1] += 1; }
        if (c > 0) { Ar[c - 1][k] -= 1; Ar[k][c - 1] -= 1; }
      };
      for (const el of net.elements) {
        if (isJac(el)) continue;
        const [a, c] = el.n;
        switch (el.type) {
          case 'R': Gr(a, c, 1 / el.r); break;
          case 'SW': Gr(a, c, el.closed ? 1 / (el.ron ?? 1e-3) : 1 / (el.roff ?? 1e9)); break;
          case 'C': Gi(a, c, w * el.c); break;
          case 'L': branch(a, c, el._k); Ai[el._k][el._k] -= w * el.l; break;
          case 'V': branch(a, c, el._k); br[el._k] = el.name === input ? 1 : 0; break;
          case 'PSU':
            if (!el._q) { branch(a, c, el._k); br[el._k] = el.name === input ? 1 : 0; }
            else { if (a > 0) Ar[a - 1][el._k] += 1; if (c > 0) Ar[c - 1][el._k] -= 1; Ar[el._k][el._k] += 1; }
            break;
          case 'I': if (el.name === input) { if (a > 0) br[a - 1] -= 1; if (c > 0) br[c - 1] += 1; } break;
          case 'D': {
            const is = el.is ?? 1e-14, nvt = (el.nf ?? 1) * (el.vt ?? VT);
            Gr(a, c, is * Math.exp(Math.min(80, (v0(a) - v0(c)) / nvt)) / nvt + GMIN);
            break;
          }
          case 'OA': {
            const k = el._k, out2 = el.n[2], inp = el.n[0], inn = el.n[1];
            const vpos = el.vpos ?? 12, vneg = el.vneg ?? -12, gain = el.gain ?? 1e5, half = Math.max(1e-3, (vpos - vneg) / 2);
            const th = Math.tanh(gain * (v0(inp) - v0(inn)) / half), fp = gain * (1 - th * th);
            if (out2 > 0) { Ar[out2 - 1][k] -= 1; Ar[k][out2 - 1] += 1; }
            // single-pole open-loop response: A(jf) = A / (1 + jf/fp), fp = GBW / A (ignored in transient)
            if (out2 > 0 && el.gbw > 0 && fp > 0) Ai[k][out2 - 1] += f / (el.gbw / fp);
            if (inp > 0) Ar[k][inp - 1] -= fp;
            if (inn > 0) Ar[k][inn - 1] += fp;
            break;
          }
          case 'Q': {
            const p = el.pnp ? -1 : 1, is = el.is ?? 1e-14, bf = el.bf ?? 100, br2 = el.br ?? 1, VT = el.vt ?? SIM_VT;
            const C = el.n[0], B = el.n[1], E = el.n[2];
            const vbe = p * (v0(B) - v0(E)), vbc = p * (v0(B) - v0(C));
            const gbe = is * Math.exp(Math.min(80, vbe / VT)) / VT, gbc = is * Math.exp(Math.min(80, vbc / VT)) / VT;
            const dIc_be = gbe, dIc_bc = -gbc - gbc / br2, dIb_be = gbe / bf + GMIN, dIb_bc = gbc / br2 + GMIN;
            const st = (node, dbe, dbc) => { if (node <= 0) return; addR(node, B, dbe + dbc); addR(node, E, -dbe); addR(node, C, -dbc); };
            st(C, dIc_be, dIc_bc); st(B, dIb_be, dIb_bc); st(E, -(dIc_be + dIb_be), -(dIc_bc + dIb_bc));
            break;
          }
          case 'M': {
            const p = el.pmos ? -1 : 1, vth = el.vth ?? 2, kp = el.kp ?? 0.1, lam = el.lambda ?? 0.01;
            let D = el.n[0]; const Gt = el.n[1]; let S = el.n[2];
            let vds = p * (v0(D) - v0(S));
            if (vds < 0) { [D, S] = [S, D]; vds = -vds; }
            const vov = p * (v0(Gt) - v0(S)) - vth;
            let gm = 0, gds = GMIN;
            if (vov > 0) {
              if (vds < vov) { gm = kp * vds * (1 + lam * vds); gds += kp * (vov - vds) * (1 + lam * vds) + kp * (vov * vds - vds * vds / 2) * lam; }
              else { gm = kp * vov * (1 + lam * vds); gds += kp / 2 * vov * vov * lam; }
            }
            const st = (node, sign) => { if (node <= 0) return; addR(node, Gt, sign * gm); addR(node, D, sign * gds); addR(node, S, -sign * (gm + gds)); };
            st(D, 1); st(S, -1);
            break;
          }
        }
      }
      const [xr, xi] = solveComplex(Ar, Ai, br, bi);
      out[fi] = { re: Array.from(xr.slice(0, net.nodes)), im: Array.from(xi.slice(0, net.nodes)) };
    });
    return { f: freqs, x: out, op };
  }

  // ---------------------------------------------------------------- temperature (used by circuit-sim-analyses.js)
  const TNOM = 27; // °C, the temperature the part values are given at (SPICE's TNOM)
  const MOS_TCV = 2e-3; // V/°C: |Vth| falls by about 2 mV/°C (a typical figure for power and small-signal MOSFETs)
  /**
   * Move a built netlist to `tempC` (°C), as SPICE does (and ngspice, so the cross-check agrees): the thermal
   * voltage kT/q, the junction saturation currents — diode Is(T) = Is·(T/Tnom)^(XTI/N)·exp((T/Tnom − 1)·EG/(N·Vt)),
   * BJT the same with N = 1, EG = 1.11 eV, XTI = 3 — resistor, capacitor and inductor temperature coefficients
   * (`tc`: {part name: ppm/°C}, applied as value·(1 + tc·(T − 27))), and the MOSFET threshold (−2 mV/°C) and
   * mobility (Kp ∝ (T/Tnom)^−1.5). Nominal values are kept (r0, is0, …) for the SPICE export. Idempotent.
   */
  function applyTemp(net, tempC = TNOM, tc = {}) {
    const T = (+tempC) + 273.15, T0 = TNOM + 273.15, ratio = T / T0, dT = (+tempC) - TNOM;
    const vt = VT * ratio, EG = 1.11, XTI = 3;
    net.temp = +tempC;
    for (const el of net.elements) {
      const k = tc[el.part] !== undefined ? (+tc[el.part] || 0) * 1e-6 : 0;
      const f = 1 + k * dT;
      if (el.type === 'R') {
        if (el.r0 === undefined) { el.r0 = el.r; if (el.rtotal !== undefined) el.rtotal0 = el.rtotal; }
        el.tc = k; el.r = Math.max(1e-6, el.r0 * f); if (el.rtotal0 !== undefined) el.rtotal = el.rtotal0 * f;
      } else if (el.type === 'C') { if (el.c0 === undefined) el.c0 = el.c; el.tc = k; el.c = el.c0 * f; }
      else if (el.type === 'L') { if (el.l0 === undefined) el.l0 = el.l; el.tc = k; el.l = el.l0 * f; }
      else if (el.type === 'D' || el.type === 'OPT') {
        if (el.is0 === undefined) el.is0 = el.is ?? (el.type === 'OPT' ? 1e-18 : 1e-14);
        const n = el.nf ?? (el.type === 'OPT' ? 2 : 1);
        el.vt = vt; el.is = el.is0 * Math.pow(ratio, XTI / n) * Math.exp((ratio - 1) * EG / (n * vt));
      } else if (el.type === 'Q') {
        if (el.is0 === undefined) el.is0 = el.is ?? 1e-14;
        el.vt = vt; el.is = el.is0 * Math.pow(ratio, XTI) * Math.exp((ratio - 1) * EG / vt);
      } else if (el.type === 'M') {
        if (el.vth0 === undefined) { el.vth0 = el.vth ?? 2; el.kp0 = el.kp ?? 0.1; }
        el.vth = el.vth0 - MOS_TCV * dT; el.kp = el.kp0 * Math.pow(ratio, -1.5);
      }
    }
    return net;
  }

  return { VT, TNOM, OPAMPS, solve, solveComplex, sourceValue, breakpoints, dcOp, transient, stepper, setPart, stateNext, acSweep, currents, layout, pnjlim, applyTemp };
})();

// =============================================================================================
// Schematic model: parts, pins, connectivity, netlists, examples
// =============================================================================================
const SCH = (() => {
  const PARTS = {
    R: { label: 'Resistor', prefix: 'R', pins: [[-2, 0], [2, 0]], props: { value: '1k' } },
    C: { label: 'Capacitor', prefix: 'C', pins: [[-2, 0], [2, 0]], props: { value: '1µ', ic: '' } },
    L: { label: 'Inductor', prefix: 'L', pins: [[-2, 0], [2, 0]], props: { value: '1m' } },
    V: { label: 'Voltage source', prefix: 'V', pins: [[-2, 0], [2, 0]], props: { wave: 'dc', dc: '5', ac: '1', v1: '0', v2: '5', td: '0', tr: '1µ', tf: '1µ', pw: '1m', per: '2m', vo: '0', va: '1', freq: '1k', phase: '0' } },
    I: { label: 'Current source', prefix: 'I', pins: [[-2, 0], [2, 0]], props: { dc: '1m' } },
    D: { label: 'Diode', prefix: 'D', pins: [[-2, 0], [2, 0]], props: { is: '1e-14', nf: '1' } },
    LED: { label: 'LED', prefix: 'D', pins: [[-2, 0], [2, 0]], props: { color: 'red' } },
    SW: { label: 'Switch', prefix: 'S', pins: [[-2, 0], [2, 0]], props: { closed: 'true' } },
    OA: { label: 'Op-amp', prefix: 'U', pins: [[-2, 1], [-2, -1], [2, 0]], props: { vpos: '12', vneg: '-12', gain: '100k', gbw: '1meg' } },
    NPN: { label: 'NPN transistor', prefix: 'Q', pins: [[0, -2], [-2, 0], [0, 2]], props: { bf: '100', is: '1e-14' } },
    PNP: { label: 'PNP transistor', prefix: 'Q', pins: [[0, 2], [-2, 0], [0, -2]], props: { bf: '100', is: '1e-14' } },
    NMOS: { label: 'N-channel MOSFET', prefix: 'M', pins: [[0, -2], [-2, 0], [0, 2]], props: { vth: '2', kp: '100m', lambda: '0.01' } },
    PMOS: { label: 'P-channel MOSFET', prefix: 'M', pins: [[0, 2], [-2, 0], [0, -2]], props: { vth: '2', kp: '100m', lambda: '0.01' } },
    ZD: { label: 'Zener diode', prefix: 'D', pins: [[-2, 0], [2, 0]], props: { bv: '5.1', is: '1e-14', nf: '1' } },
    POT: { label: 'Potentiometer', prefix: 'RV', pins: [[-2, 0], [0, -2], [2, 0]], props: { value: '10k', pos: '0.5', gang: '' } },
    PUSH: { label: 'Push button', prefix: 'SW', pins: [[-2, 0], [2, 0]], props: { pressed: 'false' } },
    SPDT: { label: 'Changeover switch', prefix: 'S', pins: [[-2, 0], [2, -1], [2, 1]], props: { pos: 'a' } },
    RELAY: { label: 'Relay (SPDT)', prefix: 'K', pins: [[-3, -2], [-3, 2], [3, 2], [3, -2], [3, 0]], props: { vcoil: '5', rcoil: '70', lcoil: '20m' } },
    NE555: { label: '555 timer', prefix: 'U', pins: [[-3, -3], [-3, -1], [-3, 1], [-3, 3], [3, 3], [3, 1], [3, -1], [3, -3]], props: { variant: 'NE555' } },
    REG78: { label: '78xx regulator', prefix: 'U', pins: [[-3, 0], [0, 2], [3, 0]], props: { vout: '5' } },
    LM317: { label: 'LM317 regulator', prefix: 'U', pins: [[0, 2], [3, 0], [-3, 0]], props: {} },
    OPTO: { label: 'Optocoupler', prefix: 'U', pins: [[-3, -1], [-3, 1], [3, 1], [3, -1]], props: { ctr: '1' } },
    LM386: { label: 'LM386 audio amp', prefix: 'U', pins: [[-3, -3], [-3, -1], [-3, 1], [-3, 3], [3, 3], [3, 1], [3, -1], [3, -3]], props: { gain: '20' } },
    OA5: { label: 'Op-amp (powered)', prefix: 'U', pins: [[-2, 1], [-2, -1], [2, 0], [0, -2], [0, 2]], props: { model: 'LM358' } },
    GND: { label: 'Ground', prefix: 'GND', pins: [[0, 0]], props: {} },
    PROBE: { label: 'Voltage probe', prefix: 'P', pins: [[0, 0]], props: {} },
  };
  const LED_VF = { red: 1.9, yellow: 2.0, green: 2.1, blue: 3.0, white: 3.1, infrared: 1.3 };
  /** Pin names drawn inside the box symbols. */
  const PIN_NAMES = {
    NE555: ['GND', 'TRIG', 'OUT', 'RST', 'CTRL', 'THR', 'DIS', 'VCC'],
    LM386: ['G', '−', '+', 'GND', 'OUT', 'VS', 'BYP', 'G'],
    REG78: ['IN', 'GND', 'OUT'], LM317: ['ADJ', 'OUT', 'IN'], OPTO: ['A', 'K', 'E', 'C'],
    RELAY: ['', '', 'COM', 'NO', 'NC'],
  };
  /** 555 variants: the bipolar NE555's output sits ~1.7 V below Vcc; CMOS parts swing rail to rail. */
  const T555_VARIANTS = { NE555: { vdrop: 1.7, rout: 10, rdis: 10, iq: 3e-3 }, TLC555: { vdrop: 0.05, rout: 40, rdis: 15, iq: 0.2e-3 } };

  const rotate = ([x, y], r) => { for (let i = 0; i < ((r % 4) + 4) % 4; i++) [x, y] = [-y, x]; return [x, y]; };
  const pinPoints = c => PARTS[c.type].pins.map(p => { const [dx, dy] = rotate(p, c.rot || 0); return [c.x + dx, c.y + dy]; });
  const key = (x, y) => `${x},${y}`;

  function nextName(sch, type) {
    const pre = PARTS[type].prefix;
    if (type === 'GND') return 'GND';
    let i = 1;
    const used = new Set(sch.comps.map(c => c.name));
    while (used.has(pre + i)) i++;
    return pre + i;
  }

  /** Union-find connectivity: returns {nodeOf: key → node index, count, pinNodes: [[node per pin] per comp], warnings}. */
  function connectivity(sch) {
    const parent = new Map();
    const find = a => { while (parent.get(a) !== a) { parent.set(a, parent.get(parent.get(a))); a = parent.get(a); } return a; };
    const touch = a => { if (!parent.has(a)) parent.set(a, a); };
    const union = (a, b) => { touch(a); touch(b); const ra = find(a), rb = find(b); if (ra !== rb) parent.set(ra, rb); };
    const pts = new Set();
    for (const c of sch.comps) for (const [x, y] of pinPoints(c)) { pts.add(key(x, y)); touch(key(x, y)); }
    for (const w of sch.wires) { pts.add(key(w.x1, w.y1)); pts.add(key(w.x2, w.y2)); union(key(w.x1, w.y1), key(w.x2, w.y2)); }
    const ptList = [...pts].map(s => s.split(',').map(Number));
    for (const w of sch.wires) {
      const minx = Math.min(w.x1, w.x2), maxx = Math.max(w.x1, w.x2), miny = Math.min(w.y1, w.y2), maxy = Math.max(w.y1, w.y2);
      for (const [x, y] of ptList) {
        if (x < minx || x > maxx || y < miny || y > maxy) continue;
        // collinear (wires are axis aligned)
        if ((w.x1 === w.x2 && x === w.x1) || (w.y1 === w.y2 && y === w.y1)) union(key(x, y), key(w.x1, w.y1));
      }
    }
    // ground roots
    const groundRoots = new Set(sch.comps.filter(c => c.type === 'GND').map(c => find(key(c.x, c.y))));
    const pinCount = new Map();
    const rootOf = new Map();
    for (const c of sch.comps) for (const [x, y] of pinPoints(c)) {
      const r = find(key(x, y));
      rootOf.set(key(x, y), r);
      if (c.type !== 'PROBE' && c.type !== 'GND') pinCount.set(r, (pinCount.get(r) || 0) + 1);
    }
    const nodeOfRoot = new Map();
    let count = 0;
    for (const r of groundRoots) nodeOfRoot.set(r, 0);
    for (const c of sch.comps) for (const [x, y] of pinPoints(c)) {
      const r = find(key(x, y));
      if (!nodeOfRoot.has(r)) nodeOfRoot.set(r, ++count);
    }
    const nodeAt = (x, y) => { const k2 = key(x, y); if (!parent.has(k2)) return null; const r = find(k2); return nodeOfRoot.has(r) ? nodeOfRoot.get(r) : null; };
    const pinNodes = sch.comps.map(c => pinPoints(c).map(([x, y]) => nodeAt(x, y)));
    const warnings = [];
    sch.comps.forEach((c, ci) => {
      if (c.type === 'GND' || c.type === 'PROBE') return;
      pinPoints(c).forEach(([x, y]) => {
        const r = find(key(x, y));
        if ((pinCount.get(r) || 0) < 2 && !groundRoots.has(r)) warnings.push(`${c.name} has an unconnected pin at (${x}, ${y}).`);
      });
    });
    return { count, nodeAt, pinNodes, hasGround: groundRoots.size > 0, warnings, find, key };
  }

  const num = (v, name, comp) => {
    const x = EN.parse(v);
    if (!isFinite(x)) throw new Error(`${comp.name}: “${v}” is not a number for ${name}.`);
    return x;
  };

  /** Convert a schematic into a solver netlist. */
  function netlist(sch) {
    const con = connectivity(sch);
    if (!con.hasGround) throw new Error('Add a ground symbol — every circuit needs a 0 V reference.');
    const elements = [];
    const probes = {};
    let nodes = con.count;
    const internal = () => ++nodes;
    sch.comps.forEach((c, ci) => {
      const n = con.pinNodes[ci];
      const p = c.props || {};
      const base = { name: c.name, comp: c.id, part: c.name };
      switch (c.type) {
        case 'R': { const r = num(p.value, 'resistance', c); if (!(r > 0)) throw new Error(`${c.name}: resistance must be positive.`); elements.push({ ...base, type: 'R', n, r }); break; }
        case 'C': { const cv = num(p.value, 'capacitance', c); if (!(cv > 0)) throw new Error(`${c.name}: capacitance must be positive.`); const ic = String(p.ic ?? '').trim() === '' ? undefined : num(p.ic, 'initial voltage', c); elements.push({ ...base, type: 'C', n, c: cv, ic }); break; }
        case 'L': { const l = num(p.value, 'inductance', c); if (!(l > 0)) throw new Error(`${c.name}: inductance must be positive.`); elements.push({ ...base, type: 'L', n, l }); break; }
        case 'V': {
          const el = { ...base, type: 'V', n, dc: 0, ac: num(p.ac || '0', 'AC magnitude', c) };
          if (p.wave === 'pulse') el.wave = { kind: 'pulse', v1: num(p.v1, 'V1', c), v2: num(p.v2, 'V2', c), td: num(p.td, 'delay', c), tr: Math.max(1e-12, num(p.tr, 'rise', c)), tf: Math.max(1e-12, num(p.tf, 'fall', c)), pw: num(p.pw, 'width', c), per: num(p.per, 'period', c) };
          else if (p.wave === 'sine') el.wave = { kind: 'sine', vo: num(p.vo, 'offset', c), va: num(p.va, 'amplitude', c), freq: num(p.freq, 'frequency', c), phase: num(p.phase || '0', 'phase', c) };
          else { el.dc = num(p.dc, 'voltage', c); }
          if (el.wave) el.dc = SIM.sourceValue(el, 0);
          elements.push(el);
          break;
        }
        case 'I': elements.push({ ...base, type: 'I', n, dc: num(p.dc, 'current', c) }); break;
        case 'D': elements.push({ ...base, type: 'D', n, is: num(p.is, 'Is', c), nf: num(p.nf, 'n', c) }); break;
        case 'LED': {
          const vf = LED_VF[p.color] ?? 2, nf = 2;
          // pick Is so that the LED drops vf at 10 mA
          elements.push({ ...base, type: 'D', n, nf, is: 0.01 / Math.exp(vf / (nf * SIM.VT)), led: p.color });
          break;
        }
        case 'SW': elements.push({ ...base, type: 'SW', n, closed: String(p.closed) !== 'false' }); break;
        case 'OA': elements.push({ ...base, type: 'OA', n, vpos: num(p.vpos, 'V+', c), vneg: num(p.vneg, 'V−', c), gain: num(p.gain, 'gain', c), gbw: String(p.gbw ?? '').trim() ? num(p.gbw, 'GBW', c) : 0 }); break;
        case 'NPN': elements.push({ ...base, type: 'Q', n, bf: num(p.bf, 'β', c), is: num(p.is, 'Is', c) }); break;
        case 'PNP': elements.push({ ...base, type: 'Q', n: [n[0], n[1], n[2]], pnp: true, bf: num(p.bf, 'β', c), is: num(p.is, 'Is', c) }); break;
        case 'NMOS': elements.push({ ...base, type: 'M', n, vth: num(p.vth, 'Vth', c), kp: num(p.kp, 'Kp', c), lambda: num(p.lambda, 'λ', c) }); break;
        case 'PMOS': elements.push({ ...base, type: 'M', n, pmos: true, vth: num(p.vth, 'Vth', c), kp: num(p.kp, 'Kp', c), lambda: num(p.lambda, 'λ', c) }); break;
        case 'ZD': elements.push({ ...base, type: 'D', n, is: num(p.is, 'Is', c), nf: num(p.nf, 'n', c), bv: num(p.bv, 'zener voltage', c), ibv: 1e-3, nz: 1 }); break;
        case 'POT': {
          const r = num(p.value, 'resistance', c), pos = Math.min(1, Math.max(0, num(p.pos ?? '0.5', 'wiper position', c)));
          if (!(r > 0)) throw new Error(`${c.name}: resistance must be positive.`);
          elements.push({ ...base, name: c.name + '.a', type: 'R', role: 'pa', rtotal: r, n: [n[0], n[1]], r: Math.max(1e-3, r * pos) });
          elements.push({ ...base, name: c.name + '.b', type: 'R', role: 'pb', rtotal: r, n: [n[1], n[2]], r: Math.max(1e-3, r * (1 - pos)) });
          break;
        }
        case 'PUSH': elements.push({ ...base, type: 'SW', n, closed: String(p.pressed) === 'true', push: true }); break;
        case 'SPDT':
          elements.push({ ...base, name: c.name + '.a', type: 'SW', role: 'a', n: [n[0], n[1]], closed: p.pos !== 'b' });
          elements.push({ ...base, name: c.name + '.b', type: 'SW', role: 'b', n: [n[0], n[2]], closed: p.pos === 'b' });
          break;
        case 'RELAY': {
          const vcoil = num(p.vcoil, 'coil voltage', c), rcoil = num(p.rcoil, 'coil resistance', c), lcoil = String(p.lcoil ?? '').trim() ? num(p.lcoil, 'coil inductance', c) : 0;
          let m = n[0];
          if (lcoil > 0) { m = internal(); elements.push({ ...base, name: c.name + '.L', type: 'L', n: [n[0], m], l: lcoil }); }
          // must-operate 70 % and must-release 30 % of the rated coil voltage (typical small-signal relays)
          elements.push({ ...base, type: 'RLY', n, m, rcoil, ipull: 0.7 * vcoil / rcoil, idrop: 0.3 * vcoil / rcoil, q0: 0 });
          break;
        }
        case 'NE555': {
          const vv = T555_VARIANTS[p.variant] || T555_VARIANTS.NE555;
          elements.push({ ...base, type: 'T555', n, lo: internal(), q0: 0, ...vv });
          break;
        }
        case 'REG78': elements.push({ ...base, type: 'REG', n, vref: num(p.vout, 'output voltage', c), vdo: 2, iq: 5e-3 }); break;
        case 'LM317': elements.push({ ...base, type: 'REG', n: [n[2], n[0], n[1]], vref: 1.25, vdo: 1.7, iq: 50e-6 }); break;
        case 'OPTO': {
          const nf = 2, is = 0.01 / Math.exp(1.2 / (nf * SIM.VT));
          elements.push({ ...base, name: c.name + '.D', type: 'D', n: [n[0], n[1]], nf, is });
          elements.push({ ...base, type: 'OPT', n, nf, is, ctr: num(p.ctr, 'CTR', c) });
          break;
        }
        case 'LM386': elements.push({ ...base, type: 'A386', n: [n[2], n[1], n[4], n[5], n[3]], gain: num(p.gain, 'gain', c), iq: 4e-3 }); break;
        case 'OA5': {
          const m = SIM.OPAMPS[p.model] || SIM.OPAMPS.ideal;
          elements.push({ ...base, type: 'OAS', n, gain: m.gain, gbw: m.gbw, hh: m.hh, hl: m.hl, iq: m.iq, model: p.model });
          break;
        }
        case 'PROBE': if (n[0] !== null) probes[c.name] = n[0]; break;
      }
    });
    for (const el of elements) if (el.n.some(x => x === null)) throw new Error(`${el.name} is not connected.`);
    const net = { nodes, elements, probes, warnings: con.warnings, con };
    // circuit temperature (°C) and per-part temperature coefficients (ppm/°C) — see SIM.applyTemp
    const temp = sch.temp === undefined || sch.temp === null || String(sch.temp).trim() === '' ? SIM.TNOM : +EN.parse(sch.temp);
    if (!isFinite(temp)) throw new Error(`“${sch.temp}” is not a temperature.`);
    if (temp !== SIM.TNOM || (sch.tc && Object.keys(sch.tc).length)) SIM.applyTemp(net, temp, sch.tc || {});
    return net;
  }

  /** The name a part is written under in a SPICE netlist: its own if it starts with the type's letter, else prefixed. */
  const SPICE_LETTER = { R: 'R', C: 'C', L: 'L', V: 'V', I: 'I' };
  function spiceName(el) {
    const L = SPICE_LETTER[el.type];
    if (!L) return el.name;
    return el.name[0].toUpperCase() === L && !el.name.includes('.') ? el.name : L + '_' + el.name.replace(/\./g, '_');
  }

  /**
   * SPICE netlist text. `an` holds the analysis settings; `an.analyses` (default all three) picks which
   * of .op / .tran / .ac to write, and `an.acInput` names the one source that gets the AC 1 stimulus
   * (default: every source keeps its own AC magnitude).
   */
  function spice(sch, an = {}) {
    const want = new Set(an.analyses || ['op', 'tran', 'ac']);
    const net = netlist(sch);
    const S = EN.spice, lines = [`* ${sch.title || 'Circuit'} — exported from geekychris.github.io/tools/circuit-sim`];
    const models = new Set();
    // at a temperature other than 27 °C ngspice scales Is and the tempcos itself (.temp); the MOSFET's threshold
    // and Kp are written already moved to that temperature, with TNOM set to it so ngspice leaves them alone
    const hot = net.temp !== undefined && net.temp !== SIM.TNOM;
    const tc1 = el => (el.tc ? ` tc1=${+el.tc.toPrecision(6)}` : '');
    for (const el of net.elements) {
      const n = el.n.map(String);
      switch (el.type) {
        case 'R': lines.push(`${spiceName(el)} ${n[0]} ${n[1]} ${S(el.r0 ?? el.r)}${tc1(el)}`); break;
        case 'C': lines.push(`${spiceName(el)} ${n[0]} ${n[1]} ${S(el.c0 ?? el.c)}${el.ic !== undefined ? ` IC=${S(el.ic)}` : ''}${tc1(el)}`); break;
        case 'L': lines.push(`${spiceName(el)} ${n[0]} ${n[1]} ${S(el.l0 ?? el.l)}${tc1(el)}`); break;
        case 'V': {
          const w = el.wave;
          let src = w?.kind === 'pulse' ? `PULSE(${S(w.v1)} ${S(w.v2)} ${S(w.td)} ${S(w.tr)} ${S(w.tf)} ${S(w.pw)} ${S(w.per)})`
            : w?.kind === 'sine' ? `SIN(${S(w.vo)} ${S(w.va)} ${S(w.freq)} 0 0 ${S(w.phase)})` : `DC ${S(el.dc)}`;
          const ac = an.acInput !== undefined ? (el.name === an.acInput ? 1 : 0) : el.ac;
          if (ac) src += ` AC ${S(ac)}`;
          lines.push(`${spiceName(el)} ${n[0]} ${n[1]} ${src}`);
          break;
        }
        case 'I': lines.push(`${spiceName(el)} ${n[0]} ${n[1]} DC ${S(el.dc)}${an.acInput === el.name ? ' AC 1' : ''}`); break;
        case 'PSU': lines.push(`* ${el.name}: bench supply ${S(el.vset)} V, limit ${S(el.ilim)} A (${el._q ? 'in current limit' : 'constant voltage'})`, el._q ? `I_${el.name} ${n[1]} ${n[0]} DC ${S(el.ilim)}` : `V_${el.name} ${n[0]} ${n[1]} DC ${S(el.vset)}`); break;
        case 'D': { const nm = /^d/i.test(el.name) && !el.name.includes('.') ? el.name : 'D_' + el.name.replace(/\./g, '_'), m = `D_${nm}`; lines.push(`${nm} ${n[0]} ${n[1]} ${m}`); models.add(`.model ${m} D(IS=${(el.is0 ?? el.is).toExponential(4)} N=${el.nf}${el.bv > 0 ? ` BV=${el.bv} IBV=${S(el.ibv ?? 1e-3)}` : ''})`); break; }
        case 'SW': lines.push(`R_${el.name.replace(/\./g, '_')} ${n[0]} ${n[1]} ${el.closed ? '1m' : '1G'} ; switch ${el.closed ? 'closed' : 'open'}`); break;
        case 'OA': lines.push(`* ${el.name}: op-amp modelled as a high-gain amplifier saturating at ${el.vneg} V / ${el.vpos} V`, `B_${el.name} ${n[2]} 0 V=${(el.vpos + el.vneg) / 2}+${(el.vpos - el.vneg) / 2}*tanh(${el.gain}*(V(${n[0]})-V(${n[1]}))/${(el.vpos - el.vneg) / 2})`); break;
        case 'Q': { const m = `Q_${el.name}`; lines.push(`${el.name} ${n[0]} ${n[1]} ${n[2]} ${m}`); models.add(`.model ${m} ${el.pnp ? 'PNP' : 'NPN'}(IS=${(el.is0 ?? el.is).toExponential(4)} BF=${el.bf} BR=${el.br ?? 1})`); break; }
        case 'M': { const m = `M_${el.name}`; lines.push(`${el.name} ${n[0]} ${n[1]} ${n[2]} ${n[2]} ${m}`); models.add(`.model ${m} ${el.pmos ? 'PMOS' : 'NMOS'}(LEVEL=1 VTO=${+(el.pmos ? -el.vth : el.vth).toPrecision(8)} KP=${+el.kp.toPrecision(8)} LAMBDA=${el.lambda}${hot ? ` TNOM=${net.temp}` : ''})`); break; }
        case 'OAS': {
          const [ip, im, o, vp, vn] = n, hh = el.hh ?? 0, hl = el.hl ?? 0;
          const hi = `(V(${vp})-${hh})`, lo = `(V(${vn})+${hl})`;
          lines.push(`* ${el.name}: ${el.model || 'op-amp'} — output between V+ − ${hh} V and V− + ${hl} V`,
            `B_${el.name} ${o} 0 V=(${hi}+${lo})/2+(${hi}-${lo})/2*tanh(${el.gain}*(V(${ip})-V(${im}))/max(1m,(${hi}-${lo})/2))`);
          if (el.iq) lines.push(`I_${el.name}q ${vp} ${vn} DC ${S(el.iq)}`);
          break;
        }
        case 'REG': {
          const [i, r, o] = n;
          const U = (a, b, c) => `(min(V(${b})+${el.vref},V(${a})-${el.vdo})-V(${c}))`;
          lines.push(`* ${el.name}: behavioural regulator, V(out) = min(V(ref) + ${el.vref}, V(in) − ${el.vdo}), sourcing only`,
            `B_${el.name} ${i} ${o} I=${el.g ?? 50}*(max(${U(i, r, o)},0)+0.001*ln(1+exp(-abs(${U(i, r, o)})/0.001)))`,
            `I_${el.name}q ${i} ${r} DC ${S(el.iq)}`);
          break;
        }
        case 'A386': {
          const [ip, im, o, vs, g] = n;
          const lim = x => `(${x})/pow(1+(${x})*(${x})*(${x})*(${x}),0.25)`;
          lines.push(`* ${el.name}: LM386, gain ${el.gain}, output biased at Vs/2`, `R_${el.name}p ${ip} ${g} 50k`, `R_${el.name}m ${im} ${g} 50k`,
            `B_${el.name} ${el.name}_o 0 V=(V(${vs})+V(${g}))/2+((V(${vs})-V(${g}))/2-0.6)*${lim(`${el.gain}*(V(${ip})-V(${im}))/max(1m,(V(${vs})-V(${g}))/2-0.6)`)}`,
            `R_${el.name}o ${el.name}_o ${o} ${el.rout ?? 0.2}`, `I_${el.name}q ${vs} ${g} DC 4m`);
          break;
        }
        case 'OPT': {
          // the LED itself is written by its own D element; sense its current with a 0 V source
          const [a, k, e, c] = n;
          const dName = el.name + '.D';
          const di = lines.findIndex(l => l.startsWith('D_' + dName.replace(/\./g, '_') + ' '));
          if (di >= 0) { const parts = lines[di].split(' '); parts[1] = `${el.name}_ax`; lines[di] = parts.join(' '); }
          lines.push(`V_${el.name}s ${a} ${el.name}_ax 0`, `B_${el.name} ${c} ${e} I=${el.ctr}*max(0,I(V_${el.name}s))*tanh(V(${c},${e})/${el.vsat ?? 0.15})`);
          break;
        }
        case 'T555': {
          const [g, tr, o, rs, ct, th, ds, vc] = n, q = `${el.name}_q`;
          lines.push(`* ${el.name}: behavioural 555 — divider, comparators at 1/3 and 2/3 Vcc, SR latch (fast RC), output and discharge`,
            `R_${el.name}1 ${vc} ${ct} 5k`, `R_${el.name}2 ${ct} ${el.name}_lo 5k`, `R_${el.name}3 ${el.name}_lo ${g} 5k`,
            `B_${el.name}l ${el.name}_s 0 V=(V(${rs},${g})<0.7)?0:((V(${tr},${g})<V(${el.name}_lo,${g}))?1:((V(${th},${g})>V(${ct},${g}))?0:(V(${q})>0.5?1:0)))`,
            `R_${el.name}l ${el.name}_s ${q} 1k`, `C_${el.name}l ${q} 0 10p IC=${el._q ? 1 : 0}`,
            `B_${el.name}o ${el.name}_o 0 V=V(${q})>0.5?V(${vc})-${el.vdrop}:V(${g})`, `R_${el.name}o ${el.name}_o ${o} ${el.rout}`,
            `B_${el.name}d ${ds} ${g} I=V(${q})>0.5?V(${ds},${g})*1n:V(${ds},${g})/${el.rdis}`);
          break;
        }
        case 'RLY': {
          const [, c2, com, no, nc] = n, vr = el.rcoil;
          const vp = el.ipull * vr, vd = el.idrop * vr;
          lines.push(`R_${el.name}c ${el.m} ${c2} ${S(el.rcoil)}`,
            `S_${el.name}no ${com} ${no} ${el.m} ${c2} SW_${el.name}`, `S_${el.name}nc ${com} ${nc} ${c2} ${el.m} SWN_${el.name}`);
          models.add(`.model SW_${el.name} SW(VT=${+((vp + vd) / 2).toFixed(4)} VH=${+((vp - vd) / 2).toFixed(4)} RON=0.05 ROFF=1G)`);
          models.add(`.model SWN_${el.name} SW(VT=${-((vp + vd) / 2).toFixed(4)} VH=${+((vp - vd) / 2).toFixed(4)} RON=0.05 ROFF=1G)`);
          break;
        }
      }
    }
    lines.push(...models);
    if (hot) lines.push(`.temp ${net.temp}`);
    if (want.has('op')) lines.push('.op');
    if (an.tstop && want.has('tran')) lines.push(`.tran ${S(an.dt || an.tstop / 1000)} ${S(an.tstop)}${sch.comps.some(c => c.type === 'C' && String(c.props.ic || '').trim()) ? ' UIC' : ''}`);
    if (an.fstart && an.fstop && want.has('ac')) lines.push(`.ac dec ${an.ppd || 20} ${S(an.fstart)} ${S(an.fstop)}`);
    if (an.extra) lines.push(...an.extra); // further analysis lines or a .control block (circuit-sim-analyses.js)
    lines.push('.end');
    return lines.join('\n');
  }

  // ------------------------------------------------------------------ examples
  let idc = 0;
  const C_ = (type, name, x, y, rot, props = {}) => ({ id: 'c' + (++idc), type, name, x, y, rot, props: { ...PARTS[type].props, ...props } });
  const W_ = (x1, y1, x2, y2) => ({ x1, y1, x2, y2 });
  const EXAMPLES = {
    rc: () => ({
      title: 'RC charging (τ = 1 ms)',
      comps: [C_('V', 'V1', 0, 0, 1, { wave: 'pulse', v1: '0', v2: '5', td: '0.5m', tr: '1µ', tf: '1µ', pw: '10m', per: '20m' }), C_('R', 'R1', 3, -2, 0, { value: '1k' }),
        C_('C', 'C1', 6, 0, 1, { value: '1µ' }), C_('GND', 'GND', 0, 2, 0), C_('PROBE', 'in', 0, -2, 0), C_('PROBE', 'out', 6, -2, 0)],
      wires: [W_(0, -2, 1, -2), W_(5, -2, 6, -2), W_(0, 2, 6, 2)],
      analysis: { tstop: '6m', points: '600', probes: ['in', 'out'] },
    }),
    rlc: () => ({
      title: 'RLC ringing (f₀ ≈ 5 kHz, Q ≈ 3.2)',
      comps: [C_('V', 'V1', 0, 0, 1, { wave: 'pulse', v1: '0', v2: '1', td: '0.1m', tr: '1µ', tf: '1µ', pw: '1', per: '2' }), C_('R', 'R1', 3, -2, 0, { value: '10' }),
        C_('L', 'L1', 8, -2, 0, { value: '1m' }), C_('C', 'C1', 11, 0, 1, { value: '1µ' }), C_('GND', 'GND', 0, 2, 0), C_('PROBE', 'vc', 11, -2, 0)],
      wires: [W_(0, -2, 1, -2), W_(5, -2, 6, -2), W_(10, -2, 11, -2), W_(0, 2, 11, 2)],
      analysis: { tstop: '2m', points: '1000', probes: ['vc'], fstart: '100', fstop: '100k', acin: 'V1', acout: 'vc' },
    }),
    rectifier: () => ({
      title: 'Half-wave rectifier with smoothing',
      comps: [C_('V', 'V1', 0, 0, 1, { wave: 'sine', vo: '0', va: '10', freq: '50' }), C_('D', 'D1', 3, -2, 0), C_('R', 'R1', 7, 0, 1, { value: '1k' }),
        C_('C', 'C1', 10, 0, 1, { value: '100µ' }), C_('GND', 'GND', 0, 2, 0), C_('PROBE', 'vin', 0, -2, 0), C_('PROBE', 'vout', 10, -2, 0)],
      wires: [W_(0, -2, 1, -2), W_(5, -2, 10, -2), W_(0, 2, 10, 2)],
      analysis: { tstop: '80m', points: '1600', probes: ['vin', 'vout'] },
    }),
    divider: () => ({
      title: 'Voltage divider (12 V → 3.84 V)',
      comps: [C_('V', 'V1', 0, 0, 1, { wave: 'dc', dc: '12' }), C_('R', 'R1', 3, -2, 0, { value: '10k' }), C_('R', 'R2', 6, 0, 1, { value: '4k7' }),
        C_('GND', 'GND', 0, 2, 0), C_('PROBE', 'vout', 6, -2, 0)],
      wires: [W_(0, -2, 1, -2), W_(5, -2, 6, -2), W_(0, 2, 6, 2)],
      analysis: { tstop: '1m', points: '100', probes: ['vout'] },
    }),
    inverting: () => ({
      title: 'Inverting op-amp amplifier (gain −4.7)',
      comps: [C_('OA', 'U1', 8, 0, 0, { vpos: '15', vneg: '-15' }), C_('R', 'Rin', 3, -1, 0, { value: '10k' }), C_('R', 'Rf', 8, -4, 0, { value: '47k' }),
        C_('V', 'V1', 0, 1, 1, { wave: 'sine', vo: '0', va: '0.5', freq: '1k' }), C_('GND', 'GND', 0, 3, 0), C_('GND', 'GND', 6, 3, 0),
        C_('PROBE', 'vin', 0, -1, 0), C_('PROBE', 'vout', 10, 0, 0)],
      wires: [W_(0, -1, 1, -1), W_(5, -1, 6, -1), W_(6, -1, 6, -4), W_(10, -4, 10, 0), W_(6, 1, 6, 3)],
      analysis: { tstop: '3m', points: '900', probes: ['vin', 'vout'], fstart: '10', fstop: '1meg', acin: 'V1', acout: 'vout' },
    }),
    astable: () => ({
      title: 'Op-amp relaxation oscillator (≈ 455 Hz)',
      comps: [C_('OA', 'U1', 10, 0, 0, { vpos: '12', vneg: '-12' }), C_('R', 'Rf', 10, -5, 0, { value: '10k' }), C_('C', 'C1', 2, 1, 1, { value: '100n', ic: '0.1' }),
        C_('R', 'R1', 10, 5, 0, { value: '10k' }), C_('R', 'R2', 8, 7, 1, { value: '10k' }), C_('GND', 'GND', 2, 3, 0), C_('GND', 'GND', 8, 9, 0),
        C_('PROBE', 'vout', 12, 0, 0), C_('PROBE', 'vc', 2, -1, 0)],
      wires: [W_(8, -1, 8, -5), W_(12, -5, 12, 0), W_(2, -1, 8, -1), W_(12, 0, 12, 5), W_(8, 1, 8, 5)],
      analysis: { tstop: '10m', points: '2000', probes: ['vout', 'vc'] },
    }),
    ledswitch: () => ({
      title: 'Transistor switch driving an LED',
      comps: [C_('V', 'Vcc', 0, -4, 1, { wave: 'dc', dc: '5' }), C_('GND', 'GND', 0, -2, 0), C_('R', 'Rled', 8, -4, 1, { value: '220' }),
        C_('LED', 'D1', 8, 0, 1, { color: 'red' }), C_('NPN', 'Q1', 8, 4, 0), C_('GND', 'GND', 8, 6, 0), C_('R', 'Rb', 3, 4, 0, { value: '4k7' }),
        C_('V', 'Vin', 1, 6, 1, { wave: 'pulse', v1: '0', v2: '5', td: '0.2m', tr: '10µ', tf: '10µ', pw: '1m', per: '2m' }), C_('GND', 'GND', 1, 8, 0),
        C_('PROBE', 'vin', 1, 4, 0), C_('PROBE', 'vc', 8, 2, 0)],
      wires: [W_(0, -6, 8, -6), W_(5, 4, 6, 4)],
      analysis: { tstop: '4m', points: '800', probes: ['vin', 'vc'], currents: ['Rled'] },
    }),
    // ---- audio examples: `audio` names the input source and the output the bench's Listen panel uses
    tone: () => ({
      title: 'Big Muff tone stack (low-pass and high-pass blended by a pot)',
      comps: [C_('V', 'IN', 0, 6, 1, { wave: 'sine', vo: '0', va: '0.5', freq: '220' }), C_('GND', 'GND', 0, 8, 0),
        C_('R', 'R1', 3, -2, 0, { value: '22k' }), C_('C', 'C1', 6, 0, 1, { value: '10n' }), C_('GND', 'GND', 6, 2, 0),
        C_('C', 'C2', 3, 4, 0, { value: '3.9n' }), C_('R', 'R2', 6, 6, 1, { value: '22k' }), C_('GND', 'GND', 6, 8, 0),
        C_('POT', 'TONE', 10, 1, 1, { value: '100k', pos: '0.5' }), C_('R', 'RL', 14, 3, 1, { value: '100k' }), C_('GND', 'GND', 14, 5, 0),
        C_('PROBE', 'in', 0, -2, 0), C_('PROBE', 'out', 14, 1, 0)],
      wires: [W_(0, 4, 0, -2), W_(0, -2, 1, -2), W_(0, 4, 1, 4), W_(5, -2, 10, -2), W_(10, -2, 10, -1), W_(5, 4, 10, 4), W_(10, 4, 10, 3), W_(12, 1, 14, 1)],
      analysis: { tstop: '20m', points: '2000', probes: ['in', 'out'], fstart: '20', fstop: '20k', acin: 'IN', acout: 'out' },
      audio: { in: 'IN', out: 'out' },
    }),
    clipper: () => ({
      title: 'Op-amp drive and diode clipper (distortion)',
      comps: [C_('V', 'IN', 0, 3, 1, { wave: 'sine', vo: '0', va: '0.2', freq: '220' }), C_('GND', 'GND', 0, 5, 0),
        C_('OA', 'U1', 5, 0, 0, { vpos: '9', vneg: '-9', gain: '100k', gbw: '1meg' }), C_('R', 'R1', -1, -1, 0, { value: '4k7' }), C_('GND', 'GND', -3, -1, 0),
        C_('POT', 'DRIVE', 5, -4, 0, { value: '500k', pos: '0.3' }), C_('R', 'R2', 10, 0, 0, { value: '10k' }),
        C_('D', 'D1', 14, 2, 1, { is: '2.52n', nf: '1.752' }), C_('GND', 'GND', 14, 4, 0), C_('D', 'D2', 16, 2, 3, { is: '2.52n', nf: '1.752' }), C_('GND', 'GND', 16, 4, 0),
        C_('C', 'C1', 18, 2, 1, { value: '4.7n' }), C_('GND', 'GND', 18, 4, 0),
        C_('PROBE', 'in', 0, 1, 0), C_('PROBE', 'out', 18, 0, 0)],
      wires: [W_(0, 1, 3, 1), W_(1, -1, 3, -1), W_(3, -1, 3, -4), W_(5, -6, 7, -6), W_(7, -6, 7, -4), W_(7, -4, 7, 0), W_(7, 0, 8, 0), W_(12, 0, 18, 0)],
      analysis: { tstop: '10m', points: '2000', probes: ['in', 'out'] },
      audio: { in: 'IN', out: 'out' },
    }),
    sallenkey: () => ({
      title: 'Sallen–Key low-pass with a dual-gang cutoff pot',
      comps: [C_('V', 'IN', 0, 3, 1, { wave: 'sine', vo: '0', va: '0.5', freq: '440' }), C_('GND', 'GND', 0, 5, 0),
        C_('R', 'R1', 3, 1, 0, { value: '1k' }), C_('POT', 'CUTa', 7, 1, 0, { value: '47k', pos: '0.3', gang: 'CUT' }),
        C_('C', 'C1', 11, -1, 1, { value: '20n' }), C_('R', 'R2', 13, 1, 0, { value: '1k' }), C_('POT', 'CUTb', 17, 1, 0, { value: '47k', pos: '0.3', gang: 'CUT' }),
        C_('C', 'C2', 20, 3, 1, { value: '10n' }), C_('GND', 'GND', 20, 5, 0), C_('OA', 'U1', 24, 0, 0, { vpos: '12', vneg: '-12' }),
        C_('PROBE', 'in', 0, 1, 0), C_('PROBE', 'out', 26, 0, 0)],
      wires: [W_(0, 1, 1, 1), W_(7, -1, 9, -1), W_(9, -1, 9, 1), W_(9, 1, 11, 1), W_(17, -1, 19, -1), W_(19, -1, 19, 1), W_(19, 1, 22, 1),
        W_(11, -3, 26, -3), W_(26, -3, 26, 0), W_(22, -1, 22, -2), W_(22, -2, 26, -2)],
      analysis: { tstop: '20m', points: '2000', probes: ['in', 'out'], fstart: '20', fstop: '20k', acin: 'IN', acout: 'out' },
      audio: { in: 'IN', out: 'out' },
    }),
    fuzz: () => ({
      title: 'Two-transistor fuzz (silicon Fuzz Face)',
      comps: [C_('V', 'VCC', -3, -7, 1, { wave: 'dc', dc: '9' }), C_('GND', 'GND', -3, -5, 0),
        C_('V', 'IN', 0, 5, 1, { wave: 'sine', vo: '0', va: '0.1', freq: '220' }), C_('GND', 'GND', 0, 7, 0),
        C_('C', 'C1', 3, 3, 0, { value: '2.2µ' }), C_('NPN', 'Q1', 7, 3, 0, { bf: '250', is: '1e-14' }), C_('GND', 'GND', 7, 5, 0),
        C_('R', 'R1', 7, -1, 1, { value: '33k' }), C_('NPN', 'Q2', 11, 1, 0, { bf: '250', is: '1e-14' }),
        C_('R', 'R4', 11, -3, 1, { value: '470' }), C_('R', 'R5', 11, -7, 1, { value: '8.2k' }),
        C_('C', 'C3', 14, -5, 0, { value: '10n' }), C_('POT', 'VOL', 16, -3, 1, { value: '500k', pos: '0.3' }), C_('GND', 'GND', 16, -1, 0),
        C_('R', 'RL', 20, -1, 1, { value: '100k' }), C_('GND', 'GND', 20, 1, 0),
        C_('POT', 'FUZZ', 14, 5, 3, { value: '1k', pos: '0.8' }), C_('GND', 'GND', 14, 7, 0), C_('C', 'C2', 12, 7, 1, { value: '22µ' }), C_('GND', 'GND', 12, 9, 0),
        C_('R', 'R3', 8, 11, 0, { value: '100k' }),
        C_('PROBE', 'in', 0, 3, 0), C_('PROBE', 'out', 20, -3, 0)],
      wires: [W_(-3, -9, 11, -9), W_(7, -9, 7, -3), W_(0, 3, 1, 3), W_(7, 1, 9, 1), W_(11, -5, 12, -5), W_(18, -3, 20, -3),
        W_(11, 3, 14, 3), W_(11, 3, 11, 11), W_(11, 11, 10, 11), W_(6, 11, 5, 11), W_(5, 11, 5, 3)],
      analysis: { tstop: '30m', points: '3000', probes: ['in', 'out'] },
      audio: { in: 'IN', out: 'out' },
    }),
  };
  const EXAMPLE_LIST = [['rc', 'RC charging'], ['rlc', 'RLC ringing'], ['rectifier', 'Half-wave rectifier'], ['divider', 'Voltage divider'], ['inverting', 'Inverting op-amp amplifier'], ['astable', 'Op-amp oscillator'], ['ledswitch', 'Transistor LED switch'], ['tone', 'Audio: Big Muff tone stack'], ['clipper', 'Audio: diode clipper distortion'], ['sallenkey', 'Audio: Sallen–Key filter, cutoff pot'], ['fuzz', 'Audio: transistor fuzz']];

  return { PARTS, LED_VF, PIN_NAMES, T555_VARIANTS, rotate, pinPoints, connectivity, netlist, spice, spiceName, nextName, EXAMPLES, EXAMPLE_LIST };
})();

// =============================================================================================
// ngspice helpers: split a netlist into one run per analysis, read results, compare engines
// =============================================================================================
const SPX = (() => {
  const ANALYSIS = /^\s*\.(op|tran|ac|dc|noise|tf|disto|pz|sens)\b/i;

  /**
   * The engine returns one result per run, so a netlist with several analyses becomes several netlists,
   * each keeping one analysis line (the others are commented out). Continuation lines (+) stay attached.
   */
  function splitAnalyses(text) {
    const lines = String(text).replace(/\r/g, '').split('\n');
    const idx = [];
    lines.forEach((l, i) => { if (ANALYSIS.test(l)) idx.push(i); });
    // the line each continuation line (+ …) belongs to
    let owner = 0;
    const base = lines.map((l, j) => (/^\s*\+/.test(l) ? owner : (owner = j)));
    return idx.map(i => {
      const kind = lines[i].match(ANALYSIS)[1].toLowerCase();
      const out = lines.map((l, j) => (idx.includes(base[j]) && base[j] !== i ? '* ' + l : l));
      if (!out.some(l => /^\s*\.end\s*$/i.test(l))) out.push('.end');
      return { kind, line: lines[i].trim(), netlist: out.join('\n') };
    });
  }

  /** A friendlier shape for the engine's result. */
  function interpret(r) {
    if (!r || !r.variableNames || !r.variableNames.length || !r.numPoints) return null;
    if (r.dataType === 'complex') {
      return { kind: 'complex', x: { name: r.data[0].name, values: r.data[0].values.map(c => c.real) }, vars: r.data.slice(1).map(d => ({ name: d.name, type: d.type, re: d.values.map(c => c.real), im: d.values.map(c => c.img) })) };
    }
    if (r.numPoints === 1) return { kind: 'op', vars: r.data.map(d => ({ name: d.name, type: d.type, value: d.values[0] })) };
    return { kind: 'real', x: { name: r.data[0].name, type: r.data[0].type, values: r.data[0].values }, vars: r.data.slice(1).map(d => ({ name: d.name, type: d.type, values: d.values })) };
  }

  /** Linear interpolation of (xs, ys) at x; xs ascending. */
  function interp(xs, ys, x) {
    if (x <= xs[0]) return ys[0];
    if (x >= xs[xs.length - 1]) return ys[ys.length - 1];
    let lo = 0, hi = xs.length - 1;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (xs[m] <= x) lo = m; else hi = m; }
    const t = (x - xs[lo]) / ((xs[hi] - xs[lo]) || 1);
    return ys[lo] + t * (ys[hi] - ys[lo]);
  }

  /** Largest |a − b| with b interpolated onto a's x points, and the range of a (for a relative figure). */
  function maxDiff(xa, ya, xb, yb) {
    let d = 0, lo = Infinity, hi = -Infinity;
    for (let i = 0; i < xa.length; i++) { d = Math.max(d, Math.abs(ya[i] - interp(xb, yb, xa[i]))); lo = Math.min(lo, ya[i]); hi = Math.max(hi, ya[i]); }
    return { max: d, range: hi - lo };
  }

  /** ngspice (as compiled here) hangs on non-ASCII input, so transliterate the usual suspects and drop the rest. */
  const TRANSLIT = { 'µ': 'u', 'μ': 'u', 'Ω': 'ohm', 'τ': 'tau', '—': '-', '–': '-', '−': '-', '×': 'x', '°': 'deg', '±': '+-', '²': '^2', '³': '^3', '‘': "'", '’': "'", '“': '"', '”': '"', '…': '...' };
  const ascii = text => String(text).replace(/[^\x00-\x7f]/g, c => TRANSLIT[c] ?? '?');

  const EXAMPLES = [
    ['Common-emitter amplifier (2N2222 model)', `* Common-emitter amplifier with a 2N2222 (Fairchild model card)
VCC vcc 0 12
VIN in 0 SIN(0 20m 1k) AC 1
C1 in b 10u
R1 vcc b 47k
R2 b 0 10k
RC vcc c 4.7k
RE e 0 1k
CE e 0 100u
C2 c out 10u
RL out 0 47k
Q1 c b e Q2N2222
.model Q2N2222 NPN(IS=14.34f XTI=3 EG=1.11 VAF=74.03 BF=255.9 NE=1.307 ISE=14.34f IKF=.2847 XTB=1.5 BR=6.092 NC=2 ISC=0 IKR=0 RC=1
+ CJC=7.306p MJC=.3416 VJC=.75 FC=.5 CJE=22.01p MJE=.377 VJE=.75 TR=46.91n TF=411.1p ITF=.6 VTF=1.7 XTF=3 RB=10)
.op
.tran 5u 4m
.ac dec 20 10 100meg
.end`],
    ['Bridge rectifier with 1N4148 diodes', `* Full-wave bridge rectifier, 12 V peak at 50 Hz, smoothing capacitor
VAC a b SIN(0 12 50)
D1 a p D1N4148
D2 b p D1N4148
D3 n a D1N4148
D4 n b D1N4148
RL p n 1k
C1 p n 100u
RG n 0 1meg
.model D1N4148 D(IS=4.352n N=1.906 BV=110 IBV=0.0001 RS=0.6458 CJO=7.048p VJ=0.869 M=0.03 FC=0.5 TT=3.48n)
.tran 50u 60m
.end`],
    ['Sallen-Key low-pass (1 kHz Butterworth)', `* Unity-gain Sallen-Key low-pass, fc = 1 kHz, Q = 0.707, with an ideal op-amp (VCVS)
VIN in 0 AC 1
R1 in a 11.25k
R2 a b 11.25k
C1 a out 20n
C2 b 0 10n
E1 out 0 b out 100k
.ac dec 50 10 100k
.end`],
    ['RC charging (compare with the schematic)', `* RC charging, tau = 1 ms
V1 in 0 PULSE(0 5 0.5m 1u 1u 10m 20m)
R1 in out 1k
C1 out 0 1u
.tran 10u 6m
.end`],
  ];

  return { splitAnalyses, interpret, interp, maxDiff, ascii, EXAMPLES };
})();

// =============================================================================================
// User interface
// =============================================================================================
const CS_SCRIPT_SRC = typeof document !== 'undefined' && document.currentScript ? document.currentScript.src : '';

/** Load a script that sits beside this one (the bench), resolving when `ready()` is true. */
function csLoadScript(name, ready) {
  return new Promise((resolve, reject) => {
    if (ready()) { resolve(); return; }
    const s = document.createElement('script');
    s.src = new URL(name, CS_SCRIPT_SRC || location.origin + '/tools/circuit-sim.js').href;
    s.onload = () => (ready() ? resolve() : reject(new Error(name + ' did not load')));
    s.onerror = () => reject(new Error('could not load ' + name));
    document.head.append(s);
  });
}

if (typeof GW !== 'undefined') GW.tool('circuit-sim', async (root, k) => {
  const { h } = k;
  // the instrument bench and the audio player live in their own files; the simulator works without them
  let BenchUI = null;
  try {
    await csLoadScript('circuit-sim-bench.js', () => typeof CSBench !== 'undefined');
    await csLoadScript('circuit-sim-bench-ui.js', () => typeof self.CSBenchUI !== 'undefined');
    BenchUI = self.CSBenchUI;
  } catch (e) { console.warn('circuit-sim: the instrument bench is unavailable —', e.message); }
  // the sweep, Monte Carlo, noise and sensitivity tabs, likewise (they also add their examples to the list)
  let AnaUI = null;
  try {
    await csLoadScript('circuit-sim-analyses.js', () => typeof CSAnalyses !== 'undefined');
    await csLoadScript('circuit-sim-analyses-ui.js', () => typeof self.CSAnalysesUI !== 'undefined');
    AnaUI = self.CSAnalysesUI;
  } catch (e) { console.warn('circuit-sim: the sweep analyses are unavailable —', e.message); }
  let bench = null, ana = null;
  const st = k.store('circuit-sim');
  const NS = 'http://www.w3.org/2000/svg';
  const GRID = 20;
  const F = EN.fmt;
  const COLORS = ['#b4521f', '#1f5f8b', '#2e8b57', '#8e44ad', '#c0392b', '#d4a017', '#16a085', '#7f8c8d'];

  root.append(h('style', {}, `
    .cs-bar { display: flex; flex-wrap: wrap; gap: .35rem; align-items: center; }
    .cs-bar .t-btn.on { background: var(--accent); color: #fff; border-color: var(--accent); }
    .cs-pal { display: flex; flex-wrap: wrap; gap: .3rem; }
    .cs-pal button { font: 600 .78rem var(--sans); padding: .3rem .5rem; border-radius: 7px; border: 1px solid var(--line); background: var(--surface); color: var(--ink); cursor: pointer; }
    .cs-pal button.on { background: var(--accent); color: #fff; border-color: var(--accent); }
    .cs-wrap { overflow: auto; border: 1px solid var(--line); border-radius: 10px; background: var(--bg); max-height: 70vh; }
    .cs-svg { display: block; touch-action: none; user-select: none; outline: none; }
    .tool-root.t-fs .cs-wrap { max-height: none; }
    @media (min-width: 900px) {
      .tool-root.t-fs .cs-main { display: grid; grid-template-columns: minmax(0, 1fr) minmax(320px, 440px); gap: 0 .8rem; align-items: start; }
      .tool-root.t-fs .cs-main > * { grid-column: 2; min-width: 0; }
      .tool-root.t-fs .cs-main > .cs-left { grid-column: 1; grid-row: 1 / span 20; }
      .tool-root.t-fs.t-fs-hide-side .cs-main { grid-template-columns: minmax(0, 1fr); }
      .tool-root.t-fs.t-fs-hide-side .cs-main > .cs-left { grid-row: auto; }
    }
    .cs-svg .grid { fill: var(--faint); opacity: .45; }
    .cs-svg .part { stroke: var(--ink); fill: none; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
    .cs-svg .part.fill { fill: var(--ink); }
    .cs-svg .sel .part { stroke: var(--accent); }
    .cs-svg .sel .part.fill { fill: var(--accent); }
    .cs-svg .wire { stroke: #1f5f8b; stroke-width: 2.5; stroke-linecap: round; }
    .cs-svg .wire.sel { stroke: var(--accent); stroke-width: 3.5; }
    .cs-svg .wire.preview { stroke-dasharray: 5 4; opacity: .8; }
    .cs-svg .dot { fill: #1f5f8b; }
    .cs-svg .pin { fill: var(--surface); stroke: var(--muted); stroke-width: 1.2; }
    .cs-svg .lbl { font: 600 11px var(--sans); fill: var(--muted); }
    .cs-svg .val { font: 11px var(--mono); fill: var(--ink); }
    .cs-svg .nv { font: 600 10.5px var(--mono); fill: #2e8b57; paint-order: stroke; stroke: var(--bg); stroke-width: 3px; }
    .cs-svg .hit { fill: transparent; stroke: none; cursor: move; }
    .cs-svg .whit { stroke: transparent; stroke-width: 12; cursor: pointer; }
    .cs-svg .probe { fill: #2e8b57; }
    .cs-svg .pinlbl { font: 600 9px var(--sans); fill: var(--muted); }
    .cs-svg .pinnum { font: 8px var(--mono); fill: var(--faint); }
    .cs-svg .live-on .part { stroke: #2e8b57; }
    .cs-props { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: .6rem; }
    .cs-plot { width: 100%; height: auto; display: block; }
    .cs-plot .grid { stroke: var(--line); stroke-width: 1; }
    .cs-plot .axis { stroke: var(--muted); stroke-width: 1; }
    .cs-plot text { font: 11px var(--mono); fill: var(--muted); }
    .cs-plot .lbl { fill: var(--ink); font-weight: 600; }
    .cs-plot .cursor { stroke: var(--muted); stroke-dasharray: 3 3; }
    .cs-read { font: .85rem var(--mono); color: var(--muted); min-height: 1.3em; }
    .cs-warn { color: #b9650f; font-size: .88rem; }
    .cs-help { color: var(--faint); font-size: .84rem; }
    .cs-checks { display: flex; flex-wrap: wrap; gap: .4rem .9rem; }
  `));

  // ------------------------------------------------------------------ state
  let sch = st.get('sch', null) || SCH.EXAMPLES.rc();
  let an = Object.assign({ tstop: '6m', points: '600', method: 'trap', fstart: '10', fstop: '100k', ppd: '20', acin: '', acout: '', probes: [], currents: [] }, st.get('an', {}), sch.analysis || {});
  if (!sch.analysis && st.get('an', null)) an = Object.assign(an, st.get('an'));
  let live = null; // the running live simulation (switches and pots act on it), or null
  let mode = 'select'; // select | wire | place:<TYPE>
  let selected = null; // {kind:'comp', id} | {kind:'wire', index}
  let dcResult = null;
  const undo = [], redo = [];
  const snapshot = () => JSON.stringify(sch);
  function commit() {
    if (live) stopLive();
    if (bench) bench.onCircuitChange();
    undo.push(lastSnap); if (undo.length > 100) undo.shift(); redo.length = 0;
    lastSnap = snapshot();
    saveSoon();
    refreshDC();
    draw();
  }
  let lastSnap = snapshot();
  const saveSoon = k.debounce(() => { st.set('sch', sch); st.set('an', an); }, 300);
  function load(obj) { if (live) stopLive(); sch = obj; selected = null; lastSnap = snapshot(); if (sch.analysis) an = Object.assign(an, sch.analysis); if (bench) bench.onLoad(sch); syncAnalysisInputs(); saveSoon(); refreshDC(); draw(); renderProps(); if (ana) ana.onLoad(sch); }
  /** The circuit as simulated: the schematic plus whatever the bench has connected (generator, supplies). */
  function buildNet() { const net = SCH.netlist(sch); if (bench) bench.augment(net); return net; }

  // ------------------------------------------------------------------ toolbar
  const modeBtns = {};
  const mb = (id, label, title) => (modeBtns[id] = h('button', { class: 't-btn small', type: 'button', title, onclick: () => setMode(id) }, label));
  const palette = h('div', { class: 'cs-pal', role: 'toolbar', 'aria-label': 'Parts' },
    Object.entries(SCH.PARTS).map(([t, p]) => (modeBtns['place:' + t] = h('button', { type: 'button', title: 'Place: ' + p.label, onclick: () => setMode('place:' + t) }, ({ R: 'Resistor', C: 'Capacitor', L: 'Inductor', V: 'V source', I: 'I source', D: 'Diode', LED: 'LED', SW: 'Switch', OA: 'Op-amp', NPN: 'NPN', PNP: 'PNP', NMOS: 'NMOS', GND: 'Ground', PROBE: 'Probe',
      PMOS: 'PMOS', ZD: 'Zener', POT: 'Pot', PUSH: 'Push button', SPDT: 'SPDT', RELAY: 'Relay', NE555: '555', REG78: '78xx', LM317: 'LM317', OPTO: 'Opto', LM386: 'LM386', OA5: 'Op-amp ±V' })[t] || t))));
  function setMode(m) {
    mode = m;
    if (bench) bench.cancelAttach(true);
    for (const [id, b] of Object.entries(modeBtns)) b.classList.toggle('on', id === m);
    svg.style.cursor = m === 'select' ? 'default' : 'crosshair';
    hint.textContent = m === 'wire' ? 'Drag from one point to another to draw a wire (it bends at a right angle). Esc to stop.'
      : m.startsWith('place:') ? `Click on the grid to place a ${SCH.PARTS[m.slice(6)].label.toLowerCase()}. R rotates the selected part.`
      : 'Click a part to select it; drag to move. R rotates, Delete removes, double-click a switch to toggle it. Cmd/Ctrl+Z undoes.';
  }
  const exSel = h('select', { class: 't-select', 'aria-label': 'Examples' }, h('option', { value: '' }, 'Load an example…'), SCH.EXAMPLE_LIST.map(([v, t]) => h('option', { value: v }, t)));
  exSel.addEventListener('change', () => { if (!exSel.value) return; pushUndo(); load(SCH.EXAMPLES[exSel.value]()); exSel.value = ''; runDefault(); });
  function pushUndo() { undo.push(snapshot()); redo.length = 0; }
  const hint = h('p', { class: 'cs-help' });
  const zoomLevel = { z: st.get('zoom', 1.6), auto: st.get('zoom', null) === null };
  const bar = h('div', { class: 't-panel' },
    h('div', { class: 'cs-bar' }, mb('select', 'Select', 'Select and move (Esc)'), mb('wire', 'Wire', 'Draw wires (W)'), h('span', { class: 't-spacer' }), exSel,
      h('button', { class: 't-btn small', type: 'button', title: 'Undo (Cmd/Ctrl+Z)', onclick: doUndo }, 'Undo'),
      h('button', { class: 't-btn small', type: 'button', title: 'Redo (Shift+Cmd/Ctrl+Z)', onclick: doRedo }, 'Redo'),
      h('button', { class: 't-btn small', type: 'button', onclick: () => { zoomLevel.z = Math.min(3, zoomLevel.z * 1.2); zoomLevel.auto = false; st.set('zoom', zoomLevel.z); draw(); } }, 'Zoom +'),
      h('button', { class: 't-btn small', type: 'button', onclick: () => { zoomLevel.z = Math.max(0.6, zoomLevel.z / 1.2); zoomLevel.auto = false; st.set('zoom', zoomLevel.z); draw(); } }, 'Zoom −'),
      h('button', { class: 't-btn small', type: 'button', onclick: () => { pushUndo(); load({ title: 'New circuit', comps: [], wires: [] }); } }, 'Clear'),
      h('button', { class: 't-btn small', type: 'button', onclick: () => k.download((sch.title || 'circuit').replace(/[^\w-]+/g, '_') + '.json', JSON.stringify({ ...sch, analysis: an }, null, 2), 'application/json') }, 'Save JSON'),
      h('button', { class: 't-btn small', type: 'button', onclick: async () => { const f = await k.pickFile('.json,application/json'); if (!f) return; try { const o = JSON.parse(await k.readFile(f)); if (!Array.isArray(o.comps) || !Array.isArray(o.wires)) throw new Error('not a circuit file'); pushUndo(); load(o); } catch (e) { k.toast('Could not load: ' + e.message, 'err'); } } }, 'Load JSON'),
      h('button', { class: 't-btn small', type: 'button', onclick: showSpice }, 'SPICE netlist')),
    h('div', { style: { marginTop: '.5rem' } }, palette), hint);

  // ------------------------------------------------------------------ canvas
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('class', 'cs-svg');
  svg.setAttribute('tabindex', '0');
  svg.setAttribute('role', 'application');
  svg.setAttribute('aria-label', 'Schematic editor');
  const wrap = h('div', { class: 'cs-wrap' }, svg);
  let fs = null;
  const status = h('div', { class: 'cs-warn', 'aria-live': 'polite' });
  const props = h('div');

  const el = (tag, attrs = {}, parent) => { const e = document.createElementNS(NS, tag); for (const [a, v] of Object.entries(attrs)) e.setAttribute(a, v); if (parent) parent.append(e); return e; };
  const txt = (parent, x, y, s, cls, anchor = 'middle') => { const t = el('text', { x, y, class: cls, 'text-anchor': anchor }, parent); t.textContent = s; return t; };

  /** Draw a part symbol in local coordinates (grid units, pins at ±2). */
  function symbol(g, c) {
    const P = (d, cls = 'part') => el('path', { d, class: cls }, g);
    const u = GRID;
    switch (c.type) {
      case 'R': P(`M${-2 * u} 0 H${-1.2 * u} l${0.2 * u} ${-0.4 * u} l${0.4 * u} ${0.8 * u} l${0.4 * u} ${-0.8 * u} l${0.4 * u} ${0.8 * u} l${0.4 * u} ${-0.8 * u} l${0.2 * u} ${0.4 * u} H${2 * u}`); break;
      case 'C': P(`M${-2 * u} 0 H${-0.25 * u} M${-0.25 * u} ${-0.7 * u} V${0.7 * u} M${0.25 * u} ${-0.7 * u} V${0.7 * u} M${0.25 * u} 0 H${2 * u}`); break;
      case 'L': P(`M${-2 * u} 0 H${-1.4 * u} a${0.35 * u} ${0.35 * u} 0 0 1 ${0.7 * u} 0 a${0.35 * u} ${0.35 * u} 0 0 1 ${0.7 * u} 0 a${0.35 * u} ${0.35 * u} 0 0 1 ${0.7 * u} 0 a${0.35 * u} ${0.35 * u} 0 0 1 ${0.7 * u} 0 H${2 * u}`); break;
      case 'V': case 'I': {
        P(`M${-2 * u} 0 H${-0.8 * u} M${0.8 * u} 0 H${2 * u}`);
        el('circle', { cx: 0, cy: 0, r: 0.8 * u, class: 'part' }, g);
        if (c.type === 'I') P(`M${-0.45 * u} 0 H${0.45 * u} M${0.2 * u} ${-0.25 * u} L${0.45 * u} 0 L${0.2 * u} ${0.25 * u}`);
        else if (c.props.wave === 'sine') P(`M${-0.5 * u} 0 q${0.25 * u} ${-0.6 * u} ${0.5 * u} 0 t${0.5 * u} 0`);
        else if (c.props.wave === 'pulse') P(`M${-0.5 * u} ${0.3 * u} h${0.25 * u} v${-0.6 * u} h${0.5 * u} v${0.6 * u} h${0.25 * u}`);
        else P(`M${-0.55 * u} ${-0.25 * u} v${0.5 * u} M${-0.8 * u} 0 h0 M${-0.3 * u} 0 h0 M${0.3 * u} 0 H${0.55 * u}`);
        break;
      }
      case 'D': case 'LED':
        P(`M${-2 * u} 0 H${-0.5 * u} M${0.5 * u} 0 H${2 * u} M${0.5 * u} ${-0.6 * u} V${0.6 * u}`);
        el('path', { d: `M${-0.5 * u} ${-0.6 * u} L${0.5 * u} 0 L${-0.5 * u} ${0.6 * u} Z`, class: 'part' + (c.type === 'D' ? ' fill' : ''), style: c.type === 'LED' ? `fill:${({ red: '#e74c3c', yellow: '#f1c40f', green: '#2ecc71', blue: '#3498db', white: '#ecf0f1', infrared: '#8e44ad' })[c.props.color] || '#e74c3c'}` : '' }, g);
        if (c.type === 'LED' && c._glow > 0.02) el('circle', { cx: 0, cy: 0, r: 1.1 * u, style: `fill:${({ red: '#ff4d3d', yellow: '#ffd23f', green: '#3dff7a', blue: '#3da5ff', white: '#ffffff', infrared: '#b05cff' })[c.props.color] || '#ff4d3d'};opacity:${(0.15 + 0.55 * c._glow).toFixed(2)};stroke:none` }, g);
        if (c.type === 'LED') P(`M${0.1 * u} ${-0.75 * u} l${0.4 * u} ${-0.4 * u} m${-0.15 * u} 0 h${0.15 * u} v${0.15 * u} M${0.45 * u} ${-0.65 * u} l${0.4 * u} ${-0.4 * u} m${-0.15 * u} 0 h${0.15 * u} v${0.15 * u}`);
        break;
      case 'SW': {
        const closed = String(c.props.closed) !== 'false';
        P(`M${-2 * u} 0 H${-0.8 * u} M${0.8 * u} 0 H${2 * u}`);
        el('circle', { cx: -0.8 * u, cy: 0, r: 2.5, class: 'part fill' }, g); el('circle', { cx: 0.8 * u, cy: 0, r: 2.5, class: 'part fill' }, g);
        P(closed ? `M${-0.8 * u} 0 L${0.8 * u} ${-0.1 * u}` : `M${-0.8 * u} 0 L${0.6 * u} ${-0.8 * u}`);
        break;
      }
      case 'OA':
        P(`M${-1.2 * u} ${-1.6 * u} V${1.6 * u} L${1.4 * u} 0 Z M${-2 * u} ${-u} H${-1.2 * u} M${-2 * u} ${u} H${-1.2 * u} M${1.4 * u} 0 H${2 * u}`);
        txt(g, -0.85 * u, -0.6 * u, '−', 'lbl'); txt(g, -0.85 * u, 1.35 * u, '+', 'lbl');
        break;
      case 'NPN': case 'PNP': {
        P(`M${-2 * u} 0 H${-0.6 * u} M${-0.6 * u} ${-0.8 * u} V${0.8 * u} M${-0.6 * u} ${-0.35 * u} L0 ${-1.0 * u} V${-2 * u} M${-0.6 * u} ${0.35 * u} L0 ${1.0 * u} V${2 * u}`);
        el('circle', { cx: -0.2 * u, cy: 0, r: 1.1 * u, class: 'part' }, g);
        // emitter arrow (NPN points out of the base, PNP into it)
        if (c.type === 'NPN') P(`M${-0.25 * u} ${0.75 * u} L0 ${1.0 * u} L${-0.35 * u} ${1.0 * u}`);
        else P(`M${-0.25 * u} ${-0.75 * u} L${-0.6 * u} ${-0.35 * u} L${-0.2 * u} ${-0.35 * u}`);
        break;
      }
      case 'NMOS':
        P(`M${-2 * u} 0 H${-0.8 * u} M${-0.8 * u} ${-0.7 * u} V${0.7 * u} M${-0.5 * u} ${-0.8 * u} V${-0.4 * u} M${-0.5 * u} ${-0.2 * u} V${0.2 * u} M${-0.5 * u} ${0.4 * u} V${0.8 * u} M${-0.5 * u} ${-0.6 * u} H0 V${-2 * u} M${-0.5 * u} ${0.6 * u} H0 V${2 * u} M${-0.5 * u} 0 H0 V${0.6 * u}`);
        P(`M${-0.45 * u} 0 l${0.25 * u} ${-0.15 * u} M${-0.45 * u} 0 l${0.25 * u} ${0.15 * u}`);
        break;
      case 'PMOS':
        P(`M${-2 * u} 0 H${-0.8 * u} M${-0.8 * u} ${-0.7 * u} V${0.7 * u} M${-0.5 * u} ${-0.8 * u} V${-0.4 * u} M${-0.5 * u} ${-0.2 * u} V${0.2 * u} M${-0.5 * u} ${0.4 * u} V${0.8 * u} M${-0.5 * u} ${0.6 * u} H0 V${2 * u} M${-0.5 * u} ${-0.6 * u} H0 V${-2 * u} M${-0.5 * u} 0 H0 V${-0.6 * u}`);
        P(`M${-0.2 * u} 0 l${-0.25 * u} ${-0.15 * u} M${-0.2 * u} 0 l${-0.25 * u} ${0.15 * u}`);
        break;
      case 'ZD':
        P(`M${-2 * u} 0 H${-0.5 * u} M${0.5 * u} 0 H${2 * u} M${0.3 * u} ${-0.8 * u} L${0.5 * u} ${-0.6 * u} V${0.6 * u} L${0.7 * u} ${0.8 * u}`);
        el('path', { d: `M${-0.5 * u} ${-0.6 * u} L${0.5 * u} 0 L${-0.5 * u} ${0.6 * u} Z`, class: 'part fill' }, g);
        break;
      case 'POT':
        P(`M${-2 * u} 0 H${-1.2 * u} l${0.2 * u} ${-0.4 * u} l${0.4 * u} ${0.8 * u} l${0.4 * u} ${-0.8 * u} l${0.4 * u} ${0.8 * u} l${0.4 * u} ${-0.8 * u} l${0.2 * u} ${0.4 * u} H${2 * u}`);
        { const wx = (Math.min(1, Math.max(0, parseFloat(c.props.pos) || 0)) - 0.5) * 2 * u;
          P(`M0 ${-2 * u} V${-1.3 * u} H${wx} V${-0.5 * u} M${wx - 0.2 * u} ${-0.8 * u} L${wx} ${-0.5 * u} L${wx + 0.2 * u} ${-0.8 * u}`); }
        break;
      case 'PUSH': {
        const pr = String(c.props.pressed) === 'true';
        P(`M${-2 * u} 0 H${-0.8 * u} M${0.8 * u} 0 H${2 * u}`);
        el('circle', { cx: -0.8 * u, cy: 0, r: 2.5, class: 'part fill' }, g); el('circle', { cx: 0.8 * u, cy: 0, r: 2.5, class: 'part fill' }, g);
        const by = pr ? -0.12 * u : -0.55 * u;
        P(`M${-1.0 * u} ${by} H${1.0 * u} M0 ${by} V${by - 0.5 * u} M${-0.35 * u} ${by - 0.5 * u} H${0.35 * u}`);
        break;
      }
      case 'SPDT': {
        const pb = c.props.pos === 'b';
        P(`M${-2 * u} 0 H${-0.8 * u} M${0.8 * u} ${-u} H${2 * u} M${0.8 * u} ${u} H${2 * u}`);
        for (const [cx, cy] of [[-0.8, 0], [0.8, -1], [0.8, 1]]) el('circle', { cx: cx * u, cy: cy * u, r: 2.5, class: 'part fill' }, g);
        P(`M${-0.8 * u} 0 L${0.75 * u} ${pb ? 0.85 * u : -0.85 * u}`);
        break;
      }
      case 'RELAY': {
        const on = !!c._live;
        P(`M${-3 * u} ${-2 * u} H${-1.5 * u} V${-u} M${-1.5 * u} ${u} V${2 * u} H${-3 * u}`);
        el('rect', { x: -2.1 * u, y: -u, width: 1.2 * u, height: 2 * u, class: 'part' }, g);
        P(`M${-2.1 * u} ${0.6 * u} L${-0.9 * u} ${-0.6 * u}`);
        P(`M${3 * u} ${-2 * u} H${1.2 * u} V${-1.2 * u} M${3 * u} 0 H${2.0 * u} M${3 * u} ${2 * u} H${1.2 * u} V${1.2 * u}`);
        P(on ? `M${1.2 * u} ${1.2 * u} L${1.35 * u} ${-1.15 * u}` : `M${1.2 * u} ${1.2 * u} L${2.0 * u} ${0.05 * u}`);
        el('path', { d: `M${-0.9 * u} 0 H${1.5 * u}`, class: 'part', style: 'stroke-dasharray:3 3;stroke-width:1.2' }, g);
        break;
      }
      case 'NE555': case 'LM386': {
        el('rect', { x: -2 * u, y: -4 * u, width: 4 * u, height: 8 * u, class: 'part' }, g);
        const names = PIN_NAMES_UI[c.type];
        SCH.PARTS[c.type].pins.forEach(([px, py], i) => {
          P(`M${px * u} ${py * u} H${Math.sign(px) * 2 * u}`);
          txt(g, Math.sign(px) * 1.8 * u, py * u + 4, names[i], 'pinlbl', px < 0 ? 'start' : 'end');
          txt(g, px * u * 0.83, py * u - 4, String(i + 1), 'pinnum', 'middle');
        });
        txt(g, 0, 4, c.type === 'NE555' ? '555' : '386', 'lbl', 'middle');
        break;
      }
      case 'REG78': case 'LM317': {
        el('rect', { x: -2 * u, y: -u, width: 4 * u, height: 2 * u, class: 'part' }, g);
        const names = PIN_NAMES_UI[c.type];
        SCH.PARTS[c.type].pins.forEach(([px, py], i) => {
          if (py) { P(`M${px * u} ${py * u} V${u}`); txt(g, 0, 0.75 * u, names[i], 'pinlbl'); }
          else { P(`M${px * u} ${py * u} H${Math.sign(px) * 2 * u}`); txt(g, Math.sign(px) * 1.85 * u, 4, names[i], 'pinlbl', px < 0 ? 'start' : 'end'); }
        });
        txt(g, 0, -0.25 * u, c.type === 'LM317' ? 'LM317' : '78' + String(c.props.vout).padStart(2, '0'), 'pinlbl');
        break;
      }
      case 'OPTO':
        el('rect', { x: -2 * u, y: -2 * u, width: 4 * u, height: 4 * u, class: 'part' }, g);
        P(`M${-3 * u} ${-u} H${-1.2 * u} V${-0.45 * u} M${-1.2 * u} ${0.45 * u} V${u} H${-3 * u} M${-1.6 * u} ${0.45 * u} H${-0.8 * u}`);
        el('path', { d: `M${-1.6 * u} ${-0.45 * u} H${-0.8 * u} L${-1.2 * u} ${0.45 * u} Z`, class: 'part fill' }, g);
        P(`M${-0.6 * u} ${-0.3 * u} l${0.5 * u} 0 m${-0.15 * u} ${-0.12 * u} l${0.15 * u} ${0.12 * u} l${-0.15 * u} ${0.12 * u} M${-0.6 * u} ${0.2 * u} l${0.5 * u} 0`);
        P(`M${0.5 * u} ${-0.8 * u} V${0.8 * u} M${0.5 * u} ${-0.35 * u} L${1.3 * u} ${-u} H${3 * u} M${0.5 * u} ${0.35 * u} L${1.3 * u} ${u} H${3 * u} M${1.0 * u} ${0.95 * u} L${1.3 * u} ${u} L${1.15 * u} ${0.72 * u}`);
        break;
      case 'OA5':
        P(`M${-1.2 * u} ${-1.6 * u} V${1.6 * u} L${1.4 * u} 0 Z M${-2 * u} ${-u} H${-1.2 * u} M${-2 * u} ${u} H${-1.2 * u} M${1.4 * u} 0 H${2 * u} M0 ${-2 * u} V${-0.86 * u} M0 ${2 * u} V${0.86 * u}`);
        txt(g, -0.85 * u, -0.6 * u, '−', 'lbl'); txt(g, -0.85 * u, 1.35 * u, '+', 'lbl');
        txt(g, 0.3 * u, -1.5 * u, 'V+', 'pinlbl', 'start'); txt(g, 0.3 * u, 1.8 * u, 'V−', 'pinlbl', 'start');
        break;
      case 'GND': P(`M0 0 V${0.6 * u} M${-0.7 * u} ${0.6 * u} H${0.7 * u} M${-0.45 * u} ${0.85 * u} H${0.45 * u} M${-0.2 * u} ${1.1 * u} H${0.2 * u}`); break;
      case 'PROBE':
        el('path', { d: `M0 0 L${0.35 * u} ${-0.6 * u} H${1.6 * u} V${-1.3 * u} H${0.35 * u} Z`, class: 'probe' }, g);
        break;
    }
  }

  const PIN_NAMES_UI = SCH.PIN_NAMES;
  /** Half extents of a part's body in grid units (for the hit box and the label). */
  const extent = c => { const pins = SCH.PARTS[c.type].pins; const ex = Math.max(2, ...pins.map(p => Math.abs(p[0]))), ey = Math.max(1.4, ...pins.map(p => Math.abs(p[1]) + (BOX.has(c.type) ? 1 : 0))); return [ex, c.type === 'NE555' || c.type === 'LM386' ? 4 : ey]; };
  const BOX = new Set(['NE555', 'LM386', 'REG78', 'LM317', 'OPTO', 'RELAY']);
  function valueLabel(c) {
    const p = c.props;
    switch (c.type) {
      case 'PMOS': return 'Vth ' + p.vth;
      case 'ZD': return p.bv + 'V zener';
      case 'POT': return `${p.value}Ω @ ${Math.round(100 * (parseFloat(p.pos) || 0))}%`;
      case 'PUSH': return String(p.pressed) === 'true' ? 'pressed' : 'push';
      case 'SPDT': return 'to ' + (p.pos === 'b' ? 'B' : 'A');
      case 'RELAY': return p.vcoil + 'V coil';
      case 'NE555': return p.variant || 'NE555';
      case 'REG78': return p.vout + 'V';
      case 'LM317': return '1.25V ref';
      case 'OPTO': return 'CTR ' + p.ctr;
      case 'LM386': return 'gain ' + p.gain;
      case 'OA5': return p.model;
      case 'R': return p.value + 'Ω';
      case 'C': return p.value + 'F' + (String(p.ic || '').trim() ? ` (${p.ic}V)` : '');
      case 'L': return p.value + 'H';
      case 'V': return p.wave === 'pulse' ? `pulse ${p.v1}→${p.v2}V` : p.wave === 'sine' ? `${p.va}V ${p.freq}Hz` : p.dc + 'V';
      case 'I': return p.dc + 'A';
      case 'LED': return p.color;
      case 'SW': return String(p.closed) !== 'false' ? 'closed' : 'open';
      case 'OA': return `${p.vneg}…${p.vpos}V`;
      case 'NPN': case 'PNP': return 'β ' + p.bf;
      case 'NMOS': return 'Vth ' + p.vth;
      default: return '';
    }
  }

  function bounds() {
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    const grow = (x, y) => { minX = Math.min(minX, x); maxX = Math.max(maxX, x); minY = Math.min(minY, y); maxY = Math.max(maxY, y); };
    for (const c of sch.comps) { grow(c.x - 3, c.y - 3); grow(c.x + 3, c.y + 3); }
    for (const w of sch.wires) { grow(w.x1, w.y1); grow(w.x2, w.y2); }
    if (!isFinite(minX)) { minX = 0; minY = 0; maxX = 20; maxY = 10; }
    minX -= 4; minY -= 3; maxX += 4; maxY += 3;
    if (zoomLevel.auto) zoomLevel.z = Math.max(0.9, Math.min(1.6, ((wrap.clientWidth || 900) - 4) / ((maxX - minX) * GRID)));
    // fill the panel's width at the current zoom, and keep a usable minimum height
    const avail = (wrap.clientWidth || 900) - 4;
    const unit = GRID * zoomLevel.z;
    const wantW = Math.ceil(avail / unit);
    if (maxX - minX < wantW) { const extra = wantW - (maxX - minX); minX -= Math.floor(extra / 2); maxX += Math.ceil(extra / 2); }
    // full screen: the grid also fills the panel's height
    const wantH = fs && fs.on ? Math.max(14, Math.floor(((wrap.clientHeight || 0) - 4) / unit)) : 14;
    if (maxY - minY < wantH) { const extra = wantH - (maxY - minY); minY -= Math.floor(extra / 2); maxY += Math.ceil(extra / 2); }
    return { minX, minY, maxX, maxY };
  }

  let preview = null; // wire preview segments
  function draw() {
    svg.replaceChildren();
    const b = bounds();
    const W = (b.maxX - b.minX) * GRID, H = (b.maxY - b.minY) * GRID;
    svg.setAttribute('viewBox', `${b.minX * GRID} ${b.minY * GRID} ${W} ${H}`);
    svg.setAttribute('width', Math.round(W * zoomLevel.z));
    svg.setAttribute('height', Math.round(H * zoomLevel.z));
    // grid dots
    const gd = el('g', {}, svg);
    for (let x = b.minX; x <= b.maxX; x++) for (let y = b.minY; y <= b.maxY; y++) el('circle', { cx: x * GRID, cy: y * GRID, r: 1, class: 'grid' }, gd);
    // wires
    let con = null;
    try { con = SCH.connectivity(sch); } catch (e) { /* ignore */ }
    sch.wires.forEach((w, i) => {
      const isSel = selected && selected.kind === 'wire' && selected.index === i;
      el('line', { x1: w.x1 * GRID, y1: w.y1 * GRID, x2: w.x2 * GRID, y2: w.y2 * GRID, class: 'wire' + (isSel ? ' sel' : '') }, svg);
      const hit = el('line', { x1: w.x1 * GRID, y1: w.y1 * GRID, x2: w.x2 * GRID, y2: w.y2 * GRID, class: 'whit' }, svg);
      hit.dataset.wire = i;
    });
    // junction dots where three or more connections meet
    const deg = new Map();
    const bump = (x, y, n = 1) => deg.set(`${x},${y}`, (deg.get(`${x},${y}`) || 0) + n);
    for (const w of sch.wires) { bump(w.x1, w.y1); bump(w.x2, w.y2); }
    for (const c of sch.comps) if (c.type !== 'PROBE') for (const [x, y] of SCH.pinPoints(c)) bump(x, y);
    for (const w of sch.wires) for (const [kk] of deg) {
      const [x, y] = kk.split(',').map(Number);
      const inside = (w.x1 === w.x2 && x === w.x1 && y > Math.min(w.y1, w.y2) && y < Math.max(w.y1, w.y2)) || (w.y1 === w.y2 && y === w.y1 && x > Math.min(w.x1, w.x2) && x < Math.max(w.x1, w.x2));
      if (inside) bump(x, y, 2);
    }
    for (const [kk, n] of deg) if (n >= 3) { const [x, y] = kk.split(',').map(Number); el('circle', { cx: x * GRID, cy: y * GRID, r: 4, class: 'dot' }, svg); }
    // components
    for (const c of sch.comps) {
      const isSel = selected && selected.kind === 'comp' && selected.id === c.id;
      const g = el('g', { transform: `translate(${c.x * GRID} ${c.y * GRID})`, class: isSel ? 'sel' : '' }, svg);
      const inner = el('g', { transform: `rotate(${(c.rot || 0) * 90})` }, g);
      symbol(inner, c);
      if (c.type === 'V') for (const [lx, ly, sign] of [[-1.3, -0.45, '+'], [1.3, -0.45, '−']]) { const [dx, dy] = SCH.rotate([lx, ly], c.rot || 0); txt(g, dx * GRID, dy * GRID + 4, sign, 'lbl'); }
      const [ex, ey] = extent(c);
      const hit = el('rect', { x: -ex * GRID, y: -ey * GRID, width: 2 * ex * GRID, height: 2 * ey * GRID, class: 'hit', transform: `rotate(${(c.rot || 0) * 90})` }, g);
      if (c.type === 'GND' || c.type === 'PROBE') { hit.setAttribute('x', -0.8 * GRID); hit.setAttribute('y', -1.4 * GRID); hit.setAttribute('width', 2.6 * GRID); hit.setAttribute('height', 2.8 * GRID); }
      hit.dataset.comp = c.id;
      // labels (unrotated)
      const vertical = (c.rot || 0) % 2 === 1;
      if (c.type === 'PROBE') txt(g, 1.0 * GRID, -0.8 * GRID, c.name, 'lbl', 'middle').setAttribute('style', 'fill:#fff;font-size:10px');
      else if (BOX.has(c.type)) {
        const [, ey2] = SCH.rotate(extent(c), c.rot || 0).map(Math.abs);
        txt(g, 0, -(ey2 + 0.35) * GRID, c.name, 'lbl');
        txt(g, 0, (ey2 + 0.8) * GRID, valueLabel(c), 'val');
      } else if (c.type !== 'GND') {
        const three = ['NPN', 'PNP', 'NMOS', 'PMOS', 'OA', 'OA5', 'POT', 'SPDT'].includes(c.type);
        const side = vertical || three;
        const lx = c.type === 'OA' ? -1.0 * GRID : three ? 1.2 * GRID : vertical ? 1.1 * GRID : 0, ly = c.type === 'OA' ? 2.3 * GRID : three ? -0.4 * GRID : vertical ? -0.1 * GRID : -1.0 * GRID;
        const anchor = side ? 'start' : 'middle';
        txt(g, lx, ly, c.name, 'lbl', anchor);
        txt(g, lx, ly + (side ? 13 : 2.3 * GRID), valueLabel(c), 'val', anchor);
      }
      for (const [x, y] of SCH.pinPoints(c)) if (c.type !== 'GND' && c.type !== 'PROBE') el('circle', { cx: (x - c.x) * GRID, cy: (y - c.y) * GRID, r: 2.5, class: 'pin' }, g);
    }
    // DC node voltages
    if (dcResult && con) {
      const shown = new Set();
      for (const c of sch.comps) for (const [x, y] of SCH.pinPoints(c)) {
        const n = con.nodeAt(x, y);
        if (n === null || n === 0 || shown.has(n) || c.type === 'GND') continue;
        shown.add(n);
        const v = Math.abs(dcResult.x[n - 1]) < 1e-6 ? 0 : dcResult.x[n - 1];
        txt(svg, x * GRID + 5, y * GRID + 14, F(v, 'V', 3), 'nv', 'start');
      }
    }
    if (preview) for (const s of preview) el('line', { x1: s.x1 * GRID, y1: s.y1 * GRID, x2: s.x2 * GRID, y2: s.y2 * GRID, class: 'wire preview' }, svg);
    if (bench) bench.overlay(svg, el, txt);
  }

  // ------------------------------------------------------------------ pointer interaction
  function gridPoint(evt) {
    const p = svg.createSVGPoint();
    p.x = evt.clientX; p.y = evt.clientY;
    const q = p.matrixTransform(svg.getScreenCTM().inverse());
    return { x: Math.round(q.x / GRID), y: Math.round(q.y / GRID), fx: q.x / GRID, fy: q.y / GRID };
  }
  const findComp = id => sch.comps.find(c => c.id === id);
  let drag = null;
  svg.addEventListener('pointerdown', e => {
    svg.focus({ preventScroll: true });
    const gp = gridPoint(e);
    const t = e.target;
    if (bench && bench.attaching()) { bench.pick(gp, t.dataset && t.dataset.comp ? findComp(t.dataset.comp) : null); e.preventDefault(); return; }
    if (mode === 'wire') {
      drag = { kind: 'wire', x0: gp.x, y0: gp.y };
      svg.setPointerCapture(e.pointerId);
      return;
    }
    if (mode.startsWith('place:')) {
      const type = mode.slice(6);
      pushUndo();
      const c = { id: 'c' + Date.now().toString(36) + Math.random().toString(36).slice(2, 5), type, name: SCH.nextName(sch, type), x: gp.x, y: gp.y, rot: ['V', 'I'].includes(type) ? 1 : 0, props: { ...SCH.PARTS[type].props } };
      sch.comps.push(c);
      selected = { kind: 'comp', id: c.id };
      if (!e.shiftKey) setMode('select');
      lastSnap = snapshot(); saveSoon(); refreshDC(); draw(); renderProps();
      return;
    }
    if (live && t.dataset && t.dataset.comp) {
      const c = findComp(t.dataset.comp);
      if (c && c.type === 'PUSH') { interact(c, 'pressed', 'true'); const up = () => { interact(c, 'pressed', 'false'); window.removeEventListener('pointerup', up); }; window.addEventListener('pointerup', up); return; }
      if (c && c.type === 'SW') { interact(c, 'closed', String(c.props.closed) === 'false' ? 'true' : 'false'); return; }
      if (c && c.type === 'SPDT') { interact(c, 'pos', c.props.pos === 'b' ? 'a' : 'b'); return; }
    }
    if (t.dataset && t.dataset.comp) {
      selected = { kind: 'comp', id: t.dataset.comp };
      const c = findComp(t.dataset.comp);
      drag = { kind: 'move', id: c.id, sx: gp.fx, sy: gp.fy, ox: c.x, oy: c.y, moved: false, before: snapshot() };
      svg.setPointerCapture(e.pointerId);
    } else if (t.dataset && t.dataset.wire !== undefined) {
      selected = { kind: 'wire', index: +t.dataset.wire };
    } else {
      selected = null;
    }
    draw(); renderProps();
  });
  svg.addEventListener('pointermove', e => {
    if (!drag) return;
    const gp = gridPoint(e);
    if (drag.kind === 'wire') {
      preview = route(drag.x0, drag.y0, gp.x, gp.y);
      draw();
    } else if (drag.kind === 'move') {
      const c = findComp(drag.id);
      const nx = drag.ox + Math.round(gp.fx - drag.sx), ny = drag.oy + Math.round(gp.fy - drag.sy);
      if (nx !== c.x || ny !== c.y) { c.x = nx; c.y = ny; drag.moved = true; draw(); }
    }
  });
  svg.addEventListener('pointerup', e => {
    if (!drag) return;
    const gp = gridPoint(e);
    if (drag.kind === 'wire') {
      const segs = route(drag.x0, drag.y0, gp.x, gp.y);
      preview = null;
      if (segs.length) { pushUndo(); sch.wires.push(...segs); lastSnap = snapshot(); saveSoon(); refreshDC(); }
      draw();
    } else if (drag.kind === 'move' && drag.moved) {
      undo.push(drag.before); redo.length = 0; lastSnap = snapshot(); saveSoon(); refreshDC(); draw();
    }
    drag = null;
  });
  svg.addEventListener('dblclick', e => {
    const t = e.target;
    if (t.dataset && t.dataset.comp) {
      const c = findComp(t.dataset.comp);
      if (live && ['SW', 'SPDT', 'PUSH'].includes(c.type)) return;
      if (c.type === 'SW') { pushUndo(); interact(c, 'closed', String(c.props.closed) === 'false' ? 'true' : 'false'); renderProps(); }
      else if (c.type === 'SPDT') { pushUndo(); interact(c, 'pos', c.props.pos === 'b' ? 'a' : 'b'); renderProps(); }
      else if (c.type === 'PUSH') { pushUndo(); interact(c, 'pressed', String(c.props.pressed) === 'true' ? 'false' : 'true'); renderProps(); }
    }
  });
  function route(x0, y0, x1, y1) {
    const segs = [];
    if (x0 !== x1) segs.push({ x1: x0, y1: y0, x2: x1, y2: y0 });
    if (y0 !== y1) segs.push({ x1: x1, y1: y0, x2: x1, y2: y1 });
    return segs;
  }
  svg.addEventListener('keydown', e => {
    const mod = e.metaKey || e.ctrlKey;
    if (mod && e.key.toLowerCase() === 'z') { e.preventDefault(); e.shiftKey ? doRedo() : doUndo(); return; }
    if (e.key === 'Escape') { setMode('select'); preview = null; drag = null; draw(); return; }
    if (e.key === 'w' || e.key === 'W') { setMode('wire'); return; }
    if (!selected) return;
    if (e.key === 'r' || e.key === 'R') {
      if (selected.kind === 'comp') { pushUndo(); const c = findComp(selected.id); c.rot = ((c.rot || 0) + 1) % 4; lastSnap = snapshot(); saveSoon(); refreshDC(); draw(); }
      e.preventDefault();
    } else if (e.key === 'Delete' || e.key === 'Backspace') {
      pushUndo(); removeSelected(); e.preventDefault();
    }
  });
  function removeSelected() {
    if (!selected) return;
    if (selected.kind === 'comp') sch.comps = sch.comps.filter(c => c.id !== selected.id);
    else sch.wires.splice(selected.index, 1);
    selected = null; lastSnap = snapshot(); saveSoon(); refreshDC(); draw(); renderProps();
  }
  function doUndo() { if (!undo.length) return; redo.push(snapshot()); sch = JSON.parse(undo.pop()); selected = null; lastSnap = snapshot(); saveSoon(); refreshDC(); draw(); renderProps(); }
  function doRedo() { if (!redo.length) return; undo.push(snapshot()); sch = JSON.parse(redo.pop()); selected = null; lastSnap = snapshot(); saveSoon(); refreshDC(); draw(); renderProps(); }

  // ------------------------------------------------------------------ properties panel
  const PROP_UI = {
    R: [['value', 'Resistance (Ω)']], C: [['value', 'Capacitance (F)'], ['ic', 'Initial voltage (blank = from circuit)']], L: [['value', 'Inductance (H)']],
    I: [['dc', 'Current (A), flows in the arrow direction']], D: [['is', 'Saturation current Is (A)'], ['nf', 'Emission coefficient n']],
    OA: [['vpos', 'Positive rail (V)'], ['vneg', 'Negative rail (V)'], ['gain', 'Open-loop gain'], ['gbw', 'Gain-bandwidth (Hz, AC sweep only)']],
    NPN: [['bf', 'Current gain β'], ['is', 'Is (A)']], PNP: [['bf', 'Current gain β'], ['is', 'Is (A)']],
    NMOS: [['vth', 'Threshold Vth (V)'], ['kp', 'Kp (A/V²)'], ['lambda', 'λ (1/V)']],
    PMOS: [['vth', 'Threshold |Vth| (V)'], ['kp', 'Kp (A/V²)'], ['lambda', 'λ (1/V)']],
    ZD: [['bv', 'Zener voltage (V at 1 mA)'], ['is', 'Forward Is (A)'], ['nf', 'Emission coefficient n']],
    RELAY: [['vcoil', 'Rated coil voltage (V)'], ['rcoil', 'Coil resistance (Ω)'], ['lcoil', 'Coil inductance (H, blank = none)']],
    REG78: [['vout', 'Output voltage (V)']], LM386: [['gain', 'Voltage gain (20–200)']], OPTO: [['ctr', 'Current transfer ratio (1 = 100 %)']],
  };
  /** Change an interactive part: the schematic prop, and the live simulation if one is running. */
  function interact(c, key2, val) {
    // pots with the same gang name turn together (a dual-gang pot drawn as two)
    const gang = c.type === 'POT' && String(c.props.gang || '').trim();
    const all = gang ? sch.comps.filter(o => o.type === 'POT' && String(o.props.gang || '').trim() === gang) : [c];
    if (!all.includes(c)) all.push(c);
    const stOf = cc => (cc.type === 'POT' ? { pos: parseFloat(val) || 0 } : cc.type === 'SPDT' ? { pos: val } : cc.type === 'PUSH' ? { pressed: val === 'true' } : { closed: val !== 'false' });
    for (const cc of all) {
      cc.props[key2] = val;
      if (live) live.S.setPart(cc.name, stOf(cc));
      if (bench) bench.onPart(cc, stOf(cc));
    }
    if (live) { saveSoon(); draw(); } else { lastSnap = snapshot(); saveSoon(); refreshDC(); draw(); }
  }
  function renderProps() {
    if (!selected) { props.replaceChildren(h('p', { class: 'cs-help' }, 'Select a part to edit its values. Values accept engineering notation: 4k7, 100n, 2.2µ, 1meg.')); return; }
    if (selected.kind === 'wire') { props.replaceChildren(h('div', { class: 't-row' }, h('strong', {}, 'Wire'), h('button', { class: 't-btn small danger', type: 'button', onclick: () => { pushUndo(); removeSelected(); } }, 'Delete wire'))); return; }
    const c = findComp(selected.id);
    if (!c) { props.replaceChildren(); return; }
    const change = k.debounce(() => { undo.push(lastSnap); redo.length = 0; lastSnap = snapshot(); saveSoon(); refreshDC(); draw(); }, 350);
    const fieldFor = (key2, label) => {
      const i = h('input', { class: 't-input t-mono full', value: c.props[key2] ?? '', spellcheck: false, autocomplete: 'off' });
      i.addEventListener('input', () => { c.props[key2] = i.value; change(); });
      return k.field(label, i);
    };
    const nameIn = h('input', { class: 't-input full', value: c.name, spellcheck: false });
    nameIn.addEventListener('input', () => { const v = nameIn.value.trim(); if (v && !sch.comps.some(o => o !== c && o.name === v && c.type !== 'GND')) { c.name = v; change(); } });
    const fields = [k.field(c.type === 'PROBE' ? 'Probe name (trace label)' : 'Name', nameIn)];
    if (c.type === 'V') {
      const sel = h('select', { class: 't-select' }, [['dc', 'DC'], ['pulse', 'Pulse'], ['sine', 'Sine']].map(([v, t]) => h('option', { value: v, selected: c.props.wave === v }, t)));
      sel.addEventListener('change', () => { c.props.wave = sel.value; change(); renderProps(); });
      fields.push(k.field('Waveform', sel));
      const sets = { dc: [['dc', 'Voltage (V)']], pulse: [['v1', 'Initial V1'], ['v2', 'Pulsed V2'], ['td', 'Delay (s)'], ['tr', 'Rise (s)'], ['tf', 'Fall (s)'], ['pw', 'Width (s)'], ['per', 'Period (s)']], sine: [['vo', 'Offset (V)'], ['va', 'Amplitude (V)'], ['freq', 'Frequency (Hz)'], ['phase', 'Phase (°)']] };
      for (const [kk, l] of sets[c.props.wave || 'dc']) fields.push(fieldFor(kk, l));
      fields.push(fieldFor('ac', 'AC sweep magnitude (V)'));
    } else if (c.type === 'LED') {
      const sel = h('select', { class: 't-select' }, Object.keys(SCH.LED_VF).map(v => h('option', { value: v, selected: c.props.color === v }, `${v} (≈${SCH.LED_VF[v]} V at 10 mA)`)));
      sel.addEventListener('change', () => { c.props.color = sel.value; change(); });
      fields.push(k.field('Colour', sel));
    } else if (c.type === 'SW') {
      fields.push(k.field('State', h('button', { class: 't-btn', type: 'button', onclick: () => { interact(c, 'closed', String(c.props.closed) === 'false' ? 'true' : 'false'); renderProps(); } }, String(c.props.closed) !== 'false' ? 'Closed — click to open' : 'Open — click to close')));
    } else if (c.type === 'SPDT') {
      fields.push(k.field('Position', h('button', { class: 't-btn', type: 'button', onclick: () => { interact(c, 'pos', c.props.pos === 'b' ? 'a' : 'b'); renderProps(); } }, c.props.pos === 'b' ? 'Common → B — click for A' : 'Common → A — click for B')));
    } else if (c.type === 'PUSH') {
      const b = h('button', { class: 't-btn', type: 'button' }, 'Hold to press');
      b.addEventListener('pointerdown', () => { interact(c, 'pressed', 'true'); b.textContent = 'Pressed'; });
      for (const ev of ['pointerup', 'pointerleave', 'pointercancel']) b.addEventListener(ev, () => { if (String(c.props.pressed) === 'true') { interact(c, 'pressed', 'false'); b.textContent = 'Hold to press'; } });
      fields.push(k.field('Button (momentary)', b));
    } else if (c.type === 'POT') {
      fields.push(fieldFor('value', 'Track resistance (Ω)'));
      const out = h('span', { class: 't-mono' }, Math.round(100 * (parseFloat(c.props.pos) || 0)) + ' %');
      const r = h('input', { type: 'range', min: 0, max: 1, step: 0.01, value: c.props.pos, style: { width: '100%' }, 'aria-label': 'Wiper position' });
      r.addEventListener('input', () => { out.textContent = Math.round(100 * r.value) + ' %'; interact(c, 'pos', String(r.value)); });
      fields.push(k.field('Wiper (pin 1 → pin 3)', h('div', {}, r, out)));
      fields.push(fieldFor('gang', 'Gang (pots with the same gang name turn together)'));
    } else if (c.type === 'NE555' || c.type === 'OA5') {
      const opts = c.type === 'NE555' ? Object.keys(SCH.T555_VARIANTS).map(v => [v, v === 'NE555' ? 'NE555 (bipolar)' : 'TLC555 (CMOS)']) : Object.entries(SIM.OPAMPS).map(([v, m]) => [v, m.label]);
      const key2 = c.type === 'NE555' ? 'variant' : 'model';
      const sel = h('select', { class: 't-select' }, opts.map(([v, t]) => h('option', { value: v, selected: c.props[key2] === v }, t)));
      sel.addEventListener('change', () => { c.props[key2] = sel.value; change(); });
      fields.push(k.field(c.type === 'NE555' ? 'Variant' : 'Model', sel));
    } else for (const [kk, l] of PROP_UI[c.type] || []) fields.push(fieldFor(kk, l));
    props.replaceChildren(h('div', { class: 't-row' }, h('strong', {}, SCH.PARTS[c.type].label), h('span', { class: 't-spacer' }),
      c.type !== 'GND' ? h('button', { class: 't-btn small', type: 'button', onclick: () => { pushUndo(); c.rot = ((c.rot || 0) + 1) % 4; lastSnap = snapshot(); saveSoon(); refreshDC(); draw(); } }, 'Rotate (R)') : '',
      h('button', { class: 't-btn small danger', type: 'button', onclick: () => { pushUndo(); removeSelected(); } }, 'Delete')),
    h('div', { class: 'cs-props' }, fields));
  }

  // ------------------------------------------------------------------ DC operating point (live)
  const dcOut = h('div');
  let dcNet = null;
  function refreshDC() {
    try {
      const net = buildNet();
      if (!net.elements.length) { dcResult = null; status.textContent = ''; dcOut.replaceChildren(h('p', { class: 'cs-help' }, 'Place some parts to see the operating point.')); return; }
      dcResult = SIM.dcOp(net);
      dcNet = net;
      if (bench) bench.onDC(net, dcResult.x);
      const cur = SIM.currents(net, dcResult.x, { mode: 'dc', t: 0 });
      status.textContent = net.warnings.length ? '⚠ ' + net.warnings.slice(0, 3).join(' ') : '';
      const rows = [];
      for (const [name, node] of Object.entries(net.probes)) rows.push([`V(${name})`, F(dcResult.x[node - 1] ?? 0, 'V', 5)]);
      const elRows = net.elements.filter(e => e.type !== 'I').map(e => {
        const z = v => (Math.abs(v) < 1e-9 ? 0 : v);
        const i = z(cur[e.name] ?? 0);
        const va = e.n[0] > 0 ? dcResult.x[e.n[0] - 1] : 0, vb = e.n[1] > 0 ? dcResult.x[e.n[1] - 1] : 0;
        const p = e.type === 'R' || e.type === 'D' || e.type === 'SW' ? (va - vb) * i : e.type === 'V' ? -(va - vb) * i : null;
        return h('tr', {}, h('td', {}, e.name), h('td', { class: 't-mono' }, F(z(va - vb), 'V', 4)), h('td', { class: 't-mono' }, F(i, 'A', 4)), h('td', { class: 't-mono' }, p === null ? '—' : F(z(p), 'W', 3)));
      });
      dcOut.replaceChildren(
        rows.length ? h('dl', { class: 't-kv' }, rows.flatMap(([a, b]) => [h('dt', {}, a), h('dd', {}, b), h('span')])) : '',
        h('div', { class: 't-table-wrap', style: { marginTop: '.6rem' } }, h('table', { class: 't-table' }, h('thead', {}, h('tr', {}, ['Part', 'Voltage across', 'Current (pin 1 → pin 2)', 'Power'].map(t => h('th', {}, t)))), h('tbody', {}, elRows))),
        h('p', { class: 'cs-help' }, `Operating point solved${dcResult.method ? ' with ' + dcResult.method : ''} — node voltages are shown on the schematic. Capacitors are open and inductors shorted (unless a capacitor has an initial voltage). Voltage-source currents use the SPICE sign: negative when the source delivers power.`));
    } catch (e) {
      dcResult = null; dcNet = null;
      if (bench) bench.onDC(null, null, e.message);
      status.textContent = e.message;
      dcOut.replaceChildren(h('p', { class: 't-err' }, e.message));
    }
  }

  // ------------------------------------------------------------------ analyses
  const inp = (key2, label, w = '8rem') => {
    const i = h('input', { class: 't-input t-mono', value: an[key2] ?? '', style: { width: w }, spellcheck: false });
    i.addEventListener('input', () => { an[key2] = i.value; saveSoon(); });
    i._key = key2;
    return { box: k.field(label, i), input: i };
  };
  const tIn = { tstop: inp('tstop', 'Stop time'), points: inp('points', 'Points (step = stop ÷ points)') };
  const methodSeg = k.seg([['trap', 'Trapezoidal'], ['be', 'Backward Euler']], an.method || 'trap', v => { an.method = v; saveSoon(); });
  const aIn = { fstart: inp('fstart', 'Start frequency'), fstop: inp('fstop', 'Stop frequency'), ppd: inp('ppd', 'Points per decade', '6rem') };
  const acInSel = h('select', { class: 't-select' }), acOutSel = h('select', { class: 't-select' });
  acInSel.addEventListener('change', () => { an.acin = acInSel.value; saveSoon(); });
  acOutSel.addEventListener('change', () => { an.acout = acOutSel.value; saveSoon(); });
  function syncAnalysisInputs() {
    for (const o of [...Object.values(tIn), ...Object.values(aIn)]) o.input.value = an[o.input._key] ?? '';
    methodSeg.set(an.method || 'trap');
  }
  const traceBox = h('div', { class: 'cs-checks' });
  const tranOut = h('div'), acOut = h('div');
  function fillSelectors() {
    let net = null;
    try { net = SCH.netlist(sch); } catch (e) { /* shown elsewhere */ }
    const srcs = net ? net.elements.filter(e => e.type === 'V' || e.type === 'I').map(e => e.name) : [];
    const probes = net ? Object.keys(net.probes) : [];
    acInSel.replaceChildren(...srcs.map(s => h('option', { value: s, selected: s === an.acin }, s)));
    if (!srcs.includes(an.acin)) an.acin = srcs[0] || '';
    acOutSel.replaceChildren(...probes.map(s => h('option', { value: s, selected: s === an.acout }, s)));
    if (!probes.includes(an.acout)) an.acout = probes[probes.length - 1] || '';
    // trace checkboxes
    const items = [...probes.map(p => ({ id: 'v:' + p, label: `V(${p})` })), ...(net ? net.elements.filter(e => ['R', 'C', 'L', 'V', 'D', 'Q', 'M', 'SW', 'REG', 'OPT', 'RLY', 'OAS'].includes(e.type)).map(e => ({ id: 'i:' + e.name, label: `I(${e.name})` })) : [])];
    const chosen = new Set([...(an.probes || []).map(p => 'v:' + p), ...(an.currents || []).map(c => 'i:' + c)]);
    if (!chosen.size) probes.forEach(p => chosen.add('v:' + p));
    traceBox.replaceChildren(...items.map(it => h('label', { class: 't-check' }, h('input', { type: 'checkbox', checked: chosen.has(it.id), onchange: e => {
      const [kind, name] = [it.id.slice(0, 1), it.id.slice(2)];
      const list = kind === 'v' ? (an.probes ||= []) : (an.currents ||= []);
      if (e.target.checked) { if (!list.includes(name)) list.push(name); } else list.splice(list.indexOf(name), 1);
      saveSoon(); if (lastTran) plotTran();
    } }), it.label)));
    if (!(an.probes || []).length && !(an.currents || []).length) an.probes = probes.slice();
  }
  let lastTran = null, lastNet = null, lastAC = null;
  let spiceTran = null, spiceAC = null; // {key, res} from ngspice for the current circuit and settings
  const tranSettings = () => { const tstop = EN.parse(an.tstop), pts = Math.max(10, Math.min(100000, Math.round(EN.parse(an.points) || 500))); return { tstop, dt: tstop / pts }; };
  const tranKey = () => { try { const { tstop, dt } = tranSettings(); return SCH.spice(sch, { tstop, dt, analyses: ['tran'] }); } catch { return null; } };
  const acSettings = () => ({ fstart: EN.parse(an.fstart), fstop: EN.parse(an.fstop), ppd: Math.max(2, Math.min(200, Math.round(EN.parse(an.ppd) || 20))) });
  const acKey = () => { try { return SCH.spice(sch, { ...acSettings(), analyses: ['ac'], acInput: an.acin }); } catch { return null; } };
  function runTran() {
    if (live) stopLive();
    tranOut.replaceChildren(h('p', { class: 'cs-help' }, 'Simulating…'));
    setTimeout(() => {
      try {
        const net = SCH.netlist(sch);
        const { tstop, dt } = tranSettings();
        if (!(tstop > 0)) throw new Error('Enter a stop time such as 5m.');
        const t0 = performance.now();
        lastTran = SIM.transient(net, { tstop, dt, method: an.method || 'trap' });
        lastTran.ms = performance.now() - t0;
        lastNet = net;
        plotTran();
      } catch (e) { lastTran = null; tranOut.replaceChildren(h('p', { class: 't-err' }, e.message)); }
    }, 10);
  }
  async function compareTran() {
    const key = tranKey();
    if (!key) { k.toast('Fix the circuit first', 'err'); return; }
    if (!lastTran) runTran();
    const r = await runSpice(key, tranStatus);
    if (!r.ok) { tranStatus.textContent = 'ngspice: ' + r.message; return; }
    spiceTran = { key, res: r.res, ms: r.ms };
    tranStatus.textContent = '';
    if (lastTran) plotTran();
  }
  function plotTran() {
    const net = lastNet, r = lastTran;
    const series = [];
    let ci = 0;
    const sp = spiceTran && spiceTran.key === tranKey() && spiceTran.res.kind === 'real' ? spiceTran.res : null;
    const spVar = name => sp && sp.vars.find(v => v.name.toLowerCase() === name.toLowerCase());
    const compare = [];
    for (const p of an.probes || []) if (net.probes[p] !== undefined) {
      const n = net.probes[p], color = COLORS[ci++ % COLORS.length];
      const pts = r.t.map((t, i) => [t, n > 0 ? r.v[i][n - 1] : 0]);
      series.push({ label: `V(${p})`, unit: 'V', pts, color });
      const sv = n > 0 && spVar(`v(${n})`);
      if (sv) { series.push({ label: `V(${p}) ngspice`, unit: 'V', pts: sp.x.values.map((t, i) => [t, sv.values[i]]), color, dash: true }); compare.push([`V(${p})`, 'V', SPX.maxDiff(r.t, pts.map(q => q[1]), sp.x.values, sv.values)]); }
    }
    const curSeries = [];
    for (const c of an.currents || []) if (r.i[c]) {
      const color = COLORS[ci++ % COLORS.length];
      curSeries.push({ label: `I(${c})`, unit: 'A', pts: r.t.map((t, i) => [t, r.i[c][i]]), color });
      const el = net.elements.find(e => e.name === c);
      const sv = el && el.type === 'V' && spVar(`i(${SCH.spiceName(el)})`);
      if (sv) { curSeries.push({ label: `I(${c}) ngspice`, unit: 'A', pts: sp.x.values.map((t, i) => [t, sv.values[i]]), color, dash: true }); compare.push([`I(${c})`, 'A', SPX.maxDiff(r.t, r.i[c], sp.x.values, sv.values)]); }
    }
    const parts = [];
    if (series.length) parts.push(h('h3', {}, 'Voltages'), plotEl(series, { xunit: 's', yunit: 'V' }));
    if (curSeries.length) parts.push(h('h3', { style: { marginTop: '1rem' } }, 'Currents'), plotEl(curSeries, { xunit: 's', yunit: 'A' }));
    if (!parts.length) parts.push(h('p', { class: 'cs-help' }, 'Tick at least one probe or current to plot. Add voltage probes from the parts palette.'));
    const stats = series.concat(curSeries).filter(s => !s.dash).map(s => {
      const ys = s.pts.map(p => p[1]);
      const mn = Math.min(...ys), mx = Math.max(...ys);
      return h('tr', {}, h('td', {}, s.label), h('td', { class: 't-mono' }, F(mn, s.unit)), h('td', { class: 't-mono' }, F(mx, s.unit)), h('td', { class: 't-mono' }, F(mx - mn, s.unit)), h('td', { class: 't-mono' }, F(ys[ys.length - 1], s.unit)));
    });
    tranOut.replaceChildren(...parts,
      stats.length ? h('div', { class: 't-table-wrap', style: { marginTop: '.6rem' } }, h('table', { class: 't-table' }, h('thead', {}, h('tr', {}, ['Trace', 'Min', 'Max', 'Peak-to-peak', 'Final'].map(t => h('th', {}, t)))), h('tbody', {}, stats))) : '',
      compare.length ? compareTable(compare, `ngspice: ${sp.x.values.length} time points in ${spiceTran.ms} ms. Dashed lines are ngspice; solid lines are this page's solver.`) : '',
      h('div', { class: 't-row', style: { marginTop: '.5rem' } }, h('span', { class: 'cs-help' }, `${r.t.length} time points, ${r.steps} steps, ${r.ms.toFixed(0)} ms.`), h('span', { class: 't-spacer' }),
        h('button', { class: 't-btn small', type: 'button', onclick: () => exportCsv(series.concat(curSeries).filter(s => !s.dash)) }, 'Download CSV')));
  }
  // ------------------------------------------------------------------ live mode: run continuously, click switches
  const LIVE_SPEEDS = [['auto', 'One window per 4 s'], ['1', 'Real time'], ['0.1', '1/10 speed'], ['0.01', '1/100 speed']];
  let liveSpeed = st.get('liveSpeed', 'auto');
  const liveBtn = h('button', { class: 't-btn', type: 'button', style: { alignSelf: 'flex-end' }, title: 'Run the circuit continuously: click switches and push buttons on the schematic, drag a potentiometer’s slider', onclick: () => (live ? stopLive() : startLive()) }, '▶ Live');
  const liveSpeedSel = h('select', { class: 't-select', 'aria-label': 'Live speed' }, LIVE_SPEEDS.map(([v, t]) => h('option', { value: v, selected: v === liveSpeed }, t)));
  liveSpeedSel.addEventListener('change', () => { liveSpeed = liveSpeedSel.value; st.set('liveSpeed', liveSpeed); if (live) live.speed = speedOf(live.win); });
  const speedOf = win => (liveSpeed === 'auto' ? win / 4 : +liveSpeed);
  function startLive(opts = {}) {
    stopLive();
    try {
      const net = buildNet();
      const fromBench = !!opts.bench && !!bench;
      let { tstop, dt } = tranSettings();
      if (fromBench) { dt = bench.liveDt(); if (!(tstop > 0)) tstop = dt * 1000; }
      if (!(tstop > 0)) throw new Error('Enter a stop time such as 5m — it sets the live window.');
      const S = SIM.stepper(net, { dt, method: an.method || 'trap' });
      const probes = (an.probes || []).filter(p2 => net.probes[p2] !== undefined);
      live = { S, net, probes, win: tstop, buf: { t: [], v: probes.map(() => []) }, raf: 0, last: performance.now(), lastDraw: 0, lastRec: -Infinity, origin: fromBench ? 'bench' : 'tran', dt };
      live.speed = fromBench ? bench.liveSpeed() : speedOf(tstop);
      liveBtn.textContent = '■ Stop live';
      liveBtn.classList.add('primary');
      if (bench) bench.onLiveStart(live);
      const frame = now => {
        if (!live) return;
        const L2 = live, real = Math.min(0.1, (now - L2.last) / 1000);
        L2.last = now;
        // advance towards the target in small pieces, giving up for this frame after ~14 ms of computing
        const target = L2.S.t + L2.speed * real, t0 = performance.now(), chunk = Math.max(L2.dt * 50, L2.speed * 0.004);
        try {
          while (L2.S.t < target * (1 - 1e-12) && performance.now() - t0 < 14) {
            L2.S.advance(Math.min(target, L2.S.t + chunk), (t, x) => {
              if (bench) bench.onSample(t, x, L2.net);
              if (t - L2.lastRec < L2.win / 1500) return;
              L2.lastRec = t;
              L2.buf.t.push(t); L2.probes.forEach((p2, i) => L2.buf.v[i].push(x[L2.net.probes[p2] - 1] ?? 0));
            });
          }
        } catch (e) { stopLive(); tranOut.replaceChildren(h('p', { class: 't-err' }, e.message)); if (bench) bench.onLiveError(e.message); return; }
        L2.rate = 0.9 * (L2.rate ?? 0) + 0.1 * ((L2.S.t - (L2.prevT ?? L2.S.t)) / Math.max(1e-3, real));
        L2.prevT = L2.S.t;
        const cut = L2.buf.t.findIndex(t => t >= L2.S.t - L2.win);
        if (cut > 0) { L2.buf.t.splice(0, cut); L2.buf.v.forEach(a => a.splice(0, cut)); }
        if (bench) bench.onFrame(L2, now);
        if (now - L2.lastDraw > 120) { L2.lastDraw = now; drawLive(); }
        L2.raf = requestAnimationFrame(frame);
      };
      live.raf = requestAnimationFrame(frame);
    } catch (e) { live = null; tranOut.replaceChildren(h('p', { class: 't-err' }, e.message)); if (bench) bench.onLiveError(e.message); }
  }
  function stopLive() {
    if (!live) return;
    cancelAnimationFrame(live.raf);
    live = null;
    for (const c of sch.comps) { delete c._glow; delete c._live; }
    liveBtn.textContent = '▶ Live';
    liveBtn.classList.remove('primary');
    if (bench) bench.onLiveStop();
    refreshDC(); draw();
  }
  function drawLive() {
    const L2 = live;
    const cur = SIM.currents(L2.net, L2.S.x, { mode: 'tran', t: L2.S.t });
    for (const c of sch.comps) {
      if (c.type === 'LED') c._glow = Math.max(0, Math.min(1, (cur[c.name] || 0) / 0.015));
      if (c.type === 'RELAY') { const e2 = L2.net.elements.find(e => e.type === 'RLY' && e.part === c.name); c._live = e2 ? e2._q : 0; }
    }
    dcResult = { x: Array.from(L2.S.x) };
    draw();
    const series = L2.probes.map((p2, i) => ({ label: `V(${p2})`, unit: 'V', pts: L2.buf.t.map((t, j) => [t, L2.buf.v[i][j]]), color: COLORS[i % COLORS.length] }));
    tranOut.replaceChildren(h('p', { class: 'cs-help' }, `Live: t = ${F(L2.S.t, 's')}. Click switches and push buttons on the schematic (or use the part panel); drag a potentiometer’s slider. Editing the circuit stops the run.`),
      series.length && series[0].pts.length > 1 ? plotEl(series, { xunit: 's', yunit: 'V' }) : h('p', { class: 'cs-help' }, 'Tick a probe to see its trace.'));
  }
  function compareTable(rows, note) {
    return h('div', { style: { marginTop: '.8rem' } }, h('h3', {}, 'Built-in solver vs ngspice'),
      h('div', { class: 't-table-wrap' }, h('table', { class: 't-table' }, h('thead', {}, h('tr', {}, ['Trace', 'Largest difference', 'Of the trace’s range'].map(t => h('th', {}, t)))),
        h('tbody', {}, rows.map(([label, unit, d]) => h('tr', {}, h('td', {}, label), h('td', { class: 't-mono' }, unit === 'dB' ? d.max.toFixed(3) + ' dB' : unit === '°' ? d.max.toFixed(2) + '°' : F(d.max, unit, 3)),
          h('td', { class: 't-mono' }, d.range > 0 ? (100 * d.max / d.range).toFixed(2) + ' %' : '—')))))),
      h('p', { class: 'cs-help' }, note + ' Differences come from the device models (ngspice adds junction capacitance and resistance limits only if the model card has them), time-step control near edges, and the op-amp, which ngspice sees as a behavioural tanh source.'));
  }
  function exportCsv(series) {
    if (!series.length) return;
    const lines = ['time_s,' + series.map(s => s.label).join(',')];
    series[0].pts.forEach((p, i) => lines.push([p[0], ...series.map(s => s.pts[i][1])].join(',')));
    k.download('transient.csv', lines.join('\n'), 'text/csv');
  }
  function runAC() {
    acOut.replaceChildren(h('p', { class: 'cs-help' }, 'Sweeping…'));
    setTimeout(() => {
      try {
        const net = SCH.netlist(sch);
        if (!an.acin) throw new Error('Add a voltage or current source to drive the sweep.');
        if (!an.acout) throw new Error('Add a voltage probe at the output node.');
        const r = SIM.acSweep(net, { ...acSettings(), input: an.acin });
        const n = net.probes[an.acout];
        const mag = r.x.map(x => n > 0 ? Math.hypot(x.re[n - 1], x.im[n - 1]) : 0);
        const ph = unwrap(r.x.map(x => n > 0 ? Math.atan2(x.im[n - 1], x.re[n - 1]) * 180 / Math.PI : 0));
        lastAC = { f: r.f, db: mag.map(m => 20 * Math.log10(Math.max(1e-30, m))), ph, node: n, out: an.acout, inp: an.acin };
        plotAC();
      } catch (e) { lastAC = null; acOut.replaceChildren(h('p', { class: 't-err' }, e.message)); }
    }, 10);
  }
  function unwrap(ph) { for (let i = 1; i < ph.length; i++) { while (ph[i] - ph[i - 1] > 180) ph[i] -= 360; while (ph[i] - ph[i - 1] < -180) ph[i] += 360; } return ph; }
  async function compareAC() {
    const key = acKey();
    if (!key) { k.toast('Fix the circuit first', 'err'); return; }
    if (!lastAC) runAC();
    const r = await runSpice(key, acStatus);
    if (!r.ok) { acStatus.textContent = 'ngspice: ' + r.message; return; }
    spiceAC = { key, res: r.res, ms: r.ms };
    acStatus.textContent = '';
    if (lastAC) plotAC();
  }
  function plotAC() {
    const { f, db, ph } = lastAC;
    const peak = Math.max(...db);
    let f3 = null;
    for (let i = 1; i < db.length; i++) if (db[i - 1] >= peak - 3 && db[i] < peak - 3) { f3 = f[i - 1] + (f[i] - f[i - 1]) * (db[i - 1] - (peak - 3)) / (db[i - 1] - db[i]); break; }
    const magS = [{ label: 'dB', pts: f.map((x, i) => [x, db[i]]), color: COLORS[0], unit: 'dB' }];
    const phS = [{ label: 'phase', pts: f.map((x, i) => [x, ph[i]]), color: COLORS[1], unit: '°' }];
    const sp = spiceAC && spiceAC.key === acKey() && spiceAC.res.kind === 'complex' ? spiceAC.res : null;
    const sv = sp && lastAC.node > 0 && sp.vars.find(v => v.name.toLowerCase() === `v(${lastAC.node})`);
    let compare = null;
    if (sv) {
      const sdb = sv.re.map((re, i) => 20 * Math.log10(Math.max(1e-30, Math.hypot(re, sv.im[i]))));
      const sph = unwrap(sv.re.map((re, i) => Math.atan2(sv.im[i], re) * 180 / Math.PI));
      // align the unwrapped phase with ours at the first point (both are only defined modulo 360°)
      const shift = Math.round((ph[0] - sph[0]) / 360) * 360;
      magS.push({ label: 'dB ngspice', pts: sp.x.values.map((x, i) => [x, sdb[i]]), color: COLORS[0], unit: 'dB', dash: true });
      phS.push({ label: 'phase ngspice', pts: sp.x.values.map((x, i) => [x, sph[i] + shift]), color: COLORS[1], unit: '°', dash: true });
      compare = compareTable([[`|V(${lastAC.out})|`, 'dB', SPX.maxDiff(f, db, sp.x.values, sdb)], [`∠V(${lastAC.out})`, '°', SPX.maxDiff(f, ph, sp.x.values, sph.map(x => x + shift))]],
        `ngspice: ${sp.x.values.length} frequencies in ${spiceAC.ms} ms.`);
    }
    acOut.replaceChildren(
      h('dl', { class: 't-kv' }, [['Peak gain', `${peak.toFixed(2)} dB (×${(10 ** (peak / 20)).toPrecision(4)}) at ${F(f[db.indexOf(peak)], 'Hz')}`], ['First −3 dB point below the peak', f3 ? F(f3, 'Hz', 4) : 'not within the sweep'], ['Low-frequency gain', `${db[0].toFixed(2)} dB`]].flatMap(([a, b]) => [h('dt', {}, a), h('dd', {}, b), h('span')])),
      h('h3', { style: { marginTop: '.8rem' } }, `Magnitude of V(${lastAC.out}) for 1 V/1 A at ${lastAC.inp}`), plotEl(magS, { xlog: true, xunit: 'Hz', yunit: 'dB' }),
      h('h3', { style: { marginTop: '.8rem' } }, 'Phase'), plotEl(phS, { xlog: true, xunit: 'Hz', yunit: '°' }),
      compare || '',
      h('p', { class: 'cs-help' }, 'Small-signal analysis: diodes, transistors, and op-amps are linearised at the DC operating point, so a saturated op-amp shows almost no gain.'));
  }

  // ------------------------------------------------------------------ ngspice engine (WebAssembly, in a worker)
  let spWorker = null, spSeq = 0;
  const spPending = new Map();
  function spiceWorker() {
    if (spWorker) return spWorker;
    const base = CS_SCRIPT_SRC || location.origin + '/tools/circuit-sim.js';
    spWorker = new Worker(new URL('circuit-sim-worker.js', base), { type: 'module' });
    spWorker.onmessage = e => {
      const d = e.data, p = spPending.get(d.id);
      if (!p) return;
      if (d.type === 'status') { if (p.status) p.status.textContent = d.text; return; }
      spPending.delete(d.id);
      p.resolve(d);
    };
    spWorker.onerror = e => { for (const [id, p] of spPending) { spPending.delete(id); p.resolve({ ok: false, errors: ['the ngspice worker failed: ' + (e.message || 'unknown error')] }); } spWorker = null; };
    return spWorker;
  }
  /** Run one netlist (one analysis) through ngspice. Resolves {ok, res, message, info, ms}. */
  function runSpice(netlist, status) {
    return new Promise(resolve => {
      const id = ++spSeq;
      if (status) status.textContent = 'Starting ngspice…';
      // ngspice can hang on input it cannot parse; give up after a minute and start a fresh engine next time
      const timer = setTimeout(() => {
        if (!spPending.has(id)) return;
        if (spWorker) { spWorker.terminate(); spWorker = null; }
        for (const [pid, p] of spPending) { spPending.delete(pid); p.resolve({ ok: false, errors: ['ngspice did not finish within 60 s and was stopped'] }); }
      }, 60000);
      spPending.set(id, { status, resolve: d => {
        clearTimeout(timer);
        const res = d.ok ? SPX.interpret(d.result) : null;
        const errs = (d.errors || []).filter(x => x && x.trim());
        const bad = errs.find(x => /error|no job|not started|not a valid|unknown|singular|abort/i.test(x));
        resolve({ ok: !!res && !bad, res, ms: d.ms, info: d.info || '', errors: errs, message: bad || errs[0] || (res ? '' : 'no results — check the netlist') });
      } });
      spiceWorker().postMessage({ id, netlist: SPX.ascii(netlist) });
    });
  }
  const tranStatus = h('span', { class: 'cs-help', 'aria-live': 'polite' });
  const acStatus = h('span', { class: 'cs-help', 'aria-live': 'polite' });

  // ------------------------------------------------------------------ SPICE tab: any netlist through ngspice
  function spiceTab(p) {
    const ta = k.codeArea({ style: { minHeight: '16rem' }, 'aria-label': 'SPICE netlist' });
    ta.value = st.get('netlist', SPX.EXAMPLES[0][1]);
    ta.addEventListener('input', k.debounce(() => st.set('netlist', ta.value), 400));
    const out = h('div');
    const status = h('span', { class: 'cs-help', 'aria-live': 'polite' });
    const ex = h('select', { class: 't-select', 'aria-label': 'Example netlists' }, h('option', { value: '' }, 'Example netlists…'), SPX.EXAMPLES.map(([t], i) => h('option', { value: i }, t)));
    ex.addEventListener('change', () => { if (ex.value !== '') { ta.value = SPX.EXAMPLES[+ex.value][1]; st.set('netlist', ta.value); run(); } ex.value = ''; });
    const fromSch = which => {
      try {
        const { tstop, dt } = tranSettings();
        ta.value = SCH.spice(sch, { tstop, dt, ...acSettings(), analyses: which, acInput: which.includes('ac') ? an.acin : undefined });
        st.set('netlist', ta.value);
      } catch (e) { k.toast(e.message, 'err'); }
    };
    async function run() {
      const jobs = SPX.splitAnalyses(ta.value);
      if (!jobs.length) { out.replaceChildren(h('p', { class: 't-err' }, 'The netlist has no analysis line — add .op, .tran, .ac, or .dc.')); return; }
      out.replaceChildren();
      for (const job of jobs) {
        const r = await runSpice(job.netlist, status);
        out.append(spiceResult(job, r));
      }
      status.textContent = '';
    }
    p.append(
      h('div', { class: 't-row' }, h('button', { class: 't-btn primary', type: 'button', onclick: run }, 'Run ngspice'), ex,
        h('span', { class: 't-spacer' }), h('span', { class: 't-label', style: { margin: 0 } }, 'From the schematic:'),
        h('button', { class: 't-btn small', type: 'button', onclick: () => fromSch(['op', 'tran', 'ac']) }, 'All'),
        h('button', { class: 't-btn small', type: 'button', onclick: () => fromSch(['tran']) }, 'Transient'),
        h('button', { class: 't-btn small', type: 'button', onclick: () => fromSch(['ac']) }, 'AC')),
      ta,
      h('div', { class: 't-row', style: { marginTop: '.4rem' } }, status, h('span', { class: 't-spacer' }), k.copyButton(() => ta.value),
        h('button', { class: 't-btn small', type: 'button', onclick: async () => { const f = await k.pickFile('.cir,.sp,.spice,.net,.txt'); if (f) { ta.value = await k.readFile(f); st.set('netlist', ta.value); } } }, 'Open…'),
        h('button', { class: 't-btn small', type: 'button', onclick: () => k.download('circuit.cir', ta.value) }, 'Download .cir')),
      h('p', { class: 'cs-help' }, 'Runs real ngspice compiled to WebAssembly, in a background thread. Paste any ngspice netlist — .model cards, subcircuits (.subckt), B-sources, .param. Each analysis line (.op, .tran, .ac, .dc) runs separately. The engine (about 5.7 MB) downloads on first use.'),
      out);
    k.onRun(p, run);
  }
  function spiceResult(job, r) {
    const box = h('div', { class: 't-panel', style: { marginTop: '.8rem' } }, h('h3', {}, job.line));
    const logEl = r.info || r.errors.length ? h('details', {}, h('summary', { class: 'cs-help' }, 'ngspice output'), h('pre', { class: 't-out' }, [r.errors.join('\n'), r.info].filter(Boolean).join('\n'))) : '';
    if (!r.ok) { box.append(h('p', { class: 't-err' }, r.message), logEl); return box; }
    const res = r.res;
    if (res.kind === 'op') {
      box.append(h('div', { class: 't-table-wrap' }, h('table', { class: 't-table' }, h('thead', {}, h('tr', {}, h('th', {}, 'Vector'), h('th', {}, 'Value'))),
        h('tbody', {}, res.vars.map(v => h('tr', {}, h('td', { class: 't-mono' }, v.name), h('td', { class: 't-mono' }, F(v.value, v.type === 'current' ? 'A' : v.type === 'voltage' ? 'V' : '', 6))))))));
    } else if (res.kind === 'real') {
      const xunit = res.x.type === 'time' ? 's' : res.x.name.startsWith('v') ? 'V' : '';
      const picks = new Set(res.vars.filter(v => v.type === 'voltage').slice(0, 4).map(v => v.name));
      const plotBox = h('div');
      const draw = () => {
        const chosen = res.vars.filter(v => picks.has(v.name));
        const volts = chosen.filter(v => v.type !== 'current'), amps = chosen.filter(v => v.type === 'current');
        const mk = list => list.map((v, i) => ({ label: v.name, unit: v.type === 'current' ? 'A' : 'V', pts: res.x.values.map((x, j) => [x, v.values[j]]), color: COLORS[(i + (v.type === 'current' ? 4 : 0)) % COLORS.length] }));
        plotBox.replaceChildren(volts.length ? plotEl(mk(volts), { xunit, yunit: 'V' }) : '', amps.length ? plotEl(mk(amps), { xunit, yunit: 'A' }) : '');
      };
      box.append(h('div', { class: 'cs-checks' }, res.vars.map(v => h('label', { class: 't-check' }, h('input', { type: 'checkbox', checked: picks.has(v.name), onchange: e => { e.target.checked ? picks.add(v.name) : picks.delete(v.name); draw(); } }), v.name))), plotBox,
        h('div', { class: 't-row' }, h('span', { class: 'cs-help' }, `${res.x.values.length} points in ${r.ms} ms.`), h('span', { class: 't-spacer' }),
          h('button', { class: 't-btn small', type: 'button', onclick: () => k.download('ngspice.csv', [[res.x.name, ...res.vars.map(v => v.name)].join(','), ...res.x.values.map((x, i) => [x, ...res.vars.map(v => v.values[i])].join(','))].join('\n'), 'text/csv') }, 'Download CSV')));
      draw();
    } else {
      const volts = res.vars.filter(v => v.type === 'voltage');
      let pick = volts[volts.length - 1] || res.vars[0];
      const plotBox = h('div');
      const draw = () => {
        const db = pick.re.map((re, i) => 20 * Math.log10(Math.max(1e-30, Math.hypot(re, pick.im[i]))));
        const ph = unwrap(pick.re.map((re, i) => Math.atan2(pick.im[i], re) * 180 / Math.PI));
        plotBox.replaceChildren(plotEl([{ label: `|${pick.name}| dB`, pts: res.x.values.map((x, i) => [x, db[i]]), color: COLORS[0], unit: 'dB' }], { xlog: true, xunit: 'Hz', yunit: 'dB' }),
          plotEl([{ label: `∠${pick.name}`, pts: res.x.values.map((x, i) => [x, ph[i]]), color: COLORS[1], unit: '°' }], { xlog: true, xunit: 'Hz', yunit: '°' }));
      };
      const sel = h('select', { class: 't-select' }, res.vars.map(v => h('option', { value: v.name, selected: v === pick }, v.name)));
      sel.addEventListener('change', () => { pick = res.vars.find(v => v.name === sel.value); draw(); });
      box.append(h('div', { class: 't-row' }, k.field('Plot', sel), h('span', { class: 'cs-help' }, `${res.x.values.length} frequencies in ${r.ms} ms. Magnitude is relative to the AC 1 source.`)), plotBox);
      draw();
    }
    box.append(logEl);
    return box;
  }

  /**
   * Line plot with a hover cursor readout. o: {xlog, ylog, xunit, yunit}; a series may set dash, opacity,
   * width, and legend: false (drawn, but left out of the legend and the readout — Monte Carlo overlays).
   */
  function plotEl(series, o = {}) {
    const W = 760, H = 280, L = 64, R = 30, T = 28, B = 34;
    let xs = series.flatMap(s => s.pts.map(p => p[0]));
    if (o.xlog) xs = xs.filter(v => v > 0);
    let x0 = Math.min(...xs), x1 = Math.max(...xs);
    if (x1 <= x0) x1 = x0 + 1;
    const ys = series.flatMap(s => s.pts.map(p => p[1])).filter(v => isFinite(v) && (!o.ylog || v > 0));
    let y0 = Math.min(...ys), y1 = Math.max(...ys);
    if (o.ylog) { if (!(y1 > y0 * 1.2)) { const m = Math.sqrt(y0 * y1) || 1; y0 = m / 2; y1 = m * 2; } const r = (y1 / y0) ** 0.04; y0 /= r; y1 *= r; } else {
      if (y1 - y0 < 1e-9 * Math.max(Math.abs(y0), Math.abs(y1)) || y1 - y0 < 1e-13) y1 = y0; // flat but for rounding: do not zoom into it
      const pad = (y1 - y0) * 0.06 || Math.abs(y1) * 0.1 || 1;
      y0 -= pad; y1 += pad;
    }
    const lx = v => o.xlog ? Math.log10(v) : v;
    const ly = v => o.ylog ? Math.log10(v) : v;
    const X = v => L + (lx(v) - lx(x0)) / (lx(x1) - lx(x0)) * (W - L - R);
    const Y = v => T + (1 - (ly(v) - ly(y0)) / (ly(y1) - ly(y0))) * (H - T - B);
    const s = document.createElementNS(NS, 'svg');
    s.setAttribute('viewBox', `0 0 ${W} ${H}`); s.setAttribute('class', 'cs-plot');
    const add = (tag, a, text) => { const e = document.createElementNS(NS, tag); for (const [kk, v] of Object.entries(a)) e.setAttribute(kk, v); if (text !== undefined) e.textContent = text; s.append(e); return e; };
    const ns = raw => { const p = 10 ** Math.floor(Math.log10(Math.abs(raw) || 1)); const m = raw / p; return (m < 1.5 ? 1 : m < 3 ? 2 : m < 7 ? 5 : 10) * p; };
    const ys2 = ns((y1 - y0) / 5);
    if (o.ylog) {
      const dec = Math.log10(y1 / y0) > 4 ? [1] : [1, 2, 5];
      for (let d = Math.floor(Math.log10(y0)); d <= Math.ceil(Math.log10(y1)); d++) for (const m of dec) {
        const v = m * 10 ** d; if (v < y0 || v > y1) continue;
        add('line', { x1: L, x2: W - R, y1: Y(v), y2: Y(v), class: 'grid', 'stroke-dasharray': m === 1 ? '' : '2 3' });
        add('text', { x: L - 6, y: Y(v) + 4, 'text-anchor': 'end' }, F(v, o.yunit, 3));
      }
    } else for (let v = Math.ceil(y0 / ys2) * ys2; v <= y1; v += ys2) { add('line', { x1: L, x2: W - R, y1: Y(v), y2: Y(v), class: 'grid' }); add('text', { x: L - 6, y: Y(v) + 4, 'text-anchor': 'end' }, o.yunit === 'dB' || o.yunit === '°' ? `${+v.toPrecision(4)}${o.yunit === 'dB' ? ' dB' : '°'}` : F(v, o.yunit, 3)); }
    if (o.xlog) {
      for (let d = Math.floor(Math.log10(x0)); d <= Math.ceil(Math.log10(x1)); d++) for (const m of [1, 2, 5]) {
        const v = m * 10 ** d; if (v < x0 * 0.999 || v > x1 * 1.001) continue;
        add('line', { x1: X(v), x2: X(v), y1: T, y2: H - B, class: 'grid', 'stroke-dasharray': m === 1 ? '' : '2 3' });
        if (m === 1) add('text', { x: X(v), y: H - B + 15, 'text-anchor': 'middle' }, F(v, o.xunit));
      }
    } else {
      const xs2 = ns((x1 - x0) / 6);
      for (let v = Math.ceil(x0 / xs2) * xs2; v <= x1 + 1e-15; v += xs2) { add('line', { x1: X(v), x2: X(v), y1: T, y2: H - B, class: 'grid' }); add('text', { x: X(v), y: H - B + 15, 'text-anchor': 'middle' }, F(v, o.xunit, 3)); }
    }
    add('line', { x1: L, x2: L, y1: T, y2: H - B, class: 'axis' }); add('line', { x1: L, x2: W - R, y1: H - B, y2: H - B, class: 'axis' });
    for (const se of series) {
      const step = Math.max(1, Math.floor(se.pts.length / 3000));
      const d = se.pts.filter((p, i) => i % step === 0 || i === se.pts.length - 1).filter(p => isFinite(p[1]) && (!o.ylog || p[1] > 0) && (!o.xlog || p[0] > 0)).map((p, i) => `${i ? 'L' : 'M'}${X(p[0]).toFixed(1)} ${Y(p[1]).toFixed(1)}`).join(' ');
      add('path', { d, fill: 'none', stroke: se.color, 'stroke-width': se.width ?? (se.dash ? 2.2 : 2), 'stroke-linejoin': 'round', 'stroke-dasharray': se.dash ? '7 5' : '', opacity: se.opacity ?? (se.dash ? 0.9 : 1) });
    }
    const all = series;
    series = series.filter(se => se.legend !== false);
    if (!series.length) series = all.slice(0, 1);
    const lw = Math.max(90, Math.min(150, (W - L - R) / Math.max(1, series.length)));
    series.forEach((se, i) => { add('rect', { x: L + i * lw, y: 9, width: 14, height: 4, fill: se.color, opacity: se.dash ? 0.6 : 1 }); add('text', { x: L + 19 + i * lw, y: 15, class: 'lbl' }, se.label); });
    const cur = add('line', { x1: -10, x2: -10, y1: T, y2: H - B, class: 'cursor' });
    const read = h('div', { class: 'cs-read' }, 'Hover over the plot to read values.');
    s.addEventListener('pointermove', e => {
      const p = s.createSVGPoint(); p.x = e.clientX; p.y = e.clientY;
      const q = p.matrixTransform(s.getScreenCTM().inverse());
      if (q.x < L || q.x > W - R) return;
      const fx = (q.x - L) / (W - L - R);
      const xv = o.xlog ? 10 ** (lx(x0) + fx * (lx(x1) - lx(x0))) : x0 + fx * (x1 - x0);
      cur.setAttribute('x1', q.x); cur.setAttribute('x2', q.x);
      read.textContent = `${F(xv, o.xunit, 4)}:  ` + series.map(se => {
        let lo = 0, hi = se.pts.length - 1;
        while (hi - lo > 1) { const m = (lo + hi) >> 1; if (se.pts[m][0] < xv) lo = m; else hi = m; }
        const a = se.pts[lo], b = se.pts[hi];
        const yv = b[0] === a[0] ? a[1] : a[1] + (b[1] - a[1]) * (xv - a[0]) / (b[0] - a[0]);
        return `${se.label} = ${o.yunit === 'dB' ? yv.toFixed(2) + ' dB' : o.yunit === '°' ? yv.toFixed(1) + '°' : F(yv, se.unit, 4)}`;
      }).join('   ');
    });
    return h('div', {}, s, read);
  }

  function showSpice() {
    try {
      const text = SCH.spice(sch, { tstop: EN.parse(an.tstop), dt: EN.parse(an.tstop) / (EN.parse(an.points) || 500), fstart: EN.parse(an.fstart), fstop: EN.parse(an.fstop), ppd: an.ppd });
      spiceBox.value = text;
      spicePanel.hidden = false;
      spicePanel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    } catch (e) { k.toast(e.message, 'err'); }
  }
  const spiceBox = k.codeArea({ readonly: true, style: { minHeight: '10rem' } });
  const spicePanel = h('div', { class: 't-panel', hidden: true }, h('div', { class: 't-row' }, h('h3', { style: { margin: 0 } }, 'SPICE netlist'), h('span', { class: 't-spacer' }),
    k.copyButton(() => spiceBox.value), h('button', { class: 't-btn small', type: 'button', onclick: () => k.download('circuit.cir', spiceBox.value) }, 'Download .cir'),
    h('button', { class: 't-btn small', type: 'button', onclick: () => (spicePanel.hidden = true) }, 'Close')), spiceBox,
    h('p', { class: 'cs-help' }, 'Node 0 is ground. The op-amp is written as a behavioural source (ngspice/LTspice B-source syntax); switches become 1 mΩ / 1 GΩ resistors.'));

  if (AnaUI) {
    try {
      ana = AnaUI.mount({
        k, h, F, EN, SIM, SCH, SPX, A: CSAnalyses, COLORS, plotEl, compareTable, runSpice,
        sch: () => sch, an: () => an, save: () => saveSoon(),
        /** change the schematic (temperature, tempcos, tolerances, noise models) with undo */
        edit: fn => { undo.push(lastSnap); redo.length = 0; fn(sch); lastSnap = snapshot(); saveSoon(); refreshDC(); draw(); },
        showNetlist: text => { spiceBox.value = text; spicePanel.hidden = false; spicePanel.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); },
        showTab: id => tabs.show(id),
      });
      root.append(h('style', {}, ana.css));
    } catch (e) { console.error(e); ana = null; }
  }
  const tabs = k.tabs([
    { id: 'dc', label: 'DC operating point', render: p => p.append(dcOut) },
    { id: 'tran', label: 'Transient (scope)', render: p => p.append(h('div', { class: 't-row' }, tIn.tstop.box, tIn.points.box, k.field('Integration', methodSeg), h('button', { class: 't-btn primary', type: 'button', onclick: runTran, style: { alignSelf: 'flex-end' } }, 'Run transient'),
      h('button', { class: 't-btn', type: 'button', onclick: compareTran, style: { alignSelf: 'flex-end' }, title: 'Run the same circuit through ngspice (WebAssembly) and overlay it' }, 'Compare with ngspice'), liveBtn, k.field('Live speed', liveSpeedSel), tranStatus),
      h('div', { style: { margin: '.4rem 0 .8rem' } }, h('span', { class: 't-label' }, 'Traces'), traceBox), tranOut) },
    { id: 'ac', label: 'AC sweep (Bode)', render: p => p.append(h('div', { class: 't-row' }, aIn.fstart.box, aIn.fstop.box, aIn.ppd.box, k.field('Input source', acInSel), k.field('Output probe', acOutSel),
      h('button', { class: 't-btn primary', type: 'button', onclick: runAC, style: { alignSelf: 'flex-end' } }, 'Run AC sweep'),
      h('button', { class: 't-btn', type: 'button', onclick: compareAC, style: { alignSelf: 'flex-end' }, title: 'Run the same sweep through ngspice (WebAssembly) and overlay it' }, 'Compare with ngspice'), acStatus), acOut) },
    ...(ana ? ana.tabs : []),
    { id: 'spice', label: 'SPICE netlist (ngspice)', render: spiceTab },
  ], st);

  const sidePanels = [h('div', { class: 't-panel' }, props), spicePanel, h('div', { class: 't-panel' }, tabs)];
  if (BenchUI) {
    try {
      bench = BenchUI.mount({
        k, h, F, EN, SIM, SCH, B: CSBench, NS, GRID, st,
        sch: () => sch, an: () => an, buildNet, plainNet: () => SCH.netlist(sch),
        dc: () => ({ net: dcNet, x: dcResult && dcResult.x }),
        live: () => live, startLive: () => startLive({ bench: true }), stopLive: () => stopLive(),
        restartLive: () => { if (live) { const o = live.origin; stopLive(); startLive({ bench: o === 'bench' }); } },
        refreshDC: () => { refreshDC(); draw(); }, draw: () => draw(), interact: (c, key2, val) => interact(c, key2, val), findComp,
        plotEl, svg,
        gridPointAt: (cx, cy) => { const r = svg.getBoundingClientRect(); if (cx < r.left || cx > r.right || cy < r.top || cy > r.bottom) return null; return gridPoint({ clientX: cx, clientY: cy }); },
        setHint: text => { if (text) hint.textContent = text; else setMode(mode); svg.style.cursor = text ? 'crosshair' : mode === 'select' ? 'default' : 'crosshair'; },
      });
    } catch (e) { console.error(e); bench = null; }
  }
  root.append(h('div', { class: 'cs-main' }, h('div', { class: 'cs-left' }, bar, h('div', { class: 't-panel' }, wrap, status), bench ? bench.el : ''), ...sidePanels));
  // re-sync selectors when the analysis tab is opened or the circuit changes
  const origDraw = draw;
  draw = function () { origDraw(); fillSelectors(); if (ana) ana.onChange(); };
  function runDefault() { setTimeout(() => { if (an.tstop) runTran(); if (an.fstart && an.acout) runAC(); }, 50); }
  window.addEventListener('resize', k.debounce(() => draw(), 200));
  setMode('select');
  refreshDC();
  draw();
  renderProps();
  runDefault();
  fs = k.fullscreen(root, { visual: wrap, side: sidePanels, onResize: () => draw() });

  // Links: ?ex=rlc opens a built-in example; Share link packs the schematic and analysis settings into ?s=.
  const AN_KEYS = ['tstop', 'points', 'method', 'fstart', 'fstop', 'ppd', 'acin', 'acout'];
  k.share({
    state: () => {
      const ex = SCH.EXAMPLE_LIST.map(([id]) => id).find(id => { const e = SCH.EXAMPLES[id](); return JSON.stringify(strip(e)) === JSON.stringify(strip(sch)); });
      const a = {};
      for (const key of AN_KEYS) if (an[key] !== undefined && an[key] !== '') a[key] = String(an[key]);
      a.probes = an.probes || []; a.currents = an.currents || [];
      return ex ? { ex, an: a } : { sch: strip(sch), an: a };
    },
    apply: st2 => {
      const a = st2.an && typeof st2.an === 'object' ? st2.an : {};
      const analysis = {};
      for (const key of AN_KEYS) if (typeof a[key] === 'string' || typeof a[key] === 'number') analysis[key] = String(a[key]);
      for (const key of ['probes', 'currents']) if (Array.isArray(a[key])) analysis[key] = a[key].filter(x => typeof x === 'string');
      if (typeof st2.ex === 'string' && SCH.EXAMPLES[st2.ex]) {
        const e = SCH.EXAMPLES[st2.ex]();
        load(Object.assign(e, { analysis: Object.assign({}, e.analysis, analysis) }));
      } else {
        const c = sanitize(st2.sch);
        if (!c) return;
        load(Object.assign(c, { analysis }));
      }
      runDefault();
    },
    readable: ['ex'],
  });
  /** The parts of a schematic a link needs (no ids from examples' counters, no analysis block). */
  function strip(x) {
    const extra = {};
    for (const key of ['temp', 'tc', 'tol', 'opnoise']) if (x[key] !== undefined && x[key] !== null && (typeof x[key] !== 'object' || Object.keys(x[key]).length)) extra[key] = x[key];
    return { title: x.title || '', comps: x.comps.map(c => ({ type: c.type, name: c.name, x: c.x, y: c.y, rot: c.rot || 0, props: c.props })), wires: x.wires.map(w => [w.x1, w.y1, w.x2, w.y2]), ...(x.audio ? { audio: { in: x.audio.in, out: x.audio.out } } : {}), ...extra };
  }
  /** Rebuild a schematic from link data, dropping anything malformed. */
  function sanitize(x) {
    if (!x || !Array.isArray(x.comps) || !Array.isArray(x.wires)) return null;
    const int = v => Number.isInteger(v) && Math.abs(v) < 10000;
    const comps = x.comps.filter(c => c && SCH.PARTS[c.type] && int(c.x) && int(c.y)).map((c, i) => ({
      id: 'l' + i, type: c.type, name: typeof c.name === 'string' && c.name ? c.name.slice(0, 40) : SCH.PARTS[c.type].prefix + (i + 1), x: c.x, y: c.y, rot: [0, 1, 2, 3].includes(c.rot) ? c.rot : 0,
      props: Object.assign({}, SCH.PARTS[c.type].props, Object.fromEntries(Object.entries(c.props && typeof c.props === 'object' ? c.props : {}).filter(([kk, v]) => kk in SCH.PARTS[c.type].props && typeof v === 'string').map(([kk, v]) => [kk, v.slice(0, 40)]))),
    }));
    const wires = x.wires.map(w => (Array.isArray(w) ? { x1: w[0], y1: w[1], x2: w[2], y2: w[3] } : w)).filter(w => w && [w.x1, w.y1, w.x2, w.y2].every(int)).map(w => ({ x1: w.x1, y1: w.y1, x2: w.x2, y2: w.y2 }));
    const audio = x.audio && typeof x.audio.in === 'string' && typeof x.audio.out === 'string' ? { audio: { in: x.audio.in.slice(0, 40), out: x.audio.out.slice(0, 40) } } : {};
    // temperature, tempcos, tolerances and op-amp noise models (circuit-sim-analyses.js), checked field by field
    const extra = {};
    const okName = n2 => typeof n2 === 'string' && comps.some(c => c.name === n2);
    const numStr = v => typeof v === 'string' && v.length < 16 && isFinite(EN.parse(v));
    if (numStr(x.temp)) extra.temp = x.temp;
    const obj = (o2, ok) => (o2 && typeof o2 === 'object' ? Object.fromEntries(Object.entries(o2).filter(([n2, v]) => okName(n2) && ok(v))) : {});
    const tc = obj(x.tc, numStr), opn = obj(x.opnoise, v => typeof v === 'string' && /^[A-Za-z0-9]{1,12}$/.test(v));
    const tol = Object.fromEntries(Object.entries(obj(x.tol, v => v && typeof v === 'object')).map(([n2, v]) => [n2, { ...(numStr(v.tol) ? { tol: v.tol } : {}), ...(v.dist === 'uniform' || v.dist === 'gauss' ? { dist: v.dist } : {}) }]));
    if (Object.keys(tc).length) extra.tc = tc;
    if (Object.keys(tol).length) extra.tol = tol;
    if (Object.keys(opn).length) extra.opnoise = opn;
    return { title: typeof x.title === 'string' ? x.title.slice(0, 120) : 'Shared circuit', comps, wires, ...audio, ...extra };
  }
});

if (typeof module !== 'undefined') module.exports = { EN, SIM, SCH, SPX };

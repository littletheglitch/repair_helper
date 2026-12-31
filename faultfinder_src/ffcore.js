// Fault-finding trainer — the engine (no DOM). It takes a circuit from the circuit library, injects one fault
// into a copy of its netlist, and simulates the good and the faulty circuit with circuit-sim's solver.
//
//  * model(c): the circuit as circuit-sim units whose pins sit on "labels". Every part pin has a pad (its hole on
//    the PCB or breadboard), and the pad sits on a copper island; a unit pin normally connects to its pad's
//    island. Faults inside a part (an open junction, a part fitted backwards) move the unit pin, faults in the
//    wiring (a broken track, a missing jumper) move the pad, and shorts and bridges add a small resistor.
//  * circuitSchematic(M): a circuit-sim schematic built straight from the labels — each part on its own, every
//    pin wired diagonally to one far-away "hub" point per label, so circuit-sim's connectivity is exactly the
//    labels (diagonal wires join only at their ends). The solver, the probes and the expectations are then
//    circuit-sim's and circuit-library's own.
//  * faults(c, { build }): every fault this circuit can have on that build; inject(M, f) applies one;
//    visibility(c, f) simulates it and keeps only faults whose readings differ from the good circuit's and that
//    produce a symptom you could notice (an LED, a probe, a failed expectation) — invisible faults are never
//    offered.
//  * the meter: volts(sim, pin, pin) (a DMM shows the average of a varying voltage), resistance(M, pin, pin)
//    with the power off (nodal analysis of the resistive network — sources disconnected, capacitors charged
//    and open, semiconductors and ICs not conducting at an ohmmeter's ~0.2 V), diodeTest (circuit-sim with a
//    3 V / 2.2 kΩ test source, the way a DMM's diode range pushes about 1 mA), continuity (< 30 Ω), and a
//    scope trace.
//  * score, progress, explanation and the expert's path, and the three hand-written "teach me" scenarios.
(function (root) {
'use strict';
const isNode = typeof module !== 'undefined' && module.exports && typeof require === 'function';
const CL = isNode ? require('./circuit-library-core.js') : root.CircuitLibrary;
const PCBL = () => (isNode ? require('./circuit-library-pcb.js') : root.CircuitLibraryPcb);
const CS = () => CL.CS;
const EN = () => CS().EN;
const fmt = (v, u, s = 3) => EN().fmt(v, u, s);

// ================================================================== the model
/** The circuit as labelled circuit-sim units. */
function model(c) {
  const pn = CL.pinNets(c), S = CS().SCH;
  const pad = {};
  for (const p of c.parts) for (const pin of CL.pinsOf(p)) pad[`${p.ref}.${pin}`] = pn[`${p.ref}.${pin}`] ?? `nc:${p.ref}.${pin}`;
  const units = CL.simUnits(c).map(u => ({
    key: u.key, type: u.type, ref: u.part.ref, partType: u.part.type,
    props: { ...S.PARTS[u.type].props, ...u.props },
    pinRef: u.pins.map(pin => `${u.part.ref}.${pin}`), pinName: u.pins.slice(), internal: {}, removed: false,
  }));
  return { c, pad, units, extras: [], ground: c.ground || 'GND' };
}
const cloneModel = M => ({ c: M.c, pad: { ...M.pad }, units: M.units.map(u => ({ ...u, props: { ...u.props }, internal: { ...u.internal } })), extras: M.extras.map(e => ({ ...e, props: { ...e.props }, labels: e.labels.slice() })), ground: M.ground });
/** The label a unit's i-th circuit-sim pin connects to. */
const labelOf = (M, u, i) => (u.internal[i] !== undefined ? u.internal[i] : M.pad[u.pinRef[i]]);

// ================================================================== a circuit-sim schematic from labels
const HUB0 = [100000, 200000];
/**
 * A circuit-sim schematic for a model. opts.mode: 'power' (the circuit as built) or 'diode' (power off, only the
 * parts a diode test sees, plus the test source between opts.red and opts.black, whose label becomes ground).
 * → { sch, hubOf(label) }
 */
function circuitSchematic(M, opts = {}) {
  const mode = opts.mode || 'power';
  const comps = [], wires = [], hubs = new Map();
  let id = 0, slot = 0;
  const hub = label => { if (!hubs.has(label)) { const k2 = hubs.size; hubs.set(label, [HUB0[0] + 7 * k2, HUB0[1] + 11 * k2]); } return hubs.get(label); };
  const S = CS().SCH;
  const place = (type, name, props, labels) => {
    const comp = { id: 'k' + (++id), type, name, x: 40 * (slot++), y: 0, rot: 0, props };
    comps.push(comp);
    S.pinPoints(comp).forEach(([x, y], j) => { const [hx, hy] = hub(labels[j]); wires.push({ x1: x, y1: y, x2: hx, y2: hy }); });
  };
  const DIODE_SEES = new Set(['R', 'POT', 'SW', 'PUSH', 'L', 'D', 'LED', 'ZD', 'NPN', 'PNP', 'NMOS', 'PMOS']);
  for (const u of M.units) {
    if (u.removed) continue;
    if (mode === 'diode' && !DIODE_SEES.has(u.type)) continue;
    place(u.type, u.key, u.props, u.pinRef.map((_, i) => labelOf(M, u, i)));
  }
  for (const e of M.extras) place(e.type, e.key, e.props, e.labels);
  let groundLabel = M.ground;
  if (mode === 'diode') {
    groundLabel = opts.black;
    place('V', 'TESTV', { ...S.PARTS.V.props, wave: 'dc', dc: '3' }, ['@test', opts.black]);
    place('R', 'TESTR', { value: '2.2k' }, ['@test', opts.red]);
  }
  const g = hub(groundLabel);
  comps.push({ id: 'k' + (++id), type: 'GND', name: 'GND', x: g[0], y: g[1], rot: 0, props: {} });
  if (mode === 'power') for (const pr of M.c.probes || []) {
    const label = pr.at ? M.pad[pr.at] : pr.net;
    const [x, y] = hub(label);
    comps.push({ id: 'k' + (++id), type: 'PROBE', name: pr.name, x, y, rot: 0, props: {} });
  }
  const an = M.c.analysis || {};
  const sch = { title: M.c.title, comps, wires, analysis: { tstop: an.tstop || '10m', points: String(an.points || 1000), method: an.method || 'trap', ...(an.fstart ? { fstart: an.fstart, fstop: an.fstop, acin: an.acin, acout: an.acout } : {}) } };
  return { sch, hubOf: label => hubs.get(label) };
}

/**
 * Simulate a model as built: DC operating point, the transient run and (if the circuit has one) the AC sweep.
 * opts.maxPoints caps the transient run's time points (default 12 × the circuit's points + 2000); a faulty
 * circuit is held to FAULT_POINTS × its points, so a fault that makes it oscillate wildly fails in a second or
 * two instead of grinding through tens of thousands of steps — and is not dealt.
 */
const FAULT_POINTS = 5;
function simulate(M, opts = {}) {
  const { SIM, SCH } = CS();
  const { sch, hubOf } = circuitSchematic(M);
  const net = SCH.netlist(sch);
  const an = sch.analysis, tstop = EN().parse(an.tstop), pts = +an.points || 1000;
  const op = SIM.dcOp(net);
  const events = (M.c.analysis || {}).events || [];
  const tran = tstop > 0 ? SIM.transient(net, { tstop, dt: tstop / pts, method: an.method || 'trap', events, maxPoints: opts.maxPoints || 12 * pts + 2000, paced: !!opts.maxPoints }) : null;
  let ac = null;
  if (an.fstart && an.acin) { try { ac = SIM.acSweep(net, { fstart: EN().parse(an.fstart), fstop: EN().parse(an.fstop), ppd: 20, input: an.acin }); } catch (e) { ac = null; } }
  const nodeOf = label => { const h0 = hubOf(label); if (!h0) return null; const n = net.con.nodeAt(h0[0], h0[1]); return n; };
  const r = { M, net, op, tran, ac, sch, nodeOf, events: events.length > 0 };
  for (const x of [...(op.x || [])].concat(tran ? tran.v[tran.v.length - 1] : [])) if (!isFinite(x)) throw new Error('the simulation did not converge');
  return r;
}
/** The voltage trace of a label (the whole transient run, or from fraction `from`). */
function traceOf(r, label, from = 0) {
  const n = r.nodeOf(label);
  if (!r.tran) return null;
  const tEnd = r.tran.t[r.tran.t.length - 1], t0 = tEnd * from, T = [], V = [];
  r.tran.t.forEach((t, i) => { if (t >= t0) { T.push(t); V.push(n > 0 ? r.tran.v[i][n - 1] : 0); } });
  return { t: T, v: V };
}
/** Statistics of a label: a DMM's reading (the average over the settled half of the run), min, max, pp, freq. */
function statsOf(r, label) {
  if (r._stats && r._stats.has(label)) return r._stats.get(label);
  const n = r.nodeOf(label);
  let out;
  if (n === null || n === undefined) out = { avg: 0, min: 0, max: 0, pp: 0, freq: NaN, dc: 0, floating: true };
  else {
    const dc = n > 0 ? r.op.x[n - 1] : 0;
    if (!r.tran || r.events) out = { avg: dc, min: dc, max: dc, pp: 0, freq: NaN, dc };
    else {
      const tr = traceOf(r, label, 0.3), v = tr.v;
      let s = 0;
      for (let i = 1; i < v.length; i++) s += (v[i] + v[i - 1]) / 2 * (tr.t[i] - tr.t[i - 1]);
      const span = tr.t[tr.t.length - 1] - tr.t[0];
      const [lo, hi] = extent(v);
      out = { avg: span > 0 ? s / span : dc, min: lo, max: hi, pp: hi - lo, freq: hi - lo > 0.2 ? CL.frequency(tr) : NaN, dc };
    }
  }
  (r._stats ||= new Map()).set(label, out);
  return out;
}

/** Min and max of a long trace (spreading a long array into Math.min overflows the stack). */
function extent(v) {
  let lo = Infinity, hi = -Infinity;
  for (const x of v) { if (x < lo) lo = x; if (x > hi) hi = x; }
  return [lo, hi];
}

// ================================================================== the meter
/** DC volts between two pins (red, black), as a DMM would show it. */
function volts(r, red, black) {
  const a = statsOf(r, r.M.pad[red]), b = black ? statsOf(r, r.M.pad[black]) : { avg: 0 };
  return a.avg - b.avg;
}
/** The resistive network with the power off: [{ a, b, r }] between labels. */
function resistiveEdges(M) {
  const E = [], P = EN().parse;
  for (const u of M.units) {
    if (u.removed) continue;
    const L = i => labelOf(M, u, i);
    if (u.type === 'R') E.push({ a: L(0), b: L(1), r: P(u.props.value) });
    else if (u.type === 'POT') { const rt = P(u.props.value), pos = Math.min(1, Math.max(0, +u.props.pos)); E.push({ a: L(0), b: L(1), r: Math.max(1e-3, rt * pos) }, { a: L(1), b: L(2), r: Math.max(1e-3, rt * (1 - pos)) }); }
    else if (u.type === 'SW' && String(u.props.closed) !== 'false') E.push({ a: L(0), b: L(1), r: 1e-3 });
    else if (u.type === 'PUSH' && String(u.props.pressed) === 'true') E.push({ a: L(0), b: L(1), r: 1e-3 });
    else if (u.type === 'L') E.push({ a: L(0), b: L(1), r: 0.1 });
  }
  for (const e of M.extras) if (e.type === 'R') E.push({ a: e.labels[0], b: e.labels[1], r: P(e.props.value) });
  return E.filter(e => e.a !== e.b && e.r > 0 && isFinite(e.r));
}
/** Resistance between two labels of a network [{ a, b, r }] by nodal analysis (Infinity if not joined). */
function networkResistance(edges, la, lb) {
  if (la === lb) return 0;
  const uf = CL.UF();
  for (const e of edges) uf.union(e.a, e.b);
  if (uf.find(la) !== uf.find(lb)) return Infinity;
  const root0 = uf.find(la);
  const nodes = [...new Set(edges.flatMap(e => [e.a, e.b]))].filter(n => uf.find(n) === root0 && n !== lb);
  const idx = new Map(nodes.map((n, i) => [n, i])), N = nodes.length;
  const A = Array.from({ length: N }, () => new Float64Array(N)), b = new Float64Array(N);
  for (const e of edges) {
    const g = 1 / e.r, i = idx.get(e.a), j = idx.get(e.b);
    if (i === undefined && j === undefined) continue;
    if (i !== undefined) A[i][i] += g;
    if (j !== undefined) A[j][j] += g;
    if (i !== undefined && j !== undefined) { A[i][j] -= g; A[j][i] -= g; }
  }
  b[idx.get(la)] = 1;   // 1 A in at la, out at lb (0 V)
  // Gaussian elimination with partial pivoting
  for (let col = 0; col < N; col++) {
    let p = col;
    for (let r2 = col + 1; r2 < N; r2++) if (Math.abs(A[r2][col]) > Math.abs(A[p][col])) p = r2;
    [A[col], A[p]] = [A[p], A[col]]; [b[col], b[p]] = [b[p], b[col]];
    const d = A[col][col];
    if (Math.abs(d) < 1e-300) continue;
    for (let r2 = col + 1; r2 < N; r2++) { const f = A[r2][col] / d; if (!f) continue; for (let k2 = col; k2 < N; k2++) A[r2][k2] -= f * A[col][k2]; b[r2] -= f * b[col]; }
  }
  const x = new Float64Array(N);
  for (let i = N - 1; i >= 0; i--) { let s = b[i]; for (let k2 = i + 1; k2 < N; k2++) s -= A[i][k2] * x[k2]; x[i] = s / A[i][i]; }
  return x[idx.get(la)];
}
const OHMS_OL = 40e6;
/** Ohms between two pins with the power off (Infinity = open, shown as OL). */
function resistance(M, red, black) {
  const R = networkResistance(resistiveEdges(M), M.pad[red], M.pad[black]);
  return R > OHMS_OL ? Infinity : R;
}
/** A DMM's diode test between two pins (red +, black −): the volts across, or Infinity for OL (over 2 V). */
function diodeTest(M, red, black) {
  const la = M.pad[red], lb = M.pad[black];
  if (la === lb) return 0;
  const { SIM, SCH } = CS();
  const { sch, hubOf } = circuitSchematic(M, { mode: 'diode', red: la, black: lb });
  const net = SCH.netlist(sch);
  const op = SIM.dcOp(net);
  const h0 = hubOf(la), n = net.con.nodeAt(h0[0], h0[1]);
  const v = n > 0 ? op.x[n - 1] : 0;
  return v > 2.0 ? Infinity : v;
}
const CONT_OHMS = 30;
/** Continuity: beeps below 30 Ω. */
const continuity = (M, red, black) => { const R = resistance(M, red, black); return { beep: R < CONT_OHMS, ohms: R }; };

/** Time cost of each measurement (power on/off and probe moves included). */
const COST = { volts: 1, scope: 2, ohms: 2, diode: 2, cont: 1 };
const MODES = { volts: 'DC volts', scope: 'Scope', ohms: 'Resistance (power off)', diode: 'Diode test (power off)', cont: 'Continuity (power off)' };
/**
 * One measurement on a game: { mode, red, black } → { mode, red, black, value, text, cost, trace? }.
 * g = { M, r } (the model and its simulation).
 */
function measure(g, { mode, red, black }) {
  const out = { mode, red, black, cost: COST[mode] };
  if (mode === 'volts') { out.value = volts(g.r, red, black); out.text = fmt(out.value, 'V'); }
  else if (mode === 'scope') {
    const tr = traceOf(g.r, g.M.pad[red], 0.3);
    out.trace = tr; const st = statsOf(g.r, g.M.pad[red]); out.stats = st; out.value = st.avg;
    out.text = !tr ? fmt(st.dc, 'V') + ' (no time-varying run)' : st.pp < 0.05 ? `flat at ${fmt(st.avg, 'V')}` : `${fmt(st.min, 'V')} … ${fmt(st.max, 'V')}${isFinite(st.freq) ? ', ' + fmt(st.freq, 'Hz') : ''}`;
  } else if (mode === 'ohms') { out.value = resistance(g.M, red, black); out.text = isFinite(out.value) ? fmt(out.value, 'Ω') : 'OL'; }
  else if (mode === 'diode') { out.value = diodeTest(g.M, red, black); out.text = isFinite(out.value) ? fmt(out.value, 'V') : 'OL'; }
  else if (mode === 'cont') { const c2 = continuity(g.M, red, black); out.value = c2.ohms; out.beep = c2.beep; out.text = c2.beep ? `beep (${fmt(c2.ohms, 'Ω')})` : 'no beep'; }
  else throw new Error('unknown meter mode ' + mode);
  return out;
}

// ================================================================== faults
const KINDS = {
  open: { label: 'Open circuit', level: 1 },
  short: { label: 'Short circuit', level: 1 },
  high: { label: 'Wrong value — too high', level: 2 },
  low: { label: 'Wrong value — too low', level: 2 },
  leaky: { label: 'Leaky', level: 3 },
  dry: { label: 'Dried out (low capacitance, high ESR)', level: 3 },
  reversed: { label: 'Fitted backwards', level: 1 },
  openB: { label: 'Open junction (base)', level: 2 },
  shortCE: { label: 'Collector–emitter short', level: 2 },
  openG: { label: 'Open gate', level: 2 },
  shortDS: { label: 'Drain–source short', level: 2 },
  deadOut: { label: 'Dead output', level: 2 },
  deadReg: { label: 'Dead regulator (no output)', level: 1 },
  wiper: { label: 'Wiper not touching the track', level: 3 },
  dead: { label: 'Supply dead (0 V)', level: 1 },
  flat: { label: 'Battery flat', level: 1 },
  nosignal: { label: 'No input signal', level: 1 },
  stuck: { label: 'Contacts welded shut', level: 2 },
  bridge: { label: 'Solder bridge between pads', level: 3, board: true },
  touch: { label: 'Leads touching', level: 3, board: true },
  track: { label: 'Broken track', level: 2, board: true },
  jumper: { label: 'Missing jumper wire', level: 2, board: true },
};
/** The fault kinds a part type can have. */
const PART_KINDS = {
  R: ['open', 'short', 'high', 'low'], C: ['open', 'short', 'leaky'], CP: ['open', 'short', 'leaky', 'dry', 'reversed'],
  D: ['open', 'short', 'reversed'], ZD: ['open', 'short', 'reversed'], LED: ['open', 'reversed'],
  NPN: ['openB', 'shortCE'], PNP: ['openB', 'shortCE'], NMOS: ['openG', 'shortDS'], PMOS: ['openG', 'shortDS'],
  NE555: ['deadOut'], OPAMP2: ['deadOut'], LM386: ['deadOut'], REG78: ['deadReg'], LM317: ['deadReg'], POT: ['wiper'], CONN: ['dead', 'flat', 'nosignal'],
  L: ['open', 'short'], LDR: ['open', 'short'], NTC: ['open', 'short'], PUSH: ['open', 'short'],
  OPTO: ['open', 'shortCE'], RELAY: ['open', 'stuck'],
};
const BOARD_KINDS = { pcb: ['bridge', 'track'], breadboard: ['touch', 'jumper'] };
const BOARD = '@board';

const scaleValue = (v, k2) => EN().spice(EN().parse(v) * k2);
/** "R1 (680 Ω)" */
function partName(c, ref) { const p = c.parts.find(q => q.ref === ref); return p ? `${ref} (${CL.valueText(p)})` : ref; }
/** A human name for a pin: "R1 pin 2", "U1 pin 3 (OUT)", "J1 +", "D1 anode". */
function pinLabel(c, pinRef) {
  const [ref, pin] = CL.splitPin(pinRef), p = c.parts.find(q => q.ref === ref);
  if (!p) return pinRef;
  const pins = CL.pinsOf(p), i = pins.indexOf(pin);
  const T = p.type;
  if (T === 'R' || T === 'C') return `${ref} pin ${pin}`;
  if (T === 'CP') return `${ref} ${pin === '+' ? '+' : '−'}`;
  if (T === 'LED' || T === 'D' || T === 'ZD') return `${ref} ${pin === 'A' ? 'anode' : 'cathode'}`;
  if (['NPN', 'PNP'].includes(T)) return `${ref} ${({ E: 'emitter', B: 'base', C: 'collector' })[pin]}`;
  if (['NMOS', 'PMOS'].includes(T)) return `${ref} ${({ G: 'gate', D: 'drain', S: 'source' })[pin]}`;
  if (T === 'POT') return `${ref} ${pin === 'W' ? 'wiper' : 'pin ' + pin}`;
  if (CL.TYPES[T] && CL.TYPES[T].bb === 'dip') return `${ref} pin ${i + 1} (${pin})`;
  return `${ref} ${pin}`;
}

/** Adjacent pads of different nets on the routed PCB: [{ a: pinRef, b: pinRef, nets: [n1, n2], d }] (one per net pair). */
const ADJ_MM = 2.6;
function pcbAdjacent(c, R = PCBL().route(c)) {
  const pads = R.pads.filter(p => !p.npth && p.pin && p.net !== undefined);
  const best = new Map();
  for (let i = 0; i < pads.length; i++) for (let j = i + 1; j < pads.length; j++) {
    const a = pads[i], b = pads[j];
    if (a.net === b.net) continue;
    const d = Math.hypot(a.at[0] - b.at[0], a.at[1] - b.at[1]);
    if (d > ADJ_MM) continue;
    const key = [a.net, b.net].sort().join('|');
    if (!best.has(key) || d < best.get(key).d) best.set(key, { a: `${a.ref}.${a.pin}`, b: `${b.ref}.${b.pin}`, nets: [a.net, b.net], d, at: [a.at, b.at] });
  }
  return [...best.values()];
}
/** Lead holes side by side (same row, neighbouring columns) on different nets on the breadboard. */
function bbAdjacent(c, bb = CL.breadboard(c)) {
  const pn = CL.pinNets(c), holes = [];
  for (const p of c.parts) CL.pinsOf(p).forEach((pin, i) => { for (const s of bb.leads[p.ref][i]) { const h0 = CL.bbHole(s); if (h0 && h0.kind === 'main') holes.push({ s, h: h0, pin: `${p.ref}.${pin}`, net: pn[`${p.ref}.${pin}`] }); } });
  const best = new Map();
  for (let i = 0; i < holes.length; i++) for (let j = i + 1; j < holes.length; j++) {
    const a = holes[i], b = holes[j];
    if (a.net === undefined || b.net === undefined || a.net === b.net) continue;
    if (a.h.row !== b.h.row || Math.abs(a.h.col - b.h.col) !== 1) continue;
    const key = [a.net, b.net].sort().join('|');
    if (!best.has(key)) best.set(key, { a: a.pin, b: b.pin, nets: [a.net, b.net], holes: [a.s, b.s] });
  }
  return [...best.values()];
}
/** Split a net's pins by a connectivity map { pin: group } → the pins cut off from the main part (or null). */
function splitOff(c, net, conn) {
  const pins = c.nets[net].filter(p => conn[p] !== undefined);
  const groups = new Map();
  for (const p of pins) { if (!groups.has(conn[p])) groups.set(conn[p], []); groups.get(conn[p]).push(p); }
  if (groups.size < 2) return null;
  const isSource = p => { const part = c.parts.find(q => q.ref === CL.splitPin(p)[0]); return part && part.type === 'CONN' && part.sim && (part.sim.dc !== undefined || part.sim.dual !== undefined || part.sim.sine || part.sim.pulse); };
  const list = [...groups.values()].sort((a, b) => (b.some(isSource) - a.some(isSource)) || b.length - a.length);
  return list.slice(1).flat().sort();
}
/** Broken-track candidates: each copper segment removed in turn; those that cut a net in two. */
function pcbBreaks(c, R = PCBL().route(c)) {
  const P = PCBL(), out = [], seen = new Set();
  for (const net of Object.keys(c.nets)) {
    const pads = R.pads.filter(p => p.net === net && !p.npth), tracks = R.tracks.filter(t => t.net === net), vias = R.vias.filter(v => v.net === net);
    tracks.forEach((t, ti) => {
      const conn = P.pcbConnectivity(c, { pads, tracks: tracks.filter((_, k2) => k2 !== ti), vias });
      const cut = splitOff(c, net, conn);
      if (!cut) return;
      const key = net + ':' + cut.join(',');
      if (seen.has(key)) return;
      seen.add(key);
      out.push({ net, pins: cut, at: [t.a, t.b], layer: t.layer });
    });
  }
  return out;
}
/** Missing-jumper candidates: each breadboard wire left out in turn. */
function bbMissing(c, bb = CL.breadboard(c)) {
  const out = [], seen = new Set();
  bb.wires.forEach((w, wi) => {
    if (w.net === undefined) return;
    const conn = CL.breadboardConnectivity(c, { ...bb, wires: bb.wires.filter((_, k2) => k2 !== wi) });
    const cut = splitOff(c, w.net, conn);
    if (!cut) return;
    const key = w.net + ':' + cut.join(',');
    if (seen.has(key)) return;
    seen.add(key);
    out.push({ net: w.net, pins: cut, wire: [w.a, w.b], index: wi });
  });
  return out;
}

/** Every fault a circuit can have on a build ('pcb' | 'breadboard'): [{ id, kind, ref, … , desc }]. */
function faults(c, { build = 'pcb', layouts = {} } = {}) {
  const out = [];
  const M = model(c);
  const add = f => out.push({ id: `${f.ref}:${f.kind}${f.unit ? ':' + f.unit : ''}${f.nets ? ':' + f.nets.join('+') : ''}${f.net ? ':' + f.net + ':' + f.pins.join(',') : ''}`, level: KINDS[f.kind].level, ...f });
  for (const p of c.parts) {
    const kinds = PART_KINDS[p.type] || [];
    const units = M.units.filter(u => u.ref === p.ref);
    if (!units.length) continue;
    const name = partName(c, p.ref);
    for (const kind of kinds) {
      if (p.type === 'CONN') {
        const s = p.sim || {};
        if (kind === 'dead' && (s.dc !== undefined || s.dual !== undefined)) for (const u of units) add({ kind, ref: p.ref, unit: u.key, desc: `${p.ref} (${p.value || 'supply'})${s.dual !== undefined ? (u.key.endsWith('P') ? ' positive rail' : ' negative rail') : ''} is dead — 0 V` });
        if (kind === 'flat' && s.dc !== undefined && /batt/i.test(`${p.value} ${p.desc || ''}`)) add({ kind, ref: p.ref, unit: units[0].key, desc: `The ${p.value || 'battery'} is flat: about 60 % of its voltage, with a high internal resistance` });
        if (kind === 'nosignal' && (s.sine || s.pulse)) add({ kind, ref: p.ref, unit: units[0].key, desc: `${p.ref} (${p.value || 'signal'}) is not delivering a signal` });
        continue;
      }
      if (kind === 'deadOut') { for (const u of units) if (u.pinName.some(n => /^OUT/.test(n))) add({ kind, ref: p.ref, unit: u.key, desc: `${p.ref}${units.length > 1 ? ' unit ' + u.key.slice(p.ref.length) : ''} (${p.value}) has a dead output, stuck low` }); continue; }
      if (kind === 'reversed' && p.type === 'CP') { add({ kind, ref: p.ref, desc: `${name} is fitted backwards — an electrolytic the wrong way round conducts and soon fails` }); continue; }
      const descs = {
        open: `${name} is open circuit`, short: `${name} is short circuit`,
        high: `${p.ref} is ${fmt(EN().parse(p.value) * 10, 'Ω')} instead of ${CL.valueText(p)} — the multiplier band read one step too high (${bandText(p.value, 10)})`,
        low: `${p.ref} is ${fmt(EN().parse(p.value) / 10, 'Ω')} instead of ${CL.valueText(p)} — the multiplier band read one step too low (${bandText(p.value, 0.1)})`,
        leaky: `${name} is leaky: it conducts like a 2.2 kΩ resistor`, dry: `${name} has dried out: about a tenth of its capacitance and 22 Ω of ESR`,
        reversed: `${name} is fitted backwards`, openB: `${name} has an open base junction`, shortCE: `${name} has a collector–emitter short`,
        openG: `${name} has an open gate`, shortDS: `${name} has a drain–source short`, deadReg: `${name} is dead: no output`, wiper: `${name}'s wiper has lifted off the track`,
        stuck: `${name}'s contacts have welded shut: COM stays on NO whatever the coil does`,
      };
      const special = {
        L: { short: `${name} has shorted turns — it acts like a piece of wire` },
        LDR: { open: `${name} has cracked: open circuit whatever the light`, short: `${name} is shorted out` },
        NTC: { open: `${name} has cracked: open circuit whatever the temperature`, short: `${name} is shorted out` },
        PUSH: { open: `${p.ref} never makes contact when pressed`, short: `${p.ref} is stuck closed, as if always pressed` },
        OPTO: { open: `${p.ref}'s LED is open circuit — the output transistor never turns on`, shortCE: `${p.ref}'s output transistor has a collector–emitter short` },
        RELAY: { open: `${p.ref}'s coil is open circuit — the relay never pulls in` },
      };
      add({ kind, ref: p.ref, desc: (special[p.type] || {})[kind] || descs[kind] });
    }
  }
  if (build === 'pcb') {
    let R;
    try { R = layouts.pcb || PCBL().route(c); } catch (e) { R = null; }
    if (R) {
      for (const a of pcbAdjacent(c, R)) add({ kind: 'bridge', ref: BOARD, nets: a.nets.slice().sort(), pins: [a.a, a.b], at: a.at, d: a.d, desc: `A solder bridge joins ${pinLabel(c, a.a)} (${a.nets[0]}) to the neighbouring pad ${pinLabel(c, a.b)} (${a.nets[1]}), ${a.d.toFixed(2)} mm apart` });
      for (const b of pcbBreaks(c, R)) add({ kind: 'track', ref: BOARD, net: b.net, pins: b.pins, at: b.at, desc: `A hairline crack in a ${b.net} track cuts ${b.pins.map(p => pinLabel(c, p)).join(', ')} off the rest of the net` });
    }
  } else {
    let bb;
    try { bb = layouts.breadboard || CL.breadboard(c); } catch (e) { bb = null; }
    if (bb) {
      for (const a of bbAdjacent(c, bb)) add({ kind: 'touch', ref: BOARD, nets: a.nets.slice().sort(), pins: [a.a, a.b], holes: a.holes, desc: `The leads of ${pinLabel(c, a.a)} and ${pinLabel(c, a.b)} in neighbouring holes ${a.holes.join(' and ')} are bent and touching (${a.nets.join(' to ')})` });
      for (const m of bbMissing(c, bb)) add({ kind: 'jumper', ref: BOARD, net: m.net, pins: m.pins, wire: m.wire, index: m.index, desc: `The ${m.net} jumper from ${m.wire[0]} to ${m.wire[1]} is missing, so ${m.pins.map(p => pinLabel(c, p)).join(', ')} ${m.pins.length > 1 ? 'are' : 'is'} cut off` });
    }
  }
  return out;
}
function bandText(value, k2) {
  const a = CL.resistorBands(value), b = CL.resistorBands(EN().parse(value) * k2);
  if (!a || !b) return 'a misread band';
  return `${b[2]} instead of ${a[2]}`;
}

/** Faults that put a low resistance somewhere: across an ideal source they would change nothing. */
const LOW_OHM = new Set(['short', 'leaky', 'reversed', 'shortCE', 'shortDS', 'bridge', 'touch', 'stuck']);
/** Internal resistance of the circuit's sources (Ω): a battery or bench supply, and a signal source (a phone
 *  output or a function generator's 50 Ω). The library simulates them as ideal, which is right for the good
 *  circuit; but a short or a bridge across an ideal source changes nothing, where a real one pulls the rail or
 *  the signal down. Faults that add a low resistance therefore see the sources with these resistances. */
const R_SUPPLY = 0.5, R_SIGNAL = 50;
function sourceResistance(M) {
  for (const u of M.units) {
    if (u.partType !== 'CONN' || u.type !== 'V' || u.removed) continue;
    const signal = u.props.wave === 'sine' || u.props.wave === 'pulse';
    // the + terminal (of a dual supply's negative half, the − terminal: its pins are common, −rail)
    const part = M.c.parts.find(p => p.ref === u.ref) || {};
    const i = (part.sim || {}).dual !== undefined && u.key === u.ref + 'N' ? 1 : 0;
    const outer = labelOf(M, u, i), inner = `${u.key}:rs`;
    u.internal[i] = inner;
    M.extras.push({ key: `XRS_${u.key}`, type: 'R', props: { value: String(signal ? R_SIGNAL : R_SUPPLY) }, labels: [inner, outer] });
  }
  return M;
}

/** Apply a fault to a copy of a model. */
function inject(M0, f) {
  const M = cloneModel(M0);
  const units = M.units.filter(u => u.ref === f.ref && (!f.unit || u.key === f.unit));
  const u = units[0];
  const L = (uu, i) => labelOf(M, uu, i);
  const idx = (uu, name) => uu.pinName.indexOf(name);
  const extra = (key, value, a, b) => M.extras.push({ key, type: 'R', props: { value: String(value) }, labels: [a, b] });
  const isolate = (uu, i, why) => { uu.internal[i] = `${uu.ref}:${why}`; };
  // a part a scripted event changes (a sensor, a button) must not hand its name to the wire that replaces it
  const scripted = key => ((M.c.analysis || {}).events || []).some(e => e.part === key);
  if (LOW_OHM.has(f.kind)) sourceResistance(M);
  switch (f.kind) {
    case 'open':
      if (u.type === 'POT') isolate(u, 1, 'open');
      else if (u.type === 'OPTO') isolate(u, idx(u, 'A'), 'open');      // the LED inside
      else if (u.type === 'RELAY') isolate(u, idx(u, 'L1'), 'open');    // the coil
      else u.removed = true;
      break;
    case 'short': u.removed = true; extra(scripted(u.key) ? 'XSHORT' : u.key, '0.05', L(u, 0), L(u, 1)); break;
    case 'stuck': { const com = L(u, idx(u, 'COM')); isolate(u, idx(u, 'COM'), 'com'); extra('XWELD', '0.05', com, L(u, idx(u, 'NO'))); break; }
    case 'high': u.props.value = scaleValue(u.props.value, 10); break;
    case 'low': u.props.value = scaleValue(u.props.value, 0.1); break;
    case 'leaky': extra('XLEAK', '2.2k', L(u, 0), L(u, 1)); break;
    case 'dry': { const a = L(u, 0); u.props.value = scaleValue(u.props.value, 0.1); u.internal[0] = `${u.ref}:esr`; extra('XESR', '22', a, `${u.ref}:esr`); break; }
    case 'reversed':
      if (u.type === 'C') { u.removed = true; extra(u.key, '150', L(u, 0), L(u, 1)); }   // a reversed electrolytic conducts
      else { const a = L(u, 0), b = L(u, 1); u.internal[0] = b; u.internal[1] = a; }
      break;
    case 'openB': isolate(u, idx(u, 'B'), 'base'); break;
    case 'shortCE': extra('XCE', '0.5', L(u, idx(u, 'C')), L(u, idx(u, 'E'))); break;
    case 'openG': isolate(u, idx(u, 'G'), 'gate'); break;
    case 'shortDS': extra('XDS', '0.5', L(u, idx(u, 'D')), L(u, idx(u, 'S'))); break;
    case 'deadOut': {
      const oi = u.pinName.findIndex(n => /^OUT/.test(n));
      const outLabel = L(u, oi);
      isolate(u, oi, 'out');
      // stuck low: an internal short to the chip's ground / negative supply pin
      const lowName = u.type === 'NE555' ? 'GND' : u.type === 'LM386' ? 'GND' : 'V-';
      const li = u.pinName.indexOf(lowName);
      extra('XDEAD', u.type === 'NE555' ? '10' : '50', outLabel, li >= 0 ? L(u, li) : M.ground);
      break;
    }
    case 'deadReg': isolate(u, idx(u, 'OUT'), 'out'); break;
    case 'wiper': isolate(u, 1, 'wiper'); break;
    case 'dead': u.props.dc = '0'; break;
    case 'flat': { u.props.dc = String(EN().parse(u.props.dc) * 0.6); const a = L(u, 0); u.internal[0] = `${u.ref}:rint`; extra('XRINT', '20', `${u.ref}:rint`, a); break; }
    case 'nosignal': { const v0 = u.props.wave === 'sine' ? u.props.vo : u.props.v1; u.props.wave = 'dc'; u.props.dc = String(v0 ?? 0); break; }
    case 'bridge': case 'touch': extra('XBRIDGE', '0.02', f.nets[0], f.nets[1]); break;
    case 'track': case 'jumper': for (const p of f.pins) M.pad[p] = `${f.net}~cut`; break;
    default: throw new Error('unknown fault ' + f.kind);
  }
  return M;
}

// ================================================================== comparing the good and the faulty circuit
const differs = (a, b, abs = 0.05, rel = 0.03) => Math.abs(a - b) > abs + rel * Math.max(Math.abs(a), Math.abs(b));
/** The labels of the good circuit's nets (one reading per net) and every pad. */
const padList = c => c.parts.flatMap(p => CL.pinsOf(p).map(pin => `${p.ref}.${pin}`)).filter(p => CL.pinNets(c)[p] !== undefined);
/** Is a reading a varying signal (more than 0.2 V peak to peak)? */
const osc = x => x.pp > 0.2;
/** Did a signal start or stop varying? Only when its swing really changed: a 0.1 V-peak input sits right on the
 *  0.2 V p-p line, and rounding alone must not turn it from "steady" into "oscillating". */
const swingChanged = (a, b) => osc(a) !== osc(b) && differs(a.pp, b.pp, 0.1, 0.1);
/** Pads whose readings differ between the good and faulty simulations: [{ pin, good, bad }]. */
function padDiffs(good, bad) {
  const out = [];
  for (const pin of padList(good.M.c)) {
    const a = statsOf(good, good.M.pad[pin]), b = statsOf(bad, bad.M.pad[pin]);
    const fd = (osc(a) && osc(b) && isFinite(a.freq) && isFinite(b.freq) && Math.abs(a.freq - b.freq) > 0.05 * a.freq);
    const ph = phasesDiffer(good, bad, good.M.pad[pin], bad.M.pad[pin]);
    if (differs(a.avg, b.avg) || differs(a.pp, b.pp, 0.1, 0.1) || fd || ph) out.push({ pin, good: a, bad: b, ...(ph ? { phase: ph } : {}) });
  }
  return out;
}
/**
 * A circuit driven by scripted events (a button pressed, the light changing) reads its DC point on the meter,
 * but a fault may only show once the events happen — a button that never makes contact. Compare the voltage at
 * the end of each stretch between events: → { t, good, bad } for the first that differs, or null.
 */
function phasesDiffer(good, bad, la, lb) {
  if (!good.events || !good.tran || !bad.tran) return null;
  const marks = eventMarks(good);
  for (const t of marks) { const g = valueBefore(good, la, t), b = valueBefore(bad, lb, t); if (differs(g, b, 0.1, 0.05)) return { t, good: g, bad: b }; }
  return null;
}
/** What a circuit's scripted events do, in a few words: "SW1 has been pressed", "the light has changed". */
function eventWhat(c) {
  const parts = [...new Set(((c.analysis || {}).events || []).map(e => e.part))];
  const typeOf = ref => (c.parts.find(q => q.ref === ref) || {}).type;
  const list = refs => (refs.length > 1 ? `${refs.slice(0, -1).join(', ')} and ${refs[refs.length - 1]} have` : `${refs[0]} has`);
  const pressed = parts.filter(r => typeOf(r) === 'PUSH'), turned = parts.filter(r => typeOf(r) === 'POT');
  const what = [];
  if (pressed.length) what.push(`${list(pressed)} been pressed`);
  if (turned.length) what.push(`${list(turned)} been turned`);
  if (parts.some(r => typeOf(r) === 'LDR')) what.push('the light has changed');
  if (parts.some(r => typeOf(r) === 'NTC')) what.push('the temperature has changed');
  const other = parts.filter(r => !['PUSH', 'POT', 'LDR', 'NTC'].includes(typeOf(r)));
  if (other.length) what.push(`${list(other)} changed`);
  return what.join(' and ') || 'the test has run';
}
/** The end of each stretch between a circuit's scripted events, and the end of the run. */
function eventMarks(r) {
  const T = r.tran.t, tEnd = T[T.length - 1];
  return [...new Set(((r.M.c.analysis || {}).events || []).map(e => +e.t).filter(t => t > 0 && t < tEnd))].sort((x, y) => x - y).concat([tEnd]);
}
/** A label's voltage at the last sample before time t. */
function valueBefore(r, label, t) {
  const n = r.nodeOf(label);
  if (!(n > 0)) return 0;
  const tt = r.tran.t;
  let lo = 0, hi = tt.length - 1;
  if (tt[hi] < t * (1 - 1e-9)) return r.tran.v[hi][n - 1];
  while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (tt[mid] < t * (1 - 1e-9)) lo = mid; else hi = mid - 1; }
  return r.tran.v[lo][n - 1];
}
/**
 * The largest difference in volts between the good and the faulty simulation at any pad: the DC operating point
 * and the whole transient run (compared on the good run's time grid, nearest earlier sample). The fault's
 * readings and symptoms come from averages and swings; this is the plain check that the circuit really behaves
 * differently, so a reading that only crosses a threshold by rounding is never taken for a fault.
 */
function rawDifference(good, bad) {
  const c = good.M.c, va = (r, n) => (n > 0 ? r.op.x[n - 1] : 0);
  const at = (r, n, i) => (n > 0 ? r.tran.v[i][n - 1] : 0);
  // the faulty run's sample index for each of the good run's samples
  let map = null;
  if (good.tran && bad.tran) {
    const ta = good.tran.t, tb = bad.tran.t;
    map = new Int32Array(ta.length);
    for (let i = 0, j = 0; i < ta.length; i++) { while (j < tb.length - 1 && tb[j + 1] <= ta[i]) j++; map[i] = j; }
  }
  let worst = 0;
  const seen = new Set();
  for (const pin of padList(c)) {
    const na = good.nodeOf(good.M.pad[pin]), nb = bad.nodeOf(bad.M.pad[pin]);
    const key = na + ':' + nb;
    if (seen.has(key)) continue;
    seen.add(key);
    worst = Math.max(worst, Math.abs(va(good, na) - va(bad, nb)));
    if (map) for (let i = 0; i < map.length; i++) { const d = Math.abs(at(good, na, i) - at(bad, nb, map[i])); if (d > worst) worst = d; }
  }
  return worst;
}
/** A fault is offered only when the circuit's voltages move by more than this somewhere. */
const RAW_MIN = 0.1;
/** LED brightness: the average and peak current through each LED. */
function ledState(r) {
  const out = {};
  for (const u of r.M.units) if (u.type === 'LED') {
    let avg = 0, peak = 0, flash = NaN;
    if (u.removed) { out[u.ref] = { avg: 0, peak: 0, flash: NaN }; continue; }
    if (r.tran && !r.events) {
      const I = r.tran.i[u.key] || [], T = r.tran.t, t0 = T[T.length - 1] * 0.5;
      const v = [], tt = [];
      I.forEach((x, i) => { if (T[i] >= t0) { v.push(Math.max(0, x)); tt.push(T[i]); } });
      let s = 0; for (let i = 1; i < v.length; i++) s += (v[i] + v[i - 1]) / 2 * (tt[i] - tt[i - 1]);
      avg = s / (tt[tt.length - 1] - tt[0]); const [vmin, vmax] = extent(v); peak = vmax;
      if (peak - vmin > 1e-3) flash = CL.frequency({ t: tt, v });
    } else { avg = peak = Math.max(0, CS().SIM.currents(r.net, r.op.x, { mode: 'dc' })[u.key] || 0); }
    out[u.ref] = { avg, peak, flash };
  }
  return out;
}
/** What the user would notice: [{ text, kind }] from the LEDs, the circuit's probes and its expectations. */
function symptoms(good, bad) {
  const c = good.M.c, out = [];
  const lg = ledState(good), lb = ledState(bad);
  for (const ref of Object.keys(lg)) {
    const a = lg[ref], b = lb[ref];
    const on = x => x.peak > 0.5e-3, flashes = x => isFinite(x.flash);
    if (!on(a)) { if (on(b)) out.push({ kind: 'led', text: `the LED ${ref} lights when it should be off` }); continue; }
    if (!on(b)) { out.push({ kind: 'led', text: `the LED ${ref} doesn't light` }); continue; }
    if (flashes(a) && !flashes(b)) { out.push({ kind: 'led', text: `the LED ${ref} stays on instead of ${a.flash < 30 ? 'flashing' : 'switching'}` }); continue; }
    if (!flashes(a) && flashes(b) && b.flash < 30) { out.push({ kind: 'led', text: `the LED ${ref} flickers` }); continue; }
    if (flashes(a) && flashes(b) && Math.abs(b.flash - a.flash) > 0.1 * a.flash) {
      out.push({ kind: 'led', text: a.flash < 30 ? `the LED ${ref} flashes too ${b.flash > a.flash ? 'fast' : 'slowly'} (${fmt(b.flash, 'Hz', 2)} instead of ${fmt(a.flash, 'Hz', 2)})${b.flash > 25 ? ' — it looks steadily on' : ''}` : `the LED ${ref} switches at the wrong rate` });
      continue;
    }
    if (b.avg < 0.5 * a.avg) out.push({ kind: 'led', text: `the LED ${ref} is dim` });
    else if (b.avg > 1.6 * a.avg) out.push({ kind: 'led', text: `the LED ${ref} is much brighter than it should be` });
  }
  for (const pr of c.probes || []) {
    const label = pr.at ? null : pr.net;
    const a = statsOf(good, label ?? good.M.pad[pr.at]), b = statsOf(bad, label ?? bad.M.pad[pr.at]);
    let t = null;
    if (osc(a) && !osc(b) && swingChanged(a, b)) t = `the ${pr.name} signal is stuck at ${fmt(b.avg, 'V')}`;
    else if (!osc(a) && osc(b) && swingChanged(a, b)) t = `the ${pr.name} signal ${isFinite(b.freq) ? `oscillates (${fmt(b.freq, 'Hz', 2)})` : 'wanders'} when it should be steady`;
    else if (osc(a) && isFinite(a.freq) && isFinite(b.freq) && Math.abs(b.freq - a.freq) > 0.05 * a.freq) t = `the ${pr.name} signal runs too ${b.freq > a.freq ? 'fast' : 'slow'}: ${fmt(b.freq, 'Hz', 3)} instead of ${fmt(a.freq, 'Hz', 3)}`;
    else if (a.pp > 0.2 && differs(a.pp, b.pp, 0.1, 0.15)) t = `the ${pr.name} signal swings ${fmt(b.pp, 'V')} peak to peak instead of ${fmt(a.pp, 'V')}`;
    else if (differs(a.avg, b.avg, 0.1, 0.05)) t = `the ${pr.name} reads ${fmt(b.avg, 'V')} instead of ${fmt(a.avg, 'V')}`;
    else { const ph = phasesDiffer(good, bad, label ?? good.M.pad[pr.at], label ?? bad.M.pad[pr.at]); if (ph) t = `the ${pr.name} reads ${fmt(ph.bad, 'V')} instead of ${fmt(ph.good, 'V')} ${fmt(ph.t, 's')} into the test (once ${eventWhat(c)})`; }
    if (t) out.push({ kind: 'probe', text: t });
  }
  const fake = r => ({ net: r.net, op: r.op, tran: r.tran, ac: r.ac });
  let cg = [], cb = [];
  try { cg = CL.checks({ expect: c.expect }, fake(good)); cb = CL.checks({ expect: c.expect }, fake(bad)); } catch (e) { /* none */ }
  cb.forEach((e, i) => {
    if (e.ok || !cg[i] || !cg[i].ok) return;
    out.push({ kind: 'expect', text: `${e.why}: expected ${fmtExpect(e, e.value)}, now ${isFinite(e.got) ? fmtExpect(e, e.got) : 'nothing (no signal)'}` });
  });
  return out;
}
const fmtExpect = (e, v) => (e.what === 'duty' ? `${(v * 100).toFixed(0)} %` : e.what === 'gain' ? `${v.toPrecision(3)}×` : fmt(v, CL.UNIT[e.what] || '', 3));

const goodCache = new Map();
/** The good circuit's model and simulation (cached by circuit id). */
function goodSim(c) {
  if (!goodCache.has(c.id)) { const M = model(c); goodCache.set(c.id, { M, r: simulate(M) }); }
  return goodCache.get(c.id);
}
/**
 * Simulate a fault and judge it: → { ok, fault, M, r, diffs, symptoms, error }. ok means it is offered: the
 * simulation runs, the readings differ from the good circuit's somewhere, and it shows a symptom.
 */
function evaluate(c, f) {
  const G = goodSim(c);
  let M, r;
  try { M = inject(G.M, f); r = simulate(M, { maxPoints: FAULT_POINTS * (+((c.analysis || {}).points) || 1000) + 2000 }); } catch (e) { return { ok: false, fault: f, error: e.message, diffs: [], symptoms: [] }; }
  // a fault that does not really move any voltage is invisible, whatever the readings' thresholds say
  const raw = rawDifference(G.r, r);
  const diffs = raw > RAW_MIN ? padDiffs(G.r, r) : [], sy = diffs.length ? symptoms(G.r, r) : [];
  return { ok: diffs.length > 0 && sy.length > 0, fault: f, M, r, diffs, symptoms: sy, raw, invisible: diffs.length === 0 };
}

// ================================================================== a game
/** A tiny seeded random (mulberry32) so a game can be replayed from its seed. */
function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
/**
 * Start a game: o = { circuit (id) | level (1–3), build, seed, fault (id, optional) } → game
 * { c, build, fault, M, r, good, symptoms, diffs, seed }.
 */
function newGame(o = {}) {
  const rand = rng(o.seed ?? Math.floor(Math.random() * 2 ** 31));
  const build = o.build || 'pcb', level = o.level || 2;
  let pool = o.circuit ? [CL.get(o.circuit)].filter(Boolean) : CL.list().filter(c => (c.level || 1) <= Math.max(level, 1) + 1 && (c.level || 1) >= level - 1);
  if (!pool.length) pool = CL.list();
  for (let tries = 0; tries < 40; tries++) {
    const c = pool[Math.floor(rand() * pool.length)];
    let fs = faults(c, { build, layouts: o.layouts && o.layouts[c.id] });
    if (o.fault) fs = fs.filter(f => f.id === o.fault);
    else if (!o.circuit || tries < 20) { const lv = fs.filter(f => f.level <= level && f.level >= (level === 3 ? 2 : 1)); if (lv.length) fs = lv; }
    while (fs.length) {
      const i = Math.floor(rand() * fs.length), f = fs.splice(i, 1)[0];
      const ev = evaluate(c, f);
      if (ev.ok) return { c, build, fault: f, M: ev.M, r: ev.r, good: goodSim(c), symptoms: ev.symptoms, diffs: ev.diffs, seed: o.seed };
    }
    if (o.fault) break;
  }
  throw new Error('no visible fault found');
}
/** The symptom the customer reports (the first one or two noticed). */
const complaint = g => g.symptoms.slice(0, 2).map(s => s.text).join('; and ');

/** Is a diagnosis right? guess = { ref, kind, nets?, net? } */
function judge(g, guess) {
  const f = g.fault;
  if (guess.ref !== f.ref) return { ok: false, part: false };
  const same = (a, b) => a === b || (a === 'bridge' && b === 'touch') || (a === 'touch' && b === 'bridge') || (a === 'track' && b === 'jumper') || (a === 'jumper' && b === 'track');
  if (!same(guess.kind, f.kind)) return { ok: false, part: true };
  if (f.nets) return { ok: !!guess.nets && guess.nets.slice().sort().join('|') === f.nets.join('|'), part: true };
  if (f.net) return { ok: guess.net === f.net, part: true };
  if (f.unit && guess.unit && guess.unit !== f.unit) return { ok: false, part: true };
  return { ok: true, part: true };
}

// ================================================================== scoring and progress
const PAR = 3;
/** Points for a solved game: 1000 at par (3 time units) or less, 8 % off for each unit over, 40 % off per wrong
 *  diagnosis; practice scores half, teach-me nothing; an unsolved game scores 0. */
function score({ time, wrong = 0, mode = 'challenge', solved = true }) {
  if (!solved || mode === 'teach') return 0;
  const s = 1000 * Math.pow(0.92, Math.max(0, time - PAR)) * Math.pow(0.6, wrong) * (mode === 'practice' ? 0.5 : 1);
  return Math.round(s);
}
const emptyProgress = () => ({ played: 0, solved: 0, probes: 0, time: 0, points: 0, byCircuit: {}, byKind: {}, history: [] });
/** Add one finished game to the progress record (pure). result = { circuit, kind, solved, probes, time, points, mode } */
function record(p0, res) {
  const p = JSON.parse(JSON.stringify(p0 || emptyProgress()));
  p.played++;
  if (res.solved) { p.solved++; p.probes += res.probes; p.time += res.time; p.points += res.points; }
  const bc = p.byCircuit[res.circuit] ||= { played: 0, solved: 0, best: 0 };
  bc.played++; if (res.solved) { bc.solved++; bc.best = Math.max(bc.best, res.points); }
  const bk = p.byKind[res.kind] ||= { played: 0, solved: 0 };
  bk.played++; if (res.solved) bk.solved++;
  p.history.unshift({ circuit: res.circuit, kind: res.kind, solved: res.solved, probes: res.probes, points: res.points, mode: res.mode, at: res.at || 0 });
  p.history = p.history.slice(0, 30);
  return p;
}
const averageProbes = p => (p && p.solved ? p.probes / p.solved : 0);

// ================================================================== explanation
/** Nets in the order an expert follows them: from the supply / input outwards (breadth first through parts). */
function netOrder(c) {
  const pn = CL.pinNets(c), byPart = new Map();
  for (const [pin, net] of Object.entries(pn)) { const ref = CL.splitPin(pin)[0]; if (!byPart.has(ref)) byPart.set(ref, new Set()); byPart.get(ref).add(net); }
  const gnd = c.ground || 'GND';
  const starts = c.parts.filter(p => p.type === 'CONN' && p.sim && (p.sim.dc !== undefined || p.sim.dual !== undefined || p.sim.sine || p.sim.pulse)).flatMap(p => CL.pinsOf(p).map(pin => pn[`${p.ref}.${pin}`])).filter(n => n && n !== gnd);
  const order = [], seen = new Set([gnd]);
  let q = [...new Set(starts)];
  q.forEach(n => seen.add(n));
  while (q.length) {
    const n = q.shift(); order.push(n);
    for (const [, nets] of byPart) if (nets.has(n)) for (const m of nets) if (!seen.has(m)) { seen.add(m); q.push(m); }
  }
  for (const n of Object.keys(c.nets)) if (!seen.has(n)) order.push(n);
  return order;
}
/** The expected voltages of the good circuit, net by net (and the faulty circuit's alongside). */
function voltageTable(g) {
  const c = g.c;
  return netOrder(c).concat(c.ground || 'GND').filter((n, i, a) => a.indexOf(n) === i).map(net => {
    const a = statsOf(g.good.r, net);
    const pins = c.nets[net];
    const b = pins.map(p => statsOf(g.r, g.M.pad[p]));
    const split = new Set(pins.map(p => g.M.pad[p])).size > 1;
    return { net, pins, good: a, bad: b[0], badAll: b, split, wrong: b.some(x => differs(a.avg, x.avg) || differs(a.pp, x.pp, 0.1, 0.1) || (isFinite(a.freq) !== isFinite(x.freq)) || (isFinite(a.freq) && Math.abs(x.freq - a.freq) > 0.05 * a.freq)) };
  });
}
/** The expert's reasoning path for this game, as text steps (with the real numbers). */
function expertPath(g) {
  const c = g.c, f = g.fault, steps = [];
  const v = (r, label) => statsOf(r, label);
  // 1. the supplies
  const sup = c.parts.filter(p => p.type === 'CONN' && p.sim && (p.sim.dc !== undefined || p.sim.dual !== undefined));
  for (const p of sup) {
    const pins = CL.pinsOf(p), plus = `${p.ref}.${pins[0]}`, minus = `${p.ref}.${pins[pins.length - 1]}`;
    const a = volts(g.good.r, plus, minus), b = volts(g.r, plus, minus);
    steps.push(`Check the supply first: across ${p.ref} (${pinLabel(c, plus)} to ${pinLabel(c, minus)}) should read ${fmt(a, 'V')}; it reads ${fmt(b, 'V')}${differs(a, b) ? ' — the supply itself is wrong, so look there before anything else.' : ' — fine, so the fault is in the circuit.'}`);
  }
  // 2. half-split along the nets
  const table = voltageTable(g), order = table.filter(t => t.net !== (c.ground || 'GND'));
  if (order.length > 2) {
    const mid = order[Math.floor(order.length / 2)];
    steps.push(`Half-split: of the ${order.length} nets from the supply or input to the far end, measure the middle one first — ${mid.net} (expected ${fmt(mid.good.avg, 'V')}, here ${fmt(mid.bad.avg, 'V')}). ${mid.wrong ? 'It is wrong, so the fault is at or before it.' : 'It is right, so the fault lies beyond it.'} Each reading halves what is left.`);
  }
  const bad = order.filter(t => t.wrong);
  if (bad.length) {
    const badSet = new Set(bad.map(t => t.net));
    const touches = p => new Set(CL.pinsOf(p).map(pin => CL.pinNets(c)[`${p.ref}.${pin}`]).filter(n => badSet.has(n))).size;
    let sus = c.parts.filter(p => touches(p) >= 2).map(p => p.ref);
    if (!sus.length) sus = c.parts.filter(p => touches(p) >= 1).map(p => p.ref);
    const first = bad[0];
    steps.push(`Compare with the expected voltages: ${bad.length === 1 ? `only ${first.net} reads wrong` : `${bad.map(t => t.net).join(', ')} read wrong`} — following the circuit from the supply, ${first.net} first (expected ${fmtStat(first.good)}, measured ${fmtStat(first.bad)}${first.split ? '; its pins do not even agree with each other, so the net itself is broken' : ''}). A fault sits at the border between right and wrong readings, so the suspects are the parts on the wrong nets${sus.length && bad.length > 1 ? ', above all those that touch more than one of them' : ''}: ${sus.join(', ')}.`);
  } else steps.push('Every net reads its expected DC voltage, so the fault shows only in a waveform or with the power off — use the scope and the ohms range.');
  // 3. confirm with the power off, by fault
  const conf = confirmStep(g);
  if (conf) steps.push(conf);
  steps.push(`So: ${f.desc}.`);
  return steps;
}
const fmtStat = s => (s.pp > 0.2 ? `${fmt(s.min, 'V')} … ${fmt(s.max, 'V')}${isFinite(s.freq) ? ' at ' + fmt(s.freq, 'Hz') : ''}` : fmt(s.avg, 'V'));
function confirmStep(g) {
  const c = g.c, f = g.fault, p = c.parts.find(q => q.ref === f.ref);
  const pins = p ? CL.pinsOf(p) : [];
  const pr = i => `${f.ref}.${pins[i]}`;
  const ohm = (M, a, b) => { const R = resistance(M, a, b); return isFinite(R) ? fmt(R, 'Ω') : 'OL'; };
  const dio = (M, a, b) => { const V = diodeTest(M, a, b); return isFinite(V) ? fmt(V, 'V') : 'OL'; };
  try {
    if (['bridge', 'touch'].includes(f.kind)) return `Confirm with the power off: continuity between ${pinLabel(c, f.pins[0])} and ${pinLabel(c, f.pins[1])} should read ${ohm(g.good.M, f.pins[0], f.pins[1])}; it reads ${ohm(g.M, f.pins[0], f.pins[1])} — two nets that should be separate are joined. Look closely at the neighbouring pads with a loupe.`;
    if (['track', 'jumper'].includes(f.kind)) { const other = c.nets[f.net].find(q => !f.pins.includes(q)); return `Confirm with the power off: continuity from ${pinLabel(c, f.pins[0])} to ${pinLabel(c, other)} (both on ${f.net}) should beep (${ohm(g.good.M, f.pins[0], other)}); it reads ${ohm(g.M, f.pins[0], other)}. The net is broken between them.`; }
    if (!p) return null;
    if (p.type === 'R' || p.type === 'POT') return `Confirm with the power off: ${f.ref} measured in circuit should read ${ohm(g.good.M, pr(0), pr(pins.length - 1))}; it reads ${ohm(g.M, pr(0), pr(pins.length - 1))}. (In circuit, parallel paths can pull a reading down — lift one leg if in doubt.)`;
    if (['D', 'LED', 'ZD'].includes(p.type)) return `Confirm with the power off on the diode range: red on ${pinLabel(c, `${f.ref}.A`)}, black on ${pinLabel(c, `${f.ref}.K`)} should read ${dio(g.good.M, `${f.ref}.A`, `${f.ref}.K`)} and reversed ${dio(g.good.M, `${f.ref}.K`, `${f.ref}.A`)}; here ${dio(g.M, `${f.ref}.A`, `${f.ref}.K`)} and ${dio(g.M, `${f.ref}.K`, `${f.ref}.A`)}.`;
    if (['NPN', 'PNP'].includes(p.type)) { const [a, b] = p.type === 'NPN' ? [`${f.ref}.B`, `${f.ref}.E`] : [`${f.ref}.E`, `${f.ref}.B`]; return `Confirm with the power off on the diode range: the base–emitter junction (${pinLabel(c, a)} to ${pinLabel(c, b)}) should read ${dio(g.good.M, a, b)}, collector to emitter ${ohm(g.good.M, `${f.ref}.C`, `${f.ref}.E`)}; here ${dio(g.M, a, b)} and ${ohm(g.M, `${f.ref}.C`, `${f.ref}.E`)}.`; }
    if (['NMOS', 'PMOS'].includes(p.type)) return `Confirm with the power off: drain to source should read ${ohm(g.good.M, `${f.ref}.D`, `${f.ref}.S`)}; here ${ohm(g.M, `${f.ref}.D`, `${f.ref}.S`)}. With power on, a gate that is driven but a drain that does not follow means the part.`;
    if (['C', 'CP'].includes(p.type)) return `A capacitor hides from a DC meter. ${f.kind === 'short' || f.kind === 'leaky' || f.kind === 'reversed' ? `With the power off it should read ${ohm(g.good.M, pr(0), pr(1))} across; it reads ${ohm(g.M, pr(0), pr(1))}.` : 'Its open circuit or lost capacitance shows as a wrong timing or a missing filter on the scope; the in-circuit resistances around it are all right, which leaves the capacitor. An ESR meter, or lifting one leg and checking it, confirms it.'}`;
    if (['NE555', 'OPAMP2', 'LM386'].includes(p.type)) return `The inputs and supply of ${f.ref} are right, but its output does not follow them: when every input is as expected and the output is not, the chip is the fault (after checking its supply pins and that nothing on the output is shorted — lift the output pin or the load to be sure).`;
    if (['REG78', 'LM317'].includes(p.type)) return `${f.ref}'s input is present but its output is not, and the output does not measure as a short to ground (${ohm(g.M, `${f.ref}.OUT`, c.nets[c.ground || 'GND'][0])} with the power off): the regulator is dead.`;
    if (p.type === 'CONN') return `Measure the supply at its own terminals, unloaded and loaded: a flat battery sags under load; a dead supply reads nothing at all.`;
  } catch (e) { return null; }
  return null;
}

// ================================================================== teach-me scenarios
// Each: a circuit, a fault, and the steps an expert takes. A step may name a measurement (taken for you); its
// text can use {r} (the reading here) and {g} (what the good circuit reads).
const SCENARIOS = [
  {
    id: 'led-backwards', title: 'The LED that never lights', circuit: 'led-resistor', build: 'pcb', fault: 'D1:reversed',
    steps: [
      { text: 'The complaint: the LED does not light. Before touching anything, the expert checks the supply — no supply, nothing else matters. Red on the battery +, black on −.', measure: { mode: 'volts', red: 'J1.+', black: 'J1.-' }, after: 'It reads {r} (it should be {g}). The battery is fine, so the fault is on the board.' },
      { text: 'Next, the voltage at the LED’s anode pad. A working red LED clamps it to about 1.9 V.', measure: { mode: 'volts', red: 'D1.A', black: 'J1.-' }, after: 'It reads {r}, where it should be {g}. The anode sits at the full supply, so no current is flowing through R1: if it were, R1 would drop some of the 9 V.' },
      { text: 'No current, yet a resistor that does not drop anything: either the path through the LED is open, or the LED is blocking. Power off, and switch to the diode range: red on the anode pad, black on the cathode pad.', measure: { mode: 'diode', red: 'D1.A', black: 'D1.K' }, after: 'It reads {r} — a good LED would show {g} in this direction.' },
      { text: 'Now the other way round: red on the cathode pad, black on the anode pad.', measure: { mode: 'diode', red: 'D1.K', black: 'D1.A' }, after: 'It reads {r}: the LED conducts from its cathode pad to its anode pad, so it is in backwards. Check the flat on the rim — it marks the cathode — and the longer leg, the anode.' },
    ],
  },
  {
    id: 'bjt-open-base', title: 'The switch that does not switch', circuit: 'bjt-led-switch', build: 'pcb', fault: 'Q1:openB',
    steps: [
      { text: 'The complaint: the LED never lights, though the microcontroller is toggling its pin. Supply first: red on J1 +, black on −.', measure: { mode: 'volts', red: 'J1.+', black: 'J1.-' }, after: 'It reads {r} (expected {g}). Good.' },
      { text: 'Is the input arriving? It is a square wave, so a DC meter would only show its average — the scope tells more. Scope on the input pin.', measure: { mode: 'scope', red: 'J2.IN', black: 'J2.GND' }, after: 'The scope shows {r}. The 3.3 V square wave is there, so the fault is between the input and the LED.' },
      { text: 'Half-split: the base is in the middle of the chain (input → R1 → base → transistor → LED). Scope on Q1’s base.', measure: { mode: 'scope', red: 'Q1.B', black: 'J1.-' }, after: 'The base swings {r}. A working base–emitter junction clamps the base to about 0.7 V ({g}); here it follows the R1–R2 divider all the way to 3 V. The junction is not conducting.' },
      { text: 'Confirm with the power off: diode range, red on the base, black on the emitter.', measure: { mode: 'diode', red: 'Q1.B', black: 'Q1.E' }, after: 'It reads {r}; a good 2N3904 shows {g}. The base–emitter junction is open: the transistor is dead (or its base lead is not soldered).' },
    ],
  },
  {
    id: '555-dry-cap', title: 'The flasher that flickers', circuit: '555-astable-led', build: 'pcb', fault: 'C1:dry',
    steps: [
      { text: 'The complaint: the flasher used to blink about once a second; now the LED looks steadily on, a little dim. Supply first, across the battery.', measure: { mode: 'volts', red: 'J1.+', black: 'J1.-' }, after: 'It reads {r} (expected {g}). Fine.' },
      { text: 'The 555 is the heart of it: scope its output, pin 3.', measure: { mode: 'scope', red: 'U1.OUT', black: 'U1.GND' }, after: 'The output shows {r}; it should be {g}. It is oscillating — far too fast. The 555 itself works; its timing is wrong.' },
      { text: 'The timing comes from R1, R2 and C1. The capacitor voltage (pins 2 and 6) should swing between ⅓ and ⅔ of the supply. Scope it.', measure: { mode: 'scope', red: 'U1.THR', black: 'U1.GND' }, after: 'It swings {r} — the thresholds are right ({g}), so the chip’s comparators are fine. The RC time constant is wrong.' },
      { text: 'Power off and measure the timing resistors in circuit. R1 first.', measure: { mode: 'ohms', red: 'R1.1', black: 'R1.2' }, after: 'R1 reads {r} (expected {g}).' },
      { text: 'Then R2.', measure: { mode: 'ohms', red: 'R2.1', black: 'R2.2' }, after: 'R2 reads {r} (expected {g}). Both resistors are right, so the capacitor is the suspect — and an old electrolytic that has lost most of its capacitance (it dries out) is a classic. An ESR meter would show its high ESR; replace C1.' },
    ],
  },
];
/** Start a teach-me scenario as a game. */
function scenarioGame(id) {
  const s = SCENARIOS.find(x => x.id === id);
  if (!s || !CL.get(s.circuit)) return null;
  const g = newGame({ circuit: s.circuit, build: s.build, fault: s.fault, seed: 1 });
  return { ...g, scenario: s };
}
/** The text of a step's reading: { r, g }. */
function stepReadings(g, step) {
  if (!step.measure) return null;
  const bad = measure(g, step.measure), good = measure(g.good, step.measure);
  return { r: bad.text, g: good.text, bad, good };
}

const API = {
  model, cloneModel, labelOf, circuitSchematic, simulate, traceOf, statsOf, volts, resistiveEdges, networkResistance, resistance, diodeTest, continuity,
  measure, COST, MODES, KINDS, PART_KINDS, BOARD_KINDS, BOARD, faults, inject, evaluate, padDiffs, rawDifference, RAW_MIN, sourceResistance, R_SUPPLY, R_SIGNAL, symptoms, ledState, goodSim, newGame, complaint, judge,
  pcbAdjacent, bbAdjacent, pcbBreaks, bbMissing, ADJ_MM, score, PAR, record, emptyProgress, averageProbes, netOrder, voltageTable, expertPath,
  SCENARIOS, scenarioGame, stepReadings, partName, pinLabel, padList, rng, OHMS_OL, CONT_OHMS,
  get CL() { return CL; },
};
if (isNode) module.exports = API;
else root.FaultFinder = API;
})(typeof self !== 'undefined' ? self : this);

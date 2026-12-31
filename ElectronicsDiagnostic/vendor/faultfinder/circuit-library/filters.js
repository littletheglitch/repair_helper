// Circuit library group: filters.
(function (root) {
'use strict';
const CL = typeof module !== 'undefined' && module.exports ? require('../circuit-library-core.js') : root.CircuitLibrary;
CL.group({ id: 'filters', title: 'Filters', order: 6, about: 'Circuits that pass some frequencies and reject others.' });

const R = 1600, C = 100e-9, FC = 1 / (2 * Math.PI * R * C);
const mag = f => 1 / Math.sqrt(1 + (f / FC) ** 2);
CL.add({
  id: 'rc-lowpass',
  group: 'filters',
  title: 'RC low-pass filter',
  summary: 'A 1.6 kΩ resistor and a 100 nF capacitor: −3 dB at 1 / (2πRC) ≈ 995 Hz, then −20 dB per decade.',
  tags: ['filter', 'low pass', 'rc', 'cutoff frequency', 'bode plot', 'first order'],
  level: 1,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['IN', 'GND'], value: 'Input', desc: 'signal generator: 1 V peak, 1 kHz', sim: { sine: { va: 1, freq: 1000 } } },
    { ref: 'R1', type: 'R', value: '1k6', mpn: 'MF0W4FF1601A50', lcsc: 'C18724217' },
    { ref: 'C1', type: 'C', value: '100n', mpn: 'CC1H104MC1FD3F6C10MF', lcsc: 'C254085' },
    { ref: 'J2', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a scope (10 MΩ probe)', sim: { r: '10meg' } },
  ],
  nets: { IN: ['J1.IN', 'R1.1'], OUT: ['R1.2', 'C1.1', 'J2.OUT'], GND: ['J1.GND', 'C1.2', 'J2.GND'] },
  explain: [
    'R1 and C1 form a voltage divider whose lower arm is the capacitor’s reactance, X_C = 1 / (2πfC). At low frequencies X_C is huge and the output follows the input; at high frequencies it is small and shorts the output to ground. The two arms are equal at the cutoff frequency f_c = 1 / (2πRC) = 1 / (2π × 1.6 kΩ × 100 nF) ≈ 995 Hz, where the output is 1/√2 (−3 dB) of the input and lags it by 45°.',
    'Above f_c the gain falls by 10× (−20 dB) per decade: about 0.1 at 10 kHz, 0.01 at 100 kHz — see the Bode plot. It is a first-order filter: one reactive part, one pole. Two in a row, or a Sallen–Key active stage, roll off twice as fast.',
    'The time constant τ = RC = 160 µs is the same thing in the time domain: a step at the input reaches 63 % at the output after τ. The filter’s output impedance is R1, so load it lightly (a 10 MΩ scope probe is fine; 1.6 kΩ would halve it).',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '5m', points: 2000, fstart: '10', fstop: '1meg', acin: 'J1', acout: 'out' },
  expect: [
    { what: 'gain', probe: 'out', f: FC, value: Math.SQRT1_2, tol: 0.02, why: '−3 dB at f_c' },
    { what: 'gain', probe: 'out', f: 100, value: mag(100), tol: 0.01, why: 'passband: almost 1' },
    { what: 'gain', probe: 'out', f: 10e3, value: mag(10e3), tol: 0.03, why: '−20 dB a decade above f_c' },
    { what: 'pp', probe: 'out', value: 2 * mag(1000), tol: 0.03, why: '1 kHz is just above f_c' },
  ],
  schematic: { J1: [0, 0, 1], R1: [4, -2, 0], C1: [8, 0, 1], J2: [12, 0, 1] },
  breadboard: { parts: { J1: ['a10', 'T-9'], R1: ['c10', 'c14'], C1: ['d14', 'd16'], J2: ['a14', 'T-15'] }, rails: { 'T-': 'GND' } },
  stripboard: { size: [10, 6], parts: { J1: ['A1', 'F1'], R1: ['A3', 'D3'], C1: ['D5', 'F5'], J2: ['D8', 'F8'] } },
  pcb: { size: [30.48, 15.24], parts: { J1: [3.81, 3.81, 0], R1: [7.62, 3.81, 0], C1: [21.59, 3.81, 270], J2: [26.67, 3.81, 0] } },
});
// ------------------------------------------------------------------ exact AC response for the expectations
// A small complex nodal solver: nodes 1…n, node 0 is ground, the input node 'in' is driven with 1 V.
// elems: [kind 'R' | 'C', node a, node b, value]. Returns |V(out)| at f — the same sum the simulator solves.
function acGain(nodes, elems, inNode, outNode, f) {
  const w = 2 * Math.PI * f, n = nodes.length, idx = new Map(nodes.map((k, i) => [k, i]));
  const A = Array.from({ length: n }, () => Array.from({ length: n }, () => [0, 0])), b = Array.from({ length: n }, () => [0, 0]);
  const stamp = (a, c, y) => {
    for (const [p, q, sg] of [[a, a, 1], [c, c, 1], [a, c, -1], [c, a, -1]]) {
      if (p === 0 || q === 0) continue;
      if (q === inNode) { if (p !== inNode) { b[idx.get(p)][0] -= sg * y[0]; b[idx.get(p)][1] -= sg * y[1]; } continue; }
      if (p === inNode) continue;
      A[idx.get(p)][idx.get(q)][0] += sg * y[0]; A[idx.get(p)][idx.get(q)][1] += sg * y[1];
    }
  };
  for (const [k, a, c, v] of elems) stamp(a, c, k === 'R' ? [1 / v, 0] : [0, w * v]);
  const i0 = idx.get(inNode); A[i0][i0] = [1, 0]; b[i0] = [1, 0];
  const mul = (x, y) => [x[0] * y[0] - x[1] * y[1], x[0] * y[1] + x[1] * y[0]], dv = (x, y) => { const d = y[0] ** 2 + y[1] ** 2; return [(x[0] * y[0] + x[1] * y[1]) / d, (x[1] * y[0] - x[0] * y[1]) / d]; };
  for (let i = 0; i < n; i++) for (let k = i + 1; k < n; k++) {
    const m = dv(A[k][i], A[i][i]);
    for (let j = i; j < n; j++) { const t = mul(m, A[i][j]); A[k][j] = [A[k][j][0] - t[0], A[k][j][1] - t[1]]; }
    const t = mul(m, b[i]); b[k] = [b[k][0] - t[0], b[k][1] - t[1]];
  }
  const x = [];
  for (let i = n - 1; i >= 0; i--) { let s = b[i]; for (let j = i + 1; j < n; j++) { const t = mul(A[i][j], x[j]); s = [s[0] - t[0], s[1] - t[1]]; } x[i] = dv(s, A[i][i]); }
  const o = x[idx.get(outNode)];
  return Math.hypot(o[0], o[1]);
}
/** |H| of a second-order section: K · (s/ω0)^m / (1 + s/(ω0 Q) + (s/ω0)²), m = 0 low-pass, 1 band-pass (scaled by 1/Q), 2 high-pass. */
function biquad(f, f0, Q, m) {
  const u = f / f0, re = 1 - u * u, im = u / Q, d = Math.hypot(re, im);
  return (m === 0 ? 1 : m === 1 ? u / Q : u * u) / d;
}
const fMinus3dB = (fn, lo, hi) => { for (let i = 0; i < 200; i++) { const m = Math.sqrt(lo * hi); if ((fn(m) > Math.SQRT1_2) === (fn(lo) > Math.SQRT1_2)) lo = m; else hi = m; } return Math.sqrt(lo * hi); };
// the ±9 V supply and decoupling shared by the active filters
const supply = { ref: 'J1', type: 'CONN', pins: ['+', '0', '-'], value: '±9V supply', desc: 'two 9 V batteries in series, the middle as 0 V, or a dual bench supply', sim: { dual: 9 } };
const decoupling = [
  { ref: 'C3', type: 'C', value: '100n', mpn: 'CC1H104MC1FD3F6C10MF', lcsc: 'C254085', desc: 'supply decoupling' },
  { ref: 'C4', type: 'C', value: '100n', mpn: 'CC1H104MC1FD3F6C10MF', lcsc: 'C254085', desc: 'supply decoupling' },
];

// ------------------------------------------------------------------ RC high-pass
CL.add({
  id: 'rc-highpass',
  group: 'filters',
  title: 'RC high-pass filter',
  summary: 'A 100 nF capacitor and a 1.6 kΩ resistor: −3 dB at 1 / (2πRC) ≈ 995 Hz, falling 20 dB per decade below it.',
  tags: ['filter', 'high pass', 'rc', 'cutoff frequency', 'bode plot', 'first order', 'dc blocking', 'coupling capacitor'],
  level: 1,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['IN', 'GND'], value: 'Input', desc: 'signal generator: 1 V peak, 1 kHz', sim: { sine: { va: 1, freq: 1000 } } },
    { ref: 'C1', type: 'C', value: '100n', mpn: 'CC1H104MC1FD3F6C10MF', lcsc: 'C254085' },
    { ref: 'R1', type: 'R', value: '1k6', mpn: 'MF0W4FF1601A50', lcsc: 'C18724217' },
    { ref: 'J2', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a scope (10 MΩ probe)', sim: { r: '10meg' } },
  ],
  nets: { IN: ['J1.IN', 'C1.1'], OUT: ['C1.2', 'R1.1', 'J2.OUT'], GND: ['J1.GND', 'R1.2', 'J2.GND'] },
  explain: [
    'Swap the resistor and the capacitor of the RC low-pass and it turns inside out. Now the capacitor is the upper arm of the divider: at high frequencies its reactance X_C = 1 / (2πfC) is tiny, so the output follows the input; at low frequencies it is huge and the resistor pulls the output to ground. The arms are equal at f_c = 1 / (2πRC) = 1 / (2π × 1.6 kΩ × 100 nF) ≈ 995 Hz, where the output is 1/√2 (−3 dB) of the input and leads it by 45°.',
    'Below f_c the gain falls 20 dB per decade: about 0.1 at 100 Hz and 0.01 at 10 Hz. At DC the capacitor is an open circuit, so the output sits at exactly 0 V whatever the input’s DC level — which is why every coupling capacitor between amplifier stages is really a high-pass filter, and why it must be big enough to put f_c well below the lowest frequency you care about (for audio, a few hertz).',
    'Pick R first from what drives and loads the filter (the source must drive R at high frequency, and the load must be much larger than R), then C = 1 / (2π R f_c).',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '5m', points: 2000, fstart: '10', fstop: '1meg', acin: 'J1', acout: 'out' },
  expect: [
    { what: 'gain', probe: 'out', f: 1000, value: 1 / Math.sqrt(1 + (FC / 1000) ** 2), tol: 0.02, why: 'about −3 dB at f_c' },
    { what: 'gain', probe: 'out', f: 100, value: 1 / Math.sqrt(1 + (FC / 100) ** 2), tol: 0.03, why: '−20 dB a decade below f_c' },
    { what: 'gain', probe: 'out', f: 100e3, value: 1, tol: 0.01, why: 'passband: 1' },
    { what: 'pp', probe: 'out', value: 2 / Math.sqrt(1 + (FC / 1000) ** 2), tol: 0.03, why: '1 kHz is just above f_c' },
  ],
  schematic: { J1: [0, 0, 1], C1: [4, -2, 0], R1: [8, 0, 1], J2: [12, 0, 1] },
  breadboard: { parts: { J1: ['a10', 'T-9'], C1: ['c10', 'c12'], R1: ['d12', 'd16'], J2: ['a12', 'T-13'] }, rails: { 'T-': 'GND' } },
  stripboard: { size: [10, 6], parts: { J1: ['A1', 'F1'], C1: ['A3', 'C3'], R1: ['C5', 'F5'], J2: ['C8', 'F8'] } },
  pcb: { size: [30.48, 20.32], parts: { J1: [3.81, 3.81, 0], C1: [8.89, 3.81, 0], R1: [16.51, 11.43, 0], J2: [26.67, 3.81, 0] } },
});

// ------------------------------------------------------------------ RC band-pass
const BP = { C1: 100e-9, R1: 15e3, R2: 150e3, C2: 100e-12, RL: 10e6 };
const bpGain = f => acGain(['in', 'a', 'o'], [['C', 'in', 'a', BP.C1], ['R', 'a', 0, BP.R1], ['R', 'a', 'o', BP.R2], ['C', 'o', 0, BP.C2], ['R', 'o', 0, BP.RL]], 'in', 'o', f);
const BP_LO = fMinus3dB(f => bpGain(f) / bpGain(1000), 1, 1000), BP_HI = fMinus3dB(f => bpGain(f) / bpGain(1000), 1000, 1e6);
CL.add({
  id: 'rc-bandpass',
  group: 'filters',
  title: 'RC band-pass filter',
  summary: `A high-pass at 106 Hz followed by a low-pass at 10.6 kHz: a passive band-pass that keeps the voice band, −3 dB at about ${Math.round(BP_LO)} Hz and ${(BP_HI / 1000).toFixed(1)} kHz.`,
  tags: ['filter', 'band pass', 'rc', 'cutoff frequency', 'bode plot', 'passive', 'loading'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['IN', 'GND'], value: 'Input', desc: 'signal generator: 1 V peak, 1 kHz', sim: { sine: { va: 1, freq: 1000 } } },
    { ref: 'C1', type: 'C', value: '100n', mpn: 'CC1H104MC1FD3F6C10MF', lcsc: 'C254085' },
    { ref: 'R1', type: 'R', value: '15k', mpn: 'MFR0W4F1502A50', lcsc: 'C58617' },
    { ref: 'R2', type: 'R', value: '150k', mpn: 'MFR0W4F1503A50', lcsc: 'C58618' },
    { ref: 'C2', type: 'C', value: '100p', mpn: 'CC4-0805-CG-50V-100pF-J', lcsc: 'C123146' },
    { ref: 'J2', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a scope (10 MΩ probe)', sim: { r: '10meg' } },
  ],
  nets: { IN: ['J1.IN', 'C1.1'], HP: ['C1.2', 'R1.1', 'R2.1'], OUT: ['R2.2', 'C2.1', 'J2.OUT'], GND: ['J1.GND', 'R1.2', 'C2.2', 'J2.GND'] },
  explain: [
    'Two first-order filters in a row. C1 and R1 are a high-pass with f_L = 1 / (2π × 15 kΩ × 100 nF) ≈ 106 Hz: they block DC and the rumble below it. R2 and C2 are a low-pass with f_H = 1 / (2π × 150 kΩ × 100 pF) ≈ 10.6 kHz: they roll off hiss above it. In between, the output follows the input; outside, it falls 20 dB per decade on each side.',
    'The catch with passive stages is that each one loads the one before it. R2 and C2 hang across R1, so they change the high-pass corner, and the source resistance of the high-pass (R1) adds to R2. Making the second stage ten times the impedance of the first (150 kΩ against 15 kΩ) keeps that interaction small: the peak gain is about 0.97 instead of 1, and the corners move by only a few percent. The expectations here come from solving the whole network exactly, not from the two separate formulas.',
    'Because the two corners are a hundred times apart, the band is wide and flat — a Q well below ½. A narrow, peaky band-pass needs an active filter (see the multiple-feedback band-pass) or an LC circuit. A buffer (a voltage follower) between the stages removes the loading altogether.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '5m', points: 2000, fstart: '1', fstop: '1meg', acin: 'J1', acout: 'out' },
  expect: [
    { what: 'gain', probe: 'out', f: 1000, value: bpGain(1000), tol: 0.02, why: 'mid-band: a little under 1 because the stages load each other' },
    { what: 'gain', probe: 'out', f: 100, value: bpGain(100), tol: 0.03, why: 'near the low corner (≈ 106 Hz)' },
    { what: 'gain', probe: 'out', f: 10e3, value: bpGain(10e3), tol: 0.03, why: 'near the high corner (≈ 10.6 kHz)' },
    { what: 'gain', probe: 'out', f: 10, value: bpGain(10), tol: 0.05, why: '−20 dB a decade below the band' },
    { what: 'pp', probe: 'out', value: 2 * bpGain(1000), tol: 0.03, why: '1 kHz is in the passband' },
  ],
  schematic: { J1: [0, 0, 1], C1: [4, -2, 0], R1: [8, 0, 1], R2: [12, -2, 0], C2: [16, 0, 1], J2: [20, 0, 1] },
  breadboard: { parts: { J1: ['a8', 'T-7'], C1: ['c8', 'c10'], R1: ['d10', 'd14'], R2: ['b10', 'b18'], C2: ['d18', 'd20'], J2: ['a18', 'T-21'] }, rails: { 'T-': 'GND' } },
  stripboard: { size: [14, 7], parts: { J1: ['A1', 'G1'], C1: ['A3', 'C3'], R1: ['C5', 'G5'], R2: ['C7', 'E7'], C2: ['E9', 'G9'], J2: ['E12', 'G12'] } },
  pcb: { size: [40.64, 22.86], parts: { J1: [3.81, 3.81, 0], C1: [8.89, 3.81, 0], R1: [8.89, 11.43, 0], R2: [16.51, 3.81, 0], C2: [29.21, 11.43, 0], J2: [36.83, 3.81, 0] } },
});
// ------------------------------------------------------------------ Sallen–Key low-pass
const SKL = { R1: 11e3, R2: 11e3, C1: 22e-9, C2: 10e-9 };
SKL.f0 = 1 / (2 * Math.PI * Math.sqrt(SKL.R1 * SKL.R2 * SKL.C1 * SKL.C2));
SKL.Q = Math.sqrt(SKL.R1 * SKL.R2 * SKL.C1 * SKL.C2) / (SKL.C2 * (SKL.R1 + SKL.R2));
const sklGain = f => biquad(f, SKL.f0, SKL.Q, 0);
SKL.f3 = fMinus3dB(sklGain, 10, 1e5);
CL.add({
  id: 'sallen-key-lowpass',
  group: 'filters',
  title: 'Sallen–Key low-pass filter (2nd order, Butterworth)',
  summary: `A TL072 unity-gain Sallen–Key stage with 11 kΩ, 22 nF and 10 nF: a maximally flat low-pass, −3 dB at ${Math.round(SKL.f3)} Hz, then −40 dB per decade.`,
  tags: ['filter', 'low pass', 'sallen key', 'butterworth', 'active filter', 'second order', 'op-amp', 'tl072', 'anti-aliasing'],
  level: 3,
  parts: [
    supply,
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Input', desc: 'signal generator: 1 V peak, 1 kHz', sim: { sine: { va: 1, freq: 1000 } } },
    { ref: 'J3', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a scope or a 10 kΩ load', sim: { r: '10k' } },
    { ref: 'R1', type: 'R', value: '11k', mpn: 'CFR0W4J0113A50', lcsc: 'C70866' },
    { ref: 'R2', type: 'R', value: '11k', mpn: 'CFR0W4J0113A50', lcsc: 'C70866' },
    { ref: 'C1', type: 'C', value: '22n', mpn: 'MKS2C022201A00JSSD', lcsc: 'C97431', desc: 'feedback capacitor' },
    { ref: 'C2', type: 'C', value: '10n', mpn: 'Film 10 nF 63 V (C0G or polyester)', desc: 'to ground' },
    ...decoupling,
    { ref: 'U1', type: 'OPAMP2', value: 'TL072', mpn: 'TL072CP', lcsc: 'C7236' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.V+', 'C3.1'], VEE: ['J1.-', 'U1.V-', 'C4.2'], IN: ['J2.IN', 'R1.1'], A: ['R1.2', 'R2.1', 'C1.1'], B: ['R2.2', 'C2.1', 'U1.INA+'],
    OUT: ['C1.2', 'U1.OUTA', 'U1.INA-', 'J3.OUT'], UB: ['U1.INB-', 'U1.OUTB'], GND: ['J1.0', 'J2.GND', 'J3.GND', 'C2.2', 'U1.INB+', 'C3.2', 'C4.1'],
  },
  netRoles: { VEE: 'negative' },
  explain: [
    'Two RC low-pass sections in a row would give −40 dB per decade, but with a soft, droopy knee: each loads the other and the response is already 6 dB down at the corner. The Sallen–Key trick is to return the first capacitor (C1) not to ground but to the output. The op-amp is a voltage follower, so the output copies the voltage on C2. In the passband the output and node A move together and C1 carries no current; near the corner the output starts to lag, C1 pushes current back into node A, and the knee is held up — a little positive feedback that sharpens it.',
    `With equal resistors the response is set by f₀ = 1 / (2π·R·√(C1·C2)) and Q = ½·√(C1 / C2). C1 = 22 nF and C2 = 10 nF give Q = ${SKL.Q.toFixed(3)}, a hair above the Butterworth value of 1/√2 = 0.707 that makes the passband as flat as possible without a peak, and f₀ = ${Math.round(SKL.f0)} Hz. A Butterworth filter is −3 dB at f₀; with this Q the −3 dB point is at ${Math.round(SKL.f3)} Hz. Above it the response falls 40 dB per decade: about 1 % at 10 kHz.`,
    'The ratio of the capacitors sets Q, so use film or C0G capacitors (5 % or better) rather than X7R ceramics, whose value drifts with voltage and temperature. Scaling is easy: double both resistors to halve the frequency. For a sharper cut-off, cascade stages with the Q values of a 4th- or 6th-order Butterworth table. A unity-gain Sallen–Key low-pass does not keep falling for ever: at very high frequencies the op-amp’s rising output impedance lets signal leak through C1, which is why the AC sweep flattens out above a few hundred kilohertz.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '5m', points: 2500, fstart: '10', fstop: '1meg', acin: 'J2', acout: 'out' },
  expect: [
    { what: 'gain', probe: 'out', f: 100, value: sklGain(100), tol: 0.01, why: 'passband: 1 (a unity-gain stage)' },
    { what: 'gain', probe: 'out', f: 1000, value: sklGain(1000), tol: 0.03, why: `just below the −3 dB point, ${Math.round(SKL.f3)} Hz` },
    { what: 'gain', probe: 'out', f: 10e3, value: sklGain(10e3), tol: 0.06, why: '−40 dB per decade: 1 % a decade above' },
    { what: 'pp', probe: 'out', value: 2 * sklGain(1000), tol: 0.04, why: '2 V p-p at 1 kHz, just inside the passband' },
  ],
  schematic: { J1P: [-8, -4, 1], J1N: [-8, 4, 1], C3: [-4, -4, 1], C4: [-4, 4, 1], J2: [0, 3, 1], R1: [4, 1, 0], R2: [10, 1, 0], C1: [12, -4, 0], C2: [13, 4, 1], U1A: [17, 0, 0], J3: [22, 2, 1], U1B: [17, 10, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3', 'B+3'], J2: ['a10', 'T-9'], R1: ['c10', 'c14'], R2: ['d14', 'd22'], C1: ['b14', 'b16'], C2: ['a22', 'T-23'], U1: 'e20', J3: ['a16', 'T-15'], C3: ['T+27', 'T-27'], C4: ['B-27', 'B+27'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VEE', 'B-': 'GND' },
  },
  stripboard: { size: [22, 10], parts: { J1: ['A20', 'I20', 'J20'], J3: ['C1', 'I1'], J2: ['H4', 'I4'], R1: ['H6', 'G6'], R2: ['G7', 'E7'], C2: ['E8', 'I8'], C1: ['G9', 'C9'], U1: 'C10', C3: ['A16', 'B16'], C4: ['I18', 'J18'] } },
  pcb: { size: [45.72, 33.02], parts: { J1: [3.81, 3.81, 0], J2: [3.81, 21.59, 0], R1: [6.35, 12.7, 0], R2: [8.89, 22.86, 0], C1: [11.43, 7.62, 0], C2: [24.13, 22.86, 0], U1: [21.59, 7.62, 0], J3: [41.91, 10.16, 0], C3: [33.02, 3.81, 0], C4: [33.02, 22.86, 0] }, title: 'SALLEN-KEY LOW-PASS 1 KHZ' },
});

// ------------------------------------------------------------------ Sallen–Key high-pass
const SKH = { C: 10e-9, R1: 11e3, R2: 22e3 };
SKH.f0 = 1 / (2 * Math.PI * SKH.C * Math.sqrt(SKH.R1 * SKH.R2));
SKH.Q = Math.sqrt(SKH.R2 / SKH.R1) / 2;
const skhGain = f => biquad(f, SKH.f0, SKH.Q, 2);
CL.add({
  id: 'sallen-key-highpass',
  group: 'filters',
  title: 'Sallen–Key high-pass filter (2nd order, Butterworth)',
  summary: `A TL072 unity-gain Sallen–Key stage with two 10 nF capacitors, 11 kΩ and 22 kΩ: a maximally flat high-pass, −3 dB at ${Math.round(SKH.f0)} Hz, −40 dB per decade below.`,
  tags: ['filter', 'high pass', 'sallen key', 'butterworth', 'active filter', 'second order', 'op-amp', 'tl072', 'rumble filter'],
  level: 3,
  parts: [
    supply,
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Input', desc: 'signal generator: 1 V peak, 1 kHz', sim: { sine: { va: 1, freq: 1000 } } },
    { ref: 'J3', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a scope or a 10 kΩ load', sim: { r: '10k' } },
    { ref: 'C1', type: 'C', value: '10n', mpn: 'Film 10 nF 63 V (C0G or polyester)' },
    { ref: 'C2', type: 'C', value: '10n', mpn: 'Film 10 nF 63 V (C0G or polyester)' },
    { ref: 'R1', type: 'R', value: '11k', mpn: 'CFR0W4J0113A50', lcsc: 'C70866', desc: 'feedback resistor' },
    { ref: 'R2', type: 'R', value: '22k', mpn: 'MFR0W4F2202A50', lcsc: 'C58612', desc: 'to ground' },
    ...decoupling,
    { ref: 'U1', type: 'OPAMP2', value: 'TL072', mpn: 'TL072CP', lcsc: 'C7236' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.V+', 'C3.1'], VEE: ['J1.-', 'U1.V-', 'C4.2'], IN: ['J2.IN', 'C1.1'], A: ['C1.2', 'C2.1', 'R1.1'], B: ['C2.2', 'R2.1', 'U1.INA+'],
    OUT: ['R1.2', 'U1.OUTA', 'U1.INA-', 'J3.OUT'], UB: ['U1.INB-', 'U1.OUTB'], GND: ['J1.0', 'J2.GND', 'J3.GND', 'R2.2', 'U1.INB+', 'C3.2', 'C4.1'],
  },
  netRoles: { VEE: 'negative' },
  explain: [
    'The high-pass Sallen–Key is the low-pass with every resistor and capacitor swapped: two capacitors in series lead to the follower’s input, R2 goes to ground, and R1 returns the middle node to the output. At high frequencies the capacitors are short circuits and the output follows the input; at low frequencies they open and the response falls as f², 40 dB per decade — twice as fast as a single RC.',
    `With equal capacitors, f₀ = 1 / (2π·C·√(R1·R2)) and Q = ½·√(R2 / R1). The Butterworth value Q = 0.707 needs R2 = 2 · R1 exactly: 22 kΩ and 11 kΩ, both E24 values. With C = 10 nF that gives f₀ = ${Math.round(SKH.f0)} Hz, where the gain is −3 dB, and about 1 % (−40 dB) at 100 Hz.`,
    'High-pass filters like this clean up rumble and DC offsets, or split the bass from a tweeter in an active crossover. The op-amp sees the full high-frequency signal, so its gain–bandwidth product sets an upper limit too: with a TL072 (3 MHz) the response starts to fall again above a few hundred kilohertz, which you can see at the right of the AC sweep. The input is AC-coupled by C1 and C2, and R2 gives the op-amp’s + input its DC path to ground.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '5m', points: 2500, fstart: '10', fstop: '1meg', acin: 'J2', acout: 'out' },
  expect: [
    { what: 'gain', probe: 'out', f: 10e3, value: skhGain(10e3), tol: 0.01, why: 'passband: 1 (a unity-gain stage)' },
    { what: 'gain', probe: 'out', f: 1000, value: skhGain(1000), tol: 0.03, why: `close to the −3 dB point, ${Math.round(SKH.f0)} Hz` },
    { what: 'gain', probe: 'out', f: 100, value: skhGain(100), tol: 0.05, why: '−40 dB per decade: 1 % a decade below' },
    { what: 'pp', probe: 'out', value: 2 * skhGain(1000), tol: 0.04, why: '1 kHz is right at the corner' },
  ],
  schematic: { J1P: [-8, -4, 1], J1N: [-8, 4, 1], C3: [-4, -4, 1], C4: [-4, 4, 1], J2: [0, 3, 1], C1: [4, 1, 0], C2: [10, 1, 0], R1: [12, -4, 0], R2: [13, 4, 1], U1A: [17, 0, 0], J3: [22, 2, 1], U1B: [17, 10, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3', 'B+3'], J2: ['a10', 'T-9'], C1: ['c10', 'c13'], C2: ['d13', 'd16'], R1: ['b13', 'b17'], R2: ['b16', 'T-16'], U1: 'e20', J3: ['a17', 'T-18'], C3: ['T+27', 'T-27'], C4: ['B-27', 'B+27'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VEE', 'B-': 'GND' },
  },
  stripboard: { size: [22, 10], parts: { J1: ['A20', 'I20', 'J20'], J3: ['C1', 'I1'], J2: ['H4', 'I4'], C1: ['H6', 'G6'], C2: ['G7', 'E7'], R2: ['E8', 'I8'], R1: ['G9', 'C9'], U1: 'C10', C3: ['A16', 'B16'], C4: ['I18', 'J18'] } },
  pcb: { size: [45.72, 33.02], parts: { J1: [3.81, 3.81, 0], J2: [3.81, 21.59, 0], C1: [7.62, 15.24, 0], C2: [11.43, 21.59, 0], R1: [8.89, 7.62, 0], R2: [20.32, 22.86, 0], U1: [21.59, 7.62, 0], J3: [41.91, 10.16, 0], C3: [33.02, 3.81, 0], C4: [33.02, 22.86, 0] }, title: 'SALLEN-KEY HIGH-PASS 1 KHZ' },
});
// ------------------------------------------------------------------ multiple-feedback band-pass
const MFB = { R1: 82e3, R2: 1.6e3, R3: 160e3, C: 10e-9 };
MFB.w0 = Math.sqrt((1 / MFB.R1 + 1 / MFB.R2) / (MFB.R3 * MFB.C * MFB.C));
MFB.f0 = MFB.w0 / (2 * Math.PI);
MFB.Q = MFB.w0 * MFB.R3 * MFB.C / 2;
MFB.A0 = MFB.R3 / (2 * MFB.R1);
MFB.bw = MFB.f0 / MFB.Q;
const mfbGain = f => MFB.A0 * biquad(f, MFB.f0, MFB.Q, 1);
// the AC sweep starts so that a grid point (20 per decade) lands on f0; its neighbours are 12 % either side
const MFB_FSTART = MFB.f0 / 100, MFB_UP = MFB.f0 * 10 ** (1 / 20), MFB_DN = MFB.f0 * 10 ** (-1 / 20);
CL.add({
  id: 'mfb-bandpass',
  group: 'filters',
  title: 'Multiple-feedback band-pass filter',
  summary: `One TL072 stage picks out ${Math.round(MFB.f0)} Hz with a Q of ${MFB.Q.toFixed(1)}: a ${Math.round(MFB.bw)} Hz wide peak, gain ${MFB.A0.toFixed(2)} at the centre, inverted.`,
  tags: ['filter', 'band pass', 'multiple feedback', 'mfb', 'active filter', 'q factor', 'op-amp', 'tl072', 'tone decoder'],
  level: 3,
  parts: [
    supply,
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Input', desc: `signal generator: 1 V peak at ${Math.round(MFB.f0)} Hz`, sim: { sine: { va: 1, freq: +MFB.f0.toFixed(1) } } },
    { ref: 'J3', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a scope or a 10 kΩ load', sim: { r: '10k' } },
    { ref: 'R1', type: 'R', value: '82k', mpn: 'MFR0W4F8202A50', lcsc: 'C58623', desc: 'input' },
    { ref: 'R2', type: 'R', value: '1k6', mpn: 'MF0W4FF1601A50', lcsc: 'C18724217', desc: 'to ground: sets f₀' },
    { ref: 'R3', type: 'R', value: '160k', mpn: 'CFR-25JB-52-160K', desc: 'feedback: sets Q' },
    { ref: 'C1', type: 'C', value: '10n', mpn: 'Film 10 nF 63 V (C0G or polyester)', desc: 'feedback' },
    { ref: 'C2', type: 'C', value: '10n', mpn: 'Film 10 nF 63 V (C0G or polyester)' },
    ...decoupling,
    { ref: 'U1', type: 'OPAMP2', value: 'TL072', mpn: 'TL072CP', lcsc: 'C7236' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.V+', 'C3.1'], VEE: ['J1.-', 'U1.V-', 'C4.2'], IN: ['J2.IN', 'R1.1'], A: ['R1.2', 'R2.1', 'C1.1', 'C2.1'], INV: ['C2.2', 'R3.1', 'U1.INA-'],
    OUT: ['C1.2', 'R3.2', 'U1.OUTA', 'J3.OUT'], UB: ['U1.INB-', 'U1.OUTB'], GND: ['J1.0', 'J2.GND', 'J3.GND', 'R2.2', 'U1.INA+', 'U1.INB+', 'C3.2', 'C4.1'],
  },
  netRoles: { VEE: 'negative' },
  explain: [
    'The op-amp is an inverting amplifier whose feedback reaches its − input through two paths: R3 directly, and C1 by way of node A. At low frequencies C2 is an open circuit, so no signal reaches the − input at all. At high frequencies C1 shorts node A to the output, which is held near zero by the feedback, so the signal is shunted away. Only in between, around f₀, does the signal get through: a band-pass, with the output inverted (180° at the centre).',
    `With equal capacitors C: f₀ = 1 / (2πC) · √((1/R1 + 1/R2) / R3) = ${Math.round(MFB.f0)} Hz, Q = πf₀·R3·C = ${MFB.Q.toFixed(2)}, and the gain at the centre is R3 / (2·R1) = ${MFB.A0.toFixed(3)}. The bandwidth between the −3 dB points is f₀ / Q ≈ ${Math.round(MFB.bw)} Hz. The neat part is that the three resistors set the three things almost separately: R3 sets Q (with C), R1 sets the gain, and R2 tunes the centre frequency without changing Q or the bandwidth.`,
    `The AC sweep is started so that one of its points falls exactly on f₀; its neighbours, ±12 % away (${Math.round(MFB_DN)} and ${Math.round(MFB_UP)} Hz), are just outside the ${Math.round(MFB.bw)} Hz band, and their gain checks the Q. An op-amp for an MFB band-pass needs open-loop gain to spare at f₀ — well above 2Q² = ${Math.round(2 * MFB.Q ** 2)} — which the TL072’s 3 MHz easily has at 1 kHz. Keep Q below about 10 in one stage; for narrower bands, stagger two stages or use a state-variable filter.`,
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '20m', points: 8000, fstart: String(MFB_FSTART), fstop: String(MFB_FSTART * 1e4), acin: 'J2', acout: 'out' },
  expect: [
    { what: 'gain', probe: 'out', f: MFB.f0, value: mfbGain(MFB.f0), tol: 0.02, why: 'R3 / (2·R1) at the centre frequency' },
    { what: 'gain', probe: 'out', f: MFB_UP, value: mfbGain(MFB_UP), tol: 0.03, why: `12 % above f₀: just outside the band for Q = ${MFB.Q.toFixed(2)}` },
    { what: 'gain', probe: 'out', f: MFB_DN, value: mfbGain(MFB_DN), tol: 0.03, why: `12 % below f₀: the same, the peak is symmetric on a log scale` },
    { what: 'gain', probe: 'out', f: MFB.f0 / 10, value: mfbGain(MFB.f0 / 10), tol: 0.05, why: 'a decade away: −20 dB per decade on each side, from a peak of Q' },
    { what: 'pp', probe: 'out', value: 2 * mfbGain(MFB.f0), tol: 0.04, why: 'driven at f₀ (once the resonance has built up)' },
  ],
  schematic: { J1P: [-8, -4, 1], J1N: [-8, 4, 1], C3: [-4, -4, 1], C4: [-4, 4, 1], J2: [0, 1, 1], R1: [4, -1, 0], R2: [7, 3, 1], C2: [10, -1, 0], R3: [14, -5, 0], C1: [11, -8, 0], U1A: [16, 0, 0], J3: [21, 2, 1], U1B: [16, 10, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3', 'B+3'], J2: ['a10', 'T-9'], R1: ['c10', 'c17'], R2: ['a17', 'T-16'], C2: ['d17', 'd21'], C1: ['b17', 'b20'], R3: ['c21', 'c25'], U1: 'e20', J3: ['a25', 'T-27'], C3: ['T+29', 'T-29'], C4: ['B-29', 'B+29'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VEE', 'B-': 'GND' },
  },
  stripboard: { size: [22, 10], parts: { J1: ['A20', 'I20', 'J20'], J3: ['C1', 'I1'], J2: ['H4', 'I4'], R1: ['H5', 'G5'], R2: ['G6', 'I6'], C2: ['G7', 'D7'], C1: ['G9', 'C9'], R3: ['D8', 'C8'], U1: 'C10', C3: ['A16', 'B16'], C4: ['I18', 'J18'] } },
  pcb: { size: [45.72, 33.02], parts: { J1: [3.81, 3.81, 0], J2: [3.81, 21.59, 0], R1: [7.62, 13.97, 0], R2: [7.62, 25.4, 0], C1: [11.43, 3.81, 0], C2: [21.59, 25.4, 0], R3: [27.94, 17.78, 0], U1: [21.59, 6.35, 0], J3: [41.91, 10.16, 0], C3: [33.02, 3.81, 0], C4: [33.02, 25.4, 0] }, title: 'MFB BAND-PASS 1 KHZ' },
});
// ------------------------------------------------------------------ twin-T notch
// R1 = R2 = R, C1 = C2 = C on the two T's arms; the legs to ground are 2C (C3 ∥ C4, two of the same part) and
// R/2 (R3 plus the trimmer RV1, wired as a variable resistor). One trimmer and the frequency are two unknowns, so
// one adjustment nulls the notch exactly; with the values below it nulls at RV1 = 1 kΩ (half way).
const TT = { R: 68e3, C: 47e-9, R3: 33e3, RV: 2e3, pos: 0.5, RL: 10e6 };
const ttGain = f => acGain(['in', 'm1', 'm2', 'o'], [['R', 'in', 'm1', TT.R], ['R', 'm1', 'o', TT.R], ['C', 'm1', 0, TT.C], ['C', 'm1', 0, TT.C],
  ['C', 'in', 'm2', TT.C], ['C', 'm2', 'o', TT.C], ['R', 'm2', 0, TT.R3 + TT.pos * TT.RV], ['R', 'o', 0, TT.RL]], 'in', 'o', f);
// the null: golden-section search for the deepest point near 1 / (2πRC)
TT.fn = (() => { let a = 40, b = 60; const g = (Math.sqrt(5) - 1) / 2; for (let i = 0; i < 120; i++) { const c1 = b - g * (b - a), c2 = a + g * (b - a); if (ttGain(c1) < ttGain(c2)) b = c2; else a = c1; } return (a + b) / 2; })();
const TT_FSTART = TT.fn / 10;
CL.add({
  id: 'twin-t-notch',
  group: 'filters',
  title: 'Twin-T notch filter (50 Hz hum)',
  summary: `Two T-networks of 68 kΩ and 47 nF in parallel cancel each other at ${TT.fn.toFixed(1)} Hz: a passive notch that removes mains hum, trimmed to better than −40 dB.`,
  tags: ['filter', 'notch', 'band stop', 'twin t', 'mains hum', '50 hz', '60 hz', 'passive', 'trimmer'],
  level: 3,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['IN', 'GND'], value: 'Input', desc: 'signal generator: 1 V peak at 50 Hz (the hum to remove)', sim: { sine: { va: 1, freq: 50 } } },
    { ref: 'R1', type: 'R', value: '68k', mpn: 'MFR0W4F6802A50', lcsc: 'C58630' },
    { ref: 'R2', type: 'R', value: '68k', mpn: 'MFR0W4F6802A50', lcsc: 'C58630' },
    { ref: 'C1', type: 'C', value: '47n', mpn: 'C241J473J20C000', lcsc: 'C2979628' },
    { ref: 'C2', type: 'C', value: '47n', mpn: 'C241J473J20C000', lcsc: 'C2979628' },
    { ref: 'C3', type: 'C', value: '47n', mpn: 'C241J473J20C000', lcsc: 'C2979628', desc: 'with C4: 2C to ground' },
    { ref: 'C4', type: 'C', value: '47n', mpn: 'C241J473J20C000', lcsc: 'C2979628', desc: 'with C3: 2C to ground' },
    { ref: 'R3', type: 'R', value: '33k', mpn: 'MFR0W4F3302A50', lcsc: 'C58607', desc: 'with RV1: R/2 to ground' },
    { ref: 'RV1', type: 'POT', value: '2k', pos: TT.pos, mpn: '3296W-1-202', lcsc: 'C118206', desc: 'null trimmer (simulated at half way, 1 kΩ)' },
    { ref: 'J2', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a scope (10 MΩ probe) or a high-impedance buffer', sim: { r: '10meg' } },
  ],
  nets: {
    IN: ['J1.IN', 'R1.1', 'C1.1'], M1: ['R1.2', 'R2.1', 'C3.1', 'C4.1'], M2: ['C1.2', 'C2.1', 'R3.1'], TRIM: ['R3.2', 'RV1.1'],
    OUT: ['R2.2', 'C2.2', 'J2.OUT'], GND: ['J1.GND', 'C3.2', 'C4.2', 'RV1.W', 'RV1.3', 'J2.GND'],
  },
  explain: [
    'The signal reaches the output by two routes. The upper T (R1, R2 with 2C to ground) is a low-pass: it passes low frequencies and lags them. The lower T (C1, C2 with R/2 to ground) is a high-pass: it passes high frequencies and leads them. At one frequency, f₀ = 1 / (2πRC), the two routes deliver currents of exactly the same size and opposite phase into the output node, and they cancel. Far from f₀ one route or the other dominates and the signal gets through (about 0.92 here, because the T’s own resistance divides against the 10 MΩ load).',
    `With R = 68 kΩ and C = 47 nF, f₀ = 1 / (2π × 68 kΩ × 47 nF) = 49.8 Hz. The legs to ground must be exactly R/2 = 34 kΩ and 2C = 94 nF. 2C is made of two 47 nF capacitors in parallel (C3, C4) so it tracks C1 and C2; R/2 is 33 kΩ plus a 2 kΩ trimmer. A twin-T only nulls completely when both legs are right, but the frequency is a second free variable, so one trimmer is enough: turn RV1 for the smallest output with 50 Hz in. Here the null falls at ${TT.fn.toFixed(2)} Hz with RV1 at 1 kΩ, and the AC sweep is started so a point lands on it. Untrimmed 5 % parts typically give only −20 to −30 dB.`,
    'For 60 Hz hum, use R = 56 kΩ with C = 47 nF (60.5 Hz), and R/2 = 27 kΩ plus a 2 kΩ trimmer. A passive twin-T is a broad notch (Q = ¼): it also takes a big bite out of 25 Hz and 100 Hz, as the Bode plot shows. Feeding the output, through a voltage follower, back to the junction of the ground legs (instead of to ground) sharpens it to a Q of several, and a follower after it lets it drive a real load — its output impedance is tens of kilohertz near the notch.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '300m', points: 6000, fstart: String(TT_FSTART), fstop: String(TT_FSTART * 1e4), acin: 'J1', acout: 'out' },
  expect: [
    { what: 'gain', probe: 'out', f: TT.fn, value: 0, abs: 0.01, why: 'the null: better than −40 dB' },
    { what: 'gain', probe: 'out', f: TT.fn / 10, value: ttGain(TT.fn / 10), tol: 0.02, why: 'a decade below: passed' },
    { what: 'gain', probe: 'out', f: TT.fn * 10, value: ttGain(TT.fn * 10), tol: 0.02, why: 'a decade above: passed' },
    { what: 'gain', probe: 'out', f: TT.fn * 2, value: ttGain(TT.fn * 2), tol: 0.03, why: 'the notch is broad: 100 Hz is still cut to about a third' },
    { what: 'pp', probe: 'out', value: 2 * ttGain(50), abs: 0.03, why: '50 Hz in, almost nothing out once the network has settled' },
  ],
  schematic: { J1: [0, 1, 1], R1: [3, -3, 0], R2: [13, -3, 0], C3: [6, 0, 1], C4: [10, 0, 1], C1: [4, 5, 0], C2: [12, 5, 0], R3: [8, 8, 1], RV1: [8, 13, 1], J2: [18, 1, 1] },
  breadboard: {
    parts: { J1: ['a5', 'T-4'], R1: ['b5', 'b11'], R2: ['c11', 'c18'], C3: ['a11', 'T-12'], C4: ['d11', 'd13'], C1: ['h9', 'h11'], C2: ['i11', 'i13'], R3: ['g11', 'g15'], RV1: ['h15', 'h16', 'h17'], J2: ['a18', 'T-19'] },
    rails: { 'T-': 'GND', 'B-': 'GND' },
  },
  stripboard: { size: [16, 10], parts: { J1: ['B1', 'D1'], R1: ['B3', 'B6'], C3: ['B7', 'D7'], C4: ['B9', 'D9'], R2: ['B10', 'B13'], C1: ['F3', 'F6'], R3: ['F7', 'H7'], C2: ['F9', 'F12'], RV1: ['H10', 'I10', 'J10'], J2: ['B15', 'D15'] } },
  pcb: { size: [45.72, 30.48], parts: { J1: [3.81, 3.81, 0], R1: [7.62, 3.81, 0], R2: [21.59, 3.81, 0], C3: [16.51, 10.16, 0], C4: [16.51, 13.97, 0], C1: [7.62, 20.32, 0], C2: [29.21, 20.32, 0], R3: [15.24, 24.13, 0], RV1: [27.94, 12.7, 0], J2: [41.91, 3.81, 0] }, title: 'TWIN-T NOTCH 50 HZ' },
});
})(typeof self !== 'undefined' ? self : this);

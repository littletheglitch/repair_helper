// Circuit library group: oscillators — op-amp circuits that make their own signal.
(function (root) {
'use strict';
const CL = typeof module !== 'undefined' && module.exports ? require('../circuit-library-core.js') : root.CircuitLibrary;
CL.group({ id: 'oscillators', title: 'Oscillators', order: 6.5, about: 'Amplifiers with positive feedback through a frequency-selective network: sine, square and triangle waves from nothing but a supply.' });

const supply = { ref: 'J1', type: 'CONN', pins: ['+', '0', '-'], value: '±9V supply', desc: 'two 9 V batteries in series, the middle as 0 V, or a dual bench supply', sim: { dual: 9 } };
const dec = n => ({ ref: 'C' + n, type: 'C', value: '100n', mpn: 'CC1H104MC1FD3F6C10MF', lcsc: 'C254085', desc: 'supply decoupling' });
// 1/4 W metal-film resistors (UniOhm MFR0W4F, JLCPCB's usual through-hole range); LCSC numbers looked up at jlcsearch
const RES = { '10k': ['MFR0W4F1002A50', 'C57436'], '9k1': ['MFR0W4F9101A50', 'C58622'], '15k': ['MFR0W4F1502A50', 'C58617'], '22k': ['MFR0W4F2202A50', 'C58612'], '47k': ['MFR0W4F4702A50', 'C58605'], '300k': ['MFR0W4F3003A50', 'C58653'] };
const R_ = (ref, value, mpn, desc) => ({ ref, type: 'R', value, mpn: mpn || (RES[value] || [`1/4 W ${value}`])[0], lcsc: (RES[value] || [])[1] || '', ...(desc ? { desc } : {}) });
const D4148 = (ref, desc) => ({ ref, type: 'D', value: '1N4148', mpn: '1N4148', lcsc: 'C402212', fp: 'Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal', ...(desc ? { desc } : {}) });

// ------------------------------------------------------------------ Wien bridge
const WR = 10e3, WC = 10e-9, WF = 1 / (2 * Math.PI * WR * WC);
CL.add({
  id: 'wien-bridge-oscillator',
  group: 'oscillators',
  title: 'Wien bridge sine-wave oscillator',
  summary: 'A TL072 and a 10 kΩ / 10 nF Wien network make a clean 1.6 kHz sine wave; two 1N4148s hold its amplitude steady.',
  tags: ['oscillator', 'wien bridge', 'sine wave', 'tl072', 'positive feedback', 'amplitude stabilisation', 'barkhausen'],
  level: 3,
  parts: [
    supply,
    { ref: 'J2', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a scope or a 10 kΩ load', sim: { r: '10k' } },
    R_('R1', '10k', 0, 'Wien series R'),
    { ref: 'C1', type: 'C', value: '10n', mpn: 'CC1H103KC1FD3F5C00', desc: 'Wien series C (film or C0G)' },
    R_('R2', '10k', 0, 'Wien shunt R'),
    { ref: 'C2', type: 'C', value: '10n', mpn: 'CC1H103KC1FD3F5C00', ic: '0.001', desc: 'Wien shunt C (film or C0G)' },
    R_('R3', '15k', 0, 'feedback'),
    R_('R4', '10k', 0, 'feedback, shorted by the diodes at large amplitude'),
    R_('R5', '10k', 0, 'gain-setting, to ground'),
    D4148('D1'), D4148('D2'),
    dec(3), dec(4),
    { ref: 'U1', type: 'OPAMP2', value: 'TL072', mpn: 'TL072CP', lcsc: 'C7236' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.V+', 'C3.1'], VEE: ['J1.-', 'U1.V-', 'C4.2'],
    OUT: ['U1.OUTA', 'R1.1', 'R3.1', 'J2.OUT'], S: ['R1.2', 'C1.1'], P: ['C1.2', 'R2.1', 'C2.1', 'U1.INA+'],
    M: ['R3.2', 'R4.1', 'D1.A', 'D2.K'], N: ['R4.2', 'D1.K', 'D2.A', 'R5.1', 'U1.INA-'],
    UB: ['U1.INB-', 'U1.OUTB'], GND: ['J1.0', 'J2.GND', 'R2.2', 'C2.2', 'R5.2', 'U1.INB+', 'C3.2', 'C4.1'],
  },
  netRoles: { VEE: 'negative' },
  explain: [
    'An oscillator is an amplifier that feeds its own output back to its input in phase, with just enough gain to make up for what the feedback network loses — the Barkhausen criterion: a loop gain of exactly 1 at 0° (or 360°) of phase. Any noise at that one frequency goes round the loop and grows; everything else dies away.',
    'The frequency-selective part is the Wien network on the + input: R1 and C1 in series from the output, R2 and C2 in parallel to ground. At very low frequencies C1 blocks the signal; at very high ones C2 shorts it. In between, at f = 1 / (2πRC) = 1 / (2π × 10 kΩ × 10 nF) ≈ 1.59 kHz, the phase shift through the network is exactly zero and it passes exactly one third of the output to the + input. So the amplifier needs a gain of exactly 3 — no more, no less.',
    'Exactly 3 is impossible to build, so the gain is made to depend on the amplitude. The − input sees the output through R3 + R4 (25 kΩ) against R5 (10 kΩ): a gain of 1 + 25k / 10k = 3.5 while the signal is small, so the oscillation starts and grows (in the simulation from a 1 mV nudge on C2, standing in for switch-on noise, to full size in about 3 ms). As the swing grows the voltage across R4 reaches about half a volt and the 1N4148s start to conduct, shorting R4 on the peaks; the gain drops towards 1 + 15k / 10k = 2.5, and the amplitude settles where the average gain is exactly 3 — here about ±3.2 V, well inside the TL072’s ±7.5 V output range.',
    'Without the diodes the gain stays at 3.5 and the output grows until it clips on the rails: a squashed, distorted sine. Hewlett and Packard’s first product, the HP200A audio oscillator (1939), solved the same problem with a small lamp in place of R5, whose resistance rises as it warms. The frequency is set only by the Rs and Cs, so use 1 % resistors and film or C0G capacitors; R1 and R2 as a dual potentiometer make it tunable.',
  ],
  probes: [{ name: 'out', net: 'OUT' }, { name: 'pos', net: 'P' }],
  analysis: { tstop: '20m', points: 8000 },
  expect: [
    { what: 'pp', probe: 'out', value: 6.35, tol: 0.05, from: 0.3, why: 'started from a 1 mV nudge and grown until the diodes hold the gain at 3' },
    { what: 'pp', probe: 'out', value: 6.35, tol: 0.03, from: 0.8, why: 'and the amplitude stays put: it has settled' },
    { what: 'pp', probe: 'pos', value: 6.35 / 3, tol: 0.04, why: 'the Wien network passes one third of the output at f₀' },
    { what: 'freq', probe: 'out', value: WF, tol: 0.03, why: '1 / (2πRC)' },
  ],
  schematic: { J1P: [-7, -4, 1], J1N: [-7, 4, 1], C3: [-3, -4, 1], C4: [-3, 4, 1],
    R5: [3, -1, 2], R4: [7, -5, 2], R3: [12, -5, 2], D1: [7, -8, 2], D2: [7, -11, 0],
    U1A: [10, 0, 0], R2: [2, 6, 1], C2: [5, 6, 1], C1: [10, 4, 2], R1: [14, 2, 1], J2: [17, 2, 1], U1B: [10, 12, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3', 'B+3'], C3: ['T+9', 'T-9'], C4: ['B-9', 'B+9'], U1: 'e20', R3: ['a20', 'a13'], R4: ['b13', 'b21'], D1: ['c21', 'c13'], D2: ['d13', 'd21'], R5: ['a21', 'T-21'],
      C2: ['h25', 'h23'], R2: ['j25', 'B-25'], C1: ['g27', 'g25'], R1: ['i31', 'i27'], J2: ['j31', 'B-31'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VEE', 'B-': 'GND' },
  },
  stripboard: { size: [22, 10], parts: { J1: ['A1', 'I1', 'J1'], U1: 'D13', R3: ['D3', 'B3'], R4: ['B5', 'E5'], D1: ['E7', 'B7'], D2: ['B10', 'E10'], R5: ['E11', 'I11'],
    R1: ['D2', 'H2'], C1: ['H4', 'F4'], R2: ['F6', 'I6'], C2: ['F8', 'I8'], J2: ['C22', 'I22'], C3: ['A19', 'B19'], C4: ['I20', 'J20'] } },
  pcb: { size: [50.8, 43.18], parts: { J1: [3.81, 3.81, 0], C3: [8.89, 3.81, 0], C4: [17.78, 3.81, 0], R3: [6.35, 12.7, 0], R4: [6.35, 17.78, 0], D1: [7.62, 22.86, 0], D2: [7.62, 27.94, 0], R5: [6.35, 33.02, 0],
    U1: [25.4, 15.24, 0], C1: [24.13, 31.75, 0], R2: [34.29, 36.83, 0], C2: [38.1, 29.21, 0], R1: [36.83, 7.62, 0], J2: [46.99, 16.51, 0] } },
});
// ------------------------------------------------------------------ RC phase shift
const PR = 10e3, PC = 10e-9, PF = 1 / (2 * Math.PI * Math.sqrt(6) * PR * PC);
CL.add({
  id: 'phase-shift-oscillator',
  group: 'oscillators',
  title: 'RC phase-shift oscillator',
  summary: 'Three 10 nF / 10 kΩ high-pass sections turn the phase 180° at 1 / (2π√6·RC) ≈ 650 Hz, an inverting TL072 stage turns it the other 180°, and two zeners hold the amplitude.',
  tags: ['oscillator', 'phase shift', 'rc ladder', 'sine wave', 'tl072', 'positive feedback', 'barkhausen'],
  level: 3,
  parts: [
    supply,
    { ref: 'J2', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a scope or a 10 kΩ load', sim: { r: '10k' } },
    { ref: 'C1', type: 'C', value: '10n', mpn: 'CC1H103KC1FD3F5C00', ic: '1' },
    { ref: 'C2', type: 'C', value: '10n', mpn: 'CC1H103KC1FD3F5C00' },
    { ref: 'C3', type: 'C', value: '10n', mpn: 'CC1H103KC1FD3F5C00' },
    R_('R1', '10k'), R_('R2', '10k'), R_('R3', '10k', 0, 'the third section’s R and the amplifier’s input resistor'),
    R_('R4', '300k', 0, 'feedback: gain −30 for small signals'),
    R_('R5', '47k', 0, 'amplitude limiter: in series with the zeners, across R4'),
    { ref: 'D1', type: 'ZD', value: '4V7', bv: 4.7, mpn: 'BZX55C4V7-TAP', lcsc: 'C5584224' },
    { ref: 'D2', type: 'ZD', value: '4V7', bv: 4.7, mpn: 'BZX55C4V7-TAP', lcsc: 'C5584224' },
    dec(4), dec(5),
    { ref: 'U1', type: 'OPAMP2', value: 'TL072', mpn: 'TL072CP', lcsc: 'C7236' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.V+', 'C4.1'], VEE: ['J1.-', 'U1.V-', 'C5.2'],
    OUT: ['U1.OUTA', 'R4.2', 'D2.K', 'C1.1', 'J2.OUT'], A: ['C1.2', 'R1.1', 'C2.1'], B: ['C2.2', 'R2.1', 'C3.1'], X: ['C3.2', 'R3.1'], INV: ['R3.2', 'R4.1', 'R5.1', 'U1.INA-'], L: ['R5.2', 'D1.K'], Z: ['D1.A', 'D2.A'],
    UB: ['U1.INB-', 'U1.OUTB'], GND: ['J1.0', 'J2.GND', 'R1.2', 'R2.2', 'U1.INA+', 'U1.INB+', 'C4.2', 'C5.1'],
  },
  netRoles: { VEE: 'negative' },
  explain: [
    'An inverting amplifier already shifts the phase by 180°; to oscillate it needs a network that shifts it by another 180° at one frequency, so the total round the loop is 360°. One RC section can shift the phase by at most 90° (and only at the cost of all the signal), so it takes three: C1–R1, C2–R2 and C3–R3, each a high-pass section. Each leads the phase by about 60° at the oscillation frequency; the analysis of the loaded ladder gives f = 1 / (2π√6·RC) = 1 / (2π × 2.449 × 10 kΩ × 10 nF) ≈ 650 Hz.',
    'The ladder also attenuates: at that frequency it passes only 1/29 of the signal, so the amplifier needs a gain of at least 29. The third resistor, R3, doubles as the inverting amplifier’s input resistor (its far end is the virtual ground at the − input), and R4 = 300 kΩ gives a gain of −30 for small signals — just over the limit, so the oscillation starts and grows.',
    'Left alone it would grow until the TL072 clipped on its rails, and a clipped phase-shift oscillator also runs noticeably slow (try 330 kΩ for R4 in circuit-sim with the zeners removed: about 620 Hz). So R5 and two back-to-back 4.7 V zeners sit across R4: once the output swings more than about ±5.4 V one zener conducts in reverse and the other forward, R5 appears in parallel with R4, and the gain falls back to 29. The output settles at about ±5.2 V, near 650 Hz.',
    'The probes show the ladder at work: the output is a few volts, node a (after the first section) a third of that, node b smaller again — each section loses signal as it shifts phase. The simulation starts with 1 V on C1, standing in for the step when the supply is switched on. A BJT version works the same way with a transistor as the inverting amplifier, and is a classic one-transistor oscillator.',
  ],
  probes: [{ name: 'out', net: 'OUT' }, { name: 'a', net: 'A' }, { name: 'b', net: 'B' }],
  analysis: { tstop: '60m', points: 12000 },
  expect: [
    { what: 'freq', probe: 'out', value: PF, tol: 0.03, why: '1 / (2π√6·RC)' },
    { what: 'pp', probe: 'out', value: 10.3, tol: 0.05, why: 'the zeners (4.7 V + a diode drop) and R5 cap the swing at about ±5.2 V' },
    { what: 'pp', probe: 'out', value: 10.3, tol: 0.03, from: 0.8, why: 'and it stays there' },
  ],
  schematic: { J1P: [-7, -4, 1], J1N: [-7, 4, 1], C4: [-3, -4, 1], C5: [-3, 4, 1],
    U1A: [14, 0, 0], R4: [14, -5, 0], R5: [8, -9, 0], D1: [13, -9, 2], D2: [18, -9, 0], R3: [4, -1, 0], C1: [16, 7, 2], R1: [12, 9, 1], C2: [9, 7, 2], R2: [6, 9, 1], C3: [3, 7, 2], J2: [20, 2, 1], U1B: [14, 15, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3', 'B+3'], C4: ['T+33', 'T-33'], C5: ['B-33', 'B+33'], U1: 'e22', C1: ['c10', 'c12'], R1: ['a12', 'T-12'], C2: ['d12', 'd14'], R2: ['a14', 'T-15'], C3: ['c14', 'c16'], R3: ['d16', 'd23'],
      R4: ['a23', 'a28'], R5: ['b23', 'b26'], D1: ['d26', 'g26'], D2: ['h29', 'h26'], J2: ['j29', 'B-30'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VEE', 'B-': 'GND' },
  },
  stripboard: { size: [26, 10], parts: { J1: ['A1', 'I1', 'J1'], J2: ['D4', 'I4'], C1: ['D5', 'B5'], R1: ['B6', 'F6'], C2: ['B7', 'C7'], R2: ['C8', 'F8'], C3: ['C9', 'H9'], R3: ['H11', 'E11'],
    R4: ['E12', 'D12'], R5: ['E13', 'C13'], D1: ['C14', 'B14'], D2: ['D15', 'B15'], U1: 'D16', C4: ['A22', 'B22'], C5: ['I23', 'J23'] } },
  pcb: { size: [50.8, 43.18], parts: { J1: [3.81, 3.81, 0], C4: [8.89, 3.81, 0], C5: [17.78, 3.81, 0], U1: [30.48, 10.16, 0], J2: [46.99, 12.7, 0],
    R4: [10.16, 11.43, 0], R5: [10.16, 16.51, 0], D1: [6.35, 21.59, 0], D2: [17.78, 21.59, 0], R3: [10.16, 26.67, 0],
    C1: [6.35, 33.02, 0], C2: [16.51, 33.02, 0], C3: [26.67, 33.02, 0], R1: [35.56, 27.94, 0], R2: [35.56, 33.02, 0] } },
});

// ------------------------------------------------------------------ square / triangle
const FR1 = 10e3, FR2 = 22e3, FR = 10e3, FC = 47e-9, FF = FR2 / (4 * FR1 * FR * FC), VS = 7.5;
CL.add({
  id: 'function-generator',
  group: 'oscillators',
  title: 'Square and triangle wave generator',
  summary: 'A Schmitt trigger and an integrator chase each other round a loop: a ±7.5 V square wave and a ±3.4 V triangle at R2 / (4·R1·R·C) ≈ 1.17 kHz from one TL072.',
  tags: ['oscillator', 'function generator', 'square wave', 'triangle wave', 'schmitt trigger', 'integrator', 'tl072', 'relaxation oscillator'],
  level: 3,
  parts: [
    supply,
    { ref: 'J2', type: 'CONN', pins: ['SQ', 'GND'], value: 'Square out', desc: 'to a scope (simulated as 10 kΩ)', sim: { r: '10k' } },
    { ref: 'J3', type: 'CONN', pins: ['TRI', 'GND'], value: 'Triangle out', desc: 'to a scope (simulated as 10 kΩ)', sim: { r: '10k' } },
    R_('R1', '10k', 0, 'Schmitt input'), R_('R2', '22k', 0, 'Schmitt feedback'), R_('R3', '10k', 0, 'integrator R'),
    { ref: 'C1', type: 'C', value: '47n', mpn: 'C241J473J20C000', lcsc: 'C2979628', ic: '0.5', desc: 'integrator C (film)' },
    dec(2), dec(3),
    { ref: 'U1', type: 'OPAMP2', value: 'TL072', mpn: 'TL072CP', lcsc: 'C7236' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.V+', 'C2.1'], VEE: ['J1.-', 'U1.V-', 'C3.2'],
    SQ: ['U1.OUTA', 'R2.2', 'R3.1', 'J2.SQ'], P: ['R1.2', 'R2.1', 'U1.INA+'], INV: ['R3.2', 'C1.1', 'U1.INB-'], TRI: ['U1.OUTB', 'C1.2', 'R1.1', 'J3.TRI'],
    GND: ['J1.0', 'J2.GND', 'J3.GND', 'U1.INA-', 'U1.INB+', 'C2.2', 'C3.1'],
  },
  netRoles: { VEE: 'negative' },
  explain: [
    'Two op-amps chase each other round a loop. U1A is a Schmitt trigger: its − input is grounded and its + input sits between the triangle (through R1) and its own output (through R2), so its output is either +7.5 V or −7.5 V (the TL072’s limits on ±9 V) and it only flips when the triangle pushes the + input across zero. That happens when the triangle reaches ∓7.5 V × R1 / R2 = ∓3.4 V: the thresholds.',
    'U1B is an integrator: the square wave drives a constant current ±7.5 V / R3 into its virtual ground, and since that current has nowhere to go but C1, the output ramps at a constant rate, 7.5 V / (R3 · C1) ≈ 16 V/ms, downwards while the square is high and upwards while it is low — a triangle. When the ramp reaches the threshold the Schmitt flips, the ramp reverses, and so on.',
    'Each ramp travels from one threshold to the other, 2 × 3.4 V, in t = 2 · Vsat · (R1 / R2) · R3 · C1 / Vsat; two ramps per cycle give f = R2 / (4 · R1 · R3 · C1) = 22k / (4 × 10k × 10k × 47 nF) ≈ 1.17 kHz. Note that the supply voltage cancels out: the frequency depends only on the Rs and the C, and the triangle’s amplitude only on R1 / R2.',
    'Change C1 for a different range and make R3 a potentiometer to sweep it — this is the core of every analogue function generator (the ICL8038 and XR2206 add a diode network that rounds the triangle into a sine). The simulation starts with 0.5 V on C1, since a perfectly balanced loop could otherwise sit at 0 V for ever. A real TL072 slews at 13 V/µs, so the square’s edges take about a microsecond — fine at 1 kHz, visible at 100 kHz.',
  ],
  probes: [{ name: 'square', net: 'SQ' }, { name: 'triangle', net: 'TRI' }],
  analysis: { tstop: '10m', points: 10000 },
  expect: [
    { what: 'freq', probe: 'triangle', value: FF, tol: 0.03, why: 'R2 / (4·R1·R·C)' },
    { what: 'pp', probe: 'square', value: 2 * VS, tol: 0.02, why: 'TL072 swings to 1.5 V inside each rail' },
    { what: 'pp', probe: 'triangle', value: 2 * VS * FR1 / FR2, tol: 0.03, why: '±7.5 V × R1 / R2: the Schmitt thresholds' },
    { what: 'duty', probe: 'square', value: 0.5, abs: 0.02, why: 'equal up and down ramps' },
  ],
  schematic: { J1P: [-7, -4, 1], J1N: [-7, 4, 1], C2: [-3, -4, 1], C3: [-3, 4, 1],
    U1A: [6, 0, 0], R2: [6, 5, 0], R1: [14, 8, 2], R3: [13, -1, 0], U1B: [18, 0, 0], C1: [18, -4, 0], J2: [10, 4, 1], J3: [23, 2, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3', 'B+3'], C2: ['T+9', 'T-9'], C3: ['B-9', 'B+9'], U1: 'e20', J2: ['a16', 'T-16'], R2: ['b22', 'b16'], R3: ['i14', 'i22'], C1: ['g22', 'g24'], J3: ['j24', 'B-24'], R1: ['c26', 'c22'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VEE', 'B-': 'GND' },
  },
  stripboard: { size: [23, 10], parts: { J1: ['A1', 'I1', 'J1'], J2: ['D7', 'I7'], U1: 'D10', R2: ['F8', 'D8'], R1: ['H6', 'F6'], R3: ['C15', 'F15'], C1: ['F17', 'E17'], J3: ['H22', 'I22'], C2: ['A16', 'B16'], C3: ['I19', 'J19'] } },
  pcb: { size: [45.72, 33.02], parts: { J1: [3.81, 3.81, 0], C2: [8.89, 3.81, 0], C3: [17.78, 3.81, 0], U1: [24.13, 12.7, 0], R2: [7.62, 12.7, 0], R1: [7.62, 17.78, 0], R3: [7.62, 22.86, 0], C1: [33.02, 25.4, 0], J2: [41.91, 7.62, 0], J3: [41.91, 16.51, 0] } },
});

// ------------------------------------------------------------------ quadrature
const QR = 10e3, QC = 10e-9, QF = 1 / (2 * Math.PI * QR * QC);
CL.add({
  id: 'quadrature-oscillator',
  group: 'oscillators',
  title: 'Quadrature oscillator (sine and cosine)',
  summary: 'Two integrators in a loop ring at 1 / (2πRC) ≈ 1.6 kHz and give two sine waves 90° apart; back-to-back zeners set the amplitude.',
  tags: ['oscillator', 'quadrature', 'sine', 'cosine', 'integrator', 'tl072', 'zener'],
  level: 3,
  parts: [
    supply,
    { ref: 'J2', type: 'CONN', pins: ['SIN', 'GND'], value: 'Sine out', desc: 'to a scope (simulated as 10 kΩ)', sim: { r: '10k' } },
    { ref: 'J3', type: 'CONN', pins: ['COS', 'GND'], value: 'Cosine out', desc: 'to a scope (simulated as 10 kΩ)', sim: { r: '10k' } },
    R_('R1', '10k'), R_('R2', '9k1'), R_('R3', '10k'),
    { ref: 'C1', type: 'C', value: '10n', mpn: 'CC1H103KC1FD3F5C00', ic: '0.1' },
    { ref: 'C2', type: 'C', value: '10n', mpn: 'CC1H103KC1FD3F5C00', ic: '0' },
    { ref: 'C3', type: 'C', value: '10n', mpn: 'CC1H103KC1FD3F5C00', ic: '0' },
    { ref: 'D1', type: 'ZD', value: '4V7', bv: 4.7, mpn: 'BZX55C4V7-TAP', lcsc: 'C5584224' },
    { ref: 'D2', type: 'ZD', value: '4V7', bv: 4.7, mpn: 'BZX55C4V7-TAP', lcsc: 'C5584224' },
    dec(4), dec(5),
    { ref: 'U1', type: 'OPAMP2', value: 'TL072', mpn: 'TL072CP', lcsc: 'C7236' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.V+', 'C4.1'], VEE: ['J1.-', 'U1.V-', 'C5.2'],
    PA: ['R1.2', 'C1.1', 'U1.INA+'], NA: ['R2.1', 'C2.1', 'U1.INA-'], SIN: ['U1.OUTA', 'C2.2', 'R3.1', 'J2.SIN'],
    NB: ['R3.2', 'C3.1', 'D1.K', 'U1.INB-'], Z: ['D1.A', 'D2.A'], COS: ['U1.OUTB', 'C3.2', 'D2.K', 'R1.1', 'J3.COS'],
    GND: ['J1.0', 'J2.GND', 'J3.GND', 'C1.2', 'R2.2', 'U1.INB+', 'C4.2', 'C5.1'],
  },
  netRoles: { VEE: 'negative' },
  explain: [
    'An integrator turns a sine into a cosine: it shifts the phase by 90° and divides the amplitude by ωRC. Two integrators in a loop, one inverting and one not, shift the phase 360° in total, and at ω = 1 / RC (here 1 / (2π × 10 kΩ × 10 nF) ≈ 1.6 kHz) each has a gain of exactly 1 — so the loop rings at that frequency, and the two outputs are a sine and a cosine, 90° apart.',
    'U1B is the familiar inverting integrator (R3 into the virtual ground, C3 in the feedback). U1A is a non-inverting integrator: the input reaches its + input through the low-pass R1–C1, and its − input is fed back through C2 with R2 to ground. Working through it, V+ = Vin / (1 + sR1C1) and V− = Vout · sR2C2 / (1 + sR2C2); setting them equal gives Vout = Vin / (sRC) when R1C1 = R2C2 — a perfect integrator without the minus sign.',
    'With the time constants matched exactly the oscillation neither grows nor dies, which is no good. Making R2 a little smaller (9.1 kΩ) tips the balance so it grows (a check of the loop’s characteristic equation shows it grows when R2C2 < R1C1), and a pair of back-to-back 4.7 V zeners across C3 stops the cosine output at about ±5.3 V: once a zener conducts it bleeds the integrator capacitor and the loop gain falls back to 1. The sine output is a little larger, as R2 is smaller.',
    'The frequency comes out about 2 % above 1 / (2πRC), the price of the imbalance. Quadrature signals — the same tone at 0° and 90° — are what I/Q modulators and demodulators, single-sideband radios and two-phase motor drives want. The simulation starts with 0.1 V on C1; on the bench, noise does it.',
  ],
  probes: [{ name: 'sine', net: 'SIN' }, { name: 'cosine', net: 'COS' }],
  analysis: { tstop: '30m', points: 9000 },
  expect: [
    { what: 'freq', probe: 'sine', value: QF, tol: 0.04, from: 0.6, why: '1 / (2πRC), a little high because R2 is smaller' },
    { what: 'freq', probe: 'cosine', value: QF, tol: 0.04, from: 0.6, why: 'the same frequency at both outputs' },
    { what: 'pp', probe: 'cosine', value: 10.5, tol: 0.05, from: 0.6, why: 'clamped by the zeners at ±(4.7 V + a diode drop)' },
    { what: 'pp', probe: 'sine', value: 11.0, tol: 0.05, from: 0.6, why: 'the cosine × R1C1 / R2C2' },
  ],
  schematic: { J1P: [-9, -4, 1], J1N: [-9, 4, 1], C4: [-5, -4, 1], C5: [-5, 4, 1],
    U1A: [8, 0, 0], R1: [3, 1, 0], C1: [5, 4, 1], R2: [4, -3, 1], C2: [8, -5, 0], U1B: [18, 0, 0], R3: [13, -1, 0], C3: [18, -5, 0], D1: [16, -8, 2], D2: [21, -8, 0], J2: [12, 4, 1], J3: [24, 2, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3', 'B+3'], C4: ['T+9', 'T-9'], C5: ['B-9', 'B+9'], U1: 'e20', J2: ['a16', 'T-16'], R2: ['a21', 'T-21'], C2: ['b21', 'b19'], C1: ['c22', 'c24'], R1: ['d27', 'd22'],
      R3: ['h16', 'h22'], C3: ['g22', 'g24'], D1: ['i22', 'i27'], D2: ['j30', 'j27'], J3: ['h30', 'B-31'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VEE', 'B-': 'GND' },
  },
  stripboard: { size: [24, 10], parts: { J1: ['A1', 'I1', 'J1'], R2: ['E3', 'I3'], R1: ['H5', 'F5'], C2: ['E7', 'D7'], C1: ['F9', 'I9'], J2: ['D10', 'I10'], U1: 'D12',
    J3: ['H16', 'I16'], R3: ['C17', 'F17'], C4: ['A18', 'B18'], C3: ['F19', 'E19'], C5: ['I20', 'J20'], D1: ['F21', 'B21'], D2: ['E22', 'B22'] } },
  pcb: { size: [50.8, 43.18], parts: { J1: [3.81, 3.81, 0], C4: [8.89, 3.81, 0], C5: [17.78, 3.81, 0], U1: [25.4, 15.24, 0], R2: [6.35, 12.7, 0], C2: [8.89, 17.78, 0], R1: [6.35, 22.86, 0], C1: [8.89, 30.48, 0],
    R3: [36.83, 7.62, 0], C3: [36.83, 27.94, 0], D1: [24.13, 33.02, 0], D2: [36.83, 33.02, 0], J2: [46.99, 12.7, 0], J3: [46.99, 20.32, 0] } },
});
})(typeof self !== 'undefined' ? self : this);

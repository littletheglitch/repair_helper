// Circuit library group: op-amps — amplifiers and comparators.
(function (root) {
'use strict';
const CL = typeof module !== 'undefined' && module.exports ? require('../circuit-library-core.js') : root.CircuitLibrary;
CL.group({ id: 'opamp', title: 'Op-amps', order: 4, about: 'Operational amplifiers with negative feedback (amplifiers) and positive feedback (comparators with hysteresis).' });

// A dual op-amp's second half, unused: a follower with its input at ground, as the datasheets advise.
const supply = { ref: 'J1', type: 'CONN', pins: ['+', '0', '-'], value: '±9V supply', desc: 'two 9 V batteries in series, the middle as 0 V, or a dual bench supply', sim: { dual: 9 } };

CL.add({
  id: 'opamp-inverting',
  group: 'opamp',
  title: 'Inverting op-amp amplifier',
  summary: 'A TL072 with gain −R2/R1 = −4.7 on ±9 V: 1 V peak-to-peak in, 4.7 V out, upside down.',
  tags: ['op-amp', 'tl072', 'inverting amplifier', 'negative feedback', 'virtual ground', 'audio'],
  level: 2,
  parts: [
    supply,
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Input', desc: 'signal generator: 0.5 V peak, 1 kHz', sim: { sine: { va: 0.5, freq: 1000 } } },
    { ref: 'J3', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a scope or a 10 kΩ load', sim: { r: '10k' } },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'R2', type: 'R', value: '47k', mpn: 'MFR0W4F4702A50', lcsc: 'C58605' },
    { ref: 'C1', type: 'C', value: '100n', mpn: 'CC1H104MC1FD3F6C10MF', lcsc: 'C254085' },
    { ref: 'C2', type: 'C', value: '100n', mpn: 'CC1H104MC1FD3F6C10MF', lcsc: 'C254085' },
    { ref: 'U1', type: 'OPAMP2', value: 'TL072', mpn: 'TL072CP', lcsc: 'C7236' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.V+', 'C1.1'], VEE: ['J1.-', 'U1.V-', 'C2.2'], IN: ['J2.IN', 'R1.1'], INV: ['R1.2', 'R2.1', 'U1.INA-'], OUT: ['R2.2', 'U1.OUTA', 'J3.OUT'],
    UB: ['U1.INB-', 'U1.OUTB'], GND: ['J1.0', 'J2.GND', 'J3.GND', 'U1.INA+', 'U1.INB+', 'C1.2', 'C2.1'],
  },
  netRoles: { VEE: 'negative' },
  explain: [
    'With negative feedback an op-amp drives its output until its two inputs are at the same voltage. The + input is grounded, so the − input is held at 0 V too — a “virtual ground”. The input current is then Vin / R1, and since none of it can enter the op-amp it all flows through R2, making Vout = −Vin · R2 / R1 = −4.7 · Vin.',
    'The input impedance is just R1 (10 kΩ), because the − input sits at 0 V. The bandwidth is the gain-bandwidth product divided by the noise gain (1 + R2/R1): 3 MHz / 5.7 ≈ 530 kHz for the TL072 — see the AC sweep.',
    'The output can swing only to about 1.5 V from each rail on a TL072, so ±9 V supplies give roughly ±7.5 V before it clips. C1 and C2 are the 100 nF decoupling capacitors every op-amp wants right at its supply pins. The second amplifier in the package is unused: wired as a follower with its input at ground, it sits quietly instead of oscillating.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '3m', points: 1500, fstart: '10', fstop: '10meg', acin: 'J2', acout: 'out' },
  expect: [
    { what: 'pp', probe: 'out', value: 4.7, tol: 0.03, why: '1 V p-p × 4.7' },
    { what: 'gain', probe: 'out', f: 1000, value: 4.7, tol: 0.02, why: '|R2 / R1| at 1 kHz' },
  ],
  schematic: { J1P: [-8, -4, 1], J1N: [-8, 4, 1], C1: [-4, -4, 1], C2: [-4, 4, 1], J2: [0, 1, 1], R1: [4, -1, 0], R2: [10, -5, 0], U1A: [10, 0, 0], J3: [16, 2, 1], U1B: [10, 10, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3', 'B+3'], J2: ['a14', 'T-15'], R1: ['c14', 'c21'], R2: ['b21', 'b17'], U1: 'e20', J3: ['a16', 'T-16'], C1: ['T+27', 'T-27'], C2: ['B-27', 'B+27'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VEE', 'B-': 'GND' },
  },
  stripboard: { size: [20, 10], parts: { J1: ['A1', 'I1', 'J1'], J2: ['H1', 'I2'], R1: ['H4', 'D4'], R2: ['D6', 'C6'], U1: 'C8', J3: ['C2', 'I3'], C1: ['A15', 'B15'], C2: ['I17', 'J17'] } },
  pcb: { size: [45.72, 33.02], parts: { J1: [3.81, 3.81, 0], J2: [3.81, 21.59, 0], R1: [6.35, 12.7, 0], R2: [8.89, 6.35, 0], U1: [19.05, 10.16, 0], J3: [41.91, 10.16, 0], C1: [31.75, 3.81, 0], C2: [31.75, 27.94, 0] } },
});

CL.add({
  id: 'opamp-noninverting',
  group: 'opamp',
  title: 'Non-inverting op-amp amplifier',
  summary: 'An NE5532 with gain 1 + R2/R1 = 3.2 and a very high input impedance, on ±9 V.',
  tags: ['op-amp', 'ne5532', 'non-inverting amplifier', 'negative feedback', 'audio', 'buffer'],
  level: 2,
  parts: [
    supply,
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Input', desc: 'signal generator: 1 V peak, 1 kHz', sim: { sine: { va: 1, freq: 1000 } } },
    { ref: 'J3', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a scope or a 10 kΩ load', sim: { r: '10k' } },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'R2', type: 'R', value: '22k', mpn: 'MFR0W4F2202A50', lcsc: 'C58612' },
    { ref: 'R3', type: 'R', value: '100k', mpn: 'MFR0W4F1003A50', lcsc: 'C58597' },
    { ref: 'C1', type: 'C', value: '100n', mpn: 'CC1H104MC1FD3F6C10MF', lcsc: 'C254085' },
    { ref: 'C2', type: 'C', value: '100n', mpn: 'CC1H104MC1FD3F6C10MF', lcsc: 'C254085' },
    { ref: 'U1', type: 'OPAMP2', value: 'NE5532', mpn: 'NE5532P' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.V+', 'C1.1'], VEE: ['J1.-', 'U1.V-', 'C2.2'], IN: ['J2.IN', 'U1.INA+', 'R3.1'], FB: ['R1.1', 'R2.1', 'U1.INA-'], OUT: ['R2.2', 'U1.OUTA', 'J3.OUT'],
    UB: ['U1.INB-', 'U1.OUTB'], GND: ['J1.0', 'J2.GND', 'J3.GND', 'R1.2', 'R3.2', 'U1.INB+', 'C1.2', 'C2.1'],
  },
  netRoles: { VEE: 'negative' },
  explain: [
    'The signal goes straight into the + input; R2 and R1 feed back a fraction R1 / (R1 + R2) of the output to the − input. The op-amp makes the two inputs equal, so Vout · R1 / (R1 + R2) = Vin and the gain is 1 + R2 / R1 = 3.2 — never below 1, and the output is in phase with the input.',
    'The input draws almost no current, so the input impedance is set by R3 (100 kΩ), which only gives the input a DC path to ground when nothing is plugged in. With R2 = 0 and R1 left out this becomes a unity-gain buffer (voltage follower).',
    'The NE5532 is a low-noise audio op-amp with a 10 MHz gain-bandwidth product, so this stage is flat to about 3 MHz. Like the TL072 it cannot swing to its rails: keep the output within about ±7.5 V on ±9 V supplies.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '3m', points: 1500, fstart: '10', fstop: '10meg', acin: 'J2', acout: 'out' },
  expect: [
    { what: 'pp', probe: 'out', value: 6.4, tol: 0.03, why: '2 V p-p × (1 + 22k/10k)' },
    { what: 'gain', probe: 'out', f: 1000, value: 3.2, tol: 0.02, why: '1 + R2 / R1 at 1 kHz' },
  ],
  schematic: { J1P: [-8, -4, 1], J1N: [-8, 4, 1], C1: [-4, -4, 1], C2: [-4, 4, 1], J2: [0, 3, 1], R3: [4, 4, 1], R1: [6, -5, 1], R2: [11, -3, 0], U1A: [11, 2, 2], J3: [17, 4, 1], U1B: [11, 11, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3', 'B+3'], J2: ['a14', 'T-15'], R3: ['c14', 'c18'], U1: 'e20', R1: ['a21', 'T-25'], R2: ['b21', 'b17'], J3: ['a16', 'T-16'], C1: ['T+27', 'T-27'], C2: ['B-27', 'B+27'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VEE', 'B-': 'GND' },
    wires: [['b14', 'b22', '#e6b800']],
  },
  stripboard: { size: [20, 10], parts: { J1: ['A1', 'I1', 'J1'], J2: ['E1', 'I2'], R3: ['E3', 'I3'], U1: 'C8', R1: ['D5', 'I5'], R2: ['D6', 'C6'], J3: ['C2', 'I4'], C1: ['A15', 'B15'], C2: ['I17', 'J17'] } },
  pcb: { size: [45.72, 33.02], parts: { J1: [3.81, 3.81, 0], J2: [3.81, 21.59, 0], R3: [7.62, 26.67, 0], R1: [8.89, 6.35, 0], R2: [29.21, 21.59, 0], U1: [19.05, 10.16, 0], J3: [41.91, 10.16, 0], C1: [31.75, 3.81, 0], C2: [31.75, 27.94, 0] } },
});

CL.add({
  id: 'schmitt-comparator',
  group: 'opamp',
  title: 'Comparator with hysteresis (Schmitt trigger)',
  summary: 'An LM358 on 9 V turns a slow, noisy signal into clean edges, switching at 4.95 V going up and 4.2 V coming down.',
  tags: ['comparator', 'schmitt trigger', 'hysteresis', 'positive feedback', 'lm358', 'single supply'],
  level: 3,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9V supply', sim: { dc: 9 } },
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Input', desc: 'a slow signal: 4.5 V ± 3 V at 100 Hz', sim: { sine: { vo: 4.5, va: 3, freq: 100 } } },
    { ref: 'J3', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a logic input or a scope (simulated as 10 kΩ)', sim: { r: '10k' } },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'R2', type: 'R', value: '100k', mpn: 'MFR0W4F1003A50', lcsc: 'C58597' },
    { ref: 'R3', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'R4', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'C1', type: 'C', value: '100n', mpn: 'CC1H104MC1FD3F6C10MF', lcsc: 'C254085' },
    { ref: 'U1', type: 'OPAMP2', value: 'LM358', mpn: 'LM358N', lcsc: 'C434570' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.V+', 'R3.1', 'C1.1'], IN: ['J2.IN', 'R1.1'], POS: ['R1.2', 'R2.1', 'U1.INA+'], REF: ['R3.2', 'R4.1', 'U1.INA-'], OUT: ['R2.2', 'U1.OUTA', 'J3.OUT'],
    UB: ['U1.INB-', 'U1.OUTB'], GND: ['J1.-', 'J2.GND', 'J3.GND', 'R4.2', 'U1.V-', 'U1.INB+', 'C1.2'],
  },
  explain: [
    'R3 and R4 hold the − input at half the supply, 4.5 V — the reference. The input reaches the + input through R1, and R2 feeds the output back to it: positive feedback. While the output is low (≈ 0 V) the + input sits a little below the input, so the input must climb to (4.5 · 110k − 0 · 10k) / 100k ≈ 4.95 V before the output flips high. Once high (≈ 7.5 V on an LM358 at 9 V), R2 pulls the + input up, and the input has to fall to (4.5 · 110k − 7.5 · 10k) / 100k = 4.2 V to flip it back.',
    'That 0.75 V of hysteresis is the point: a plain comparator chatters on a slow or noisy signal as it wanders around the threshold; this one switches once per crossing. Widen it by raising R1 / R2.',
    'The LM358 is a general-purpose op-amp used here as a comparator; its output swings to ground but only to about 1.5 V below its supply. A real comparator (LM393, open collector with a pull-up) switches faster. The unused half is a follower with its input at ground, which is inside the LM358’s input range.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'out', net: 'OUT' }, { name: 'pos', net: 'POS' }],
  analysis: { tstop: '100m', points: 5000 },
  expect: [
    { what: 'freq', probe: 'out', value: 100, tol: 0.02, why: 'one clean pulse per input cycle' },
    { what: 'duty', probe: 'out', value: 0.492, abs: 0.02, why: 'high from 4.95 V rising to 4.2 V falling: 177° of 360°' },
    { what: 'max', probe: 'out', value: 7.5, tol: 0.03, why: 'LM358 high: about 1.5 V below the supply' },
    { what: 'min', probe: 'out', value: 0.02, abs: 0.05, why: 'LM358 low: close to ground' },
  ],
  schematic: { J1: [-6, -4, 1], C1: [-3, -4, 1], J2: [0, 4, 1], R1: [4, 2, 0], R2: [10, 7, 0], R3: [4, -6, 1], R4: [4, -2, 1], U1A: [10, 1, 0], J3: [16, 3, 1], U1B: [10, 13, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], C1: ['T+9', 'T-9'], J2: ['a14', 'T-15'], R1: ['c14', 'c22'], R2: ['b22', 'b17'], U1: 'e20', R3: ['T+19', 'a21'], R4: ['b21', 'T-21'], J3: ['a17', 'T-17'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VCC', 'B-': 'GND' },
  },
  stripboard: { size: [20, 10], parts: { J1: ['A1', 'J1'], C1: ['A19', 'B19'], J2: ['G1', 'J2'], R1: ['G4', 'E4'], R2: ['E6', 'C6'], U1: 'C8', R3: ['A5', 'D5'], R4: ['D7', 'J7'], J3: ['C2', 'J3'] } },
  pcb: { size: [45.72, 30.48], parts: { J1: [3.81, 3.81, 0], C1: [8.89, 3.81, 0], J2: [3.81, 20.32, 0], R1: [6.35, 15.24, 0], R2: [8.89, 25.4, 0], U1: [19.05, 10.16, 0], R3: [30.48, 7.62, 0], R4: [30.48, 12.7, 0], J3: [41.91, 20.32, 0] } },
});
CL.add({
  id: 'opamp-follower',
  group: 'opamp',
  title: 'Voltage follower (unity-gain buffer)',
  summary: 'An LM358 copies a 100 kΩ pot’s wiper voltage, 2.7 V, onto a 1 kΩ load that would otherwise pull it down to 0.12 V.',
  tags: ['op-amp', 'lm358', 'voltage follower', 'buffer', 'unity gain', 'impedance', 'single supply'],
  level: 1,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9V supply', desc: 'a 9 V battery or bench supply', sim: { dc: 9 } },
    { ref: 'C1', type: 'C', value: '100n', mpn: 'CC1H104MC1FD3F6C10MF', lcsc: 'C254085' },
    { ref: 'RV1', type: 'POT', value: '100k', pos: 0.7, mpn: '3296W-1-104LF', desc: 'sets the voltage (simulated with the wiper 30 % up from the ground end)' },
    { ref: 'U1', type: 'OPAMP2', value: 'LM358', mpn: 'LM358N', lcsc: 'C434570' },
    { ref: 'J2', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'a 1 kΩ load', sim: { r: '1k' } },
  ],
  nets: {
    VCC: ['J1.+', 'C1.1', 'RV1.1', 'U1.V+'], SET: ['RV1.W', 'U1.INA+'], OUT: ['U1.OUTA', 'U1.INA-', 'J2.OUT'],
    UB: ['U1.INB-', 'U1.OUTB'], GND: ['J1.-', 'C1.2', 'RV1.3', 'U1.V-', 'U1.INB+', 'J2.GND'],
  },
  explain: [
    'The output is wired straight back to the − input, so the feedback fraction is 1: the op-amp drives its output until it equals the + input, and the gain is exactly 1. That sounds useless until you look at the impedances. The + input draws almost nothing (an LM358 takes about 20 nA), while the output can source or sink tens of milliamps — so the follower copies a voltage from something that cannot supply current onto something that needs it.',
    'Here the voltage comes from a 100 kΩ trimmer at 30 %: 2.7 V, from a source impedance of 30 k ∥ 70 k = 21 kΩ. Hang a 1 kΩ load straight on the wiper and the divider collapses to about 0.12 V. Through the follower the load gets the full 2.7 V and 2.7 mA, and the pot never notices.',
    'The same trick buffers a sensor, a filter’s output, a reference or a capacitor’s voltage. The LM358 is chosen because its inputs and output work down to its negative rail (here ground), so a single 9 V supply is enough; its output only reaches about 7.5 V at the top. Its unused half is a follower with the input at ground, which keeps it quiet.',
  ],
  probes: [{ name: 'wiper', net: 'SET' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '1m', points: 100 },
  expect: [
    { what: 'dc', probe: 'out', value: 2.7, tol: 0.01, why: 'the wiper voltage, 0.3 × 9 V, unchanged by the 1 kΩ load' },
    { what: 'dc', probe: 'wiper', value: 2.7, tol: 0.01, why: 'the pot is not loaded at all' },
  ],
  schematic: { J1: [-6, 0, 1], C1: [-3, 0, 1], RV1: [2, 0, 1], U1A: [8, -1, 0], J2: [14, 1, 1], U1B: [8, 8, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], C1: ['T+9', 'T-9'], RV1: ['c16', 'c15', 'c14'], U1: 'e20', J2: ['a26', 'T-27'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VCC', 'B-': 'GND' },
  },
  stripboard: { size: [16, 8], parts: { J1: ['A1', 'H1'], RV1: ['D3', 'E3', 'F3'], U1: 'C7', C1: ['A13', 'B13'], J2: ['G15', 'H15'] } },
  pcb: { size: [38.1, 22.86], parts: { J1: [3.81, 3.81, 0], C1: [8.89, 3.81, 0], RV1: [8.89, 15.24, 0], U1: [19.05, 6.35, 0], J2: [34.29, 6.35, 0] } },
});
// ±9 V supply block shared by the dual-supply circuits below: schematic, breadboard, stripboard and decoupling.
const dec = (ref, desc) => ({ ref, type: 'C', value: '100n', mpn: 'CC1H104MC1FD3F6C10MF', lcsc: 'C254085', desc });
const SUP_SCH = { J1P: [-8, -4, 1], J1N: [-8, 4, 1], C1: [-4, -4, 1], C2: [-4, 4, 1] };
const SUP_RAILS = { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VEE', 'B-': 'GND' };

// two tones mixed: 0.5 V at 1 kHz and 1 V at 200 Hz; the inverted sum's peak-to-peak over one 5 ms period
const MIX = t => -(0.5 * Math.sin(2 * Math.PI * 1000 * t) + Math.sin(2 * Math.PI * 200 * t));
const MIX_PP = (() => { let lo = Infinity, hi = -Infinity; for (let i = 0; i <= 20000; i++) { const v = MIX(i * 5e-3 / 20000); lo = Math.min(lo, v); hi = Math.max(hi, v); } return hi - lo; })();
CL.add({
  id: 'opamp-summing-mixer',
  group: 'opamp',
  title: 'Summing amplifier (two-channel audio mixer)',
  summary: 'A TL072 inverting summer adds two signals through equal 10 kΩ resistors: Vout = −(V1 + V2), with no crosstalk between the inputs.',
  tags: ['op-amp', 'tl072', 'summing amplifier', 'mixer', 'audio', 'virtual ground', 'inverting'],
  level: 2,
  parts: [
    supply,
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Input 1', desc: 'a 1 kHz tone, 0.5 V peak', sim: { sine: { va: 0.5, freq: 1000 } } },
    { ref: 'J3', type: 'CONN', pins: ['IN', 'GND'], value: 'Input 2', desc: 'a 200 Hz tone, 1 V peak', sim: { sine: { va: 1, freq: 200 } } },
    { ref: 'J4', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to an amplifier or a scope (simulated as 10 kΩ)', sim: { r: '10k' } },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'R2', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'R3', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436', desc: 'feedback: sets the gain of every channel' },
    dec('C1'), dec('C2'),
    { ref: 'U1', type: 'OPAMP2', value: 'TL072', mpn: 'TL072CP', lcsc: 'C7236' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.V+', 'C1.1'], VEE: ['J1.-', 'U1.V-', 'C2.2'], IN1: ['J2.IN', 'R1.1'], IN2: ['J3.IN', 'R2.1'],
    SUM: ['R1.2', 'R2.2', 'R3.1', 'U1.INA-'], OUT: ['R3.2', 'U1.OUTA', 'J4.OUT'],
    UB: ['U1.INB-', 'U1.OUTB'], GND: ['J1.0', 'J2.GND', 'J3.GND', 'J4.GND', 'U1.INA+', 'U1.INB+', 'C1.2', 'C2.1'],
  },
  netRoles: { VEE: 'negative' },
  explain: [
    'This is the inverting amplifier with a second input resistor. The − input is a virtual ground (held at 0 V because the + input is grounded), so each input drives a current V / R into it on its own: V1 / R1 and V2 / R2. Those currents add at the summing node and all of them must leave through the feedback resistor, so Vout = −R3 · (V1 / R1 + V2 / R2). With all three resistors 10 kΩ that is simply −(V1 + V2).',
    'Because the summing node never moves, one input cannot push current back into another: turning one source up or unplugging it does not change what the other channel does. That is why mixing desks are built this way, and why a mixer made of plain resistors (which does load its sources and interact) is not. Make R1 or R2 a pot plus a fixed resistor for a volume control per channel, or change R3 for master gain.',
    'In the simulation a 1 kHz tone (0.5 V peak) rides on a 200 Hz tone (1 V peak); the output is their sum, upside down. Add a third channel with one more resistor. The output inverts — usually harmless for audio; follow it with a second inverting stage if the polarity matters.',
  ],
  probes: [{ name: 'in1', net: 'IN1' }, { name: 'in2', net: 'IN2' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '10m', points: 4000, fstart: '10', fstop: '1meg', acin: 'J2', acout: 'out' },
  expect: [
    { what: 'pp', probe: 'out', value: MIX_PP, tol: 0.02, why: 'the two tones added (and inverted)' },
    { what: 'avg', probe: 'out', value: 0, abs: 0.02, why: 'no DC: both inputs are pure tones' },
    { what: 'gain', probe: 'out', f: 1000, value: 1, tol: 0.02, why: 'R3 / R1 for channel 1' },
  ],
  schematic: { ...SUP_SCH, J2: [0, 1, 1], R1: [4, -1, 0], J3: [0, 7, 1], R2: [4, 5, 0], R3: [10, -5, 0], U1A: [10, 0, 0], J4: [16, 2, 1], U1B: [10, 12, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3', 'B+3'], J2: ['a10', 'T-11'], R1: ['c10', 'c21'], J3: ['j12', 'B-12'], R2: ['h12', 'h17'], R3: ['b21', 'b17'], U1: 'e20', J4: ['a16', 'T-16'], C1: ['T+27', 'T-27'], C2: ['B-27', 'B+27'] },
    rails: SUP_RAILS,
  },
  stripboard: { size: [20, 10], parts: { J1: ['A1', 'I1', 'J1'], J2: ['H1', 'I2'], J3: ['G1', 'I3'], R1: ['H4', 'D4'], R2: ['G5', 'D5'], R3: ['D6', 'C6'], U1: 'C8', J4: ['C2', 'I4'], C1: ['A15', 'B15'], C2: ['I17', 'J17'] } },
  pcb: { size: [45.72, 38.1], parts: { J1: [3.81, 3.81, 0], J2: [3.81, 20.32, 0], J3: [3.81, 29.21, 0], R1: [7.62, 12.7, 0], R2: [8.89, 26.67, 0], R3: [8.89, 7.62, 0], U1: [21.59, 12.7, 0], J4: [41.91, 12.7, 0], C1: [33.02, 3.81, 0], C2: [33.02, 30.48, 0] } },
});

CL.add({
  id: 'opamp-difference',
  group: 'opamp',
  title: 'Difference amplifier',
  summary: 'Four resistors and a TL072 amplify the difference between two inputs by 4.7 and ignore the 2 V they have in common.',
  tags: ['op-amp', 'tl072', 'difference amplifier', 'differential', 'common-mode rejection', 'subtractor'],
  level: 2,
  parts: [
    supply,
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Input +', desc: '2 V with a 0.2 V peak, 1 kHz signal on it', sim: { sine: { vo: 2, va: 0.2, freq: 1000 } } },
    { ref: 'J3', type: 'CONN', pins: ['IN', 'GND'], value: 'Input −', desc: 'a steady 2 V (the common-mode level)', sim: { dc: 2 } },
    { ref: 'J4', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a scope or a 10 kΩ load', sim: { r: '10k' } },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'R2', type: 'R', value: '47k', mpn: 'MFR0W4F4702A50', lcsc: 'C58605' },
    { ref: 'R3', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'R4', type: 'R', value: '47k', mpn: 'MFR0W4F4702A50', lcsc: 'C58605' },
    dec('C1'), dec('C2'),
    { ref: 'U1', type: 'OPAMP2', value: 'TL072', mpn: 'TL072CP', lcsc: 'C7236' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.V+', 'C1.1'], VEE: ['J1.-', 'U1.V-', 'C2.2'], INP: ['J2.IN', 'R3.1'], INN: ['J3.IN', 'R1.1'],
    INV: ['R1.2', 'R2.1', 'U1.INA-'], NONINV: ['R3.2', 'R4.1', 'U1.INA+'], OUT: ['R2.2', 'U1.OUTA', 'J4.OUT'],
    UB: ['U1.INB-', 'U1.OUTB'], GND: ['J1.0', 'J2.GND', 'J3.GND', 'J4.GND', 'R4.2', 'U1.INB+', 'C1.2', 'C2.1'],
  },
  netRoles: { VEE: 'negative' },
  explain: [
    'The op-amp is an inverting amplifier for the − input (gain −R2 / R1) and, through the R3–R4 divider, a non-inverting one for the + input (R4 / (R3 + R4) × (1 + R2 / R1)). With R2 / R1 = R4 / R3 those two gains are equal and opposite, so Vout = (R2 / R1) · (V+ − V−) = 4.7 × the difference. Anything the inputs share — the common-mode voltage — cancels.',
    'Here both inputs sit at 2 V and only the + input carries a 0.2 V signal. The output is a clean 1.88 V peak-to-peak sine centred on 0 V: the 2 V is gone. This is how you measure a small signal riding on a large voltage, such as the drop across a current-sense resistor in the positive supply line, or a sensor wired as a bridge.',
    'How well the common mode cancels (the common-mode rejection) depends on the two resistor ratios matching: with 1 % resistors the error can be a few percent of the common-mode voltage. Use 0.1 % resistors, a matched network, or a trimmer in R4 for better. Its other weakness is that each input is loaded (by R1 and by R3 + R4), which the instrumentation amplifier fixes with two buffers.',
  ],
  probes: [{ name: 'in+', net: 'INP' }, { name: 'in−', net: 'INN' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '4m', points: 2000, fstart: '10', fstop: '1meg', acin: 'J2', acout: 'out' },
  expect: [
    { what: 'pp', probe: 'out', value: 2 * 0.2 * 4.7, tol: 0.02, why: '(R2 / R1) × 0.4 V p-p difference' },
    { what: 'avg', probe: 'out', value: 0, abs: 0.02, why: 'the 2 V common to both inputs is rejected' },
    { what: 'gain', probe: 'out', f: 1000, value: 47 / 57 * (1 + 4.7), tol: 0.02, why: 'from the + input alone: R4 / (R3 + R4) × (1 + R2 / R1)' },
  ],
  schematic: { ...SUP_SCH, J3: [0, 1, 1], R1: [6, -1, 0], R2: [12, -5, 0], U1A: [12, 0, 0], J2: [0, 9, 1], R3: [6, 7, 0], R4: [10, 9, 1], J4: [18, 2, 1], U1B: [12, 15, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3', 'B+3'], J3: ['a14', 'T-15'], R1: ['c14', 'c21'], R2: ['b21', 'b17'], J4: ['a16', 'T-16'], U1: 'e20', R4: ['a22', 'T-24'], J2: ['j11', 'B-11'], R3: ['h11', 'h17'], C1: ['T+27', 'T-27'], C2: ['B-28', 'B+28'] },
    rails: SUP_RAILS,
  },
  stripboard: { size: [20, 10], parts: { J1: ['A1', 'I1', 'J1'], J3: ['H1', 'I2'], R1: ['H4', 'D4'], R2: ['D6', 'C6'], J4: ['C2', 'I3'], J2: ['G1', 'I4'], R3: ['G5', 'E5'], U1: 'C8', R4: ['E7', 'I7'], C1: ['A15', 'B15'], C2: ['I17', 'J17'] } },
  pcb: { size: [48.26, 38.1], parts: { J1: [3.81, 3.81, 0], J3: [3.81, 16.51, 0], J2: [3.81, 27.94, 0], R1: [8.89, 12.7, 0], R2: [8.89, 7.62, 0], R3: [8.89, 24.13, 0], R4: [21.59, 30.48, 0], U1: [22.86, 12.7, 0], J4: [44.45, 12.7, 0], C1: [35.56, 3.81, 0], C2: [35.56, 21.59, 0] } },
});

CL.add({
  id: 'opamp-integrator',
  group: 'opamp',
  title: 'Integrator (square to triangle)',
  summary: 'R1 and C3 around a TL072 integrate a ±1 V, 1 kHz square wave into a 0.5 V peak-to-peak triangle; R2 stops it drifting.',
  tags: ['op-amp', 'tl072', 'integrator', 'triangle wave', 'miller integrator', 'active filter'],
  level: 2,
  parts: [
    supply,
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Input', desc: 'a ±1 V, 1 kHz square wave', sim: { pulse: { v1: -1, v2: 1, td: 0, tr: '1µ', tf: '1µ', pw: '0.5m', per: '1m' } } },
    { ref: 'J3', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a scope or a 10 kΩ load', sim: { r: '10k' } },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'R2', type: 'R', value: '1meg', mpn: 'MFR0W4F1004A50', lcsc: 'C58596', desc: 'limits the DC gain to 100 so offsets cannot drift the output into a rail' },
    { ref: 'C3', type: 'C', value: '100n', ic: '0', mpn: 'B32529C1104J289', lcsc: 'C15523', desc: 'integrating capacitor (film)' },
    dec('C1'), dec('C2'),
    { ref: 'U1', type: 'OPAMP2', value: 'TL072', mpn: 'TL072CP', lcsc: 'C7236' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.V+', 'C1.1'], VEE: ['J1.-', 'U1.V-', 'C2.2'], IN: ['J2.IN', 'R1.1'], INV: ['R1.2', 'R2.1', 'C3.1', 'U1.INA-'], OUT: ['R2.2', 'C3.2', 'U1.OUTA', 'J3.OUT'],
    UB: ['U1.INB-', 'U1.OUTB'], GND: ['J1.0', 'J2.GND', 'J3.GND', 'U1.INA+', 'U1.INB+', 'C1.2', 'C2.1'],
  },
  netRoles: { VEE: 'negative' },
  explain: [
    'Swap the inverting amplifier’s feedback resistor for a capacitor. The − input is still a virtual ground, so the input voltage sets a current Vin / R1 that cannot go anywhere but into C3. A capacitor’s voltage changes at I / C volts per second, so the output ramps at −Vin / (R1 · C3) = −1 V / 1 ms: Vout is minus the integral of Vin over time, divided by R1C3.',
    'A square wave in is a constant +1 V for half a period, then −1 V: the output ramps down for 0.5 ms (by 0.5 V), then up again — a triangle wave of 0.5 V peak-to-peak. For a sine, the integrator is a low-pass filter with a gain of 1 / (2πf · R1C3): 0.16 at 1 kHz, falling by 10× per decade, and the output lags the input by 90°.',
    'A perfect integrator has infinite gain at DC, so the op-amp’s tiny input offset (a few mV) would ramp the output into a rail within seconds. R2 across the capacitor caps the DC gain at R2 / R1 = 100 and the output settles instead; below f = 1 / (2π · R2 · C3) ≈ 1.6 Hz the circuit is an inverting amplifier, not an integrator. Use a film capacitor for C3: ceramic capacitors change value with voltage. C3 starts discharged (the simulation’s initial condition), so the triangle first sits 0.25 V low and drifts to centre on 0 V over a few R2C3 = 0.1 s time constants.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '10m', points: 4000, fstart: '1', fstop: '1meg', acin: 'J2', acout: 'out' },
  expect: [
    { what: 'pp', probe: 'out', value: 0.5, tol: 0.03, why: '1 V × 0.5 ms / (R1 · C3)' },
    { what: 'gain', probe: 'out', f: 1000, value: 1 / (2 * Math.PI * 1000 * 1e-3), tol: 0.03, why: '1 / (2πf · R1C3) at 1 kHz' },
    { what: 'gain', probe: 'out', f: 1, value: 100 / Math.hypot(1, 2 * Math.PI * 1 * 0.1), tol: 0.03, why: 'at 1 Hz R2 takes over: (R2 / R1) / |1 + j2πf R2C3|' },
  ],
  schematic: { ...SUP_SCH, J2: [0, 1, 1], R1: [4, -1, 0], R2: [10, -5, 0], C3: [10, -8, 0], U1A: [10, 0, 0], J3: [16, 2, 1], U1B: [10, 12, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3', 'B+3'], J2: ['a14', 'T-15'], R1: ['c14', 'c21'], R2: ['b21', 'b17'], C3: ['a21', 'a19'], U1: 'e20', J3: ['a16', 'T-16'], C1: ['T+27', 'T-27'], C2: ['B-27', 'B+27'] },
    rails: SUP_RAILS,
  },
  stripboard: { size: [20, 10], parts: { J1: ['A1', 'I1', 'J1'], J2: ['H1', 'I2'], R1: ['H4', 'D4'], C3: ['D5', 'C5'], R2: ['D6', 'C6'], U1: 'C8', J3: ['C2', 'I3'], C1: ['A15', 'B15'], C2: ['I17', 'J17'] } },
  pcb: { size: [45.72, 33.02], parts: { J1: [3.81, 3.81, 0], J2: [3.81, 21.59, 0], R1: [6.35, 15.24, 0], R2: [8.89, 10.16, 0], C3: [11.43, 5.08, 0], U1: [21.59, 10.16, 0], J3: [41.91, 12.7, 0], C1: [33.02, 3.81, 0], C2: [33.02, 27.94, 0] } },
});

// a triangle wave in: ±1 V, 1 kHz (2000 V/s each way); the differentiator's output is −R2·C3·dV/dt
const DIFF_T = 10e3 * 47e-9;
CL.add({
  id: 'opamp-differentiator',
  group: 'opamp',
  title: 'Differentiator (triangle to square)',
  summary: 'C3 and R2 around a TL072 turn a ±1 V, 1 kHz triangle into a ±1.9 V square: the output is the input’s slope × −R2C3.',
  tags: ['op-amp', 'tl072', 'differentiator', 'square wave', 'high pass', 'active filter'],
  level: 3,
  parts: [
    supply,
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Input', desc: 'a ±1 V, 1 kHz triangle wave', sim: { pulse: { v1: -1, v2: 1, td: 0, tr: '0.5m', tf: '0.5m', pw: '0', per: '1m' } } },
    { ref: 'J3', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a scope or a 10 kΩ load', sim: { r: '10k' } },
    { ref: 'R1', type: 'R', value: '470', mpn: 'MFR0W4F4700A50', lcsc: 'C58592', desc: 'limits the gain at high frequencies' },
    { ref: 'C3', type: 'C', value: '47n', mpn: 'C241J473J20C000', lcsc: 'C2979628', desc: 'differentiating capacitor (film)' },
    { ref: 'R2', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'C4', type: 'C', value: '1n', mpn: 'Ceramic 1 nF C0G', desc: 'rolls off the top end' },
    dec('C1'), dec('C2'),
    { ref: 'U1', type: 'OPAMP2', value: 'TL072', mpn: 'TL072CP', lcsc: 'C7236' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.V+', 'C1.1'], VEE: ['J1.-', 'U1.V-', 'C2.2'], IN: ['J2.IN', 'R1.1'], MID: ['R1.2', 'C3.1'], INV: ['C3.2', 'R2.1', 'C4.1', 'U1.INA-'], OUT: ['R2.2', 'C4.2', 'U1.OUTA', 'J3.OUT'],
    UB: ['U1.INB-', 'U1.OUTB'], GND: ['J1.0', 'J2.GND', 'J3.GND', 'U1.INA+', 'U1.INB+', 'C1.2', 'C2.1'],
  },
  netRoles: { VEE: 'negative' },
  explain: [
    'The mirror image of the integrator: the capacitor is at the input and the resistor in the feedback path. A capacitor passes a current C · dV/dt, proportional to how fast its voltage changes; with the − input at virtual ground all of that flows through R2, so Vout = −R2 · C3 · dVin/dt. The output is the slope of the input.',
    'A triangle wave has two slopes: +4 V/ms rising (−1 V to +1 V in 0.5 ms) and −4 V/ms falling. Multiply by R2 · C3 = 0.47 ms and the output is a square wave of ∓1.88 V. For a sine the gain is 2πf · R2C3 — it rises 20 dB per decade, a high-pass filter that never stops rising.',
    'That rising gain is the trouble with a bare differentiator: it amplifies high-frequency noise without limit, and the feedback network combined with the op-amp’s own roll-off makes it ring or oscillate. R1 in series with C3 caps the gain at R2 / R1 ≈ 21 above 1 / (2π · R1 · C3) ≈ 7 kHz, and C4 across R2 rolls it off above 1 / (2π · R2 · C4) ≈ 16 kHz. Below those frequencies it differentiates; above, it is a tame band-pass. The square wave’s edges are rounded over about R1C3 = 22 µs for the same reason.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '4m', points: 4000, fstart: '10', fstop: '1meg', acin: 'J2', acout: 'out' },
  expect: [
    { what: 'pp', probe: 'out', value: 2 * 4000 * DIFF_T, tol: 0.03, why: '2 × R2C3 × 4 V/ms' },
    { what: 'gain', probe: 'out', f: 100, value: 2 * Math.PI * 100 * DIFF_T, tol: 0.03, why: '2πf · R2C3 at 100 Hz' },
  ],
  schematic: { ...SUP_SCH, J2: [-1, 1, 1], R1: [2, -1, 0], C3: [6, -1, 0], R2: [12, -5, 0], C4: [12, -8, 0], U1A: [12, 0, 0], J3: [18, 2, 1], U1B: [12, 12, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3', 'B+3'], J2: ['a10', 'T-10'], R1: ['c10', 'c14'], C3: ['d14', 'd16'], R2: ['b16', 'b20'], C4: ['a16', 'a18'], U1: 'e20', J3: ['b18', 'T-17'], C1: ['T+27', 'T-27'], C2: ['B-27', 'B+27'] },
    rails: SUP_RAILS,
  },
  stripboard: { size: [20, 10], parts: { J1: ['A1', 'I1', 'J1'], J2: ['H1', 'I2'], R1: ['H2', 'D2'], C3: ['D3', 'D5'], R2: ['D6', 'C6'], C4: ['D7', 'C7'], U1: 'C8', J3: ['C2', 'I3'], C1: ['A15', 'B15'], C2: ['I17', 'J17'] } },
  pcb: { size: [45.72, 33.02], parts: { J1: [3.81, 3.81, 0], J2: [3.81, 21.59, 0], R1: [6.35, 27.94, 0], C3: [7.62, 15.24, 0], R2: [8.89, 10.16, 0], C4: [11.43, 5.08, 0], U1: [21.59, 10.16, 0], J3: [41.91, 12.7, 0], C1: [33.02, 3.81, 0], C2: [33.02, 27.94, 0] } },
});
const d4148 = (ref, desc) => ({ ref, type: 'D', value: '1N4148', mpn: '1N4148', lcsc: 'C402212', fp: 'Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal', desc });
CL.add({
  id: 'opamp-precision-rectifier',
  group: 'opamp',
  title: 'Precision half-wave rectifier',
  summary: 'Two 1N4148s inside a TL072’s feedback loop rectify a 0.5 V signal perfectly — a plain diode would not even turn on.',
  tags: ['op-amp', 'tl072', 'precision rectifier', 'superdiode', 'half wave', '1n4148', 'ac to dc'],
  level: 3,
  parts: [
    supply,
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Input', desc: 'a 0.5 V peak, 1 kHz signal', sim: { sine: { va: 0.5, freq: 1000 } } },
    { ref: 'J3', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a scope or a 10 kΩ load', sim: { r: '10k' } },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'R2', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    d4148('D1', 'conducts on positive inputs, keeping the op-amp out of saturation'),
    d4148('D2', 'conducts on negative inputs, passing them to the output'),
    dec('C1'), dec('C2'),
    { ref: 'U1', type: 'OPAMP2', value: 'TL072', mpn: 'TL072CP', lcsc: 'C7236' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.V+', 'C1.1'], VEE: ['J1.-', 'U1.V-', 'C2.2'], IN: ['J2.IN', 'R1.1'], INV: ['R1.2', 'R2.1', 'D1.A', 'U1.INA-'],
    OA: ['U1.OUTA', 'D1.K', 'D2.A'], OUT: ['D2.K', 'R2.2', 'J3.OUT'],
    UB: ['U1.INB-', 'U1.OUTB'], GND: ['J1.0', 'J2.GND', 'J3.GND', 'U1.INA+', 'U1.INB+', 'C1.2', 'C2.1'],
  },
  netRoles: { VEE: 'negative' },
  explain: [
    'A silicon diode needs about 0.6 V before it conducts, so on its own it cannot rectify a 0.5 V signal at all, and it distorts anything a few volts in size. Put the diode inside an op-amp’s feedback loop and the op-amp’s gain divides that 0.6 V by 100 000: the op-amp simply drives its output (OA in the plots) 0.6 V further, whatever it takes to make the feedback work.',
    'When the input goes negative, current flows from the op-amp’s output through D2 and R2 into the virtual-ground − input and out through R1. The stage is an ordinary inverting amplifier with gain −R2 / R1 = −1 and the output is +|Vin|; OA sits one diode drop above it. When the input goes positive, the output would have to go negative: instead D1 conducts and clamps OA to about −0.6 V, D2 turns off, and the output is held at 0 V through R2 by the virtual ground.',
    'The result is a perfect half-wave rectifier for the negative half-cycles, the building block of AC voltmeters, envelope followers and full-wave (absolute value) circuits. D1 matters for speed: without it the op-amp would saturate at the negative rail on every positive half-cycle, and climbing back out takes microseconds. Use fast small-signal diodes (1N4148) and an op-amp with a good slew rate; at high frequencies the op-amp’s jump across the diode drops is what limits it.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'out', net: 'OUT' }, { name: 'OA', net: 'OA' }],
  analysis: { tstop: '4m', points: 2000 },
  expect: [
    { what: 'max', probe: 'out', value: 0.5, tol: 0.02, why: 'negative peaks inverted with gain R2 / R1 = 1, no diode drop lost' },
    { what: 'min', probe: 'out', value: 0, abs: 0.01, why: 'positive half-cycles blocked' },
    { what: 'avg', probe: 'out', value: 0.5 / Math.PI, tol: 0.03, why: 'a half-wave rectified sine averages Vpeak / π' },
    { what: 'max', probe: 'OA', value: 0.98, abs: 0.1, why: 'the op-amp output sits a diode drop (≈ 0.5 V at 50 µA) above the output' },
  ],
  schematic: { ...SUP_SCH, J2: [2, 1, 1], R1: [6, -1, 0], U1A: [12, 0, 0], D1: [12, -4, 0], D2: [18, 0, 0], R2: [16, -7, 0], J3: [23, 2, 1], U1B: [12, 12, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3', 'B+3'], J2: ['a10', 'T-10'], R1: ['c10', 'c16'], R2: ['b16', 'b12'], D1: ['a19', 'a16'], D2: ['d12', 'd19'], J3: ['a12', 'T-12'], U1: 'e20', C1: ['T+27', 'T-27'], C2: ['B-27', 'B+27'] },
    rails: SUP_RAILS,
  },
  stripboard: { size: [20, 10], parts: { J1: ['A1', 'I1', 'J1'], J2: ['H1', 'I2'], R1: ['H4', 'D4'], D1: ['C5', 'D5'], D2: ['G6', 'C6'], R2: ['D7', 'G7'], J3: ['G2', 'I3'], U1: 'C8', C1: ['A15', 'B15'], C2: ['I17', 'J17'] }, links: [['F5', 'J5']] },
  pcb: { size: [45.72, 33.02], parts: { J1: [3.81, 3.81, 0], J2: [3.81, 21.59, 0], R1: [6.35, 15.24, 0], R2: [8.89, 10.16, 0], D1: [11.43, 5.08, 0], U1: [21.59, 10.16, 0], D2: [24.13, 22.86, 0], J3: [41.91, 12.7, 0], C1: [33.02, 3.81, 0], C2: [33.02, 27.94, 0] } },
});

CL.add({
  id: 'opamp-peak-detector',
  group: 'opamp',
  title: 'Peak detector (peak hold)',
  summary: 'A TL072 charges a 1 µF capacitor through a diode to the input’s peak, 2 V, and its second half buffers it; the 0.6 V diode drop disappears.',
  tags: ['op-amp', 'tl072', 'peak detector', 'peak hold', 'envelope', 'sample and hold', '1n4148'],
  level: 3,
  parts: [
    supply,
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Input', desc: 'a 2 V peak, 500 Hz signal', sim: { sine: { va: 2, freq: 500 } } },
    { ref: 'J3', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a meter, an ADC or a 10 kΩ load', sim: { r: '10k' } },
    d4148('D1', 'charges C3 but cannot discharge it'),
    { ref: 'C3', type: 'C', value: '1µ', ic: '0', mpn: 'C241J105J2SC000', lcsc: 'C2840382', desc: 'the hold capacitor (film, low leakage)' },
    { ref: 'R2', type: 'R', value: '1meg', mpn: 'MFR0W4F1004A50', lcsc: 'C58596', desc: 'bleeds C3 so the output can follow a falling peak (τ = 1 s)' },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436', desc: 'protects the − input' },
    dec('C1'), dec('C2'),
    { ref: 'U1', type: 'OPAMP2', value: 'TL072', mpn: 'TL072CP', lcsc: 'C7236' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.V+', 'C1.1'], VEE: ['J1.-', 'U1.V-', 'C2.2'], IN: ['J2.IN', 'U1.INA+'], FB: ['R1.2', 'U1.INA-'], OA: ['U1.OUTA', 'D1.A'],
    HOLD: ['D1.K', 'C3.1', 'R2.1', 'U1.INB+'], OUT: ['U1.OUTB', 'U1.INB-', 'R1.1', 'J3.OUT'],
    GND: ['J1.0', 'J2.GND', 'J3.GND', 'C3.2', 'R2.2', 'C1.2', 'C2.1'],
  },
  netRoles: { VEE: 'negative' },
  explain: [
    'A diode and a capacitor alone make a peak detector, but one that reads 0.6 V low and misses small signals entirely. Here U1A drives the diode, and its − input watches the buffered capacitor voltage. While the input is above the stored voltage, U1A’s output rises until the capacitor (through D1) matches the input exactly — the diode drop is inside the loop and cancelled. When the input falls below the stored peak, U1A’s output swings negative, D1 turns off, and C3 holds.',
    'U1B is a voltage follower: its JFET input draws picoamps, so it reads C3 without discharging it, and it drives the output and the feedback. Only R2 discharges C3, with a time constant R2 · C3 = 1 s — slow enough to hold each peak for a 500 Hz signal (it droops about 0.2 % between peaks) yet fast enough to follow the amplitude down when the signal gets quieter. Remove R2 for a true peak hold, and reset it with a switch across C3.',
    'In the simulation C3 starts empty, charges on the first rising quarter-cycle, and then sits at 2 V while OA dives to the negative rail between peaks. That saturation is this circuit’s weak point at higher frequencies: the op-amp needs time to come back out. Faster designs add a second diode to keep U1A’s output close by, and pick C3 small enough for the op-amp to charge it within the peak.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'out', net: 'OUT' }, { name: 'OA', net: 'OA' }],
  analysis: { tstop: '10m', points: 4000 },
  expect: [
    { what: 'max', probe: 'out', value: 2, tol: 0.01, why: 'C3 charged to the input’s peak, without the diode drop' },
    { what: 'min', probe: 'out', value: 2 * Math.exp(-2e-3 / 1), tol: 0.01, why: 'between peaks it droops only by e^(−t / R2C3)' },
    { what: 'min', probe: 'OA', value: -7.5, tol: 0.03, why: 'U1A saturates at its negative limit while C3 holds' },
  ],
  schematic: { ...SUP_SCH, J2: [4, 3, 1], U1A: [10, 0, 0], R1: [10, -5, 0], D1: [16, 0, 0], C3: [19, 3, 1], R2: [22, 3, 1], U1B: [29, 1, 0], J3: [34, 3, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3', 'B+3'], J2: ['a22', 'T-22'], D1: ['c15', 'c20'], C3: ['a15', 'T-15'], R2: ['d15', 'd11'], R1: ['b17', 'b21'], U1: 'e20', J3: ['j21', 'B-21'], C1: ['T+27', 'T-27'], C2: ['B-27', 'B+27'] },
    rails: SUP_RAILS,
  },
  stripboard: { size: [20, 10], parts: { J1: ['A1', 'I1', 'J1'], J2: ['E1', 'I2'], R1: ['G4', 'D4'], D1: ['H6', 'C6'], U1: 'C8', C3: ['H13', 'I13'], R2: ['H15', 'I15'], J3: ['G18', 'I18'], C1: ['A15', 'B15'], C2: ['I17', 'J17'] } },
  pcb: { size: [48.26, 33.02], parts: { J1: [3.81, 3.81, 0], J2: [3.81, 20.32, 0], R1: [8.89, 26.67, 0], U1: [19.05, 10.16, 0], D1: [30.48, 7.62, 0], C3: [31.75, 15.24, 0], R2: [30.48, 21.59, 0], J3: [44.45, 13.97, 0], C1: [8.89, 5.08, 0], C2: [35.56, 27.94, 0] } },
});

// window comparator: thresholds at ⅔ and ⅓ of 9 V; the input 4.5 V ± 2.5 V is outside 3…6 V while |sin| > 0.6
const WIN_DUTY = (Math.PI - 2 * Math.asin(0.6)) / Math.PI;
CL.add({
  id: 'window-comparator',
  group: 'opamp',
  title: 'Window comparator',
  summary: 'Both halves of an LM358 compare the input with 3 V and 6 V; two diodes OR their outputs and light an LED whenever the input leaves the window.',
  tags: ['comparator', 'window comparator', 'lm358', 'over voltage', 'under voltage', 'diode or', 'single supply', 'led'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9V supply', sim: { dc: 9 } },
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Input', desc: 'the voltage to watch (simulated as 4.5 V ± 2.5 V at 100 Hz)', sim: { sine: { vo: 4.5, va: 2.5, freq: 100 } } },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'R2', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'R3', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'U1', type: 'OPAMP2', value: 'LM358', mpn: 'LM358N', lcsc: 'C434570' },
    d4148('D1'), d4148('D2'),
    { ref: 'R4', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436', desc: 'pulls the output low when neither comparator is high' },
    { ref: 'R5', type: 'R', value: '1k', mpn: 'MFR0W4F1001A50', lcsc: 'C57435' },
    { ref: 'D3', type: 'LED', value: 'red', mpn: 'XL-502SURD', lcsc: 'C2895492' },
    { ref: 'C1', type: 'C', value: '100n', mpn: 'CC1H104MC1FD3F6C10MF', lcsc: 'C254085' },
  ],
  nets: {
    VCC: ['J1.+', 'R1.1', 'U1.V+', 'C1.1'], HI: ['R1.2', 'R2.1', 'U1.INA-'], LO: ['R2.2', 'R3.1', 'U1.INB+'], IN: ['J2.IN', 'U1.INA+', 'U1.INB-'],
    OA: ['U1.OUTA', 'D1.A'], OB: ['U1.OUTB', 'D2.A'], OUT: ['D1.K', 'D2.K', 'R4.1', 'R5.1'], LED_A: ['R5.2', 'D3.A'],
    GND: ['J1.-', 'J2.GND', 'R3.2', 'U1.V-', 'R4.2', 'D3.K', 'C1.2'],
  },
  explain: [
    'R1, R2 and R3 divide the 9 V supply into two thresholds: 6 V (HI) and 3 V (LO). U1A has the input on its + pin and 6 V on its − pin, so its output goes high when the input rises above 6 V. U1B is wired the other way round — the input on its − pin, 3 V on its + pin — so its output goes high when the input falls below 3 V. Inside the window, both outputs are low.',
    'D1 and D2 form a diode-OR: whichever comparator is high drives the output (about 7.5 − 0.6 ≈ 6.9 V), and the other one’s diode is reverse-biased so the two outputs never fight. R4 pulls the output down when both are low, and R5 and the LED show the fault. In the simulation the input swings 2 V to 7 V, crossing out of the window twice per cycle: the output pulses at 200 Hz and is high 59 % of the time.',
    'This is the classic over/under-voltage monitor — a battery that is too flat or overcharged, a sensor out of range. Move the window by changing the divider, add a little hysteresis to each comparator (as in the Schmitt trigger) if the input is noisy, or use an LM393 dual comparator with open-collector outputs, which can simply be wired together without diodes. The LM358 suits this because its inputs work down to 0 V on a single supply; above about 7.5 V on 9 V they stop working, so keep the input below that.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '40m', points: 4000, currents: ['R5'] },
  expect: [
    { what: 'freq', probe: 'out', value: 200, tol: 0.02, why: 'out of the window twice per 100 Hz cycle' },
    { what: 'duty', probe: 'out', value: WIN_DUTY, abs: 0.02, why: 'outside 3–6 V while |sin| > 0.6 of the 2.5 V swing' },
    { what: 'max', probe: 'out', value: 6.9, tol: 0.03, why: 'LM358 high (7.5 V) less a diode drop' },
    { what: 'imax', probe: 'R5', value: (6.9 - 1.9) / 1000, tol: 0.08, why: 'LED current when the input is out of range' },
  ],
  schematic: { J1: [-10, 0, 1], C1: [-7, 0, 1], J2: [-3, 2, 1], R1: [2, -7, 1], R2: [2, -2, 1], R3: [2, 3, 1], U1A: [10, -5, 0], U1B: [10, 4, 0], D1: [15, -5, 0], D2: [15, 4, 0], R4: [20, 2, 1], R5: [24, -2, 1], D3: [24, 3, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], C1: ['T+9', 'T-9'], R1: ['T+19', 'a21'], R2: ['c21', 'c17'], R3: ['a17', 'T-17'], J2: ['a22', 'T-22'], U1: 'e20', D1: ['d26', 'd20'], D2: ['g26', 'g21'], R4: ['a26', 'T-28'], R5: ['h26', 'h30'], D3: ['i31', 'i30'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VCC', 'B-': 'GND' },
  },
  stripboard: { size: [20, 10], parts: { J1: ['A1', 'J1'], C1: ['A3', 'B3'], J2: ['E1', 'J2'], R1: ['A5', 'D5'], R2: ['D6', 'G6'], R3: ['G5', 'J5'], U1: 'C8', D1: ['H3', 'C3'], D2: ['H13', 'D13'], R4: ['H15', 'J15'], R5: ['H17', 'I17'], D3: ['J19', 'I19'] } },
  pcb: { size: [50.8, 33.02], parts: { J1: [3.81, 3.81, 0], C1: [8.89, 3.81, 0], J2: [3.81, 20.32, 0], R1: [7.62, 10.16, 0], R2: [7.62, 15.24, 0], R3: [7.62, 26.67, 0], U1: [22.86, 10.16, 0], D1: [34.29, 5.08, 0], D2: [34.29, 20.32, 0], R4: [46.99, 15.24, 90], R5: [27.94, 26.67, 0], D3: [44.45, 26.67, 180] } },
});

CL.add({
  id: 'rail-splitter',
  group: 'opamp',
  title: 'Virtual ground (rail splitter)',
  summary: 'A TL072 follower holds a mid-supply rail at 4.5 V from one 9 V battery, so single-supply gear can run ±4.5 V circuits — even with unequal loads.',
  tags: ['op-amp', 'tl072', 'rail splitter', 'virtual ground', 'single supply', 'split supply', 'buffer'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9V battery', sim: { dc: 9 } },
    { ref: 'C1', type: 'C', value: '100n', mpn: 'CC1H104MC1FD3F6C10MF', lcsc: 'C254085' },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'R2', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'C3', type: 'C', value: '1µ', mpn: 'C241J105J2SC000', lcsc: 'C2840382', desc: 'filters the reference (supply noise and hum)' },
    { ref: 'U1', type: 'OPAMP2', value: 'TL072', mpn: 'TL072CP', lcsc: 'C7236' },
    { ref: 'J2', type: 'CONN', pins: ['+', '0'], value: 'Load +', desc: 'what the circuit draws from the + rail (simulated as 1 kΩ)', sim: { r: '1k' } },
    { ref: 'J3', type: 'CONN', pins: ['0', '-'], value: 'Load −', desc: 'what it draws from the − rail (simulated as 2.2 kΩ)', sim: { r: '2.2k' } },
  ],
  nets: {
    VCC: ['J1.+', 'C1.1', 'R1.1', 'U1.V+', 'J2.+'], REF: ['R1.2', 'R2.1', 'C3.1', 'U1.INA+'], VG: ['U1.OUTA', 'U1.INA-', 'U1.INB+', 'J2.0', 'J3.0'],
    UB: ['U1.INB-', 'U1.OUTB'], GND: ['J1.-', 'C1.2', 'R2.2', 'C3.2', 'U1.V-', 'J3.-'],
  },
  explain: [
    'Op-amp circuits are happiest with a ground halfway between two supplies, but a battery has only two terminals. R1 and R2 make the midpoint, 4.5 V — but a divider cannot supply current: the moment the circuit draws more from one rail than the other, the midpoint wanders. Here 4.5 mA flows in the upper load and only 2 mA in the lower one; with the divider alone the midpoint would sink to about 1.3 V.',
    'So U1A buffers it. As a voltage follower it holds its output — the new ground, VG — at the divider’s 4.5 V, sinking the 2.5 mA difference between the two loads (or sourcing it, if the imbalance is the other way). Everything powered from the three rails now sees +4.5 V, 0 V and −4.5 V. C3 keeps supply noise off the reference. The TL072 can sink or source about 20 mA; for more, add a pair of transistors after it, or use a dedicated rail-splitter chip such as the TLE2426.',
    'Real op-amps dislike driving big capacitors directly: if you put decoupling capacitors from VG to the rails, add a resistor of 10–100 Ω between the op-amp output and VG, and take the feedback from VG. Remember that this “ground” is not the battery’s negative terminal — anything referenced to earth (a scope ground clip, a mains-powered input) must connect to VG, not to J1’s −. The second half of the TL072 is an unused follower whose input sits at VG, inside its working range.',
  ],
  probes: [{ name: 'vg', net: 'VG' }, { name: 'ref', net: 'REF' }],
  analysis: { tstop: '1m', points: 100, currents: ['J2', 'J3'] },
  expect: [
    { what: 'dc', probe: 'vg', value: 4.5, tol: 0.005, why: 'held at the divider’s midpoint despite unequal loads' },
    { what: 'current', probe: 'J2', value: 4.5 / 1000, tol: 0.02, why: '4.5 V across the + load' },
    { what: 'current', probe: 'J3', value: 4.5 / 2200, tol: 0.02, why: '4.5 V across the − load; U1A sinks the difference' },
  ],
  schematic: { J1: [-6, 0, 1], C1: [-3, 0, 1], R1: [2, -3, 1], R2: [2, 3, 1], C3: [5, 3, 1], U1A: [10, -1, 0], J2: [16, -4, 1], J3: [16, 4, 1], U1B: [10, 9, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], C1: ['T+9', 'T-9'], R1: ['T+19', 'a22'], R2: ['b22', 'T-25'], C3: ['d22', 'd24'], U1: 'e20', J2: ['T+16', 'b20'], J3: ['c20', 'T-17'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VCC', 'B-': 'GND' },
  },
  stripboard: { size: [20, 10], parts: { J1: ['A1', 'J1'], R1: ['A5', 'E5'], R2: ['E6', 'J6'], C3: ['E3', 'F3'], U1: 'C8', C1: ['A14', 'B14'], J2: ['A18', 'G18'], J3: ['G19', 'J19'] } },
  pcb: { size: [40.64, 27.94], parts: { J1: [3.81, 3.81, 0], C1: [8.89, 3.81, 0], R1: [6.35, 11.43, 0], R2: [6.35, 16.51, 0], C3: [8.89, 21.59, 0], U1: [22.86, 7.62, 0], J2: [36.83, 5.08, 0], J3: [36.83, 15.24, 0] } },
});
const INA_G = 1 + 2 * 10e3 / 1e3;
CL.add({
  id: 'instrumentation-amplifier',
  group: 'opamp',
  title: 'Three-op-amp instrumentation amplifier',
  summary: 'Two TL072s: two buffers with a shared gain resistor and a difference amplifier make a gain of 1 + 2R/Rg = 21 with very high input impedance and the common mode rejected.',
  tags: ['op-amp', 'tl072', 'instrumentation amplifier', 'in-amp', 'differential', 'common-mode rejection', 'bridge', 'sensor'],
  level: 3,
  parts: [
    supply,
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Input +', desc: '2 V with a 50 mV peak, 1 kHz signal on it (one side of a sensor bridge)', sim: { sine: { vo: 2, va: 0.05, freq: 1000 } } },
    { ref: 'J3', type: 'CONN', pins: ['IN', 'GND'], value: 'Input −', desc: 'a steady 2 V (the other side of the bridge)', sim: { dc: 2 } },
    { ref: 'J4', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a scope, an ADC or a 10 kΩ load', sim: { r: '10k' } },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'R2', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'R3', type: 'R', value: '1k', mpn: 'MFR0W4F1001A50', lcsc: 'C57435', desc: 'Rg: sets the gain' },
    { ref: 'R4', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'R5', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'R6', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    { ref: 'R7', type: 'R', value: '10k', mpn: 'MFR0W4F1002A50', lcsc: 'C57436' },
    dec('C1'), dec('C2'), dec('C3'), dec('C4'),
    { ref: 'U1', type: 'OPAMP2', value: 'TL072', mpn: 'TL072CP', lcsc: 'C7236', desc: 'the two input buffers' },
    { ref: 'U2', type: 'OPAMP2', value: 'TL072', mpn: 'TL072CP', lcsc: 'C7236', desc: 'the difference amplifier (half unused)' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.V+', 'U2.V+', 'C1.1', 'C3.1'], VEE: ['J1.-', 'U1.V-', 'U2.V-', 'C2.2', 'C4.2'],
    INN: ['J3.IN', 'U1.INA+'], INP: ['J2.IN', 'U1.INB+'], FA: ['U1.INA-', 'R1.2', 'R3.1'], FB: ['U1.INB-', 'R2.2', 'R3.2'],
    OA: ['U1.OUTA', 'R1.1', 'R4.1'], OB: ['U1.OUTB', 'R2.1', 'R6.1'], INV2: ['R4.2', 'R5.1', 'U2.INA-'], NI2: ['R6.2', 'R7.1', 'U2.INA+'], OUT: ['R5.2', 'U2.OUTA', 'J4.OUT'],
    UB: ['U2.INB-', 'U2.OUTB'], GND: ['J1.0', 'J2.GND', 'J3.GND', 'J4.GND', 'R7.2', 'U2.INB+', 'C1.2', 'C2.1', 'C3.2', 'C4.1'],
  },
  netRoles: { VEE: 'negative' },
  explain: [
    'The difference amplifier rejects common-mode voltage but loads its inputs and needs four resistors changed to change its gain. The instrumentation amplifier puts a buffer in front of each input. Each input goes straight into an op-amp’s + pin, so the source sees a JFET input — teraohms — and the buffers’ feedback resistors R1 and R2 are joined through one gain resistor, Rg (R3).',
    'Each buffer holds its − input equal to its + input, so the whole input difference ΔV appears across Rg, and the current ΔV / Rg flows through R1, Rg and R2 in series. The difference between the two buffer outputs is therefore ΔV · (1 + 2R / Rg) = 21 ΔV here. The common-mode voltage, on the other hand, moves both ends of Rg together, no current flows, and it passes through the first stage with a gain of only 1. U2A, a unity-gain difference amplifier, then subtracts the two outputs and removes it.',
    'So one resistor sets the gain (Rg = 2R / (G − 1)), the common-mode rejection improves with gain (the first stage amplifies only the difference), and the inputs barely load the source — exactly what a strain-gauge bridge, a thermocouple or an ECG electrode needs. In the simulation both inputs sit at 2 V and one carries a 50 mV sine: the output is a 2.1 V peak-to-peak sine on 0 V. Single-chip in-amps (INA128, AD620) are this circuit with laser-trimmed resistors.',
  ],
  probes: [{ name: 'in+', net: 'INP' }, { name: 'OB', net: 'OB' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '4m', points: 2000, fstart: '10', fstop: '1meg', acin: 'J2', acout: 'out' },
  expect: [
    { what: 'pp', probe: 'out', value: 2 * 0.05 * INA_G, tol: 0.02, why: '(1 + 2R / Rg) × 0.1 V p-p' },
    { what: 'avg', probe: 'out', value: 0, abs: 0.02, why: 'the 2 V common mode is rejected' },
    { what: 'gain', probe: 'out', f: 1000, value: INA_G, tol: 0.02, why: '1 + 2 × 10k / 1k' },
    { what: 'avg', probe: 'OB', value: 2, tol: 0.02, why: 'the first stage passes the common mode with a gain of 1' },
  ],
  schematic: {
    J1P: [-12, -4, 1], J1N: [-12, 4, 1], C1: [-8, -4, 1], C2: [-8, 4, 1],
    J3: [-2, -3, 1], J2: [-2, 9, 1], U1A: [6, -6, 0], U1B: [6, 6, 0], R1: [6, -10, 0], R2: [6, 2, 0], R3: [1, -1, 1],
    R4: [12, -1, 0], R6: [12, 3, 0], R5: [18, -5, 0], R7: [15, 6, 1], U2A: [18, 0, 0], J4: [23, 2, 1], C3: [27, -4, 1], C4: [27, 4, 1], U2B: [18, 12, 0],
  },
  breadboard: {
    parts: { J1: ['T+3', 'T-3', 'B+3'], C1: ['T+9', 'T-9'], C2: ['B-9', 'B+9'], U1: 'e12', R1: ['b8', 'b13'], R3: ['a13', 'a17'], R2: ['h8', 'h14'], J3: ['c14', 'T-15'], J2: ['j15', 'B-15'],
      U2: 'e24', R4: ['a19', 'a25'], R5: ['b25', 'b21'], J4: ['a21', 'T-21'], R6: ['c30', 'c26'], R7: ['a26', 'T-28'], C3: ['T+33', 'T-33'], C4: ['B-33', 'B+33'] },
    rails: SUP_RAILS,
  },
  stripboard: {
    size: [24, 12],
    parts: { J1: ['A1', 'K1', 'L1'], C1: ['A3', 'B3'], C2: ['K5', 'L5'], J3: ['E1', 'K2'], U1: 'C6', R1: ['C4', 'D4'], R3: ['D5', 'G5'], R2: ['D11', 'E11'], J2: ['F11', 'K11'],
      R4: ['H13', 'D13'], R5: ['D14', 'C14'], R6: ['J14', 'E14'], R7: ['E13', 'K13'], U2: 'C16', J4: ['C12', 'K12'], C3: ['A21', 'B21'], C4: ['K23', 'L23'] },
    links: [['F3', 'L3'], ['F15', 'L15']],
  },
  pcb: { size: [58.42, 40.64], parts: { J1: [3.81, 3.81, 0], J3: [3.81, 16.51, 0], J2: [3.81, 30.48, 0], C1: [8.89, 3.81, 0], C2: [8.89, 35.56, 0], U1: [16.51, 12.7, 0], R1: [11.43, 8.89, 0], R3: [13.97, 24.13, 0], R2: [11.43, 30.48, 0],
    U2: [39.37, 12.7, 0], R4: [24.13, 3.81, 0], R5: [36.83, 6.35, 0], R6: [29.21, 27.94, 0], R7: [36.83, 33.02, 0], J4: [54.61, 15.24, 0], C3: [49.53, 3.81, 0], C4: [49.53, 30.48, 0] } },
});
})(typeof self !== 'undefined' ? self : this);

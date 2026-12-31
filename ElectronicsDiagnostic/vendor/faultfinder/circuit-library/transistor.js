// Circuit library group: transistors as switches — bipolar and MOSFET.
(function (root) {
'use strict';
const CL = typeof module !== 'undefined' && module.exports ? require('../circuit-library-core.js') : root.CircuitLibrary;
CL.group({ id: 'transistor', title: 'Transistors', order: 3, about: 'Bipolar transistors and MOSFETs as switches, amplifiers, current sources and oscillators: a small signal controls a bigger current.' });

CL.add({
  id: 'bjt-led-switch',
  group: 'transistor',
  title: 'Transistor (BJT) LED switch',
  summary: 'A 3.3 V logic pin switches a 5 V LED through a 2N3904: 2.6 mA of base current controls 14 mA.',
  tags: ['transistor', 'bjt', 'npn', '2n3904', 'switch', 'led', 'gpio'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '5V supply', desc: 'USB or bench supply', sim: { dc: 5 } },
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Logic input', desc: '3.3 V GPIO pin (simulated as a 250 Hz square wave)', sim: { pulse: { v1: 0, v2: 3.3, td: '0.5m', tr: '10µ', tf: '10µ', pw: '1m', per: '2m' } } },
    { ref: 'R1', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K' },
    { ref: 'R2', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K' },
    { ref: 'R3', type: 'R', value: '220', mpn: 'CFR-25JB-52-220R' },
    { ref: 'D1', type: 'LED', value: 'red' },
    { ref: 'Q1', type: 'NPN', value: '2N3904', mpn: '2N3904BU' },
  ],
  nets: {
    VCC: ['J1.+', 'R3.1'], LED_A: ['R3.2', 'D1.A'], COLL: ['D1.K', 'Q1.C'], IN: ['J2.IN', 'R1.1'], BASE: ['R1.2', 'R2.1', 'Q1.B'],
    GND: ['J1.-', 'J2.GND', 'Q1.E', 'R2.2'],
  },
  explain: [
    'A GPIO pin can supply only a few milliamps and only 3.3 V, so it switches the transistor and the transistor switches the LED from the 5 V supply. With the input high, R1 lets (3.3 − 0.7) / 1 kΩ ≈ 2.6 mA into the base. The LED wants (5 − 1.9 − 0.1) / 220 ≈ 14 mA, which needs only 14 mA / β ≈ 0.1 mA of base current at β ≈ 150 — so the transistor is driven hard into saturation (a “forced β” of about 5), and its collector sits at about 0.1 V.',
    'R2 holds the base at 0 V when the pin is an input or the microcontroller is resetting, so the LED stays off instead of flickering from leakage or noise.',
    'Saturated or off, the transistor dissipates almost nothing; it is the half-on region in between that heats it. Watch the collector in the simulation fall from about 4 V to 0.1 V as the input goes high.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'collector', net: 'COLL' }],
  analysis: { tstop: '4m', points: 2000, currents: ['R3'] },
  expect: [
    { what: 'imax', probe: 'R3', value: 0.0138, tol: 0.08, why: 'LED current when on ≈ (5 − 1.9 − 0.1) / 220' },
    { what: 'imin', probe: 'R3', value: 0, abs: 2e-4, why: 'LED off when the input is low' },
    { what: 'min', probe: 'collector', value: 0.05, abs: 0.15, from: 0, why: 'saturated: Vce(sat) ≈ 0.1 V' },
  ],
  schematic: { J1: [0, -4, 1], R3: [8, -4, 1], D1: [8, 0, 1], Q1: [8, 4, 0], R1: [3, 4, 0], R2: [6, 7, 1], J2: [1, 8, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], J2: ['a15', 'T-15'], R1: ['c15', 'c21'], R2: ['d21', 'd25'], Q1: ['e20', 'e21', 'e22'], D1: ['b22', 'b23'], R3: ['c27', 'c23'] },
    rails: { 'T+': 'VCC', 'T-': 'GND' },
  },
  stripboard: { size: [13, 9], parts: { J1: ['A2', 'I2'], J2: ['D1', 'I1'], R1: ['D4', 'H4'], R2: ['H8', 'I8'], Q1: ['I6', 'H6', 'G6'], D1: ['G12', 'F12'], R3: ['A10', 'F10'] } },
  pcb: { size: [38.1, 22.86], parts: { J1: [3.81, 3.81, 0], J2: [3.81, 12.7, 0], R1: [7.62, 12.7, 0], Q1: [21.59, 17.78, 90], R2: [25.4, 15.24, 0], R3: [7.62, 3.81, 0], D1: [22.86, 8.89, 90] } },
});

CL.add({
  id: 'mosfet-low-side',
  group: 'transistor',
  title: 'MOSFET low-side switch',
  summary: 'A logic-level IRLZ44N switches a 12 V, 0.5 A load from a 3.3 V pin, with a flyback diode.',
  tags: ['mosfet', 'irlz44n', 'low side switch', 'flyback diode', 'gpio', 'motor', 'lamp'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '12V supply', sim: { dc: 12 } },
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Logic input', desc: '3.3 V GPIO pin (simulated as a square wave)', sim: { pulse: { v1: 0, v2: 3.3, td: '0.5m', tr: '10µ', tf: '10µ', pw: '1m', per: '2m' } } },
    { ref: 'J3', type: 'CONN', pins: ['+', '-'], value: 'Load', desc: '12 V lamp, motor, solenoid or LED strip (simulated as 24 Ω, 0.5 A)', sim: { r: '24' } },
    { ref: 'R1', type: 'R', value: '100', mpn: 'CFR-25JB-52-100R' },
    { ref: 'R2', type: 'R', value: '100k', mpn: 'CFR-25JB-52-100K' },
    { ref: 'D1', type: 'D', value: '1N4007', mpn: '1N4007', lcsc: 'C2985028' },
    { ref: 'Q1', type: 'NMOS', value: 'IRLZ44N', mpn: 'IRLZ44NPBF', vth: '1.8', kp: '15' },
  ],
  nets: {
    V12: ['J1.+', 'J3.+', 'D1.K'], DRAIN: ['J3.-', 'D1.A', 'Q1.D'], IN: ['J2.IN', 'R1.1'], GATE: ['R1.2', 'Q1.G', 'R2.1'],
    GND: ['J1.-', 'J2.GND', 'Q1.S', 'R2.2'],
  },
  netRoles: { V12: 'supply' },
  explain: [
    'The load sits between the 12 V supply and the MOSFET’s drain; the MOSFET connects the bottom of the load to ground — a low-side switch. An N-channel MOSFET conducts when its gate is a few volts above its source, and because the source is at ground, a logic pin can drive it directly. A “logic-level” part such as the IRLZ44N is fully on (R_DS(on) ≈ 25–35 mΩ) at 4–5 V and usefully on at 3.3 V; an ordinary IRFZ44N needs 10 V.',
    'At 0.5 A the MOSFET dissipates only I²R ≈ 10 mW — no heatsink. The gate is a capacitor (about 1.7 nF here): R1 limits the current that charges it and damps ringing; R2 keeps the gate at 0 V while the microcontroller boots, so the load does not switch on by itself.',
    'D1 is the flyback diode. A motor, relay or solenoid is an inductor, and when the switch opens its current must go somewhere — without D1 the drain voltage would spike far above 12 V and can destroy the MOSFET. D1 gives the current a path back to the supply.',
  ],
  probes: [{ name: 'gate', net: 'GATE' }, { name: 'drain', net: 'DRAIN' }],
  analysis: { tstop: '4m', points: 2000, currents: ['J3'] },
  expect: [
    { what: 'imax', probe: 'J3', value: 0.5, tol: 0.03, why: 'load current 12 V / 24 Ω' },
    { what: 'min', probe: 'drain', value: 0.02, abs: 0.05, from: 0, why: 'fully on: I · R_DS(on)' },
    { what: 'max', probe: 'drain', value: 12, tol: 0.02, from: 0, why: 'off: the drain rises to the supply' },
  ],
  schematic: { J1: [0, -4, 1], J3: [8, -4, 1], D1: [12, -4, 3], Q1: [8, 2, 0], R1: [3, 2, 0], R2: [6, 6, 1], J2: [1, 6, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], J2: ['a22', 'T-21'], R1: ['c22', 'c30'], R2: ['b30', 'b26'], Q1: ['e30', 'e31', 'e32'], J3: ['a36', 'a31'], D1: ['c36', 'c31'] },
    rails: { 'T+': 'V12', 'T-': 'GND' },
  },
  stripboard: { size: [15, 8], parts: { J1: ['A2', 'C2'], J2: ['G1', 'C1'], R1: ['G5', 'E5'], R2: ['E3', 'C3'], Q1: ['E8', 'D8', 'C8'], J3: ['A12', 'D12'], D1: ['A14', 'D14'] } },
  pcb: { size: [40.64, 25.4], parts: { J1: [3.81, 3.81, 0], J2: [3.81, 15.24, 0], R1: [8.89, 15.24, 0], R2: [8.89, 20.32, 0], Q1: [24.13, 15.24, 0], J3: [36.83, 3.81, 0], D1: [21.59, 3.81, 0] } },
});

// ------------------------------------------------------------------ amplifiers
const ce = { vcc: 12, r1: 47e3, r2: 10e3, rc: 4.7e3, re1: 100, re2: 1e3, vbe: 0.67, bf: 200 };
ce.vth = ce.vcc * ce.r2 / (ce.r1 + ce.r2); ce.rth = ce.r1 * ce.r2 / (ce.r1 + ce.r2);
ce.ie = (ce.vth - ce.vbe) / (ce.re1 + ce.re2 + ce.rth / (ce.bf + 1));
ce.re = 0.02585 / ce.ie;
ce.gain = (ce.rc * 1e6 / (ce.rc + 1e6)) / (ce.re + ce.re1) * ce.bf / (ce.bf + 1);
CL.add({
  id: 'bjt-common-emitter',
  group: 'transistor',
  title: 'Common-emitter amplifier (voltage-divider bias)',
  summary: 'A 2N3904 amplifier with gain Rc / (re + Re1) ≈ 39: a divider sets the bias, a bypassed emitter resistor holds it steady.',
  tags: ['transistor', 'bjt', 'npn', '2n3904', 'amplifier', 'common emitter', 'bias', 'voltage divider', 'audio'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '12V supply', sim: { dc: 12 } },
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Input', desc: 'signal generator: 10 mV peak, 1 kHz', sim: { sine: { va: 0.01, freq: 1000 } } },
    { ref: 'J3', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a scope (1 MΩ)', sim: { r: '1meg' } },
    { ref: 'R1', type: 'R', value: '47k', mpn: 'CFR-25JB-52-47K', desc: 'bias divider, top' },
    { ref: 'R2', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'bias divider, bottom' },
    { ref: 'R3', type: 'R', value: '4k7', mpn: 'CFR-25JB-52-4K7', desc: 'collector load Rc' },
    { ref: 'R4', type: 'R', value: '100', mpn: 'CFR-25JB-52-100R', desc: 'unbypassed emitter resistor Re1 (sets the gain)' },
    { ref: 'R5', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K', desc: 'bypassed emitter resistor Re2 (sets the bias)' },
    { ref: 'C1', type: 'CP', value: '10µ', mpn: 'Electrolytic 10 µF 25 V', desc: 'input coupling' },
    { ref: 'C2', type: 'CP', value: '10µ', mpn: 'Electrolytic 10 µF 25 V', desc: 'output coupling' },
    { ref: 'C3', type: 'CP', value: '100µ', mpn: 'Electrolytic 100 µF 16 V', desc: 'emitter bypass', fp: 'Capacitor_THT:CP_Radial_D6.3mm_P2.50mm' },
    { ref: 'Q1', type: 'NPN', value: '2N3904', mpn: '2N3904BU' },
  ],
  nets: {
    VCC: ['J1.+', 'R1.1', 'R3.1'], IN: ['J2.IN', 'C1.-'], BASE: ['C1.+', 'R1.2', 'R2.1', 'Q1.B'], COLL: ['R3.2', 'Q1.C', 'C2.+'], OUT: ['C2.-', 'J3.OUT'],
    EMIT: ['Q1.E', 'R4.1'], E2: ['R4.2', 'R5.1', 'C3.+'], GND: ['J1.-', 'J2.GND', 'J3.GND', 'R2.2', 'R5.2', 'C3.-'],
  },
  explain: [
    'A transistor amplifies a small change in base–emitter voltage into a large change in collector current, and the collector resistor Rc turns that current back into a voltage. First it has to be biased: sitting half-on, with the collector near the middle of the supply, so the output can swing both ways. R1 and R2 hold the base at about 12 × 10 / 57 ≈ 2.1 V; the emitter sits one Vbe lower, ≈ 1.4 V, so the emitter current is 1.4 V / (Re1 + Re2) ≈ 1.3 mA, and the collector sits at 12 − 4.7 kΩ × 1.3 mA ≈ 6 V.',
    'That bias does not depend on the transistor’s β, which varies three to one between parts and drifts with temperature — it depends on the divider and the emitter resistors. Make the divider current about ten times the base current (here ≈ 200 µA against ≈ 6 µA) and any 2N3904 sits at the same point. This negative feedback through the emitter resistor is why the circuit is the standard one.',
    'For the signal, C3 shorts Re2, so only Re1 remains in the emitter. The emitter follows the base, so the AC emitter current is v_in / (re + Re1), where re = 26 mV / I_E ≈ 20 Ω is the transistor’s own emitter resistance, and the gain is −Rc / (re + Re1) ≈ −4700 / 120 ≈ 39 (inverted). Without Re1 the gain would be Rc / re ≈ 230 but would change with temperature and current and distort; without C3 it would be Rc / (Re1 + Re2) ≈ 4.3.',
    'C1 and C2 pass the signal but block DC, so the bias is not upset by whatever is connected at either end. With 10 µF and the ≈ 7 kΩ input impedance (R1 ∥ R2 ∥ β(re + Re1)) the low-frequency corner is about 2 Hz; the bypass capacitor sets the real one, where its reactance reaches re + Re1: about 1 / (2π × 100 µF × 120 Ω) ≈ 13 Hz. The output can swing about ±5 V before clipping, so keep the input below ≈ 100 mV peak.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'base', net: 'BASE' }, { name: 'coll', net: 'COLL' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '5m', points: 2500, probes: ['in', 'out'], fstart: '1', fstop: '10meg', acin: 'J2', acout: 'out' },
  expect: [
    { what: 'gain', probe: 'out', f: 1000, value: ce.gain, tol: 0.06, why: 'Rc / (re + Re1) at 1 kHz' },
    { what: 'dc', probe: 'base', value: 2.0, tol: 0.05, why: 'the divider, a little loaded by the base current' },
    { what: 'dc', probe: 'coll', value: ce.vcc - ce.rc * ce.ie * ce.bf / (ce.bf + 1), tol: 0.05, why: 'Vcc − Rc · Ic: biased near the middle of the supply' },
    { what: 'pp', probe: 'out', value: 0.02 * ce.gain, tol: 0.08, from: 0.4, why: '20 mV peak-to-peak in × the gain' },
  ],
  schematic: { J1: [-2, -2, 1], R1: [6, -2, 1], R2: [6, 7, 1], C1: [3, 3, 2], J2: [-2, 6, 1], Q1: [11, 3, 0], R3: [11, -3, 1], C2: [15, 1, 0], J3: [20, 3, 1], R4: [11, 8, 1], R5: [11, 13, 1], C3: [15, 13, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], J2: ['a13', 'T-13'], C1: ['c17', 'c14'], R1: ['T+17', 'a17'], R2: ['e17', 'e11'], Q1: ['e20', 'e21', 'e22'], R3: ['T+23', 'a22'], C2: ['c22', 'c26'], J3: ['a27', 'T-27'],
      R4: ['d20', 'g20'], R5: ['j20', 'B-21'], C3: ['h20', 'h23'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B-': 'GND' },
  },
  stripboard: {
    size: [18, 9],
    parts: { J1: ['A1', 'I2'], J2: ['H1', 'I1'], C1: ['D3', 'H3'], R1: ['A6', 'D6'], R2: ['D5', 'I5'], Q1: ['E8', 'D8', 'C8'], R3: ['A9', 'C9'], R4: ['E10', 'F10'], R5: ['F11', 'I11'], C3: ['F13', 'I13'], C2: ['C15', 'G15'], J3: ['G17', 'I17'] },
  },
  pcb: { size: [45.72, 33.02], title: 'CE AMPLIFIER', parts: { J1: [3.81, 3.81, 0], J2: [3.81, 19.05, 0], C1: [10.16, 19.05, 180], R1: [13.97, 3.81, 270], R2: [13.97, 16.51, 270], Q1: [20.32, 17.78, 90], R3: [24.13, 3.81, 270], C2: [29.21, 11.43, 0], J3: [41.91, 11.43, 0], R4: [22.86, 21.59, 0], R5: [34.29, 25.4, 180], C3: [38.1, 19.05, 270] } },
});

CL.add({
  id: 'bjt-emitter-follower',
  group: 'transistor',
  title: 'Emitter follower (common-collector buffer)',
  summary: 'A 2N3904 whose emitter follows its base, one Vbe lower: gain ≈ 0.99, a high input and a low output impedance.',
  tags: ['transistor', 'bjt', 'npn', '2n3904', 'emitter follower', 'common collector', 'buffer', 'impedance'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '12V supply', sim: { dc: 12 } },
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Input', desc: 'signal generator: 1 V peak, 1 kHz', sim: { sine: { va: 1, freq: 1000 } } },
    { ref: 'J3', type: 'CONN', pins: ['OUT', 'GND'], value: 'Load', desc: 'the 1 kΩ load being driven (headphones, a long cable, the next stage)', sim: { r: '1k' } },
    { ref: 'R1', type: 'R', value: '47k', mpn: 'CFR-25JB-52-47K', desc: 'bias divider, top' },
    { ref: 'R2', type: 'R', value: '47k', mpn: 'CFR-25JB-52-47K', desc: 'bias divider, bottom' },
    { ref: 'R3', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K', desc: 'emitter resistor' },
    { ref: 'C1', type: 'CP', value: '10µ', mpn: 'Electrolytic 10 µF 25 V', desc: 'input coupling' },
    { ref: 'C2', type: 'CP', value: '100µ', mpn: 'Electrolytic 100 µF 16 V', desc: 'output coupling', fp: 'Capacitor_THT:CP_Radial_D6.3mm_P2.50mm' },
    { ref: 'Q1', type: 'NPN', value: '2N3904', mpn: '2N3904BU' },
  ],
  nets: {
    VCC: ['J1.+', 'R1.1', 'Q1.C'], IN: ['J2.IN', 'C1.-'], BASE: ['C1.+', 'R1.2', 'R2.1', 'Q1.B'], EMIT: ['Q1.E', 'R3.1', 'C2.+'], OUT: ['C2.-', 'J3.OUT'],
    GND: ['J1.-', 'J2.GND', 'J3.GND', 'R2.2', 'R3.2'],
  },
  explain: [
    'Here the collector goes straight to the supply and the output is taken from the emitter. The emitter always sits one Vbe (≈ 0.65 V) below the base, so whatever the base does the emitter does too: the voltage gain is just under 1, and the output is in phase with the input. What the follower gains is current — the load is driven by the emitter current, β + 1 times the base current — so a weak source can drive a heavy load.',
    'Seen from the input, a load R_E at the emitter looks β + 1 times bigger: about 200 × (1 kΩ ∥ 1 kΩ) = 100 kΩ here, in parallel with the bias divider (23.5 kΩ). Seen from the output, the source’s impedance looks β + 1 times smaller, plus re = 26 mV / I_E ≈ 5 Ω. That impedance conversion is the follower’s job: it is the buffer between a high-impedance stage and a low-impedance load, and the output stage of most amplifiers is a pair of them.',
    'The bias: R1 = R2 would put the base at half the supply, 6 V, but the base draws I_E / β ≈ 24 µA through the divider’s 23.5 kΩ, which pulls it down to ≈ 5.4 V — so the emitter sits at ≈ 4.75 V and 4.75 mA flows through R3. (Stiffer dividers, or a bigger β, close that gap.) The output can swing down only until the transistor cuts off: with the 1 kΩ load AC-coupled, the emitter current falls to zero when the output is I_E × (R3 ∥ R_L) ≈ 2.4 V below its rest point, so the largest clean output is about 2.4 V peak. Raise the quiescent current (smaller R3) to drive heavier loads further.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'emitter', net: 'EMIT' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '5m', points: 2500, probes: ['in', 'out'], fstart: '1', fstop: '10meg', acin: 'J2', acout: 'out' },
  expect: [
    { what: 'gain', probe: 'out', f: 1000, value: 0.99, tol: 0.015, why: 'R / (re + R), R = R3 ∥ R_L = 500 Ω, re ≈ 5 Ω' },
    { what: 'dc', probe: 'emitter', value: 4.75, tol: 0.04, why: 'the loaded divider (≈ 5.4 V) less one Vbe' },
    { what: 'pp', probe: 'out', value: 1.98, tol: 0.03, from: 0.4, why: '2 V peak-to-peak, followed' },
  ],
  schematic: { J1: [-2, -2, 1], R1: [6, -2, 1], R2: [6, 7, 1], C1: [3, 3, 2], J2: [-2, 6, 1], Q1: [11, 3, 0], R3: [11, 9, 1], C2: [15, 5, 0], J3: [20, 7, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], J2: ['a13', 'T-13'], C1: ['c17', 'c14'], R1: ['T+17', 'a17'], R2: ['e17', 'e11'], Q1: ['e20', 'e21', 'e22'], R3: ['d20', 'h20'], C2: ['b20', 'b24'], J3: ['a24', 'T-25'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B-': 'GND' },
  },
  stripboard: {
    size: [14, 8],
    parts: { J1: ['A7', 'H7'], J2: ['F1', 'H1'], C1: ['C3', 'F3'], R1: ['A5', 'C5'], R2: ['C6', 'H6'], Q1: ['D8', 'C8', 'B8'], R3: ['D9', 'H9'], C2: ['D11', 'F11'], J3: ['F13', 'H13'] },
    links: [['A9', 'B9']],
  },
  pcb: { size: [40.64, 33.02], title: 'EMITTER FOLLOWER', parts: { J1: [3.81, 3.81, 0], J2: [3.81, 19.05, 0], C1: [10.16, 19.05, 180], R1: [13.97, 3.81, 270], R2: [13.97, 16.51, 270], Q1: [20.32, 17.78, 90], R3: [24.13, 17.78, 270], C2: [29.21, 15.24, 0], J3: [36.83, 15.24, 0] } },
});

// ------------------------------------------------------------------ switches
CL.add({
  id: 'bjt-darlington',
  group: 'transistor',
  title: 'Darlington switch',
  summary: 'Two transistors in cascade: a 2N3904 drives a 2N2222A, so 0.4 mA from a 3.3 V pin switches a 0.3 A, 12 V load.',
  tags: ['transistor', 'bjt', 'darlington', '2n2222a', 'tip120', '2n3904', 'switch', 'gpio', 'relay', 'lamp', 'flyback diode'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '12V supply', sim: { dc: 12 } },
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Logic input', desc: '3.3 V GPIO pin (simulated as a square wave)', sim: { pulse: { v1: 0, v2: 3.3, td: '0.5m', tr: '10µ', tf: '10µ', pw: '1m', per: '2m' } } },
    { ref: 'J3', type: 'CONN', pins: ['+', '-'], value: 'Load', desc: '12 V lamp, relay coil or solenoid (simulated as 40 Ω, 0.3 A)', sim: { r: '40' } },
    { ref: 'R1', type: 'R', value: '4k7', mpn: 'CFR-25JB-52-4K7', desc: 'base resistor' },
    { ref: 'R2', type: 'R', value: '47k', mpn: 'CFR-25JB-52-47K', desc: 'input pull-down' },
    { ref: 'R3', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K', desc: 'turn-off resistor, Q2 base to emitter' },
    { ref: 'D1', type: 'D', value: '1N4007', mpn: '1N4007', lcsc: 'C2985028' },
    { ref: 'Q1', type: 'NPN', value: '2N3904', mpn: '2N3904BU' },
    { ref: 'Q2', type: 'NPN', value: '2N2222A', mpn: '2N2222A', lcsc: 'C358533', desc: '600 mA NPN, TO-92 (E B C)', bf: '80', is: '20f' },
  ],
  nets: {
    V12: ['J1.+', 'J3.+', 'D1.K'], OUT: ['J3.-', 'D1.A', 'Q1.C', 'Q2.C'], IN: ['J2.IN', 'R1.1'], B1: ['R1.2', 'R2.1', 'Q1.B'], B2: ['Q1.E', 'Q2.B', 'R3.1'],
    GND: ['J1.-', 'J2.GND', 'Q2.E', 'R2.2', 'R3.2'],
  },
  netRoles: { V12: 'supply' },
  explain: [
    'A transistor carrying a few hundred milliamps has a current gain of only 50–100 (and a power transistor such as the TIP31C 25–60), so switching 0.3 A hard needs 5–30 mA of base current — more than a microcontroller pin should give. The Darlington pair fixes that: Q1’s emitter current is Q2’s base current, so the gains multiply. With β ≈ 200 for Q1 and ≈ 80 for Q2 the pair has a gain of about 16 000, and the 0.4 mA that R1 lets in, (3.3 − 1.5) / 4.7 kΩ, is plenty.',
    'The price is the voltage drop. The two base–emitter junctions are in series, so the input has to rise to about 1.5 V before anything happens, and the pair can never saturate: Q2’s collector cannot fall below Q2’s Vbe plus Q1’s own Vce, about 0.9 V. At 0.3 A that is 0.25 W of heat in Q2 — about as much as a TO-92 should take (a MOSFET would drop 10 mV); watch the collector in the simulation bottom out near 0.9 V rather than 0.1 V. For amps, use a TIP120: the same pair in one TO-220 package, with R3 built in.',
    'R3 gives Q2’s base charge a way out when Q1 turns off, so Q2 switches off quickly instead of waiting for its stored charge to leak away; it also bleeds off Q1’s leakage current so the load stays fully off. R2 keeps the input low while the microcontroller boots. D1 is the flyback diode for an inductive load (motor, relay, solenoid): without it the collector voltage would spike far above 12 V at turn-off.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'collector', net: 'OUT', at: 'Q2.C' }, { name: 'q2 base', net: 'B2', at: 'Q2.B' }],
  analysis: { tstop: '4m', points: 2000, currents: ['J3'] },
  expect: [
    { what: 'imax', probe: 'J3', value: (12 - 0.85) / 40, tol: 0.03, why: 'load current (12 − 0.85) / 40 Ω' },
    { what: 'min', probe: 'collector', value: 0.85, abs: 0.15, from: 0, why: 'a Darlington cannot saturate: Vbe2 + Vce1 ≈ 0.85 V' },
    { what: 'imin', probe: 'J3', value: 0, abs: 1e-4, why: 'off when the input is low' },
  ],
  schematic: { J1: [-6, -4, 1], J3: [8, -4, 1], D1: [12, -4, 3], R1: [0, 3, 0], R2: [3, 7, 1], J2: [-5, 7, 1], Q1: [6, 3, 0], Q2: [10, 7, 0], R3: [7, 11, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], J2: ['a16', 'T-16'], R1: ['c16', 'c21'], R2: ['d21', 'h21'], Q1: ['e20', 'e21', 'e22'], Q2: ['e25', 'e26', 'e27'], R3: ['d26', 'h26'], J3: ['T+29', 'a27'], D1: ['c31', 'c27'] },
    rails: { 'T+': 'V12', 'T-': 'GND', 'B-': 'GND' },
  },
  stripboard: {
    size: [16, 6],
    parts: { J1: ['A1', 'E1'], J2: ['F7', 'E7'], R1: ['F3', 'C3'], R2: ['C4', 'E4'], Q1: ['B5', 'C5', 'D5'], R3: ['C8', 'E8'], Q2: ['E10', 'C10', 'D10'], J3: ['A13', 'D13'], D1: ['A15', 'D15'] },
    links: [['B7', 'C7']],
  },
  pcb: { size: [43.18, 31.75], title: 'DARLINGTON', parts: { J1: [3.81, 3.81, 0], J2: [3.81, 16.51, 0], R1: [7.62, 15.24, 0], R2: [17.78, 19.05, 270], Q1: [22.86, 19.05, 90], Q2: [27.94, 17.78, 0], R3: [26.67, 22.86, 0], D1: [21.59, 7.62, 0], J3: [38.1, 3.81, 0] } },
});

CL.add({
  id: 'pmos-high-side',
  group: 'transistor',
  title: 'P-channel MOSFET high-side switch',
  summary: 'An IRF9540N switches the 12 V side of a grounded load; a 2N3904 shifts the 3.3 V logic signal up to drive its gate.',
  tags: ['mosfet', 'pmos', 'p-channel', 'irf9540n', 'high side switch', 'level shift', 'gpio', 'flyback diode'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '12V supply', sim: { dc: 12 } },
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Logic input', desc: '3.3 V GPIO pin (simulated as a square wave)', sim: { pulse: { v1: 0, v2: 3.3, td: '0.5m', tr: '10µ', tf: '10µ', pw: '1m', per: '2m' } } },
    { ref: 'J3', type: 'CONN', pins: ['+', '-'], value: 'Load', desc: 'a load with one side grounded: lamp, heater, LED strip (simulated as 24 Ω, 0.5 A)', sim: { r: '24' } },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'gate pull-up' },
    { ref: 'R2', type: 'R', value: '4k7', mpn: 'CFR-25JB-52-4K7', desc: 'base resistor' },
    { ref: 'R3', type: 'R', value: '47k', mpn: 'CFR-25JB-52-47K', desc: 'input pull-down' },
    { ref: 'D1', type: 'D', value: '1N4007', mpn: '1N4007', lcsc: 'C2985028' },
    { ref: 'Q1', type: 'NPN', value: '2N3904', mpn: '2N3904BU' },
    { ref: 'Q2', type: 'PMOS', value: 'IRF9540N', mpn: 'IRF9540NPBF', vth: '3', kp: '1' },
  ],
  nets: {
    V12: ['J1.+', 'R1.1', 'Q2.S'], OUT: ['Q2.D', 'J3.+', 'D1.K'], GATE: ['R1.2', 'Q1.C', 'Q2.G'], IN: ['J2.IN', 'R2.1'], BASE: ['R2.2', 'R3.1', 'Q1.B'],
    GND: ['J1.-', 'J2.GND', 'J3.-', 'D1.A', 'Q1.E', 'R3.2'],
  },
  netRoles: { V12: 'supply' },
  explain: [
    'Sometimes the load must keep its ground: a car accessory bolted to the chassis, a sensor sharing ground with the microcontroller, or several loads on one ground wire. Then the switch goes in the supply side — a high-side switch. A P-channel MOSFET with its source on the 12 V rail turns on when its gate is pulled several volts below its source, and off when the gate is at the source voltage.',
    'A 3.3 V pin cannot do that directly — its “high” is still 8.7 V below the source, so the MOSFET would be on all the time. So Q1 does the level shifting. R1 holds the gate at 12 V (off). When the input goes high, Q1 saturates and pulls the gate to about 0.1 V: Vgs ≈ −12 V, fully on, R_DS(on) ≈ 0.12 Ω, so a 0.5 A load loses only 60 mV. The logic is not inverted: input high, load on.',
    'The gate must stay within ±20 V of the source, so above about 18 V supplies add a zener (or a divider in place of the collector-to-gate connection) to clamp Vgs. R1 sets how fast the gate charges back up at turn-off: 10 kΩ against ≈ 1.4 nF of gate charge is a few microseconds — fine for switching, too slow for fast PWM, where a push-pull gate driver is used. D1 catches the flyback current of an inductive load; at turn-off it clamps the load side to just below ground.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'gate', net: 'GATE' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '4m', points: 2000, currents: ['J3'] },
  expect: [
    { what: 'imax', probe: 'J3', value: 0.497, tol: 0.02, why: 'load current: 12 V less I · R_DS(on), over 24 Ω' },
    { what: 'imin', probe: 'J3', value: 0, abs: 1e-4, why: 'off when the input is low' },
    { what: 'min', probe: 'gate', value: 0.05, abs: 0.1, from: 0, why: 'Q1 saturated pulls the gate to ground: Vgs ≈ −12 V' },
    { what: 'max', probe: 'gate', value: 12, tol: 0.01, from: 0, why: 'R1 pulls the gate up to the source: off' },
  ],
  schematic: { J1: [-6, -4, 1], R1: [6, -5, 1], Q2: [10, -2, 0], J3: [10, 4, 1], D1: [14, 4, 3], Q1: [6, 3, 0], R2: [0, 3, 0], R3: [3, 7, 1], J2: [-5, 7, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], J2: ['a15', 'T-15'], R2: ['c15', 'c19'], R3: ['d19', 'h19'], Q1: ['e18', 'e19', 'e20'], R1: ['T+21', 'a20'], Q2: ['e25', 'e26', 'e27'], J3: ['a26', 'T-25'], D1: ['c26', 'c30'] },
    rails: { 'T+': 'V12', 'T-': 'GND', 'B-': 'GND' },
  },
  stripboard: {
    size: [16, 6],
    parts: { J1: ['A7', 'E7'], J2: ['F1', 'E1'], R2: ['F4', 'D4'], R3: ['D3', 'E3'], Q1: ['E6', 'D6', 'C6'], R1: ['A8', 'C8'], Q2: ['C10', 'B10', 'A10'], J3: ['B13', 'E13'], D1: ['B15', 'E15'] },
  },
  pcb: { size: [43.18, 33.02], title: 'PMOS HIGH SIDE', parts: { J1: [3.81, 3.81, 0], J2: [3.81, 15.24, 0], R2: [7.62, 13.97, 0], R3: [17.78, 17.78, 270], Q1: [22.86, 17.78, 90], R1: [12.7, 3.81, 0], Q2: [26.67, 7.62, 0], J3: [39.37, 12.7, 0], D1: [34.29, 25.4, 90] } },
});

const hb = { vcc: 5, rm: 22 };
CL.add({
  id: 'bjt-h-bridge',
  group: 'transistor',
  title: 'H-bridge motor driver from four transistors',
  summary: 'Two complementary half-bridges (2N2907A / 2N2222A) put the motor across 5 V either way round: input A turns it one way, input B the other.',
  tags: ['transistor', 'bjt', 'h-bridge', 'motor', 'reverse', 'direction', '2n2222a', '2n2907a', 'half bridge', 'flyback diode'],
  level: 3,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '5V supply', sim: { dc: 5 } },
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Input A', desc: '5 V logic (simulated high until 2 ms, then low)', sim: { pulse: { v1: 5, v2: 0, td: '2m', tr: '1µ', tf: '1µ', pw: '10', per: '20' } } },
    { ref: 'J3', type: 'CONN', pins: ['IN', 'GND'], value: 'Input B', desc: '5 V logic (simulated low until 2.5 ms, then high)', sim: { pulse: { v1: 0, v2: 5, td: '2.5m', tr: '1µ', tf: '1µ', pw: '10', per: '20' } } },
    { ref: 'J4', type: 'CONN', pins: ['M1', 'M2'], value: 'Motor', desc: 'small 5 V DC motor (simulated as 22 Ω, ≈ 0.2 A)', sim: { r: '22' } },
    { ref: 'R1', type: 'R', value: '470', mpn: 'CFR-25JB-52-470R' },
    { ref: 'R2', type: 'R', value: '470', mpn: 'CFR-25JB-52-470R' },
    { ref: 'R3', type: 'R', value: '470', mpn: 'CFR-25JB-52-470R' },
    { ref: 'R4', type: 'R', value: '470', mpn: 'CFR-25JB-52-470R' },
    { ref: 'Q1', type: 'PNP', value: '2N2907A', mpn: '2N2907A', desc: 'high side, left', bf: '150' },
    { ref: 'Q2', type: 'NPN', value: '2N2222A', mpn: '2N2222A', lcsc: 'C358533', desc: 'low side, left', bf: '150' },
    { ref: 'Q3', type: 'PNP', value: '2N2907A', mpn: '2N2907A', desc: 'high side, right', bf: '150' },
    { ref: 'Q4', type: 'NPN', value: '2N2222A', mpn: '2N2222A', lcsc: 'C358533', desc: 'low side, right', bf: '150' },
    { ref: 'D1', type: 'D', value: '1N4007', mpn: '1N4007', lcsc: 'C2985028' },
    { ref: 'D2', type: 'D', value: '1N4007', mpn: '1N4007', lcsc: 'C2985028' },
    { ref: 'D3', type: 'D', value: '1N4007', mpn: '1N4007', lcsc: 'C2985028' },
    { ref: 'D4', type: 'D', value: '1N4007', mpn: '1N4007', lcsc: 'C2985028' },
  ],
  nets: {
    VCC: ['J1.+', 'Q1.E', 'Q3.E', 'D1.K', 'D3.K'], INA: ['J2.IN', 'R1.1', 'R2.1'], INB: ['J3.IN', 'R3.1', 'R4.1'],
    BAH: ['R1.2', 'Q1.B'], BAL: ['R2.2', 'Q2.B'], BBH: ['R3.2', 'Q3.B'], BBL: ['R4.2', 'Q4.B'],
    OUTL: ['Q1.C', 'Q2.C', 'D1.A', 'D2.K', 'J4.M1'], OUTR: ['Q3.C', 'Q4.C', 'D3.A', 'D4.K', 'J4.M2'],
    GND: ['J1.-', 'J2.GND', 'J3.GND', 'Q2.E', 'Q4.E', 'D2.A', 'D4.A'],
  },
  explain: [
    'To reverse a DC motor you reverse the voltage across it. An H-bridge does it with four switches — two on each side of the motor, which sits in the crossbar of the “H”. Close the top-left and bottom-right switches and current flows through the motor one way; close the top-right and bottom-left and it flows the other way.',
    'Here each side is a complementary pair, a half-bridge: a PNP (2N2907A) from the supply to the motor terminal and an NPN (2N2222A) from the terminal to ground, their bases driven through separate resistors from the same input. Input high: the NPN turns on (≈ 9 mA of base current through 470 Ω) and the PNP, with its base at its emitter voltage, is off — the terminal is pulled to ground. Input low: the PNP turns on and the terminal goes to 5 V. So with A high and B low the left terminal is low and the right one high, and the motor current flows from right to left; with A low and B high it flows from left to right. With both inputs the same both terminals sit at the same voltage and the motor coasts (both low: both at 5 V) or brakes. The simulation runs A-only, then a 0.5 ms coast, then B-only — watch the two terminals swap.',
    'This direct drive only works when the logic swings the full motor supply (5 V here), or the PNPs never turn off. Each transistor drops ≈ 0.1 V when saturated, so a 22 Ω motor gets ≈ 0.22 A — near the limit for these TO-92 parts; bigger motors want MOSFETs or a driver IC (L298, DRV8833, TB6612). Never drive both inputs to different levels at the same instant through a slow edge: while an input is half-way, both transistors on that side conduct and short the supply (shoot-through). Driver ICs add dead time to prevent it. The four diodes return the motor’s inductive current to the supply when the transistors switch off.',
  ],
  probes: [{ name: 'left', net: 'OUTL' }, { name: 'right', net: 'OUTR' }, { name: 'a', net: 'INA' }, { name: 'b', net: 'INB' }],
  analysis: { tstop: '4m', points: 4000, probes: ['left', 'right'], currents: ['J4'] },
  expect: [
    { what: 'dc', probe: 'left', value: 0.09, abs: 0.1, why: 'A high, B low: the left terminal is pulled low…' },
    { what: 'dc', probe: 'right', value: 4.91, abs: 0.1, why: '…and the right one high' },
    { what: 'current', probe: 'J4', value: -(hb.vcc - 0.15) / hb.rm, tol: 0.05, why: 'so the motor current flows from M2 to M1 (negative)' },
    { what: 'final', probe: 'left', value: 4.91, abs: 0.1, why: 'A low, B high: the left terminal is high…' },
    { what: 'final', probe: 'right', value: 0.09, abs: 0.1, why: '…and the right one low: the current reverses' },
    { what: 'imin', probe: 'J4', value: 0, abs: 1e-3, from: 0.5, why: 'both inputs low (2–2.5 ms): both terminals high, no current' },
    { what: 'imax', probe: 'J4', value: (hb.vcc - 0.15) / hb.rm, tol: 0.05, from: 0.75, why: 'full current the other way' },
  ],
  schematic: { J1: [-8, -7, 1], J2: [-8, 2, 1], R1: [-2, -3, 0], R2: [-2, 5, 0], Q1: [4, -3, 0], Q2: [4, 5, 0], D1: [9, -3, 3], D2: [9, 5, 3], J3: [14, 1, 1], R3: [18, -3, 0], R4: [18, 5, 0], Q3: [23, -3, 0], Q4: [23, 5, 0], D3: [28, -3, 3], D4: [28, 5, 3], J4: [15, 11, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], J2: ['a7', 'T-7'], R1: ['c7', 'c11'], R2: ['h7', 'h11'], Q1: ['e12', 'e11', 'e10'], Q2: ['f12', 'f11', 'f10'], D1: ['T+9', 'a10'], D2: ['j10', 'B-9'],
      J3: ['a25', 'T-25'], R3: ['c25', 'c21'], R4: ['h25', 'h21'], Q3: ['e20', 'e21', 'e22'], Q4: ['f20', 'f21', 'f22'], D3: ['T+23', 'a22'], D4: ['j22', 'B-23'], J4: ['d10', 'd22'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VCC', 'B-': 'GND' },
  },
  stripboard: {
    size: [20, 6],
    parts: { J2: ['F1', 'E1'], R1: ['F2', 'B2'], Q1: ['A3', 'B3', 'C3'], Q2: ['E4', 'D4', 'C4'], R2: ['F5', 'D5'], D1: ['A6', 'C6'], D2: ['C7', 'E7'], J4: ['C8', 'C17'],
      D4: ['C10', 'E10'], D3: ['A11', 'C11'], R4: ['F12', 'D12'], Q4: ['E13', 'D13', 'C13'], Q3: ['A14', 'B14', 'C14'], R3: ['F15', 'B15'], J3: ['F16', 'E16'], J1: ['A19', 'E19'] },
  },
  pcb: { size: [55.88, 35.56], title: 'H-BRIDGE', parts: { J1: [2.54, 3.81, 0], J2: [2.54, 15.24, 0], R1: [3.81, 11.43, 0], R2: [3.81, 21.59, 0], Q1: [17.78, 8.89, 270], Q2: [17.78, 24.13, 90], D1: [22.86, 3.81, 270], D2: [22.86, 19.05, 270], J4: [27.94, 15.24, 0],
    D3: [33.02, 3.81, 270], D4: [33.02, 19.05, 270], Q3: [38.1, 8.89, 270], Q4: [38.1, 24.13, 90], R3: [52.07, 11.43, 180], R4: [52.07, 21.59, 180], J3: [53.34, 15.24, 0] } },
});

// ------------------------------------------------------------------ analogue building blocks
CL.add({
  id: 'bjt-current-mirror',
  group: 'transistor',
  title: 'Current mirror',
  summary: 'Three matched 2N3904s: the current set in one is copied into two others, whatever their loads — 1.1 mA each.',
  tags: ['transistor', 'bjt', 'npn', '2n3904', 'current mirror', 'current source', 'analogue', 'led'],
  level: 3,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '12V supply', sim: { dc: 12 } },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'sets the reference current' },
    { ref: 'R2', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K', desc: 'load A' },
    { ref: 'R3', type: 'R', value: '4k7', mpn: 'CFR-25JB-52-4K7', desc: 'load B (with D1)' },
    { ref: 'D1', type: 'LED', value: 'green' },
    { ref: 'Q1', type: 'NPN', value: '2N3904', mpn: '2N3904BU', desc: 'reference (diode-connected)' },
    { ref: 'Q2', type: 'NPN', value: '2N3904', mpn: '2N3904BU', desc: 'output A' },
    { ref: 'Q3', type: 'NPN', value: '2N3904', mpn: '2N3904BU', desc: 'output B' },
  ],
  nets: {
    VCC: ['J1.+', 'R1.1', 'R2.1', 'R3.1'], REF: ['R1.2', 'Q1.C', 'Q1.B', 'Q2.B', 'Q3.B'], OUT1: ['R2.2', 'Q2.C'], LED_A: ['R3.2', 'D1.A'], OUT2: ['D1.K', 'Q3.C'],
    GND: ['J1.-', 'Q1.E', 'Q2.E', 'Q3.E'],
  },
  explain: [
    'Q1 has its collector tied to its base, so it behaves as a diode: R1 pushes a reference current I_ref = (12 − 0.66) / 10 kΩ ≈ 1.13 mA into it, and Q1 settles at whatever base–emitter voltage that current needs (≈ 0.66 V). Q2 and Q3 have the same base–emitter voltage — their bases and emitters are wired to Q1’s — so if they are the same type at the same temperature they carry the same collector current. The current is “mirrored”.',
    'The outputs are current sinks: the current does not depend on the load. Load A is a 1 kΩ resistor (1.1 V across it) and load B is 4.7 kΩ plus an LED (7 V across them), yet both carry ≈ 1.12 mA. A mirror keeps that up as long as the output transistor stays out of saturation — here until its load drops more than about 11.5 V. The small shortfall from I_ref is the three base currents R1 also supplies: I_out = I_ref / (1 + 3/β).',
    'Real transistors fall short of the simulation in two ways. The Early effect makes the collector current rise a little with collector voltage (about 1 % per volt for a 2N3904), so Q2, with 11 V across it, carries ≈ 10 % more than Q1; and two separate packages are never at exactly the same temperature or Vbe. Matched pairs in one package (BCM847, DMMT3904) and a small emitter resistor in each leg (degeneration, 100–470 Ω) fix most of it. Mirrors are everywhere inside ICs — the tail current of an op-amp’s input pair, an LED driver’s channels — because on one die the transistors are matched for free.',
  ],
  probes: [{ name: 'ref', net: 'REF' }, { name: 'out a', net: 'OUT1' }, { name: 'out b', net: 'OUT2' }],
  analysis: { tstop: '1m', points: 100 },
  expect: [
    { what: 'current', probe: 'R1', value: 1.134e-3, tol: 0.02, why: 'I_ref = (12 − Vbe) / R1' },
    { what: 'current', probe: 'R2', value: 1.117e-3, tol: 0.03, why: 'load A carries I_ref / (1 + 3/β)' },
    { what: 'current', probe: 'R3', value: 1.117e-3, tol: 0.03, why: 'and so does load B, with six times the voltage across it' },
  ],
  schematic: { J1: [-3, -1, 1], R1: [4, -1, 1], Q1: [4, 5, 0], R2: [10, -1, 1], Q2: [10, 5, 0], R3: [16, -5, 1], D1: [16, 0, 1], Q3: [16, 5, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], R1: ['T+13', 'a12'], Q1: ['e10', 'e11', 'e12'], R2: ['T+19', 'a18'], Q2: ['e16', 'e17', 'e18'], R3: ['T+27', 'a26'], D1: ['c24', 'c26'], Q3: ['e22', 'e23', 'e24'] },
    rails: { 'T+': 'VCC', 'T-': 'GND' },
  },
  stripboard: {
    size: [18, 5],
    parts: { J1: ['A1', 'E1'], R1: ['A2', 'C2'], Q1: ['E4', 'D4', 'C4'], R2: ['A10', 'C10'], Q2: ['E9', 'D9', 'C9'], R3: ['A16', 'B16'], D1: ['C17', 'B17'], Q3: ['E14', 'D14', 'C14'] },
  },
  pcb: { size: [38.1, 27.94], title: 'CURRENT MIRROR', parts: { J1: [2.54, 13.97, 0], R1: [6.35, 2.54, 270], Q1: [10.16, 20.32, 90], R2: [15.24, 2.54, 270], Q2: [17.78, 20.32, 90], R3: [22.86, 2.54, 270], D1: [30.48, 10.16, 180], Q3: [25.4, 20.32, 90] } },
});

const ltp = { rc: 10e3, re: 470, rt: 10e3, vee: 9, vbe: 0.643 };
ltp.it = (ltp.vee - ltp.vbe) / (ltp.rt + ltp.re / 2); ltp.ie = ltp.it / 2; ltp.r_e = 0.02585 / ltp.ie;
// single-ended drive: the tail moves a little (r / Rt), and the 1 MΩ scope loads Rc by 1 %
ltp.r = ltp.r_e + ltp.re; ltp.load = 1e6 / (1e6 + ltp.rc);
ltp.gain = ltp.rc / (ltp.r * (2 + ltp.r / ltp.rt)) * 200 / 201 * ltp.load;
CL.add({
  id: 'bjt-long-tailed-pair',
  group: 'transistor',
  title: 'Long-tailed pair (differential amplifier)',
  summary: 'Two 2N3904s sharing a tail resistor amplify the difference between their bases: gain Rc / 2(re + Re) ≈ 9.4 on ±9 V.',
  tags: ['transistor', 'bjt', 'npn', '2n3904', 'differential amplifier', 'long tailed pair', 'op-amp input', 'analogue'],
  level: 3,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '0', '-'], value: '±9V supply', desc: 'two 9 V batteries in series, the middle as 0 V, or a dual bench supply', sim: { dual: 9 } },
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Input', desc: 'signal generator: 50 mV peak, 1 kHz', sim: { sine: { va: 0.05, freq: 1000 } } },
    { ref: 'J3', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a scope (1 MΩ)', sim: { r: '1meg' } },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'collector load, Q1' },
    { ref: 'R2', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'collector load, Q2' },
    { ref: 'R3', type: 'R', value: '470', mpn: 'CFR-25JB-52-470R', desc: 'emitter degeneration, Q1' },
    { ref: 'R4', type: 'R', value: '470', mpn: 'CFR-25JB-52-470R', desc: 'emitter degeneration, Q2' },
    { ref: 'R5', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'the tail' },
    { ref: 'Q1', type: 'NPN', value: '2N3904', mpn: '2N3904BU' },
    { ref: 'Q2', type: 'NPN', value: '2N3904', mpn: '2N3904BU' },
  ],
  nets: {
    VCC: ['J1.+', 'R1.1', 'R2.1'], VEE: ['J1.-', 'R5.2'], IN: ['J2.IN', 'Q1.B'], C1: ['R1.2', 'Q1.C'], OUT: ['R2.2', 'Q2.C', 'J3.OUT'],
    E1: ['Q1.E', 'R3.1'], E2: ['Q2.E', 'R4.1'], TAIL: ['R3.2', 'R4.2', 'R5.1'], GND: ['J1.0', 'J2.GND', 'J3.GND', 'Q2.B'],
  },
  netRoles: { VEE: 'negative' },
  explain: [
    'Two transistors share one emitter resistor — the “long tail” — to the negative supply. With both bases at 0 V the tail sits about 0.7 V below ground and carries (9 − 0.66) / 10 kΩ ≈ 0.81 mA, which splits equally: 0.41 mA each, so each collector sits at 9 − 10 kΩ × 0.41 mA ≈ 4.9 V. The tail current is nearly constant, so whatever one transistor takes, the other must give up. Raise Q1’s base and Q1 takes more of the tail current, Q2 less, and Q2’s collector rises.',
    'For a small difference v between the bases, each transistor’s current changes by v / 2(re + Re), where re = 26 mV / 0.41 mA ≈ 63 Ω and Re = 470 Ω is the degeneration resistor in each emitter. The output at Q2’s collector is therefore v · Rc / 2(re + Re) = 10 kΩ / 1066 Ω ≈ 9.4 times the input, in phase; Q1’s collector swings the same amount the other way. Without R3 and R4 the gain would be Rc / 2re ≈ 80, but only for inputs of a few millivolts.',
    'What the pair ignores matters as much: move both bases together (a common-mode signal, such as hum picked up equally on two wires) and both currents stay the same, because the tail fixes their sum. That is common-mode rejection, and it is why every op-amp, comparator and balanced audio input starts with a long-tailed pair. Replace R5 with a current source (a current mirror) and the rejection gets far better still.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'c1', net: 'C1' }, { name: 'out', net: 'OUT' }, { name: 'tail', net: 'TAIL' }],
  analysis: { tstop: '3m', points: 1500, probes: ['in', 'c1', 'out'], fstart: '10', fstop: '10meg', acin: 'J2', acout: 'out' },
  expect: [
    { what: 'gain', probe: 'out', f: 1000, value: ltp.gain, tol: 0.05, why: 'Rc / 2(re + Re)' },
    { what: 'dc', probe: 'out', value: (9 - ltp.rc * ltp.ie * 200 / 201) * ltp.load, tol: 0.03, why: 'half the tail current through Rc' },
    { what: 'dc', probe: 'tail', value: -ltp.vbe - ltp.ie * ltp.re, abs: 0.05, why: 'one Vbe and one degeneration drop below ground' },
    { what: 'pp', probe: 'c1', value: 0.1 * ltp.rc * (1 - 1 / (2 + ltp.r / ltp.rt)) / ltp.r * 200 / 201, tol: 0.05, from: 0.3, why: 'Q1’s collector swings about as much, inverted' },
  ],
  schematic: { J1P: [-8, -4, 1], J1N: [-8, 4, 1], J2: [-2, 7, 1], Q1: [4, 2, 0], R1: [4, -4, 1], R3: [4, 7, 1], Q2: [12, 2, 0], R2: [12, -4, 1], R4: [12, 7, 1], R5: [8, 12, 1], J3: [17, 3, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3', 'B+3'], J2: ['a15', 'T-16'], Q1: ['e14', 'e15', 'e16'], R1: ['T+17', 'a16'], R3: ['d14', 'h14'], Q2: ['e22', 'e23', 'e24'], R2: ['T+25', 'a24'], R4: ['d22', 'h22'], R5: ['j18', 'B+19'], J3: ['b24', 'T-24'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VEE', 'B-': 'GND' },
  },
  stripboard: {
    size: [17, 7],
    parts: { J1: ['A8', 'G8', 'F8'], J2: ['C2', 'G2'], Q1: ['D5', 'C5', 'B5'], R1: ['A6', 'B6'], R3: ['D6', 'E6'], Q2: ['D12', 'C12', 'B12'], R2: ['A13', 'B13'], R4: ['D13', 'E13'], R5: ['E9', 'F9'], J3: ['B16', 'G16'] },
  },
  pcb: { size: [45.72, 33.02], title: 'LONG-TAILED PAIR', parts: { J1: [3.81, 3.81, 0], J2: [3.81, 17.78, 0], Q1: [15.24, 17.78, 90], R1: [19.05, 2.54, 270], R3: [15.24, 22.86, 0], Q2: [30.48, 17.78, 90], R2: [34.29, 2.54, 270], R4: [38.1, 22.86, 180], R5: [8.89, 25.4, 90], J3: [41.91, 12.7, 0] } },
});

// ------------------------------------------------------------------ oscillators and triggers
const mv = { vcc: 6, r: 47e3, c: 10e-6, vbe: 0.65 };
mv.vsw = mv.vcc - 1.75 - 0.1;   // collector swing: the supply less the LED's knee and Vce(sat)
mv.half = mv.r * mv.c * Math.log((mv.vcc + mv.vsw - mv.vbe) / (mv.vcc - mv.vbe));
CL.add({
  id: 'bjt-astable-multivibrator',
  group: 'transistor',
  title: 'Astable multivibrator (two-transistor LED flasher)',
  summary: 'The classic two-transistor oscillator: cross-coupled capacitors flash two LEDs in turn at about 1.8 Hz.',
  tags: ['transistor', 'bjt', 'npn', '2n3904', 'astable', 'multivibrator', 'oscillator', 'flasher', 'led', 'beginner'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '6V battery', desc: 'four AA cells', sim: { dc: 6 } },
    { ref: 'R1', type: 'R', value: '470', mpn: 'CFR-25JB-52-470R', desc: 'LED resistor' },
    { ref: 'R2', type: 'R', value: '47k', mpn: 'CFR-25JB-52-47K', desc: 'timing resistor, Q1 base' },
    { ref: 'R3', type: 'R', value: '47k', mpn: 'CFR-25JB-52-47K', desc: 'timing resistor, Q2 base' },
    { ref: 'R4', type: 'R', value: '470', mpn: 'CFR-25JB-52-470R', desc: 'LED resistor' },
    { ref: 'C1', type: 'CP', value: '10µ', ic: '0', mpn: 'Electrolytic 10 µF 25 V', desc: 'timing capacitor' },
    { ref: 'C2', type: 'CP', value: '10µ', mpn: 'Electrolytic 10 µF 25 V', desc: 'timing capacitor' },
    { ref: 'C3', type: 'C', value: '1n', mpn: 'Ceramic 1 nF', desc: 'base capacitance, Q1' },
    { ref: 'C4', type: 'C', value: '1n', mpn: 'Ceramic 1 nF', desc: 'base capacitance, Q2' },
    { ref: 'D1', type: 'LED', value: 'red' },
    { ref: 'D2', type: 'LED', value: 'green' },
    { ref: 'Q1', type: 'NPN', value: '2N3904', mpn: '2N3904BU' },
    { ref: 'Q2', type: 'NPN', value: '2N3904', mpn: '2N3904BU' },
  ],
  nets: {
    VCC: ['J1.+', 'R1.1', 'R2.1', 'R3.1', 'R4.1'], LA1: ['R1.2', 'D1.A'], COL1: ['D1.K', 'Q1.C', 'C1.+'], B2: ['C1.-', 'R3.2', 'Q2.B', 'C4.1'],
    LA2: ['R4.2', 'D2.A'], COL2: ['D2.K', 'Q2.C', 'C2.+'], B1: ['C2.-', 'R2.2', 'Q1.B', 'C3.1'], GND: ['J1.-', 'Q1.E', 'Q2.E', 'C3.2', 'C4.2'],
  },
  explain: [
    'Each transistor is a switch with an LED in its collector, and each one’s collector is connected through a capacitor to the other one’s base. Suppose Q1 has just switched on: its collector drops from about 4 V to 0.1 V, and because a capacitor’s voltage cannot change instantly, C1 drags Q2’s base down by the same 4 V — to about −3.4 V. Q2 switches off hard and its LED goes out.',
    'Now R3 charges C1 and pulls Q2’s base back up from −3.4 V towards +6 V. When it reaches about +0.65 V, Q2 turns on, its collector falls, and C2 kicks Q1’s base negative in the same way: the circuit flips. Each half-cycle lasts t = R C · ln((Vcc + V_swing − Vbe) / (Vcc − Vbe)) ≈ 47 kΩ × 10 µF × 0.58 ≈ 0.27 s — close to the textbook 0.69 RC when the collector swings the full supply, shorter here because the LED takes 1.8 V of the swing. The LEDs blink alternately at about 1.8 Hz; unequal capacitors or resistors give unequal on and off times.',
    'The base is driven negative by nearly the whole collector swing, and a silicon base–emitter junction breaks down in reverse at about 6 V. Keeping the supply at 6 V (and the LED in the collector) keeps that swing below 4.5 V; at 9 V or more, add a diode in series with each base. In the simulation C1 starts charged differently from C2 — a real circuit starts from noise and component mismatch, a perfect simulation needs a nudge. C3 and C4 stand in for the transistors’ own junction capacitance, which the simulation’s model leaves out (without them each flip would have to happen in zero time); at 1 nF against 10 µF they do not change the timing, and they keep radio pickup off the bases.',
  ],
  probes: [{ name: 'q1 c', net: 'COL1' }, { name: 'q2 c', net: 'COL2' }, { name: 'q2 base', net: 'B2' }],
  analysis: { tstop: '4', points: 4000, method: 'be', currents: ['R1', 'R4'] },
  expect: [
    { what: 'freq', probe: 'q1 c', value: 1 / (2 * mv.half), tol: 0.1, from: 0.25, why: '1 / 2t, t = RC · ln((Vcc + V_swing − Vbe) / (Vcc − Vbe))' },
    { what: 'duty', probe: 'q1 c', value: 0.5, abs: 0.05, from: 0.25, why: 'equal halves: symmetrical R and C' },
    { what: 'min', probe: 'q2 base', value: -(mv.vsw - mv.vbe), abs: 0.5, from: 0.25, why: 'the base is kicked negative by the collector swing' },
    { what: 'imax', probe: 'R1', value: (6 - 1.9 - 0.1) / 470, tol: 0.12, from: 0.25, why: 'LED current (6 − 1.9 − 0.1) / 470 Ω' },
  ],
  schematic: { J1: [-6, 0, 1], R1: [2, -4, 1], D1: [2, 1, 1], Q1: [2, 6, 0], C3: [-2, 9, 1], R2: [6, -4, 1], C1: [9, 2, 0], C2: [9, 5, 2], R3: [12, -4, 1], R4: [16, -4, 1], D2: [16, 1, 1], Q2: [16, 6, 0], C4: [12, 9, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], Q1: ['e10', 'e11', 'e12'], Q2: ['e20', 'e19', 'e18'], C1: ['b12', 'b14'], R3: ['T+13', 'a14'], C2: ['c18', 'c16'], R2: ['T+16', 'a16'], C3: ['d11', 'd10'], C4: ['d19', 'd20'], D1: ['h12', 'h13'], R1: ['B+13', 'j13'], D2: ['h18', 'h17'], R4: ['B+17', 'j17'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VCC', 'B-': 'GND' },
  },
  stripboard: {
    size: [20, 6],
    parts: { J1: ['A1', 'E1'], R1: ['A2', 'B2'], D1: ['C4', 'B4'], Q1: ['E6', 'D6', 'C6'], C3: ['D5', 'E5'], R2: ['A8', 'D8'], C1: ['C10', 'D10'], C2: ['C12', 'F12'], R3: ['A14', 'D14'], Q2: ['E16', 'D16', 'C16'], D2: ['C17', 'B17'], C4: ['D18', 'E18'], R4: ['A19', 'B19'] },
  },
  pcb: { size: [40.64, 30.48], title: 'ASTABLE', parts: { J1: [2.54, 17.78, 0], R1: [3.81, 2.54, 270], D1: [8.89, 10.16, 90], Q1: [8.89, 20.32, 90], C3: [5.08, 24.13, 0], R2: [13.97, 2.54, 270], C1: [16.51, 16.51, 0], C2: [24.13, 21.59, 180], R3: [26.67, 2.54, 270], D2: [31.75, 10.16, 90], Q2: [31.75, 20.32, 90], C4: [29.21, 24.13, 0], R4: [36.83, 2.54, 270] } },
});

CL.add({
  id: 'bjt-schmitt-trigger',
  group: 'transistor',
  title: 'Schmitt trigger from two transistors',
  summary: 'Two 2N3904s sharing an emitter resistor: a slow, noisy input becomes a clean square wave, switching at two different thresholds.',
  tags: ['transistor', 'bjt', 'npn', '2n3904', 'schmitt trigger', 'hysteresis', 'comparator', 'emitter coupled'],
  level: 3,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '5V supply', sim: { dc: 5 } },
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Input', desc: 'a slow triangle wave, 0–5 V, 500 Hz', sim: { pulse: { v1: 0, v2: 5, td: 0, tr: '1m', tf: '1m', pw: '10µ', per: '2.01m' } } },
    { ref: 'J3', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a scope or a logic input', sim: { r: '1meg' } },
    { ref: 'R1', type: 'R', value: '2k2', mpn: 'CFR-25JB-52-2K2', desc: 'Q1 collector' },
    { ref: 'R2', type: 'R', value: '4k7', mpn: 'CFR-25JB-52-4K7', desc: 'Q1 collector to Q2 base' },
    { ref: 'R3', type: 'R', value: '4k7', mpn: 'CFR-25JB-52-4K7', desc: 'Q2 base to ground' },
    { ref: 'R4', type: 'R', value: '470', mpn: 'CFR-25JB-52-470R', desc: 'the shared emitter resistor' },
    { ref: 'R5', type: 'R', value: '2k2', mpn: 'CFR-25JB-52-2K2', desc: 'Q2 collector (output)' },
    { ref: 'R6', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'input resistor' },
    { ref: 'C1', type: 'C', value: '100p', mpn: 'Ceramic 100 pF C0G', desc: 'Q2 base capacitance' },
    { ref: 'Q1', type: 'NPN', value: '2N3904', mpn: '2N3904BU' },
    { ref: 'Q2', type: 'NPN', value: '2N3904', mpn: '2N3904BU' },
  ],
  nets: {
    VCC: ['J1.+', 'R1.1', 'R5.1'], IN: ['J2.IN', 'R6.1'], B1: ['R6.2', 'Q1.B'], C1: ['R1.2', 'Q1.C', 'R2.1'], B2: ['R2.2', 'R3.1', 'Q2.B', 'C1.1'], OUT: ['R5.2', 'Q2.C', 'J3.OUT'],
    E: ['Q1.E', 'Q2.E', 'R4.1'], GND: ['J1.-', 'J2.GND', 'J3.GND', 'R3.2', 'R4.2', 'C1.2'],
  },
  explain: [
    'With the input low, Q1 is off, so R1 and R2 feed Q2’s base from the supply: Q2 is on (saturated), its current through the shared emitter resistor R4 lifts the emitters to about 0.9 V, and the output — Q2’s collector — is low, at about 1.0 V. To switch Q1 on, the input must now rise above that emitter voltage plus one Vbe, plus the small drop in R6: the upper threshold, about 1.65 V here.',
    'Once Q1 starts conducting, its collector falls and pulls Q2’s base down with it; Q2’s current falls, the emitters fall, which turns Q1 on harder: positive feedback, and the circuit snaps over. Now Q1 is on and Q2 off, the output rises to 5 V, and the emitter voltage is set by Q1’s own current — lower than before. So the input has to fall below a lower threshold, about 1.22 V, before Q2 can take over again. The gap between the two thresholds, about 0.43 V, is the hysteresis; R4 and the R1–R2–R3 divider set both thresholds.',
    'Hysteresis is what makes a Schmitt trigger useful: a slow or noisy signal crossing a single threshold would make the output chatter on every wiggle; with two thresholds, noise smaller than the gap does nothing. Feed in the slow triangle and the output is a clean square wave whose edges come at the two thresholds — the duty cycle, (10 − V_up − V_down) / 10, shows them. This emitter-coupled form is the 1950s original; its output low is not 0 V but the emitter voltage plus V_CE(sat) ≈ 1 V, which is why later versions are built from an op-amp or come as logic (74HC14). C1 stands in for the few picofarads every real transistor has at its base: the simulation’s transistors have none, and without some capacitance the snap-over would have to happen in zero time.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'out', net: 'OUT' }, { name: 'emitters', net: 'E' }],
  analysis: { tstop: '8.04m', points: 4000 },
  expect: [
    { what: 'dc', probe: 'out', value: 1.0, abs: 0.1, why: 'input low: Q2 on, the output sits at the emitter voltage + Vce(sat)' },
    { what: 'max', probe: 'out', value: 5, abs: 0.1, from: 0.25, why: 'input high: Q2 off, the output rises to the supply' },
    { what: 'freq', probe: 'out', value: 1 / 2.01e-3, tol: 0.03, from: 0.1, why: 'one clean edge pair per input cycle' },
    { what: 'duty', probe: 'out', value: (10 - 1.65 - 1.22) / 10, abs: 0.03, from: 0.25, why: '(10 − V_up − V_down) / 10 for a 0–5 V triangle, V_up ≈ 1.65 V, V_down ≈ 1.22 V' },
  ],
  schematic: { J1: [-2, -4, 1], J2: [-7, 6, 1], R6: [-2, 2, 0], Q1: [3, 2, 0], R1: [3, -4, 1], R2: [8, -1, 0], R3: [10, 4, 1], C1: [12, 7, 1], Q2: [15, 3, 0], R5: [15, -4, 1], R4: [7, 10, 1], J3: [20, 1, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], J2: ['a9', 'T-9'], R6: ['b9', 'b13'], Q1: ['e12', 'e13', 'e14'], R1: ['T+15', 'a14'], R2: ['c14', 'c19'], Q2: ['e18', 'e19', 'e20'], R3: ['d19', 'h19'], C1: ['a19', 'T-19'], R5: ['T+21', 'a20'], R4: ['d12', 'h12'], J3: ['b20', 'T-23'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B-': 'GND' },
  },
  stripboard: {
    size: [15, 6],
    parts: { J1: ['A6', 'E6'], J2: ['F1', 'E1'], R6: ['F3', 'C3'], Q1: ['D4', 'C4', 'B4'], R1: ['A5', 'B5'], R2: ['B8', 'C8'], R4: ['D7', 'E7'], R3: ['C10', 'E10'], C1: ['C9', 'E9'], Q2: ['D11', 'C11', 'B11'], R5: ['A12', 'B12'], J3: ['B14', 'E14'] },
  },
  pcb: { size: [50.8, 30.48], title: 'SCHMITT TRIGGER', labels: { Q1: [21.59, 19.81], Q2: [39.37, 19.81] }, parts: { J1: [3.81, 3.81, 0], J2: [3.81, 15.24, 0], R6: [7.62, 15.24, 0], Q1: [21.59, 17.78, 90], R1: [25.4, 2.54, 270], R2: [25.4, 16.51, 0], C1: [30.48, 24.13, 0], R3: [43.18, 15.24, 270], Q2: [39.37, 17.78, 90], R5: [43.18, 2.54, 270], R4: [16.51, 24.13, 0], J3: [48.26, 7.62, 0] } },
});
})(typeof self !== 'undefined' ? self : this);

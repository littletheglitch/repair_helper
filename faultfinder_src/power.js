// Circuit library group: power supplies — rectifiers and regulators.
(function (root) {
'use strict';
const CL = typeof module !== 'undefined' && module.exports ? require('../circuit-library-core.js') : root.CircuitLibrary;
CL.group({ id: 'power', title: 'Power supplies', order: 7, about: 'Turning AC into DC, and DC into a steady voltage.' });

CL.add({
  id: 'bridge-rectifier',
  group: 'power',
  title: 'Bridge rectifier with smoothing',
  summary: 'Four 1N4007s and a 470 µF capacitor turn 9 V AC into about 11 V DC with 0.2 V of ripple at 11 mA.',
  tags: ['rectifier', 'bridge rectifier', 'full wave', 'smoothing capacitor', 'ripple', 'power supply', '1n4007'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['AC1', 'AC2'], value: '9V AC', desc: 'a 9 V transformer secondary (12.7 V peak, 50 Hz) — never mains directly', sim: { sine: { va: 12.73, freq: 50 } } },
    { ref: 'D1', type: 'D', value: '1N4007', mpn: '1N4007' },
    { ref: 'D2', type: 'D', value: '1N4007', mpn: '1N4007' },
    { ref: 'D3', type: 'D', value: '1N4007', mpn: '1N4007' },
    { ref: 'D4', type: 'D', value: '1N4007', mpn: '1N4007' },
    { ref: 'C1', type: 'CP', value: '470µ', mpn: 'Electrolytic 470 µF 25 V', fp: 'Capacitor_THT:CP_Radial_D10.0mm_P5.00mm' },
    { ref: 'J2', type: 'CONN', pins: ['+', '-'], value: 'DC out', desc: 'the load (simulated as 1 kΩ)', sim: { r: '1k' } },
  ],
  nets: { AC1: ['J1.AC1', 'D1.A', 'D3.K'], AC2: ['J1.AC2', 'D2.A', 'D4.K'], VOUT: ['D1.K', 'D2.K', 'C1.+', 'J2.+'], GND: ['D3.A', 'D4.A', 'C1.-', 'J2.-'] },
  netRoles: { VOUT: 'supply' },
  explain: [
    'On one half-cycle AC1 is positive: current flows through D1 to the output, through the load, and back through D4 to AC2. On the other half AC2 is positive and D2 and D3 conduct. Either way the output is positive — full-wave rectification — and two diode drops (about 1.5–1.7 V at the current peaks) are lost: 12.7 V peak in gives about 11 V out.',
    'Without C1 the output would be bumps at 100 Hz. C1 charges to the peak and then supplies the load until the next peak; it sags by ΔV ≈ I / (2 f C) = 11 mA / (2 × 50 Hz × 470 µF) ≈ 0.23 V. More current or less capacitance means more ripple. The capacitor is recharged in short, large gulps near each peak — several times the load current — which is what the diodes and the transformer must survive.',
    'Each diode sees the full peak voltage in reverse (1N4007: 1000 V), and the capacitor must be rated above the peak (25 V here). A regulator after this (see the 7805 supply) removes the remaining ripple.',
  ],
  probes: [{ name: 'vout', net: 'VOUT' }, { name: 'ac1', net: 'AC1' }],
  analysis: { tstop: '200m', points: 4000, currents: ['D1'] },
  expect: [
    { what: 'avg', probe: 'vout', value: 11.0, tol: 0.04, why: '12.7 V peak less two diode drops and half the ripple' },
    { what: 'pp', probe: 'vout', value: 0.23, tol: 0.3, why: 'ripple ≈ I / (2fC)' },
  ],
  schematic: { J1: [0, 0, 1], D1: [5, -4, 0], D3: [5, -1, 2], D2: [5, 2, 0], D4: [5, 5, 2], C1: [13, 0, 1], J2: [16, 0, 1] },
  breadboard: {
    parts: { J1: ['a10', 'a12'], D1: ['b18', 'b10'], D2: ['c18', 'c12'], D3: ['d10', 'd6'], D4: ['e12', 'e6'], C1: ['d18', 'd20'], J2: ['T+25', 'T-25'] },
    rails: { 'T+': 'VOUT', 'T-': 'GND' },
  },
  stripboard: { size: [16, 8], parts: { J1: ['A1', 'C1'], D1: ['E3', 'A3'], D2: ['E5', 'C5'], D3: ['A7', 'G7'], D4: ['C9', 'G9'], C1: ['E12', 'G12'], J2: ['E15', 'G15'] } },
  pcb: { size: [45.72, 27.94], parts: { J1: [3.81, 10.16, 0], D1: [19.05, 3.81, 180], D2: [19.05, 8.89, 180], D3: [8.89, 15.24, 0], D4: [8.89, 20.32, 0], C1: [27.94, 11.43, 0], J2: [41.91, 10.16, 0] } },
});

CL.add({
  id: 'regulator-7805',
  group: 'power',
  title: '7805 regulated 5 V supply',
  summary: 'An L7805 makes a steady 5 V from 7–25 V, with reverse-polarity protection, the datasheet capacitors and a power LED.',
  tags: ['regulator', '7805', 'l7805', 'linear regulator', 'power supply', '5v', 'dropout'],
  level: 1,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '12V in', desc: 'a 9–12 V DC adapter', sim: { dc: 12 } },
    { ref: 'D1', type: 'D', value: '1N4007', mpn: '1N4007', desc: 'reverse-polarity protection' },
    { ref: 'C1', type: 'C', value: '330n', mpn: 'Ceramic 330 nF 50 V' },
    { ref: 'U1', type: 'REG78', value: 'L7805', mpn: 'L7805CV' },
    { ref: 'C2', type: 'C', value: '100n', mpn: 'FG18X7R1H104KNT06' },
    { ref: 'R1', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K' },
    { ref: 'D2', type: 'LED', value: 'green' },
    { ref: 'J2', type: 'CONN', pins: ['+', '-'], value: '5V out', desc: 'the load (simulated as 50 Ω, 100 mA)', sim: { r: '50' } },
  ],
  nets: {
    VRAW: ['J1.+', 'D1.A'], VIN: ['D1.K', 'U1.IN', 'C1.1'], V5: ['U1.OUT', 'C2.1', 'R1.1', 'J2.+'], LED_A: ['R1.2', 'D2.A'],
    GND: ['J1.-', 'U1.GND', 'C1.2', 'C2.2', 'D2.K', 'J2.-'],
  },
  netRoles: { VRAW: 'supply', VIN: 'supply', V5: 'supply' },
  explain: [
    'A linear regulator is a transistor in series with the load, steered by an amplifier that compares the output with an internal reference and drops whatever voltage is left over. The 7805 holds its output at 5 V (±4 %) whatever the input, from about 7 V up to 25 V, and whatever the load up to about 1 A.',
    'It needs headroom: below about 2 V of input-to-output difference (the dropout) it can no longer regulate and the output follows the input down. With D1’s 0.8 V drop, the input must be at least 7.8 V. Everything above 5 V becomes heat: at 100 mA from 12 V the 7805 burns (11.2 − 5) × 0.1 ≈ 0.6 W — fine in free air; at 1 A it needs a heatsink.',
    'C1 (0.33 µF) and C2 (0.1 µF) are the values in ST’s datasheet; they keep the regulator stable, so put them close to its pins. D1 stops a reversed adapter from destroying it. The green LED takes (5 − 2.1) / 1 kΩ ≈ 3 mA to show the supply is on.',
  ],
  probes: [{ name: 'vin', net: 'VIN' }, { name: 'out', net: 'V5' }],
  analysis: { tstop: '1m', points: 200 },
  expect: [
    { what: 'dc', probe: 'out', value: 5, tol: 0.02, why: 'the regulated output' },
    { what: 'dc', probe: 'vin', value: 11.2, tol: 0.03, why: '12 V less the protection diode' },
  ],
  schematic: { J1: [-6, 0, 1], D1: [-2, -2, 0], C1: [2, 0, 1], U1: [7, -2, 0], C2: [12, 0, 1], R1: [15, 0, 1], D2: [15, 5, 1], J2: [19, 0, 1] },
  breadboard: {
    parts: { J1: ['a10', 'T-9'], D1: ['c20', 'c10'], C1: ['b20', 'b21'], U1: ['e20', 'e21', 'e22'], C2: ['a22', 'T-22'], R1: ['b22', 'b27'], D2: ['c28', 'c27'], J2: ['T+30', 'T-30'] },
    rails: { 'T+': 'V5', 'T-': 'GND' },
  },
  stripboard: { size: [18, 8], parts: { J1: ['B1', 'D1'], D1: ['C4', 'B4'], C1: ['C6', 'D6'], U1: ['C9', 'D9', 'E9'], C2: ['E11', 'D11'], R1: ['E13', 'F13'], D2: ['G15', 'F15'], J2: ['E17', 'D17'] } },
  pcb: { size: [40.64, 25.4], parts: { J1: [3.81, 3.81, 0], D1: [19.05, 3.81, 180], C1: [17.78, 8.89, 270], U1: [24.13, 10.16, 0], C2: [34.29, 10.16, 270], R1: [8.89, 17.78, 0], D2: [22.86, 17.78, 0], J2: [36.83, 3.81, 0] } },
});

// LM317: Vout = 1.25 V · (1 + R2 / R1) + I_adj · R2 (TI LM317 datasheet, I_adj ≈ 50 µA)
const LM_R1 = 240, LM_R2 = 5000 * 0.3, LM_OUT = 1.25 * (1 + LM_R2 / LM_R1) + 50e-6 * LM_R2;
CL.add({
  id: 'lm317-adjustable',
  group: 'power',
  title: 'LM317 adjustable regulator',
  summary: `An LM317 with R1 = 240 Ω and a 5 kΩ trimmer: Vout = 1.25 V · (1 + R2/R1), here ${LM_OUT.toFixed(2)} V from 12 V.`,
  tags: ['regulator', 'lm317', 'adjustable', 'linear regulator', 'power supply', 'bench supply', 'trimmer'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '12V in', desc: 'a 12 V DC adapter', sim: { dc: 12 } },
    { ref: 'C1', type: 'C', value: '100n', mpn: 'FG18X7R1H104KNT06', desc: 'input decoupling' },
    { ref: 'U1', type: 'LM317', value: 'LM317', mpn: 'LM317T' },
    { ref: 'R1', type: 'R', value: '240', mpn: 'CFR-25JB-52-240R', desc: 'sets the 5.2 mA through the divider' },
    { ref: 'RV1', type: 'POT', value: '5k', pos: 0.3, mpn: '3296W-1-502LF', desc: 'R2: sets the output (at 30 %: 1.5 kΩ)' },
    { ref: 'C2', type: 'CP', value: '10µ', mpn: 'Electrolytic 10 µF 25 V', desc: 'output capacitor (stability, transient response)' },
    { ref: 'J2', type: 'CONN', pins: ['+', '-'], value: 'DC out', desc: 'the load (simulated as 100 Ω)', sim: { r: '100' } },
  ],
  nets: {
    VIN: ['J1.+', 'C1.1', 'U1.IN'], VOUT: ['U1.OUT', 'R1.1', 'C2.+', 'J2.+'], ADJ: ['R1.2', 'U1.ADJ', 'RV1.1'],
    GND: ['J1.-', 'C1.2', 'RV1.W', 'RV1.3', 'C2.-', 'J2.-'],
  },
  netRoles: { VIN: 'supply', VOUT: 'supply' },
  explain: [
    'The LM317 does one thing: it keeps exactly 1.25 V (its reference) between its OUT and ADJ pins. It has no ground pin — its own small working current (about 50 µA) leaves through ADJ. Put R1 across that 1.25 V and a fixed 1.25 V / 240 Ω = 5.2 mA flows through it; the same current flows on down through R2 to ground, so the output is 1.25 V plus the drop across R2: Vout = 1.25 V · (1 + R2 / R1) + I_adj · R2.',
    `With the trimmer at 30 % (R2 = 1.5 kΩ) that is 1.25 × (1 + 1500 / 240) + 0.05 mA × 1.5 kΩ = ${LM_OUT.toFixed(2)} V. Turn the trimmer and the output moves from 1.25 V (R2 = 0) up to about 10 V, where the regulator runs out of headroom: like the 7805 it needs about 2 V more at its input than at its output (the dropout), and every volt it drops times the load current becomes heat — here (12 − ${LM_OUT.toFixed(1)}) V × ${(LM_OUT / 100 * 1000).toFixed(0)} mA ≈ ${((12 - LM_OUT) * LM_OUT / 100).toFixed(2)} W.`,
    'Why 240 Ω? The LM317 needs at least about 5 mA flowing out of OUT to stay in regulation (more on the big LM317s), so R1 is chosen to draw that even with no load connected. Keep R1 right at the regulator’s pins: any wire resistance between them adds to the 1.25 V error and is multiplied up with it.',
    'C1 is the input capacitor the datasheet asks for when the regulator is more than a few centimetres from the supply’s own capacitor; C2 (10 µF) improves the response to sudden load changes. A 10 µF capacitor from ADJ to ground would cut the ripple rejection further, and a diode from OUT to IN would protect the chip if the input were shorted while C2 is charged — both are in the datasheet’s full circuit.',
  ],
  probes: [{ name: 'out', net: 'VOUT' }, { name: 'adj', net: 'ADJ' }],
  analysis: { tstop: '1m', points: 200, currents: ['R1'] },
  expect: [
    { what: 'dc', probe: 'out', value: LM_OUT, tol: 0.02, why: '1.25 V · (1 + R2/R1) + I_adj · R2' },
    { what: 'dc', probe: 'adj', value: LM_OUT - 1.25, tol: 0.03, why: 'OUT sits 1.25 V above ADJ' },
    { what: 'current', probe: 'R1', value: 1.25 / LM_R1, tol: 0.03, why: '1.25 V across R1' },
  ],
  schematic: { J1: [0, 0, 1], C1: [4, 0, 1], U1: [9, -2, 0], R1: [14, 1, 1], RV1: [9, 5, 1], C2: [18, 1, 1], J2: [22, 1, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], C1: ['a22', 'T-23'], U1: ['e20', 'e21', 'e22'], R1: ['a21', 'a17'], RV1: ['c17', 'c16', 'c15'], C2: ['B+27', 'B-27'], J2: ['B+30', 'B-30'] },
    rails: { 'T+': 'VIN', 'T-': 'GND', 'B+': 'VOUT', 'B-': 'GND' },
  },
  stripboard: { size: [17, 5], parts: { J1: ['A1', 'E1'], C1: ['A3', 'E3'], U1: ['C6', 'B6', 'A6'], R1: ['B8', 'C8'], RV1: ['C11', 'D11', 'D12'], C2: ['B14', 'E14'], J2: ['B16', 'E16'] } },
  pcb: { size: [43.18, 27.94], parts: { J1: [3.81, 11.43, 0], C1: [8.89, 11.43, 270], U1: [15.24, 8.89, 0], R1: [25.4, 8.89, 270], RV1: [12.7, 21.59, 0], C2: [29.21, 11.43, 0], J2: [39.37, 11.43, 0] } },
});

// a zener shunt regulator: R1 sets the current, the zener takes whatever the load does not
const ZS = { vin: 12, r: 220, vz: 5.1, rl: 1000 };
CL.add({
  id: 'zener-shunt',
  group: 'power',
  title: 'Zener shunt regulator',
  summary: 'A 220 Ω resistor and a 5.1 V zener hold a 1 kΩ load at about 5.2 V from 12 V — the simplest regulator there is.',
  tags: ['zener', 'shunt regulator', 'voltage reference', 'bzx55', 'power supply', 'beginner'],
  level: 1,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '12V in', desc: 'a 12 V DC supply', sim: { dc: ZS.vin } },
    { ref: 'R1', type: 'R', value: '220', mpn: 'CFR-25JB-52-220R', desc: 'series resistor (0.25 W)' },
    { ref: 'D1', type: 'ZD', value: '5.1V', bv: 5.1, mpn: 'BZX55C5V1', lcsc: 'C5158979', desc: '5.1 V, 500 mW zener' },
    { ref: 'C1', type: 'CP', value: '10µ', mpn: 'Electrolytic 10 µF 25 V' },
    { ref: 'J2', type: 'CONN', pins: ['+', '-'], value: '5V out', desc: 'the load (simulated as 1 kΩ, 5 mA)', sim: { r: String(ZS.rl) } },
  ],
  nets: { VIN: ['J1.+', 'R1.1'], VZ: ['R1.2', 'D1.K', 'C1.+', 'J2.+'], GND: ['J1.-', 'D1.A', 'C1.-', 'J2.-'] },
  netRoles: { VIN: 'supply', VZ: 'supply' },
  explain: [
    'A zener diode is made to break down in reverse at a well-defined voltage, and once it does its voltage hardly changes with current. Fed through a resistor, it clamps the node at about 5.1 V: R1 carries (12 − 5.2) / 220 Ω ≈ 31 mA, the 1 kΩ load takes 5 mA of it and the zener soaks up the remaining 26 mA.',
    'That is the whole trick, and its weakness: the zener must always carry some current (a milliamp or so) to stay in breakdown, and it must survive taking all of R1’s current when the load is removed. Size R1 for the largest load at the lowest input, then check the zener’s power with no load at the highest input: 31 mA × 5.1 V ≈ 0.16 W here, comfortably inside a 500 mW BZX55. R1 dissipates (6.8 V)² / 220 Ω ≈ 0.21 W — use a 0.25 W part at least, better 0.5 W.',
    'Regulation is modest: the zener’s dynamic resistance (tens of ohms at these currents) means a 1 V change at the input moves the output by roughly r_z / (R1 + r_z) of a volt. That is fine for a reference or a few milliamps, but anything hungrier wants the zener driving a transistor (an emitter follower), or a proper regulator like the 7805 or LM317. C1 lowers the noise a zener makes and its output impedance at high frequencies.',
  ],
  probes: [{ name: 'out', net: 'VZ' }],
  analysis: { tstop: '1m', points: 200, currents: ['R1', 'D1', 'J2'] },
  expect: [
    { what: 'dc', probe: 'out', value: 5.18, tol: 0.03, why: 'the zener voltage at 26 mA' },
    { what: 'current', probe: 'R1', value: (ZS.vin - 5.18) / ZS.r, tol: 0.03, why: '(12 − Vz) / R1' },
  ],
  schematic: { J1: [0, 0, 1], R1: [4, -2, 0], D1: [8, 0, 3], C1: [12, 0, 1], J2: [16, 0, 1] },
  breadboard: { parts: { J1: ['T+3', 'T-3'], R1: ['a8', 'a14'], D1: ['b14', 'T-16'], C1: ['B+19', 'B-19'], J2: ['B+23', 'B-23'] }, rails: { 'T+': 'VIN', 'T-': 'GND', 'B+': 'VZ', 'B-': 'GND' } },
  stripboard: { size: [12, 6], parts: { J1: ['A1', 'F1'], R1: ['A4', 'C4'], D1: ['C6', 'F6'], C1: ['C8', 'F8'], J2: ['C11', 'F11'] } },
  pcb: { size: [38.1, 20.32], parts: { J1: [3.81, 6.35, 0], R1: [8.89, 3.81, 0], D1: [22.86, 6.35, 270], C1: [27.94, 8.89, 270], J2: [34.29, 6.35, 0] } },
});

CL.add({
  id: 'reverse-polarity',
  group: 'power',
  title: 'Reverse-polarity protection: diode vs P-MOSFET',
  summary: 'The same 12 V feeds two 120 mA loads, one through a 1N4007 (0.8 V lost) and one through an IRF9540N “ideal diode” (15 mV lost); both block a reversed supply.',
  tags: ['reverse polarity', 'protection', 'ideal diode', 'p-mosfet', 'irf9540n', 'pmos', '1n4007', 'power supply'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '12V in', desc: 'a 12 V supply that is plugged in backwards halfway through (simulated as +12 V, then −12 V)', sim: { pulse: { v1: 12, v2: -12, td: '5m', tr: '20µ', tf: '20µ', pw: '5m', per: '10m' } } },
    { ref: 'D1', type: 'D', value: '1N4007', mpn: '1N4007', lcsc: 'C2985028', desc: 'series diode' },
    { ref: 'J2', type: 'CONN', pins: ['+', '-'], value: 'Load A', desc: 'the load behind the diode (simulated as 100 Ω)', sim: { r: '100' } },
    { ref: 'Q1', type: 'PMOS', value: 'IRF9540N', mpn: 'IRF9540NPBF', vth: '3', kp: '1.2', desc: 'P-channel MOSFET, 0.117 Ω, drain to the input' },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'pulls the gate to 0 V' },
    { ref: 'D2', type: 'ZD', value: '10V', bv: 10, mpn: 'BZX55C10', lcsc: 'C5158975', desc: 'clamps the gate to 10 V below the source' },
    { ref: 'J3', type: 'CONN', pins: ['+', '-'], value: 'Load B', desc: 'the load behind the MOSFET (simulated as 100 Ω)', sim: { r: '100' } },
  ],
  nets: {
    VIN: ['J1.+', 'D1.A', 'Q1.D'], OUTA: ['D1.K', 'J2.+'], OUTB: ['Q1.S', 'D2.K', 'J3.+'], GATE: ['Q1.G', 'R1.1', 'D2.A'],
    GND: ['J1.-', 'J2.-', 'J3.-', 'R1.2'],
  },
  netRoles: { VIN: 'supply', OUTA: 'supply', OUTB: 'supply' },
  explain: [
    'Plug a battery in backwards and most circuits die: chips conduct through their protection diodes and electrolytic capacitors vent. The cheapest cure is a diode in series (top): it conducts for the right polarity and blocks the wrong one. Its cost is its forward drop — about 0.8 V at 120 mA for a 1N4007 — which is lost voltage and wasted power (0.1 W here, 0.8 W at 1 A), a big deal from a 3.7 V cell.',
    'The P-MOSFET (bottom) does the same job with almost no drop. It goes in “backwards”: drain to the input, source to the load. Connected the right way, the MOSFET’s built-in body diode (drain → source for a P-channel part) conducts first and lifts the source towards 12 V; the gate is held at 0 V by R1, so the gate is 12 V below the source and the channel turns fully on, shorting out its own body diode. What remains is I · R_DS(on) = 0.12 A × 0.12 Ω ≈ 15 mV. (The simulation’s MOSFET model has no body diode; it conducts either way round, which gives the same result.)',
    'Reverse the supply and the input is at −12 V: the gate is then no lower than the source, the channel stays off, and the body diode faces the wrong way — nothing flows. D2 keeps the gate within 10 V of the source, since most MOSFETs are rated for only ±20 V gate to source; with a 12 V supply it barely conducts (0.2 mA through R1).',
    'Watch the two outputs: both are about 0 V once the supply flips at 5 ms. Choose a MOSFET with a gate threshold well below your lowest supply voltage (logic-level parts for 3–5 V) and an R_DS(on) that keeps I² · R small.',
  ],
  probes: [{ name: 'in', net: 'VIN' }, { name: 'diode', net: 'OUTA' }, { name: 'mosfet', net: 'OUTB', at: 'J3.+' }],
  analysis: { tstop: '10m', points: 1000, currents: ['J2', 'J3'] },
  expect: [
    { what: 'max', probe: 'diode', value: 11.2, tol: 0.02, from: 0, why: '12 V less a diode drop of 0.8 V' },
    { what: 'max', probe: 'mosfet', value: 11.985, abs: 0.02, from: 0, why: '12 V less 0.12 A × 0.12 Ω' },
    { what: 'final', probe: 'diode', value: 0, abs: 0.01, why: 'reversed supply: blocked' },
    { what: 'final', probe: 'mosfet', value: 0, abs: 0.01, why: 'reversed supply: blocked' },
  ],
  schematic: { J1: [0, 1, 1], D1: [10, -1, 0], J2: [16, 2, 1], Q1: [4, 4, 2], R1: [10, 10, 1], D2: [8, 7, 2], J3: [4, 10, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], D1: ['a20', 'a10'], J2: ['b20', 'T-21'], Q1: ['e25', 'e27', 'e29'], R1: ['a25', 'T-23'], D2: ['b29', 'b25'], J3: ['c29', 'T-31'] },
    rails: { 'T+': 'VIN', 'T-': 'GND' },
  },
  stripboard: { size: [16, 7], parts: { J1: ['A1', 'G1'], D1: ['B4', 'A4'], J2: ['B7', 'G7'], Q1: ['E9', 'A9', 'D9'], R1: ['E11', 'G11'], D2: ['D12', 'E12'], J3: ['D14', 'G14'] } },
  pcb: { size: [45.72, 30.48], title: 'Reverse-polarity protection', parts: { J1: [3.81, 11.43, 0], D1: [8.89, 3.81, 0], J2: [41.91, 3.81, 0], Q1: [12.7, 17.78, 0], R1: [8.89, 24.13, 0], D2: [22.86, 19.05, 0], J3: [41.91, 16.51, 0] } },
});

// 555 voltage doubler: the 555 square wave pumps C3 (Greinacher / Delon half-wave doubler from DC)
const DB = { ra: 1e3, rb: 10e3, ct: 10e-9 };
CL.add({
  id: 'voltage-doubler-555',
  group: 'power',
  title: '555 voltage doubler (charge pump)',
  summary: 'A 555 square wave at 6.9 kHz and two Schottky diodes pump 9 V up to about 15.7 V — more voltage, a little current.',
  tags: ['charge pump', 'voltage doubler', '555', 'ne555', 'schottky', '1n5819', 'dc-dc', 'power supply'],
  level: 3,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9V battery', sim: { dc: 9 } },
    { ref: 'U1', type: 'NE555', value: 'NE555', mpn: 'NE555P' },
    { ref: 'R1', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K', desc: 'Ra' },
    { ref: 'R2', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'Rb' },
    { ref: 'C1', type: 'C', value: '10n', ic: '0', mpn: 'Ceramic 10 nF', desc: 'timing capacitor' },
    { ref: 'C2', type: 'C', value: '10n', mpn: 'Ceramic 10 nF', desc: 'control-voltage decoupling' },
    { ref: 'C3', type: 'CP', value: '10µ', mpn: 'Electrolytic 10 µF 25 V', desc: 'the pump (flying) capacitor' },
    { ref: 'D1', type: 'D', value: '1N5819', mpn: '1N5819', lcsc: 'C2474', is: '3µ', nf: '1.4', desc: 'Schottky: charges C3 from the supply' },
    { ref: 'D2', type: 'D', value: '1N5819', mpn: '1N5819', lcsc: 'C2474', is: '3µ', nf: '1.4', desc: 'Schottky: passes the pumped charge to C4' },
    { ref: 'C4', type: 'CP', value: '10µ', mpn: 'Electrolytic 10 µF 25 V', desc: 'output reservoir' },
    { ref: 'J2', type: 'CONN', pins: ['+', '-'], value: 'HV out', desc: 'the load (simulated as 10 kΩ, about 1.5 mA)', sim: { r: '10k' } },
  ],
  nets: {
    VCC: ['J1.+', 'U1.VCC', 'U1.RESET', 'R1.1', 'D1.A'], DIS: ['R1.2', 'R2.1', 'U1.DIS'], THR: ['R2.2', 'U1.THR', 'U1.TRIG', 'C1.1'], CTRL: ['U1.CTRL', 'C2.1'],
    OUT: ['U1.OUT', 'C3.-'], PUMP: ['C3.+', 'D1.K', 'D2.A'], VOUT: ['D2.K', 'C4.+', 'J2.+'], GND: ['J1.-', 'U1.GND', 'C1.2', 'C2.2', 'C4.-', 'J2.-'],
  },
  netRoles: { VCC: 'supply', VOUT: 'supply' },
  explain: [
    'The 555 runs as an astable at 1.44 / ((Ra + 2Rb) · C) = 1.44 / (21 kΩ × 10 nF) ≈ 6.9 kHz, so its output (pin 3) is a square wave between 0 V and about 7.3 V (a bipolar NE555’s output high sits about 1.7 V below its supply). That square wave drives the bottom plate of the pump capacitor C3.',
    'While the output is low, the bottom of C3 is at 0 V and D1 charges its top to the supply less a Schottky drop: about 8.7 V across C3. When the output goes high, the bottom of C3 jumps up by 7.3 V and carries the top with it, to roughly 8.7 + 7.3 = 16 V. D1 now blocks, D2 conducts, and the charge tops up the reservoir C4. Thousands of cycles a second, it settles at about Vcc + V_out(high) − 2 V_F ≈ 15.7 V.',
    'A charge pump trades current for voltage: every bit of charge delivered at 16 V has to be taken from the supply, so the input current is more than twice the output current, and the output sags with load — roughly I / (f · C) per cycle, plus the 555’s output resistance. It suits op-amp rails, LCD bias and gate drivers needing a few milliamps. Schottky diodes (1N5819, 0.3 V) instead of 1N4007s (0.7 V) keep almost a volt more; a CMOS TLC555 or an ICL7660 does it with less loss still. Swap D1 and D2 and ground C4’s other end and the same circuit makes a negative supply instead.',
  ],
  probes: [{ name: 'out555', net: 'OUT', at: 'C3.-' }, { name: 'pump', net: 'PUMP', at: 'D2.A' }, { name: 'vout', net: 'VOUT', at: 'J2.+' }],
  analysis: { tstop: '10m', points: 6000, currents: ['D2'] },
  expect: [
    { what: 'freq', probe: 'out555', value: 1.44 / ((DB.ra + 2 * DB.rb) * DB.ct), tol: 0.08, why: '1.44 / ((Ra + 2Rb) · C)' },
    { what: 'avg', probe: 'vout', value: 15.7, tol: 0.04, from: 0.7, why: 'Vcc + V_out(high) − 2 V_F' },
    { what: 'pp', probe: 'vout', value: 0.023, abs: 0.015, from: 0.7, why: 'ripple ≈ I / (f · C4) = 1.6 mA / (6.8 kHz × 10 µF)' },
  ],
  schematic: { J1: [-16, -7, 1], U1: [4, 0, 0], R1: [11, -6, 1], R2: [11, -1, 1], C1: [11, 4, 1], C2: [8, 6, 1], C3: [-3, 1, 0], D1: [-5, -3, 1], D2: [-9, 1, 2], C4: [-11, 5, 1], J2: [-15, 5, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], U1: 'e20', R1: ['B+19', 'j21'], R2: ['h21', 'h26'], C1: ['g26', 'g28'], C2: ['j23', 'j25'], C3: ['b16', 'b22'], D1: ['c16', 'T+15'], D2: ['d10', 'd16'], C4: ['c10', 'T-9'], J2: ['a10', 'T-6'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VCC', 'B-': 'GND' },
  },
  stripboard: {
    size: [20, 12],
    parts: { J1: ['A1', 'L1'], U1: 'D8', R1: ['A13', 'E13'], R2: ['E15', 'F15'], C1: ['F17', 'H17'], C2: ['G19', 'H19'], C3: ['J3', 'F3'], D1: ['J2', 'A2'], D2: ['K4', 'J4'], C4: ['K5', 'L5'], J2: ['K7', 'L7'] },
    links: [['E6', 'I6'], ['F14', 'I14']],
  },
  pcb: { size: [50.8, 35.56], parts: { J1: [3.81, 3.81, 0], U1: [21.59, 10.16, 0], R1: [33.02, 6.35, 0], R2: [33.02, 11.43, 0], C1: [36.83, 17.78, 0], C2: [27.94, 22.86, 0], C3: [12.7, 19.05, 0], D1: [8.89, 8.89, 270], D2: [3.81, 26.67, 0], C4: [17.78, 27.94, 0], J2: [46.99, 26.67, 0] } },
});

// a two-transistor current limiter: Q2 steals Q1's base drive once I · R2 reaches a Vbe
CL.add({
  id: 'current-limiter',
  group: 'power',
  title: 'Two-transistor current limiter',
  summary: 'Two 2N3904s and a 22 Ω sense resistor let a 1 kΩ load have its 11 mA, but hold a short circuit to about 30 mA.',
  tags: ['current limit', 'current limiter', 'short circuit protection', 'constant current', '2n3904', 'transistor', 'power supply'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '12V in', desc: 'a 12 V supply', sim: { dc: 12 } },
    { ref: 'R1', type: 'R', value: '4k7', mpn: 'CFR-25JB-52-4K7', desc: 'base drive for Q1' },
    { ref: 'Q1', type: 'NPN', value: '2N3904', mpn: '2N3904BU', desc: 'pass transistor' },
    { ref: 'Q2', type: 'NPN', value: '2N3904', mpn: '2N3904BU', desc: 'current sense transistor' },
    { ref: 'R2', type: 'R', value: '22', mpn: 'CFR-25JB-52-22R', desc: 'current sense resistor: I_limit ≈ 0.65 V / 22 Ω' },
    { ref: 'J2', type: 'CONN', pins: ['+', '-'], value: 'Load', desc: 'the load (simulated as 1 kΩ)', sim: { r: '1k' } },
    { ref: 'SW1', type: 'PUSH', mpn: 'TS-1187A-B-A-B', desc: 'press to short the output (pressed at 1 ms)' },
  ],
  nets: {
    VIN: ['J1.+', 'R1.1', 'Q1.C'], BASE: ['R1.2', 'Q1.B', 'Q2.C'], SENSE: ['Q1.E', 'R2.1', 'Q2.B'], OUT: ['R2.2', 'Q2.E', 'J2.+', 'SW1.1'],
    GND: ['J1.-', 'J2.-', 'SW1.2'],
  },
  netRoles: { VIN: 'supply' },
  explain: [
    'Q1 is an emitter follower: R1 feeds its base, and its emitter — and so the output — sits about two diode drops below the supply. With the 1 kΩ load connected, about 11 mA flows, the 22 Ω sense resistor R2 drops a quarter of a volt, and Q2 (whose base–emitter junction sits across R2) stays off. The load gets what it asks for.',
    'Now short the output (press SW1). The current rises until the drop across R2 reaches Q2’s turn-on voltage, about 0.65 V. Q2 then conducts and diverts R1’s current away from Q1’s base, so Q1 can pass no more: the current is held at I_limit ≈ V_BE / R2 ≈ 0.65 / 22 ≈ 30 mA instead of the amps a short would draw. The simulation shorts the output at 1 ms; the current through R2 jumps only from 11 mA to about 30 mA.',
    'The price is heat in Q1 during the fault: nearly all of the 12 V across it at 30 mA is 0.36 W, within a TO-92 2N3904’s 0.625 W. Raise the limit (smaller R2) and you need a power transistor on a heatsink. V_BE falls about 2 mV per °C, so the limit drifts down as Q2 warms — fine for protection, not a precision current source. A precise one is an LM317 with a single resistor (I = 1.25 V / R) or an op-amp loop.',
  ],
  probes: [{ name: 'out', net: 'OUT' }, { name: 'sense', net: 'SENSE' }],
  analysis: { tstop: '2m', points: 400, currents: ['R2'], events: [{ t: 1e-3, part: 'SW1', state: { pressed: true } }] },
  expect: [
    { what: 'current', probe: 'R2', value: 0.0108, tol: 0.05, why: 'normal load: (12 − 2 V_BE-ish) / 1 kΩ' },
    { what: 'imax', probe: 'R2', value: 0.03, tol: 0.12, from: 0, why: 'short circuit: I_limit ≈ 0.65 V / 22 Ω' },
    { what: 'final', probe: 'out', value: 0, abs: 0.01, why: 'the output is shorted' },
  ],
  schematic: { J1: [-4, 1, 1], R1: [2, -2, 1], Q1: [6, 0, 0], R2: [6, 5, 1], Q2: [10, 5, 0], J2: [15, 9, 1], SW1: [19, 9, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], R1: ['T+10', 'a13'], Q1: ['e14', 'e13', 'e12'], Q2: ['e18', 'e17', 'e16'], R2: ['a14', 'a18'], J2: ['b18', 'T-21'], SW1: 'e22' },
    rails: { 'T+': 'VIN', 'T-': 'GND' },
  },
  stripboard: { size: [17, 6], parts: { J1: ['A1', 'F1'], R1: ['A4', 'B4'], Q1: ['C6', 'B6', 'A6'], Q2: ['D8', 'C8', 'B8'], R2: ['C10', 'D10'], J2: ['D12', 'F12'], SW1: 'D14' } },
  pcb: { size: [43.18, 25.4], parts: { J1: [3.81, 8.89, 0], R1: [8.89, 3.81, 0], Q1: [12.7, 12.7, 0], Q2: [22.86, 12.7, 0], R2: [21.59, 3.81, 0], J2: [39.37, 3.81, 0], SW1: [30.48, 12.7, 0] } },
});

// a buck converter from parts in this library: a 555 PWM oscillator, an NPN level shifter, a P-MOSFET switch,
// a Schottky catch diode, an inductor and a reservoir capacitor
const BK = { vin: 12, ra: 1e3, rb: 1e3, ct: 10e-9, l: 470e-6, rl: 47 };
BK.f = 1.44 / ((BK.ra + 2 * BK.rb) * BK.ct); BK.d = (BK.ra + BK.rb) / (BK.ra + 2 * BK.rb);
CL.add({
  id: 'buck-555',
  group: 'power',
  title: '555 buck converter (step-down switcher)',
  summary: `A 555 switches an IRF9540N at ${(BK.f / 1000).toFixed(0)} kHz into a 470 µH inductor: 12 V in, about 7.8 V out at 165 mA, the inductor current never stopping.`,
  tags: ['buck converter', 'switch mode', 'smps', 'dc-dc', 'pwm', '555', 'inductor', 'pmos', 'irf9540n', 'schottky', '1n5819', 'power supply'],
  level: 3,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '12V in', desc: 'a 12 V DC supply', sim: { dc: BK.vin } },
    { ref: 'U1', type: 'NE555', value: 'NE555', mpn: 'NE555P' },
    { ref: 'R1', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K', desc: 'Ra' },
    { ref: 'R2', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K', desc: 'Rb' },
    { ref: 'C1', type: 'C', value: '10n', ic: '0', mpn: 'Ceramic 10 nF', desc: 'timing capacitor' },
    { ref: 'C2', type: 'C', value: '10n', mpn: 'Ceramic 10 nF', desc: 'control-voltage decoupling' },
    { ref: 'R3', type: 'R', value: '2k2', mpn: 'CFR-25JB-52-2K2', desc: 'base resistor' },
    { ref: 'Q1', type: 'NPN', value: '2N3904', mpn: '2N3904BU', desc: 'level shifter: pulls the MOSFET gate down' },
    { ref: 'R4', type: 'R', value: '470', mpn: 'CFR-25JB-52-470R', desc: 'gate pull-up: turns the MOSFET off' },
    { ref: 'Q2', type: 'PMOS', value: 'IRF9540N', mpn: 'IRF9540NPBF', vth: '3', kp: '1.2', desc: 'the switch' },
    { ref: 'D1', type: 'D', value: '1N5819', mpn: '1N5819', lcsc: 'C2474', is: '3µ', nf: '1.4', desc: 'Schottky catch diode' },
    { ref: 'L1', type: 'L', value: '470µ', mpn: 'Radial inductor 470 µH 0.5 A', desc: 'energy store' },
    { ref: 'C3', type: 'CP', value: '100µ', mpn: 'Electrolytic 100 µF 25 V low-ESR', fp: 'Capacitor_THT:CP_Radial_D6.3mm_P2.50mm' },
    { ref: 'J2', type: 'CONN', pins: ['+', '-'], value: 'DC out', desc: 'the load (simulated as 47 Ω)', sim: { r: String(BK.rl) } },
  ],
  nets: {
    VIN: ['J1.+', 'U1.VCC', 'U1.RESET', 'R1.1', 'R4.1', 'Q2.S'], DIS: ['R1.2', 'R2.1', 'U1.DIS'], THR: ['R2.2', 'U1.THR', 'U1.TRIG', 'C1.1'], CTRL: ['U1.CTRL', 'C2.1'],
    OUT: ['U1.OUT', 'R3.1'], BASE: ['R3.2', 'Q1.B'], GATE: ['Q1.C', 'R4.2', 'Q2.G'], SW: ['Q2.D', 'D1.K', 'L1.1'], VOUT: ['L1.2', 'C3.+', 'J2.+'],
    GND: ['J1.-', 'U1.GND', 'C1.2', 'C2.2', 'Q1.E', 'D1.A', 'C3.-', 'J2.-'],
  },
  netRoles: { VIN: 'supply', VOUT: 'supply' },
  explain: [
    `A linear regulator turns the surplus voltage into heat; a switching (buck) converter avoids that by switching the input fully on and fully off and smoothing the result. Here a 555 astable runs at 1.44 / ((Ra + 2Rb) · C) ≈ ${(BK.f / 1000).toFixed(0)} kHz with its output high ${(BK.d * 100).toFixed(0)} % of the time. Each time it goes high, Q1 pulls the P-MOSFET’s gate down to 0 V and Q2 connects the 12 V input to the switch node SW; when it goes low, R4 pulls the gate back up to 12 V and Q2 turns off.`,
    `The inductor is what makes it work. While Q2 is on, L1 has (12 − Vout) across it and its current ramps up, storing energy (½ L I²). When Q2 turns off, the inductor insists on keeping its current flowing: SW swings below ground until the Schottky diode D1 conducts, and the current ramps down through D1, L1 and the load. Averaged over a cycle the inductor’s voltage must be zero, so Vout ≈ D · Vin = ${BK.d.toFixed(2)} × 12 ≈ ${(BK.d * 12).toFixed(1)} V, less the switch and diode losses — the simulation gives about 7.8 V at 165 mA. Watch SW (a square wave between −0.4 V and 12 V) and the smooth output.`,
    `The ripple current in L1 is (Vin − Vout) · D / (f · L) ≈ ${((12 - 7.8) * BK.d / (BK.f * BK.l) * 1000).toFixed(0)} mA peak to peak, less than twice the load current, so the current never falls to zero (continuous conduction: about 0.09–0.24 A here). C3 absorbs that ripple, leaving tens of millivolts on the output. At switch-on, L1 and C3 also ring at 1 / (2π√(LC)) ≈ 730 Hz for a few milliseconds before settling — real converters use feedback and a soft start to tame that. A smaller inductor or a lighter load would let the current reach zero each cycle (discontinuous mode), where Vout no longer follows the duty cycle and creeps up towards Vin.`,
    'This is a teaching circuit, not a good power supply: it has no feedback (the output follows the input and the load), the 470 Ω pull-up wastes about 0.2 W, and the gate rises slowly through it. Real buck regulators (LM2596, MP1584 and friends) measure the output and adjust the duty cycle thousands of times a second, switch at hundreds of kHz with small inductors, and reach 85–95 % efficiency. Keep the loop of input capacitor, switch and diode short on a real board: that loop carries the sharp-edged currents.',
  ],
  probes: [{ name: 'sw', net: 'SW', at: 'D1.K' }, { name: 'vout', net: 'VOUT', at: 'J2.+' }],
  analysis: { tstop: '10m', points: 16000, currents: ['L1'] },
  expect: [
    { what: 'freq', probe: 'sw', value: BK.f, tol: 0.08, from: 0.7, why: '1.44 / ((Ra + 2Rb) · C)' },
    { what: 'duty', probe: 'sw', value: BK.d, abs: 0.04, from: 0.7, why: '(Ra + Rb) / (Ra + 2Rb)' },
    { what: 'avg', probe: 'vout', value: 7.75, tol: 0.04, from: 0.7, why: 'D · Vin less switch and diode losses' },
    { what: 'pp', probe: 'vout', value: 0.06, abs: 0.05, from: 0.9, why: 'switching ripple plus the last of the LC filter’s start-up ring' },
    { what: 'imin', probe: 'L1', value: 0.09, abs: 0.05, from: 0.7, why: 'inductor current never reaches zero (continuous conduction)' },
  ],
  schematic: { J1: [-14, 4, 1], U1: [4, 4, 0], R1: [11, -2, 1], R2: [11, 3, 1], C1: [11, 8, 1], C2: [8, 10, 1], R3: [-3, 5, 2], Q1: [-6, 10, 0], R4: [-10, -4, 1], Q2: [-6, -10, 3], D1: [-2, -8, 3], L1: [2, -10, 0], C3: [6, -8, 1], J2: [10, -8, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], U1: 'e20', R1: ['B+19', 'j21'], R2: ['h21', 'h26'], C1: ['g26', 'g28'], C2: ['j23', 'j25'], R3: ['a22', 'a27'], Q1: ['e26', 'e27', 'e28'], R4: ['T+29', 'b28'], Q2: ['d30', 'd32', 'd34'], D1: ['a32', 'T-33'], L1: ['h32', 'h38'], C3: ['i38', 'B-39'], J2: ['j38', 'B-41'] },
    rails: { 'T+': 'VIN', 'T-': 'GND', 'B+': 'VIN', 'B-': 'GND' },
  },
  stripboard: {
    size: [34, 13],
    parts: { J1: ['A1', 'L1'], U1: 'D8', R1: ['A13', 'E13'], R2: ['E15', 'F15'], C1: ['F17', 'H17'], C2: ['G19', 'H19'], R3: ['F3', 'K3'], Q1: ['L21', 'K21', 'J21'], R4: ['A22', 'J22'], Q2: ['J24', 'I24', 'H24'], D1: ['I26', 'L26'], L1: ['I29', 'M29'], C3: ['M31', 'L31'], J2: ['M33', 'L33'] },
    links: [['E6', 'I6'], ['F14', 'I14'], ['A25', 'H25']],
    cuts: ['I20'],
  },
  pcb: { size: [63.5, 40.64], parts: { J1: [3.81, 6.35, 0], U1: [21.59, 10.16, 0], R1: [33.02, 6.35, 0], R2: [33.02, 11.43, 0], C1: [35.56, 17.78, 0], C2: [27.94, 22.86, 0], R3: [6.35, 15.24, 0], Q1: [6.35, 22.86, 0], R4: [8.89, 30.48, 0], Q2: [48.26, 5.08, 0], D1: [46.99, 12.7, 0], L1: [44.45, 21.59, 0], C3: [53.34, 30.48, 0], J2: [59.69, 20.32, 0] } },
});
})(typeof self !== 'undefined' ? self : this);

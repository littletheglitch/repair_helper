// Circuit library group: sensors — light-dependent resistors and thermistors read by dividers, transistors,
// comparators and a bridge amplifier.
(function (root) {
'use strict';
const CL = typeof module !== 'undefined' && module.exports ? require('../circuit-library-core.js') : root.CircuitLibrary;
CL.group({ id: 'sensors', title: 'Sensors', order: 8, about: 'Light and temperature: an LDR or a thermistor turns a physical quantity into a resistance, and a divider turns that into a voltage.' });

// GL5528 LDR (datasheet: 10–20 kΩ at 10 lux, γ = 0.7, 1 MΩ dark) and an MF52 10 kΩ, B = 3950 K NTC thermistor
const ldr = (ref, lux, desc) => ({ ref, type: 'LDR', value: 'GL5528', r10: '15k', gamma: 0.7, rdark: '1meg', lux, mpn: 'GL5528', lcsc: 'C10081', desc });
const ntc = (ref, t, desc) => ({ ref, type: 'NTC', value: '10k', r25: '10k', beta: 3950, t, mpn: 'MF52A103J3950', lcsc: 'C5439712', desc });
const fmtR = r => (r >= 1e6 ? (r / 1e6).toFixed(2) + ' MΩ' : r >= 1e3 ? (r / 1e3).toFixed(r >= 1e4 ? 1 : 2) + ' kΩ' : r.toFixed(0) + ' Ω');
const atLux = (p, lux) => CL.ldrR(p, lux), atT = (p, t) => CL.ntcR(p, t);
/** Bisection for x in [a, b] with f(x) = 0. */
function solve(f, a, b) { for (let i = 0; i < 80; i++) { const m = (a + b) / 2; if ((f(a) < 0) === (f(m) < 0)) a = m; else b = m; } return (a + b) / 2; }
const halfB = { ref: 'U1', unit: 'B' };   // marker only: the unused half of each dual op-amp is a grounded follower

// ------------------------------------------------------------------ LDR night light (Darlington)
const NL = ldr('LDR1', 100, 'light-dependent resistor: about 3 kΩ in a lit room, 75 kΩ at 1 lux');
CL.add({
  id: 'ldr-night-light',
  group: 'sensors',
  title: 'LDR night light',
  summary: 'A GL5528 light-dependent resistor and a Darlington pair turn an LED on when the room gets dark.',
  tags: ['ldr', 'photoresistor', 'gl5528', 'light sensor', 'night light', 'darlington', '2n3904', 'led', 'transistor'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '5V supply', desc: 'USB 5 V', sim: { dc: 5 } },
    { ref: 'R1', type: 'R', value: '47k', mpn: 'CFR-25JB-52-47K', desc: 'upper half of the light divider' },
    NL,
    { ref: 'Q1', type: 'NPN', value: '2N3904', mpn: '2N3904BU' },
    { ref: 'Q2', type: 'NPN', value: '2N3904', mpn: '2N3904BU' },
    { ref: 'R2', type: 'R', value: '220', mpn: 'CFR-25JB-52-220R' },
    { ref: 'D1', type: 'LED', value: 'white', color: 'white' },
  ],
  nets: {
    VCC: ['J1.+', 'R1.1', 'R2.1'], SENSE: ['R1.2', 'LDR1.1', 'Q1.B'], DARL: ['Q1.E', 'Q2.B'], LED_A: ['R2.2', 'D1.A'], COLL: ['D1.K', 'Q1.C', 'Q2.C'],
    GND: ['J1.-', 'LDR1.2', 'Q2.E'],
  },
  netRoles: { VCC: 'supply' },
  explain: [
    `A light-dependent resistor (LDR) is a film of cadmium sulphide whose resistance falls as light frees more charge carriers in it. Over a wide range it follows a power law, R = R10 · (lux / 10)^−γ: for the GL5528, R10 ≈ 15 kΩ at 10 lux and γ ≈ 0.7, so about ${fmtR(atLux(NL, 100))} in a lit room (100 lux), ${fmtR(atLux(NL, 10))} at dusk (10 lux) and ${fmtR(atLux(NL, 1))} in near darkness (1 lux).`,
    `With R1 above it, the LDR makes a divider whose output rises as the light falls: ${(5 * atLux(NL, 100) / (47e3 + atLux(NL, 100))).toFixed(2)} V at 100 lux, ${(5 * atLux(NL, 1) / (47e3 + atLux(NL, 1))).toFixed(2)} V at 1 lux. Q1 and Q2 form a Darlington pair — Q1’s emitter current is Q2’s base current, so the gains multiply (β² ≈ 40 000) — which turns on once the divider reaches two base–emitter drops, about 1.3 V. That happens when the LDR reaches 47 kΩ × 1.3 / 3.7 ≈ 16.5 kΩ, around 9 lux: dusk.`,
    'In the dark the divider (a 3.1 V source behind 47 kΩ ∥ 75 kΩ ≈ 29 kΩ) supplies about 60 µA of base current — far more than the pair needs, since 6 mA / β² is a fraction of a microamp — so it saturates and the LED gets (5 − 3.0 − 0.75) / 220 ≈ 6 mA (a white LED drops about 3 V; a Darlington cannot saturate below about 0.7 V). The simulation starts at 100 lux and turns the light off at 1 ms.',
    'Change R1 to move the switching point (a 100 kΩ trimmer in its place makes it adjustable). Near the threshold the LED fades in gradually rather than snapping on, and an LED that can light its own LDR will flicker; the light-level comparator with hysteresis, or the thermostat circuit, shows how to make a clean switch. LDRs are slow (tens of milliseconds) and contain cadmium, so they are restricted in some markets; a phototransistor is the modern replacement.',
  ],
  probes: [{ name: 'sense', net: 'SENSE' }, { name: 'collector', net: 'COLL' }],
  analysis: { tstop: '2m', points: 400, currents: ['R2'], events: [{ t: 1e-3, part: 'LDR1', state: { r: atLux(NL, 1) } }] },
  expect: [
    { what: 'dc', probe: 'sense', value: 5 * atLux(NL, 100) / (47e3 + atLux(NL, 100)), tol: 0.03, why: 'lit room: 5 V · R_LDR / (R1 + R_LDR), below the Darlington’s 1.3 V' },
    { what: 'imin', probe: 'R2', value: 0, abs: 1e-4, why: 'LED off at 100 lux' },
    { what: 'imax', probe: 'R2', value: 0.0058, tol: 0.15, from: 0, why: 'dark: (5 − V_LED − V_CE(sat)) / 220 Ω' },
  ],
  schematic: { J1: [0, 0, 1], R1: [5, -1, 1], LDR1: [5, 5, 1], Q1: [9, 3, 0], Q2: [12, 6, 0], R2: [12, -5, 1], D1: [12, -1, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], R1: ['T+11', 'a15'], LDR1: ['h13', 'B-13'], Q1: ['e16', 'e15', 'e14'], Q2: ['e19', 'e18', 'e17'], R2: ['T+23', 'b21'], D1: ['a17', 'a21'] },
    rails: { 'T+': 'VCC', 'T-': 'GND' },
  },
  stripboard: { size: [14, 6], parts: { J1: ['A1', 'F1'], R1: ['A4', 'C4'], LDR1: ['C6', 'F6'], Q1: ['D8', 'C8', 'E8'], Q2: ['F10', 'D10', 'E10'], R2: ['A12', 'B12'], D1: ['E13', 'B13'] } },
  pcb: { size: [43.18, 25.4], parts: { J1: [3.81, 8.89, 0], R1: [8.89, 3.81, 0], LDR1: [10.16, 12.7, 0], Q1: [16.51, 12.7, 0], Q2: [25.4, 12.7, 0], R2: [24.13, 3.81, 0], D1: [36.83, 8.89, 270] } },
});

// ------------------------------------------------------------------ thermistor divider (thermometer front end)
const TD = ntc('TH1', 25, 'NTC thermistor, 10 kΩ at 25 °C, B = 3950 K');
const tdV = t => 5 * atT(TD, t) / (10e3 + atT(TD, t));
CL.add({
  id: 'ntc-thermometer',
  group: 'sensors',
  title: 'Thermistor thermometer (NTC divider)',
  summary: 'A 10 kΩ NTC thermistor under a 10 kΩ resistor gives 2.5 V at 25 °C, 3.8 V at 0 °C and 1.3 V at 50 °C — ready for an ADC.',
  tags: ['thermistor', 'ntc', 'temperature sensor', 'beta', 'steinhart-hart', 'voltage divider', 'adc', 'arduino'],
  level: 1,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '5V supply', desc: 'the microcontroller’s 5 V (or its ADC reference)', sim: { dc: 5 } },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'MFR-25FBF52-10K', desc: '1 % metal film: its accuracy is the reading’s' },
    TD,
    { ref: 'C1', type: 'C', value: '100n', mpn: 'FG18X7R1H104KNT06', desc: 'filters noise and feeds the ADC’s sampling capacitor' },
    { ref: 'J2', type: 'CONN', pins: ['OUT', 'GND'], value: 'To ADC', desc: 'an analogue input (simulated as 10 MΩ)', sim: { r: '10meg' } },
  ],
  nets: { VCC: ['J1.+', 'R1.1'], OUT: ['R1.2', 'TH1.1', 'C1.1', 'J2.OUT'], GND: ['J1.-', 'TH1.2', 'C1.2', 'J2.GND'] },
  explain: [
    `An NTC (negative temperature coefficient) thermistor is a ceramic resistor whose resistance falls steeply as it warms, about 4 % per °C near room temperature. The datasheet gives its resistance at 25 °C (R25 = 10 kΩ) and a constant B (3950 K), and the beta model R(T) = R25 · e^(B · (1/T − 1/298.15 K)), with T in kelvin, fits it to within a degree or so over 0–100 °C: ${fmtR(atT(TD, 0))} at 0 °C, ${fmtR(atT(TD, 50))} at 50 °C, ${fmtR(atT(TD, 100))} at 100 °C.`,
    `Under a fixed 10 kΩ it forms a divider: Vout = 5 V · R(T) / (10 kΩ + R(T)) = 2.50 V at 25 °C, ${tdV(0).toFixed(2)} V at 0 °C and ${tdV(50).toFixed(2)} V at 50 °C. Choosing the fixed resistor equal to the thermistor at the middle of the range you care about puts the steepest, most linear part of the curve there. The simulation starts at 25 °C, then steps the thermistor to 0 °C and to 50 °C (a real one takes seconds to follow; here each step takes 10 ms, so C1’s smoothing shows).`,
    'To get the temperature back, a microcontroller reverses both steps: R = 10 kΩ · V / (5 V − V), then T = 1 / (1/298.15 + ln(R / R25) / B) − 273.15. Because the ADC measures relative to its own supply, use the same 5 V for the divider and the reference and the supply voltage cancels out. For better than ±0.5 °C, use the three-term Steinhart–Hart equation with the maker’s coefficients.',
    'Mind self-heating: the thermistor dissipates V²/R, 0.6 mW at 25 °C, and a small bead warms by roughly 0.5 °C per milliwatt in still air. Higher resistances, or powering the divider only while reading, keep that error down.',
  ],
  probes: [{ name: 'out', net: 'OUT' }],
  analysis: { tstop: '30m', points: 600, events: [{ t: 10e-3, part: 'TH1', state: { r: atT(TD, 0) } }, { t: 20e-3, part: 'TH1', state: { r: atT(TD, 50) } }] },
  expect: [
    { what: 'dc', probe: 'out', value: 2.5, tol: 0.01, why: '25 °C: R(T) = 10 kΩ, half the supply' },
    { what: 'max', probe: 'out', value: tdV(0), tol: 0.01, from: 0, why: '0 °C: R = 32.6 kΩ' },
    { what: 'final', probe: 'out', value: tdV(50), tol: 0.01, why: '50 °C: R = 3.6 kΩ' },
  ],
  schematic: { J1: [0, 0, 1], R1: [4, -2, 0], TH1: [8, 1, 1], C1: [12, 1, 1], J2: [16, 1, 1] },
  breadboard: { parts: { J1: ['T+3', 'T-3'], R1: ['T+10', 'c15'], TH1: ['b15', 'T-16'], C1: ['d15', 'd17'], J2: ['a15', 'T-21'] }, rails: { 'T+': 'VCC', 'T-': 'GND' } },
  stripboard: { size: [12, 5], parts: { J1: ['A1', 'E1'], R1: ['A4', 'C4'], TH1: ['C6', 'E6'], C1: ['C8', 'E8'], J2: ['C11', 'E11'] } },
  pcb: { size: [33.02, 20.32], title: 'NTC thermometer', parts: { J1: [3.81, 6.35, 0], R1: [8.89, 3.81, 0], TH1: [22.86, 8.89, 0], C1: [22.86, 13.97, 0], J2: [29.21, 6.35, 0] } },
});

// ------------------------------------------------------------------ thermostat: comparator with hysteresis
const TS = { r1: 10e3, rf: 120e3, pos: 0.535, voh: 10.5, v: 12 };
const TSP = ntc('TH1', 25, 'NTC thermistor on the thing being cooled');
const tsVs = t => TS.v * TS.r1 / (TS.r1 + atT(TSP, t)), tsRth = t => TS.r1 * atT(TSP, t) / (TS.r1 + atT(TSP, t));
TS.vref = TS.v * TS.pos;
TS.ton = solve(t => tsVs(t) * TS.rf / (tsRth(t) + TS.rf) - TS.vref, 0, 60);
TS.toff = solve(t => (tsVs(t) * TS.rf + TS.voh * tsRth(t)) / (tsRth(t) + TS.rf) - TS.vref, 0, 60);
CL.add({
  id: 'thermostat-hysteresis',
  group: 'sensors',
  title: 'Thermostat with hysteresis (fan control)',
  summary: `An LM358 comparator with positive feedback turns a 12 V fan on at ${TS.ton.toFixed(0)} °C and off again only below ${TS.toff.toFixed(0)} °C, through an IRLZ44N.`,
  tags: ['thermostat', 'hysteresis', 'schmitt trigger', 'comparator', 'lm358', 'thermistor', 'ntc', 'fan', 'mosfet', 'irlz44n'],
  level: 3,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '12V in', desc: 'a 12 V supply', sim: { dc: TS.v } },
    TSP,
    { ref: 'R1', type: 'R', value: '10k', mpn: 'MFR-25FBF52-10K' },
    { ref: 'RV1', type: 'POT', value: '10k', pos: +(1 - TS.pos).toFixed(3), mpn: '3296W-1-103LF', desc: 'set point: 53.5 % up from the ground end (6.4 V)' },
    { ref: 'R2', type: 'R', value: '120k', mpn: 'CFR-25JB-52-120K', desc: 'positive feedback: sets the hysteresis' },
    { ref: 'U1', type: 'OPAMP2', value: 'LM358', mpn: 'LM358N', lcsc: 'C434570' },
    { ref: 'C1', type: 'C', value: '100n', mpn: 'FG18X7R1H104KNT06' },
    { ref: 'R3', type: 'R', value: '100', mpn: 'CFR-25JB-52-100R', desc: 'gate resistor' },
    { ref: 'R4', type: 'R', value: '100k', mpn: 'CFR-25JB-52-100K', desc: 'holds the gate low while the op-amp powers up' },
    { ref: 'Q1', type: 'NMOS', value: 'IRLZ44N', mpn: 'IRLZ44NPBF' },
    { ref: 'D1', type: 'D', value: '1N4007', mpn: '1N4007', lcsc: 'C2985028', desc: 'flyback diode across the fan motor' },
    { ref: 'J2', type: 'CONN', pins: ['+', '-'], value: '12V fan', desc: 'a 12 V, 0.2 A fan (simulated as 60 Ω)', sim: { r: '60' } },
  ],
  nets: {
    VCC: ['J1.+', 'TH1.1', 'RV1.1', 'U1.V+', 'C1.1', 'D1.K', 'J2.+'], SENSE: ['TH1.2', 'R1.1', 'R2.1', 'U1.INA+'], REF: ['RV1.W', 'U1.INA-'],
    OUT: ['U1.OUTA', 'R2.2', 'R3.1'], GATE: ['R3.2', 'Q1.G', 'R4.1'], DRAIN: ['Q1.D', 'D1.A', 'J2.-'], UB: ['U1.INB-', 'U1.OUTB'],
    GND: ['J1.-', 'R1.2', 'RV1.3', 'U1.V-', 'U1.INB+', 'C1.2', 'R4.2', 'Q1.S'],
  },
  netRoles: { VCC: 'supply' },
  explain: [
    'The thermistor sits at the top of a divider, so the SENSE voltage rises as it warms (its resistance falls). The LM358 compares it with a set point from RV1: above the set point its output goes high (about 10.5 V on a 12 V supply), turning on the logic-level MOSFET Q1 and the fan.',
    `A plain comparator would chatter: near the set point, noise and the fan’s own effect on the temperature would flip it on and off many times a second. R2 adds positive feedback. When the output goes high it pulls SENSE up through R2 a little (the divider’s source resistance is only about 4.5 kΩ against R2’s 120 kΩ, so about 0.4 V), which pushes the comparator further into the state it just chose. To switch back, the temperature must now fall far enough to overcome that extra push: with these values the fan comes on at ${TS.ton.toFixed(1)} °C but goes off only at ${TS.toff.toFixed(1)} °C. That gap is hysteresis — the same idea as a Schmitt trigger, or the dead band of a household thermostat.`,
    `The simulation steps the temperature 25 → 28.5 → 32 → 28.5 °C. At 28.5 °C on the way up the fan stays off; at 32 °C it turns on; back at 28.5 °C on the way down it stays on — the same temperature, two different outputs, depending on history. Make R2 smaller for more hysteresis, larger for less; RV1 moves the whole window up and down.`,
    'The LM358 is used here because its output swings down to 0 V on a single supply (the TL072 cannot), and its inputs work down to ground. Q1 is an IRLZ44N, fully on with 5 V or more on its gate; R3 tames the gate-charge current spike and R4 holds the fan off while the op-amp is powering up. D1 catches the fan motor’s inductive kick when Q1 turns off. The unused second op-amp is a follower with its input grounded.',
  ],
  probes: [{ name: 'sense', net: 'SENSE' }, { name: 'ref', net: 'REF' }, { name: 'out', net: 'OUT' }],
  analysis: {
    tstop: '4m', points: 800, currents: ['J2'],
    events: [{ t: 1e-3, part: 'TH1', state: { r: atT(TSP, 28.5) } }, { t: 2e-3, part: 'TH1', state: { r: atT(TSP, 32) } }, { t: 3e-3, part: 'TH1', state: { r: atT(TSP, 28.5) } }],
  },
  expect: [
    { what: 'dc', probe: 'out', value: 0, abs: 0.1, why: '25 °C: fan off' },
    { what: 'min', probe: 'out', value: 0, abs: 0.1, from: 0.26, why: '28.5 °C on the way up: still off' },
    { what: 'final', probe: 'out', value: TS.voh, tol: 0.03, why: '28.5 °C on the way down: still on (hysteresis)' },
    { what: 'imax', probe: 'J2', value: 0.2, tol: 0.03, from: 0, why: 'fan current when on: 12 V / 60 Ω' },
  ],
  schematic: { J1: [-8, 0, 1], C1: [-5, 0, 1], TH1: [-1, -2, 1], R1: [-1, 4, 1], RV1: [4, -3, 1], R2: [9, 6, 0], U1A: [9, 0, 0], R3: [14, 0, 0], R4: [17, 4, 1], Q1: [19, 0, 0], J2: [19, -6, 1], D1: [24, -6, 3], U1B: [9, 12, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], RV1: ['c12', 'c13', 'c14'], C1: ['T+16', 'T-16'], U1: 'e20', TH1: ['T+23', 'a22'], R1: ['b22', 'T-19'], R2: ['c22', 'c20'], R3: ['d20', 'd26'], R4: ['a26', 'T-25'], Q1: ['b26', 'b28', 'b30'], D1: ['T+31', 'a28'], J2: ['T+34', 'c28'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VCC', 'B-': 'GND' },
  },
  stripboard: {
    size: [22, 10],
    parts: { J1: ['A1', 'J1'], RV1: ['A3', 'B3', 'C3'], R3: ['D7', 'H7'], TH1: ['A8', 'F8'], R1: ['F9', 'J9'], R2: ['F10', 'D10'], U1: 'D11', C1: ['D16', 'G16'], R4: ['H17', 'J17'], Q1: ['H19', 'I19', 'J19'], D1: ['A21', 'I21'], J2: ['A22', 'I22'] },
    links: [['C4', 'J4'], ['B6', 'E6'], ['G12', 'J12'], ['D15', 'A15'], ['E15', 'F15']],
  },
  pcb: { size: [60.96, 43.18], parts: { J1: [3.81, 6.35, 0], C1: [8.89, 3.81, 0], TH1: [8.89, 12.7, 0], R1: [8.89, 17.78, 0], RV1: [8.89, 26.67, 0], R2: [15.24, 33.02, 0], U1: [25.4, 11.43, 0], R3: [33.02, 22.86, 0], R4: [27.94, 30.48, 0], Q1: [45.72, 30.48, 0], D1: [40.64, 3.81, 0], J2: [57.15, 8.89, 0] } },
});

// ------------------------------------------------------------------ Wheatstone bridge + difference amplifier
const WB = { v: 9, rb: 10e3, rin: 100e3, rf: 1e6, t: 30 };
const WBT = ntc('TH1', 25, 'NTC thermistor, one arm of the bridge');
function bridgeOut(t) {
  const rn = atT(WBT, t), va = WB.v / 2, ra = WB.rb / 2, vb = WB.v * WB.rb / (WB.rb + rn), rbt = WB.rb * rn / (WB.rb + rn);
  return vb * (WB.rf / (WB.rin + rbt + WB.rf)) * (1 + WB.rf / (WB.rin + ra)) - va * WB.rf / (WB.rin + ra);
}
CL.add({
  id: 'wheatstone-bridge',
  group: 'sensors',
  title: 'Wheatstone bridge with a difference amplifier',
  summary: `A thermistor bridge balanced at 25 °C and a TL072 difference amplifier with gain 10: 0 V out at 25 °C, ${bridgeOut(WB.t).toFixed(2)} V at 30 °C.`,
  tags: ['wheatstone bridge', 'bridge', 'difference amplifier', 'differential', 'op-amp', 'tl072', 'thermistor', 'ntc', 'strain gauge', 'instrumentation'],
  level: 3,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '0', '-'], value: '±9V supply', desc: 'two 9 V batteries, the middle as 0 V, or a dual bench supply', sim: { dual: 9 } },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'MFR-25FBF52-10K' },
    { ref: 'R2', type: 'R', value: '10k', mpn: 'MFR-25FBF52-10K' },
    WBT,
    { ref: 'R3', type: 'R', value: '10k', mpn: 'MFR-25FBF52-10K' },
    { ref: 'R4', type: 'R', value: '100k', mpn: 'MFR-25FBF52-100K' },
    { ref: 'R5', type: 'R', value: '1M', mpn: 'MFR-25FBF52-1M' },
    { ref: 'R6', type: 'R', value: '100k', mpn: 'MFR-25FBF52-100K' },
    { ref: 'R7', type: 'R', value: '1M', mpn: 'MFR-25FBF52-1M' },
    { ref: 'U1', type: 'OPAMP2', value: 'TL072', mpn: 'TL072CP', lcsc: 'C7236' },
    { ref: 'C1', type: 'C', value: '100n', mpn: 'FG18X7R1H104KNT06' },
    { ref: 'C2', type: 'C', value: '100n', mpn: 'FG18X7R1H104KNT06' },
    { ref: 'J2', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a meter or an ADC (simulated as 100 kΩ)', sim: { r: '100k' } },
  ],
  nets: {
    VCC: ['J1.+', 'R1.1', 'TH1.1', 'U1.V+', 'C1.1'], VEE: ['J1.-', 'U1.V-', 'C2.2'], BRA: ['R1.2', 'R2.1', 'R4.1'], BRB: ['TH1.2', 'R3.1', 'R6.1'],
    INV: ['R4.2', 'R5.1', 'U1.INA-'], NINV: ['R6.2', 'R7.1', 'U1.INA+'], OUT: ['R5.2', 'U1.OUTA', 'J2.OUT'], UB: ['U1.INB-', 'U1.OUTB'],
    GND: ['J1.0', 'R2.2', 'R3.2', 'R7.2', 'U1.INB+', 'C1.2', 'C2.1', 'J2.GND'],
  },
  netRoles: { VCC: 'supply', VEE: 'negative' },
  explain: [
    'A sensor that changes its resistance by a small fraction gives a small change on top of a big voltage if you just put it in a divider. The Wheatstone bridge subtracts the big part away: two dividers side by side across the same supply, one fixed (R1, R2: exactly 4.5 V) and one with the sensor in it (TH1 over R3). When the thermistor equals R3 — at 25 °C — both midpoints sit at 4.5 V and the bridge is balanced: zero difference, whatever the supply does.',
    `Warm the thermistor and its resistance falls, so its midpoint rises: at 30 °C it is 8.0 kΩ, and the midpoint moves to 9 V × 10 / 18.0 = ${(WB.v * WB.rb / (WB.rb + atT(WBT, 30))).toFixed(3)} V, about 0.49 V above the reference side. The op-amp is wired as a difference amplifier: with R5/R4 = R7/R6 = 10 it amplifies the difference between its two inputs by 10 and rejects what they have in common (the 4.5 V). Allowing for the bridge’s own 5 kΩ source resistance in series with R4 and R6, the output is ${bridgeOut(30).toFixed(2)} V. The simulation starts balanced at 25 °C and warms the thermistor to 30 °C at 1 ms.`,
    'The two resistor ratios must match closely: any mismatch lets some of the 4.5 V common-mode voltage through as an error. That is why the input resistors are high (100 kΩ) next to the bridge’s 5 kΩ, so the bridge is hardly loaded, and why precision designs use an instrumentation amplifier (three op-amps, or a single INA-series chip) whose input resistance is gigaohms and whose gain is set by one resistor.',
    'The same circuit reads a strain gauge: a 350 Ω gauge changes by only about 0.2 % at full strain, a few millivolts out of the bridge, which then needs a gain of hundreds — and the bridge’s rejection of the supply and of temperature (with a dummy gauge in the opposite arm) matters even more. The unused half of the TL072 is a grounded follower.',
  ],
  probes: [{ name: 'bra', net: 'BRA' }, { name: 'brb', net: 'BRB' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '2m', points: 400, events: [{ t: 1e-3, part: 'TH1', state: { r: atT(WBT, WB.t) } }] },
  expect: [
    { what: 'dc', probe: 'out', value: 0, abs: 0.02, why: '25 °C: the bridge is balanced' },
    { what: 'final', probe: 'out', value: bridgeOut(WB.t), tol: 0.02, why: '30 °C: 10 × the bridge difference (less the bridge source resistance)' },
    { what: 'final', probe: 'brb', value: WB.v * WB.rb / (WB.rb + atT(WBT, WB.t)), tol: 0.01, why: 'the sensor side of the bridge at 30 °C' },
  ],
  schematic: { J1P: [-10, -4, 1], J1N: [-10, 4, 1], C1: [-6, -4, 1], C2: [-6, 4, 1], R1: [-2, -4, 1], R2: [-2, 2, 1], TH1: [2, -4, 1], R3: [2, 2, 1], R4: [6, -2, 0], R5: [12, -5, 0], R6: [6, 1, 0], R7: [9, 4, 1], U1A: [12, 0, 0], J2: [16, 3, 1], U1B: [12, 10, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3', 'B+3'], C1: ['T+5', 'T-5'], C2: ['B-5', 'B+5'], R1: ['T+7', 'a10'], R2: ['b10', 'T-13'], TH1: ['T+15', 'a15'], R3: ['b15', 'T-17'], R4: ['c10', 'c21'], R6: ['d15', 'd22'], U1: 'e20', R5: ['a21', 'a20'], R7: ['b22', 'T-24'], J2: ['b20', 'T-19'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VEE', 'B-': 'GND' },
  },
  stripboard: {
    size: [20, 10],
    parts: { J1: ['A1', 'I1', 'J1'], C2: ['I4', 'J4'], R1: ['A6', 'C6'], J2: ['E6', 'I6'], R2: ['C7', 'I7'], TH1: ['A9', 'D9'], R7: ['G9', 'I9'], R3: ['D10', 'I10'], R5: ['F11', 'E11'], R4: ['C12', 'F12'], R6: ['D13', 'G13'], U1: 'E14', C1: ['E20', 'I20'] },
    links: [['A18', 'E18'], ['H12', 'J12'], ['H18', 'I18'], ['F19', 'G19']],
  },
  pcb: { size: [60.96, 40.64], parts: { J1: [3.81, 15.24, 0], C1: [8.89, 7.62, 270], C2: [8.89, 22.86, 270], R1: [15.24, 3.81, 270], R2: [15.24, 17.78, 270], TH1: [21.59, 3.81, 270], R3: [21.59, 17.78, 270], R4: [26.67, 10.16, 0], R6: [26.67, 24.13, 0], U1: [40.64, 12.7, 0], R5: [40.64, 5.08, 0], R7: [40.64, 30.48, 0], J2: [57.15, 13.97, 0] } },
});

// ------------------------------------------------------------------ light-level comparator
const LC = ldr('LDR1', 100, 'light-dependent resistor');
const lcV = lux => 5 * atLux(LC, lux) / (47e3 + atLux(LC, lux));
CL.add({
  id: 'light-comparator',
  group: 'sensors',
  title: 'Light-level comparator (dark detector)',
  summary: 'An LM358 compares an LDR divider with a trimmer set point and lights an LED below about 10 lux — a sharp switch where the transistor version fades.',
  tags: ['ldr', 'photoresistor', 'gl5528', 'comparator', 'lm358', 'light sensor', 'dark detector', 'set point', 'led'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '5V supply', desc: 'USB 5 V', sim: { dc: 5 } },
    { ref: 'R1', type: 'R', value: '47k', mpn: 'CFR-25JB-52-47K' },
    LC,
    { ref: 'RV1', type: 'POT', value: '10k', pos: 0.758, mpn: '3296W-1-103LF', desc: 'set point: 24 % up from the ground end (1.21 V, the divider at 10 lux)' },
    { ref: 'U1', type: 'OPAMP2', value: 'LM358', mpn: 'LM358N', lcsc: 'C434570' },
    { ref: 'C1', type: 'C', value: '100n', mpn: 'FG18X7R1H104KNT06' },
    { ref: 'R2', type: 'R', value: '150', mpn: 'CFR-25JB-52-150R' },
    { ref: 'D1', type: 'LED', value: 'green', color: 'green' },
  ],
  nets: {
    VCC: ['J1.+', 'R1.1', 'RV1.1', 'U1.V+', 'C1.1'], SENSE: ['R1.2', 'LDR1.1', 'U1.INA+'], REF: ['RV1.W', 'U1.INA-'], OUT: ['U1.OUTA', 'R2.1'], LED_A: ['R2.2', 'D1.A'],
    UB: ['U1.INB-', 'U1.OUTB'], GND: ['J1.-', 'LDR1.2', 'RV1.3', 'U1.V-', 'U1.INB+', 'C1.2', 'D1.K'],
  },
  netRoles: { VCC: 'supply' },
  explain: [
    `R1 and the LDR make a divider whose output rises as the light falls: ${lcV(100).toFixed(2)} V at 100 lux, ${lcV(10).toFixed(2)} V at 10 lux, ${lcV(3).toFixed(2)} V at 3 lux. RV1 sets a reference on the op-amp’s − input; with its wiper 24 % of the way up from the grounded end it is 1.21 V, the divider’s voltage at 10 lux. The LM358 has no feedback here, so its huge open-loop gain makes it a comparator: the output goes to one rail or the other depending on which input is higher.`,
    'Darker than the set point, SENSE is above REF and the output goes high (about 3.5 V on 5 V — an LM358 cannot reach its positive rail), lighting the LED through R2: (3.5 − 2.1) / 150 Ω ≈ 9 mA. Lighter, the output sits near 0 V and the LED is off. The simulation starts at 100 lux, goes dark (3 lux) at 1 ms and back up to 20 lux at 2 ms — still brighter than the set point, so the LED goes off again.',
    'Compared with the transistor night light this switches crisply and its threshold is set by a knob, not by the transistor’s V_BE (which drifts with temperature). The 47 kΩ keeps the divider inside the LM358’s input range (0 V to about 3.5 V on a 5 V supply). Without hysteresis it will still chatter if the light hovers right at the set point, or if the LED shines on the LDR; a resistor from the output to the + input fixes that, exactly as in the thermostat circuit. A dedicated comparator (LM393) switches faster and has an open-collector output for driving other logic.',
  ],
  probes: [{ name: 'sense', net: 'SENSE' }, { name: 'ref', net: 'REF' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '3m', points: 600, currents: ['R2'], events: [{ t: 1e-3, part: 'LDR1', state: { r: atLux(LC, 3) } }, { t: 2e-3, part: 'LDR1', state: { r: atLux(LC, 20) } }] },
  expect: [
    { what: 'dc', probe: 'sense', value: lcV(100), tol: 0.02, why: '100 lux: well below the set point' },
    { what: 'dc', probe: 'ref', value: 5 * 0.242, tol: 0.01, why: 'the set point, 24 % of 5 V' },
    { what: 'imax', probe: 'R2', value: 0.009, tol: 0.15, from: 0, why: 'dark: (3.5 − 2.1) V / 150 Ω' },
    { what: 'final', probe: 'out', value: 0, abs: 0.1, why: '20 lux: brighter than the set point, LED off' },
  ],
  schematic: { J1: [-7, 0, 1], C1: [-2, 0, 1], R1: [2, -1, 1], LDR1: [2, 5, 1], RV1: [6, -3, 1], U1A: [11, 0, 0], R2: [16, 3, 1], D1: [16, 7, 1], U1B: [11, 10, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], C1: ['T+5', 'T-5'], RV1: ['c10', 'c11', 'c12'], R1: ['T+17', 'a22'], LDR1: ['b22', 'T-24'], U1: 'e20', R2: ['d20', 'd26'], D1: ['T-27', 'c26'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VCC', 'B-': 'GND' },
  },
  stripboard: {
    size: [17, 10],
    parts: { J1: ['A1', 'J1'], RV1: ['A3', 'B3', 'C3'], R2: ['D7', 'H7'], R1: ['A8', 'F8'], LDR1: ['F5', 'J5'], D1: ['J10', 'H10'], U1: 'D11', C1: ['D16', 'G16'] },
    links: [['C4', 'J4'], ['B6', 'E6'], ['G12', 'J12'], ['D15', 'A15'], ['E15', 'F15']],
  },
  pcb: { size: [45.72, 30.48], parts: { J1: [3.81, 6.35, 0], C1: [8.89, 3.81, 0], R1: [8.89, 12.7, 0], LDR1: [8.89, 20.32, 0], RV1: [16.51, 22.86, 0], U1: [22.86, 6.35, 0], R2: [34.29, 6.35, 270], D1: [40.64, 21.59, 0] } },
});
})(typeof self !== 'undefined' ? self : this);

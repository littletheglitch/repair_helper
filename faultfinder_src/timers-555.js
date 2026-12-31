// Circuit library group: the 555 timer.
(function (root) {
'use strict';
const CL = typeof module !== 'undefined' && module.exports ? require('../circuit-library-core.js') : root.CircuitLibrary;
CL.group({ id: 'timers-555', title: '555 timers', order: 5, about: 'The NE555: two comparators, a flip-flop and a discharge transistor that make oscillators, one-shots and PWM.' });

const RA = 10e3, RB = 47e3, CT = 10e-6;
CL.add({
  id: '555-astable-led',
  group: 'timers-555',
  title: '555 astable LED flasher',
  summary: 'An NE555 flashes an LED at 1.44 / ((Ra + 2Rb) · C) ≈ 1.4 Hz from a 9 V battery.',
  tags: ['555', 'ne555', 'astable', 'oscillator', 'flasher', 'led', 'timer'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9V battery', sim: { dc: 9 } },
    { ref: 'U1', type: 'NE555', value: 'NE555', mpn: 'NE555P' },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'Ra' },
    { ref: 'R2', type: 'R', value: '47k', mpn: 'CFR-25JB-52-47K', desc: 'Rb' },
    { ref: 'C1', type: 'CP', value: '10µ', ic: '0', mpn: 'Electrolytic 10 µF 25 V', desc: 'timing capacitor' },
    { ref: 'C2', type: 'C', value: '10n', mpn: 'Ceramic 10 nF', desc: 'control-voltage decoupling' },
    { ref: 'C3', type: 'C', value: '100n', mpn: 'FG18X7R1H104KNT06', desc: 'supply decoupling' },
    { ref: 'R3', type: 'R', value: '470', mpn: 'CFR-25JB-52-470R' },
    { ref: 'D1', type: 'LED', value: 'red' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.VCC', 'U1.RESET', 'R1.1', 'C3.1'], DIS: ['R1.2', 'R2.1', 'U1.DIS'], THR: ['R2.2', 'U1.THR', 'U1.TRIG', 'C1.+'], CTRL: ['U1.CTRL', 'C2.1'],
    OUT: ['U1.OUT', 'R3.1'], LED_A: ['R3.2', 'D1.A'], GND: ['J1.-', 'U1.GND', 'C1.-', 'C2.2', 'C3.2', 'D1.K'],
  },
  explain: [
    'Inside the 555 a chain of three 5 kΩ resistors sets two thresholds, ⅓ and ⅔ of the supply. One comparator sets a flip-flop when the trigger pin falls below ⅓ Vcc; the other resets it when the threshold pin rises above ⅔ Vcc. The flip-flop drives the output and, when the output is low, turns on the discharge transistor on pin 7.',
    'Here trigger and threshold are both on the timing capacitor C1. With the output high, C1 charges through Ra + Rb from ⅓ to ⅔ Vcc, taking t_high = ln 2 · (Ra + Rb) · C = 0.693 × 57 kΩ × 10 µF ≈ 0.40 s. Then the discharge pin shorts the Ra–Rb junction to ground and C1 discharges through Rb alone: t_low = 0.693 · Rb · C ≈ 0.33 s. The frequency is 1 / (t_high + t_low) = 1.44 / ((Ra + 2Rb) · C) ≈ 1.38 Hz, with a duty cycle of (Ra + Rb) / (Ra + 2Rb) ≈ 55 %.',
    'The thresholds are fractions of the supply, so the frequency does not change as the battery runs down. The bipolar NE555’s output high is about 1.7 V below Vcc; the LED current is (9 − 1.7 − 1.9) / 470 ≈ 11 mA. C2 keeps noise off the control pin and C3 decouples the supply, which the 555 disturbs with a current spike at every edge.',
  ],
  probes: [{ name: 'cap', net: 'THR' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '6', points: 3000, currents: ['R3'] },
  expect: [
    { what: 'freq', probe: 'out', value: 1.44 / ((RA + 2 * RB) * CT), tol: 0.04, from: 0.3, why: '1.44 / ((Ra + 2Rb) · C)' },
    { what: 'duty', probe: 'out', value: (RA + RB) / (RA + 2 * RB), abs: 0.03, from: 0.3, why: '(Ra + Rb) / (Ra + 2Rb)' },
    { what: 'max', probe: 'cap', value: 6, tol: 0.02, from: 0.3, why: 'C1 charges to ⅔ Vcc' },
    { what: 'min', probe: 'cap', value: 3, tol: 0.03, from: 0.3, why: 'and discharges to ⅓ Vcc' },
  ],
  schematic: { J1: [-9, -4, 1], C3: [-4, -4, 1], U1: [4, 0, 0], R1: [11, -6, 1], R2: [11, -1, 1], C1: [11, 4, 1], C2: [9, 6, 1], R3: [-2, 1, 2], D1: [-4, 4, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], C3: ['T+9', 'T-9'], U1: 'e20', R1: ['B+19', 'j21'], R2: ['h21', 'h26'], C1: ['g26', 'g27'], C2: ['i23', 'B-24'], R3: ['b22', 'b16'], D1: ['c15', 'c16'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VCC', 'B-': 'GND' },
  },
  stripboard: {
    size: [20, 12],
    parts: { J1: ['A1', 'L1'], C3: ['A5', 'D5'], U1: 'D8', R1: ['A13', 'E13'], R2: ['E15', 'F15'], C1: ['F17', 'H17'], C2: ['G19', 'H19'], R3: ['F3', 'J3'], D1: ['L4', 'J4'] },
    links: [['E6', 'I6'], ['F14', 'I14']],
  },
  pcb: { size: [43.18, 33.02], parts: { J1: [3.81, 3.81, 0], C3: [8.89, 3.81, 0], U1: [16.51, 10.16, 0], R1: [27.94, 6.35, 0], R2: [27.94, 11.43, 0], C1: [30.48, 19.05, 0], C2: [16.51, 24.13, 0], R3: [3.81, 17.78, 270], D1: [7.62, 26.67, 0] } },
});

// Shared parts: the supply decoupling and control-pin capacitors every 555 here has.
const dec = ref => ({ ref, type: 'C', value: '100n', mpn: 'FG18X7R1H104KNT06', desc: 'supply decoupling' });
const ctl = ref => ({ ref, type: 'C', value: '10n', mpn: 'Ceramic 10 nF', desc: 'control-voltage decoupling' });

// ------------------------------------------------------------------ one-shot
CL.add({
  id: '555-monostable',
  group: 'timers-555',
  title: '555 monostable: push-button timer',
  summary: 'Press the button and the LED stays on for 1.1 · R · C = 1.1 s, however long or short the press.',
  tags: ['555', 'ne555', 'monostable', 'one-shot', 'timer', 'push button', 'led'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9V battery', sim: { dc: 9 } },
    { ref: 'U1', type: 'NE555', value: 'NE555', mpn: 'NE555P' },
    { ref: 'R1', type: 'R', value: '100k', mpn: 'CFR-25JB-52-100K', desc: 'timing resistor' },
    { ref: 'C1', type: 'CP', value: '10µ', ic: '0', mpn: 'Electrolytic 10 µF 25 V', desc: 'timing capacitor' },
    { ref: 'R2', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'trigger pull-up' },
    { ref: 'SW1', type: 'PUSH', value: 'Start', mpn: 'TS-1187A-B-A-B', desc: '6 mm tactile switch' },
    ctl('C2'), dec('C3'),
    { ref: 'R3', type: 'R', value: '470', mpn: 'CFR-25JB-52-470R' },
    { ref: 'D1', type: 'LED', value: 'red' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.VCC', 'U1.RESET', 'R1.1', 'R2.1', 'C3.1'], TRIG: ['R2.2', 'SW1.1', 'U1.TRIG'], THR: ['R1.2', 'U1.THR', 'U1.DIS', 'C1.+'], CTRL: ['U1.CTRL', 'C2.1'],
    OUT: ['U1.OUT', 'R3.1'], LED_A: ['R3.2', 'D1.A'], GND: ['J1.-', 'U1.GND', 'SW1.2', 'C1.-', 'C2.2', 'C3.2', 'D1.K'],
  },
  explain: [
    'At rest the 555’s output is low and its discharge transistor (pin 7) holds the timing capacitor C1 at 0 V. R2 holds the trigger pin high. Pressing SW1 pulls the trigger below ⅓ Vcc: the flip-flop sets, the output goes high and the LED lights, and the discharge transistor lets go of C1.',
    'C1 now charges through R1 towards 9 V. When it reaches ⅔ Vcc the threshold comparator resets the flip-flop: the output falls and the discharge transistor empties C1, ready for the next press. Charging from 0 to ⅔ of the supply takes t = ln 3 · R1 · C1 = 1.0986 × 100 kΩ × 10 µF ≈ 1.1 s — the famous 1.1RC — and like the astable it does not depend on the supply voltage.',
    'The press only starts the timer: a 0.1 s jab and a press held for half a second give the same 1.1 s pulse (hold it longer than the period and the output stays high until you let go, because the trigger wins over the threshold). That makes a monostable a debouncer, a pulse stretcher and a delay. For long times use a bigger R1 rather than a huge electrolytic, whose leakage current fights the charging current; up to about 1 MΩ and 100 µF, a few minutes, is practical.',
  ],
  probes: [{ name: 'trig', net: 'TRIG' }, { name: 'cap', net: 'THR' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '2', points: 4000, events: [{ t: 0.2, part: 'SW1', state: { pressed: true } }, { t: 0.3, part: 'SW1', state: { pressed: false } }] },
  expect: [
    { what: 'duty', probe: 'out', value: Math.log(3) * 100e3 * 10e-6 / 2, abs: 0.02, from: 0, why: 'one pulse of ln 3 · R1 · C1 = 1.1 s in the 2 s run' },
    { what: 'max', probe: 'cap', value: 6, tol: 0.02, from: 0, why: 'C1 charges to ⅔ Vcc, then the timer ends' },
    { what: 'final', probe: 'out', value: 0, abs: 0.1, why: 'and the output is low again' },
  ],
  schematic: { J1: [-14, -4, 1], C3: [-10, -4, 1], R2: [-5, -6, 1], SW1: [-5, 1, 1], U1: [4, 0, 0], R1: [11, -6, 1], C1: [11, 4, 1], C2: [8, 7, 1], R3: [-1, 5, 1], D1: [-1, 10, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], C3: ['T+9', 'T-9'], SW1: 'e12', U1: 'e20', R2: ['T+21', 'a21'], R1: ['B+21', 'j21'], C1: ['h22', 'h24'], C2: ['i23', 'B-24'], R3: ['b22', 'b27'], D1: ['c28', 'c27'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VCC', 'B-': 'GND' },
  },
  stripboard: {
    size: [20, 12],
    parts: { J1: ['A1', 'L1'], C3: ['A5', 'D5'], R2: ['A6', 'E6'], SW1: 'J3', U1: 'D8', R1: ['A13', 'E13'], C1: ['F15', 'H15'], C2: ['G18', 'H18'], R3: ['F4', 'I4'], D1: ['L7', 'I7'] },
  },
  pcb: { size: [48.26, 35.56], title: '555 MONOSTABLE', parts: { J1: [3.81, 3.81, 0], C3: [8.89, 3.81, 0], U1: [19.05, 10.16, 0], R2: [6.35, 10.16, 0], SW1: [3.81, 22.86, 0], R1: [30.48, 6.35, 0], C1: [33.02, 17.78, 0], C2: [19.05, 25.4, 0], R3: [27.94, 24.13, 0], D1: [44.45, 24.13, 180] } },
});

// ------------------------------------------------------------------ oscillators
const sq = { ra: 8.2e3, rb: 9.1e3, c: 100e-9, vcc: 9, vd: 0.55 };
sq.th = sq.ra * sq.c * Math.log((sq.vcc - sq.vd - sq.vcc / 3) / (sq.vcc - sq.vd - 2 * sq.vcc / 3));
sq.tl = Math.log(2) * sq.rb * sq.c;
CL.add({
  id: '555-astable-square',
  group: 'timers-555',
  title: '555 square wave: 50 % duty with a diode',
  summary: 'A diode across Rb lets the capacitor charge through Ra alone, so the high and low times can be equal: a ≈ 780 Hz square wave.',
  tags: ['555', 'ne555', 'astable', 'oscillator', 'square wave', '50% duty', 'diode', 'clock'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9V battery', sim: { dc: 9 } },
    { ref: 'J2', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a scope, a speaker amplifier or a logic input (10 kΩ)', sim: { r: '10k' } },
    { ref: 'U1', type: 'NE555', value: 'NE555', mpn: 'NE555P' },
    { ref: 'R1', type: 'R', value: '8k2', mpn: 'CFR-25JB-52-8K2', desc: 'Ra: charging' },
    { ref: 'R2', type: 'R', value: '9k1', mpn: 'CFR-25JB-52-9K1', desc: 'Rb: discharging' },
    { ref: 'D1', type: 'D', value: '1N4148', mpn: '1N4148', lcsc: 'C402212', fp: 'Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal', desc: 'bypasses Rb while charging' },
    { ref: 'C1', type: 'C', value: '100n', mpn: 'FG18X7R1H104KNT06', desc: 'timing capacitor' },
    ctl('C2'), dec('C3'),
  ],
  nets: {
    VCC: ['J1.+', 'U1.VCC', 'U1.RESET', 'R1.1', 'C3.1'], DIS: ['R1.2', 'R2.1', 'D1.A', 'U1.DIS'], THR: ['R2.2', 'D1.K', 'U1.THR', 'U1.TRIG', 'C1.1'], CTRL: ['U1.CTRL', 'C2.1'],
    OUT: ['U1.OUT', 'J2.OUT'], GND: ['J1.-', 'U1.GND', 'C1.2', 'C2.2', 'C3.2', 'J2.GND'],
  },
  explain: [
    'In the plain astable the capacitor charges through Ra + Rb but discharges through Rb alone, so the output is always high for longer than it is low — the duty cycle (Ra + Rb) / (Ra + 2Rb) is above 50 % however small Ra is, and Ra cannot be zero or pin 7 would short the supply when it discharges.',
    'D1 changes the charging path. While the output is high, the current from Ra goes through the diode straight into C1, bypassing Rb; while it is low, the diode is reverse-biased and C1 discharges through Rb into pin 7 as before. So t_low = ln 2 · Rb · C ≈ 0.63 ms, and t_high depends on Ra alone. Make them equal and the output is a square wave.',
    'Equal is not quite Ra = Rb, though: the diode takes ≈ 0.55 V of the charging voltage, so C1 charges towards 8.45 V instead of 9 V, and the last stretch to 6 V is slower. t_high = Ra · C · ln((Vcc − Vd − ⅓Vcc) / (Vcc − Vd − ⅔Vcc)) = Ra · C × 0.80, against ln 2 = 0.69 for discharging, so Ra is made about 13 % smaller than Rb: 8.2 kΩ and 9.1 kΩ give 0.65 ms and 0.63 ms — 51 %, about 780 Hz. On a lower supply the diode drop matters more; a CMOS TLC555 and a Schottky diode get closer to the ideal.',
  ],
  probes: [{ name: 'cap', net: 'THR' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '40m', points: 20000, probes: ['cap', 'out'] },
  expect: [
    { what: 'duty', probe: 'out', value: sq.th / (sq.th + sq.tl), abs: 0.02, from: 0.1, why: 't_high ≈ t_low: 51 %' },
    { what: 'freq', probe: 'out', value: 1 / (sq.th + sq.tl), tol: 0.04, from: 0.1, why: '1 / (t_high + t_low)' },
    { what: 'max', probe: 'cap', value: 6, tol: 0.02, from: 0.3, why: 'C1 still swings between ⅔ Vcc…' },
    { what: 'min', probe: 'cap', value: 3, tol: 0.03, from: 0.3, why: '…and ⅓ Vcc' },
  ],
  schematic: { J1: [-9, -4, 1], C3: [-4, -4, 1], U1: [4, 0, 0], R1: [11, -7, 1], R2: [11, -1, 1], D1: [15, -1, 1], C1: [11, 5, 1], C2: [8, 7, 1], J2: [-3, 4, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], C3: ['T+9', 'T-9'], U1: 'e20', R1: ['B+19', 'j21'], R2: ['h21', 'h26'], D1: ['g26', 'g21'], C1: ['i26', 'B-27'], C2: ['i23', 'B-24'], J2: ['a22', 'T-23'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VCC', 'B-': 'GND' },
  },
  stripboard: {
    size: [20, 12],
    parts: { J1: ['A1', 'L1'], C3: ['A5', 'D5'], U1: 'D8', R1: ['A13', 'E13'], R2: ['E15', 'F15'], D1: ['F16', 'E16'], C1: ['F17', 'H17'], C2: ['G19', 'H19'], J2: ['F3', 'L3'] },
    links: [['E6', 'I6'], ['F14', 'I14']],
  },
  pcb: { size: [45.72, 33.02], title: '555 SQUARE WAVE', parts: { J1: [3.81, 3.81, 0], C3: [8.89, 3.81, 0], U1: [16.51, 10.16, 0], R1: [27.94, 6.35, 0], R2: [27.94, 11.43, 0], D1: [38.1, 16.51, 180], C1: [30.48, 21.59, 0], C2: [16.51, 25.4, 0], J2: [3.81, 17.78, 0] } },
});

const pw = { r1: 1e3, rp: 100e3, c: 10e-9, vcc: 12, vd: 0.5 };
// charge through R1 + the pot's pin-1 side and D1; discharge through the pin-3 side and D2 into pin 7
pw.th = pos => (pw.r1 + pos * pw.rp) * pw.c * Math.log((pw.vcc - pw.vd - pw.vcc / 3) / (pw.vcc - pw.vd - 2 * pw.vcc / 3));
pw.tl = pos => ((1 - pos) * pw.rp + 10) * pw.c * Math.log((2 * pw.vcc / 3 - pw.vd) / (pw.vcc / 3 - pw.vd));
pw.duty = pos => pw.th(pos) / (pw.th(pos) + pw.tl(pos));
CL.add({
  id: '555-pwm-motor',
  group: 'timers-555',
  title: '555 PWM motor speed control',
  summary: 'A pot and two steering diodes set the 555’s duty cycle from 1 % to 99 % at a steady ≈ 1.3 kHz; an IRLZ44N switches the 12 V motor.',
  tags: ['555', 'ne555', 'pwm', 'duty cycle', 'motor', 'speed control', 'dimmer', 'mosfet', 'irlz44n', 'potentiometer', 'flyback diode'],
  level: 3,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '12V supply', sim: { dc: 12 } },
    { ref: 'J2', type: 'CONN', pins: ['+', '-'], value: 'Motor', desc: '12 V DC motor (simulated as 24 Ω, 0.5 A at full speed)', sim: { r: '24' } },
    { ref: 'U1', type: 'NE555', value: 'NE555', mpn: 'NE555P' },
    { ref: 'R1', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K', desc: 'keeps pin 7 off the supply' },
    { ref: 'RV1', type: 'POT', value: '100k', pos: 1, mpn: '3296W-1-104LF', desc: 'speed: the duty cycle' },
    { ref: 'D1', type: 'D', value: '1N4148', mpn: '1N4148', lcsc: 'C402212', fp: 'Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal', desc: 'charging path' },
    { ref: 'D2', type: 'D', value: '1N4148', mpn: '1N4148', lcsc: 'C402212', fp: 'Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal', desc: 'discharging path' },
    { ref: 'C1', type: 'C', value: '10n', mpn: 'Ceramic 10 nF', desc: 'timing capacitor' },
    ctl('C2'), dec('C3'),
    { ref: 'R2', type: 'R', value: '100', mpn: 'CFR-25JB-52-100R', desc: 'gate resistor' },
    { ref: 'Q1', type: 'NMOS', value: 'IRLZ44N', mpn: 'IRLZ44NPBF', vth: '1.8', kp: '15' },
    { ref: 'D3', type: 'D', value: '1N4007', mpn: '1N4007', lcsc: 'C2985028', desc: 'flyback diode' },
  ],
  nets: {
    V12: ['J1.+', 'U1.VCC', 'U1.RESET', 'R1.1', 'C3.1', 'J2.+', 'D3.K'], DIS: ['R1.2', 'RV1.W', 'U1.DIS'], P1: ['RV1.1', 'D1.A'], P3: ['RV1.3', 'D2.K'],
    THR: ['D1.K', 'D2.A', 'U1.THR', 'U1.TRIG', 'C1.1'], CTRL: ['U1.CTRL', 'C2.1'], OUT: ['U1.OUT', 'R2.1'], GATE: ['R2.2', 'Q1.G'], DRAIN: ['J2.-', 'D3.A', 'Q1.D'],
    GND: ['J1.-', 'U1.GND', 'C1.2', 'C2.2', 'C3.2', 'Q1.S'],
  },
  netRoles: { V12: 'supply' },
  explain: [
    'A DC motor’s speed follows its average voltage, and the efficient way to lower the average is to switch the full 12 V on and off quickly and vary the fraction of time it is on — pulse-width modulation. The motor’s inertia and inductance smooth the pulses; the MOSFET is either fully on or fully off, so it wastes almost nothing, unlike a series resistor or a linear regulator.',
    'The 555 runs as an astable whose capacitor charges and discharges through different halves of the pot. While the output is high, current flows from R1 into the wiper, through the pin-1 side of RV1 and D1 into C1. While it is low, C1 discharges through D2 and the pin-3 side of RV1 into pin 7. The two halves always add up to 100 kΩ, so the period stays ≈ 0.78 ms (≈ 1.3 kHz) while the split — the duty cycle — follows the knob.',
    'At the ends of the pot one path is just R1 or just pin 7’s transistor: turned fully to pin 1 the output is high for only 1 kΩ’s worth of charging, ≈ 1 %; fully to pin 3 it is low only as long as pin 7 takes to empty C1, and the duty cycle is over 99 %. The simulation sets RV1 to the pin-3 end, then turns it to the pin-1 end halfway through. R1 is there so that pin 7 never shorts the supply directly. The flyback diode D3 carries the motor current while the MOSFET is off; without it every switching edge would put a spike on the drain. Above about 20 kHz the whine disappears (smaller C1), but the MOSFET then needs a proper gate driver.',
  ],
  probes: [{ name: 'out', net: 'OUT' }, { name: 'cap', net: 'THR' }, { name: 'drain', net: 'DRAIN' }],
  analysis: { tstop: '6m', points: 12000, currents: ['J2'], events: [{ t: 3e-3, part: 'RV1', state: { pos: 0 } }] },
  expect: [
    { what: 'duty', probe: 'out', value: pw.duty(0), abs: 0.01, from: 0.55, why: 'pot at the pin-1 end: charging through R1 alone, ≈ 1 %' },
    { what: 'duty', probe: 'out', value: (0.45 * pw.duty(1) + 0.5 * pw.duty(0)) / 0.95, abs: 0.02, from: 0.05, why: 'the whole run, so the pin-3 end (> 99 %) for the first half and ≈ 1 % for the second' },
    { what: 'freq', probe: 'out', value: 1 / (pw.th(0) + pw.tl(0)), tol: 0.06, from: 0.55, why: 'the period hardly changes with the knob: ≈ 1.3 kHz' },
    { what: 'imax', probe: 'J2', value: 0.5, tol: 0.03, why: 'full motor current while on' },
  ],
  schematic: { J1: [-17, -4, 1], C3: [17, -9, 1], U1: [4, 0, 0], R1: [12, -11, 1], RV1: [12, -5, 0], D1: [10, -1, 1], D2: [14, -1, 3], C1: [12, 5, 1], C2: [8, 8, 1], R2: [-3, 1, 2], Q1: [-8, 5, 0], J2: [-8, -4, 1], D3: [-12, -4, 3] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], C3: ['T+9', 'T-9'], U1: 'e20', R1: ['B+19', 'j21'], RV1: ['i25', 'i26', 'i27'], D1: ['g30', 'g25'], D2: ['h27', 'h30'], C1: ['j30', 'B-31'], C2: ['i23', 'B-24'], R2: ['b22', 'b16'], Q1: ['e16', 'e15', 'e14'], J2: ['T+13', 'a15'], D3: ['c11', 'c15'] },
    rails: { 'T+': 'V12', 'T-': 'GND', 'B+': 'V12', 'B-': 'GND' },
  },
  stripboard: {
    size: [24, 12],
    parts: { J1: ['A1', 'L1'], C3: ['A3', 'D3'], U1: 'D10', R1: ['A14', 'E14'], RV1: ['H16', 'I16', 'J16'], D1: ['F19', 'H19'], D2: ['J20', 'F20'], C1: ['F22', 'L22'], C2: ['G15', 'L15'], R2: ['F7', 'J7'], Q1: ['J4', 'K4', 'L4'], J2: ['H2', 'K2'], D3: ['H6', 'K6'] },
    links: [['E11', 'F12']], cuts: ['E12', 'F11'],
  },
  pcb: { size: [48.26, 38.1], title: '555 PWM', parts: { J1: [3.81, 3.81, 0], J2: [3.81, 12.7, 0], C3: [11.43, 3.81, 0], D3: [8.89, 10.16, 270], U1: [21.59, 10.16, 0], R1: [41.91, 3.81, 180], RV1: [34.29, 11.43, 0], D1: [34.29, 22.86, 90], D2: [39.37, 15.24, 270], C1: [33.02, 30.48, 0], C2: [21.59, 25.4, 0], R2: [16.51, 20.32, 270], Q1: [6.35, 27.94, 0] } },
});

// ------------------------------------------------------------------ two 555s
const tt = { ra: 10e3, rb: 68e3, c: 2.2e-6, ra2: 1e3, rb2: 10e3, c2: 100e-9, vcc: 9, rx: 10e3 };
tt.vth = 6; tt.rth = 1 / (1 / 5e3 + 1 / 10e3);
tt.ctlHi = (tt.vth / tt.rth + (tt.vcc - 1.7) / tt.rx) / (1 / tt.rth + 1 / tt.rx);
tt.ctlLo = (tt.vth / tt.rth) / (1 / tt.rth + 1 / tt.rx);
// pin 7 (≈ 10 Ω) also carries Ra’s current while it discharges, so C3 discharges towards ≈ 90 mV, not 0
tt.vdis = tt.vcc * 10 / (tt.ra2 + 10);
tt.f2 = vc => 1 / ((tt.ra2 + tt.rb2) * tt.c2 * Math.log((tt.vcc - vc / 2) / (tt.vcc - vc)) + tt.rb2 * tt.c2 * Math.log((vc - tt.vdis) / (vc / 2 - tt.vdis)));
CL.add({
  id: '555-two-tone-siren',
  group: 'timers-555',
  title: 'Two-tone siren from two 555s',
  summary: 'A slow 555 switches a second 555’s control voltage between two levels, so the tone alternates between ≈ 640 Hz and ≈ 860 Hz about four times a second.',
  tags: ['555', 'ne555', 'siren', 'two tone', 'control voltage', 'fm', 'speaker', 'sound', 'oscillator'],
  level: 3,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9V battery', sim: { dc: 9 } },
    { ref: 'J2', type: 'CONN', pins: ['+', '-'], value: 'Speaker', desc: '8 Ω speaker', sim: { r: '8' } },
    { ref: 'U1', type: 'NE555', value: 'NE555', mpn: 'NE555P', desc: 'slow: switches the tone' },
    { ref: 'U2', type: 'NE555', value: 'NE555', mpn: 'NE555P', desc: 'fast: the tone' },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'Ra, U1' },
    { ref: 'R2', type: 'R', value: '68k', mpn: 'CFR-25JB-52-68K', desc: 'Rb, U1' },
    { ref: 'C1', type: 'CP', value: '2.2µ', ic: '0', mpn: 'Electrolytic 2.2 µF 50 V', desc: 'timing, U1' },
    ctl('C2'),
    { ref: 'R3', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K', desc: 'Ra, U2' },
    { ref: 'R4', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'Rb, U2' },
    { ref: 'C3', type: 'C', value: '100n', mpn: 'FG18X7R1H104KNT06', desc: 'timing, U2' },
    { ref: 'R5', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'U1 output into U2’s control pin' },
    { ref: 'R6', type: 'R', value: '33', mpn: 'CFR-25JB-52-33R', desc: 'limits the speaker current' },
    { ref: 'C5', type: 'CP', value: '100µ', mpn: 'Electrolytic 100 µF 16 V', fp: 'Capacitor_THT:CP_Radial_D6.3mm_P2.50mm', desc: 'speaker coupling' },
    dec('C4'),
  ],
  nets: {
    VCC: ['J1.+', 'U1.VCC', 'U1.RESET', 'U2.VCC', 'U2.RESET', 'R1.1', 'R3.1', 'C4.1'],
    DIS1: ['R1.2', 'R2.1', 'U1.DIS'], THR1: ['R2.2', 'U1.THR', 'U1.TRIG', 'C1.+'], CTRL1: ['U1.CTRL', 'C2.1'], OUT1: ['U1.OUT', 'R5.1'],
    DIS2: ['R3.2', 'R4.1', 'U2.DIS'], THR2: ['R4.2', 'U2.THR', 'U2.TRIG', 'C3.1'], CTRL2: ['R5.2', 'U2.CTRL'], OUT2: ['U2.OUT', 'R6.1'], SPK: ['R6.2', 'C5.+'], SPKC: ['C5.-', 'J2.+'],
    GND: ['J1.-', 'U1.GND', 'U2.GND', 'C1.-', 'C2.2', 'C3.2', 'C4.2', 'J2.-'],
  },
  explain: [
    'The control pin (pin 5) is the top of the 555’s internal 5 kΩ–5 kΩ–5 kΩ divider: it normally sits at ⅔ Vcc and sets both thresholds, the upper one directly and the lower one at half of it. Pull it up or down and the capacitor has further or less far to charge and discharge, so the frequency changes — the 555 becomes a voltage-controlled oscillator.',
    'U1 is a slow astable: 1.44 / ((10 kΩ + 2 × 68 kΩ) × 2.2 µF) ≈ 4.5 Hz, high for 0.12 s and low for 0.10 s. Its output drives U2’s control pin through R5. When U1’s output is high (7.3 V) the control pin is pulled up from 6 V to ≈ 6.3 V; when it is low, it is pulled down to 4.5 V. These are the divider sums: (6 V / 3.33 kΩ + V_out / 10 kΩ) / (1 / 3.33 kΩ + 1 / 10 kΩ), where 3.33 kΩ is the internal divider’s resistance seen from pin 5.',
    'U2 is the tone generator. With the thresholds at V_c and V_c / 2 its high time is (Ra + Rb) · C · ln((Vcc − V_c/2) / (Vcc − V_c)) and its low time Rb · C · ln 2, which gives ≈ 640 Hz at 6.3 V and ≈ 860 Hz at 4.5 V (pin 7 discharging towards ≈ 90 mV rather than 0, because it also carries Ra’s current) — the hi-lo of a European two-tone siren. R6 limits the 555’s output current into the 8 Ω speaker to about 200 mA, its rated maximum; C5 blocks the DC so the speaker cone is not held off-centre. A bigger C1 slows the alternation; an RC filter (instead of R5 alone) feeding pin 5 makes the tone glide up and down — a wailing siren.',
  ],
  probes: [{ name: 'u1 out', net: 'OUT1' }, { name: 'ctrl', net: 'CTRL2' }, { name: 'tone', net: 'OUT2' }],
  analysis: { tstop: '1.18', points: 40000, probes: ['u1 out', 'ctrl'] },
  expect: [
    { what: 'max', probe: 'ctrl', value: tt.ctlHi, tol: 0.03, from: 0.1, why: 'U1 high pulls U2’s control pin up' },
    { what: 'min', probe: 'ctrl', value: tt.ctlLo, tol: 0.03, from: 0.1, why: 'U1 low pulls it down' },
    { what: 'freq', probe: 'tone', value: tt.f2(tt.ctlLo), tol: 0.04, from: 0.93, why: 'the high tone, while U1 is low at the end of the run' },
    { what: 'freq', probe: 'u1 out', value: 1.44 / ((tt.ra + 2 * tt.rb) * tt.c), tol: 0.05, from: 0.3, why: 'the alternation rate, 1.44 / ((Ra + 2Rb) · C)' },
  ],
  schematic: { J1: [-10, -4, 1], C4: [-6, -4, 1], U1: [4, 0, 0], R1: [11, -6, 1], R2: [11, -1, 1], C1: [11, 4, 1], C2: [8, 7, 1], R5: [18, 3, 0], U2: [28, 0, 0], R3: [35, -6, 1], R4: [35, -1, 1], C3: [35, 4, 1], R6: [21, 7, 0], C5: [21, 10, 0], J2: [26, 12, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], C4: ['T+9', 'T-9'], U1: 'e14', R1: ['B+13', 'j15'], R2: ['h15', 'h19'], C1: ['g19', 'g20'], C2: ['i17', 'B-18'], R5: ['b16', 'b31'], U2: 'e34', R3: ['B+33', 'j35'], R4: ['h35', 'h39'], C3: ['g39', 'B-40'], R6: ['c36', 'c42'], C5: ['b42', 'b44'], J2: ['a44', 'T-45'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VCC', 'B-': 'GND' },
  },
  stripboard: {
    size: [34, 14],
    parts: { J1: ['A1', 'N1'], C4: ['A3', 'D3'], U1: 'D8', R1: ['A12', 'E12'], R2: ['E13', 'F13'], C1: ['F14', 'H14'], C2: ['G15', 'H15'], R5: ['F4', 'J4'], U2: 'D24', R3: ['A28', 'E28'], R4: ['E29', 'F29'], C3: ['F31', 'H31'], R6: ['F20', 'K20'], C5: ['K18', 'L18'], J2: ['L16', 'N16'] },
    links: [['E6', 'I6'], ['F16', 'I16'], ['E22', 'I22'], ['F32', 'I32'], ['J30', 'G30']], cuts: ['I19', 'F17'],
  },
  pcb: { size: [68.58, 33.02], title: '555 TWO-TONE SIREN', parts: { J1: [3.81, 3.81, 0], C4: [8.89, 3.81, 0], U1: [16.51, 10.16, 0], R1: [27.94, 3.81, 0], R2: [27.94, 8.89, 0], C1: [29.21, 15.24, 0], C2: [16.51, 25.4, 0], R5: [27.94, 20.32, 0], U2: [43.18, 10.16, 0], R3: [54.61, 3.81, 0], R4: [54.61, 8.89, 0], C3: [55.88, 15.24, 0], R6: [43.18, 25.4, 0], C5: [57.15, 21.59, 0], J2: [64.77, 21.59, 0] } },
});

// ------------------------------------------------------------------ bistable
CL.add({
  id: '555-toggle-flipflop',
  group: 'timers-555',
  title: '555 push-on, push-off toggle',
  summary: 'One button turns the LED on, the next press turns it off: a 555 flip-flop whose capacitor remembers the state and ignores contact bounce.',
  tags: ['555', 'ne555', 'bistable', 'flip-flop', 'toggle', 'push button', 'debounce', 'latch', 'led'],
  level: 3,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9V battery', sim: { dc: 9 } },
    { ref: 'U1', type: 'NE555', value: 'NE555', mpn: 'NE555P', nc: ['DIS'] },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'bias, top' },
    { ref: 'R2', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'bias, bottom' },
    { ref: 'R3', type: 'R', value: '100k', mpn: 'CFR-25JB-52-100K', desc: 'charges C1 from the output' },
    { ref: 'C1', type: 'CP', value: '1µ', ic: '0', mpn: 'Electrolytic 1 µF 50 V', desc: 'remembers the output' },
    { ref: 'SW1', type: 'PUSH', value: 'Toggle', mpn: 'TS-1187A-B-A-B', desc: '6 mm tactile switch' },
    ctl('C2'), dec('C3'),
    { ref: 'R4', type: 'R', value: '470', mpn: 'CFR-25JB-52-470R' },
    { ref: 'D1', type: 'LED', value: 'green' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.VCC', 'U1.RESET', 'R1.1', 'C3.1'], X: ['R1.2', 'R2.1', 'U1.TRIG', 'U1.THR', 'SW1.1'], MEM: ['R3.2', 'C1.+', 'SW1.2'], CTRL: ['U1.CTRL', 'C2.1'],
    OUT: ['U1.OUT', 'R3.1', 'R4.1'], LED_A: ['R4.2', 'D1.A'], GND: ['J1.-', 'U1.GND', 'R2.2', 'C1.-', 'C2.2', 'C3.2', 'D1.K'],
  },
  explain: [
    'Trigger and threshold are tied together (node X) and held by R1 and R2 at half the supply, 4.5 V — between the two thresholds, 3 V and 6 V, so the 555 simply keeps whatever state it is in: a flip-flop. Meanwhile C1 slowly follows the output through R3: charged to ≈ 7.3 V while the output is high, empty while it is low. C1 is the memory of the current state.',
    'Pressing SW1 connects C1 to node X. A capacitor’s voltage cannot change instantly, so X jumps to C1’s voltage. If the output was high, C1 is at 7.3 V, X rises above 6 V, and the threshold comparator resets the 555: the output goes low. If the output was low, C1 is at 0 V, X falls below 3 V, and the trigger comparator sets it: the output goes high. Either way it flips. While the button is held, X settles back between the thresholds (C1 against the 5 kΩ of R1 ∥ R2), so nothing more happens.',
    'The debouncing comes free: a switch contact bounces for a millisecond or two, but C1 needs R3 · C1 = 0.1 s to swing to the new output level, and until it has, every bounce pushes X the same way as the first touch and changes nothing. The simulation presses three times, the first two with a bounce (open for 1 ms and closed again), and the LED toggles exactly three times. Presses closer together than about 0.2 s are ignored for the same reason.',
  ],
  probes: [{ name: 'x', net: 'X' }, { name: 'mem', net: 'MEM' }, { name: 'out', net: 'OUT' }],
  analysis: {
    tstop: '2', points: 4000,
    events: [
      { t: 0.2, part: 'SW1', state: { pressed: true } }, { t: 0.201, part: 'SW1', state: { pressed: false } }, { t: 0.202, part: 'SW1', state: { pressed: true } }, { t: 0.35, part: 'SW1', state: { pressed: false } },
      { t: 0.8, part: 'SW1', state: { pressed: true } }, { t: 0.801, part: 'SW1', state: { pressed: false } }, { t: 0.802, part: 'SW1', state: { pressed: true } }, { t: 0.95, part: 'SW1', state: { pressed: false } },
      { t: 1.4, part: 'SW1', state: { pressed: true } }, { t: 1.55, part: 'SW1', state: { pressed: false } },
    ],
  },
  expect: [
    { what: 'duty', probe: 'out', value: 0.6, abs: 0.02, from: 0, why: 'on 0.2–0.8 s and 1.4–2 s: three toggles, the bounces ignored' },
    { what: 'final', probe: 'out', value: 7.3, abs: 0.15, why: 'on after the third press' },
    { what: 'max', probe: 'x', value: 7.2, abs: 0.3, from: 0.3, why: 'the press that turns it off: C1 lifts X above ⅔ Vcc' },
  ],
  schematic: { J1: [-14, -4, 1], C3: [-10, -4, 1], U1: [4, 0, 0], R1: [-4, -6, 1], R2: [-4, 3, 1], SW1: [-8, -1, 0], C1: [-12, 6, 1], R3: [-8, 11, 0], C2: [10, 7, 1], R4: [-1, 7, 1], D1: [-1, 12, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], C3: ['T+9', 'T-9'], U1: 'e20', R1: ['T+21', 'a21'], R2: ['b21', 'b17'], SW1: 'e11', C1: ['h13', 'h15'], R3: ['b22', 'b27'], C2: ['i23', 'B-24'], R4: ['c22', 'c30'], D1: ['c32', 'c31'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VCC', 'B-': 'GND' },
  },
  stripboard: {
    size: [20, 12],
    parts: { J1: ['A1', 'L1'], C3: ['A3', 'D3'], U1: 'D10', R1: ['A8', 'E8'], R2: ['E7', 'L7'], SW1: 'H4', C1: ['J3', 'L3'], R3: ['F5', 'J5'], R4: ['F9', 'I9'], D1: ['L8', 'I8'], C2: ['G14', 'L14'] },
    links: [['F15', 'H15']],
  },
  pcb: { size: [48.26, 35.56], title: '555 TOGGLE', parts: { J1: [3.81, 3.81, 0], C3: [8.89, 3.81, 0], U1: [21.59, 8.89, 0], R1: [8.89, 8.89, 0], R2: [19.05, 13.97, 180], SW1: [3.81, 22.86, 0], C1: [16.51, 25.4, 0], R3: [30.48, 20.32, 0], C2: [33.02, 13.97, 0], R4: [29.21, 25.4, 0], D1: [45.72, 25.4, 180] } },
});

// ------------------------------------------------------------------ watchdog
CL.add({
  id: '555-missing-pulse',
  group: 'timers-555',
  title: '555 missing-pulse detector',
  summary: 'A retriggerable one-shot watches a 1 kHz heartbeat: each pulse restarts the timer, and when one goes missing the alarm LED lights.',
  tags: ['555', 'ne555', 'missing pulse', 'watchdog', 'retriggerable', 'monostable', 'pnp', '2n3906', 'alarm', 'led'],
  level: 3,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '5V supply', sim: { dc: 5 } },
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Heartbeat', desc: 'pulse train: 50 µs low pulses every 1 ms (a microcontroller pin, a sensor, a fan tachometer)', sim: { pulse: { v1: 5, v2: 0, td: '0.5m', tr: '1µ', tf: '1µ', pw: '50µ', per: '1m' } } },
    { ref: 'U1', type: 'NE555', value: 'NE555', mpn: 'NE555P' },
    { ref: 'R1', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K', desc: 'input resistor' },
    { ref: 'SW1', type: 'PUSH', value: 'Test', mpn: 'TS-1187A-B-A-B', desc: 'holds the input high: pulses missing' },
    { ref: 'Q1', type: 'PNP', value: '2N3906', mpn: '2N3906BU', lcsc: 'C9809', desc: 'empties C1 at every pulse' },
    { ref: 'R2', type: 'R', value: '15k', mpn: 'CFR-25JB-52-15K', desc: 'timing resistor' },
    { ref: 'C1', type: 'C', value: '100n', mpn: 'FG18X7R1H104KNT06', desc: 'timing capacitor' },
    ctl('C2'), dec('C3'),
    { ref: 'R3', type: 'R', value: '330', mpn: 'CFR-25JB-52-330R' },
    { ref: 'D1', type: 'LED', value: 'red', desc: 'alarm: lit when the output is low' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.VCC', 'U1.RESET', 'R2.1', 'SW1.1', 'C3.1', 'R3.1'], PULSE: ['J2.IN', 'R1.1'], IN: ['R1.2', 'SW1.2', 'U1.TRIG', 'Q1.B'], CAP: ['R2.2', 'U1.THR', 'U1.DIS', 'C1.1', 'Q1.E'],
    CTRL: ['U1.CTRL', 'C2.1'], LED_A: ['R3.2', 'D1.A'], OUT: ['D1.K', 'U1.OUT'], GND: ['J1.-', 'J2.GND', 'U1.GND', 'Q1.C', 'C1.2', 'C2.2', 'C3.2'],
  },
  explain: [
    'This is a monostable with a twist: every input pulse both triggers the 555 and, through Q1, empties the timing capacitor. Each 50 µs low pulse pulls Q1’s base down, so the PNP transistor turns on and discharges C1 to about 0.7 V, and it pulls the trigger pin below ⅓ Vcc, so the output goes (or stays) high. Then C1 starts charging again through R2.',
    'The timing is chosen longer than the gap between pulses. From 0.7 V, C1 needs R2 · C1 · ln((5 − 0.7) / (5 − 3.33)) ≈ 1.42 ms to reach the ⅔ Vcc threshold, but the next pulse arrives after 1 ms and starts it over — so the output stays high and C1 never gets past ≈ 2.7 V. If a pulse goes missing, C1 keeps charging, reaches the threshold 1.42 ms after the last pulse, and the 555 resets: the output goes low, the discharge pin holds C1 empty, and the red LED (wired from the supply to the output, so it lights when the output is low) raises the alarm until the pulses return.',
    'That makes a watchdog: a microcontroller toggles a pin in its main loop, and if the program hangs the pulses stop. It also spots a stalled fan from its tachometer, a broken conveyor or a dropped bit in a serial stream. In the simulation SW1 stands in for the fault: holding it from 3 ms to 6 ms ties the input high, the pulses vanish, and the alarm goes off about 0.9 ms after the next pulse was due.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'cap', net: 'CAP' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '10m', points: 10000, currents: ['R3'], events: [{ t: 3e-3, part: 'SW1', state: { pressed: true } }, { t: 6e-3, part: 'SW1', state: { pressed: false } }] },
  expect: [
    { what: 'min', probe: 'out', value: 3.3, abs: 0.2, from: 0.7, why: 'pulses arriving: the output stays high between them' },
    { what: 'max', probe: 'cap', value: 5 - 4.3 * Math.exp(-1e-3 / (15e3 * 100e-9)), tol: 0.06, from: 0.7, why: 'C1 is emptied before it reaches ⅔ Vcc (3.33 V)' },
    { what: 'min', probe: 'out', value: 0, abs: 0.2, from: 0, why: 'a pulse missing: the output falls' },
    { what: 'imax', probe: 'R3', value: (5 - 1.9) / 330, tol: 0.1, from: 0, why: 'and the alarm LED lights: (5 − 1.9) / 330 Ω' },
  ],
  schematic: { J1: [-14, -4, 1], C3: [-10, -4, 1], U1: [4, 0, 0], J2: [-14, 6, 1], R1: [-8, 4, 0], SW1: [-4, 0, 1], Q1: [12, 8, 0], R2: [12, -6, 1], C1: [16, 4, 1], C2: [8, 8, 1], R3: [-1, 8, 1], D1: [-1, 13, 3] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], C3: ['T+9', 'T-9'], J2: ['a12', 'T-11'], R1: ['b12', 'b16'], SW1: 'e14', U1: 'e20', Q1: ['g27', 'g28', 'g29'], R2: ['B+21', 'j21'], C1: ['j22', 'B-22'], C2: ['i23', 'B-24'], R3: ['T+25', 'a27'], D1: ['c22', 'c27'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VCC', 'B-': 'GND' },
  },
  stripboard: {
    size: [24, 12],
    parts: { J1: ['A1', 'L1'], C3: ['A3', 'D3'], J2: ['I1', 'L2'], R1: ['I4', 'E4'], SW1: 'A6', U1: 'D10', Q1: ['J16', 'K16', 'L16'], R2: ['A15', 'F15'], C1: ['J21', 'L21'], C2: ['G19', 'L19'], R3: ['A20', 'B20'], D1: ['F9', 'B9'] },
  },
  pcb: { size: [50.8, 35.56], title: '555 MISSING PULSE', parts: { J1: [3.81, 3.81, 0], C3: [8.89, 3.81, 0], J2: [3.81, 20.32, 0], R1: [7.62, 15.24, 0], SW1: [5.08, 26.67, 0], U1: [21.59, 10.16, 0], Q1: [33.02, 25.4, 0], R2: [30.48, 3.81, 0], C1: [33.02, 15.24, 0], C2: [21.59, 25.4, 0], R3: [44.45, 6.35, 270], D1: [44.45, 22.86, 90] } },
});
})(typeof self !== 'undefined' ? self : this);

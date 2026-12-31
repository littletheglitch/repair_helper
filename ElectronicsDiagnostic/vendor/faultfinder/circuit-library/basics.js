// Circuit library group: basics — resistors, dividers, Ohm's and Kirchhoff's laws.
(function (root) {
'use strict';
const CL = typeof module !== 'undefined' && module.exports ? require('../circuit-library-core.js') : root.CircuitLibrary;
CL.group({ id: 'basics', title: 'Basics', order: 1, about: 'Resistor networks and the laws behind every other circuit here.' });

CL.add({
  id: 'voltage-divider',
  group: 'basics',
  title: 'Voltage divider',
  summary: 'Two resistors turn 9 V into 2.88 V: Vout = Vin · R2 / (R1 + R2).',
  tags: ['voltage divider', 'resistor', 'ohms law', 'beginner'],
  level: 1,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9V battery', desc: 'PP3 battery clip or bench supply', sim: { dc: 9 } },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K' },
    { ref: 'R2', type: 'R', value: '4k7', mpn: 'CFR-25JB-52-4K7' },
    { ref: 'J2', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a multimeter (10 MΩ input)', sim: { r: '10meg' } },
  ],
  nets: { VCC: ['J1.+', 'R1.1'], OUT: ['R1.2', 'R2.1', 'J2.OUT'], GND: ['R2.2', 'J1.-', 'J2.GND'] },
  explain: [
    'The same current flows through both resistors, so each drops a share of the supply in proportion to its resistance: Vout = Vin · R2 / (R1 + R2) = 9 × 4.7 / 14.7 = 2.88 V. The current is 9 V / 14.7 kΩ = 0.61 mA.',
    'A divider is only exact while nothing draws current from its output. A load R_L in parallel with R2 lowers the output; keep R_L ten or more times R2 (a multimeter’s 10 MΩ is no problem; a 1 kΩ load would pull it down to 1.5 V). That is why dividers set reference and bias voltages but cannot power anything — that needs a regulator.',
    'The Thevenin view: the output looks like a 2.88 V source behind R1 ∥ R2 = 3.2 kΩ.',
  ],
  probes: [{ name: 'out', net: 'OUT' }],
  analysis: { tstop: '1m', points: 100 },
  expect: [{ what: 'dc', probe: 'out', value: 9 * 4.7 / 14.7, tol: 0.01, why: 'Vin · R2 / (R1 + R2)' }],
  schematic: { J1: [0, 0, 1], R1: [4, -2, 0], R2: [8, 0, 1], J2: [12, 0, 1] },
  breadboard: { parts: { J1: ['T+3', 'T-3'], R1: ['c10', 'c14'], R2: ['d14', 'd18'], J2: ['b22', 'b23'] }, rails: { 'T+': 'VCC', 'T-': 'GND' } },
  stripboard: { size: [12, 9], parts: { J1: ['A1', 'I1'], R1: ['A4', 'E4'], R2: ['E6', 'I6'], J2: ['E10', 'F10'] } },
  pcb: { size: [33.02, 20.32], parts: { J1: [3.81, 3.81, 0], R1: [8.89, 3.81, 0], R2: [22.86, 3.81, 270], J2: [29.21, 3.81, 0] } },
});

// series and parallel: R1 in series with R2 ∥ R3
const SP = { v: 9, r1: 1000, r2: 2200, r3: 3300 };
SP.rp = SP.r2 * SP.r3 / (SP.r2 + SP.r3); SP.i = SP.v / (SP.r1 + SP.rp); SP.vp = SP.i * SP.rp;
CL.add({
  id: 'series-parallel',
  group: 'basics',
  title: 'Series and parallel resistors',
  summary: `1 kΩ in series with 2.2 kΩ ∥ 3.3 kΩ: 2.32 kΩ in all, ${(SP.i * 1000).toFixed(2)} mA from 9 V, split ${(SP.vp / SP.r2 * 1000).toFixed(2)} / ${(SP.vp / SP.r3 * 1000).toFixed(2)} mA between the parallel pair.`,
  tags: ['series', 'parallel', 'resistor', 'ohms law', 'current divider', 'multimeter', 'beginner'],
  level: 1,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9V battery', desc: 'PP3 battery clip or bench supply', sim: { dc: SP.v } },
    { ref: 'R1', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K' },
    { ref: 'R2', type: 'R', value: '2k2', mpn: 'CFR-25JB-52-2K2' },
    { ref: 'R3', type: 'R', value: '3k3', mpn: 'CFR-25JB-52-3K3' },
    { ref: 'J2', type: 'CONN', pins: ['A', 'B'], value: 'Meter', desc: 'test points for a multimeter (10 MΩ) across the parallel pair', sim: { r: '10meg' } },
  ],
  nets: { VCC: ['J1.+', 'R1.1'], MID: ['R1.2', 'R2.1', 'R3.1', 'J2.A'], GND: ['J1.-', 'R2.2', 'R3.2', 'J2.B'] },
  explain: [
    'Resistors in series carry the same current, so their resistances add: R = R1 + R2 + …. Resistors in parallel share the same voltage, so their conductances (1/R) add: 1/R = 1/R2 + 1/R3, or for two, R2 · R3 / (R2 + R3). Here 2.2 kΩ ∥ 3.3 kΩ = 1.32 kΩ — always less than the smaller of the two — and the whole network is 1 kΩ + 1.32 kΩ = 2.32 kΩ.',
    `So the battery delivers 9 V / 2.32 kΩ = ${(SP.i * 1000).toFixed(2)} mA, all of it through R1, which drops ${(SP.i * SP.r1).toFixed(2)} V. The remaining ${SP.vp.toFixed(2)} V sits across both R2 and R3. Each takes its own share by Ohm’s law: ${SP.vp.toFixed(2)} / 2.2 kΩ = ${(SP.vp / SP.r2 * 1000).toFixed(2)} mA and ${SP.vp.toFixed(2)} / 3.3 kΩ = ${(SP.vp / SP.r3 * 1000).toFixed(2)} mA. The smaller resistor takes the larger current — in the ratio 3.3 : 2.2 — and the two add back up to the total.`,
    'To check it with a multimeter: measure voltage across a part with the circuit running (the meter in parallel), and current by breaking the circuit and putting the meter in series. The simulation’s current readings for R1, R2 and R3 are what a meter in series with each would show; J2 is where the meter’s probes go to read the middle voltage.',
  ],
  probes: [{ name: 'mid', net: 'MID' }],
  analysis: { tstop: '1m', points: 100, currents: ['R1', 'R2', 'R3'] },
  expect: [
    { what: 'dc', probe: 'mid', value: SP.vp, tol: 0.01, why: 'I · (R2 ∥ R3)' },
    { what: 'current', probe: 'R1', value: SP.i, tol: 0.01, why: 'V / (R1 + R2 ∥ R3)' },
    { what: 'current', probe: 'R2', value: SP.vp / SP.r2, tol: 0.01, why: 'V_mid / R2' },
    { what: 'current', probe: 'R3', value: SP.vp / SP.r3, tol: 0.01, why: 'V_mid / R3' },
  ],
  schematic: { J1: [0, 0, 1], R1: [4, -2, 0], R2: [8, 0, 1], R3: [12, 0, 1], J2: [16, 0, 1] },
  breadboard: { parts: { J1: ['T+3', 'T-3'], R1: ['T+9', 'a13'], R2: ['b13', 'T-15'], R3: ['a20', 'T-21'], J2: ['b20', 'T-24'] }, rails: { 'T+': 'VCC', 'T-': 'GND' } },
  stripboard: { size: [14, 5], parts: { J1: ['A1', 'E1'], R1: ['A4', 'C4'], R2: ['C6', 'E6'], R3: ['C9', 'E9'], J2: ['C12', 'E12'] } },
  pcb: { size: [38.1, 22.86], parts: { J1: [3.81, 6.35, 0], R1: [8.89, 3.81, 0], R2: [22.86, 6.35, 270], R3: [27.94, 6.35, 270], J2: [34.29, 6.35, 0] } },
});

// Kirchhoff's laws: two sources and three resistors meeting at one node
const KV = { v1: 9, v2: 5, r1: 1000, r2: 2200, r3: 3300 };
KV.va = (KV.v1 / KV.r1 + KV.v2 / KV.r2) / (1 / KV.r1 + 1 / KV.r2 + 1 / KV.r3);
KV.i1 = (KV.v1 - KV.va) / KV.r1; KV.i2 = (KV.v2 - KV.va) / KV.r2; KV.i3 = KV.va / KV.r3;
CL.add({
  id: 'kirchhoff',
  group: 'basics',
  title: 'Kirchhoff’s laws: two batteries, one node',
  summary: `A 9 V and a 5 V source feed one node through 1 kΩ and 2.2 kΩ, with 3.3 kΩ to ground: the node sits at ${KV.va.toFixed(2)} V and current flows backwards into the 5 V source.`,
  tags: ['kirchhoff', 'kcl', 'kvl', 'nodal analysis', 'superposition', 'resistor', 'ohms law'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9V', desc: 'a 9 V bench supply', sim: { dc: KV.v1 } },
    { ref: 'J2', type: 'CONN', pins: ['+', '-'], value: '5V', desc: 'a 5 V bench supply (it must be able to sink current)', sim: { dc: KV.v2 } },
    { ref: 'R1', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K' },
    { ref: 'R2', type: 'R', value: '2k2', mpn: 'CFR-25JB-52-2K2' },
    { ref: 'R3', type: 'R', value: '3k3', mpn: 'CFR-25JB-52-3K3' },
  ],
  nets: { V1: ['J1.+', 'R1.1'], V2: ['J2.+', 'R2.1'], A: ['R1.2', 'R2.2', 'R3.1'], GND: ['J1.-', 'J2.-', 'R3.2'] },
  netRoles: { V1: 'supply', V2: 'supply' },
  explain: [
    'Kirchhoff’s current law (KCL): the currents into a node add up to zero — charge does not pile up anywhere. His voltage law (KVL): the voltages around any closed loop add up to zero — go round the loop and you come back to the same potential. With Ohm’s law, these two solve any network of resistors and sources.',
    `Here the only unknown is the voltage V_A at the node where the three resistors meet. KCL at A: (9 − V_A) / 1 kΩ + (5 − V_A) / 2.2 kΩ = V_A / 3.3 kΩ. Solving: V_A = (9/1k + 5/2.2k) / (1/1k + 1/2.2k + 1/3.3k) = ${KV.va.toFixed(3)} V. Then each current follows: I1 = (9 − V_A) / 1 kΩ = ${(KV.i1 * 1000).toFixed(3)} mA into the node, I3 = V_A / 3.3 kΩ = ${(KV.i3 * 1000).toFixed(3)} mA out to ground, and I2 = (5 − V_A) / 2.2 kΩ = ${(KV.i2 * 1000).toFixed(3)} mA — negative.`,
    `The minus sign is the interesting part: V_A is above 5 V, so current flows from the node back into the 5 V source, ${(-KV.i2 * 1000).toFixed(2)} mA of it. KCL still balances: ${(KV.i1 * 1000).toFixed(3)} − ${(-KV.i2 * 1000).toFixed(3)} = ${(KV.i3 * 1000).toFixed(3)} mA. A battery in that position would be charged; a bench supply must be able to sink current, or its output will rise. KVL around the outer loop checks it too: 9 − I1 · 1 kΩ + I2 · 2.2 kΩ − 5 = 0.`,
    'The same answer comes from superposition: work out V_A with only the 9 V source (the 5 V source replaced by a wire), then with only the 5 V source, and add the two. That works for any linear circuit, and it is how you see which source is responsible for what.',
  ],
  probes: [{ name: 'a', net: 'A' }],
  analysis: { tstop: '1m', points: 100, currents: ['R1', 'R2', 'R3'] },
  expect: [
    { what: 'dc', probe: 'a', value: KV.va, tol: 0.005, why: 'KCL at node A' },
    { what: 'current', probe: 'R1', value: KV.i1, tol: 0.01, why: '(9 − V_A) / R1' },
    { what: 'current', probe: 'R2', value: KV.i2, tol: 0.02, why: '(5 − V_A) / R2: negative — into the 5 V source' },
    { what: 'current', probe: 'R3', value: KV.i3, tol: 0.01, why: 'I1 + I2' },
  ],
  schematic: { J1: [0, 0, 1], R1: [4, -2, 0], R3: [8, 0, 1], R2: [12, -2, 2], J2: [16, 0, 1] },
  breadboard: { parts: { J1: ['T+3', 'T-3'], R1: ['T+10', 'c15'], R3: ['b15', 'T-16'], R2: ['d22', 'd15'], J2: ['a22', 'T-23'] }, rails: { 'T+': 'V1', 'T-': 'GND' } },
  stripboard: { size: [14, 5], parts: { J1: ['A1', 'E1'], R1: ['A4', 'C4'], R3: ['C7', 'E7'], R2: ['B10', 'C10'], J2: ['B13', 'E13'] } },
  pcb: { size: [38.1, 24.13], title: 'Kirchhoff laws', parts: { J1: [3.81, 7.62, 0], R1: [8.89, 3.81, 0], R3: [20.32, 7.62, 270], R2: [24.13, 3.81, 0], J2: [34.29, 7.62, 0] } },
});

// RC charge and discharge: a push button charges C1 through R1; let go and it discharges through R1 + R2
const RC = { v: 9, r1: 10e3, r2: 10e3, c: 100e-6, ton: 5 };
RC.vmax = RC.v * (1 - Math.exp(-RC.ton / (RC.r1 * RC.c)));
RC.vend = RC.vmax * Math.exp(-5 / ((RC.r1 + RC.r2) * RC.c));
CL.add({
  id: 'rc-charge-discharge',
  group: 'basics',
  title: 'RC charge and discharge',
  summary: 'Hold the button: 100 µF charges through 10 kΩ with τ = RC = 1 s. Let go: it discharges through 20 kΩ with τ = 2 s.',
  tags: ['rc', 'capacitor', 'time constant', 'charge', 'discharge', 'exponential', 'push button', 'beginner'],
  level: 1,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9V battery', sim: { dc: RC.v } },
    { ref: 'SW1', type: 'PUSH', mpn: 'TS-1187A-B-A-B', desc: 'held from 0 to 5 s in the simulation' },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'charging resistor' },
    { ref: 'R2', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'discharge path (in series with R1)' },
    { ref: 'C1', type: 'CP', value: '100µ', ic: '0', mpn: 'Electrolytic 100 µF 25 V' },
    { ref: 'J2', type: 'CONN', pins: ['V', 'GND'], value: 'Meter', desc: 'a multimeter (10 MΩ) across C1', sim: { r: '10meg' } },
  ],
  nets: { VCC: ['J1.+', 'SW1.1'], SWO: ['SW1.2', 'R1.1', 'R2.1'], CAP: ['R1.2', 'C1.+', 'J2.V'], GND: ['J1.-', 'R2.2', 'C1.-', 'J2.GND'] },
  explain: [
    'A capacitor’s voltage cannot jump: it changes only as current carries charge onto or off its plates (I = C · dV/dt). Press the button and the full 9 V appears across R1 at first, so the charging current starts at 9 V / 10 kΩ = 0.9 mA. As C1 charges, less voltage is left across R1, the current falls, and the charge slows: V(t) = 9 V · (1 − e^(−t/τ)), with the time constant τ = R1 · C1 = 10 kΩ × 100 µF = 1 s.',
    `After one τ the capacitor is at 63 % of the way (5.7 V), after three 95 %, after five 99.3 % — “fully charged” for practical purposes (${RC.vmax.toFixed(2)} V at 5 s). R2 does not slow the charge: while the button is held it sits straight across the battery.`,
    `Let go, and the capacitor discharges back through R1 and R2 in series: V(t) = V0 · e^(−t/τ) with τ = (R1 + R2) · C1 = 2 s, falling to 37 % after 2 s and to ${RC.vend.toFixed(2)} V after 5 s. Same law, a longer time constant because there is more resistance in the way. Every timer, debouncer and filter in this library is built on this exponential.`,
  ],
  probes: [{ name: 'cap', net: 'CAP' }],
  analysis: { tstop: '10', points: 1000, currents: ['R1'], events: [{ t: 1e-3, part: 'SW1', state: { pressed: true } }, { t: RC.ton + 1e-3, part: 'SW1', state: { pressed: false } }] },
  expect: [
    { what: 'max', probe: 'cap', value: RC.vmax, tol: 0.01, from: 0, why: '9 V · (1 − e^−5) after 5 τ' },
    { what: 'final', probe: 'cap', value: RC.vend, tol: 0.03, why: 'V0 · e^(−5 s / 2 s)' },
    { what: 'imax', probe: 'R1', value: RC.v / RC.r1, tol: 0.02, from: 0, why: 'the charging current starts at 9 V / R1' },
  ],
  schematic: { J1: [0, 0, 1], SW1: [4, -2, 0], R2: [8, 1, 1], R1: [11, -2, 0], C1: [15, 1, 1], J2: [19, 1, 1] },
  breadboard: { parts: { J1: ['T+3', 'T-3'], SW1: 'e12', R2: ['a14', 'T-15'], R1: ['b14', 'b20'], C1: ['c20', 'T-21'], J2: ['a20', 'T-23'] }, rails: { 'T+': 'VCC', 'T-': 'GND' } },
  stripboard: { size: [16, 6], parts: { J1: ['A1', 'F1'], SW1: 'A4', R2: ['C7', 'F7'], R1: ['C9', 'D9'], C1: ['D12', 'F12'], J2: ['D15', 'F15'] } },
  pcb: { size: [43.18, 25.4], parts: { J1: [3.81, 6.35, 0], SW1: [8.89, 3.81, 0], R2: [19.05, 6.35, 270], R1: [22.86, 3.81, 0], C1: [31.75, 8.89, 270], J2: [39.37, 6.35, 0] } },
});

// capacitor energy: charge 1000 µF from 9 V, then dump it into an LED
const CE = { v: 9, c: 1000e-6, r1: 100, r2: 330 };
CL.add({
  id: 'capacitor-energy',
  group: 'basics',
  title: 'Energy in a capacitor',
  summary: 'Charge 1000 µF to 9 V (E = ½CV² = 40 mJ) with one button, then spend it lighting an LED with the other.',
  tags: ['capacitor', 'energy', 'half c v squared', 'charge', 'discharge', 'led', 'push button', 'beginner'],
  level: 1,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9V battery', sim: { dc: CE.v } },
    { ref: 'SW1', type: 'PUSH', mpn: 'TS-1187A-B-A-B', desc: 'CHARGE (held 0.1–0.8 s in the simulation)' },
    { ref: 'R1', type: 'R', value: '100', mpn: 'CFR-25JB-52-100R', desc: 'limits the charging current to 90 mA' },
    { ref: 'C1', type: 'CP', value: '1000µ', ic: '0', mpn: 'Electrolytic 1000 µF 16 V', fp: 'Capacitor_THT:CP_Radial_D10.0mm_P5.00mm' },
    { ref: 'SW2', type: 'PUSH', mpn: 'TS-1187A-B-A-B', desc: 'DISCHARGE (held from 1 s in the simulation)' },
    { ref: 'R2', type: 'R', value: '330', mpn: 'CFR-25JB-52-330R' },
    { ref: 'D1', type: 'LED', value: 'red' },
  ],
  nets: { VCC: ['J1.+', 'SW1.1'], CH: ['SW1.2', 'R1.1'], CAP: ['R1.2', 'C1.+', 'SW2.1'], DIS: ['SW2.2', 'R2.1'], LED_A: ['R2.2', 'D1.A'], GND: ['J1.-', 'C1.-', 'D1.K'] },
  explain: [
    `Charging a capacitor moves charge Q = C · V onto it — here 1000 µF × 9 V = 9 mC — and stores energy E = ½ · C · V² = ½ × 1000 µF × (9 V)² ≈ ${(0.5 * CE.c * CE.v * CE.v * 1000).toFixed(1)} mJ. The ½ is there because the first charge goes on at 0 V and the last at 9 V: on average each coulomb was lifted through half the final voltage.`,
    `The battery, though, delivered all 9 mC at the full 9 V: Q · V = ${(CE.c * CE.v * CE.v * 1000).toFixed(0)} mJ. The other half was turned into heat in R1 while charging — exactly half, whatever the value of R1 (a smaller R1 just does it faster, τ = R1 · C = 0.1 s here). Charging a capacitor from a fixed voltage through a resistor is never more than 50 % efficient.`,
    'Press DISCHARGE and the stored energy drives the LED through R2: about 22 mA at first, falling as the capacitor empties (τ ≈ R2 · C = 0.33 s, stretched as the LED’s voltage approaches its knee). The LED glows brightly and fades out in a second or so, and C1 is left at about 1.7 V, where the LED stops conducting — the last ½ · C · (1.7 V)² ≈ 1.4 mJ stays behind.',
    'Energy goes with the square of the voltage: the same capacitor at 18 V would hold four times as much. That is why camera flashes charge their capacitors to 300 V, and why a big charged capacitor deserves respect — always discharge one through a resistor, never with a screwdriver.',
  ],
  probes: [{ name: 'cap', net: 'CAP' }],
  analysis: { tstop: '3', points: 1500, currents: ['R1', 'R2'], events: [{ t: 0.1, part: 'SW1', state: { pressed: true } }, { t: 0.8, part: 'SW1', state: { pressed: false } }, { t: 1, part: 'SW2', state: { pressed: true } }] },
  expect: [
    { what: 'max', probe: 'cap', value: CE.v * (1 - Math.exp(-0.7 / (CE.r1 * CE.c))), tol: 0.01, from: 0, why: 'charged for 7 τ: 9 V' },
    { what: 'imax', probe: 'R2', value: 0.0216, tol: 0.08, from: 0, why: '(9 − 1.9) V / 330 Ω when the discharge starts' },
    { what: 'final', probe: 'cap', value: 1.75, abs: 0.25, why: 'the LED stops conducting near its knee' },
  ],
  schematic: { J1: [0, 0, 1], SW1: [4, -2, 0], R1: [9, -2, 0], C1: [12, 1, 1], SW2: [16, -2, 0], R2: [20, 1, 1], D1: [20, 6, 1] },
  breadboard: { parts: { J1: ['T+3', 'T-3'], SW1: 'e10', R1: ['a12', 'a18'], C1: ['b18', 'T-19'], SW2: 'e20', R2: ['a22', 'a27'], D1: ['T-28', 'b27'] }, rails: { 'T+': 'VCC', 'T-': 'GND' } },
  stripboard: { size: [20, 7], parts: { J1: ['A1', 'G1'], SW1: 'A3', R1: ['C6', 'D6'], C1: ['D8', 'G8'], SW2: 'D11', R2: ['F14', 'E14'], D1: ['G17', 'E17'] } },
  pcb: { size: [54.61, 25.4], parts: { J1: [3.81, 6.35, 0], SW1: [8.89, 3.81, 0], R1: [19.05, 3.81, 0], C1: [24.13, 15.24, 0], SW2: [33.02, 3.81, 0], R2: [41.91, 15.24, 0], D1: [48.26, 6.35, 270] } },
});

// a potentiometer as an adjustable divider, and what a load does to it
CL.add({
  id: 'pot-divider',
  group: 'basics',
  title: 'Potentiometer as a voltage divider',
  summary: 'A 10 kΩ pot turns 9 V into anything from 0 to 9 V — until a 1 kΩ load drags the 4.5 V setting down to 1.3 V.',
  tags: ['potentiometer', 'voltage divider', 'trimmer', 'loading', 'thevenin', 'beginner'],
  level: 1,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9V battery', sim: { dc: 9 } },
    { ref: 'RV1', type: 'POT', value: '10k', pos: 0.25, mpn: '3296W-1-103LF', desc: 'turned to 25 %, 75 %, then 50 % in the simulation' },
    { ref: 'J2', type: 'CONN', pins: ['OUT', 'GND'], value: 'Output', desc: 'to a multimeter (10 MΩ)', sim: { r: '10meg' } },
    { ref: 'SW1', type: 'PUSH', mpn: 'TS-1187A-B-A-B', desc: 'connects the 1 kΩ load (pressed at 3 s)' },
    { ref: 'R1', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K', desc: 'a load' },
  ],
  nets: { VCC: ['J1.+', 'RV1.3'], OUT: ['RV1.W', 'J2.OUT', 'SW1.1'], LOAD: ['SW1.2', 'R1.1'], GND: ['J1.-', 'RV1.1', 'J2.GND', 'R1.2'] },
  explain: [
    'A potentiometer is one resistive track with a sliding contact, the wiper. The track (10 kΩ) sits across the supply; the wiper divides it into two resistors that always add up to 10 kΩ. At a fraction x of the way from the grounded end, Vout = 9 V · x: 2.25 V at 25 %, 6.75 V at 75 %, 4.5 V in the middle. That is the voltage divider of the first circuit, made adjustable — it is how a volume knob or a trimmer setting a threshold works.',
    'Now press the button to hang a 1 kΩ load on the output. At the middle setting the lower half of the track (5 kΩ) is in parallel with the load: 5 kΩ ∥ 1 kΩ = 833 Ω, and the output falls to 9 V · 833 / (5000 + 833) ≈ 1.29 V. The pot’s output resistance (the two halves in parallel, 2.5 kΩ at mid-travel) is far too high to drive a 1 kΩ load.',
    'The rule: a divider drives a load faithfully only when the load is at least ten times its output resistance. To feed something hungrier, buffer the wiper with an op-amp follower or an emitter follower, or use a regulator. Also keep the current through the track in mind: 9 V across 10 kΩ is 0.9 mA, fine for a small trimmer, but turning a low-value pot to one end with a load on it can push the whole load current through a few turns of track and burn it.',
  ],
  probes: [{ name: 'out', net: 'OUT' }],
  analysis: {
    tstop: '4', points: 400,
    events: [{ t: 1, part: 'RV1', state: { pos: 0.75 } }, { t: 2, part: 'RV1', state: { pos: 0.5 } }, { t: 3, part: 'SW1', state: { pressed: true } }],
  },
  expect: [
    { what: 'dc', probe: 'out', value: 2.25, tol: 0.01, why: '9 V × 25 %' },
    { what: 'max', probe: 'out', value: 6.75, tol: 0.01, from: 0, why: '9 V × 75 %' },
    { what: 'final', probe: 'out', value: 9 * (5000 * 1000 / 6000) / (5000 + 5000 * 1000 / 6000), tol: 0.01, why: '9 V · (5k ∥ 1k) / (5k + 5k ∥ 1k)' },
  ],
  schematic: { J1: [0, 0, 1], J2: [3, 3, 1], RV1: [8, 0, 3], SW1: [6, 4, 1], R1: [6, 9, 1] },
  breadboard: { parts: { J1: ['T+3', 'T-3'], RV1: ['c12', 'c13', 'c14'], J2: ['a13', 'T-15'], SW1: 'e17', R1: ['a19', 'T-21'] }, rails: { 'T+': 'VCC', 'T-': 'GND' } },
  stripboard: { size: [14, 5], parts: { J1: ['A1', 'C1'], RV1: ['C4', 'B4', 'A4'], J2: ['B7', 'C7'], SW1: 'B9', R1: ['D13', 'C13'] } },
  pcb: { size: [38.1, 22.86], parts: { J1: [3.81, 6.35, 0], RV1: [10.16, 8.89, 0], J2: [20.32, 6.35, 0], SW1: [24.13, 3.81, 0], R1: [34.29, 3.81, 270] } },
});
})(typeof self !== 'undefined' ? self : this);

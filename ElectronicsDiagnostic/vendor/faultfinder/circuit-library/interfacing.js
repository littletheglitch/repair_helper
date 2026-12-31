// Circuit library group: interfacing — getting signals safely between a microcontroller and the world.
(function (root) {
'use strict';
const CL = typeof module !== 'undefined' && module.exports ? require('../circuit-library-core.js') : root.CircuitLibrary;
CL.group({ id: 'interfacing', title: 'Interfacing', order: 10, about: 'Between a microcontroller and the world: level shifting, relays, optocouplers, buttons, load switches and 4–20 mA loops.' });

// a 2N7000 in TO-92: pins S G D (pad 1 is the source)
const n7000 = ref => ({ ref, type: 'NMOS', value: '2N7000', mpn: '2N7000', pins: ['S', 'G', 'D'], fp: 'Package_TO_SOT_THT:TO-92_Inline_Wide', vth: '2.1', kp: '0.1' });

// ------------------------------------------------------------------ bidirectional level shifter
CL.add({
  id: 'level-shifter-mosfet',
  group: 'interfacing',
  title: 'Bidirectional 3.3 V ↔ 5 V level shifter (one MOSFET)',
  summary: 'The BSS138 / 2N7000 trick from Philips’ I²C note: one N-MOSFET and two pull-ups pass a low level both ways between 3.3 V and 5 V logic.',
  tags: ['level shifter', 'logic level', 'i2c', 'bss138', '2n7000', 'mosfet', '3.3v', '5v', 'open drain'],
  level: 3,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '5V supply', desc: 'the 5 V side’s supply', sim: { dc: 5 } },
    { ref: 'J2', type: 'CONN', pins: ['+', '-'], value: '3.3V supply', desc: 'the 3.3 V side’s supply', sim: { dc: 3.3 } },
    n7000('Q1'),
    { ref: 'R1', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: '3.3 V pull-up' },
    { ref: 'R2', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: '5 V pull-up' },
    { ref: 'SW1', type: 'PUSH', value: 'LV device', desc: 'stands for the 3.3 V device’s open-drain output pulling the line low' },
    { ref: 'SW2', type: 'PUSH', value: 'HV device', desc: 'stands for the 5 V device’s open-drain output pulling the line low' },
  ],
  nets: {
    V5: ['J1.+', 'R2.1'], V3: ['J2.+', 'R1.1', 'Q1.G'], LV: ['R1.2', 'Q1.S', 'SW1.1'], HV: ['R2.2', 'Q1.D', 'SW2.1'],
    GND: ['J1.-', 'J2.-', 'SW1.2', 'SW2.2'],
  },
  netRoles: { V5: 'supply', V3: 'supply' },
  explain: [
    'The MOSFET’s gate is tied to the 3.3 V supply, its source to the 3.3 V side of the line (LV) and its drain to the 5 V side (HV); each side has its own pull-up. Both sides are open-drain, as on I²C: a device only ever pulls the line low, and the pull-ups make the highs.',
    'Nobody pulling: LV is at 3.3 V, so the gate–source voltage is 0 and the MOSFET is off. HV is pulled up to 5 V by R2 and LV to 3.3 V by R1 — each side sees its own logic high.',
    'The 3.3 V side pulls low (SW1): the source falls to 0 V, V_GS becomes 3.3 V, the MOSFET turns on and pulls HV low too. The 5 V side pulls low (SW2): the drain falls; first the MOSFET’s body diode (drain to source) drags LV down to about 0.7 V, which already gives V_GS ≈ 2.6 V, and then the channel turns on and pulls LV all the way down. Either side pulling low pulls both low, and neither side ever sees more than its own supply.',
    'Use a MOSFET with a low threshold: the BSS138 (SMD, V_th ≈ 1.3 V) is the usual choice; the through-hole 2N7000 or BS170 (V_th ≈ 2.1 V) works at 3.3 V but with less margin. The pull-ups set the speed: 10 kΩ is fine to about 100 kHz; use 2.2–4.7 kΩ for 400 kHz I²C. In the simulation press SW1, then SW2: the timeline presses SW2 from 1 to 2 ms and SW1 from 3 to 4 ms.',
  ],
  probes: [{ name: 'lv', net: 'LV', at: 'R1.2' }, { name: 'hv', net: 'HV', at: 'R2.2' }],
  analysis: { tstop: '5m', points: 2500, events: [{ t: 1e-3, part: 'SW2', state: { pressed: true } }, { t: 2e-3, part: 'SW2', state: { pressed: false } }, { t: 3e-3, part: 'SW1', state: { pressed: true } }, { t: 4e-3, part: 'SW1', state: { pressed: false } }] },
  expect: [
    { what: 'dc', probe: 'lv', value: 3.3, tol: 0.01, why: 'idle: LV pulled up to 3.3 V' },
    { what: 'dc', probe: 'hv', value: 5, tol: 0.01, why: 'idle: HV pulled up to 5 V' },
    { what: 'min', probe: 'hv', value: 0.05, abs: 0.1, from: 0.5, why: '3.3 V → 5 V: SW1 pulls LV low (3–4 ms) and HV follows' },
    { what: 'duty', probe: 'lv', value: 0.6, abs: 0.02, from: 0, why: '5 V → 3.3 V: LV is low while either side pulls (2 ms of 5)' },
    { what: 'duty', probe: 'hv', value: 0.6, abs: 0.02, from: 0, why: 'and so is HV' },
  ],
  schematic: { J2: [-2, -4, 1], R1: [4, -3, 1], SW1: [2, 3, 1], Q1: [8, 0, 1], R2: [12, -3, 1], SW2: [14, 3, 1], J1: [18, -4, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], J2: ['B+3', 'B-3'], SW1: 'e10', R1: ['B+13', 'j15'], Q1: ['f15', 'f16', 'f17'], R2: ['T+19', 'a20'], SW2: 'e20' },
    rails: { 'T+': 'V5', 'T-': 'GND', 'B+': 'V3', 'B-': 'GND' },
  },
  stripboard: { size: [16, 9], parts: { J1: ['A1', 'I1'], J2: ['B16', 'I16'], SW1: 'D3', R1: ['B6', 'D6'], Q1: ['D8', 'E8', 'F8'], R2: ['A11', 'F11'], SW2: 'F12' } },
  pcb: { size: [38.1, 30.48], title: 'Level shifter 3.3 V - 5 V', parts: { J1: [34.29, 3.81, 0], J2: [3.81, 3.81, 0], R1: [8.89, 3.81, 270], SW1: [3.81, 17.78, 0], Q1: [16.51, 11.43, 0], R2: [27.94, 3.81, 270], SW2: [27.94, 17.78, 0] } },
});

// ------------------------------------------------------------------ relay driver
CL.add({
  id: 'relay-driver',
  group: 'interfacing',
  title: 'Relay driver with flyback diode',
  summary: 'A 3.3 V pin switches a 5 V relay through a 2N3904; a 1N4148 across the coil clamps the turn-off spike to 5.8 V.',
  tags: ['relay', 'relay driver', 'flyback diode', 'inductive kick', '2n3904', 'srd-05vdc', 'gpio'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '5V supply', sim: { dc: 5 } },
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Logic input', desc: '3.3 V GPIO pin (simulated as a 25 Hz square wave)', sim: { pulse: { v1: 0, v2: 3.3, td: '2m', tr: '10µ', tf: '10µ', pw: '20m', per: '40m' } } },
    { ref: 'R1', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K' },
    { ref: 'R2', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K' },
    { ref: 'Q1', type: 'NPN', value: '2N3904', mpn: '2N3904BU' },
    { ref: 'D1', type: 'D', value: '1N4148', mpn: '1N4148', lcsc: 'C402212', fp: 'Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal', desc: 'flyback diode' },
    { ref: 'K1', type: 'RELAY', value: 'SRD-05VDC-SL-C', mpn: 'SRD-05VDC-SL-C', lcsc: 'C35449', vcoil: 5, rcoil: 70, lcoil: '20m' },
    { ref: 'R3', type: 'R', value: '470', mpn: 'CFR-25JB-52-470R' },
    { ref: 'R4', type: 'R', value: '470', mpn: 'CFR-25JB-52-470R' },
    { ref: 'D2', type: 'LED', value: 'red', desc: 'on: contact NO closed' },
    { ref: 'D3', type: 'LED', value: 'green', desc: 'on: contact NC closed' },
  ],
  nets: {
    V5: ['J1.+', 'K1.L1', 'D1.K', 'R3.1', 'R4.1'], IN: ['J2.IN', 'R1.1'], BASE: ['R1.2', 'R2.1', 'Q1.B'], COIL: ['K1.L2', 'D1.A', 'Q1.C'],
    LNO: ['R3.2', 'D2.A'], NO: ['D2.K', 'K1.NO'], LNC: ['R4.2', 'D3.A'], NC: ['D3.K', 'K1.NC'],
    GND: ['J1.-', 'J2.GND', 'Q1.E', 'R2.2', 'K1.COM'],
  },
  netRoles: { V5: 'supply' },
  explain: [
    'A small 5 V relay such as the SRD-05VDC has a 70 Ω coil: it needs 5 V / 70 Ω ≈ 71 mA, ten times what a microcontroller pin can give. Q1 switches it. With the input at 3.3 V, R1 lets (3.3 − 0.7) / 1 kΩ ≈ 2.6 mA into the base, which saturates the transistor for 71 mA (a forced β of about 27; the 2N3904 manages 200 mA). R2 keeps the transistor off while the pin floats during reset.',
    'The coil is an inductor (about 20 mH here). When Q1 turns off, the coil current cannot stop at once; with nowhere to go it would drive the collector to hundreds of volts and break the transistor down. D1, across the coil and normally reverse-biased, gives the current a path: it circulates through the diode and dies away in a few hundred microseconds, and the collector rises only one diode drop above the supply, about 5.8 V. Watch the collector in the simulation, and D1’s current — the full 71 mA at the moment of turn-off.',
    'The diode makes the relay release more slowly, because the current decays through it gently. Where release time matters, put a zener (or a resistor) in series with D1: the clamp voltage rises and the energy is dumped faster.',
    'Here the contacts switch two indicator LEDs: COM is grounded, and each LED runs from the 5 V rail through its resistor to one contact — red lights when the normally-open contact (NO) closes, green while the normally-closed one (NC) is closed. In a real project COM, NO and NC go to a screw terminal and switch a separate load; the SRD-05VDC is rated for 10 A at 250 V AC, but keep mains wiring well away from the low-voltage side and use a board designed for it. On a breadboard, use a relay module or bend the relay’s pins: they are not on the 0.1″ grid.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'collector', net: 'COIL', at: 'D1.A' }],
  analysis: { tstop: '80m', points: 8000, currents: ['K1', 'D1', 'D2', 'D3'] },
  expect: [
    { what: 'imax', probe: 'K1', value: 0.0700, tol: 0.03, why: 'coil current (5 − 0.1) / 70 Ω' },
    { what: 'imax', probe: 'D1', value: 0.0700, tol: 0.05, why: 'at turn-off the coil current flows on through the flyback diode' },
    { what: 'max', probe: 'collector', value: 5.8, abs: 0.25, from: 0, why: 'clamped to one diode drop above the supply' },
    { what: 'min', probe: 'collector', value: 0.05, abs: 0.15, from: 0, why: 'Q1 saturated' },
    { what: 'imax', probe: 'D2', value: (5 - 1.9) / 470, tol: 0.08, why: 'relay on: NO closes, red LED lit' },
    { what: 'imax', probe: 'D3', value: (5 - 2.1) / 470, tol: 0.08, why: 'relay off: NC closed, green LED lit' },
  ],
  schematic: { J1: [-4, -8, 1], D1: [4, -2, 3], K1: [10, -2, 0], J2: [-4, 6, 1], R1: [1, 4, 0], R2: [3, 7, 1], Q1: [7, 4, 0], D2: [16, -4, 2], R3: [19, -7, 1], D3: [17, 2, 2], R4: [22, -2, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], K1: ['e11', 'c10', 'c16', 'h16', 'h10'], D1: ['B+11', 'j10'], Q1: ['f8', 'f9', 'f10'], R1: ['g4', 'g9'], J2: ['j4', 'B-4'], R2: ['h9', 'B-7'], D2: ['b16', 'b20'], R3: ['T+21', 'a20'], D3: ['i16', 'i20'], R4: ['B+21', 'j20'] },
    rails: { 'T+': 'V5', 'T-': 'GND', 'B+': 'V5', 'B-': 'GND' },
  },
  stripboard: { size: [18, 12], parts: { J1: ['A1', 'L1'], D1: ['B3', 'H3'], K1: ['E5', 'B6', 'B11', 'H11', 'H6'], Q1: ['J8', 'I8', 'H8'], R1: ['I15', 'I10'], J2: ['I17', 'L17'], R2: ['I9', 'L9'], R3: ['A13', 'D13'], D2: ['B14', 'D14'], D3: ['H15', 'F15'], R4: ['A16', 'F16'] } },
  pcb: { size: [60.96, 35.56], parts: { J1: [3.81, 3.81, 0], J2: [3.81, 22.86, 0], R1: [8.89, 22.86, 0], R2: [8.89, 27.94, 0], Q1: [21.59, 22.86, 0], D1: [16.51, 3.81, 270], K1: [27.94, 11.43, 0], R3: [48.26, 3.81, 0], D2: [49.53, 11.43, 0], R4: [48.26, 20.32, 0], D3: [49.53, 27.94, 0] } },
});

// ------------------------------------------------------------------ opto-isolated input
CL.add({
  id: 'opto-isolated-input',
  group: 'interfacing',
  title: 'Opto-isolated 24 V input to 3.3 V logic',
  summary: 'A PC817 optocoupler reads a 24 V industrial signal into a 3.3 V microcontroller pin with no electrical connection between the two.',
  tags: ['optocoupler', 'opto-isolator', 'pc817', 'isolation', '24v', 'plc input', 'gpio'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '3.3V supply', desc: 'the microcontroller’s 3.3 V', sim: { dc: 3.3 } },
    { ref: 'J2', type: 'CONN', pins: ['IN', '0V'], value: '24V input', desc: 'a 24 V sensor or switch (simulated as 0 / 24 V at 50 Hz)', sim: { pulse: { v1: 0, v2: 24, td: '2m', tr: '50µ', tf: '50µ', pw: '10m', per: '20m' } } },
    { ref: 'J3', type: 'CONN', pins: ['OUT', 'GND'], value: 'To GPIO', desc: 'microcontroller input pin', sim: { r: '10meg' } },
    { ref: 'R1', type: 'R', value: '4.7k', mpn: 'CFR-25JB-52-4K7', desc: '½ W for continuous 30 V' },
    { ref: 'D1', type: 'D', value: '1N4148', mpn: '1N4148', lcsc: 'C402212', fp: 'Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal', desc: 'reverse protection' },
    { ref: 'U1', type: 'OPTO', value: 'PC817C', mpn: 'PC817C', lcsc: 'C3025068', ctr: 2 },
    { ref: 'R2', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'pull-up' },
  ],
  nets: {
    FIN: ['J2.IN', 'R1.1'], LEDA: ['R1.2', 'U1.A', 'D1.K'], F0V: ['J2.0V', 'U1.K', 'D1.A'],
    V3: ['J1.+', 'R2.1'], OUT: ['R2.2', 'U1.C', 'J3.OUT'], GND: ['J1.-', 'U1.E', 'J3.GND'],
  },
  netRoles: { V3: 'supply' },
  explain: [
    'An optocoupler is an LED and a phototransistor in one package, facing each other across a gap of clear plastic that stands off 5 kV. The input side lights the LED; the light turns on the transistor on the output side. Nothing conducts between the two sides, so the 24 V field wiring — long, noisy, sometimes miswired — has no path into the microcontroller.',
    'R1 sets the LED current: (24 − 1.2) / 4.7 kΩ ≈ 4.9 mA, comfortably inside the PC817’s 50 mA rating and enough for a clean output; it dissipates 0.11 W at 24 V (choose ½ W if the input can sit at 30 V). D1 across the LED protects it if the input is wired backwards — the LED itself only withstands 6 V in reverse.',
    'On the output, R2 pulls the pin up to 3.3 V. With the LED lit, the phototransistor sinks the 0.33 mA the pull-up needs — the PC817C has a current transfer ratio of at least 200 %, so 4.9 mA in could sink ten times more — and the pin reads low. The logic is inverted: input on, pin low. Use the microcontroller’s internal pull-up instead of R2 if you like.',
    'Note the two grounds: the field 0 V (F0V) and the logic ground (GND) are separate nets and must stay separate on the board. Phototransistors are slow (tens of microseconds to turn off with 10 kΩ); for faster signals use a smaller pull-up or a logic-output optocoupler such as the 6N137.',
  ],
  probes: [{ name: 'in', net: 'FIN' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '40m', points: 4000, currents: ['U1.D'] },
  expect: [
    { what: 'imax', probe: 'U1.D', value: (24 - 1.2) / 4700, tol: 0.05, why: 'LED current (24 − 1.2) / 4.7 kΩ' },
    { what: 'min', probe: 'out', value: 0.02, abs: 0.1, why: 'input on: the phototransistor pulls the pin low' },
    { what: 'max', probe: 'out', value: 3.3, tol: 0.01, why: 'input off: R2 pulls the pin up to 3.3 V' },
    { what: 'duty', probe: 'out', value: 0.5, abs: 0.02, from: 0, why: 'the output follows the input, inverted: low for 10 ms of every 20' },
  ],
  schematic: { J2: [-4, 1, 1], R1: [0, -1, 0], D1: [5, 3, 2], U1: [10, 0, 0], R2: [16, -4, 1], J1: [20, -6, 1], J3: [20, 1, 1] },
  breadboard: {
    parts: { J2: ['a9', 'a19'], R1: ['b9', 'b15'], D1: ['c15', 'c19'], U1: 'e15', R2: ['B+13', 'j15'], J3: ['h15', 'B-12'], J1: ['B+3', 'B-3'] },
    rails: { 'B+': 'V3', 'B-': 'GND' },
  },
  stripboard: { size: [21, 8], parts: { J2: ['B1', 'G1'], R1: ['B4', 'D4'], D1: ['D6', 'E6'], U1: 'D8', R2: ['H12', 'D12'], J3: ['D13', 'A13'], J1: ['H17', 'A17'] }, cuts: ['A9', 'A10', 'B9', 'B10', 'C9', 'C10', 'D9', 'D10', 'E9', 'E10', 'F9', 'F10', 'G9', 'G10', 'H9', 'H10'] },
  pcb: { size: [43.18, 25.4], parts: { J2: [3.81, 5.08, 0], R1: [7.62, 5.08, 0], D1: [10.16, 12.7, 0], U1: [20.32, 5.08, 0], R2: [31.75, 3.81, 270], J1: [39.37, 3.81, 0], J3: [39.37, 12.7, 0] } },
});

// ------------------------------------------------------------------ RC + Schmitt (555) debounce
CL.add({
  id: 'button-debounce-555',
  group: 'interfacing',
  title: 'Button debounce: RC filter and a 555 Schmitt trigger',
  summary: 'A bouncing push button, an RC filter and a CMOS 555 used as a Schmitt trigger give one clean edge per press.',
  tags: ['debounce', 'push button', 'schmitt trigger', '555', 'tlc555', 'rc filter', 'contact bounce', 'gpio'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '5V supply', sim: { dc: 5 } },
    { ref: 'J2', type: 'CONN', pins: ['OUT', 'GND'], value: 'To GPIO', desc: 'microcontroller input or counter', sim: { r: '10meg' } },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'pull-up, sets the release time' },
    { ref: 'C1', type: 'C', value: '1µ', mpn: 'Film 1 µF 63 V' },
    { ref: 'R2', type: 'R', value: '100', mpn: 'CFR-25JB-52-100R', desc: 'limits the discharge current' },
    { ref: 'SW1', type: 'PUSH', value: 'Button' },
    { ref: 'U1', type: 'NE555', value: 'TLC555', mpn: 'TLC555CP', nc: ['DIS'] },
    { ref: 'C2', type: 'C', value: '10n', mpn: 'Ceramic 10 nF', desc: 'control-voltage decoupling' },
    { ref: 'C3', type: 'C', value: '100n', mpn: 'FG18X7R1H104KNT06', desc: 'supply decoupling' },
    { ref: 'R3', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K' },
    { ref: 'D1', type: 'LED', value: 'green' },
  ],
  nets: {
    VCC: ['J1.+', 'R1.1', 'U1.VCC', 'U1.RESET', 'C3.1'], RC: ['R1.2', 'C1.1', 'R2.1', 'U1.TRIG', 'U1.THR'], SWN: ['R2.2', 'SW1.1'], CTRL: ['U1.CTRL', 'C2.1'],
    OUT: ['U1.OUT', 'J2.OUT', 'R3.1'], LEDA: ['R3.2', 'D1.A'],
    GND: ['J1.-', 'J2.GND', 'U1.GND', 'C1.2', 'SW1.2', 'C2.2', 'C3.2', 'D1.K'],
  },
  explain: [
    'A mechanical contact does not close once: it bounces, making and breaking for a millisecond or more. A microcontroller sampling it fast enough sees several presses. The fix in hardware is to slow the signal down and then square it up again.',
    'R1 and C1 are the slow part. Pressing the button discharges C1 through R2 in about R2 · C1 = 0.1 ms; letting go, R1 recharges it with a time constant of R1 · C1 = 10 ms. A bounce that opens the contact for half a millisecond lets C1 rise only about 5 % of the way — nowhere near a threshold — so the bounces are filtered out.',
    'The slowly rising voltage on C1 would make an ordinary logic input switch erratically on the way through its threshold. The 555 with trigger and threshold tied together is a Schmitt trigger: its output goes high when the input falls below ⅓ Vcc (1.67 V) and low only when it rises above ⅔ Vcc (3.33 V). Between the two it holds its state, so it switches once, cleanly. The output is inverted: high while the button is pressed. The CMOS TLC555 swings rail to rail and draws almost nothing; an NE555 works but its high output is only about 3.3 V on 5 V.',
    'In the simulation the button bounces three times when pressed (at 5 ms) and three times when released (at 30 ms). The output goes high once at the first contact and falls once, R1 · C1 · ln 3 ≈ 11 ms after the last bounce. A 74HC14 Schmitt inverter does the same job in a smaller part.',
  ],
  probes: [{ name: 'rc', net: 'RC', at: 'C1.1' }, { name: 'out', net: 'OUT', at: 'R3.1' }],
  analysis: {
    tstop: '60m', points: 6000,
    events: [[5, 1], [5.4, 0], [5.8, 1], [6.1, 0], [6.5, 1], [30, 0], [30.3, 1], [30.6, 0], [31, 1], [31.2, 0]].map(([t, p]) => ({ t: t * 1e-3, part: 'SW1', state: { pressed: !!p } })),
  },
  expect: [
    { what: 'duty', probe: 'out', value: (31.2 + 10 * Math.log(3) - 5) / 60, abs: 0.02, from: 0, why: 'one pulse: high from the first contact (5 ms) to 11 ms after the last bounce (31.2 ms)' },
    { what: 'max', probe: 'out', value: 4.88, tol: 0.02, from: 0, why: 'CMOS 555: high near the supply (its ≈ 40 Ω output carries the 3 mA LED current)' },
    { what: 'min', probe: 'out', value: 0, abs: 0.05, from: 0, why: 'and low at 0 V' },
    { what: 'final', probe: 'rc', value: 5 * (1 - Math.exp(-(60 - 31.2) / 10)), tol: 0.03, why: 'C1 recharging through R1 after the release' },
  ],
  schematic: { J1: [-6, -6, 1], C3: [-2, -6, 1], U1: [10, 0, 0], R1: [17, -3, 1], C1: [17, 4, 1], R2: [21, 1, 0], SW1: [23, 4, 1], C2: [14, 5, 1], R3: [3, 1, 2], D1: [-1, 3, 1], J2: [3, 6, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], U1: 'e20', C3: ['B+19', 'B-19'], R1: ['B+21', 'j22'], C1: ['i22', 'B-23'], SW1: 'e14', R2: ['h22', 'h14'], C2: ['g23', 'B-25'], R3: ['a22', 'a27'], D1: ['T-28', 'b27'], J2: ['d22', 'T-25'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VCC', 'B-': 'GND' },
  },
  stripboard: { size: [18, 10], parts: { J1: ['A13', 'J13'], C3: ['A16', 'B16'], C1: ['C5', 'B5'], R1: ['A6', 'C6'], U1: 'D8', R2: ['C13', 'H13'], SW1: 'H14', C2: ['G12', 'J12'], R3: ['F5', 'H5'], D1: ['J4', 'H4'], J2: ['F2', 'J2'] } },
  pcb: { size: [53.34, 30.48], parts: { J1: [3.81, 3.81, 0], C3: [8.89, 3.81, 0], U1: [20.32, 7.62, 0], R1: [30.48, 3.81, 0], C1: [33.02, 10.16, 0], R2: [30.48, 16.51, 0], SW1: [44.45, 15.24, 0], C2: [26.67, 22.86, 0], R3: [6.35, 12.7, 0], D1: [8.89, 20.32, 0], J2: [3.81, 20.32, 0] } },
});

// ------------------------------------------------------------------ pull-up and pull-down buttons
CL.add({
  id: 'button-pullup-pulldown',
  group: 'interfacing',
  title: 'Push buttons with pull-up and pull-down resistors',
  summary: 'The two ways to read a button: to ground with a pull-up (pressed = low) and to 3.3 V with a pull-down (pressed = high).',
  tags: ['push button', 'pull-up resistor', 'pull-down resistor', 'gpio', 'digital input', 'floating input'],
  level: 1,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '3.3V supply', desc: 'the microcontroller’s 3.3 V', sim: { dc: 3.3 } },
    { ref: 'J2', type: 'CONN', pins: ['IN1', 'GND'], value: 'GPIO 1', desc: 'microcontroller input (active low)', sim: { r: '10meg' } },
    { ref: 'J3', type: 'CONN', pins: ['IN2', 'GND'], value: 'GPIO 2', desc: 'microcontroller input (active high)', sim: { r: '10meg' } },
    { ref: 'SW1', type: 'PUSH', value: 'Button 1' },
    { ref: 'SW2', type: 'PUSH', value: 'Button 2' },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'pull-up' },
    { ref: 'R2', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'pull-down' },
    { ref: 'R3', type: 'R', value: '330', mpn: 'CFR-25JB-52-330R', desc: 'pin protection' },
    { ref: 'R4', type: 'R', value: '330', mpn: 'CFR-25JB-52-330R', desc: 'pin protection' },
  ],
  nets: {
    V3: ['J1.+', 'R1.1', 'SW2.1'], B1: ['R1.2', 'SW1.1', 'R3.1'], B2: ['SW2.2', 'R2.1', 'R4.1'], IN1: ['R3.2', 'J2.IN1'], IN2: ['R4.2', 'J3.IN2'],
    GND: ['J1.-', 'J2.GND', 'J3.GND', 'SW1.2', 'R2.2'],
  },
  netRoles: { V3: 'supply' },
  explain: [
    'A microcontroller input draws almost no current, so a pin connected only to an open button “floats”: it picks up hum and nearby signals and reads random highs and lows. A resistor to one rail gives it a definite level when the button is open, and the button overrides it when pressed.',
    'Button 1 has a pull-up: R1 holds the pin at 3.3 V, and pressing the button connects it to ground — pressed reads low (active low). R1 then carries 3.3 V / 10 kΩ = 0.33 mA, so it wastes almost nothing. Most microcontrollers have pull-ups built in (20–50 kΩ; INPUT_PULLUP on an Arduino), so this is the common way and needs only the button.',
    'Button 2 has a pull-down: R2 holds the pin at 0 V and the button connects it to 3.3 V — pressed reads high (active high). This reads more naturally but the button now carries the supply out to wherever it is mounted.',
    'R3 and R4 (330 Ω) are optional: they limit the current if the pin is accidentally set as an output, and with the pin’s capacitance they slow very fast edges from static. Neither circuit is debounced — see the debounce circuit for that, or do it in software by ignoring changes for 10–20 ms. In the simulation button 1 is pressed from 2 to 4 ms and button 2 from 6 to 8 ms.',
  ],
  probes: [{ name: 'in1', net: 'IN1' }, { name: 'in2', net: 'IN2' }],
  analysis: { tstop: '10m', points: 1000, currents: ['R1', 'R2'], events: [{ t: 2e-3, part: 'SW1', state: { pressed: true } }, { t: 4e-3, part: 'SW1', state: { pressed: false } }, { t: 6e-3, part: 'SW2', state: { pressed: true } }, { t: 8e-3, part: 'SW2', state: { pressed: false } }] },
  expect: [
    { what: 'dc', probe: 'in1', value: 3.3, tol: 0.01, why: 'button 1 open: pulled up, reads high' },
    { what: 'dc', probe: 'in2', value: 0, abs: 0.01, why: 'button 2 open: pulled down, reads low' },
    { what: 'min', probe: 'in1', value: 0, abs: 0.01, from: 0, why: 'button 1 pressed: low' },
    { what: 'max', probe: 'in2', value: 3.3, tol: 0.01, from: 0, why: 'button 2 pressed: high' },
    { what: 'imax', probe: 'R1', value: 3.3e-4, tol: 0.02, why: '3.3 V / 10 kΩ while pressed' },
  ],
  schematic: { J1: [-4, -4, 1], R1: [2, -3, 1], SW1: [2, 3, 1], R3: [6, 0, 0], J2: [10, 2, 1], SW2: [16, -3, 1], R2: [16, 3, 1], R4: [20, 0, 0], J3: [24, 2, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], R1: ['T+9', 'a10'], SW1: 'e10', R3: ['b10', 'b16'], J2: ['a16', 'T-17'], SW2: 'e22', R2: ['a24', 'T-25'], R4: ['b24', 'b29'], J3: ['a29', 'T-30'] },
    rails: { 'T+': 'V3', 'T-': 'GND' },
  },
  stripboard: { size: [24, 8], parts: { J1: ['A1', 'H1'], R1: ['A3', 'C3'], SW1: 'C5', R3: ['C9', 'C13'], J2: ['C14', 'H14'], SW2: 'A16', R2: ['C19', 'H19'], R4: ['C20', 'F20'], J3: ['F22', 'H22'] } },
  pcb: { size: [48.26, 30.48], parts: { J1: [3.81, 3.81, 0], R1: [8.89, 3.81, 0], SW1: [7.62, 12.7, 0], R3: [16.51, 21.59, 180], J2: [20.32, 12.7, 0], SW2: [27.94, 3.81, 0], R2: [27.94, 21.59, 0], R4: [30.48, 12.7, 0], J3: [44.45, 12.7, 0] } },
});

// ------------------------------------------------------------------ high-side MOSFET load switch
CL.add({
  id: 'mosfet-high-side-switch',
  group: 'interfacing',
  title: 'High-side load switch (P-MOSFET + logic-level driver)',
  summary: 'A 3.3 V pin switches the positive side of a 12 V, 0.5 A load: a 2N7000 with gate resistor and pull-down drives an IRF9540N.',
  tags: ['high side switch', 'load switch', 'p-channel mosfet', 'irf9540n', '2n7000', 'gate resistor', 'pull-down', 'gpio'],
  level: 3,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '12V supply', sim: { dc: 12 } },
    { ref: 'J2', type: 'CONN', pins: ['IN', 'GND'], value: 'Logic input', desc: '3.3 V GPIO pin (simulated as a square wave)', sim: { pulse: { v1: 0, v2: 3.3, td: '0.5m', tr: '10µ', tf: '10µ', pw: '1m', per: '2m' } } },
    { ref: 'J3', type: 'CONN', pins: ['+', '-'], value: 'Load', desc: '12 V load with its other side on ground (simulated as 24 Ω, 0.5 A)', sim: { r: '24' } },
    { ref: 'R1', type: 'R', value: '100', mpn: 'CFR-25JB-52-100R', desc: 'gate resistor' },
    { ref: 'R2', type: 'R', value: '100k', mpn: 'CFR-25JB-52-100K', desc: 'gate pull-down' },
    n7000('Q1'),
    { ref: 'R3', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'P-MOSFET gate pull-up' },
    { ref: 'R4', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K', desc: 'P-MOSFET gate resistor' },
    { ref: 'Q2', type: 'PMOS', value: 'IRF9540N', mpn: 'IRF9540NPBF', vth: '3', kp: '1.2' },
    { ref: 'D1', type: 'D', value: '1N4007', mpn: '1N4007', lcsc: 'C2985028', desc: 'flyback diode' },
  ],
  nets: {
    V12: ['J1.+', 'R3.1', 'Q2.S'], IN: ['J2.IN', 'R1.1'], G1: ['R1.2', 'R2.1', 'Q1.G'], D1N: ['Q1.D', 'R4.1'], PG: ['R4.2', 'R3.2', 'Q2.G'],
    OUT: ['Q2.D', 'J3.+', 'D1.K'],
    GND: ['J1.-', 'J2.GND', 'J3.-', 'Q1.S', 'R2.2', 'D1.A'],
  },
  netRoles: { V12: 'supply' },
  explain: [
    'A low-side switch (an N-MOSFET between the load and ground) is simpler, but sometimes the load must keep its ground connection — a sensor module, a pump sharing a ground with its controller, anything in a car — and then the switch goes in the positive lead. An N-MOSFET there would need its gate above 12 V, so a P-channel MOSFET is used: it conducts when its gate is pulled several volts below its source.',
    'Q2’s source is on the 12 V supply. R3 holds its gate at 12 V too, so V_GS = 0 and it is off. To turn it on, Q1 pulls the gate down through R4: the gate goes to about 1 V, V_GS ≈ −11 V, and the IRF9540N’s R_DS(on) of about 0.1 Ω drops only 50 mV at 0.5 A. A 12 V gate drive is within its ±20 V limit; on a 24 V supply put a 12 V zener from source to gate.',
    'Q1 is the logic-level part: a 2N7000 that a 3.3 V pin can turn on. R1 (100 Ω) is its gate resistor — it limits the pin’s current into the gate capacitance and damps ringing on long wires — and R2 (100 kΩ) is the pull-down that keeps everything off while the microcontroller boots with its pins floating. R4 limits the current through Q1 when it pulls on Q2’s gate charge.',
    'The P-MOSFET turns off more slowly than it turns on, because R3 (10 kΩ) has to charge its gate back up; use a smaller R3 or a push-pull driver for fast PWM. D1 catches the inductive kick of a motor or solenoid load at turn-off.',
  ],
  probes: [{ name: 'in', net: 'IN' }, { name: 'pgate', net: 'PG' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '4m', points: 2000, currents: ['J3'] },
  expect: [
    { what: 'imax', probe: 'J3', value: 0.498, tol: 0.03, why: 'load current about 12 V / 24 Ω' },
    { what: 'max', probe: 'out', value: 11.95, abs: 0.1, from: 0, why: 'on: only I · R_DS(on) is lost' },
    { what: 'min', probe: 'out', value: 0, abs: 0.05, from: 0, why: 'off: the load sits at 0 V' },
    { what: 'min', probe: 'pgate', value: 1, abs: 0.8, from: 0, why: 'on: Q1 pulls the P-MOSFET gate down to about 1 V' },
  ],
  schematic: { J1: [-4, -8, 1], R3: [10, -7, 1], Q2: [14, -4, 0], R4: [10, 0, 3], Q1: [10, 5, 0], R1: [4, 5, 0], R2: [6, 8, 1], J2: [-2, 7, 1], D1: [17, 0, 3], J3: [20, 0, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], J2: ['j10', 'B-10'], R1: ['i10', 'i15'], R2: ['j15', 'B-16'], Q1: ['f14', 'f15', 'f16'], R4: ['h16', 'h24'], Q2: ['c24', 'c25', 'c26'], R3: ['T+21', 'a24'], D1: ['b25', 'b30'], J3: ['a25', 'T-27'] },
    rails: { 'T+': 'V12', 'T-': 'GND', 'B-': 'GND' },
  },
  stripboard: { size: [18, 10], parts: { J1: ['A18', 'J18'], J2: ['G2', 'J2'], R1: ['G3', 'G7'], R2: ['G6', 'J6'], Q1: ['H8', 'G8', 'F8'], R4: ['F9', 'C9'], R3: ['A10', 'C10'], Q2: ['C12', 'B12', 'A12'], J3: ['B14', 'J14'], D1: ['B16', 'D16'] } },
  pcb: { size: [50.8, 30.48], title: 'High-side load switch', parts: { J1: [3.81, 3.81, 0], J2: [3.81, 17.78, 0], R1: [8.89, 17.78, 0], R2: [8.89, 22.86, 0], Q1: [21.59, 17.78, 0], R4: [21.59, 11.43, 0], R3: [17.78, 3.81, 0], Q2: [33.02, 7.62, 0], D1: [33.02, 20.32, 0], J3: [46.99, 8.89, 0] } },
});

// ------------------------------------------------------------------ 4–20 mA receiver
CL.add({
  id: '4-20ma-receiver',
  group: 'interfacing',
  title: '4–20 mA current-loop receiver',
  summary: 'A 249 Ω sense resistor turns a 4–20 mA loop into 1–5 V; a divider, a filter and an LM358 buffer give an ADC 0.66–3.3 V.',
  tags: ['4-20 ma', 'current loop', 'industrial sensor', 'sense resistor', 'op-amp buffer', 'lm358', 'adc'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '12V supply', desc: 'op-amp supply', sim: { dc: 12 } },
    { ref: 'J2', type: 'CONN', pins: ['+', '-'], value: '4-20mA loop', desc: 'a loop-powered transmitter and its 24 V supply (simulated as a loop stepping between 4 and 20 mA)', sim: { pulse: { v1: 0.004 * 249, v2: 0.020 * 249, td: '2m', tr: '100µ', tf: '100µ', pw: '10m', per: '20m' } } },
    { ref: 'J3', type: 'CONN', pins: ['OUT', 'GND'], value: 'To ADC', desc: 'microcontroller ADC input', sim: { r: '1meg' } },
    { ref: 'R1', type: 'R', value: '249', mpn: 'MFR-25FBF52-249R', desc: 'sense resistor, 1 % metal film' },
    { ref: 'R2', type: 'R', value: '100k', mpn: 'MFR-25FBF52-100K', desc: 'divider, 1 %' },
    { ref: 'R3', type: 'R', value: '200k', mpn: 'MFR-25FBF52-200K', desc: 'divider, 1 %' },
    { ref: 'C1', type: 'C', value: '10n', mpn: 'Film 10 nF 63 V', desc: 'noise filter' },
    { ref: 'U1', type: 'OPAMP2', value: 'LM358', mpn: 'LM358N', lcsc: 'C434570' },
    { ref: 'C2', type: 'C', value: '100n', mpn: 'FG18X7R1H104KNT06' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.V+', 'C2.1'], LOOP: ['J2.+', 'R1.1', 'R2.1'], DIV: ['R2.2', 'R3.1', 'C1.1', 'U1.INA+'], OUT: ['U1.OUTA', 'U1.INA-', 'J3.OUT'], UB: ['U1.INB-', 'U1.OUTB'],
    GND: ['J1.-', 'J2.-', 'J3.GND', 'R1.2', 'R3.2', 'C1.2', 'U1.V-', 'U1.INB+', 'C2.2'],
  },
  explain: [
    'Industrial sensors often send their reading as a current: 4 mA at the bottom of the range, 20 mA at the top. A current is the same at every point of the loop, so long cables, connector resistance and electrical noise do not change the reading, and a current of 0 means a broken wire — the “live zero” at 4 mA makes that detectable.',
    'The receiver is a resistor: 249 Ω (the nearest 1 % value to 250 Ω) turns 4–20 mA into 1.0–5.0 V. It dissipates at most 20 mA² × 249 Ω = 0.1 W. Its accuracy is the measurement’s accuracy, so use 1 % or better metal film.',
    'R2 and R3 scale 1–5 V to 0.66–3.32 V for a 3.3 V ADC; their 300 kΩ in parallel with the sense resistor costs only 0.08 %. C1 and the divider’s 67 kΩ make a 240 Hz low-pass filter against noise picked up on the loop. The LM358, a follower, gives the ADC a low-impedance source (an ADC’s sampling capacitor would otherwise disturb the high-impedance divider); its inputs and output work down to ground, which a 0.66 V signal needs.',
    'Check for faults in software: below about 3.6 mA (0.6 V) the loop is open or the sensor dead; above about 21 mA something is shorted. Above 20 mA the output exceeds 3.3 V — run the op-amp from 3.3 V with a rail-to-rail part (MCP6002) or add a clamp if the ADC pin cannot take that. The loop’s ground and the receiver’s ground are the same here; for isolation, use an isolated ADC or an isolated transmitter supply.',
  ],
  probes: [{ name: 'sense', net: 'LOOP' }, { name: 'out', net: 'OUT' }],
  analysis: { tstop: '40m', points: 4000, currents: ['R1'] },
  expect: [
    { what: 'imax', probe: 'R1', value: 0.020, tol: 0.01, why: '20 mA full scale through the sense resistor' },
    { what: 'imin', probe: 'R1', value: 0.004, tol: 0.01, why: '4 mA live zero' },
    { what: 'max', probe: 'out', value: 0.020 * 249 * 2 / 3, tol: 0.01, why: '20 mA → 4.98 V × ⅔ = 3.32 V' },
    { what: 'min', probe: 'out', value: 0.004 * 249 * 2 / 3, tol: 0.02, why: '4 mA → 1.0 V × ⅔ = 0.66 V' },
  ],
  schematic: { J1: [-6, -6, 1], C2: [-2, -6, 1], J2: [-6, 3, 1], R1: [0, 4, 1], R2: [4, 1, 0], R3: [7, 4, 1], C1: [11, 4, 1], U1A: [16, 0, 0], J3: [22, 2, 1], U1B: [28, -4, 0] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], J2: ['b14', 'T-11'], R1: ['a14', 'T-13'], R2: ['c14', 'c22'], R3: ['a22', 'T-23'], C1: ['d22', 'd18'], U1: 'e20', J3: ['a20', 'T-19'], C2: ['B+19', 'B-19'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VCC', 'B-': 'GND' },
  },
  stripboard: { size: [16, 10], parts: { J1: ['A14', 'J14'], C2: ['A12', 'B12'], J2: ['H2', 'J2'], R2: ['H3', 'F3'], R3: ['F5', 'J5'], C1: ['F7', 'J7'], R1: ['H11', 'J11'], J3: ['D6', 'J10'], U1: 'D9' } },
  pcb: { size: [45.72, 27.94], title: '4-20 mA loop receiver', parts: { J1: [3.81, 3.81, 0], C2: [8.89, 3.81, 0], J2: [3.81, 15.24, 0], R1: [8.89, 12.7, 270], R2: [12.7, 22.86, 0], R3: [29.21, 15.24, 270], C1: [33.02, 15.24, 270], U1: [17.78, 7.62, 0], J3: [41.91, 7.62, 0] }, labels: { R3: [25.4, 19.05] } },
});
})(typeof self !== 'undefined' ? self : this);

// Circuit library group: LEDs — lighting them, and what sets their current.
(function (root) {
'use strict';
const CL = typeof module !== 'undefined' && module.exports ? require('../circuit-library-core.js') : root.CircuitLibrary;
CL.group({ id: 'led', title: 'LEDs', order: 2, about: 'Light-emitting diodes: the series resistor that sets their current, constant-current drivers, colour mixing, PWM dimming and indicators.' });

CL.add({
  id: 'led-resistor',
  group: 'led',
  title: 'LED with a current-limiting resistor',
  summary: 'The first circuit: a 9 V battery, a 680 Ω resistor and a red LED at about 10 mA.',
  tags: ['led', 'resistor', 'ohms law', 'beginner'],
  level: 1,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9V battery', desc: 'PP3 battery clip or bench supply', sim: { dc: 9 } },
    { ref: 'R1', type: 'R', value: '680', mpn: 'CFR-25JB-52-680R' },
    { ref: 'D1', type: 'LED', value: 'red', mpn: 'Red 5 mm LED (Vf ≈ 1.9 V)' },
  ],
  nets: { VCC: ['J1.+', 'R1.1'], LED_A: ['R1.2', 'D1.A'], GND: ['D1.K', 'J1.-'] },
  explain: [
    'An LED is a diode: once its forward voltage is reached (about 1.9 V for red, 3 V for blue or white) its current rises steeply with any more voltage, so it needs something to set the current. Here that is the resistor: whatever voltage the LED does not drop appears across R1, and Ohm’s law gives the current.',
    'I = (V_supply − V_f) / R = (9 − 1.9) / 680 ≈ 10.4 mA — bright for an indicator and well inside a 5 mm LED’s 20 mA rating. For another current pick R = (V_supply − V_f) / I; for 5 V and 10 mA that is 310 Ω (use 330 Ω).',
    'The resistor dissipates I²R ≈ 74 mW, so a ¼ W part is plenty. The LED’s longer leg is the anode (+); the flat on its rim marks the cathode (−), which goes towards ground.',
  ],
  probes: [{ name: 'anode', net: 'LED_A' }],
  analysis: { tstop: '1m', points: 100 },
  expect: [
    { what: 'current', probe: 'R1', value: 0.0104, tol: 0.05, why: 'about 10 mA through the LED' },
    { what: 'dc', probe: 'anode', value: 1.9, tol: 0.05, why: 'the LED drops about 1.9 V' },
  ],
  schematic: { J1: [0, 0, 1], R1: [4, -2, 0], D1: [8, 0, 1] },
  breadboard: { parts: { J1: ['T+3', 'T-3'], R1: ['c10', 'c14'], D1: ['e15', 'e14'] }, rails: { 'T+': 'VCC', 'T-': 'GND' } },
  stripboard: { size: [10, 6], parts: { J1: ['A1', 'F1'], R1: ['A4', 'E4'], D1: ['F7', 'E7'] } },
  pcb: { size: [30.48, 15.24], parts: { J1: [3.81, 3.81, 0], R1: [8.89, 3.81, 0], D1: [25.4, 3.81, 180] } },
});

// A bench supply turned up from 9 V to 15 V and back, to show how the current depends (or not) on the supply.
const sweep = { pulse: { v1: 9, v2: 15, td: '1m', tr: '2m', tf: '2m', pw: '1m', per: '6m' } };

CL.add({
  id: 'led-rgb',
  group: 'led',
  title: 'RGB LED with three resistors',
  summary: 'A common-cathode RGB LED is three LEDs in one package; each colour gets its own resistor, sized for its forward voltage, ≈ 20 mA each.',
  tags: ['led', 'rgb', 'colour mixing', 'common cathode', 'resistor', 'forward voltage', 'beginner'],
  level: 1,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '5V supply', desc: 'USB or a microcontroller’s 5 V pin', sim: { dc: 5 } },
    { ref: 'R1', type: 'R', value: '150', mpn: 'CFR-25JB-52-150R', desc: 'red' },
    { ref: 'R2', type: 'R', value: '150', mpn: 'CFR-25JB-52-150R', desc: 'green' },
    { ref: 'R3', type: 'R', value: '100', mpn: 'CFR-25JB-52-100R', desc: 'blue' },
    { ref: 'D1', type: 'LED', value: 'red', desc: 'red die (or a separate red LED)' },
    { ref: 'D2', type: 'LED', value: 'green', desc: 'green die' },
    { ref: 'D3', type: 'LED', value: 'blue', desc: 'blue die' },
  ],
  nets: { VCC: ['J1.+', 'R1.1', 'R2.1', 'R3.1'], RED: ['R1.2', 'D1.A'], GRN: ['R2.2', 'D2.A'], BLU: ['R3.2', 'D3.A'], GND: ['J1.-', 'D1.K', 'D2.K', 'D3.K'] },
  explain: [
    'An RGB LED has a red, a green and a blue die under one lens, with four legs: one for each anode and one shared cathode (common cathode; the common-anode kind shares the anode and is driven from below). Electrically it is just three LEDs, so each one needs its own current-limiting resistor. One shared resistor would not work: the red die, with the lowest forward voltage, would take almost all the current and the blue one would barely light.',
    'The forward voltages differ: about 1.9 V for red, 2.1 V for green and 3.0 V for blue (and white). So for ≈ 20 mA from 5 V the resistors differ too: (5 − 1.9) / 150 Ω ≈ 21 mA, (5 − 2.1) / 150 Ω ≈ 19 mA, and (5 − 3.0) / 100 Ω = 20 mA. On a 3.3 V supply the blue die would get only (3.3 − 3.0) / R — too little to rely on — which is why RGB LEDs are usually run from 5 V.',
    'Equal currents do not give white: the eye is far more sensitive to green, and the dies differ in efficiency, so to mix a balanced white you would raise the red and blue resistors or lower the green. To mix any colour, a microcontroller drives each anode (or each cathode, through a transistor, for common anode) with PWM and sets the three brightnesses in software. The layouts here use three 5 mm LEDs; an RGB LED goes in the same holes with its long common leg to ground.',
  ],
  probes: [{ name: 'red', net: 'RED' }, { name: 'green', net: 'GRN' }, { name: 'blue', net: 'BLU' }],
  analysis: { tstop: '1m', points: 100 },
  expect: [
    { what: 'current', probe: 'R1', value: (5 - 1.9) / 150, tol: 0.05, why: 'red: (5 − 1.9) / 150 Ω' },
    { what: 'current', probe: 'R2', value: (5 - 2.1) / 150, tol: 0.05, why: 'green: (5 − 2.1) / 150 Ω' },
    { what: 'current', probe: 'R3', value: (5 - 3.0) / 100, tol: 0.05, why: 'blue: (5 − 3.0) / 100 Ω' },
  ],
  schematic: { J1: [-4, 0, 1], R1: [2, -3, 1], D1: [2, 3, 1], R2: [6, -3, 1], D2: [6, 3, 1], R3: [10, -3, 1], D3: [10, 3, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], R1: ['T+15', 'a15'], D1: ['c14', 'c15'], R2: ['T+21', 'a21'], D2: ['c20', 'c21'], R3: ['T+27', 'a27'], D3: ['c26', 'c27'] },
    rails: { 'T+': 'VCC', 'T-': 'GND' },
  },
  stripboard: { size: [12, 3], parts: { J1: ['A1', 'C1'], R1: ['A3', 'B3'], D1: ['C4', 'B4'], R2: ['A7', 'B7'], D2: ['C8', 'B8'], R3: ['A11', 'B11'], D3: ['C12', 'B12'] } },
  pcb: { size: [33.02, 33.02], title: 'RGB LED', parts: { J1: [3.81, 3.81, 0], R1: [8.89, 5.08, 0], D1: [27.94, 5.08, 180], R2: [8.89, 13.97, 0], D2: [27.94, 13.97, 180], R3: [8.89, 22.86, 0], D3: [27.94, 22.86, 180] } },
});

CL.add({
  id: 'led-constant-current',
  group: 'led',
  title: 'Two-transistor constant-current LED driver',
  summary: 'Two 2N3904s hold two white LEDs at Vbe / R_sense ≈ 20 mA whether the supply is 9 V or 15 V.',
  tags: ['led', 'constant current', 'current source', 'current regulator', 'transistor', 'bjt', '2n3904', 'sense resistor', 'white led'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9–15V supply', desc: 'any supply from 8 to 15 V (simulated as a bench supply turned from 9 V up to 15 V and back)', sim: sweep },
    { ref: 'R1', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'base feed' },
    { ref: 'R2', type: 'R', value: '33', mpn: 'CFR-25JB-52-33R', desc: 'current sense: I = Vbe / R2' },
    { ref: 'D1', type: 'LED', value: 'white' },
    { ref: 'D2', type: 'LED', value: 'white' },
    { ref: 'Q1', type: 'NPN', value: '2N3904', mpn: '2N3904BU', desc: 'pass transistor' },
    { ref: 'Q2', type: 'NPN', value: '2N3904', mpn: '2N3904BU', desc: 'sense transistor' },
  ],
  nets: { VIN: ['J1.+', 'R1.1', 'D1.A'], LK1: ['D1.K', 'D2.A'], COLL: ['D2.K', 'Q1.C'], B1: ['R1.2', 'Q1.B', 'Q2.C'], SENSE: ['Q1.E', 'R2.1', 'Q2.B'], GND: ['J1.-', 'R2.2', 'Q2.E'] },
  explain: [
    'A resistor sets an LED’s current only as well as the supply is steady: with a series resistor, a supply that rises from 9 V to 15 V more than doubles the current. Here the current is set by a transistor’s base–emitter voltage instead. R1 tries to turn Q1 fully on, and the LED current flows through Q1 and the small sense resistor R2. As soon as the voltage across R2 reaches about 0.66 V, Q2 starts to conduct and steals Q1’s base current, so Q1 cannot pass any more.',
    'The loop settles where R2 drops one Vbe: I = Vbe / R2 = 0.66 V / 33 Ω ≈ 20 mA, for any supply high enough to light the LEDs (two whites, 6.2 V, plus ≈ 1 V for Q1 and R2 — about 7.5 V). Vbe changes by only about 18 mV for each doubling of Q2’s current, so in the simulation the LED current moves by about 2 % while the supply goes from 9 to 15 V. To change the current, change R2: 0.66 V / I (33 Ω for 20 mA, 22 Ω for 30 mA, 6.8 Ω for 100 mA with a bigger Q1).',
    'The voltage that the LEDs do not need is dropped across Q1, so it gets warm: (15 − 6.2 − 0.7) V × 20 mA ≈ 0.16 W at 15 V, comfortable for a TO-92 (keep it under ≈ 0.4 W, or use a TO-220 such as a TIP31). The current also falls by about 0.3 % per °C as Vbe drops with temperature — good enough for LEDs, which is why this circuit is the classic cheap LED driver.',
  ],
  probes: [{ name: 'vin', net: 'VIN' }, { name: 'sense', net: 'SENSE' }, { name: 'collector', net: 'COLL' }],
  analysis: { tstop: '6m', points: 600, currents: ['R2'] },
  expect: [
    { what: 'current', probe: 'R2', value: 0.0199, tol: 0.04, why: 'Vbe / R2 at 9 V' },
    { what: 'imax', probe: 'R2', value: 0.0201, tol: 0.04, from: 0, why: 'at 15 V: almost the same' },
    { what: 'imin', probe: 'R2', value: 0.0199, tol: 0.04, from: 0, why: 'the current over the whole sweep stays within a few per cent' },
    { what: 'max', probe: 'vin', value: 15, tol: 0.01, from: 0, why: 'while the supply goes up to 15 V' },
  ],
  schematic: { J1: [-4, 2, 1], R1: [1, 0, 1], D1: [6, -6, 1], D2: [6, -1, 1], Q1: [6, 5, 0], Q2: [10, 10, 0], R2: [6, 12, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], Q2: ['e17', 'e18', 'e19'], Q1: ['e20', 'e21', 'e22'], R1: ['T+21', 'a21'], R2: ['d20', 'h20'], D2: ['c22', 'c24'], D1: ['b24', 'b26'] },
    rails: { 'T+': 'VIN', 'T-': 'GND', 'B-': 'GND' },
  },
  stripboard: { size: [14, 6], parts: { J1: ['A1', 'F1'], D1: ['B3', 'A3'], D2: ['C5', 'B5'], Q1: ['E8', 'D8', 'C8'], R1: ['A10', 'D10'], Q2: ['F11', 'E11', 'D11'], R2: ['E13', 'F13'] } },
  pcb: { size: [35.56, 27.94], title: 'LED CURRENT SOURCE', parts: { J1: [3.81, 3.81, 0], D1: [12.7, 3.81, 180], D2: [20.32, 3.81, 180], R1: [8.89, 12.7, 0], Q1: [25.4, 15.24, 90], Q2: [30.48, 20.32, 90], R2: [22.86, 20.32, 180] } },
});

CL.add({
  id: 'led-zener-current-source',
  group: 'led',
  title: 'LED current source with a zener reference',
  summary: 'A 5.1 V zener holds a 2N3904’s base steady, so its emitter resistor sets (5.1 − 0.7) / 220 Ω ≈ 20 mA through the LED from 9 to 15 V.',
  tags: ['led', 'constant current', 'current source', 'zener', 'reference', 'transistor', 'bjt', '2n3904', 'emitter resistor'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9–15V supply', desc: 'simulated as a bench supply turned from 9 V up to 15 V and back', sim: sweep },
    { ref: 'R1', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K', desc: 'zener bias' },
    { ref: 'D1', type: 'ZD', value: '5V1', bv: 5.1, mpn: 'BZX55C5V1', lcsc: 'C5158979', desc: '5.1 V zener, 0.5 W' },
    { ref: 'Q1', type: 'NPN', value: '2N3904', mpn: '2N3904BU' },
    { ref: 'R2', type: 'R', value: '220', mpn: 'CFR-25JB-52-220R', desc: 'sets the current' },
    { ref: 'D2', type: 'LED', value: 'green' },
  ],
  nets: { VIN: ['J1.+', 'R1.1', 'D2.A'], ZK: ['R1.2', 'D1.K', 'Q1.B'], LK: ['D2.K', 'Q1.C'], EM: ['Q1.E', 'R2.1'], GND: ['J1.-', 'D1.A', 'R2.2'] },
  explain: [
    'The zener diode D1 conducts in reverse once the voltage across it reaches 5.1 V and then holds it there, whatever current R1 feeds it (between ≈ 4 mA at 9 V and 10 mA at 15 V here). That fixes Q1’s base at 5.1 V. The emitter follows the base one Vbe lower (≈ 0.74 V at 20 mA), so R2 always has about 5.15 − 0.74 ≈ 4.4 V across it, and the emitter current is 4.4 V / 220 Ω ≈ 20 mA. The collector current is the same (less the 0.5 % that is base current), and the LED in the collector gets it — whatever its forward voltage and whatever the supply, as long as Q1 stays out of saturation.',
    'This is the same idea as the two-transistor driver, but with a bigger reference voltage: an error of 20 mV in Vbe (from temperature or from the supply) is 0.5 % of 4.4 V instead of 3 % of 0.66 V, so the current is steadier. The price is the 4.4 V lost across R2, so the supply must be at least V_LED + 4.4 V + ≈ 0.3 V — 6.8 V for one green LED. Pick R2 = (V_z − 0.7) / I for another current; a 2.5 V TL431 reference instead of the zener wastes less voltage and drifts less.',
    'A real 5.1 V zener is not perfectly stiff: it has a dynamic resistance of 10–30 Ω, so its voltage rises by about 0.1 V as its current goes from 4 to 10 mA, and the LED current by ≈ 2 %. Zeners near 5–6 V also have the smallest temperature drift, which is why a 5.1 V or 5.6 V one is the usual choice here.',
  ],
  probes: [{ name: 'vin', net: 'VIN' }, { name: 'base', net: 'ZK' }, { name: 'emitter', net: 'EM' }],
  analysis: { tstop: '6m', points: 600, currents: ['R2'] },
  expect: [
    { what: 'current', probe: 'R2', value: (5.13 - 0.74) / 220, tol: 0.03, why: '(V_z − Vbe) / R2 at 9 V' },
    { what: 'imax', probe: 'R2', value: (5.16 - 0.74) / 220, tol: 0.03, from: 0, why: 'at 15 V: almost the same' },
    { what: 'max', probe: 'base', value: 5.15, tol: 0.03, from: 0, why: 'the zener holds the base at ≈ 5.1 V' },
    { what: 'max', probe: 'vin', value: 15, tol: 0.01, from: 0, why: 'while the supply goes up to 15 V' },
  ],
  schematic: { J1: [-4, 1, 1], R1: [2, -3, 1], D1: [2, 4, 3], Q1: [7, 2, 0], D2: [7, -4, 1], R2: [7, 8, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], Q1: ['e20', 'e21', 'e22'], R1: ['T+21', 'a21'], D1: ['b21', 'b17'], R2: ['d20', 'h20'], D2: ['c22', 'c23'] },
    rails: { 'T+': 'VIN', 'T-': 'GND', 'B-': 'GND' },
  },
  stripboard: { size: [12, 5], parts: { J1: ['A1', 'E1'], D2: ['B4', 'A4'], Q1: ['D6', 'C6', 'B6'], R1: ['A8', 'C8'], D1: ['C9', 'E9'], R2: ['D11', 'E11'] } },
  pcb: { size: [33.02, 27.94], title: 'ZENER CURRENT SOURCE', parts: { J1: [3.81, 3.81, 0], D2: [12.7, 6.35, 0], R1: [8.89, 12.7, 0], Q1: [22.86, 16.51, 90], D1: [8.89, 17.78, 0], R2: [26.67, 10.16, 270] } },
});

const pwl = { r1: 1e3, rp: 100e3, c: 10e-9, vcc: 9, vd: 0.5, pos: 0.25 };
pwl.th = pos => (pwl.r1 + pos * pwl.rp) * pwl.c * Math.log((pwl.vcc - pwl.vd - pwl.vcc / 3) / (pwl.vcc - pwl.vd - 2 * pwl.vcc / 3));
pwl.tl = pos => ((1 - pos) * pwl.rp + 10) * pwl.c * Math.log((2 * pwl.vcc / 3 - pwl.vd) / (pwl.vcc / 3 - pwl.vd));
pwl.duty = pos => pwl.th(pos) / (pwl.th(pos) + pwl.tl(pos));
pwl.ion = (9 - 3.1 - 0.01) / 470;
CL.add({
  id: 'led-pwm-dimmer',
  group: 'led',
  title: 'PWM LED dimmer (555 + MOSFET)',
  summary: 'A 555 switches an LED through an IRLZ44N at ≈ 1.3 kHz; the pot sets the fraction of time it is on, and with it the brightness.',
  tags: ['led', 'pwm', 'dimmer', 'brightness', '555', 'ne555', 'mosfet', 'irlz44n', 'potentiometer', 'duty cycle'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9V battery', sim: { dc: 9 } },
    { ref: 'U1', type: 'NE555', value: 'NE555', mpn: 'NE555P' },
    { ref: 'R1', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K' },
    { ref: 'RV1', type: 'POT', value: '100k', pos: pwl.pos, mpn: '3296W-1-104LF', desc: 'brightness' },
    { ref: 'D1', type: 'D', value: '1N4148', mpn: '1N4148', lcsc: 'C402212', fp: 'Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal' },
    { ref: 'D2', type: 'D', value: '1N4148', mpn: '1N4148', lcsc: 'C402212', fp: 'Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal' },
    { ref: 'C1', type: 'C', value: '10n', mpn: 'Ceramic 10 nF', desc: 'timing capacitor' },
    { ref: 'C2', type: 'C', value: '10n', mpn: 'Ceramic 10 nF', desc: 'control-voltage decoupling' },
    { ref: 'C3', type: 'C', value: '100n', mpn: 'FG18X7R1H104KNT06', desc: 'supply decoupling' },
    { ref: 'Q1', type: 'NMOS', value: 'IRLZ44N', mpn: 'IRLZ44NPBF', vth: '1.8', kp: '15' },
    { ref: 'R2', type: 'R', value: '470', mpn: 'CFR-25JB-52-470R', desc: 'LED resistor' },
    { ref: 'D3', type: 'LED', value: 'white' },
  ],
  nets: {
    VCC: ['J1.+', 'U1.VCC', 'U1.RESET', 'R1.1', 'C3.1', 'R2.1'], DIS: ['R1.2', 'RV1.W', 'U1.DIS'], P1: ['RV1.1', 'D1.A'], P3: ['RV1.3', 'D2.K'],
    THR: ['D1.K', 'D2.A', 'U1.THR', 'U1.TRIG', 'C1.1'], CTRL: ['U1.CTRL', 'C2.1'], OUT: ['U1.OUT', 'Q1.G'], LED_A: ['R2.2', 'D3.A'], DRAIN: ['D3.K', 'Q1.D'],
    GND: ['J1.-', 'U1.GND', 'C1.2', 'C2.2', 'C3.2', 'Q1.S'],
  },
  explain: [
    'An LED cannot be dimmed smoothly by lowering its voltage: near its forward voltage the current — and the light — changes steeply and unevenly from one LED to the next. Pulse-width modulation dims it by switching the full current on and off faster than the eye can follow (here ≈ 1.3 kHz) and varying the fraction of each cycle it is on. The eye averages the light, so the brightness follows the duty cycle, and the colour stays the same because the LED always runs at its full current when on.',
    'The 555 is the same pot-and-two-diodes astable as the PWM motor controller: C1 charges through R1 and the pin-1 side of RV1 (through D1) and discharges through the pin-3 side (through D2) into pin 7, so the period stays nearly constant while the knob moves the duty cycle from about 1 % to 99 %. With the wiper a quarter of the way from pin 1 the LED is on ≈ 26 % of the time and averages ≈ 3.3 mA of its 12.5 mA.',
    'The 555 could drive one LED directly, but switching it with a logic-level MOSFET is how strips and arrays are done: the IRLZ44N takes amps, so the same circuit dims a 12 V LED strip in place of D3 and R2 (with the supply raised to 12 V). Perceived brightness is not linear — half the duty looks much brighter than half — which is why software dimmers use a gamma curve; a real knob for this circuit would be a logarithmic pot.',
  ],
  probes: [{ name: 'out', net: 'OUT' }, { name: 'cap', net: 'THR' }, { name: 'drain', net: 'DRAIN' }],
  analysis: { tstop: '6m', points: 6000, currents: ['R2'] },
  expect: [
    { what: 'duty', probe: 'out', value: pwl.duty(pwl.pos), abs: 0.03, from: 0.2, why: 'charging through R1 + ¼ of RV1, discharging through ¾ of it' },
    { what: 'freq', probe: 'out', value: 1 / (pwl.th(pwl.pos) + pwl.tl(pwl.pos)), tol: 0.06, from: 0.2, why: 'about 1.3 kHz: too fast to flicker' },
    { what: 'imax', probe: 'R2', value: pwl.ion, tol: 0.05, from: 0.2, why: 'LED current while on: (9 − 3.1) / 470 Ω' },
  ],
  schematic: { J1: [-14, -4, 1], C3: [17, -9, 1], U1: [4, 0, 0], R1: [12, -11, 1], RV1: [12, -5, 0], D1: [10, -1, 1], D2: [14, -1, 3], C1: [12, 5, 1], C2: [8, 8, 1], Q1: [-4, 6, 0], R2: [-4, -6, 1], D3: [-4, -1, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], C3: ['T+9', 'T-9'], U1: 'e20', R1: ['B+19', 'j21'], RV1: ['i25', 'i26', 'i27'], D1: ['g30', 'g25'], D2: ['h27', 'h30'], C1: ['j30', 'B-31'], C2: ['i23', 'B-24'], Q1: ['e16', 'e15', 'e14'], R2: ['T+11', 'a12'], D3: ['c15', 'c12'] },
    rails: { 'T+': 'VCC', 'T-': 'GND', 'B+': 'VCC', 'B-': 'GND' },
  },
  stripboard: {
    size: [24, 12],
    parts: { J1: ['A1', 'L1'], C3: ['A3', 'D3'], U1: 'D10', R1: ['A14', 'E14'], RV1: ['H16', 'I16', 'J16'], D1: ['F19', 'H19'], D2: ['J20', 'F20'], C1: ['F22', 'L22'], C2: ['G15', 'L15'], Q1: ['J4', 'K4', 'L4'], R2: ['A6', 'H6'], D3: ['K7', 'H7'] },
    links: [['E11', 'F12'], ['F5', 'J5']], cuts: ['E12', 'F11'],
  },
  pcb: { size: [48.26, 35.56], title: 'LED PWM DIMMER', parts: { J1: [3.81, 3.81, 0], C3: [11.43, 3.81, 0], U1: [21.59, 10.16, 0], R1: [41.91, 3.81, 180], RV1: [34.29, 11.43, 0], D1: [34.29, 22.86, 90], D2: [39.37, 15.24, 270], C1: [33.02, 29.21, 0], C2: [21.59, 25.4, 0], Q1: [6.35, 27.94, 0], R2: [3.81, 10.16, 270], D3: [8.89, 17.78, 90] } },
});

CL.add({
  id: 'led-battery-low',
  group: 'led',
  title: 'Battery-low indicator (zener + two transistors)',
  summary: 'A red LED lights when a 9 V battery falls below about 6.8 V: a 6.2 V zener and Q1 hold Q2 — and the LED — off while the battery is good.',
  tags: ['led', 'battery', 'low battery', 'indicator', 'zener', 'threshold', 'transistor', 'bjt', '2n3904', 'voltage monitor'],
  level: 2,
  parts: [
    { ref: 'J1', type: 'CONN', pins: ['+', '-'], value: '9V battery', desc: 'the battery being watched (simulated running down from 9 V to 6 V)', sim: { pulse: { v1: 9, v2: 6, td: '1m', tr: '8m', tf: '1m', pw: '10m', per: '40m' } } },
    { ref: 'D1', type: 'ZD', value: '6V2', bv: 6.2, mpn: 'BZX55C6V2', lcsc: 'C87836', desc: '6.2 V zener: sets the threshold' },
    { ref: 'R1', type: 'R', value: '1k', mpn: 'CFR-25JB-52-1K' },
    { ref: 'R2', type: 'R', value: '10k', mpn: 'CFR-25JB-52-10K', desc: 'holds Q1 off below the threshold' },
    { ref: 'Q1', type: 'NPN', value: '2N3904', mpn: '2N3904BU', desc: 'on while the battery is good' },
    { ref: 'R3', type: 'R', value: '47k', mpn: 'CFR-25JB-52-47K', desc: 'turns Q2 on' },
    { ref: 'Q2', type: 'NPN', value: '2N3904', mpn: '2N3904BU', desc: 'LED switch' },
    { ref: 'R4', type: 'R', value: '680', mpn: 'CFR-25JB-52-680R', desc: 'LED resistor' },
    { ref: 'D2', type: 'LED', value: 'red' },
  ],
  nets: {
    VBAT: ['J1.+', 'D1.K', 'R3.1', 'R4.1'], ZA: ['D1.A', 'R1.1'], B1: ['R1.2', 'R2.1', 'Q1.B'], B2: ['R3.2', 'Q1.C', 'Q2.B'], LED_A: ['R4.2', 'D2.A'], LK: ['D2.K', 'Q2.C'],
    GND: ['J1.-', 'R2.2', 'Q1.E', 'Q2.E'],
  },
  netRoles: { VBAT: 'supply' },
  explain: [
    'The zener D1 conducts only when the battery is more than 6.2 V above Q1’s base. While the battery is good, enough current flows through D1 and R1 to turn Q1 on, Q1 pulls Q2’s base to ground, and Q2 — with the LED in its collector — stays off. When the battery falls to about Vz + Vbe ≈ 6.8 V, the zener stops conducting, R2 turns Q1 off, R3 turns Q2 on, and the LED lights.',
    'Two transistors make the switch-over sharp: Q1 needs only a few microamps of base current to hold Q2 off (R3 feeds just 0.19 mA), so the LED goes from off to fully on within a few tens of millivolts rather than fading in. Watch the LED current in the simulation as the battery runs down: nothing until ≈ 6.8 V, then (6 − 1.9) / 680 Ω ≈ 6 mA. For another threshold change the zener: V_threshold ≈ V_z + 0.6 V (a 3.3 V zener for a 4 V Li-ion cell, with R4 reduced).',
    'While the battery is good the circuit draws only about 0.5 mA — the zener current and R3 — so it can stay connected. There is no hysteresis: a battery sitting right at the threshold, sagging under load, will make the LED flicker. Adding a resistor of a few hundred kΩ from Q2’s collector back to Q1’s base fixes that; a ready-made voltage supervisor (a TL431 or an MCP100) is the precise version.',
  ],
  probes: [{ name: 'vbat', net: 'VBAT' }, { name: 'q2 base', net: 'B2' }, { name: 'led k', net: 'LK' }],
  analysis: { tstop: '12m', points: 1200, currents: ['R4'] },
  expect: [
    { what: 'current', probe: 'R4', value: 0, abs: 2e-5, why: 'battery good (9 V): the LED is off' },
    { what: 'imax', probe: 'R4', value: (6 - 1.9 - 0.05) / 680, tol: 0.05, from: 0.9, why: 'battery flat (6 V): the LED is on' },
    { what: 'min', probe: 'vbat', value: 6, tol: 0.01, from: 0, why: 'the battery runs down to 6 V' },
  ],
  schematic: { J1: [-6, 2, 1], D1: [0, -2, 1], R1: [0, 4, 1], R2: [0, 10, 1], Q1: [5, 7, 0], R3: [5, -2, 1], Q2: [11, 7, 0], R4: [11, -6, 1], D2: [11, -1, 1] },
  breadboard: {
    parts: { J1: ['T+3', 'T-3'], D1: ['T+13', 'a14'], R1: ['c14', 'c18'], R2: ['d18', 'h18'], Q1: ['e17', 'e18', 'e19'], R3: ['T+21', 'a19'], Q2: ['e23', 'e22', 'e24'], R4: ['T+25', 'a26'], D2: ['c24', 'c26'] },
    rails: { 'T+': 'VBAT', 'T-': 'GND', 'B-': 'GND' },
  },
  stripboard: { size: [14, 7], parts: { J1: ['A1', 'D1'], D1: ['A3', 'B3'], R1: ['B4', 'C4'], R2: ['C5', 'D5'], Q1: ['D7', 'C7', 'E7'], R3: ['A9', 'E9'], Q2: ['D11', 'E11', 'F11'], R4: ['A12', 'G12'], D2: ['F13', 'G13'] } },
  pcb: { size: [40.64, 30.48], title: 'BATTERY LOW', parts: { J1: [3.81, 3.81, 0], D1: [7.62, 8.89, 0], R1: [6.35, 13.97, 0], R2: [6.35, 19.05, 0], Q1: [20.32, 19.05, 90], R3: [25.4, 3.81, 270], Q2: [30.48, 22.86, 90], R4: [35.56, 3.81, 270], D2: [30.48, 13.97, 90] } },
});
})(typeof self !== 'undefined' ? self : this);

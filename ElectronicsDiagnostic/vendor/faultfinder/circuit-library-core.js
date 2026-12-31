// Circuit library — the engine (no DOM). One description per circuit is the single source of truth: its parts
// (type, value, part number, footprint), its nets, where each part sits on the circuit-sim schematic, on an
// 830-point breadboard, on stripboard and on a 2-layer through-hole PCB, the explanation and the probes, and
// what the simulation should show. Everything else is derived from it and checked against it:
//
//  * schematic(c): the circuit-sim schematic — parts placed by hand, wires routed automatically on the grid
//    (A* that never lets two nets touch), ground symbols on ground pins, probes on the named nets.
//  * breadboard(c): parts on holes by hand, jumper wires added automatically (supply nets via the rails,
//    the rest strip to strip), coloured by net.
//  * stripboard(c): parts on holes by hand, track cuts and wire links added automatically.
//  * the PCB lives in circuit-library-pcb.js (footprints placed by hand, a Lee/A* maze router on two layers).
//  * *Connectivity(…): the netlist each layout really makes (strips + rails + jumpers; strips − cuts + links;
//    copper), compared with the circuit's own netlist by sameNets().
//  * simulate(c) / checks(c): the circuit run in circuit-sim's solver and its stated expectations tested.
//
// Group files in /tools/circuit-library/<group>.js call CircuitLibrary.group() and CircuitLibrary.add();
// /tools/circuit-library/index.js lists the group files. See /tools/circuit-library/README.md.
// Loaded in the browser as window.CircuitLibrary (after circuit-sim.js) and required in node by the tests.
(function (root) {
'use strict';
const isNode = typeof module !== 'undefined' && module.exports && typeof require === 'function';
const CS = (() => {
  if (isNode) return require('./circuit-sim.js');
  /* global EN, SIM, SCH */
  return { get EN() { return typeof EN !== 'undefined' ? EN : null; }, get SIM() { return typeof SIM !== 'undefined' ? SIM : null; }, get SCH() { return typeof SCH !== 'undefined' ? SCH : null; } };
})();

// ================================================================== part types
// pins: the part's pins in footprint pad order (pad n = pins[n-1]) unless `pads` maps a pin to several pads.
// sim(part) → circuit-sim units [{ unit: '' | 'A' | …, type, props, pins: [part pin for each circuit-sim pin] }].
// fp: default KiCad footprint. bb: how it sits on a breadboard (see BB_KINDS). sym: lib symbol shape.
const val = p => String(p.value ?? '');
const TYPES = {
  R: { label: 'Resistor', pins: ['1', '2'], sim: p => [{ type: 'R', props: { value: val(p) }, pins: ['1', '2'] }], fp: 'Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal', bb: 'axial', sym: 'R' },
  C: { label: 'Capacitor', pins: ['1', '2'], sim: p => [{ type: 'C', props: { value: val(p), ic: p.ic ?? '' }, pins: ['1', '2'] }], fp: 'Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm', bb: 'disc', sym: 'C' },
  CP: { label: 'Electrolytic capacitor', pins: ['+', '-'], sim: p => [{ type: 'C', props: { value: val(p), ic: p.ic ?? '' }, pins: ['+', '-'] }], fp: 'Capacitor_THT:CP_Radial_D5.0mm_P2.00mm', bb: 'can', sym: 'CP' },
  LED: { label: 'LED', pins: ['K', 'A'], sim: p => [{ type: 'LED', props: { color: p.color || val(p) || 'red' }, pins: ['A', 'K'] }], fp: 'LED_THT:LED_D5.0mm', bb: 'led', sym: 'LED' },
  D: { label: 'Diode', pins: ['K', 'A'], sim: p => [{ type: 'D', props: { is: p.is || '2.5n', nf: p.nf || '1.75' }, pins: ['A', 'K'] }], fp: 'Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal', bb: 'axial', sym: 'D' },
  ZD: { label: 'Zener diode', pins: ['K', 'A'], sim: p => [{ type: 'ZD', props: { bv: String(p.bv ?? parseFloat(val(p)) ?? 5.1) }, pins: ['A', 'K'] }], fp: 'Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal', bb: 'axial', sym: 'ZD' },
  NPN: { label: 'NPN transistor', pins: ['E', 'B', 'C'], sim: p => [{ type: 'NPN', props: { bf: p.bf || '200', is: p.is || '6.7f' }, pins: ['C', 'B', 'E'] }], fp: 'Package_TO_SOT_THT:TO-92_Inline_Wide', bb: 'to92', sym: 'NPN' },
  PNP: { label: 'PNP transistor', pins: ['E', 'B', 'C'], sim: p => [{ type: 'PNP', props: { bf: p.bf || '200', is: p.is || '6.7f' }, pins: ['C', 'B', 'E'] }], fp: 'Package_TO_SOT_THT:TO-92_Inline_Wide', bb: 'to92', sym: 'PNP' },
  NMOS: { label: 'N-channel MOSFET', pins: ['G', 'D', 'S'], sim: p => [{ type: 'NMOS', props: { vth: p.vth || '1.8', kp: p.kp || '15', lambda: p.lambda || '0.01' }, pins: ['D', 'G', 'S'] }], fp: 'Package_TO_SOT_THT:TO-220-3_Vertical', bb: 'to220', sym: 'NMOS' },
  PMOS: { label: 'P-channel MOSFET', pins: ['G', 'D', 'S'], sim: p => [{ type: 'PMOS', props: { vth: p.vth || '2', kp: p.kp || '5', lambda: p.lambda || '0.01' }, pins: ['D', 'G', 'S'] }], fp: 'Package_TO_SOT_THT:TO-220-3_Vertical', bb: 'to220', sym: 'PMOS' },
  POT: { label: 'Potentiometer', pins: ['1', 'W', '3'], sim: p => [{ type: 'POT', props: { value: val(p), pos: String(p.pos ?? 0.5) }, pins: ['1', 'W', '3'] }], fp: 'Potentiometer_THT:Potentiometer_Bourns_3296W_Vertical', bb: 'trimmer', sym: 'POT' },
  PUSH: { label: 'Push button', pins: ['1', '2'], pads: { 1: ['1', '1'], 2: ['2', '2'] }, sim: () => [{ type: 'PUSH', props: { pressed: 'false' }, pins: ['1', '2'] }], fp: 'Button_Switch_THT:SW_PUSH_6mm', bb: 'button', sym: 'PUSH' },
  NE555: { label: '555 timer', pins: ['GND', 'TRIG', 'OUT', 'RESET', 'CTRL', 'THR', 'DIS', 'VCC'], sim: p => [{ type: 'NE555', props: { variant: /tlc|7555|lmc/i.test(p.mpn || p.value || '') ? 'TLC555' : 'NE555' }, pins: ['GND', 'TRIG', 'OUT', 'RESET', 'CTRL', 'THR', 'DIS', 'VCC'] }], fp: 'Package_DIP:DIP-8_W7.62mm', bb: 'dip', sym: 'IC' },
  OPAMP2: { label: 'Dual op-amp', pins: ['OUTA', 'INA-', 'INA+', 'V-', 'INB+', 'INB-', 'OUTB', 'V+'],
    sim: p => ['A', 'B'].map(u => ({ unit: u, type: 'OA5', props: { model: /358/.test(p.mpn || p.value) ? 'LM358' : /072|TL07/.test(p.mpn || p.value) ? 'TL072' : /5532/.test(p.mpn || p.value) ? 'NE5532' : 'ideal' }, pins: [`IN${u}+`, `IN${u}-`, `OUT${u}`, 'V+', 'V-'] })),
    fp: 'Package_DIP:DIP-8_W7.62mm', bb: 'dip', sym: 'IC' },
  REG78: { label: '78xx regulator', pins: ['IN', 'GND', 'OUT'], sim: p => [{ type: 'REG78', props: { vout: String(p.vout ?? (+(String(p.mpn || p.value).match(/78(\d\d)/) || [0, 5])[1])) }, pins: ['IN', 'GND', 'OUT'] }], fp: 'Package_TO_SOT_THT:TO-220-3_Vertical', bb: 'to220', sym: 'REG' },
  LM317: { label: 'LM317 regulator', pins: ['ADJ', 'OUT', 'IN'], sim: () => [{ type: 'LM317', props: {}, pins: ['ADJ', 'OUT', 'IN'] }], fp: 'Package_TO_SOT_THT:TO-220-3_Vertical', bb: 'to220', sym: 'REG' },
  OPTO: { label: 'Optocoupler', pins: ['A', 'K', 'E', 'C'], sim: p => [{ type: 'OPTO', props: { ctr: String(p.ctr ?? 1) }, pins: ['A', 'K', 'E', 'C'] }], fp: 'Package_DIP:DIP-4_W7.62mm', bb: 'dip', sym: 'IC' },
  LM386: { label: 'LM386 audio amplifier', pins: ['GAIN1', 'IN-', 'IN+', 'GND', 'OUT', 'VS', 'BYP', 'GAIN8'], sim: p => [{ type: 'LM386', props: { gain: String(p.gain ?? 20) }, pins: ['GAIN1', 'IN-', 'IN+', 'GND', 'OUT', 'VS', 'BYP', 'GAIN8'] }], fp: 'Package_DIP:DIP-8_W7.62mm', bb: 'dip', sym: 'IC' },
  // 5 V SPDT relay (Songle SRD-05VDC-SL-C / Sanyou SRD): pads COM, coil, NO, NC, coil (KiCad Relay_SPDT_SANYOU_SRD_Series_Form_C).
  // Its pins are not on a 0.1" grid: on a breadboard or stripboard give one hole per pin (bent legs, or a relay module).
  RELAY: { label: 'Relay (SPDT)', pins: ['COM', 'L1', 'NO', 'NC', 'L2'], sim: p => [{ type: 'RELAY', props: { vcoil: String(p.vcoil ?? 5), rcoil: String(p.rcoil ?? 70), lcoil: String(p.lcoil ?? '20m') }, pins: ['L1', 'L2', 'COM', 'NO', 'NC'] }], fp: 'Relay_THT:Relay_SPDT_SANYOU_SRD_Series_Form_C', bb: 'dip', sym: 'RELAY' },
  // connectors that stand for the world outside: in the simulation they are sources or loads (part.sim)
  //   sim: { dc: 9 } a DC supply · { sine: { va, freq, vo } } a signal · { r: '8' } a load · { dual: 9 } ±9 V
  CONN: { label: 'Connector', pins: ['1', '2'], sim: connSim, fp: 'Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical', bb: 'leads', sym: 'CONN' },
};
function connSim(p) {
  const s = p.sim || {}, pins = p.pins || ['1', '2'];
  if (s.dual !== undefined) return [{ unit: 'P', type: 'V', props: { wave: 'dc', dc: String(s.dual) }, pins: [pins[0], pins[1]] }, { unit: 'N', type: 'V', props: { wave: 'dc', dc: String(s.dual) }, pins: [pins[1], pins[2]] }];
  if (s.dc !== undefined) return [{ type: 'V', props: { wave: 'dc', dc: String(s.dc) }, pins: [pins[0], pins[1]] }];
  if (s.sine) return [{ type: 'V', props: { wave: 'sine', vo: String(s.sine.vo ?? 0), va: String(s.sine.va ?? 1), freq: String(s.sine.freq ?? 1000), phase: '0', ac: '1' }, pins: [pins[0], pins[1]] }];
  if (s.pulse) return [{ type: 'V', props: { wave: 'pulse', v1: String(s.pulse.v1 ?? 0), v2: String(s.pulse.v2 ?? 5), td: String(s.pulse.td ?? 0), tr: String(s.pulse.tr ?? '1µ'), tf: String(s.pulse.tf ?? '1µ'), pw: String(s.pulse.pw ?? '1m'), per: String(s.pulse.per ?? '2m'), ac: '0' }, pins: [pins[0], pins[1]] }];
  if (s.r !== undefined) return [{ type: 'R', props: { value: String(s.r) }, pins: [pins[0], pins[1]] }];
  return [];
}
// An inductor, a light-dependent resistor and an NTC thermistor. The two sensors simulate as resistors at the
// light level (part.lux) or temperature (part.t, °C) the circuit states; a transient run can change them with
// analysis.events [{ t, part, state: { r } }] (circuit-sim's setPart takes { r } for any resistor).
const snum = (v, d) => { const x = CS.EN.parse(String(v ?? d)); return isFinite(x) ? x : CS.EN.parse(String(d)); };
/** LDR resistance (Ω): R = R10 · (lux / 10)^−γ — R10 its resistance at 10 lux, γ the slope of log R against log lux — never above the dark resistance. */
function ldrR(p, lux = p.lux ?? 100) { return Math.min(snum(p.rdark, '1meg'), snum(p.r10, '10k') * Math.pow(Math.max(1e-3, +lux) / 10, -snum(p.gamma, '0.7'))); }
/** NTC resistance (Ω), the beta model: R = R25 · exp(B · (1/T − 1/298.15 K)). */
function ntcR(p, t = p.t ?? 25) { return snum(p.r25 ?? p.value, '10k') * Math.exp(snum(p.beta, '3950') * (1 / (+t + 273.15) - 1 / 298.15)); }
Object.assign(TYPES, {
  L: { label: 'Inductor', pins: ['1', '2'], sim: p => [{ type: 'L', props: { value: val(p) }, pins: ['1', '2'] }], fp: 'Inductor_THT:L_Radial_D8.7mm_P5.00mm_Fastron_07HCP', bb: 'can', sym: 'L' },
  LDR: { label: 'Light-dependent resistor', pins: ['1', '2'], sim: p => [{ type: 'R', props: { value: String(+ldrR(p).toPrecision(4)) }, pins: ['1', '2'] }], fp: 'OptoDevice:R_LDR_5.1x4.3mm_P3.4mm_Vertical', bb: 'disc', sym: 'R' },
  NTC: { label: 'NTC thermistor', pins: ['1', '2'], sim: p => [{ type: 'R', props: { value: String(+ntcR(p).toPrecision(4)) }, pins: ['1', '2'] }], fp: 'Resistor_THT:R_Axial_DIN0204_L3.6mm_D1.6mm_P2.54mm_Vertical', bb: 'disc', sym: 'R' },
});
/** Add or replace a part type (for group files that need a part the library does not have yet). */
function addType(name, def) { TYPES[name] = def; }

/** Pins of a part (a part may override its type's pin order, e.g. a TO-92 MOSFET with S, G, D). */
const pinsOf = part => part.pins || TYPES[part.type].pins;
/** Pad numbers of one pin. */
function padsOf(part, pin) {
  const T = TYPES[part.type], pins = pinsOf(part);
  const i = pins.indexOf(pin);
  if (T.pads && T.pads[i + 1]) return T.pads[i + 1].map(String).filter((v, k, a) => a.indexOf(v) === k);
  return [String(i + 1)];
}

// ================================================================== registry
const groups = new Map(), circuits = new Map();
function group(g) { if (!g || !g.id) throw new Error('a group needs an id'); groups.set(g.id, { order: 100, about: '', ...groups.get(g.id), ...g }); }
/** Register a circuit. Its netlist is checked at once so an error points at the file that has it. */
function add(c) {
  if (!c || !c.id) throw new Error('a circuit needs an id');
  if (circuits.has(c.id)) throw new Error(`circuit ${c.id} is registered twice`);
  if (!groups.has(c.group)) throw new Error(`circuit ${c.id}: unknown group ${c.group} (call CircuitLibrary.group first)`);
  const errs = validate(c);
  if (errs.length) throw new Error(`circuit ${c.id}: ${errs.join('; ')}`);
  circuits.set(c.id, c);
  return c;
}
const list = () => [...circuits.values()].sort((a, b) => (groups.get(a.group).order - groups.get(b.group).order) || (a.order ?? 50) - (b.order ?? 50) || a.title.localeCompare(b.title));
const get = id => circuits.get(id);
const groupList = () => [...groups.values()].sort((a, b) => a.order - b.order || a.id.localeCompare(b.id));
/** node: require every group listed in circuit-library/index.js. */
function loadAll() {
  if (!isNode) return;
  const path = require('path');
  for (const g of require('./circuit-library/index.js')) require(path.join(__dirname, 'circuit-library', g + '.js'));
}
/** A search over title, summary, tags, parts and group. */
function search(q) {
  const words = String(q || '').toLowerCase().split(/\s+/).filter(Boolean);
  return list().filter(c => {
    const hay = [c.title, c.summary, c.group, (groups.get(c.group) || {}).title, ...(c.tags || []), ...c.parts.map(p => `${p.ref} ${p.value || ''} ${p.mpn || ''} ${TYPES[p.type].label}`)].join(' ').toLowerCase();
    return words.every(w => hay.includes(w));
  });
}

// ================================================================== netlist
/** "R1.2" → ['R1', '2']. */
const splitPin = s => { const i = String(s).indexOf('.'); return [s.slice(0, i), s.slice(i + 1)]; };
/** { 'R1.1': 'VCC', … } for every pin on a net. */
function pinNets(c) {
  const out = {};
  for (const [net, pins] of Object.entries(c.nets)) for (const p of pins) out[p] = net;
  return out;
}
const isGround = (c, net) => net === (c.ground || 'GND');
function validate(c) {
  const errs = [];
  const refs = new Set();
  for (const p of c.parts || []) {
    if (refs.has(p.ref)) errs.push(`part ${p.ref} twice`);
    refs.add(p.ref);
    if (!TYPES[p.type]) errs.push(`${p.ref}: unknown type ${p.type}`);
  }
  if (errs.length) return errs;
  const seen = new Map();
  for (const [net, pins] of Object.entries(c.nets || {})) {
    if (!pins.length) errs.push(`net ${net} has no pins`);
    for (const pin of pins) {
      const [ref, name] = splitPin(pin);
      const part = c.parts.find(p => p.ref === ref);
      if (!part) { errs.push(`net ${net}: no part ${ref}`); continue; }
      if (!pinsOf(part).includes(name)) errs.push(`net ${net}: ${ref} has no pin ${name} (pins ${pinsOf(part).join(', ')})`);
      if (seen.has(pin)) errs.push(`${pin} is on ${seen.get(pin)} and ${net}`);
      seen.set(pin, net);
    }
  }
  for (const p of c.parts) for (const pin of pinsOf(p)) if (!seen.has(`${p.ref}.${pin}`) && !(p.nc || []).includes(pin)) errs.push(`${p.ref}.${pin} is on no net (list it in the part's nc: [] if it is meant to be open)`);
  return errs;
}
/** Canonical form of a netlist: sorted list of sorted pin lists, single-pin nets dropped. */
function canonical(groupsOfPins) {
  return groupsOfPins.map(g => [...g].sort()).filter(g => g.length > 1).map(g => g.join(' ')).sort();
}
/** Compare a layout's netlist ({ pin: groupId }) with the circuit's. → { ok, missing: [], extra: [] } */
function sameNets(c, got) {
  const want = canonical(Object.values(c.nets));
  const by = new Map();
  for (const [pin, g] of Object.entries(got)) { if (g === null || g === undefined) continue; if (!by.has(g)) by.set(g, []); by.get(g).push(pin); }
  const have = canonical([...by.values()]);
  const W = new Set(want), H = new Set(have);
  return { ok: want.length === have.length && want.every(x => H.has(x)), missing: want.filter(x => !H.has(x)), extra: have.filter(x => !W.has(x)) };
}
/** A small union-find over string keys. */
function UF() {
  const p = new Map();
  const find = a => { if (!p.has(a)) p.set(a, a); while (p.get(a) !== a) { p.set(a, p.get(p.get(a))); a = p.get(a); } return a; };
  return { find, union: (a, b) => { const ra = find(a), rb = find(b); if (ra !== rb) p.set(ra, rb); } };
}

// ================================================================== the circuit-sim schematic
/** The circuit-sim units of every part, with their placement key (ref + unit). */
function simUnits(c) {
  const pn = pinNets(c), out = [];
  for (const p of c.parts) {
    for (const u of TYPES[p.type].sim(p)) {
      const key = p.ref + (u.unit || '');
      if (u.pins.every(pin => pn[`${p.ref}.${pin}`] === undefined)) continue;   // an unused unit
      out.push({ ...u, key, part: p });
    }
  }
  return out;
}
const SCH_BODY = {
  // body extent in grid units (local, before rotation); wires keep out of it
  NE555: [2, 4], LM386: [2, 4], REG78: [2, 1], LM317: [2, 1], OPTO: [2, 2], RELAY: [2, 2],
};
const rot = (pt, r) => { let [x, y] = pt; for (let i = 0; i < ((r % 4) + 4) % 4; i++) [x, y] = [-y, x]; return [x, y]; };

/**
 * The circuit-sim schematic { title, comps, wires, analysis } for a circuit. Placement comes from
 * c.schematic[key] = [x, y, rot]; wires are c.schematic.wires if given, else routed here.
 */
function schematic(c) {
  const S = CS.SCH;
  const pn = pinNets(c), units = simUnits(c), place = c.schematic || {};
  const comps = [], pinAt = []; // pinAt: { x, y, net, comp, out: [dx, dy] (the way the pin points) }
  let id = 0;
  for (const u of units) {
    const at = place[u.key];
    if (!at) throw new Error(`${c.id}: no schematic position for ${u.key}`);
    const props = { ...S.PARTS[u.type].props, ...u.props };
    const name = u.key + (u.type === 'V' && TYPES[u.part.type] === TYPES.CONN ? '' : '');
    const comp = { id: 'k' + (++id), type: u.type, name, x: at[0], y: at[1], rot: at[2] || 0, props };
    comps.push(comp);
    const [bx] = SCH_BODY[u.type] || [1, 1];
    S.pinPoints(comp).forEach(([x, y], i) => {
      const [px, py] = S.PARTS[u.type].pins[i];
      const out = Math.abs(px) > bx || Math.abs(px) >= Math.abs(py) ? [Math.sign(px), 0] : [0, Math.sign(py)];
      pinAt.push({ x, y, net: pn[`${u.part.ref}.${u.pins[i]}`], comp, i, pin: `${u.part.ref}.${u.pins[i]}`, out: rot(out, comp.rot || 0) });
    });
  }
  const gnd = c.ground || 'GND';
  let wires = [];
  const groundPins = [];
  if (place.wires) wires = place.wires.map(w => ({ x1: w[0], y1: w[1], x2: w[2], y2: w[3] }));
  else {
    // a ground symbol on each ground pin that points down (on the pin) or sideways (one step out, on a stub);
    // ground pins that point up are routed to the nearest ground
    const occupied = new Set(pinAt.map(q => q.x + ',' + q.y));
    for (const cp of comps) for (const [x, y] of bodyCells(cp)) occupied.add(x + ',' + y);
    const stubs = [];
    for (const pa of pinAt) {
      if (pa.net !== gnd) continue;
      const [dx, dy] = pa.out;
      if (dy > 0) { groundPins.push(pa); comps.push({ id: 'k' + (++id), type: 'GND', name: 'GND', x: pa.x, y: pa.y, rot: 0, props: {} }); }
      else if (dx && !occupied.has(`${pa.x + dx},${pa.y}`) && !occupied.has(`${pa.x + dx},${pa.y + 1}`)) {
        const g = { ...pa, x: pa.x + dx };
        occupied.add(`${g.x},${g.y}`); occupied.add(`${g.x},${g.y + 1}`);
        groundPins.push(g); stubs.push({ x1: pa.x, y1: pa.y, x2: g.x, y2: g.y });
        comps.push({ id: 'k' + (++id), type: 'GND', name: 'GND', x: g.x, y: g.y, rot: 0, props: {} });
      }
    }
    wires = stubs.concat(routeSchematic(c, comps, pinAt, groundPins, stubs));
  }
  if (place.wires && place.ground) for (const [x, y] of place.ground) comps.push({ id: 'k' + (++id), type: 'GND', name: 'GND', x, y, rot: 0, props: {} });
  // probes
  for (const pr of c.probes || []) {
    const pa = pr.at ? pinAt.find(q => q.pin === pr.at) : pinAt.find(q => q.net === pr.net);
    if (!pa) throw new Error(`${c.id}: probe ${pr.name} has no pin on net ${pr.net}`);
    comps.push({ id: 'k' + (++id), type: 'PROBE', name: pr.name, x: pa.x, y: pa.y, rot: 0, props: {} });
  }
  const an = c.analysis || {};
  // audio: { in, out } names the CONN refs circuit-sim's Listen panel uses (they keep their refs as names)
  const audio = c.audio && typeof c.audio.in === 'string' && typeof c.audio.out === 'string' ? { audio: { in: c.audio.in, out: c.audio.out } } : {};
  return { title: c.title, comps, wires, ...audio, analysis: { tstop: an.tstop || '10m', points: String(an.points || 1000), method: an.method || 'trap', probes: an.probes || (c.probes || []).map(p => p.name), currents: an.currents || [], ...(an.fstart ? { fstart: an.fstart, fstop: an.fstop, acin: an.acin, acout: an.acout } : {}) } };
}

/** Body cells of a circuit-sim part (grid points wires may not use), pins excluded. */
function bodyCells(comp) {
  const S = CS.SCH;
  const pins = S.PARTS[comp.type].pins;
  if (comp.type === 'GND' || comp.type === 'PROBE') return [];
  const [bx, by] = SCH_BODY[comp.type] || [Math.max(1, ...pins.map(p => Math.abs(p[0]) - 1)), 1];
  const out = [];
  for (let x = -bx; x <= bx; x++) for (let y = -by; y <= by; y++) { const [rx, ry] = rot([x, y], comp.rot || 0); out.push([comp.x + rx, comp.y + ry]); }
  return out;
}

/**
 * Route the schematic: one net at a time, each pin joined to the net's tree by A* on the grid. Rules that keep
 * circuit-sim's connectivity exact: a wire never runs along another net's wire, never passes over another net's
 * pin, and never bends or ends on another net's wire (crossing one at right angles is fine). Throws if a net
 * cannot be routed — move the parts apart or give c.schematic.wires by hand.
 */
function routeSchematic(c, comps, pinAt, groundPins, stubs = []) {
  const gnd = c.ground || 'GND';
  const K = (x, y) => x + ',' + y;
  const pinNet = new Map();   // point → net of the pin there
  for (const pa of pinAt) pinNet.set(K(pa.x, pa.y), pa.net);
  const body = new Set();
  for (const cp of comps) for (const [x, y] of bodyCells(cp)) if (!pinNet.has(K(x, y))) body.add(K(x, y));
  // ground symbols occupy the cells under them
  for (const g of groundPins) body.add(K(g.x, g.y + 1));
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const pa of pinAt) { x0 = Math.min(x0, pa.x); x1 = Math.max(x1, pa.x); y0 = Math.min(y0, pa.y); y1 = Math.max(y1, pa.y); }
  x0 -= 3; y0 -= 3; x1 += 3; y1 += 3;
  const ptNets = new Map();   // point → Set of nets with a wire through or ending at it
  const edgeNet = new Map();  // "x,y|x,y" → net
  const bendNet = new Map();  // point → net whose wire ends or bends there
  const eKey = (a, b) => (a < b ? a + '|' + b : b + '|' + a);
  const wires = [];
  const markPt = (k, net) => { if (!ptNets.has(k)) ptNets.set(k, new Set()); ptNets.get(k).add(net); };
  for (const w of stubs) { const a = K(w.x1, w.y1), b = K(w.x2, w.y2); edgeNet.set(eKey(a, b), gnd); markPt(a, gnd); markPt(b, gnd); bendNet.set(a, gnd); bendNet.set(b, gnd); }
  const nets = Object.entries(c.nets).map(([net, pins]) => ({ net, pins: pinAt.filter(pa => pa.net === net) }));
  const span = n => { const xs = n.pins.map(p => p.x), ys = n.pins.map(p => p.y); return Math.max(...xs) - Math.min(...xs) + Math.max(...ys) - Math.min(...ys); };
  nets.sort((a, b) => (a.net === gnd) - (b.net === gnd) || span(a) - span(b));
  const DIRS = [[1, 0], [-1, 0], [0, 1], [0, -1]];
  for (const { net, pins } of nets) {
    let todo, tree;
    if (net === gnd) {
      const done = new Set(groundPins.map(p => p.comp.id + ':' + p.i));
      todo = pins.filter(p => !done.has(p.comp.id + ':' + p.i));
      if (!todo.length) continue;
      tree = new Set(groundPins.map(p => K(p.x, p.y)));
      if (!tree.size) { tree.add(K(todo[0].x, todo[0].y)); todo = todo.slice(1); }
    } else {
      if (pins.length < 2) continue;
      tree = new Set([K(pins[0].x, pins[0].y)]);
      todo = pins.slice(1);
    }
    // nearest pin first
    while (todo.length) {
      let bi = 0, bd = Infinity;
      todo.forEach((p, i) => { for (const t of tree) { const [tx, ty] = t.split(',').map(Number); const d = Math.abs(tx - p.x) + Math.abs(ty - p.y); if (d < bd) { bd = d; bi = i; } } });
      const target = todo.splice(bi, 1)[0];
      const tk = K(target.x, target.y);
      if (tree.has(tk)) continue;
      const path = astarSch(target, tree, net);
      if (!path) throw new Error(`${c.id}: could not route the schematic net ${net} to ${target.pin} — move parts apart or give schematic.wires`);
      // path from the target to the tree: record segments
      for (let i = 0; i + 1 < path.length; i++) {
        const a = K(path[i][0], path[i][1]), b = K(path[i + 1][0], path[i + 1][1]);
        edgeNet.set(eKey(a, b), net); markPt(a, net); markPt(b, net); tree.add(a); tree.add(b);
      }
      // bends and ends
      const pts = simplify(path);
      for (const p of pts) bendNet.set(K(p[0], p[1]), net);
      for (let i = 0; i + 1 < pts.length; i++) wires.push({ x1: pts[i][0], y1: pts[i][1], x2: pts[i + 1][0], y2: pts[i + 1][1] });
    }
  }
  return wires;

  function simplify(path) {
    const out = [path[0]];
    for (let i = 1; i < path.length - 1; i++) {
      const [ax, ay] = out[out.length - 1], [bx, by] = path[i], [cx, cy] = path[i + 1];
      if ((ax === bx && bx === cx) || (ay === by && by === cy)) continue;
      out.push(path[i]);
    }
    out.push(path[path.length - 1]);
    return out;
  }
  function astarSch(from, tree, net) {
    // state: x, y, dir (0..3 or 4 = start); a point may be a bend/end only if no other net's wire passes there
    const canStop = k => { const s = ptNets.get(k); return !s || [...s].every(n => n === net); };
    const passable = (k, x, y) => {
      if (x < x0 || x > x1 || y < y0 || y > y1) return false;
      if (body.has(k)) return false;
      const pnet = pinNet.get(k);
      if (pnet !== undefined && pnet !== net) return false;
      const b = bendNet.get(k);
      if (b !== undefined && b !== net) return false;   // another net's bend or end is a connection point
      return true;
    };
    const tKeys = [...tree].map(t => t.split(',').map(Number));
    const hfun = (x, y) => { let d = Infinity; for (const [tx, ty] of tKeys) d = Math.min(d, Math.abs(tx - x) + Math.abs(ty - y)); return d; };
    const start = [from.x, from.y];
    const open = new Heap();
    const g = new Map(), prev = new Map();
    const sk = K(start[0], start[1]) + '|4';
    g.set(sk, 0); open.push(hfun(start[0], start[1]), [start[0], start[1], 4]);
    let iter = 0;
    while (open.size && iter++ < 200000) {
      const [x, y, d] = open.pop();
      const k = K(x, y), sk2 = k + '|' + d, gc = g.get(sk2);
      if (tree.has(k) && (x !== start[0] || y !== start[1])) {
        // reaching the tree: allowed at its pins and wire points of this net
        const path = [[x, y]];
        let cur = sk2;
        while (prev.has(cur)) { cur = prev.get(cur); const [px, py] = cur.split('|')[0].split(',').map(Number); path.push([px, py]); }
        return path.reverse();
      }
      for (let nd = 0; nd < 4; nd++) {
        const [dx, dy] = DIRS[nd];
        const nx = x + dx, ny = y + dy, nk = K(nx, ny);
        if (!passable(nk, nx, ny)) continue;
        const ek = eKey(k, nk);
        if (edgeNet.has(ek) && edgeNet.get(ek) !== net) continue;
        // turning here makes k a bend: it must not lie on another net's wire
        const turning = d !== 4 && d !== nd;
        if (turning && !canStop(k)) continue;
        if (d === 4 && !canStop(k)) continue;
        // reaching a tree point ends the wire there
        if (tree.has(nk) && !canStop(nk)) continue;
        // a pin of this net on the way joins it (fine); crossing another net's wire costs a little
        const crosses = ptNets.has(nk) && [...ptNets.get(nk)].some(n => n !== net);
        const cost = gc + 1 + (turning ? 2 : 0) + (crosses ? 1.5 : 0) + (body.has(nk) ? 100 : 0);
        const nsk = nk + '|' + nd;
        if (g.has(nsk) && g.get(nsk) <= cost) continue;
        g.set(nsk, cost); prev.set(nsk, sk2);
        open.push(cost + hfun(nx, ny), [nx, ny, nd]);
      }
    }
    return null;
  }
}

/** A binary min-heap of [priority, item]. */
function Heap() {
  const a = [];
  const up = i => { while (i > 0) { const p = (i - 1) >> 1; if (a[p][0] <= a[i][0]) break; [a[p], a[i]] = [a[i], a[p]]; i = p; } };
  const down = i => { for (;;) { const l = 2 * i + 1, r = l + 1; let m = i; if (l < a.length && a[l][0] < a[m][0]) m = l; if (r < a.length && a[r][0] < a[m][0]) m = r; if (m === i) break; [a[m], a[i]] = [a[i], a[m]]; i = m; } };
  return { push(p, v) { a.push([p, v]); up(a.length - 1); }, pop() { const t = a[0]; const last = a.pop(); if (a.length) { a[0] = last; down(0); } return t[1]; }, get size() { return a.length; } };
}

/** The schematic's own connectivity, as { 'R1.1': node } (via circuit-sim's union-find). */
function schematicConnectivity(c, sch = schematic(c)) {
  const S = CS.SCH, con = S.connectivity(sch), units = simUnits(c), out = {};
  for (const u of units) {
    const ci = sch.comps.findIndex(k => k.name === u.key && k.type === u.type);
    con.pinNodes[ci].forEach((n, i) => {
      const pin = `${u.part.ref}.${u.pins[i]}`;
      const node = n === 0 ? 'gnd' : n;
      if (out[pin] !== undefined && out[pin] !== node) out[pin] = `${out[pin]}~${node}`;   // a pin used by two units must be one node
      else out[pin] = node;
    });
  }
  return out;
}

// ================================================================== simulation and expectations
function simulate(c, sch = schematic(c)) {
  const { SIM, SCH, EN } = CS;
  const net = SCH.netlist(sch);
  const an = sch.analysis, tstop = EN.parse(an.tstop), pts = +an.points || 1000;
  const op = SIM.dcOp(net);
  const tran = tstop > 0 ? SIM.transient(net, { tstop, dt: tstop / pts, method: an.method || 'trap', events: (c.analysis || {}).events || [] }) : null;
  let ac = null;
  if (an.fstart && an.acin) ac = SIM.acSweep(net, { fstart: EN.parse(an.fstart), fstop: EN.parse(an.fstop), ppd: 20, input: an.acin });
  return { net, op, tran, ac, sch };
}
/** Trace of a probe from the transient run, from fraction `from` of the run on. */
function trace(r, probe, from = 0) {
  const n = r.net.probes[probe];
  if (n === undefined) throw new Error(`no probe ${probe}`);
  const t0 = r.tran.t[r.tran.t.length - 1] * from;
  const T = [], V = [];
  r.tran.t.forEach((t, i) => { if (t >= t0) { T.push(t); V.push(n > 0 ? r.tran.v[i][n - 1] : 0); } });
  return { t: T, v: V };
}
/** Min / max of a long trace without spreading it (a spread of ~100k samples overflows the stack). */
const vMin = v => { let m = Infinity; for (const x of v) if (x < m) m = x; return m; };
const vMax = v => { let m = -Infinity; for (const x of v) if (x > m) m = x; return m; };
/** Frequency of a trace from its rising crossings of the mid level. */
function frequency(tr) {
  const lo = vMin(tr.v), hi = vMax(tr.v), mid = (lo + hi) / 2, ups = [];
  for (let i = 1; i < tr.v.length; i++) if (tr.v[i - 1] < mid && tr.v[i] >= mid) ups.push(tr.t[i - 1] + (mid - tr.v[i - 1]) / (tr.v[i] - tr.v[i - 1]) * (tr.t[i] - tr.t[i - 1]));
  if (ups.length < 3) return NaN;
  return (ups.length - 2) / (ups[ups.length - 1] - ups[1]);
}
/**
 * Run a circuit's expectations: c.expect = [{ what, probe, value, tol (fraction) | abs, from, f, why }]
 *   what: 'dc' (operating point) · 'final' · 'max' · 'min' · 'pp' (peak to peak) · 'avg' · 'freq' (Hz) ·
 *         'duty' (fraction high) · 'gain' (AC |out/in| at f, as a ratio) · 'current' (DC, element name) ·
 *         'imax' / 'imin' (largest / smallest |current| of an element in the transient run)
 */
function checks(c, r = simulate(c)) {
  const out = [];
  for (const e of c.expect || []) {
    let got = NaN;
    try {
      if (e.what === 'dc') { const n = r.net.probes[e.probe]; got = n > 0 ? r.op.x[n - 1] : 0; }
      else if (e.what === 'current') got = CS.SIM.currents(r.net, r.op.x, { mode: 'dc' })[e.probe];
      else if (e.what === 'imax' || e.what === 'imin') { const I = r.tran.i[e.probe], t0 = r.tran.t[r.tran.t.length - 1] * (e.from ?? 0); const v = I.filter((_, i) => r.tran.t[i] >= t0); got = e.what === 'imax' ? vMax(v.map(Math.abs)) : vMin(v.map(Math.abs)); }
      else if (e.what === 'gain') {
        const n = r.net.probes[e.probe], fi = r.ac.f.reduce((bi, f, i) => (Math.abs(Math.log(f / e.f)) < Math.abs(Math.log(r.ac.f[bi] / e.f)) ? i : bi), 0);
        got = Math.hypot(r.ac.x[fi].re[n - 1], r.ac.x[fi].im[n - 1]);
      } else {
        const tr = trace(r, e.probe, e.from ?? 0.5), v = tr.v;
        if (e.what === 'final') got = v[v.length - 1];
        else if (e.what === 'max') got = vMax(v);
        else if (e.what === 'min') got = vMin(v);
        else if (e.what === 'pp') got = vMax(v) - vMin(v);
        else if (e.what === 'avg') { let s = 0; for (let i = 1; i < v.length; i++) s += (v[i] + v[i - 1]) / 2 * (tr.t[i] - tr.t[i - 1]); got = s / (tr.t[tr.t.length - 1] - tr.t[0]); }
        else if (e.what === 'freq') got = frequency(tr);
        else if (e.what === 'duty') { const lo = vMin(v), hi = vMax(v), mid = (lo + hi) / 2; let on = 0; for (let i = 1; i < v.length; i++) if (v[i] > mid) on += tr.t[i] - tr.t[i - 1]; got = on / (tr.t[tr.t.length - 1] - tr.t[0]); }
      }
    } catch (err) { got = NaN; }
    const tolAbs = e.abs !== undefined ? e.abs : Math.abs(e.value) * (e.tol ?? 0.05);
    const ok = isFinite(got) && Math.abs(got - e.value) <= tolAbs + 1e-12;
    out.push({ ...e, got, ok, tolAbs });
  }
  return out;
}
const UNIT = { dc: 'V', final: 'V', max: 'V', min: 'V', pp: 'V', avg: 'V', freq: 'Hz', duty: '', gain: '×', current: 'A', imax: 'A', imin: 'A' };

// ================================================================== breadboard (830 points)
// Columns 1–63; rows a–e (strip "c:L") and f–j ("c:H"), the trench between e and f; four rails, each one long
// strip: T- (top, outer), T+ (top, inner), B+ (bottom, inner), B- (bottom, outer). A rail hole exists at
// columns 3–7, 9–13, … 57–61 (ten groups of five) and is named by rail and column, e.g. "T+12".
const BB = { cols: 63, rows: 'abcdefghij', rails: ['T-', 'T+', 'B+', 'B-'] };
BB.railCols = (() => { const a = []; for (let g = 0; g < 10; g++) for (let k = 0; k < 5; k++) a.push(3 + g * 6 + k); return a; })();
const RAIL_OK = new Set(BB.railCols);
/** Parse a hole name → { kind: 'main', col, row } | { kind: 'rail', rail, col } | null. */
function bbHole(s) {
  let m = /^([a-j])(\d{1,2})$/.exec(s);
  if (m) { const col = +m[2]; return col >= 1 && col <= BB.cols ? { kind: 'main', row: m[1], col, id: s } : null; }
  m = /^([TB][+-])(\d{1,2})$/.exec(s);
  if (m && RAIL_OK.has(+m[2])) return { kind: 'rail', rail: m[1], col: +m[2], id: s };
  return null;
}
/** The strip a hole belongs to. */
const bbStrip = h => (h.kind === 'rail' ? 'rail:' + h.rail : `${h.col}:${'abcde'.includes(h.row) ? 'L' : 'H'}`);
const rowIdx = r => BB.rows.indexOf(r);
const holeAt = (row, col) => `${row}${col}`;
/** Breadboard kinds: how many leads and how they may sit. */
const BB_KINDS = {
  axial: { leads: 2 }, disc: { leads: 2 }, can: { leads: 2 }, led: { leads: 2 }, to92: { leads: 3 }, to220: { leads: 3 }, trimmer: { leads: 3 },
  dip: { leads: 'pins' }, button: { leads: 4 }, leads: { leads: 'pins' },
};
/**
 * Lead holes of each part on the breadboard: c.breadboard.parts[ref] is a list of holes in pin order, or for a
 * DIP the hole of pin 1 (row e; the chip straddles the trench), or for a push button the top-left leg (row e;
 * legs e/f at col and col+2 — pin 1 is the left pair).
 * → { ref: [[hole, …] per pin] }
 */
function bbLeads(c) {
  const out = {}, P = (c.breadboard || {}).parts || {};
  for (const p of c.parts) {
    const spec = P[p.ref];
    if (!spec) throw new Error(`${c.id}: no breadboard position for ${p.ref}`);
    const pins = pinsOf(p), kind = TYPES[p.type].bb;
    if (typeof spec === 'string' && kind === 'dip') {
      const h = bbHole(spec);
      if (!h || h.kind !== 'main' || h.row !== 'e') throw new Error(`${c.id}: ${p.ref} (a DIP) needs pin 1 on row e, not ${spec}`);
      const n = pins.length / 2;
      out[p.ref] = pins.map((_, i) => [i < n ? holeAt('e', h.col + i) : holeAt('f', h.col + (pins.length - 1 - i))]);
    } else if (typeof spec === 'string' && kind === 'button') {
      const h = bbHole(spec);
      if (!h || h.kind !== 'main' || h.row !== 'e') throw new Error(`${c.id}: ${p.ref} (a push button) needs its top-left leg on row e`);
      out[p.ref] = [[holeAt('e', h.col), holeAt('f', h.col)], [holeAt('e', h.col + 2), holeAt('f', h.col + 2)]];
    } else {
      if (!Array.isArray(spec) || spec.length !== pins.length) throw new Error(`${c.id}: ${p.ref} needs ${pins.length} breadboard holes`);
      out[p.ref] = spec.map(s => [s]);
    }
    for (const hs of out[p.ref]) for (const s of hs) if (!bbHole(s)) throw new Error(`${c.id}: ${p.ref}: no breadboard hole ${s}`);
  }
  return out;
}
const NET_COLORS = ['#e6b800', '#2e9e4f', '#e67e22', '#8e44ad', '#16a6b6', '#f5f5f5', '#a0522d', '#ff69b4', '#7f8c8d', '#2f80ed'];
/** A wire colour for a net: red for supplies, black for ground, blue for negative supplies, the rest by turn. */
function netColors(c) {
  const out = {}; let i = 0;
  for (const net of Object.keys(c.nets)) {
    const role = (c.netRoles || {})[net] || (isGround(c, net) ? 'gnd' : /^(VCC|VDD|V\+|\+\d|VIN|VBAT|12V|9V|5V|VS|VPP)/i.test(net) ? 'supply' : /^(VEE|VSS|V-|-\d)/i.test(net) ? 'negative' : '');
    out[net] = role === 'gnd' ? '#222222' : role === 'supply' ? '#d62828' : role === 'negative' ? '#1d4ed8' : NET_COLORS[i++ % NET_COLORS.length];
  }
  return out;
}
/**
 * The full breadboard build: leads, rails and jumper wires (c.breadboard.wires by hand, then automatic ones).
 * c.breadboard.rails = { 'T+': net, 'T-': net, 'B+': net, 'B-': net } says which net each rail carries.
 * → { leads, wires: [{ a, b, net, color, auto }], rails, strips: Map(strip → net), errors: [] }
 */
function breadboard(c) {
  const B = c.breadboard || {}, pn = pinNets(c), errors = [];
  const leads = bbLeads(c), used = new Map();
  const use = (hole, who) => { if (used.has(hole)) errors.push(`hole ${hole} has ${used.get(hole)} and ${who}`); used.set(hole, who); };
  const strips = new Map();   // strip → net
  const setStrip = (strip, net, who) => { if (net === undefined) return; if (strips.has(strip) && strips.get(strip) !== net) errors.push(`${who} puts ${net} on the strip of ${strips.get(strip)} (${strip})`); else strips.set(strip, net); };
  for (const p of c.parts) pinsOf(p).forEach((pin, i) => { for (const hs of leads[p.ref][i]) { use(hs, `${p.ref}.${pin}`); setStrip(bbStrip(bbHole(hs)), pn[`${p.ref}.${pin}`], `${p.ref}.${pin}`); } });
  const rails = { 'T+': B.rails?.['T+'], 'T-': B.rails?.['T-'] ?? c.ground ?? 'GND', 'B+': B.rails?.['B+'], 'B-': B.rails?.['B-'] ?? c.ground ?? 'GND' };
  for (const [r, net] of Object.entries(rails)) if (net) setStrip('rail:' + r, net, 'rail ' + r);
  const colors = netColors(c);
  const wires = [];
  for (const w of B.wires || []) {
    const [a, b, color] = w;
    if (!bbHole(a) || !bbHole(b)) { errors.push(`wire ${a}–${b}: no such hole`); continue; }
    use(a, `wire ${a}–${b}`); use(b, `wire ${a}–${b}`);
    const na = strips.get(bbStrip(bbHole(a))), nb = strips.get(bbStrip(bbHole(b)));
    const net = na ?? nb;
    if (na !== undefined && nb !== undefined && na !== nb) errors.push(`wire ${a}–${b} joins ${na} and ${nb}`);
    if (net !== undefined) { setStrip(bbStrip(bbHole(a)), net, 'wire'); setStrip(bbStrip(bbHole(b)), net, 'wire'); }
    wires.push({ a, b, net, color: color || (net ? colors[net] : '#e6b800'), auto: false });
  }
  if (B.auto !== false) autoJumpers();
  return { leads, wires, rails, strips, used, errors };

  /** Join each net's strips: strips of a net on a rail go to that rail; the rest are chained nearest-first. */
  function autoJumpers() {
    const uf = UF();
    for (const w of wires) uf.union(bbStrip(bbHole(w.a)), bbStrip(bbHole(w.b)));
    const freeIn = strip => {
      if (strip.startsWith('rail:')) { const r = strip.slice(5); return BB.railCols.map(col => `${r}${col}`).filter(h => !used.has(h)); }
      const [col, side] = strip.split(':');
      return (side === 'L' ? 'abcde' : 'fghij').split('').map(r => holeAt(r, +col)).filter(h => !used.has(h));
    };
    const byNet = new Map();
    for (const [strip, net] of strips) { if (!byNet.has(net)) byNet.set(net, []); byNet.get(net).push(strip); }
    for (const [net, sl] of byNet) {
      const railStrips = sl.filter(s => s.startsWith('rail:'));
      const partStrips = sl.filter(s => !s.startsWith('rail:'));
      const live = s => partStrips.some(p => uf.find(p) === uf.find(s)) || [...used.entries()].some(([h, who]) => !who.startsWith('wire') && bbStrip(bbHole(h)) === s);
      const rUsed = railStrips.filter(live);
      if (railStrips.length && partStrips.length) {
        for (const s of partStrips) {
          if (railStrips.some(r => uf.find(r) === uf.find(s))) continue;
          // the nearer rail: top rails for a–e, bottom for f–j
          const low = s.endsWith(':L');
          const order = railStrips.slice().sort((r1, r2) => (railSide(r1) === (low ? 'T' : 'B') ? 0 : 1) - (railSide(r2) === (low ? 'T' : 'B') ? 0 : 1));
          const rail = order[0];
          const col = +s.split(':')[0];
          const holes = freeIn(s);
          // the hole nearest the rail
          holes.sort((h1, h2) => (railSide(rail) === 'T' ? rowIdx(h1[0]) - rowIdx(h2[0]) : rowIdx(h2[0]) - rowIdx(h1[0])));
          const rh = freeIn(rail).sort((x1, x2) => Math.abs(+x1.slice(2) - col) - Math.abs(+x2.slice(2) - col));
          if (!holes.length || !rh.length) { errors.push(`no free hole to join ${s} to rail ${rail} for ${net}`); continue; }
          jumper(holes[0], rh[0], net);
          uf.union(s, rail);
        }
        // the rails of one net used on both halves of the board: bridge them at the left end
        const live2 = railStrips.filter(r => partStrips.some(p => uf.find(p) === uf.find(r)) || rUsed.includes(r));
        for (let i = 1; i < live2.length; i++) {
          if (uf.find(live2[i]) === uf.find(live2[0])) continue;
          const a = freeIn(live2[0])[0], b = freeIn(live2[i])[0];
          if (!a || !b) { errors.push(`no free rail holes to bridge ${live2[0]} and ${live2[i]}`); continue; }
          jumper(a, b, net); uf.union(live2[0], live2[i]);
        }
      } else if (railStrips.length > 1) {
        const live2 = railStrips.filter(r => [...used.entries()].some(([h]) => bbStrip(bbHole(h)) === r));
        for (let i = 1; i < live2.length; i++) if (uf.find(live2[i]) !== uf.find(live2[0])) { const a = freeIn(live2[0])[0], b = freeIn(live2[i])[0]; if (a && b) { jumper(a, b, net); uf.union(live2[0], live2[i]); } }
      } else {
        // chain the strips nearest first (Prim's tree on the column distance)
        const done = [partStrips[0]];
        let rest = partStrips.slice(1).filter(s => uf.find(s) !== uf.find(done[0]));
        while (rest.length) {
          let best = null;
          for (const s of rest) for (const d of done) {
            const [c1, s1] = s.split(':'), [c2, s2] = d.split(':');
            const cost = Math.abs(+c1 - +c2) + (s1 === s2 ? 0 : 3);
            if (!best || cost < best.cost) best = { s, d, cost };
          }
          const ha = freeIn(best.s), hb = freeIn(best.d);
          const sameSide = best.s.split(':')[1] === best.d.split(':')[1];
          // across the trench: holes nearest the trench; same side: the same row if possible
          let pair = null;
          if (sameSide) for (const a of ha) { const b = hb.find(x => x[0] === a[0]); if (b) { pair = [a, b]; break; } }
          if (!pair && ha.length && hb.length) {
            const near = h => (h[0] <= 'e' ? 4 - rowIdx(h[0]) : rowIdx(h[0]) - 5);
            pair = [ha.slice().sort((x, y) => near(x) - near(y))[0], hb.slice().sort((x, y) => near(x) - near(y))[0]];
          }
          if (!pair) { errors.push(`no free hole to join ${best.s} and ${best.d} for ${net}`); rest = rest.filter(x => x !== best.s); continue; }
          jumper(pair[0], pair[1], net); uf.union(best.s, best.d);
          done.push(best.s);
          rest = rest.filter(x => uf.find(x) !== uf.find(done[0]));
        }
      }
    }
    function jumper(a, b, net) { used.set(a, 'wire'); used.set(b, 'wire'); wires.push({ a, b, net, color: colors[net], auto: true }); }
  }
}
const railSide = r => r.slice(5, 6);
/** Connectivity of a breadboard build: strips + rails + jumpers → { pin: group }. */
function breadboardConnectivity(c, bb = breadboard(c)) {
  const uf = UF();
  for (const w of bb.wires) uf.union(bbStrip(bbHole(w.a)), bbStrip(bbHole(w.b)));
  const out = {};
  for (const p of c.parts) pinsOf(p).forEach((pin, i) => {
    const hs = bb.leads[p.ref][i];
    for (let k = 1; k < hs.length; k++) uf.union(bbStrip(bbHole(hs[0])), bbStrip(bbHole(hs[k])));
  });
  for (const p of c.parts) pinsOf(p).forEach((pin, i) => { out[`${p.ref}.${pin}`] = uf.find(bbStrip(bbHole(bb.leads[p.ref][i][0]))); });
  return out;
}
/** Step-by-step build: parts (ICs first, then the rest in order), then wires. */
function buildSteps(c, bb = breadboard(c)) {
  const rank = p => ({ dip: 0, button: 1, to220: 2, to92: 3, trimmer: 4, axial: 5, disc: 6, can: 6, led: 7, leads: 9 })[TYPES[p.type].bb] ?? 8;
  const steps = [];
  for (const p of c.parts.slice().sort((a, b) => rank(a) - rank(b))) steps.push({ kind: 'part', ref: p.ref, part: p, holes: bb.leads[p.ref] });
  for (const w of bb.wires) steps.push({ kind: 'wire', wire: w });
  return steps;
}

// ================================================================== stripboard
// Holes "A1" … : rows A, B, … top to bottom, columns 1, 2, … left to right; copper strips run along each row.
// c.stripboard = { size: [cols, rows], parts: { ref: [hole per pin] }, cuts: [], links: [[a, b]] }.
const sbHole = s => { const m = /^([A-Z])(\d{1,2})$/.exec(s); return m ? { row: m[1].charCodeAt(0) - 65, col: +m[2] } : null; };
const sbName = (row, col) => String.fromCharCode(65 + row) + col;
/**
 * The stripboard build: parts, track cuts (by hand + automatic: one free hole between pins of different nets on
 * a strip) and wire links (by hand + automatic: straight links down a column, over free holes only).
 * → { size, leads, cuts: [{ hole, auto }], links: [{ a, b, net, auto }], segments, errors }
 */
function stripboard(c) {
  const S = c.stripboard || {}, pn = pinNets(c), errors = [];
  const [cols, rows] = S.size || [24, 10];
  const leads = {}, used = new Map();
  for (const p of c.parts) {
    const spec = (S.parts || {})[p.ref];
    if (!spec) throw new Error(`${c.id}: no stripboard position for ${p.ref}`);
    const pins = pinsOf(p);
    let holes = spec;
    if (typeof spec === 'string' && TYPES[p.type].bb === 'dip') {
      // DIP: pin 1 at the hole given, pins down a column; the other side 3 columns over (0.3")
      const h = sbHole(spec), n = pins.length / 2;
      holes = pins.map((_, i) => (i < n ? sbName(h.row + i, h.col) : sbName(h.row + (pins.length - 1 - i), h.col + 3)));
    } else if (typeof spec === 'string' && TYPES[p.type].bb === 'button') {
      const h = sbHole(spec);
      holes = [[sbName(h.row, h.col), sbName(h.row, h.col + 2)], [sbName(h.row + 2, h.col), sbName(h.row + 2, h.col + 2)]];
    }
    if (!Array.isArray(holes) || holes.length !== pins.length) throw new Error(`${c.id}: ${p.ref} needs ${pins.length} stripboard holes`);
    leads[p.ref] = holes.map(x => (Array.isArray(x) ? x : [x]));
    pins.forEach((pin, i) => leads[p.ref][i].forEach(hn => {
      const h = sbHole(hn);
      if (!h || h.row >= rows || h.col < 1 || h.col > cols) errors.push(`${p.ref}.${pin}: ${hn} is off the board`);
      if (used.has(hn)) errors.push(`hole ${hn} has ${used.get(hn)} and ${p.ref}.${pin}`);
      used.set(hn, `${p.ref}.${pin}`);
    }));
  }
  const cuts = (S.cuts || []).map(h => ({ hole: h, auto: false }));
  for (const ct of cuts) if (used.has(ct.hole)) errors.push(`cut at ${ct.hole} is under ${used.get(ct.hole)}`);
  const links = [];
  for (const [a, b] of S.links || []) { links.push({ a, b, auto: false }); for (const x of [a, b]) { if (used.has(x)) errors.push(`link end ${x} is under ${used.get(x)}`); used.set(x, 'link'); } }
  const cutSet = () => new Set(cuts.map(x => x.hole));
  // pins along each strip
  const pinsOnRow = r => {
    const out = [];
    for (const p of c.parts) pinsOf(p).forEach((pin, i) => leads[p.ref][i].forEach(hn => { const h = sbHole(hn); if (h && h.row === r) out.push({ col: h.col, net: pn[`${p.ref}.${pin}`], pin: `${p.ref}.${pin}` }); }));
    return out.sort((a, b) => a.col - b.col);
  };
  // automatic cuts
  if (S.auto !== false) for (let r = 0; r < rows; r++) {
    const ps = pinsOnRow(r), cs = cutSet();
    for (let i = 0; i + 1 < ps.length; i++) {
      const a = ps[i], b = ps[i + 1];
      if (a.net === b.net) continue;
      let cut = false;
      for (let x = a.col + 1; x < b.col; x++) if (cs.has(sbName(r, x))) { cut = true; break; }
      if (cut) continue;
      let at = null;
      for (let x = a.col + 1; x < b.col; x++) { const hn = sbName(r, x); if (!used.has(hn)) { at = hn; break; } }
      if (!at) { errors.push(`no free hole to cut the strip between ${a.pin} and ${b.pin} (row ${String.fromCharCode(65 + r)})`); continue; }
      cuts.push({ hole: at, auto: true }); cs.add(at);
    }
  }
  // strip segments: [row, from col, to col] between cuts
  const segs = [];
  const segOf = new Map();   // hole → segment index
  const computeSegs = () => {
    segs.length = 0; segOf.clear();
    const cs = cutSet();
    for (let r = 0; r < rows; r++) {
      let start = 1;
      for (let x = 1; x <= cols + 1; x++) {
        if (x === cols + 1 || cs.has(sbName(r, x))) {
          if (x > start) { const si = segs.length; segs.push({ row: r, a: start, b: x - 1, net: undefined }); for (let k = start; k < x; k++) segOf.set(sbName(r, k), si); }
          start = x + 1;
        }
      }
    }
    for (const p of c.parts) pinsOf(p).forEach((pin, i) => leads[p.ref][i].forEach(hn => {
      const si = segOf.get(hn); if (si === undefined) return;
      const net = pn[`${p.ref}.${pin}`];
      if (segs[si].net !== undefined && segs[si].net !== net) errors.push(`${p.ref}.${pin} (${net}) shares a strip with ${segs[si].net}`);
      else segs[si].net = net;
    }));
  };
  computeSegs();
  for (const l of links) { const sa = segs[segOf.get(l.a)], sb = segs[segOf.get(l.b)]; l.net = (sa && sa.net) ?? (sb && sb.net); }
  if (S.auto !== false) autoLinks();
  return { size: [cols, rows], leads, cuts, links, segments: segs, segOf, errors };

  function autoLinks() {
    const uf = UF();
    for (const l of links) uf.union(segOf.get(l.a), segOf.get(l.b));
    // columns already crossed by a link (a link lies flat over the holes between its ends)
    const occupied = new Set();
    for (const l of links) { const a = sbHole(l.a), b = sbHole(l.b); if (a.col === b.col) for (let r = Math.min(a.row, b.row); r <= Math.max(a.row, b.row); r++) occupied.add(sbName(r, a.col)); }
    const nets = new Set(segs.map(s => s.net).filter(n => n !== undefined));
    for (const net of nets) {
      const mine = segs.map((s, i) => [s, i]).filter(([s]) => s.net === net).map(([, i]) => i);
      for (;;) {
        const comps = new Set(mine.map(i => uf.find(i)));
        if (comps.size <= 1) break;
        let best = null;
        for (const i of mine) for (const j of mine) {
          if (i >= j || uf.find(i) === uf.find(j)) continue;
          const A = segs[i], Bs = segs[j];
          for (let x = Math.max(A.a, Bs.a); x <= Math.min(A.b, Bs.b); x++) {
            const r0 = Math.min(A.row, Bs.row), r1 = Math.max(A.row, Bs.row);
            let ok = true;
            for (let r = r0; r <= r1 && ok; r++) { const hn = sbName(r, x); if (used.has(hn) || occupied.has(hn) || cutSet().has(hn) && (r === r0 || r === r1)) ok = false; }
            if (!ok) continue;
            const cost = (r1 - r0) * 10 + Math.abs(x - (A.a + A.b) / 2) * 0.01;
            if (!best || cost < best.cost) best = { i, j, x, r0, r1, cost };
          }
        }
        if (!best) { errors.push(`could not link the strips of ${net}; add stripboard.links by hand`); break; }
        const a = sbName(best.r0, best.x), b = sbName(best.r1, best.x);
        links.push({ a, b, net, auto: true });
        used.set(a, 'link'); used.set(b, 'link');
        for (let r = best.r0; r <= best.r1; r++) occupied.add(sbName(r, best.x));
        uf.union(best.i, best.j);
      }
    }
  }
}
/** Connectivity of a stripboard: strips minus cuts, plus links → { pin: group }. */
function stripboardConnectivity(c, sb = stripboard(c)) {
  const uf = UF();
  for (const l of sb.links) { const a = sb.segOf.get(l.a), b = sb.segOf.get(l.b); if (a !== undefined && b !== undefined) uf.union('s' + a, 's' + b); }
  const out = {};
  for (const p of c.parts) pinsOf(p).forEach((pin, i) => {
    const hs = sb.leads[p.ref][i].map(h => sb.segOf.get(h));
    for (let k = 1; k < hs.length; k++) if (hs[0] !== undefined && hs[k] !== undefined) uf.union('s' + hs[0], 's' + hs[k]);
    out[`${p.ref}.${pin}`] = hs[0] === undefined ? `cut:${p.ref}.${pin}` : uf.find('s' + hs[0]);
  });
  return out;
}

// ================================================================== bill of materials
/** Resistor colour bands (4-band, ±5 %) for a value such as 4k7. */
const BANDS = ['black', 'brown', 'red', 'orange', 'yellow', 'green', 'blue', 'violet', 'grey', 'white'];
const BAND_HEX = { black: '#1b1b1b', brown: '#7b3f00', red: '#d62828', orange: '#f77f00', yellow: '#ffd60a', green: '#2a9d4b', blue: '#1d4ed8', violet: '#7b2cbf', grey: '#8d8d8d', white: '#f2f2f2', gold: '#c9a227', silver: '#b8b8b8' };
function resistorBands(value) {
  const r = CS.EN.parse(String(value));
  if (!(r > 0)) return null;
  let e = Math.floor(Math.log10(r)) - 1;
  let d = Math.round(r / 10 ** e);
  if (d >= 100) { d = Math.round(d / 10); e++; }
  const mult = e >= 0 ? BANDS[e] : e === -1 ? 'gold' : 'silver';
  return [BANDS[Math.floor(d / 10)], BANDS[d % 10], mult, 'gold'];
}
/** A friendly value with its unit. */
function valueText(p) {
  const v = String(p.value ?? '');
  if (p.type === 'R' || p.type === 'POT') return /[Ωk]|ohm/i.test(v) && !/^\d+k?\d*$/i.test(v) ? v : v + ' Ω';
  if (p.type === 'C' || p.type === 'CP') return /F$/.test(v) ? v : v + 'F';
  if (p.type === 'L') return /H$/.test(v) ? v : v + 'H';
  if (p.type === 'NTC') return /NTC/i.test(v) ? v : v + ' NTC';
  return v;
}
/** The footprint of a part (its own, or its type's default). */
const footprintOf = p => p.fp || (p.type === 'CONN' && pinsOf(p).length === 3 ? 'Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical' : TYPES[p.type].fp);
/** BOM lines grouped by value, part number and footprint. */
function bom(c) {
  const lines = new Map();
  for (const p of c.parts) {
    const fp = footprintOf(p), key = [p.type, p.value, p.mpn, fp].join('|');
    if (!lines.has(key)) lines.set(key, { refs: [], value: valueText(p), mpn: p.mpn || '', lcsc: p.lcsc || '', footprint: fp, type: TYPES[p.type].label, desc: p.desc || '' });
    lines.get(key).refs.push(p.ref);
  }
  return [...lines.values()].sort((a, b) => a.refs[0].localeCompare(b.refs[0], undefined, { numeric: true }));
}
/** JLCPCB-style BOM CSV: Comment, Designator, Footprint, LCSC (plus the manufacturer part number). */
function bomCsv(c) {
  const q = s => (/[",\n]/.test(s) ? `"${String(s).replace(/"/g, '""')}"` : String(s));
  return ['Comment,Designator,Footprint,LCSC,Manufacturer Part,Quantity', ...bom(c).map(l => [l.value, l.refs.join(','), l.footprint.split(':')[1] || l.footprint, l.lcsc, l.mpn, l.refs.length].map(q).join(','))].join('\n') + '\n';
}

// ================================================================== hand-off to circuit-sim
/** The circuit-sim link payload: { sch (stripped), an } as circuit-sim's share link takes it. */
function simLinkState(c) {
  const s = schematic(c);
  const an = {};
  for (const [k, v] of Object.entries(s.analysis)) if (typeof v === 'string' || typeof v === 'number') an[k] = String(v);
  an.probes = s.analysis.probes; an.currents = s.analysis.currents;
  return { sch: { title: s.title, comps: s.comps.map(k => ({ type: k.type, name: k.name, x: k.x, y: k.y, rot: k.rot || 0, props: Object.fromEntries(Object.entries(k.props).map(([a, b]) => [a, String(b)])) })), wires: s.wires.map(w => [w.x1, w.y1, w.x2, w.y2]), ...(s.audio ? { audio: s.audio } : {}) }, an };
}
/** base64url of a UTF-8 string (circuit-sim's ?s=j… plain-JSON form). */
function b64url(str) {
  const bytes = typeof TextEncoder !== 'undefined' ? new TextEncoder().encode(str) : Buffer.from(str, 'utf8');
  let s = '';
  for (let i = 0; i < bytes.length; i++) s += String.fromCharCode(bytes[i]);
  const b = typeof btoa === 'function' ? btoa(s) : Buffer.from(s, 'binary').toString('base64');
  return b.replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}
const simLink = c => '/tools/circuit-sim/?s=j' + b64url(JSON.stringify(simLinkState(c)));

const API = {
  TYPES, addType, pinsOf, padsOf, group, add, list, get, groupList, groups, circuits, loadAll, search, validate,
  pinNets, isGround, splitPin, sameNets, canonical, UF, Heap,
  simUnits, schematic, schematicConnectivity, bodyCells, simulate, trace, frequency, checks, UNIT,
  BB, bbHole, bbStrip, bbLeads, breadboard, breadboardConnectivity, buildSteps, netColors,
  sbHole, sbName, stripboard, stripboardConnectivity,
  resistorBands, BAND_HEX, valueText, footprintOf, bom, bomCsv, simLinkState, simLink, b64url,
  ldrR, ntcR,
  get CS() { return CS; },
};
if (isNode) module.exports = API;
else root.CircuitLibrary = API;
})(typeof self !== 'undefined' ? self : this);

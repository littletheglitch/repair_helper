// Circuit library — the board side (no DOM): KiCad footprints with their geometry, a 2-layer through-hole
// PCB laid out from a circuit (footprints placed by hand, tracks by a grid maze router), the copper's own
// connectivity, and the files: a KiCad 8 project (.kicad_pro, .kicad_sch, .kicad_pcb with the footprints
// embedded), RS-274X Gerbers, an Excellon drill file and a BOM, zipped. Loaded after circuit-library-core.js
// (window.CircuitLibrary.pcb) and required in node by the tests.
//
// The router: a 0.635 mm (25 mil) grid on both copper layers; A* from the net's tree to the next pad with
// 8-way moves, a bend penalty and a via cost; a cell is usable when the nearest copper of any other net is at
// least half the track width plus the clearance away (a top-two-nets distance field kept per layer) and a move is
// checked exactly against the copper near it. Nets are routed shortest first; a net that fails moves to the
// front and the board is routed again (rip-up and retry).
(function (root) {
'use strict';
const isNode = typeof module !== 'undefined' && module.exports && typeof require === 'function';
const CL = isNode ? require('./circuit-library-core.js') : root.CircuitLibrary;

// ================================================================== footprints (KiCad standard libraries)
// Geometry as in KiCad's libraries (mm, y down, origin at pad 1 unless noted). Silk outlines are simplified.
const rect = (x0, y0, x1, y1) => ({ t: 'poly', pts: [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]] });
const line = (a, b) => ({ t: 'poly', pts: [a, b] });
const circ = (c, r) => ({ t: 'circle', c, r });
const pad = (n, x, y, shape, w, h, drill) => ({ n: String(n), at: [x, y], shape, size: [w, h ?? w], drill });
const FP = {
  'Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal': {
    pads: [pad(1, 0, 0, 'rect', 1.6, 1.6, 0.8), pad(2, 10.16, 0, 'circle', 1.6, 1.6, 0.8)],
    silk: [rect(1.81, -1.37, 8.35, 1.37), line([1.04, 0], [1.81, 0]), line([8.35, 0], [9.12, 0])], crt: [-1.05, -1.5, 11.21, 1.5], ref: [5.08, -2.37],
  },
  'Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm': {
    pads: [pad(1, 0, 0, 'circle', 1.6, 1.6, 0.8), pad(2, 5, 0, 'circle', 1.6, 1.6, 0.8)],
    silk: [rect(-0.12, -1.37, 5.12, 1.37)], crt: [-1.05, -1.5, 6.05, 1.5], ref: [2.5, -2.5],
  },
  'Capacitor_THT:CP_Radial_D5.0mm_P2.00mm': {
    pads: [pad(1, 0, 0, 'rect', 1.6, 1.6, 0.8), pad(2, 2, 0, 'circle', 1.6, 1.6, 0.8)],
    silk: [circ([1, 0], 2.62), line([-1.55, -1.48], [-1.05, -1.48]), line([-1.3, -1.73], [-1.3, -1.23])], crt: [-1.75, -2.75, 3.75, 2.75], ref: [1, -3.75],
  },
  'Capacitor_THT:CP_Radial_D6.3mm_P2.50mm': {
    pads: [pad(1, 0, 0, 'rect', 1.6, 1.6, 0.8), pad(2, 2.5, 0, 'circle', 1.6, 1.6, 0.8)],
    silk: [circ([1.25, 0], 3.27), line([-2.14, -1.7], [-1.44, -1.7]), line([-1.79, -2.05], [-1.79, -1.35])], crt: [-2.35, -3.4, 4.85, 3.4], ref: [1.25, -4.4],
  },
  'Capacitor_THT:CP_Radial_D8.0mm_P3.50mm': {
    pads: [pad(1, 0, 0, 'rect', 1.6, 1.6, 0.8), pad(2, 3.5, 0, 'circle', 1.6, 1.6, 0.8)],
    silk: [circ([1.75, 0], 4.12), line([-2.51, -2.2], [-1.71, -2.2]), line([-2.11, -2.6], [-2.11, -1.8])], crt: [-2.6, -4.25, 6.1, 4.25], ref: [1.75, -5.25],
  },
  'Capacitor_THT:CP_Radial_D10.0mm_P5.00mm': {
    pads: [pad(1, 0, 0, 'rect', 2, 2, 1), pad(2, 5, 0, 'circle', 2, 2, 1)],
    silk: [circ([2.5, 0], 5.12), line([-2.98, -2.7], [-1.98, -2.7]), line([-2.48, -3.2], [-2.48, -2.2])], crt: [-2.75, -5.25, 7.75, 5.25], ref: [2.5, -6.25],
  },
  'LED_THT:LED_D5.0mm': {
    pads: [pad(1, 0, 0, 'rect', 1.8, 1.8, 0.9), pad(2, 2.54, 0, 'circle', 1.8, 1.8, 0.9)],
    silk: [circ([1.27, 0], 2.62), line([-1.29, -1.55], [-1.29, 1.55])], crt: [-1.95, -3.25, 4.5, 3.25], ref: [1.27, -3.96],
  },
  'LED_THT:LED_D3.0mm': {
    pads: [pad(1, 0, 0, 'rect', 1.8, 1.8, 0.9), pad(2, 2.54, 0, 'circle', 1.8, 1.8, 0.9)],
    silk: [circ([1.27, 0], 1.85), line([-0.29, -1.08], [-0.29, 1.08])], crt: [-1.15, -2.25, 3.7, 2.25], ref: [1.27, -2.96],
  },
  'Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal': {
    pads: [pad(1, 0, 0, 'rect', 2.2, 2.2, 1.1), pad(2, 10.16, 0, 'oval', 2.2, 2.2, 1.1)],
    silk: [rect(2.36, -1.47, 7.8, 1.47), line([3.18, -1.47], [3.18, 1.47]), line([3.3, -1.47], [3.3, 1.47]), line([1.34, 0], [2.36, 0]), line([7.8, 0], [8.82, 0])], crt: [-1.35, -1.6, 11.51, 1.6], ref: [5.08, -2.47],
  },
  'Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal': {
    pads: [pad(1, 0, 0, 'rect', 1.6, 1.6, 0.8), pad(2, 7.62, 0, 'oval', 1.6, 1.6, 0.8)],
    silk: [rect(1.69, -1.12, 5.93, 1.12), line([2.29, -1.12], [2.29, 1.12]), line([1.04, 0], [1.69, 0]), line([5.93, 0], [6.58, 0])], crt: [-1.05, -1.25, 8.67, 1.25], ref: [3.81, -2.12],
  },
  'Package_TO_SOT_THT:TO-92_Inline_Wide': {
    pads: [pad(1, 0, 0, 'rect', 1.5, 1.5, 0.8), pad(2, 2.54, 0, 'circle', 1.5, 1.5, 0.8), pad(3, 5.08, 0, 'circle', 1.5, 1.5, 0.8)],
    silk: [line([0.74, 1.85], [4.34, 1.85]), { t: 'arc', c: [2.54, 0], r: 2.6, a0: 200, a1: 340 }], crt: [-1.01, -2.73, 6.09, 2.01], ref: [2.54, -3.56],
  },
  'Package_TO_SOT_THT:TO-220-3_Vertical': {
    pads: [pad(1, 0, 0, 'rect', 1.905, 2, 1.1), pad(2, 2.54, 0, 'oval', 1.905, 2, 1.1), pad(3, 5.08, 0, 'oval', 1.905, 2, 1.1)],
    silk: [rect(-2.58, -3.27, 7.66, 1.371), line([-2.58, -1.76], [7.66, -1.76]), line([0.69, -3.27], [0.69, -1.76]), line([4.391, -3.27], [4.391, -1.76])], crt: [-2.71, -3.4, 7.79, 1.51], ref: [2.54, -4.27],
  },
  'Package_DIP:DIP-8_W7.62mm': {
    pads: [1, 2, 3, 4].map(i => pad(i, 0, (i - 1) * 2.54, i === 1 ? 'rect' : 'oval', 1.6, 1.6, 0.8)).concat([5, 6, 7, 8].map(i => pad(i, 7.62, (8 - i) * 2.54, 'oval', 1.6, 1.6, 0.8))),
    silk: [{ t: 'poly', pts: [[2.81, -1.33], [1.16, -1.33], [1.16, 8.95], [6.46, 8.95], [6.46, -1.33], [4.81, -1.33]] }, { t: 'arc', c: [3.81, -1.33], r: 1, a0: 0, a1: 180 }], crt: [-1.1, -1.55, 8.7, 9.15], ref: [3.81, -2.33],
  },
  'Package_DIP:DIP-4_W7.62mm': {
    pads: [pad(1, 0, 0, 'rect', 1.6, 1.6, 0.8), pad(2, 0, 2.54, 'oval', 1.6, 1.6, 0.8), pad(3, 7.62, 2.54, 'oval', 1.6, 1.6, 0.8), pad(4, 7.62, 0, 'oval', 1.6, 1.6, 0.8)],
    silk: [{ t: 'poly', pts: [[2.81, -1.33], [1.16, -1.33], [1.16, 3.87], [6.46, 3.87], [6.46, -1.33], [4.81, -1.33]] }, { t: 'arc', c: [3.81, -1.33], r: 1, a0: 0, a1: 180 }], crt: [-1.1, -1.55, 8.7, 4.1], ref: [3.81, -2.33],
  },
  'Potentiometer_THT:Potentiometer_Bourns_3296W_Vertical': {
    // Bourns 3296W: three pins in line at 2.54 mm; body 9.53 × 4.83 mm (datasheet)
    pads: [pad(1, 0, 0, 'circle', 1.6, 1.6, 0.8), pad(2, 2.54, 0, 'circle', 1.6, 1.6, 0.8), pad(3, 5.08, 0, 'circle', 1.6, 1.6, 0.8)],
    silk: [rect(-2.23, -3.3, 7.31, 1.53), circ([5.9, -2.3], 0.6)], crt: [-2.48, -3.55, 7.56, 1.78], ref: [2.54, -4.3],
  },
  'Button_Switch_THT:SW_PUSH_6mm': {
    pads: [pad(1, 0, 0, 'circle', 2, 2, 1.1), pad(1, 6.5, 0, 'circle', 2, 2, 1.1), pad(2, 0, 4.5, 'circle', 2, 2, 1.1), pad(2, 6.5, 4.5, 'circle', 2, 2, 1.1)],
    silk: [rect(0.25, -0.98, 6.25, 5.48), circ([3.25, 2.25], 1.75)], crt: [-1.25, -1.5, 7.75, 6], ref: [3.25, -2.3],
  },
  'Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical': {
    pads: [pad(1, 0, 0, 'rect', 1.7, 1.7, 1), pad(2, 0, 2.54, 'oval', 1.7, 1.7, 1)],
    silk: [rect(-1.33, -1.33, 1.33, 3.87)], crt: [-1.8, -1.8, 1.8, 4.35], ref: [0, -2.33],
  },
  'Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical': {
    pads: [pad(1, 0, 0, 'rect', 1.7, 1.7, 1), pad(2, 0, 2.54, 'oval', 1.7, 1.7, 1), pad(3, 0, 5.08, 'oval', 1.7, 1.7, 1)],
    silk: [rect(-1.33, -1.33, 1.33, 6.41)], crt: [-1.8, -1.8, 1.8, 6.85], ref: [0, -2.33],
  },
  'Relay_THT:Relay_SPDT_SANYOU_SRD_Series_Form_C': {
    // KiCad Relay_THT.pretty: pad 1 COM, 2 and 5 the coil, 3 NO, 4 NC (the contact drawn at rest); body 19.8 × 15.6 mm
    pads: [pad(1, 0, 0, 'circle', 3, 3, 1.3), pad(2, 1.95, 6.05, 'circle', 2.5, 2.5, 1), pad(3, 14.15, 6.05, 'circle', 3, 3, 1.3), pad(4, 14.2, -6, 'circle', 3, 3, 1.3), pad(5, 1.95, -5.95, 'circle', 2.5, 2.5, 1)],
    silk: [{ t: 'poly', pts: [[-1.4, -1.2], [-1.4, -7.8], [18.4, -7.8], [18.4, 7.8], [-1.4, 7.8], [-1.4, 1.2]] }, line([2.65, 0.05], [1.85, 0.05]), line([2.65, 0.05], [2.65, 3.65]), line([9.45, 3.65], [2.65, 3.65]), line([9.45, 0.05], [9.45, 3.65]), line([9.45, 0.05], [10.95, 0.05]), line([10.95, 0.05], [15.55, -2.45]), line([14.15, -4.2], [14.15, -1.7]), line([14.15, 4.2], [14.15, 1.75]), rect(4.05, -1.75, 8.05, 1.85), line([8.05, 1.85], [4.05, -1.75])],
    crt: [-1.55, -7.95, 18.55, 7.95], ref: [8.1, 9.2],
  },
  'MountingHole:MountingHole_3.2mm_M3': {
    pads: [{ n: '', at: [0, 0], shape: 'circle', size: [3.2, 3.2], drill: 3.2, npth: true }],
    silk: [], fab: [circ([0, 0], 3.2)], crt: [-3.45, -3.45, 3.45, 3.45], ref: [0, -4.2], noRef: true,
  },
};
// an inductor, an LDR and an NTC thermistor (KiCad 9 library geometry)
Object.assign(FP, {
  'Inductor_THT:L_Radial_D8.7mm_P5.00mm_Fastron_07HCP': {
    pads: [pad(1, 0, 0, 'circle', 2.6, 2.6, 1.3), pad(2, 5, 0, 'circle', 2.6, 2.6, 1.3)],
    silk: [circ([2.5, 0], 4.47)], crt: [-2.1, -4.6, 7.1, 4.6], ref: [2.5, -5.6],
  },
  'OptoDevice:R_LDR_5.1x4.3mm_P3.4mm_Vertical': {
    // GL5528-style 5 mm LDR, leads 3.4 mm apart
    pads: [pad(1, 0, 0, 'circle', 1.5, 1.5, 0.8), pad(2, 3.4, 0, 'circle', 1.5, 1.5, 0.8)],
    silk: [line([0.15, -2.15], [3.2, -2.15]), line([0.15, 2.15], [3.2, 2.15]), { t: 'arc', c: [1.7, 0], r: 2.65, a0: 126, a1: 234 }, { t: 'arc', c: [1.7, 0], r: 2.65, a0: -54, a1: 54 }],
    crt: [-1.13, -2.35, 4.53, 2.35], ref: [1.7, -3.2],
  },
  'Resistor_THT:R_Axial_DIN0204_L3.6mm_D1.6mm_P2.54mm_Vertical': {
    pads: [pad(1, 0, 0, 'rect', 1.4, 1.4, 0.7), pad(2, 2.54, 0, 'circle', 1.4, 1.4, 0.7)],
    silk: [circ([0, 0], 1.0), line([1.0, 0], [1.54, 0])], crt: [-1.25, -1.25, 3.49, 1.25], ref: [1.27, -1.92],
  },
});
const addFootprint = (id, def) => { FP[id] = def; };

// ================================================================== geometry helpers
const D2R = Math.PI / 180;
/** KiCad's footprint transform: local (x, y) rotated by deg (counter-clockwise on screen), then moved to at. */
const xform = (at, deg) => { const c = Math.cos(deg * D2R), s = Math.sin(deg * D2R); return p => [r6(at[0] + p[0] * c + p[1] * s), r6(at[1] - p[0] * s + p[1] * c)]; };
const r6 = v => Math.round(v * 1e6) / 1e6;
function segPtDist(p, a, b) {
  const dx = b[0] - a[0], dy = b[1] - a[1], L = dx * dx + dy * dy;
  let t = L ? ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L : 0;
  t = Math.max(0, Math.min(1, t));
  return Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy);
}
function segsCross(a, b, c, d) {
  const o = (p, q, r) => Math.sign((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]));
  return o(a, b, c) * o(a, b, d) < 0 && o(c, d, a) * o(c, d, b) < 0;
}
const segSegDist = (a, b, c, d) => (segsCross(a, b, c, d) ? 0 : Math.min(segPtDist(a, c, d), segPtDist(b, c, d), segPtDist(c, a, b), segPtDist(d, a, b)));
/** A copper shape as a "capsule set": pads and tracks reduce to a segment with a radius, or a box. */
function shapeOf(o) {
  if (o.kind === 'track') return { seg: [o.a, o.b], r: o.w / 2 };
  if (o.kind === 'via') return { seg: [o.at, o.at], r: o.d / 2 };
  const [w, h] = o.size;
  if (o.shape === 'circle') return { seg: [o.at, o.at], r: w / 2 };
  if (o.shape === 'oval') {
    const r = Math.min(w, h) / 2, half = Math.abs(w - h) / 2;
    return { seg: w > h ? [[o.at[0] - half, o.at[1]], [o.at[0] + half, o.at[1]]] : [[o.at[0], o.at[1] - half], [o.at[0], o.at[1] + half]], r };
  }
  return { box: [o.at[0] - w / 2, o.at[1] - h / 2, o.at[0] + w / 2, o.at[1] + h / 2] };
}
/** Distance from a point to a copper object's edge (negative inside). */
function ptDist(p, o) {
  const s = o._s || (o._s = shapeOf(o));
  if (s.box) {
    const [x0, y0, x1, y1] = s.box, cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
    const dx = Math.abs(p[0] - cx) - (x1 - x0) / 2, dy = Math.abs(p[1] - cy) - (y1 - y0) / 2;
    return Math.hypot(Math.max(dx, 0), Math.max(dy, 0)) + Math.min(Math.max(dx, dy), 0);
  }
  return segPtDist(p, s.seg[0], s.seg[1]) - s.r;
}
/** Distance from a segment (with radius r) to a copper object's edge. */
function segDist(a, b, r, o) {
  const s = o._s || (o._s = shapeOf(o));
  if (s.box) {
    const [x0, y0, x1, y1] = s.box;
    if (ptDist(a, o) <= 0 || ptDist(b, o) <= 0) return -r;
    const E = [[[x0, y0], [x1, y0]], [[x1, y0], [x1, y1]], [[x1, y1], [x0, y1]], [[x0, y1], [x0, y0]]];
    return Math.min(...E.map(([p, q]) => segSegDist(a, b, p, q))) - r;
  }
  return segSegDist(a, b, s.seg[0], s.seg[1]) - s.r - r;
}
const objLayers = o => (o.kind === 'track' ? [o.layer] : ['F', 'B']);
function objBox(o) {
  const s = o._s || (o._s = shapeOf(o));
  if (s.box) return s.box;
  return [Math.min(s.seg[0][0], s.seg[1][0]) - s.r, Math.min(s.seg[0][1], s.seg[1][1]) - s.r, Math.max(s.seg[0][0], s.seg[1][0]) + s.r, Math.max(s.seg[0][1], s.seg[1][1]) + s.r];
}

// ================================================================== the board from a circuit
const RULES = { grid: 0.635, clearance: 0.25, edge: 0.5, track: 0.4, power: 0.6, via: { d: 0.8, drill: 0.4 }, holeGap: 0.5 };
/**
 * Footprints placed: c.pcb = { size: [w, h], parts: { ref: [x, y, rot°] }, mounting: true, title, power: [nets] }.
 * → { w, h, fps: [{ ref, part, id, at, rot, pads: [{ n, pin, net, at, shape, size, drill }] }], pads (flat), holes }
 */
function placement(c) {
  const P = c.pcb || {}, pn = CL.pinNets(c);
  const [w, h] = P.size || [50, 40];
  const fps = [];
  const netOfPad = (part, padNum) => {
    const pins = CL.pinsOf(part);
    for (const pin of pins) if (CL.padsOf(part, pin).includes(padNum)) return { pin, net: pn[`${part.ref}.${pin}`] };
    return { pin: null, net: undefined };
  };
  for (const part of c.parts) {
    const at = (P.parts || {})[part.ref];
    if (!at) throw new Error(`${c.id}: no PCB position for ${part.ref}`);
    const id = CL.footprintOf(part), def = FP[id];
    if (!def) throw new Error(`${c.id}: ${part.ref}: no geometry for footprint ${id}`);
    const T = xform([at[0], at[1]], at[2] || 0);
    const pads = def.pads.map(pd => {
      const { pin, net } = netOfPad(part, pd.n);
      const rot90 = Math.round((at[2] || 0) / 90) % 2 !== 0;
      return { kind: 'pad', n: pd.n, pin, net, ref: part.ref, at: T(pd.at), local: pd.at, shape: pd.shape, size: rot90 ? [pd.size[1], pd.size[0]] : pd.size.slice(), drill: pd.drill, npth: !!pd.npth };
    });
    fps.push({ ref: part.ref, part, id, def, at: [at[0], at[1]], rot: at[2] || 0, pads, T });
  }
  if (P.mounting) {
    const m = 3.5;
    [[m, m], [w - m, m], [m, h - m], [w - m, h - m]].forEach(([x, y], i) => {
      const def = FP['MountingHole:MountingHole_3.2mm_M3'];
      fps.push({ ref: 'H' + (i + 1), part: null, id: 'MountingHole:MountingHole_3.2mm_M3', def, at: [x, y], rot: 0, pads: [{ kind: 'pad', n: '', pin: null, net: undefined, ref: 'H' + (i + 1), at: [x, y], local: [0, 0], shape: 'circle', size: [3.2, 3.2], drill: 3.2, npth: true }], T: xform([x, y], 0) });
    });
  }
  const pads = fps.flatMap(f => f.pads);
  const holes = pads.map(p => ({ at: p.at, d: p.drill, npth: p.npth }));
  return { w, h, fps, pads, holes };
}

/** Net widths: power and ground nets wider. */
function netWidth(c, net) {
  const P = c.pcb || {};
  if ((P.thin || []).includes(net)) return RULES.track;
  if ((P.power || []).includes(net) || CL.isGround(c, net) || /^(VCC|VDD|VIN|V\+|VS|VBAT|12V|9V|5V)$/i.test(net)) return RULES.power;
  return RULES.track;
}

/**
 * Route the board. → { ...placement, tracks: [{ layer 'F'|'B', a, b, w, net }], vias: [{ at, d, drill, net }],
 * unrouted: [net], order, attempts }
 */
function route(c) {
  const B = placement(c);
  const nets = Object.keys(c.nets).filter(n => B.pads.filter(p => p.net === n).length > 1);
  const P = c.pcb || {};
  let order = (P.order || []).filter(n => nets.includes(n)).concat(nets.filter(n => !(P.order || []).includes(n)));
  const span = n => { const ps = B.pads.filter(p => p.net === n); const xs = ps.map(p => p.at[0]), ys = ps.map(p => p.at[1]); return Math.max(...xs) - Math.min(...xs) + Math.max(...ys) - Math.min(...ys); };
  if (!P.order) order.sort((a, b) => span(a) - span(b));
  let best = null;
  const tried = new Set();
  for (let attempt = 0; attempt < (P.attempts || 24); attempt++) {
    const key = order.join('|');
    if (tried.has(key)) break;
    tried.add(key);
    const r = routeOnce(c, B, order);
    if (!best || r.unrouted.length < best.unrouted.length) best = { ...r, order: order.slice(), attempts: attempt + 1 };
    if (!r.unrouted.length) break;
    // the nets that failed go first next time
    order = r.unrouted.concat(order.filter(n => !r.unrouted.includes(n)));
  }
  if (best) best.tracks = splitTees(best.tracks);
  return { ...B, ...best };
}
/** A track that ends on the middle of another track of its net (a T): split that one there, so the joint is an
 *  end-to-end one (KiCad's DRC reports a track end on a segment's middle as dangling). */
function splitTees(tracks) {
  let out = tracks.slice();
  for (const t of tracks) for (const p of [t.a, t.b]) {
    const i = out.findIndex(u => u !== t && u.net === t.net && u.layer === t.layer && Math.hypot(p[0] - u.a[0], p[1] - u.a[1]) > 1e-4 && Math.hypot(p[0] - u.b[0], p[1] - u.b[1]) > 1e-4 && segPtDist(p, u.a, u.b) < 1e-4);
    if (i < 0) continue;
    const u = out[i];
    out.splice(i, 1, { ...u, b: p.slice() }, { ...u, a: p.slice() });
  }
  return out;
}

function routeOnce(c, B, order) {
  const g = RULES.grid, nx = Math.floor(B.w / g) + 1, ny = Math.floor(B.h / g) + 1, N = nx * ny;
  const netId = new Map(); Object.keys(c.nets).forEach((n, i) => netId.set(n, i + 1));
  let other = 100000;
  const idOf = o => (o.net !== undefined && netId.has(o.net) ? netId.get(o.net) : (o._id || (o._id = ++other)));
  // distance field per layer: nearest and second-nearest copper of distinct nets
  const F = { F: field(), B: field() };
  function field() { const d1 = new Float32Array(N).fill(1e9), d2 = new Float32Array(N).fill(1e9), n1 = new Int32Array(N).fill(-1), n2 = new Int32Array(N).fill(-1); return { d1, d2, n1, n2 }; }
  const REACH = Math.max(RULES.power / 2, RULES.via.d / 2) + RULES.clearance + 0.5;   // beyond this a cell reads 'far' (the fast move check relies on it)
  const objs = [];
  const bucket = new Map(), BS = 2.54, bk = (i, j) => i + ',' + j;
  function insert(o) {
    o._id2 = idOf(o);
    objs.push(o);
    const [x0, y0, x1, y1] = objBox(o);
    for (let i = Math.floor((x0 - 1.2) / BS); i <= Math.floor((x1 + 1.2) / BS); i++) for (let j = Math.floor((y0 - 1.2) / BS); j <= Math.floor((y1 + 1.2) / BS); j++) { const k = bk(i, j); if (!bucket.has(k)) bucket.set(k, []); bucket.get(k).push(o); }
    const i0 = Math.max(0, Math.floor((x0 - REACH) / g)), i1 = Math.min(nx - 1, Math.ceil((x1 + REACH) / g));
    const j0 = Math.max(0, Math.floor((y0 - REACH) / g)), j1 = Math.min(ny - 1, Math.ceil((y1 + REACH) / g));
    for (const L of objLayers(o)) {
      const f = F[L];
      for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) {
        const d = ptDist([i * g, j * g], o), k = j * nx + i, id = o._id2;
        if (id === f.n1[k]) { if (d < f.d1[k]) f.d1[k] = d; }
        else if (id === f.n2[k]) { if (d < f.d2[k]) { f.d2[k] = d; if (f.d2[k] < f.d1[k]) { [f.d1[k], f.d2[k]] = [f.d2[k], f.d1[k]]; [f.n1[k], f.n2[k]] = [f.n2[k], f.n1[k]]; } } }
        else if (d < f.d1[k]) { f.d2[k] = f.d1[k]; f.n2[k] = f.n1[k]; f.d1[k] = d; f.n1[k] = id; }
        else if (d < f.d2[k]) { f.d2[k] = d; f.n2[k] = id; }
      }
    }
  }
  const otherDist = (L, k, id) => { const f = F[L]; return f.n1[k] !== id ? f.d1[k] : f.d2[k]; };
  for (const p of B.pads) insert(p);
  const holes = B.pads.map(p => ({ at: p.at, r: p.drill / 2 }));
  const tracks = [], vias = [], unrouted = [];
  const edgeOk = (i, j, m) => { const x = i * g, y = j * g; return x >= m && y >= m && B.w - x >= m && B.h - y >= m; };
  const LAY = ['B', 'F'], COST = { B: 1, F: 1.15 };
  const DIRS = [[1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [1, -1], [-1, 1], [-1, -1]];

  for (const net of order) {
    const id = netId.get(net), w = netWidth(c, net), hw = w / 2, T = hw + RULES.clearance;
    const vr = RULES.via.d / 2, VT = vr + RULES.clearance;
    const pads = B.pads.filter(p => p.net === net);
    // terminals: one per pad, so pads joined inside the part (a tactile switch's pairs) are joined in copper too,
    // as KiCad's DRC expects
    const terms = pads.map((p, i) => ({ key: p.ref + '.' + p.pin + '#' + i, pads: [p] }));
    const padCells = p => { const out = []; const [x0, y0, x1, y1] = objBox(p); for (let i = Math.max(0, Math.ceil(x0 / g)); i <= Math.min(nx - 1, Math.floor(x1 / g)); i++) for (let j = Math.max(0, Math.ceil(y0 / g)); j <= Math.min(ny - 1, Math.floor(y1 / g)); j++) if (ptDist([i * g, j * g], p) < -0.05) out.push(j * nx + i); return out; };
    const tree = new Set();   // "L:k"
    const addTerm = t => { for (const p of t.pads) for (const k of padCells(p)) { tree.add('F:' + k); tree.add('B:' + k); } };
    addTerm(terms[0]);
    let todo = terms.slice(1), failed = false;
    while (todo.length) {
      // nearest terminal to the tree (by pad centre)
      const treePts = [...tree].map(s => +s.slice(2));
      let bi = 0, bd = Infinity;
      todo.forEach((t, ti) => { const p = t.pads[0].at; for (let q = 0; q < treePts.length; q += Math.max(1, Math.floor(treePts.length / 200))) { const k = treePts[q], d = Math.hypot(p[0] - (k % nx) * g, p[1] - Math.floor(k / nx) * g); if (d < bd) { bd = d; bi = ti; } } });
      const t = todo.splice(bi, 1)[0];
      const targets = new Set();
      for (const p of t.pads) for (const k of padCells(p)) { targets.add('F:' + k); targets.add('B:' + k); }
      const goal = t.pads.map(p => p.at);
      const path = astar(tree, targets, goal, id, T, hw, VT);
      if (!path) { failed = true; break; }
      commit(path, net, w);
      for (const s of path) tree.add(s.L + ':' + s.k);
      addTerm(t);
    }
    if (failed) unrouted.push(net);
  }
  return { tracks, vias, unrouted };

  function legal(L, k, id, T) { return otherDist(L, k, id) >= T - 1e-9; }
  function moveOk(L, ka, kb, id, hw) {
    const a = [(ka % nx) * g, Math.floor(ka / nx) * g], b = [(kb % nx) * g, Math.floor(kb / nx) * g];
    const need = hw + RULES.clearance;
    // fast path: both ends well clear of everything
    if (otherDist(L, ka, id) >= need + 0.46 && otherDist(L, kb, id) >= need + 0.46) return true;
    const m = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], list = bucket.get(bk(Math.floor(m[0] / BS), Math.floor(m[1] / BS))) || [];
    for (const o of list) {
      if (o._id2 === id || !objLayers(o).includes(L)) continue;
      if (segDist(a, b, hw, o) < RULES.clearance - 1e-9) return false;
    }
    return true;
  }
  function viaOk(k, id, VT) {
    const i = k % nx, j = Math.floor(k / nx);
    if (!edgeOk(i, j, RULES.via.d / 2 + RULES.edge)) return false;
    if (!legal('F', k, id, VT) || !legal('B', k, id, VT)) return false;
    const p = [i * g, j * g];
    for (const hl of holes) if (Math.hypot(p[0] - hl.at[0], p[1] - hl.at[1]) - hl.r - RULES.via.drill / 2 < RULES.holeGap) return false;
    for (const v of vias) if (Math.hypot(p[0] - v.at[0], p[1] - v.at[1]) - RULES.via.drill < RULES.holeGap) return false;
    return true;
  }
  function astar(tree, targets, goal, id, T, hw, VT) {
    const hfun = k => { const x = (k % nx) * g, y = Math.floor(k / nx) * g; let d = Infinity; for (const p of goal) { const dx = Math.abs(p[0] - x) / g, dy = Math.abs(p[1] - y) / g; d = Math.min(d, Math.max(dx, dy) + 0.414 * Math.min(dx, dy)); } return d; };
    // state = layer (0 B / 1 F), cell, direction (0–7, 8 none)
    const S = (l, k, d) => (k * 2 + l) * 9 + d;
    const gs = new Map(), prev = new Map(), heap = CL.Heap();
    for (const s of tree) {
      const L = s[0], k = +s.slice(2), l = L === 'F' ? 1 : 0;
      const i = k % nx, j = Math.floor(k / nx);
      if (!edgeOk(i, j, hw + RULES.edge)) continue;
      const st = S(l, k, 8);
      gs.set(st, 0); heap.push(hfun(k), st);
    }
    let it = 0;
    while (heap.size && it++ < 400000) {
      const st = heap.pop();
      const d = st % 9, lk = (st - d) / 9, l = lk % 2, k = (lk - l) / 2, L = LAY[l];
      const gc = gs.get(st);
      if (targets.has(L + ':' + k) && !tree.has(L + ':' + k)) {
        const out = [];
        let cur = st;
        for (;;) { const dd = cur % 9, lk2 = (cur - dd) / 9, l2 = lk2 % 2; out.push({ L: LAY[l2], k: (lk2 - l2) / 2 }); if (!prev.has(cur)) break; cur = prev.get(cur); }
        return out.reverse();
      }
      const i = k % nx, j = Math.floor(k / nx);
      for (let nd = 0; nd < 8; nd++) {
        const [dx, dy] = DIRS[nd], ni = i + dx, nj = j + dy;
        if (ni < 0 || nj < 0 || ni >= nx || nj >= ny) continue;
        const nk = nj * nx + ni;
        if (!edgeOk(ni, nj, hw + RULES.edge)) continue;
        const isT = targets.has(L + ':' + nk);
        if (!isT && !legal(L, nk, id, T)) continue;
        if (dx && dy && (!legal(L, j * nx + ni, id, T) || !legal(L, nj * nx + i, id, T))) continue;
        if (!moveOk(L, k, nk, id, hw)) continue;
        const turn = d !== 8 && d !== nd ? (Math.abs(d - nd) === 1 && d >> 2 === nd >> 2 ? 0.6 : 0.35) : 0;
        const cost = gc + (dx && dy ? 1.414 : 1) * COST[L] + turn;
        const ns = S(l, nk, nd);
        if (gs.has(ns) && gs.get(ns) <= cost) continue;
        gs.set(ns, cost); prev.set(ns, st); heap.push(cost + hfun(nk), ns);
      }
      // change layer with a via (not inside a pad: pads already join both layers)
      const ol = 1 - l, OL = LAY[ol];
      const inPadOrTree = targets.has(OL + ':' + k) || tree.has(OL + ':' + k);
      if (inPadOrTree || viaOk(k, id, VT)) {
        const cost = gc + (inPadOrTree ? 0.5 : 8);
        const ns = S(ol, k, 8);
        if (!gs.has(ns) || gs.get(ns) > cost) { gs.set(ns, cost); prev.set(ns, st); heap.push(cost + hfun(k), ns); }
      }
    }
    return null;
  }
  function commit(path, net, w) {
    // straight runs per layer; a via where the layer changes outside a pad
    const P = path.map(s => ({ L: s.L, x: r6((s.k % nx) * g), y: r6(Math.floor(s.k / nx) * g), k: s.k }));
    let start = 0;
    const padAt = (x, y) => B.pads.some(p => p.net === net && ptDist([x, y], p) < 0);
    for (let i = 1; i <= P.length; i++) {
      const end = i === P.length || P[i].L !== P[start].L;
      if (!end) continue;
      const run = P.slice(start, i);
      // merge collinear steps
      const pts = [run[0]];
      for (let q = 1; q < run.length; q++) {
        if (pts.length >= 2) {
          const a = pts[pts.length - 2], b = pts[pts.length - 1], cc = run[q];
          if (Math.sign(b.x - a.x) === Math.sign(cc.x - b.x) && Math.sign(b.y - a.y) === Math.sign(cc.y - b.y) && Math.abs((b.x - a.x) * (cc.y - b.y) - (b.y - a.y) * (cc.x - b.x)) < 1e-9) { pts[pts.length - 1] = cc; continue; }
        }
        pts.push(run[q]);
      }
      for (let q = 1; q < pts.length; q++) { const t = { kind: 'track', layer: run[0].L, a: [pts[q - 1].x, pts[q - 1].y], b: [pts[q].x, pts[q].y], w, net }; tracks.push(t); insert(t); }
      if (i < P.length && !padAt(P[i].x, P[i].y)) { const v = { kind: 'via', at: [P[i].x, P[i].y], d: RULES.via.d, drill: RULES.via.drill, net }; vias.push(v); insert(v); holes.push({ at: v.at, r: v.drill / 2 }); }
      start = i;
    }
  }
}

// ================================================================== the copper's own connectivity
/** Pins joined by copper (pads, tracks, vias overlapping on a layer; pads of one pin joined inside the part). */
function pcbConnectivity(c, R = route(c)) {
  const objs = [...R.pads.filter(p => !p.npth), ...R.tracks.map(t => ({ ...t, kind: 'track' })), ...R.vias.map(v => ({ ...v, kind: 'via' }))];
  const uf = CL.UF();
  objs.forEach((o, i) => { o._i = i; delete o._s; });
  for (let i = 0; i < objs.length; i++) for (let j = i + 1; j < objs.length; j++) {
    const a = objs[i], b = objs[j];
    if (!objLayers(a).some(L => objLayers(b).includes(L))) continue;
    const [ax0, ay0, ax1, ay1] = objBox(a), [bx0, by0, bx1, by1] = objBox(b);
    if (ax0 > bx1 || bx0 > ax1 || ay0 > by1 || by0 > ay1) continue;
    const d = a.kind === 'track' ? segDist(a.a, a.b, a.w / 2, b) : b.kind === 'track' ? segDist(b.a, b.b, b.w / 2, a) : a.kind === 'via' ? ptDist(a.at, b) - a.d / 2 : b.kind === 'via' ? ptDist(b.at, a) - b.d / 2 : Math.min(...[a.at].map(p => ptDist(p, b))) - (a.shape === 'circle' ? a.size[0] / 2 : 0);
    if (d <= 1e-6) uf.union(i, j);
  }
  const out = {};
  for (const p of objs) if (p.kind === 'pad' && p.pin) {
    const key = `${p.ref}.${p.pin}`;
    if (out[key] !== undefined) uf.union(out[key], p._i);
    out[key] = p._i;
  }
  for (const k of Object.keys(out)) out[k] = uf.find(out[k]);
  return out;
}

// ================================================================== silkscreen: a small single-stroke font
// Glyphs on a 4 × 6 grid (y down, baseline at 6); "x y x y …" polylines separated by "|".
const GLYPHS = {
  A: '0 6 0 2 2 0 4 2 4 6|0 3.5 4 3.5', B: '0 6 0 0 3 0 4 1 4 2 3 3 0 3|3 3 4 4 4 5 3 6 0 6', C: '4 1 3 0 1 0 0 1 0 5 1 6 3 6 4 5', D: '0 0 0 6 3 6 4 5 4 1 3 0 0 0',
  E: '4 0 0 0 0 6 4 6|0 3 3 3', F: '4 0 0 0 0 6|0 3 3 3', G: '4 1 3 0 1 0 0 1 0 5 1 6 3 6 4 5 4 3 2 3', H: '0 0 0 6|4 0 4 6|0 3 4 3', I: '1 0 3 0|2 0 2 6|1 6 3 6',
  J: '4 0 4 5 3 6 1 6 0 5', K: '0 0 0 6|4 0 0 4|1.3 3 4 6', L: '0 0 0 6 4 6', M: '0 6 0 0 2 3 4 0 4 6', N: '0 6 0 0 4 6 4 0', O: '1 0 3 0 4 1 4 5 3 6 1 6 0 5 0 1 1 0',
  P: '0 6 0 0 3 0 4 1 4 2 3 3 0 3', Q: '1 0 3 0 4 1 4 5 3 6 1 6 0 5 0 1 1 0|2.5 4.5 4 6.2', R: '0 6 0 0 3 0 4 1 4 2 3 3 0 3|2 3 4 6', S: '4 1 3 0 1 0 0 1 0 2 1 3 3 3 4 4 4 5 3 6 1 6 0 5',
  T: '0 0 4 0|2 0 2 6', U: '0 0 0 5 1 6 3 6 4 5 4 0', V: '0 0 2 6 4 0', W: '0 0 1 6 2 3 3 6 4 0', X: '0 0 4 6|4 0 0 6', Y: '0 0 2 3 4 0|2 3 2 6', Z: '0 0 4 0 0 6 4 6',
  0: '1 0 3 0 4 1 4 5 3 6 1 6 0 5 0 1 1 0|0.5 5 3.5 1', 1: '1 1 2 0 2 6|1 6 3 6', 2: '0 1 1 0 3 0 4 1 4 2 0 6 4 6', 3: '0 1 1 0 3 0 4 1 4 2 3 3 1 3|3 3 4 4 4 5 3 6 1 6 0 5',
  4: '3 6 3 0 0 4 4 4', 5: '4 0 0 0 0 3 3 3 4 4 4 5 3 6 0 6', 6: '3 0 1 0 0 1 0 5 1 6 3 6 4 5 4 4 3 3 0 3', 7: '0 0 4 0 1 6', 8: '1 0 3 0 4 1 4 2 3 3 1 3 0 2 0 1 1 0|1 3 0 4 0 5 1 6 3 6 4 5 4 4 3 3',
  9: '4 3 1 3 0 2 0 1 1 0 3 0 4 1 4 5 3 6 1 6', '-': '1 3 3 3', '+': '0 3 4 3|2 1 2 5', '.': '2 5.4 2 6', '/': '0 6 4 0', ':': '2 1.4 2 2|2 4 2 4.6', '(': '3 0 2 1 2 5 3 6', ')': '1 0 2 1 2 5 1 6', ',': '2 5.2 1.4 7', '=': '0 2 4 2|0 4 4 4', '%': '0 6 4 0|0 0 1 1|3 5 4 6',
};
/** Text → polylines in mm: left baseline at (x, y), cap height size. */
function strokeText(text, x, y, size, anchor = 'start') {
  const s = size / 6, adv = 5.6 * s;
  const str = String(text).toUpperCase().replace(/Ω/g, 'R').replace(/µ/g, 'U').replace(/[^A-Z0-9\-+./:(),=% ]/g, '');
  const width = str.length * adv - 1.6 * s;
  let ox = anchor === 'middle' ? x - width / 2 : anchor === 'end' ? x - width : x;
  const out = [];
  for (const ch of str) {
    const gl = GLYPHS[ch];
    if (gl) for (const part of gl.split('|')) { const n = part.trim().split(/\s+/).map(Number); const pts = []; for (let i = 0; i + 1 < n.length; i += 2) pts.push([r6(ox + n[i] * s), r6(y - (6 - n[i + 1]) * s)]); out.push(pts); }
    ox += adv;
  }
  return { polys: out, width };
}

/** Silkscreen polylines (board mm) for footprints, references and the title, kept clear of the pads. */
function silk(c, R) {
  const W = 0.15, keep = 0.2 + 0.05;   // line width; clearance from the solder-mask opening
  const polys = [];
  for (const f of R.fps) {
    for (const s of f.def.silk || []) polys.push(...shapePolys(s).map(pts => pts.map(f.T)));
    if (!f.def.noRef) { const at = ((c.pcb || {}).labels || {})[f.ref] || f.T(f.def.ref); polys.push(...strokeText(f.ref, at[0], at[1] + 0.5, 1.0, 'middle').polys); }
  }
  const P = c.pcb || {};
  const title = P.title || c.title;
  if (title) {
    const at = P.titleAt || [2, R.h - 1.6];
    polys.push(...fitText(title, at[0], at[1], 1.2, R.w - at[0] - 2));
  }
  // clip: drop pieces of lines that come within keep of a pad's copper
  const out = [];
  for (const pts of polys) {
    let cur = [];
    for (let i = 1; i < pts.length; i++) {
      const a = pts[i - 1], b = pts[i], n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 0.1));
      for (let k = 0; k <= n; k++) {
        if (k === 0 && i > 1) continue;
        const p = [r6(a[0] + (b[0] - a[0]) * k / n), r6(a[1] + (b[1] - a[1]) * k / n)];
        const bad = R.pads.some(pd => ptDist(p, pd) < keep + W / 2) || p[0] < W || p[1] < W || p[0] > R.w - W || p[1] > R.h - W;
        if (bad) { if (cur.length > 1) out.push(simplifyLine(cur)); cur = []; }
        else cur.push(p);
      }
    }
    if (cur.length > 1) out.push(simplifyLine(cur));
  }
  return { polys: out, width: W };
}
/** Footprints whose courtyard the board title runs into (it should sit in a clear strip). */
function titleClashes(c, R) {
  const P = c.pcb || {}, at = P.titleAt || [2, R.h - 1.6], t = strokeText(P.title || c.title, at[0], at[1], 1.2);
  const tb = [at[0], at[1] - 1.2, at[0] + Math.min(t.width, R.w - at[0] - 2), at[1]];
  return R.fps.filter(f => {
    if (!f.def.crt) return false;
    const [x0, y0, x1, y1] = f.def.crt, pts = [[x0, y0], [x1, y0], [x0, y1], [x1, y1]].map(f.T);
    const bx0 = Math.min(...pts.map(p => p[0])), bx1 = Math.max(...pts.map(p => p[0])), by0 = Math.min(...pts.map(p => p[1])), by1 = Math.max(...pts.map(p => p[1]));
    return !(bx1 < tb[0] || bx0 > tb[2] || by1 < tb[1] || by0 > tb[3]);
  }).map(f => f.ref);
}
function fitText(text, x, y, size, maxW) {
  let t = strokeText(text, x, y, size);
  while (t.width > maxW && size > 1.0) { size -= 0.1; t = strokeText(text, x, y, size); }
  return t.polys;
}
function simplifyLine(pts) {
  const out = [pts[0]];
  for (let i = 1; i < pts.length - 1; i++) {
    const a = out[out.length - 1], b = pts[i], c2 = pts[i + 1];
    if (Math.abs((b[0] - a[0]) * (c2[1] - a[1]) - (b[1] - a[1]) * (c2[0] - a[0])) < 1e-6) continue;
    out.push(b);
  }
  out.push(pts[pts.length - 1]);
  return out;
}
function shapePolys(s) {
  if (s.t === 'poly') return [s.pts];
  if (s.t === 'circle') return [Array.from({ length: 49 }, (_, i) => [s.c[0] + s.r * Math.cos(i * Math.PI / 24), s.c[1] + s.r * Math.sin(i * Math.PI / 24)])];
  if (s.t === 'arc') { const n = 24, pts = []; for (let i = 0; i <= n; i++) { const a = (s.a0 + (s.a1 - s.a0) * i / n) * D2R; pts.push([s.c[0] + s.r * Math.cos(a), s.c[1] + s.r * Math.sin(a)]); } return [pts]; }
  return [];
}

// ================================================================== KiCad files
let uuidSeed = 1;
/** Deterministic UUIDs (stable files for tests and diffs). */
function uuid(key) {
  let h1 = 0x811c9dc5, h2 = 0x1234567;
  const s = String(key) + '#' + (uuidSeed++);
  for (let i = 0; i < s.length; i++) { h1 = Math.imul(h1 ^ s.charCodeAt(i), 16777619) >>> 0; h2 = Math.imul(h2 ^ s.charCodeAt(i), 2246822519) >>> 0; }
  const hex = (h1.toString(16).padStart(8, '0') + h2.toString(16).padStart(8, '0') + (h1 ^ h2).toString(16).padStart(8, '0') + Math.imul(h1, 31).toString(16).padStart(8, '0').slice(0, 8)).slice(0, 32);
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-4${hex.slice(13, 16)}-8${hex.slice(17, 20)}-${hex.slice(20, 32)}`;
}
const q = s => '"' + String(s).replace(/\\/g, '\\\\').replace(/"/g, '\\"').replace(/\n/g, '\\n') + '"';
const n4 = v => String(+(+v).toFixed(4));
const OX = 100, OY = 70;   // the board's top-left corner on the KiCad page
const FONT = '(effects (font (size 1 1) (thickness 0.15)))';
const slug = c => c.id.replace(/[^\w-]+/g, '_');

/** The .kicad_pcb text. */
function kicadPcb(c, R = route(c)) {
  uuidSeed = 1;
  const nets = [''].concat(Object.keys(c.nets));
  const code = n => (n === undefined ? 0 : nets.indexOf(n));
  const L = [];
  L.push(`(kicad_pcb (version 20240108) (generator "geekychris_circuit_library") (generator_version "8.0")`);
  L.push(`  (general (thickness 1.6) (legacy_teardrops no))`, `  (paper "A4")`);
  L.push(`  (title_block (title ${q(c.title)}) (date "2026-11-05") (rev "1") (company "geekychris.github.io/tools/circuit-library"))`);
  L.push(`  (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (32 "B.Adhes" user "B.Adhesive") (33 "F.Adhes" user "F.Adhesive") (34 "B.Paste" user) (35 "F.Paste" user) (36 "B.SilkS" user "B.Silkscreen") (37 "F.SilkS" user "F.Silkscreen") (38 "B.Mask" user) (39 "F.Mask" user) (40 "Dwgs.User" user "User.Drawings") (41 "Cmts.User" user "User.Comments") (44 "Edge.Cuts" user) (45 "Margin" user) (46 "B.CrtYd" user "B.Courtyard") (47 "F.CrtYd" user "F.Courtyard") (48 "B.Fab" user) (49 "F.Fab" user))`);
  L.push(`  (setup (pad_to_mask_clearance 0.05) (allow_soldermask_bridges_in_footprints no) (pcbplotparams (layerselection 0x00010fc_ffffffff) (plot_on_all_layers_selection 0x0000000_00000000) (usegerberextensions no) (usegerberattributes yes) (usegerberadvancedattributes yes) (creategerberjobfile yes) (svgprecision 4) (excludeedgelayer yes) (plotframeref no) (viasonmask no) (mode 1) (useauxorigin no) (hpglpennumber 1) (hpglpenspeed 20) (hpglpendiameter 15.000000) (pdf_front_fp_property_popups yes) (pdf_back_fp_property_popups yes) (dxfpolygonmode yes) (dxfimperialunits yes) (dxfusepcbnewfont yes) (psnegative no) (psa4output no) (plotreference yes) (plotvalue yes) (plotfptext yes) (plotinvisibletext no) (sketchpadsonfab no) (subtractmaskfromsilk no) (outputformat 1) (mirror no) (drillshape 1) (scaleselection 1) (outputdirectory "")))`);
  nets.forEach((n, i) => L.push(`  (net ${i} ${q(n)})`));
  for (const f of R.fps) {
    const at = [OX + f.at[0], OY + f.at[1]];
    L.push(`  (footprint ${q(f.id)} (layer "F.Cu") (uuid ${q(uuid(f.ref))}) (at ${n4(at[0])} ${n4(at[1])}${f.rot ? ' ' + f.rot : ''})`);
    const part = f.part;
    L.push(`    (property "Reference" ${q(f.ref)} (at ${n4(f.def.ref[0])} ${n4(f.def.ref[1])}${f.rot ? ' ' + f.rot : ''}) (layer "F.SilkS")${f.def.noRef ? ' (hide yes)' : ''} (uuid ${q(uuid(f.ref + 'r'))}) ${FONT})`);
    L.push(`    (property "Value" ${q(part ? CL.valueText(part) : 'MountingHole')} (at ${n4(f.def.ref[0])} ${n4((f.def.crt ? f.def.crt[3] : 0) + 1)}${f.rot ? ' ' + f.rot : ''}) (layer "F.Fab") (uuid ${q(uuid(f.ref + 'v'))}) ${FONT})`);
    L.push(`    (property "Footprint" ${q(f.id)} (at 0 0${f.rot ? ' ' + f.rot : ''}) (layer "F.Fab") (hide yes) (uuid ${q(uuid(f.ref + 'f'))}) ${FONT})`);
    if (part && part.mpn) L.push(`    (property "MPN" ${q(part.mpn)} (at 0 0${f.rot ? ' ' + f.rot : ''}) (layer "F.Fab") (hide yes) (uuid ${q(uuid(f.ref + 'm'))}) ${FONT})`);
    if (part && part.lcsc) L.push(`    (property "LCSC" ${q(part.lcsc)} (at 0 0${f.rot ? ' ' + f.rot : ''}) (layer "F.Fab") (hide yes) (uuid ${q(uuid(f.ref + 'l'))}) ${FONT})`);
    L.push(`    (attr ${f.part ? 'through_hole' : 'exclude_from_pos_files exclude_from_bom'})`);
    for (const s of f.def.silk || []) for (const pts of shapePolys(s)) for (let i = 1; i < pts.length; i++) L.push(`    (fp_line (start ${n4(pts[i - 1][0])} ${n4(pts[i - 1][1])}) (end ${n4(pts[i][0])} ${n4(pts[i][1])}) (stroke (width 0.15) (type solid)) (layer "F.SilkS") (uuid ${q(uuid(f.ref + 's'))}))`);
    for (const s of f.def.fab || []) for (const pts of shapePolys(s)) for (let i = 1; i < pts.length; i++) L.push(`    (fp_line (start ${n4(pts[i - 1][0])} ${n4(pts[i - 1][1])}) (end ${n4(pts[i][0])} ${n4(pts[i][1])}) (stroke (width 0.1) (type solid)) (layer "F.Fab") (uuid ${q(uuid(f.ref + 'b'))}))`);
    if (f.def.crt) { const [x0, y0, x1, y1] = f.def.crt; L.push(`    (fp_rect (start ${n4(x0)} ${n4(y0)}) (end ${n4(x1)} ${n4(y1)}) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd") (uuid ${q(uuid(f.ref + 'c'))}))`); }
    for (const p of f.pads) {
      const kind = p.npth ? 'np_thru_hole' : 'thru_hole';
      const def = f.def.pads.find(d => d.n === p.n && d.at[0] === p.local[0] && d.at[1] === p.local[1]);
      const net = p.net !== undefined ? ` (net ${code(p.net)} ${q(p.net)})` : '';
      const pinfn = p.pin ? ` (pinfunction ${q(p.pin)}) (pintype "passive")` : '';
      L.push(`    (pad ${q(p.n)} ${kind} ${def.shape} (at ${n4(def.at[0])} ${n4(def.at[1])}${f.rot ? ' ' + f.rot : ''}) (size ${n4(def.size[0])} ${n4(def.size[1])}) (drill ${n4(def.drill)}) (layers "*.Cu" "*.Mask") (remove_unused_layers no)${net}${pinfn} (uuid ${q(uuid(f.ref + 'p' + p.n))}))`);
    }
    L.push(`  )`);
  }
  for (const t of R.tracks) L.push(`  (segment (start ${n4(OX + t.a[0])} ${n4(OY + t.a[1])}) (end ${n4(OX + t.b[0])} ${n4(OY + t.b[1])}) (width ${n4(t.w)}) (layer ${t.layer === 'F' ? '"F.Cu"' : '"B.Cu"'}) (net ${code(t.net)}) (uuid ${q(uuid('t'))}))`);
  for (const v of R.vias) L.push(`  (via (at ${n4(OX + v.at[0])} ${n4(OY + v.at[1])}) (size ${n4(v.d)}) (drill ${n4(v.drill)}) (layers "F.Cu" "B.Cu") (net ${code(v.net)}) (uuid ${q(uuid('v'))}))`);
  L.push(`  (gr_rect (start ${OX} ${OY}) (end ${n4(OX + R.w)} ${n4(OY + R.h)}) (stroke (width 0.1) (type default)) (fill none) (layer "Edge.Cuts") (uuid ${q(uuid('edge'))}))`);
  const P = c.pcb || {}, ta = P.titleAt || [2, R.h - 1.6];
  L.push(`  (gr_text ${q(P.title || c.title)} (at ${n4(OX + ta[0])} ${n4(OY + ta[1])} 0) (layer "F.SilkS") (uuid ${q(uuid('title'))}) (effects (font (size 1.2 1.2) (thickness 0.15)) (justify left bottom)))`);
  L.push(`)`);
  return L.join('\n') + '\n';
}

/** Lib symbol graphics for a circuit-sim part type, in circuit-sim grid units (y down). */
function symBody(type) {
  const P = pts => ({ t: 'poly', pts }), Rc = (x0, y0, x1, y1) => ({ t: 'rect', a: [x0, y0], b: [x1, y1] }), Ci = (x, y, r) => ({ t: 'circle', c: [x, y], r });
  switch (type) {
    case 'R': return [Rc(-1.2, -0.4, 1.2, 0.4)];
    case 'C': return [P([[-0.25, -0.7], [-0.25, 0.7]]), P([[0.25, -0.7], [0.25, 0.7]]), P([[-1.2, 0], [-0.25, 0]]), P([[0.25, 0], [1.2, 0]])];
    case 'L': return [Rc(-1.4, -0.35, 1.4, 0.35)];
    case 'V': case 'I': return [Ci(0, 0, 0.8), P([[-1.2, 0], [-0.8, 0]]), P([[0.8, 0], [1.2, 0]])];
    case 'D': case 'LED': case 'ZD': return [P([[-0.5, -0.6], [0.5, 0], [-0.5, 0.6], [-0.5, -0.6]]), P([[0.5, -0.6], [0.5, 0.6]]), P([[-1.2, 0], [-0.5, 0]]), P([[0.5, 0], [1.2, 0]])];
    case 'SW': case 'PUSH': return [P([[-1.2, 0], [-0.8, 0]]), P([[0.8, 0], [1.2, 0]]), P([[-1, -0.55], [1, -0.55]]), P([[0, -0.55], [0, -1.05]])];
    case 'SPDT': return [P([[-1.2, 0], [-0.8, 0]]), P([[-0.8, 0], [0.75, -0.85]])];
    case 'POT': return [Rc(-1.2, -0.4, 1.2, 0.4), P([[0, -1], [0, -0.45]])];
    case 'NPN': case 'PNP': return [Ci(-0.2, 0, 1.1), P([[-0.6, -0.8], [-0.6, 0.8]]), P([[-0.6, -0.35], [0, -1]]), P([[-0.6, 0.35], [0, 1]])];
    case 'NMOS': case 'PMOS': return [P([[-0.8, -0.7], [-0.8, 0.7]]), P([[-0.5, -0.8], [-0.5, 0.8]]), P([[-0.5, -0.6], [0, -0.6], [0, -1]]), P([[-0.5, 0.6], [0, 0.6], [0, 1]])];
    case 'OA': case 'OA5': return [P([[-1.2, -1.6], [-1.2, 1.6], [1.4, 0], [-1.2, -1.6]])];
    case 'NE555': case 'LM386': return [Rc(-2, -4, 2, 4)];
    case 'REG78': case 'LM317': return [Rc(-2, -1, 2, 1)];
    case 'OPTO': case 'RELAY': return [Rc(-2, -2, 2, 2)];
    default: return [Rc(-1, -1, 1, 1)];
  }
}
/** The .kicad_sch text, drawn as the circuit-sim schematic is (2.54 mm per grid step), with net labels. */
function kicadSch(c, sch = CL.schematic(c)) {
  uuidSeed = 1;
  const S = CL.CS.SCH, U = 2.54;
  const units = CL.simUnits(c);
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const k of sch.comps) { x0 = Math.min(x0, k.x - 4); x1 = Math.max(x1, k.x + 4); y0 = Math.min(y0, k.y - 4); y1 = Math.max(y1, k.y + 4); }
  for (const w of sch.wires) { x0 = Math.min(x0, w.x1, w.x2); x1 = Math.max(x1, w.x1, w.x2); y0 = Math.min(y0, w.y1, w.y2); y1 = Math.max(y1, w.y1, w.y2); }
  const ox = Math.round((297 / 2) / U - (x0 + x1) / 2), oy = Math.round((210 / 2) / U - (y0 + y1) / 2);
  const X = x => n4((x + ox) * U), Y = y => n4((y + oy) * U);
  const rootU = uuid('root');
  const L = [`(kicad_sch (version 20231120) (generator "eeschema") (generator_version "8.0") (uuid ${q(rootU)}) (paper "A4")`,
    `  (title_block (title ${q(c.title)}) (date "2026-11-05") (rev "1") (company "geekychris.github.io/tools/circuit-library"))`, `  (lib_symbols`];
  // one lib symbol per part type signature
  const libOf = new Map();
  const partUnits = new Map();
  for (const u of units) { if (!partUnits.has(u.part.ref)) partUnits.set(u.part.ref, []); partUnits.get(u.part.ref).push(u); }
  const pinDir = (px, py) => (Math.abs(px) >= Math.abs(py) ? (px < 0 ? 0 : 180) : (py < 0 ? 270 : 90));
  for (const [ref, us] of partUnits) {
    const part = us[0].part;
    const sig = part.type + ':' + us.map(u => u.type + '(' + u.pins.join(',') + ')').join('/');
    if (libOf.has(sig)) continue;
    const name = `CircuitLibrary:${part.type}${libOf.size ? '_' + libOf.size : ''}`;
    libOf.set(sig, name);
    const short = name.split(':')[1];
    const box = ['NE555', 'LM386', 'REG78', 'LM317', 'OPTO', 'OA5'].includes(us[0].type);
    L.push(`    (symbol ${q(name)} ${box ? '' : '(pin_names (offset 0) hide) '}(exclude_from_sim no) (in_bom yes) (on_board yes)`,
      `      (property "Reference" ${q(ref.replace(/\d+$/, ''))} (at 0 ${n4(-3 * U)} 0) (effects (font (size 1.27 1.27))))`,
      `      (property "Value" ${q(short)} (at 0 ${n4(3 * U)} 0) (effects (font (size 1.27 1.27))))`,
      `      (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))`,
      `      (property "Datasheet" "~" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))`,
      `      (property "Description" ${q(CL.TYPES[part.type].label)} (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))`);
    us.forEach((u, ui) => {
      const body = symBody(u.type);
      const g = body.map(b => {
        if (b.t === 'rect') return `(rectangle (start ${n4(b.a[0] * U)} ${n4(-b.a[1] * U)}) (end ${n4(b.b[0] * U)} ${n4(-b.b[1] * U)}) (stroke (width 0.254) (type default)) (fill (type background)))`;
        if (b.t === 'circle') return `(circle (center ${n4(b.c[0] * U)} ${n4(-b.c[1] * U)}) (radius ${n4(b.r * U)}) (stroke (width 0.254) (type default)) (fill (type none)))`;
        return `(polyline (pts ${b.pts.map(p => `(xy ${n4(p[0] * U)} ${n4(-p[1] * U)})`).join(' ')}) (stroke (width 0.254) (type default)) (fill (type none)))`;
      });
      L.push(`      (symbol ${q(`${short}_${ui + 1}_1`)} ${g.join(' ')}`);
      const pins = S.PARTS[u.type].pins;
      pins.forEach(([px, py], i) => {
        const pin = u.pins[i], pad = CL.padsOf(part, pin)[0];
        const len = box ? 1 : (u.type === 'NPN' || u.type === 'PNP' || u.type === 'NMOS' || u.type === 'PMOS') && Math.abs(px) < 1 ? 1 : 0.8;
        L.push(`        (pin passive line (at ${n4(px * U)} ${n4(-py * U)} ${pinDir(px, -py) === 90 ? 270 : pinDir(px, -py) === 270 ? 90 : pinDir(px, -py)}) (length ${n4(len * U)}) (name ${q(pin)} (effects (font (size 1.016 1.016)))) (number ${q(pad)} (effects (font (size 1.016 1.016)))))`);
      });
      L.push(`      )`);
    });
    L.push(`    )`);
  }
  // ground: a power symbol
  L.push(`    (symbol "CircuitLibrary:GND" (power) (pin_names (offset 0) hide) (exclude_from_sim no) (in_bom yes) (on_board yes)`,
    `      (property "Reference" "#PWR" (at 0 -6.35 0) (effects (font (size 1.27 1.27)) (hide yes)))`, `      (property "Value" ${q(c.ground || 'GND')} (at 0 -3.81 0) (effects (font (size 1.27 1.27))))`,
    `      (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))`, `      (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))`,
    `      (property "Description" "Ground" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))`,
    `      (symbol "GND_0_1" (polyline (pts (xy 0 0) (xy 0 -1.27) (xy 1.27 -1.27) (xy 0 -2.54) (xy -1.27 -1.27) (xy 0 -1.27)) (stroke (width 0) (type default)) (fill (type none))))`,
    `      (symbol "GND_1_1" (pin power_in line (at 0 0 270) (length 0) hide (name "GND" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27))))))`,
    `    )`,
    // a power flag on ground, so KiCad's ERC sees the ground pins driven
    `    (symbol "CircuitLibrary:PWR_FLAG" (power) (pin_numbers hide) (pin_names (offset 0) hide) (exclude_from_sim no) (in_bom yes) (on_board yes)`,
    `      (property "Reference" "#FLG" (at 0 1.905 0) (effects (font (size 1.27 1.27)) (hide yes)))`, `      (property "Value" "PWR_FLAG" (at 0 3.81 0) (effects (font (size 1.27 1.27)) (hide yes)))`,
    `      (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))`, `      (property "Datasheet" "~" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))`,
    `      (property "Description" "Special symbol for telling ERC where power comes from" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))`,
    `      (symbol "PWR_FLAG_0_0" (pin power_out line (at 0 0 90) (length 0) (name "~" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27))))))`,
    `    )`, `  )`);
  // wires: split where another wire ends or a pin sits on them, junction dots where three or more meet
  const pts = new Map();
  const bump = (x, y) => pts.set(x + ',' + y, (pts.get(x + ',' + y) || 0) + 1);
  for (const w of sch.wires) { bump(w.x1, w.y1); bump(w.x2, w.y2); }
  for (const k of sch.comps) if (k.type !== 'PROBE') for (const [x, y] of S.pinPoints(k)) bump(x, y);
  const cuts = [...pts.keys()].map(s => s.split(',').map(Number));
  const segs = [];
  for (const w of sch.wires) {
    const on = cuts.filter(([x, y]) => (w.x1 === w.x2 ? x === w.x1 && y > Math.min(w.y1, w.y2) && y < Math.max(w.y1, w.y2) : y === w.y1 && x > Math.min(w.x1, w.x2) && x < Math.max(w.x1, w.x2)));
    const all = [[w.x1, w.y1], ...on, [w.x2, w.y2]].sort((a, b) => (a[0] - b[0]) || (a[1] - b[1]));
    for (let i = 1; i < all.length; i++) segs.push([all[i - 1], all[i]]);
    for (const [x, y] of on) pts.set(x + ',' + y, pts.get(x + ',' + y) + 2);
  }
  for (const [a, b] of segs) L.push(`  (wire (pts (xy ${X(a[0])} ${Y(a[1])}) (xy ${X(b[0])} ${Y(b[1])})) (stroke (width 0) (type default)) (uuid ${q(uuid('w'))}))`);
  for (const [k, n] of pts) if (n >= 3) { const [x, y] = k.split(',').map(Number); L.push(`  (junction (at ${X(x)} ${Y(y)}) (diameter 0) (color 0 0 0 0) (uuid ${q(uuid('j'))}))`); }
  // one label per named net, on a pin of it
  const pn = CL.pinNets(c), labelled = new Set();
  let pwr = 0, flagged = false;
  const pinCount = {};
  for (const key in pn) if (pn[key] !== undefined) pinCount[pn[key]] = (pinCount[pn[key]] || 0) + 1;
  for (const k of sch.comps) {
    if (k.type === 'GND' && !flagged) { flagged = true; L.push(`  (symbol (lib_id "CircuitLibrary:PWR_FLAG") (at ${X(k.x)} ${Y(k.y)} 0) (unit 1) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid ${q(uuid('flag'))})`, `    (property "Reference" "#FLG01" (at ${X(k.x)} ${Y(k.y)} 0) (effects (font (size 1.27 1.27)) (hide yes)))`, `    (property "Value" "PWR_FLAG" (at ${X(k.x)} ${Y(k.y)} 0) (effects (font (size 1.27 1.27)) (hide yes)))`, `    (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))`, `    (property "Datasheet" "~" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))`, `    (pin "1" (uuid ${q(uuid('flagp'))}))`, `    (instances (project ${q(slug(c))} (path ${q('/' + rootU)} (reference "#FLG01") (unit 1))))`, `  )`); }
    if (k.type === 'GND') { pwr++; L.push(`  (symbol (lib_id "CircuitLibrary:GND") (at ${X(k.x)} ${Y(k.y)} 0) (unit 1) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid ${q(uuid('g'))})`, `    (property "Reference" "#PWR0${String(pwr).padStart(2, '0')}" (at ${X(k.x)} ${Y(k.y + 2.5)} 0) (effects (font (size 1.27 1.27)) (hide yes)))`, `    (property "Value" ${q(c.ground || 'GND')} (at ${X(k.x)} ${n4((k.y + oy) * U + 5.08)} 0) (effects (font (size 1.27 1.27))))`, `    (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))`, `    (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))`, `    (pin "1" (uuid ${q(uuid('gp'))}))`, `    (instances (project ${q(slug(c))} (path ${q('/' + rootU)} (reference "#PWR0${String(pwr).padStart(2, '0')}") (unit 1))))`, `  )`); continue; }
    if (k.type === 'PROBE') continue;
    const u = units.find(v => v.key === k.name && v.type === k.type);
    if (!u) continue;
    const ui = partUnits.get(u.part.ref).indexOf(u) + 1;
    const lib = libOf.get(u.part.type + ':' + partUnits.get(u.part.ref).map(v => v.type + '(' + v.pins.join(',') + ')').join('/'));
    const ang = ((4 - (k.rot || 0)) % 4) * 90;
    const p = u.part;
    L.push(`  (symbol (lib_id ${q(lib)}) (at ${X(k.x)} ${Y(k.y)} ${ang}) (unit ${ui}) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid ${q(uuid(k.name))})`,
      `    (property "Reference" ${q(p.ref)} (at ${n4((k.x + ox) * U + 3.5)} ${n4((k.y + oy) * U - 2.2)} 0) (effects (font (size 1.27 1.27)) (justify left)))`,
      `    (property "Value" ${q(CL.valueText(p) || CL.TYPES[p.type].label)} (at ${n4((k.x + ox) * U + 3.5)} ${n4((k.y + oy) * U + 0.3)} 0) (effects (font (size 1.27 1.27)) (justify left)))`,
      `    (property "Footprint" ${q(CL.footprintOf(p))} (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))`,
      `    (property "Datasheet" "~" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))`,
      ...(p.mpn ? [`    (property "MPN" ${q(p.mpn)} (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))`] : []),
      ...(p.lcsc ? [`    (property "LCSC" ${q(p.lcsc)} (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))`] : []),
      ...u.pins.map(pin => `    (pin ${q(CL.padsOf(p, pin)[0])} (uuid ${q(uuid(k.name + pin))}))`),
      `    (instances (project ${q(slug(c))} (path ${q('/' + rootU)} (reference ${q(p.ref)}) (unit ${ui}))))`, `  )`);
    S.PARTS[k.type].pins.forEach(([px, py], i) => {
      const net = pn[`${p.ref}.${u.pins[i]}`];
      if (!net || pinCount[net] === 1) { const [rx, ry] = rotPt([px, py], k.rot || 0); L.push(`  (no_connect (at ${X(k.x + rx)} ${Y(k.y + ry)}) (uuid ${q(uuid('nc' + k.name + i))}))`); return; }
      if (!net || CL.isGround(c, net) || labelled.has(net) || /^N\$|^NET\d/i.test(net)) return;
      labelled.add(net);
      const [rx, ry] = rotPt([px, py], k.rot || 0);
      L.push(`  (label ${q(net)} (at ${X(k.x + rx)} ${Y(k.y + ry)} 0) (fields_autoplaced yes) (effects (font (size 1.27 1.27)) (justify left bottom)) (uuid ${q(uuid('l' + net))}))`);
    });
  }
  L.push(`  (sheet_instances (path "/" (page "1")))`, `)`);
  return L.join('\n') + '\n';
}
const rotPt = (pt, r) => { let [x, y] = pt; for (let i = 0; i < ((r % 4) + 4) % 4; i++) [x, y] = [-y, x]; return [x, y]; };

function kicadPro(c) {
  const name = slug(c);
  return JSON.stringify({
    board: { design_settings: { defaults: { board_outline_line_width: 0.1, copper_line_width: 0.2, silk_line_width: 0.15, silk_text_size_h: 1, silk_text_size_v: 1, silk_text_thickness: 0.15 },
      rules: { min_clearance: RULES.clearance, min_track_width: RULES.track, min_via_diameter: RULES.via.d, min_through_hole_diameter: RULES.via.drill, min_copper_edge_clearance: RULES.edge, min_hole_to_hole: 0.25 } } },
    boards: [], libraries: { pinned_footprint_libs: [], pinned_symbol_libs: [] },
    meta: { filename: name + '.kicad_pro', version: 1 },
    net_settings: { classes: [{ name: 'Default', clearance: RULES.clearance, track_width: RULES.track, via_diameter: RULES.via.d, via_drill: RULES.via.drill, wire_width: 6, bus_width: 12, line_style: 0, schematic_color: 'rgba(0, 0, 0, 0.000)', pcb_color: 'rgba(0, 0, 0, 0.000)', diff_pair_gap: 0.25, diff_pair_width: 0.2, diff_pair_via_gap: 0.25, microvia_diameter: 0.3, microvia_drill: 0.1 }], meta: { version: 3 } },
    pcbnew: { last_paths: { gencad: '', idf: '', netlist: '', plot: 'gerbers/', pos_files: '', specctra_dsn: '', step: '', svg: '', vrml: '' }, page_layout_descr_file: '' },
    schematic: { legacy_lib_dir: '', legacy_lib_list: [] }, sheets: [[uuid('root'), 'Root']], text_variables: {},
  }, null, 2) + '\n';
}

// ================================================================== Gerber and Excellon
const G6 = v => String(Math.round(v * 1e6));
function gerberLayer(func, polarity, body) {
  return [`%TF.GenerationSoftware,geekychris,circuit-library,1.0*%`, `%TF.CreationDate,2026-11-05T00:00:00+00:00*%`, `%TF.FileFunction,${func}*%`, `%TF.FilePolarity,${polarity}*%`,
    `%FSLAX46Y46*%`, `G04 Gerber Fmt 4.6, Leading zero omitted, Abs format (unit mm)*`, `%MOMM*%`, `%LPD*%`, ...body, `M02*`].join('\n') + '\n';
}
/** Gerber files for a routed board → { name: text }. */
function gerbers(c, R = route(c)) {
  const H = R.h, X = x => G6(x), Y = y => G6(H - y);
  const apertures = (items) => {
    const ap = new Map(), lines = [];
    const get = (shape, w, h) => {
      const key = shape === 'circle' ? `C,${w.toFixed(4)}` : shape === 'rect' ? `R,${w.toFixed(4)}X${h.toFixed(4)}` : `O,${w.toFixed(4)}X${h.toFixed(4)}`;
      if (!ap.has(key)) { const d = 10 + ap.size; ap.set(key, d); lines.push(`%ADD${d}${key}*%`); }
      return ap.get(key);
    };
    const body = [];
    let cur = null;
    const sel = d => { if (cur !== d) { body.push(`D${d}*`); cur = d; } };
    for (const it of items) {
      if (it.flash) { sel(get(it.shape, it.w, it.h)); body.push(`X${X(it.at[0])}Y${Y(it.at[1])}D03*`); }
      else { sel(get('circle', it.w, it.w)); const p = it.pts; body.push(`X${X(p[0][0])}Y${Y(p[0][1])}D02*`); for (let i = 1; i < p.length; i++) body.push(`X${X(p[i][0])}Y${Y(p[i][1])}D01*`); }
    }
    return [...lines, 'G01*', ...body];
  };
  const padFlash = (grow = 0) => R.pads.filter(p => !p.npth).map(p => ({ flash: true, at: p.at, shape: p.shape, w: p.size[0] + grow, h: p.size[1] + grow }));
  const copper = L => [...padFlash(), ...R.vias.map(v => ({ flash: true, at: v.at, shape: 'circle', w: v.d, h: v.d })), ...R.tracks.filter(t => t.layer === L).map(t => ({ pts: [t.a, t.b], w: t.w }))];
  const mask = padFlash(0.1).concat(R.pads.filter(p => p.npth).map(p => ({ flash: true, at: p.at, shape: 'circle', w: p.size[0] + 0.1, h: p.size[0] + 0.1 })));
  const S = silk(c, R);
  const name = slug(c);
  const out = {};
  out[`${name}-F_Cu.gtl`] = gerberLayer('Copper,L1,Top', 'Positive', apertures(copper('F')));
  out[`${name}-B_Cu.gbl`] = gerberLayer('Copper,L2,Bot', 'Positive', apertures(copper('B')));
  out[`${name}-F_Mask.gts`] = gerberLayer('Soldermask,Top', 'Negative', apertures(mask));
  out[`${name}-B_Mask.gbs`] = gerberLayer('Soldermask,Bot', 'Negative', apertures(mask));
  out[`${name}-F_Silkscreen.gto`] = gerberLayer('Legend,Top', 'Positive', apertures(S.polys.map(pts => ({ pts, w: S.width }))));
  out[`${name}-Edge_Cuts.gm1`] = gerberLayer('Profile,NP', 'Positive', apertures([{ pts: [[0, 0], [R.w, 0], [R.w, R.h], [0, R.h], [0, 0]], w: 0.1 }]));
  out[`${name}-PTH.drl`] = excellon(R.pads.filter(p => !p.npth).map(p => ({ at: p.at, d: p.drill })).concat(R.vias.map(v => ({ at: v.at, d: v.drill }))), true, H);
  const np = R.pads.filter(p => p.npth);
  if (np.length) out[`${name}-NPTH.drl`] = excellon(np.map(p => ({ at: p.at, d: p.drill })), false, H);
  return out;
}
function excellon(holes, plated, H) {
  const tools = [...new Set(holes.map(h => h.d.toFixed(3)))].sort((a, b) => a - b);
  const L = ['M48', `; DRILL file {geekychris circuit-library} date 2026-11-05`, `; FORMAT={-:-/ absolute / metric / decimal}`, `; #@! TF.FileFunction,${plated ? 'Plated,1,2,PTH' : 'NonPlated,1,2,NPTH'}`, 'FMAT,2', 'METRIC'];
  tools.forEach((d, i) => L.push(`T${i + 1}C${d}`));
  L.push('%', 'G90', 'G05');
  tools.forEach((d, i) => { L.push(`T${i + 1}`); for (const h of holes) if (h.d.toFixed(3) === d) L.push(`X${h.at[0].toFixed(3)}Y${(H - h.at[1]).toFixed(3)}`); });
  L.push('M30');
  return L.join('\n') + '\n';
}

// ================================================================== zip (stored)
const CRC = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
const crc32 = b => { let c = 0xffffffff; for (let i = 0; i < b.length; i++) c = CRC[(c ^ b[i]) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
const enc = s => (typeof TextEncoder !== 'undefined' ? new TextEncoder().encode(s) : Uint8Array.from(Buffer.from(s, 'utf8')));
/** files: { path: string | Uint8Array } → Uint8Array of a .zip (no compression). */
function zip(files) {
  const parts = [], central = [];
  let off = 0;
  const dosT = (12 << 11), dosD = ((2026 - 1980) << 9) | (11 << 5) | 5;
  for (const [path, content] of Object.entries(files)) {
    const data = typeof content === 'string' ? enc(content) : content, name = enc(path), crc = crc32(data);
    const lh = new Uint8Array(30 + name.length), dv = new DataView(lh.buffer);
    dv.setUint32(0, 0x04034b50, true); dv.setUint16(4, 20, true); dv.setUint16(6, 0x0800, true); dv.setUint16(8, 0, true); dv.setUint16(10, dosT, true); dv.setUint16(12, dosD, true);
    dv.setUint32(14, crc, true); dv.setUint32(18, data.length, true); dv.setUint32(22, data.length, true); dv.setUint16(26, name.length, true); dv.setUint16(28, 0, true); lh.set(name, 30);
    const ch = new Uint8Array(46 + name.length), cv = new DataView(ch.buffer);
    cv.setUint32(0, 0x02014b50, true); cv.setUint16(4, 20, true); cv.setUint16(6, 20, true); cv.setUint16(8, 0x0800, true); cv.setUint16(10, 0, true); cv.setUint16(12, dosT, true); cv.setUint16(14, dosD, true);
    cv.setUint32(16, crc, true); cv.setUint32(20, data.length, true); cv.setUint32(24, data.length, true); cv.setUint16(28, name.length, true); cv.setUint32(42, off, true); ch.set(name, 46);
    parts.push(lh, data); central.push(ch); off += lh.length + data.length;
  }
  const csize = central.reduce((a, b) => a + b.length, 0);
  const end = new Uint8Array(22), ev = new DataView(end.buffer);
  ev.setUint32(0, 0x06054b50, true); ev.setUint16(8, central.length, true); ev.setUint16(10, central.length, true); ev.setUint32(12, csize, true); ev.setUint32(16, off, true);
  const all = [...parts, ...central, end], out = new Uint8Array(all.reduce((a, b) => a + b.length, 0));
  let p = 0; for (const a of all) { out.set(a, p); p += a.length; }
  return out;
}
/** The KiCad project zip and the fab zip (Gerbers + drill + BOM). */
function kicadZip(c, R = route(c)) {
  const n = slug(c);
  return zip({ [`${n}/${n}.kicad_pro`]: kicadPro(c), [`${n}/${n}.kicad_sch`]: kicadSch(c), [`${n}/${n}.kicad_pcb`]: kicadPcb(c, R), [`${n}/README.txt`]: readme(c) });
}
function fabZip(c, R = route(c)) {
  const files = {};
  for (const [k, v] of Object.entries(gerbers(c, R))) files[k] = v;
  files[`${slug(c)}-BOM.csv`] = CL.bomCsv(c);
  return zip(files);
}
function readme(c) {
  return [`${c.title}`, '', c.summary || '', '', 'From the circuit library at https://geekychris.github.io/tools/circuit-library/', '',
    'Opens in KiCad 8 or later. The footprints are embedded in the .kicad_pcb (their names are the standard KiCad library ones),',
    'and the schematic symbols are embedded in the .kicad_sch under the CircuitLibrary: nickname.',
    `Board: ${(c.pcb || {}).size?.join(' × ')} mm, 2 layers, through-hole, tracks ${RULES.track}/${RULES.power} mm, clearance ${RULES.clearance} mm, vias ${RULES.via.d}/${RULES.via.drill} mm.`, ''].join('\n');
}

const API = { FP, addFootprint, RULES, titleClashes, placement, route, pcbConnectivity, silk, strokeText, GLYPHS, kicadPcb, kicadSch, kicadPro, gerbers, excellon, zip, crc32, kicadZip, fabZip, ptDist, segDist, shapeOf, xform, OX, OY, slug, symBody };
if (isNode) module.exports = API;
else { root.CircuitLibraryPcb = API; if (root.CircuitLibrary) root.CircuitLibrary.pcb = API; }
})(typeof self !== 'undefined' ? self : this);

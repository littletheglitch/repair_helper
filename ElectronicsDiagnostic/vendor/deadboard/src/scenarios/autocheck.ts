// Checks for a board that came without any (an imported KiCad file or boardview, a mod board, a
// blank board): the test bench's objectives, read off the working board itself. With them the
// problem generator (generate.ts) can break any board: "upload a board, pick a difficulty, get a
// repair" (GitHub issue #11).
//
// What a repair tech checks first: the board's rails and its indicator LEDs. Each powered rail
// is probed on a part whose first pin sits on it (a test point, else a capacitor, else a
// resistor), the window ±5 % (at least ±50 mV) around what the healthy board reads; each lit LED
// must stay lit. The bench supply's own net is left out: an ideal supply holds it whatever is
// broken, so a check there could never fail.
// Universal: only nets, part kinds, pin roles and the solve are used, never refdes or names of
// one board.
import type { Board, Component, Objective } from '../types';
import { buildConnectivity, pinNet, type Conn } from '../connectivity';
import { netVoltage } from '../sim';
import { evaluateObjectives, runSolver, type Solver } from '../verify';
import { isGroundName, netBase, netRole, railVoltage } from '../spice/powertree';
import { addBenchSupply, chooseInputRail } from '../io/benchSupply';

export interface AutoCheckOptions {
  /** Most rails to check (default 4). */
  maxRails?: number;
  /** Most LEDs to check (default 2). */
  maxLeds?: number;
}

export type AutoCheckResult =
  /** `board`: a copy of the board the checks are for (with the bench supply, when one was added). */
  | { ok: true; objectives: Objective[]; board: Board; supplyAdded: string | null }
  | { ok: false; reason: 'no-supply' | 'overload' | 'nothing'; detail?: string };

/** Pin roles of no use as a check point: switching nodes, feedback dividers, gate drives. */
const SKIP_ROLES = new Set(['switch', 'feedback', 'boot', 'gate', 'sense', 'ground']);
/** Probe preference: a test point, then a capacitor (always across a rail), then a resistor. */
const PROBE_RANK: Partial<Record<Component['kind'], number>> = { testpoint: 0, capacitor: 1, resistor: 2, fuse: 3, diode: 4, led: 5 };

const firstPinNet = (conn: Conn, c: Component): number => {
  const role = Object.keys(c.pins)[0];
  return role ? pinNet(conn, c, role) : -1;
};

/**
 * Gives a board without a supply (a boardview carries none) a bench supply on its input rail,
 * the way the KiCad importer does. Returns the rail it went on, or null when the board has one
 * already or no input rail is found.
 */
export function ensureBenchSupply(board: Board): string | null {
  if (board.components.some((c) => c.kind === 'battery')) return null;
  const choice = chooseInputRail(board);
  if (!choice) return null;
  return addBenchSupply(board, choice, () => board.nextId++) ? `${choice.volts} V · ${choice.net}` : null;
}

/** Objectives for `input` as it is (assumed working): its rails and lit LEDs. Works on a copy. */
export function autoObjectives(input: Board, solver: Solver, opts: AutoCheckOptions = {}): AutoCheckResult {
  const maxRails = opts.maxRails ?? 4, maxLeds = opts.maxLeds ?? 2;
  const board = structuredClone(input);
  const supplyAdded = ensureBenchSupply(board);
  if (!board.components.some((c) => c.kind === 'battery')) return { ok: false, reason: 'no-supply' };

  const conn = buildConnectivity(board);
  const sim = runSolver(solver, board, conn, solver === 'spice-power' ? { powerState: 'S0SW' } : {});
  if (!sim.source) return { ok: false, reason: 'no-supply' };
  const over = board.components.find((c) => sim.comps.get(c.id)?.over);
  if (over) return { ok: false, reason: 'overload', detail: over.ref };

  // refs that name one part only (a probe is looked up by ref)
  const count = new Map<string, number>();
  for (const c of board.components) count.set(c.ref, (count.get(c.ref) ?? 0) + 1);
  const usable = (c: Component) => c.state.populated && !c.state.burnt && count.get(c.ref) === 1;

  const supplyNets = new Set<number>();
  for (const c of board.components) if (c.kind === 'battery') for (const role of Object.keys(c.pins)) supplyNets.add(pinNet(conn, c, role));

  // the best probe part on each net, and how many pads the net has (a rail feeds many)
  const probe = new Map<number, Component>();
  const pads = new Map<number, number>();
  for (const c of board.components) {
    for (const role of Object.keys(c.pins)) { const n = pinNet(conn, c, role); if (n >= 0) pads.set(n, (pads.get(n) ?? 0) + 1); }
    const rank = PROBE_RANK[c.kind];
    if (rank === undefined || !usable(c)) continue;
    const n = firstPinNet(conn, c);
    if (n < 0) continue;
    const cur = probe.get(n);
    if (!cur || rank < PROBE_RANK[cur.kind]!) probe.set(n, c);
  }

  const rails: { net: number; v: number; score: number }[] = [];
  for (const [n, c] of probe) {
    if (supplyNets.has(n)) continue;
    const name = netBase(conn.netNames[n] ?? '');
    if (isGroundName(name) || SKIP_ROLES.has(netRole(name))) continue;
    const v = netVoltage(sim, n);
    if (v === null || !Number.isFinite(v) || v < 0.3) continue;
    const nominal = railVoltage(name);
    let score = Math.min(pads.get(n) ?? 0, 30);
    if (netRole(name) === 'rail') score += 100;
    if (nominal !== null && Math.abs(v - nominal) <= nominal * 0.1) score += 50; // at its design value
    if (c.kind === 'testpoint') score += 10;
    rails.push({ net: n, v, score });
  }
  rails.sort((x, y) => y.score - x.score || y.v - x.v);

  const objectives: Objective[] = [];
  for (const r of rails.slice(0, maxRails)) {
    const w = Math.max(0.05, Math.abs(r.v) * 0.05);
    const round = (x: number) => Math.round(x * 100) / 100;
    objectives.push({ type: 'voltage', a: probe.get(r.net)!.ref, min: round(r.v - w), max: round(r.v + w) });
  }
  const leds = board.components.filter((c) => c.kind === 'led' && usable(c) && sim.comps.get(c.id)?.on);
  for (const c of leds.slice(0, maxLeds)) objectives.push({ type: 'led', ref: c.ref, on: true });
  if (!objectives.length) return { ok: false, reason: 'nothing' };

  // the test bench's own run (with its voltmeters): keep only what the working board passes
  const ev = evaluateObjectives(board, conn, objectives, solver);
  const kept = ev.results.filter((r) => r.passed).map((r) => r.objective);
  if (!kept.length) return { ok: false, reason: 'nothing' };
  return { ok: true, objectives: kept, board, supplyAdded };
}

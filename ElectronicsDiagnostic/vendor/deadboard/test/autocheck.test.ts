// Checks read off a working board (src/scenarios/autocheck.ts), and problems generated from them:
// the path from an imported board with no objectives to a repair problem (GitHub issue #11).
import type { Board, Scenario } from '../src/types';
import { builtinScenarios } from '../src/scenarios/builtin';
import { repairedDemo } from '../src/scenarios/demoRepairs';
import { autoObjectives } from '../src/scenarios/autocheck';
import { generateProblem } from '../src/scenarios/generate';
import { buildConnectivity, pinNet } from '../src/connectivity';
import { evaluateObjectives, objectiveLabel, verifyScenario, type Solver } from '../src/verify';
import { importScenarioOrPcb } from '../src/io/kicad';

function assert(c: unknown, m: string): asserts c { if (!c) throw new Error(m); }

interface Fs { readFileSync(p: string, enc: 'utf8'): string }
const fsName = 'node:fs';
const { readFileSync } = (await import(/* @vite-ignore */ fsName)) as Fs;
const root = new URL('..', import.meta.url).pathname;

/** As an import arrives: no objectives, no lock. */
const asImported = (sc: Scenario, board: Board): Scenario => ({ ...sc, id: `import-${sc.id}`, board, objectives: [], lock: undefined, generated: undefined });

async function makeProblem(sc: Scenario, board: Board, solver: Solver, faults: number) {
  const imp = asImported(sc, board);
  const auto = autoObjectives(imp.board, solver);
  assert(auto.ok, `${sc.id}: no checks (${!auto.ok && auto.reason})`);
  const tag = `${sc.id} [${auto.objectives.map(objectiveLabel).join(' | ')}]`;
  assert(imp.board.components.length <= auto.board.components.length, `${tag}: board changed`);
  // the working board passes every check, on the bench's own run
  const ev = evaluateObjectives(auto.board, buildConnectivity(auto.board), auto.objectives, solver);
  assert(ev.allPassed, `${tag}: working board fails its own checks`);
  // no check sits on the bench supply's net (an ideal supply holds it whatever breaks)
  const conn = buildConnectivity(auto.board);
  const supply = new Set(auto.board.components.filter((c) => c.kind === 'battery').flatMap((c) => Object.keys(c.pins).map((r) => pinNet(conn, c, r))));
  for (const o of auto.objectives) {
    if (o.type !== 'voltage') continue;
    const p = auto.board.components.find((c) => c.ref === o.a)!;
    assert(!supply.has(pinNet(conn, p, Object.keys(p.pins)[0])), `${tag}: ${o.a} probes the supply`);
    assert(o.max - o.min >= 0.099, `${tag}: window too tight on ${o.a}`);
  }
  const g = await generateProblem({ ...imp, objectives: auto.objectives, solver }, auto.board, { solver, faults, seed: 11, budgetMs: 20000, description: 'x', difficulty: 4 });
  assert(g, `${tag}: nothing generated`);
  assert(g.scenario.meta.description === 'x' && g.scenario.meta.difficulty === 4, `${tag}: description / difficulty not taken`);
  assert(!evaluateObjectives(g.scenario.board, buildConnectivity(g.scenario.board), g.scenario.objectives, solver).allPassed, `${tag}: generated problem passes`);
  const rb = structuredClone(g.scenario.board);
  for (const f of g.faults) f.repair(rb);
  const v = await verifyScenario(g.scenario, rb, solver);
  assert(v.flag, `${tag}: repair does not unlock the flag`);
  return { auto, g };
}

// open-hardware boards (SPICE + regulator models): the checks find the rails the designer chose
const RAIL = { 'demo-olimex-esp32-devkit-lipo': 3.3, 'demo-rana-tadpole-v1': 1.1 } as const;
for (const [id, volts] of Object.entries(RAIL)) {
  const sc = importScenarioOrPcb(`${id}.pcbfix.json`, readFileSync(`${root}public/demos/${id}.pcbfix.json`, 'utf8'));
  const good = repairedDemo(sc)!;
  const { auto, g } = await makeProblem(sc, good.board, 'spice-power', 2);
  assert(auto.objectives.some((o) => o.type === 'voltage' && o.min < volts && o.max > volts), `${id}: no check on the ${volts} V rail`);
  console.log(`  ${id}: ${auto.objectives.length} checks, ${g.faults.map((f) => `${f.kind}@${f.ref}`).join(', ')}`);
}

// a board without a supply part (a boardview carries none): one goes on its input rail
{
  const id = 'demo-olimex-esp32-devkit-lipo';
  const sc = importScenarioOrPcb(`${id}.pcbfix.json`, readFileSync(`${root}public/demos/${id}.pcbfix.json`, 'utf8'));
  const b = structuredClone(repairedDemo(sc)!.board);
  b.components = b.components.filter((c) => c.kind !== 'battery');
  const auto = autoObjectives(b, 'spice-power');
  assert(auto.ok && auto.supplyAdded, `${id} without a supply: none added (${!auto.ok && auto.reason})`);
  assert(!b.components.some((c) => c.kind === 'battery'), 'the input board was changed');
}

// a small built-in board on the fast solver: a lit LED becomes a check
{
  const sc = (await builtinScenarios()).find((s) => s.id === 'builtin-tut-polarity')!;
  const b = structuredClone(sc.board);
  b.components.find((c) => c.ref === 'D1')!.state.reversed = false;
  const { auto } = await makeProblem(sc, b, 'fast', 1);
  assert(auto.objectives.some((o) => o.type === 'led' && o.on), 'tut-polarity: no LED check');
}

// nothing to power: a clear refusal, not an empty problem
{
  const sc = (await builtinScenarios()).find((s) => s.id === 'builtin-tut-polarity')!;
  const b = structuredClone(sc.board);
  b.components = b.components.filter((c) => c.kind !== 'battery');
  const auto = autoObjectives(b, 'fast');
  assert(!auto.ok && auto.reason === 'no-supply', 'board without supply or power tree: expected no-supply');
}

console.log('autocheck: ok (rails + LEDs read off working boards, supply added when missing, problems generated and repairable)');

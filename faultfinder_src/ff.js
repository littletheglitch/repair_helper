// Fault-finding trainer — the page. The engine is fault-finder-core.js (window.FaultFinder, tested in node); the
// circuits, their PCB and breadboard layouts come from the circuit library and the solver from circuit-sim.
'use strict';

(() => {
  if (typeof GW === 'undefined' || typeof document === 'undefined') return;
  const load = (src, test) => new Promise((resolve, reject) => {
    if (test && test()) return resolve();
    const s = document.createElement('script');
    s.src = src; s.onload = () => resolve(); s.onerror = () => reject(new Error('could not load ' + src));
    document.head.append(s);
  });
  const NS = 'http://www.w3.org/2000/svg';
  const S_ = (tag, attrs, parent) => { const el = document.createElementNS(NS, tag); for (const [a, v] of Object.entries(attrs || {})) if (v !== undefined && v !== null) el.setAttribute(a, v); if (parent) parent.append(el); return el; };
  const rc = (el, ...kids) => el.replaceChildren(...kids.flat().filter(x => x !== null && x !== undefined && x !== false));
  const LEVEL = { 1: 'Easy', 2: 'Medium', 3: 'Hard' };

  GW.tool('fault-finder', async (root, k) => {
    const { h } = k;
    const loading = h('p', { class: 't-hint' }, 'Loading the circuits and the simulator…');
    root.append(loading);
    let CL, PCB, FF;
    try {
      /* global SIM */
      await load('/tools/circuit-sim.js', () => typeof SIM !== 'undefined');
      await load('/tools/circuit-library-core.js', () => window.CircuitLibrary);
      await load('/tools/circuit-library-pcb.js', () => window.CircuitLibraryPcb);
      await load('/tools/circuit-library/index.js', () => window.CircuitLibraryGroups);
      for (const g of window.CircuitLibraryGroups) await load(`/tools/circuit-library/${g}.js`);
      await load('/tools/fault-finder-core.js', () => window.FaultFinder);
      CL = window.CircuitLibrary; PCB = window.CircuitLibraryPcb; FF = window.FaultFinder;
    } catch (e) { loading.className = 't-err'; loading.textContent = 'Could not load the trainer: ' + e.message; return; }
    loading.remove();
    root.append(h('style', {}, CSS));

    const st = k.store('fault-finder');
    const S = {
      mode: st.get('mode', 'practice'), circuit: st.get('circuit', ''), level: st.get('level', 1), build: st.get('build', 'pcb'), view: st.get('view', 'board'),
      meter: 'volts', red: null, black: null, blackGnd: true, placing: 'red', scenario: st.get('scenario', FF.SCENARIOS[0].id),
    };
    const q = new URLSearchParams(location.search);
    if (q.get('c') && CL.get(q.get('c'))) S.circuit = q.get('c');
    if (S.circuit && !CL.get(S.circuit)) S.circuit = '';
    let progress = st.get('progress', FF.emptyProgress());
    let G = null;          // the game: { ...FF game, log: [], time, wrong, done, solved, points, step }
    const layouts = new Map();
    const pcbOf = c => { if (!layouts.has('pcb:' + c.id)) { try { layouts.set('pcb:' + c.id, PCB.route(c)); } catch (e) { layouts.set('pcb:' + c.id, null); } } return layouts.get('pcb:' + c.id); };
    const bbOf = c => { if (!layouts.has('bb:' + c.id)) { try { layouts.set('bb:' + c.id, CL.breadboard(c)); } catch (e) { layouts.set('bb:' + c.id, null); } } return layouts.get('bb:' + c.id); };
    const save = () => { st.set('mode', S.mode); st.set('circuit', S.circuit); st.set('level', S.level); st.set('build', S.build); st.set('view', S.view); st.set('scenario', S.scenario); };

    // ------------------------------------------------------------------ controls
    const modeSeg = k.seg([['practice', 'Practice'], ['challenge', 'Challenge'], ['teach', 'Teach me']], S.mode, v => { S.mode = v; save(); renderSetup(); start(); });
    const circuitSel = h('select', { class: 't-select', 'aria-label': 'Circuit' }, h('option', { value: '' }, 'Any circuit (by difficulty)'),
      CL.groupList().map(gr => h('optgroup', { label: gr.title }, CL.list().filter(c => c.group === gr.id).map(c => h('option', { value: c.id }, `${c.title}`)))));
    circuitSel.value = S.circuit;
    circuitSel.addEventListener('change', () => { S.circuit = circuitSel.value; save(); renderSetup(); });
    const levelSeg = k.seg([[1, 'Easy'], [2, 'Medium'], [3, 'Hard']].map(([a, b]) => [String(a), b]), String(S.level), v => { S.level = +v; save(); });
    const buildSeg = k.seg([['pcb', 'PCB'], ['breadboard', 'Breadboard']], S.build, v => { S.build = v; save(); });
    const scenSel = h('select', { class: 't-select', 'aria-label': 'Scenario' }, FF.SCENARIOS.filter(s => CL.get(s.circuit)).map(s => h('option', { value: s.id }, s.title)));
    scenSel.value = S.scenario;
    scenSel.addEventListener('change', () => { S.scenario = scenSel.value; save(); start(); });
    const newBtn = h('button', { class: 't-btn', type: 'button', onclick: () => start() }, 'New job');
    const setupRow = h('div', { class: 'ff-setup' });
    const progEl = h('div', { class: 'ff-prog' });
    const setup = h('div', { class: 't-panel ff-top' }, h('div', { class: 'ff-setup' }, h('span', { class: 't-label' }, 'Mode'), modeSeg), setupRow, progEl);

    function renderSetup() {
      const kids = S.mode === 'teach'
        ? [h('label', { class: 'ff-f' }, h('span', { class: 't-label' }, 'Scenario'), scenSel), newBtn]
        : [h('label', { class: 'ff-f' }, h('span', { class: 't-label' }, 'Circuit'), circuitSel),
          !S.circuit && h('div', { class: 'ff-f' }, h('span', { class: 't-label' }, 'Difficulty'), levelSeg),
          h('div', { class: 'ff-f' }, h('span', { class: 't-label' }, 'Build'), buildSeg), newBtn];
      newBtn.textContent = S.mode === 'teach' ? 'Restart' : 'New job';
      rc(setupRow, ...kids.filter(Boolean));
      renderProgress();
    }
    function renderProgress() {
      const p = progress;
      rc(progEl, 
        h('span', {}, h('b', {}, String(p.solved)), ` solved of ${p.played} jobs`),
        h('span', {}, h('b', {}, p.solved ? FF.averageProbes(p).toFixed(1) : '—'), ' measurements per fix'),
        h('span', {}, h('b', {}, String(p.points)), ' points'),
        p.played ? h('button', { class: 'ff-link', type: 'button', onclick: async () => { if (await k.confirm('Forget your progress in this browser?', { ok: 'Reset', danger: true })) { progress = FF.emptyProgress(); st.set('progress', progress); renderProgress(); } } }, 'reset') : null);
    }

    // ------------------------------------------------------------------ the job, the views, the meter
    const jobEl = h('div', { class: 't-panel ff-job' });
    const viewTabs = h('div', { class: 'ff-tabs', role: 'tablist' });
    const viewWrap = h('div', { class: 'ff-view' });
    const viewHint = h('p', { class: 't-hint ff-vh' });
    const meterEl = h('div', { class: 't-panel ff-meter' });
    const teachEl = h('div', { class: 't-panel ff-teach', hidden: true });
    const logEl = h('div', { class: 't-panel ff-log' });
    const diagEl = h('div', { class: 't-panel ff-diag' });
    const resultEl = h('div', { class: 't-panel ff-result', hidden: true });
    const tableEl = h('div', { class: 't-panel ff-table', hidden: true });
    root.append(setup, jobEl, teachEl,
      h('div', { class: 'ff-main' }, h('div', { class: 't-panel ff-left' }, viewTabs, viewWrap, viewHint), h('div', { class: 'ff-right' }, meterEl, diagEl)),
      logEl, tableEl, resultEl);

    function start() {
      const c0 = S.mode === 'teach' ? null : S.circuit;
      try {
        if (S.mode === 'teach') G = FF.scenarioGame(S.scenario);
        else {
          const c = c0 && CL.get(c0);
          const lay = {};
          for (const cc of c ? [c] : CL.list()) lay[cc.id] = S.build === 'pcb' ? { pcb: pcbOf(cc) } : { breadboard: bbOf(cc) };
          G = FF.newGame({ circuit: c0 || undefined, level: S.level, build: S.build, layouts: lay });
        }
      } catch (e) { rc(jobEl, h('p', { class: 't-err' }, 'Could not set up a job: ' + e.message)); return; }
      Object.assign(G, { log: [], time: 0, wrong: 0, done: false, solved: false, points: 0, step: 0, stepShown: false });
      S.red = null; S.black = null; S.placing = 'red'; S.meter = 'volts';
      renderAll();
    }
    const gndPin = () => { const net = G.c.ground || 'GND'; return (G.c.nets[net] || [])[0]; };
    function renderAll() { renderJob(); renderTeach(); renderView(); renderMeter(); renderLog(); renderDiag(); renderTable(); renderResult(); }

    function renderJob() {
      const c = G.c;
      const kids = [
        h('div', { class: 'ff-jh' }, h('span', { class: 'ff-badge' }, S.mode === 'teach' ? 'Teach me' : S.mode === 'practice' ? 'Practice' : 'Challenge'), h('span', { class: 'ff-badge' }, G.build === 'pcb' ? 'PCB' : 'Breadboard'), h('span', { class: 'ff-badge' }, 'circuit: ' + (LEVEL[c.level || 1] || '').toLowerCase()),
          h('a', { class: 'ff-link', href: `/tools/circuit-library/?c=${encodeURIComponent(c.id)}`, target: '_blank', rel: 'noopener' }, 'how it should work ↗')),
        h('div', { class: 'ff-title', role: 'heading', 'aria-level': '3' }, S.mode === 'teach' ? G.scenario.title + ' — ' + c.title : c.title),
        h('p', { class: 'ff-sum' }, c.summary),
        h('p', { class: 'ff-complaint' }, h('b', {}, 'The complaint: '), cap(FF.complaint(G)) + '.'),
        h('p', { class: 'ff-time' }, `Bench time used: ${G.time} unit${G.time === 1 ? '' : 's'} · ${G.log.length} measurement${G.log.length === 1 ? '' : 's'}`, S.mode !== 'teach' && !G.done ? ` · par ${FF.PAR}, a solve now scores ${FF.score({ time: Math.max(G.time, 1), wrong: G.wrong, mode: S.mode })}` : ''),
      ];
      rc(jobEl, ...kids);
    }
    const cap = s => s.charAt(0).toUpperCase() + s.slice(1);

    // ------------------------------------------------------------------ teach-me steps
    function renderTeach() {
      teachEl.hidden = S.mode !== 'teach' || !G.scenario;
      if (teachEl.hidden) return;
      const steps = G.scenario.steps, i = Math.min(G.step, steps.length - 1), stp = steps[i];
      const kids = [h('div', { class: 'ff-jh' }, h('b', {}, `Step ${i + 1} of ${steps.length}`))];
      kids.push(h('p', {}, stp.text));
      if (G.stepShown) {
        const r = FF.stepReadings(G, stp);
        kids.push(h('p', { class: 'ff-after' }, stp.after.replace('{r}', r.r).replace('{g}', r.g)));
      }
      const row = h('div', { class: 'ff-row' });
      if (stp.measure && !G.stepShown) row.append(h('button', { class: 't-btn', type: 'button', onclick: () => { S.meter = stp.measure.mode; S.red = stp.measure.red; S.black = stp.measure.black; S.blackGnd = false; doMeasure(); G.stepShown = true; renderTeach(); } }, `Take this reading (${FF.MODES[stp.measure.mode]})`));
      if (G.stepShown && i < steps.length - 1) row.append(h('button', { class: 't-btn', type: 'button', onclick: () => { G.step++; G.stepShown = false; renderTeach(); } }, 'Next step →'));
      if (G.stepShown && i === steps.length - 1 && !G.done) row.append(h('button', { class: 't-btn', type: 'button', onclick: () => { finish(true, true); } }, 'Show the full explanation'));
      if (i > 0) row.append(h('button', { class: 't-btn small ghost', type: 'button', onclick: () => { G.step--; G.stepShown = true; renderTeach(); } }, '← Back'));
      kids.push(row);
      rc(teachEl, ...kids);
    }

    // ------------------------------------------------------------------ views
    function renderView() {
      const tabs = [['board', G.build === 'pcb' ? 'PCB' : 'Breadboard'], ['schematic', 'Schematic']];
      rc(viewTabs, ...tabs.map(([id, label]) => h('button', { class: 'ff-tab' + (S.view === id ? ' on' : ''), type: 'button', role: 'tab', 'aria-selected': String(S.view === id), onclick: () => { S.view = id; save(); renderView(); } }, label)));
      let svg;
      try { svg = S.view === 'schematic' ? schematicSvg(G.c) : G.build === 'pcb' ? pcbSvg(G.c) : breadboardSvg(G.c); } catch (e) { svg = h('p', { class: 't-err' }, 'Could not draw this view: ' + e.message); }
      rc(viewWrap, svg);
      viewWrap.className = 'ff-view ' + (S.view === 'schematic' ? 'sch' : G.build);
      markProbes();
      viewHint.textContent = `Tap a ${S.view === 'schematic' ? 'pin' : G.build === 'pcb' ? 'pad' : 'lead'} to put the ${S.placing} probe on it${S.blackGnd ? ' (the black probe stays on 0 V)' : ''}, or pick the points in the meter.`;
    }
    function clickPin(pin) {
      if (G.done && S.mode !== 'teach' && S.mode !== 'practice') { /* still allowed: explore after the reveal */ }
      if (S.placing === 'red' || S.blackGnd) { S.red = pin; if (!S.blackGnd && S.meter !== 'scope') S.placing = 'black'; }
      else { S.black = pin; S.placing = 'red'; }
      renderMeter(); markProbes(); viewHint.textContent = viewHint.textContent.replace(/the (red|black) probe/, `the ${S.placing} probe`);
    }
    function markProbes() {
      for (const el of viewWrap.querySelectorAll('[data-pin]')) {
        const p = el.getAttribute('data-pin');
        el.classList.toggle('red', p === S.red);
        el.classList.toggle('black', !S.blackGnd && p === S.black);
      }
    }
    const hit = (svg, pin, attrs, shape = 'circle') => {
      const el = S_(shape, { ...attrs, class: 'hit', 'data-pin': pin, tabindex: '0', role: 'button', 'aria-label': FF.pinLabel(G.c, pin) }, svg);
      S_('title', {}, el).textContent = `${FF.pinLabel(G.c, pin)} — ${CL.pinNets(G.c)[pin] || ''}`;
      el.addEventListener('click', () => clickPin(pin));
      el.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); clickPin(pin); } });
      return el;
    };
    function svgRoot(x0, y0, w, h0, cls) { return S_('svg', { viewBox: `${x0} ${y0} ${w} ${h0}`, class: cls, role: 'img', preserveAspectRatio: 'xMidYMid meet' }); }

    function pcbSvg(c) {
      const R = pcbOf(c);
      if (!R) throw new Error('no PCB layout');
      const pad = 2, W = R.w, H = R.h;
      const svg = svgRoot(-pad, -pad, W + 2 * pad, H + 2 * pad, 'ff-pcb');
      S_('rect', { x: 0, y: 0, width: W, height: H, rx: 0.6, class: 'pboard' }, svg);
      for (const L of ['B', 'F']) for (const t of R.tracks.filter(q => q.layer === L)) S_('line', { x1: t.a[0], y1: t.a[1], x2: t.b[0], y2: t.b[1], 'stroke-width': t.w, class: 'trk ' + L }, svg);
      for (const p of R.pads) {
        if (p.npth) continue;
        const [w, hh] = p.size;
        if (p.shape === 'circle') S_('circle', { cx: p.at[0], cy: p.at[1], r: w / 2, class: 'pad' }, svg);
        else S_('rect', { x: p.at[0] - w / 2, y: p.at[1] - hh / 2, width: w, height: hh, rx: p.shape === 'oval' ? Math.min(w, hh) / 2 : 0.05, class: 'pad' }, svg);
      }
      for (const v of R.vias) S_('circle', { cx: v.at[0], cy: v.at[1], r: v.d / 2, class: 'via' }, svg);
      for (const p of R.pads) S_('circle', { cx: p.at[0], cy: p.at[1], r: p.drill / 2, class: 'drill' }, svg);
      try { const sk = PCB.silk(c, R); S_('path', { d: sk.polys.map(pts => 'M' + pts.map(q2 => `${q2[0].toFixed(3)} ${q2[1].toFixed(3)}`).join('L')).join(''), class: 'silk', 'stroke-width': sk.width }, svg); } catch (e) { /* no silk */ }
      for (const p of R.pads) if (!p.npth && p.pin && p.net !== undefined) hit(svg, `${p.ref}.${p.pin}`, { cx: p.at[0], cy: p.at[1], r: Math.max(p.size[0], p.size[1]) / 2 + 0.25 });
      return svg;
    }

    function breadboardSvg(c) {
      const bb = bbOf(c);
      if (!bb) throw new Error('no breadboard layout');
      const wires = G.fault.kind === 'jumper' ? bb.wires.filter((_, i) => i !== G.fault.index) : bb.wires;   // a missing jumper is missing
      const holesUsed = [...bb.used.keys()].map(CL.bbHole).filter(Boolean);
      const cols = holesUsed.map(x => x.col);
      const c0 = Math.max(1, Math.min(...cols) - 2), c1 = Math.min(CL.BB.cols, Math.max(...cols) + 2);
      const P = 10, X = col => (col - c0) * P + 14;
      const ROWY = { 'T-': 8, 'T+': 18, a: 36, b: 46, c: 56, d: 66, e: 76, f: 96, g: 106, h: 116, i: 126, j: 136, 'B+': 154, 'B-': 164 };
      const at = s => { const hh = CL.bbHole(s); return hh.kind === 'main' ? [X(hh.col), ROWY[hh.row]] : [X(hh.col), ROWY[hh.rail]]; };
      const W = X(c1) + 14, H = 174;
      const svg = svgRoot(0, 0, W, H, 'ff-bb');
      S_('rect', { x: 0, y: 0, width: W, height: H, rx: 4, class: 'bbody' }, svg);
      S_('rect', { x: 4, y: 84, width: W - 8, height: 4, class: 'trench' }, svg);
      for (const [r, y] of [['T-', 8], ['T+', 18], ['B+', 154], ['B-', 164]]) S_('line', { x1: 6, y1: y + (r.endsWith('+') ? -4.5 : 4.5) * (r[0] === 'T' ? -1 : 1) * (r === 'T+' || r === 'B-' ? -1 : 1), x2: W - 6, y2: y + (r.endsWith('+') ? -4.5 : 4.5) * (r[0] === 'T' ? -1 : 1) * (r === 'T+' || r === 'B-' ? -1 : 1), class: r.endsWith('+') ? 'rail plus' : 'rail minus' }, svg);
      for (let col = c0; col <= c1; col++) {
        for (const r of 'abcdefghij') S_('rect', { x: X(col) - 1.3, y: ROWY[r] - 1.3, width: 2.6, height: 2.6, class: 'hole' }, svg);
        if (CL.BB.railCols.includes(col)) for (const r of CL.BB.rails) S_('rect', { x: X(col) - 1.3, y: ROWY[r] - 1.3, width: 2.6, height: 2.6, class: 'hole' }, svg);
        if (col % 5 === 0) S_('text', { x: X(col), y: 31, class: 'bbn' }, svg).textContent = col;
      }
      for (const w of wires) {
        const [x1, y1] = at(w.a), [x2, y2] = at(w.b);
        const lift = Math.min(12, 3 + Math.hypot(x2 - x1, y2 - y1) / 8);
        S_('path', { d: `M${x1} ${y1} Q${(x1 + x2) / 2} ${(y1 + y2) / 2 - lift} ${x2} ${y2}`, stroke: w.color, class: 'jw' }, svg);
      }
      for (const p of c.parts) {
        const leads = bb.leads[p.ref].map(hs => at(hs[0]));
        const kind = CL.TYPES[p.type].bb;
        const label = (x, y) => { const t = S_('text', { x, y, class: 'plab' }, svg); t.textContent = p.ref; };
        if (kind === 'dip') {
          const n = leads.length / 2, xs = leads.map(q2 => q2[0]);
          const x0 = Math.min(...xs) - 4, x1 = Math.max(...xs) + 4;
          S_('rect', { x: x0, y: ROWY.e + 2, width: x1 - x0, height: ROWY.f - ROWY.e - 4, rx: 1.5, class: 'ic' }, svg);
          S_('circle', { cx: x0 + 3, cy: ROWY.e + 5, r: 1.2, class: 'notch' }, svg);
          const t = S_('text', { x: (x0 + x1) / 2, y: (ROWY.e + ROWY.f) / 2 + 2.5, class: 'iclab' }, svg); t.textContent = `${p.ref} ${p.value || ''}`.trim();
          void n;
        } else if (kind === 'leads') {
          const [x, y] = leads[0];
          const ty = y < 90 ? y - 7 : y + 11;
          label(x, ty);
        } else if (leads.length === 2) {
          const [[x1, y1], [x2, y2]] = leads, mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
          S_('line', { x1, y1, x2, y2, class: 'lead' }, svg);
          if (kind === 'led') S_('circle', { cx: mx, cy: my, r: 4, fill: ({ red: '#e23', green: '#2c4', yellow: '#ec2', blue: '#38f', white: '#eee' })[p.color || p.value] || '#e23', class: 'ledb' }, svg);
          else if (kind === 'axial') { const ang = Math.atan2(y2 - y1, x2 - x1) * 180 / Math.PI; S_('rect', { x: mx - 6, y: my - 2.2, width: 12, height: 4.4, rx: 2, transform: `rotate(${ang} ${mx} ${my})`, class: p.type === 'R' ? 'res' : 'dio' }, svg); }
          else S_('circle', { cx: mx, cy: my, r: kind === 'can' ? 4.2 : 3.2, class: kind === 'can' ? 'can' : 'disc' }, svg);
          label(mx, my - 6);
        } else {
          const xs = leads.map(q2 => q2[0]), ys = leads.map(q2 => q2[1]);
          const mx = (Math.min(...xs) + Math.max(...xs)) / 2, my = Math.min(...ys) - 5;
          for (const [x, y] of leads) S_('line', { x1: x, y1: y, x2: mx + (x - mx) * 0.5, y2: my + 2, class: 'lead' }, svg);
          S_('path', { d: `M${mx - 6} ${my + 2} L${mx + 6} ${my + 2} A6 5 0 0 0 ${mx - 6} ${my + 2}Z`, class: 'to92' }, svg);
          label(mx, my - 5);
        }
      }
      for (const p of c.parts) CL.pinsOf(p).forEach((pin, i) => { if (CL.pinNets(c)[`${p.ref}.${pin}`] === undefined) return; const [x, y] = at(bb.leads[p.ref][i][0]); hit(svg, `${p.ref}.${pin}`, { cx: x, cy: y, r: 3.4 }); });
      return svg;
    }

    function schematicSvg(c) {
      const sch = CL.schematic(c), SCH = CL.CS.SCH, units = CL.simUnits(c);
      const pts = [];
      sch.comps.forEach(cp => { for (const p of SCH.pinPoints(cp)) pts.push(p); });
      for (const w of sch.wires) pts.push([w.x1, w.y1], [w.x2, w.y2]);
      const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
      const x0 = Math.min(...xs) - 3, y0 = Math.min(...ys) - 3, x1 = Math.max(...xs) + 3, y1 = Math.max(...ys) + 3;
      const svg = svgRoot(x0, y0, x1 - x0, y1 - y0, 'ff-sch');
      for (const w of sch.wires) S_('line', { x1: w.x1, y1: w.y1, x2: w.x2, y2: w.y2, class: 'w' }, svg);
      sch.comps.forEach((cp, ci) => {
        const pp = SCH.pinPoints(cp);
        if (cp.type === 'GND') { const [x, y] = pp[0]; S_('path', { d: `M${x} ${y}v0.6M${x - 0.6} ${y + 0.6}h1.2M${x - 0.38} ${y + 0.85}h0.76M${x - 0.16} ${y + 1.1}h0.32`, class: 'w' }, svg); return; }
        if (cp.type === 'PROBE') { const [x, y] = pp[0]; const t = S_('text', { x: x + 0.3, y: y - 0.35, class: 'probe' }, svg); t.textContent = '▸' + cp.name; return; }
        const u = units[ci];
        const label = `${cp.name}${u && u.part.value ? ' ' + CL.valueText(u.part) : ''}`;
        if (pp.length === 2) {
          const [[ax, ay], [bx, by]] = pp, mx = (ax + bx) / 2, my = (ay + by) / 2, horiz = Math.abs(bx - ax) > Math.abs(by - ay);
          S_('line', { x1: ax, y1: ay, x2: bx, y2: by, class: 'w' }, svg);
          const bw = horiz ? 2 : 0.9, bh = horiz ? 0.9 : 2;
          const sym = { R: 'R', C: 'C', LED: 'LED', D: 'D', ZD: 'Z', V: '~', PUSH: 'SW', SW: 'SW', L: 'L', I: 'I' }[cp.type] || cp.type;
          S_('rect', { x: mx - bw / 2, y: my - bh / 2, width: bw, height: bh, rx: 0.15, class: 'body t-' + cp.type }, svg);
          const tt = S_('text', { x: mx, y: my + 0.22, class: 'sym' }, svg); tt.textContent = sym === '~' ? (cp.props.wave === 'dc' ? '=' : '~') : sym;
          const tl = S_('text', { x: horiz ? mx : mx + 0.8, y: horiz ? my - 0.8 : my + 0.2, class: 'lab' + (horiz ? '' : ' left') }, svg); tl.textContent = label;
        } else {
          const bx0 = Math.min(...pp.map(p => p[0])), bx1 = Math.max(...pp.map(p => p[0])), by0 = Math.min(...pp.map(p => p[1])), by1 = Math.max(...pp.map(p => p[1]));
          const inset = 0.7;
          const rx0 = bx0 + (bx1 - bx0 > 2 ? inset : -0.9), rx1 = bx1 - (bx1 - bx0 > 2 ? inset : -0.9), ry0 = by0 + (by1 - by0 > 2 ? inset : -0.9), ry1 = by1 - (by1 - by0 > 2 ? inset : -0.9);
          S_('rect', { x: Math.min(rx0, rx1), y: Math.min(ry0, ry1), width: Math.abs(rx1 - rx0), height: Math.abs(ry1 - ry0), rx: 0.2, class: 'body ic' }, svg);
          for (const [px, py] of pp) {
            const cx = Math.min(Math.max(px, Math.min(rx0, rx1)), Math.max(rx0, rx1)), cy = Math.min(Math.max(py, Math.min(ry0, ry1)), Math.max(ry0, ry1));
            S_('line', { x1: px, y1: py, x2: cx, y2: cy, class: 'w' }, svg);
          }
          const tl = S_('text', { x: (bx0 + bx1) / 2, y: (by0 + by1) / 2 + 0.25, class: 'sym' }, svg); tl.textContent = cp.name;
          const tv = S_('text', { x: (bx0 + bx1) / 2, y: Math.min(ry0, ry1) - 0.35, class: 'lab' }, svg); tv.textContent = u && u.part.value ? u.part.value : '';
        }
        if (u) pp.forEach(([x, y], j) => hit(svg, `${u.part.ref}.${u.pins[j]}`, { cx: x, cy: y, r: 0.45 }));
      });
      return svg;
    }

    // ------------------------------------------------------------------ the meter
    const lcd = h('div', { class: 'ff-lcd', 'aria-live': 'polite' }, '—');
    const lcdSub = h('div', { class: 'ff-lcdsub' });
    const scopeBox = h('div', { class: 'ff-scope', hidden: true });
    function pinSelect(val, onchange, label) {
      const sel = h('select', { class: 't-select', 'aria-label': label }, h('option', { value: '' }, '— choose a point —'),
        G.c.parts.map(p => h('optgroup', { label: `${p.ref} ${CL.valueText(p)}` }, CL.pinsOf(p).filter(pin => CL.pinNets(G.c)[`${p.ref}.${pin}`] !== undefined).map(pin => h('option', { value: `${p.ref}.${pin}` }, FF.pinLabel(G.c, `${p.ref}.${pin}`))))));
      sel.value = val || '';
      sel.addEventListener('change', () => onchange(sel.value || null));
      return sel;
    }
    function renderMeter() {
      const modes = Object.entries(FF.MODES);
      const mseg = h('div', { class: 'ff-modes', role: 'group', 'aria-label': 'Meter range' }, modes.map(([id, label]) => h('button', { type: 'button', class: 'ff-mode' + (S.meter === id ? ' on' : ''), onclick: () => { S.meter = id; if (id === 'scope') S.placing = 'red'; renderMeter(); renderView(); } }, label.replace(' (power off)', ''), h('small', {}, `${FF.COST[id]}`))));
      const gnd = h('input', { type: 'checkbox', checked: S.blackGnd, onchange: e => { S.blackGnd = e.target.checked; S.placing = 'red'; renderMeter(); renderView(); } });
      const redSel = pinSelect(S.red, v => { S.red = v; markProbes(); renderMeterBtn(); }, 'Red probe');
      const blackSel = pinSelect(S.black, v => { S.black = v; markProbes(); renderMeterBtn(); }, 'Black probe');
      blackSel.disabled = S.blackGnd || S.meter === 'scope';
      const off = /power off/.test(FF.MODES[S.meter]);
      rc(meterEl, 
        h('div', { class: 'ff-jh' }, h('b', {}, 'Multimeter and scope'), h('span', { class: 'ff-pw' + (off ? ' off' : '') }, off ? 'power OFF' : 'power ON')),
        mseg,
        h('div', { class: 'ff-probes' },
          h('label', { class: 'ff-pr red' }, h('span', {}, S.meter === 'scope' ? 'Scope probe' : 'Red (+)'), redSel),
          h('label', { class: 'ff-pr black' }, h('span', {}, 'Black (COM)'), blackSel),
          h('label', { class: 'ff-chk' }, gnd, S.meter === 'scope' ? ' scope ground clip on 0 V' : ' black on 0 V (ground)')),
        meterBtnRow, h('div', { class: 'ff-disp' }, lcd, lcdSub), scopeBox);
      renderMeterBtn();
    }
    const meterBtnRow = h('div', { class: 'ff-row' });
    function renderMeterBtn() {
      const ready = S.red && (S.blackGnd || S.meter === 'scope' || S.black);
      rc(meterBtnRow, h('button', { class: 't-btn', type: 'button', disabled: !ready, onclick: doMeasure }, `Measure (${FF.COST[S.meter]} time unit${FF.COST[S.meter] > 1 ? 's' : ''})`),
        !ready ? h('span', { class: 't-hint' }, S.red ? 'place the black probe' : 'place the red probe') : null);
    }
    function doMeasure() {
      const black = S.blackGnd || S.meter === 'scope' ? gndPin() : S.black;
      if (!S.red || !black) return;
      let m, good;
      try { m = FF.measure(G, { mode: S.meter, red: S.red, black }); good = FF.measure(G.good, { mode: S.meter, red: S.red, black }); } catch (e) { k.toast('The meter could not read that: ' + e.message, 'err'); return; }
      G.log.push({ ...m, good, black, n: G.log.length + 1, after: G.done });
      if (!G.done) G.time += m.cost;
      showReading(m, good);
      renderLog(); renderJob();
    }
    function showReading(m, good) {
      const showGood = S.mode !== 'challenge' || G.done;
      lcd.textContent = m.mode === 'scope' ? (m.stats.pp < 0.05 ? FF.CL.CS.EN.fmt(m.stats.avg, 'V', 3) : FF.CL.CS.EN.fmt(m.stats.pp, 'V', 3) + ' p-p') : m.text;
      lcd.classList.toggle('beep', !!m.beep);
      rc(lcdSub, h('span', {}, `${FF.MODES[m.mode]} · ${FF.pinLabel(G.c, m.red)}${m.mode === 'scope' ? '' : ' → ' + FF.pinLabel(G.c, m.black)}`), showGood ? h('span', { class: 'ff-exp' }, `a good board reads ${good.text}`) : null);
      scopeBox.hidden = m.mode !== 'scope';
      if (m.mode === 'scope') rc(scopeBox, scopePlot(m, showGood ? good : null), h('div', { class: 'ff-sc' }, m.text));
    }
    function scopePlot(m, good) {
      const W = 320, H = 130, pl = 34, pr = 6, pt = 8, pb = 18;
      const svg = S_('svg', { viewBox: `0 0 ${W} ${H}`, class: 'ff-scsvg', role: 'img', 'aria-label': 'Scope trace' });
      if (!m.trace) { S_('text', { x: W / 2, y: H / 2, class: 'scl', 'text-anchor': 'middle' }, svg).textContent = 'no time-varying run for this circuit'; return svg; }
      const all = m.trace.v.concat(good && good.trace ? good.trace.v : []);
      let lo = Math.min(0, ...all), hi = Math.max(...all);
      if (hi - lo < 0.5) { const mid = (hi + lo) / 2; lo = mid - 0.25; hi = mid + 0.25; }
      const t0 = m.trace.t[0], t1 = m.trace.t[m.trace.t.length - 1];
      const X = t => pl + (t - t0) / (t1 - t0 || 1) * (W - pl - pr), Y = v => pt + (hi - v) / (hi - lo) * (H - pt - pb);
      S_('rect', { x: pl, y: pt, width: W - pl - pr, height: H - pt - pb, class: 'scbg' }, svg);
      for (let i = 0; i <= 4; i++) { const v = lo + (hi - lo) * i / 4; S_('line', { x1: pl, x2: W - pr, y1: Y(v), y2: Y(v), class: 'scg' }, svg); S_('text', { x: pl - 3, y: Y(v) + 3, class: 'scl', 'text-anchor': 'end' }, svg).textContent = FF.CL.CS.EN.fmt(v, 'V', 2); }
      for (let i = 0; i <= 8; i++) S_('line', { x1: X(t0 + (t1 - t0) * i / 8), x2: X(t0 + (t1 - t0) * i / 8), y1: pt, y2: H - pb, class: 'scg' }, svg);
      S_('text', { x: W - pr, y: H - 4, class: 'scl', 'text-anchor': 'end' }, svg).textContent = `${FF.CL.CS.EN.fmt((t1 - t0) / 8, 's', 2)}/div`;
      const line = (tr, cls) => { const step = Math.max(1, Math.floor(tr.t.length / 600)); let d = ''; for (let i = 0; i < tr.t.length; i += step) d += (d ? 'L' : 'M') + X(tr.t[i]).toFixed(1) + ' ' + Y(tr.v[i]).toFixed(1); S_('path', { d, class: cls }, svg); };
      if (good && good.trace) line(good.trace, 'scgood');
      line(m.trace, 'sctr');
      if (good && good.trace) S_('text', { x: pl + 4, y: pt + 10, class: 'scl good' }, svg).textContent = '- - a good board';
      return svg;
    }

    // ------------------------------------------------------------------ the log
    function renderLog() {
      const showGood = S.mode !== 'challenge' || G.done;
      if (!G.log.length) { rc(logEl, h('b', {}, 'Measurements'), h('p', { class: 't-hint' }, 'None yet. An expert checks the supply first, then splits the circuit in half.')); return; }
      rc(logEl, h('b', {}, 'Measurements'), h('div', { class: 't-table-wrap' }, h('table', { class: 't-table ff-lt' },
        h('thead', {}, h('tr', {}, h('th', {}, '#'), h('th', {}, 'Range'), h('th', {}, 'Points'), h('th', {}, 'Reading'), showGood ? h('th', {}, 'Good board') : null, h('th', {}, 'Cost'))),
        h('tbody', {}, G.log.map(m => h('tr', { class: showGood && m.text !== m.good.text ? 'diff' : '' }, h('td', {}, String(m.n)), h('td', {}, FF.MODES[m.mode].replace(' (power off)', '')),
          h('td', {}, FF.pinLabel(G.c, m.red) + (m.mode === 'scope' ? '' : ' → ' + FF.pinLabel(G.c, m.black))), h('td', { class: 'mono' }, m.text), showGood ? h('td', { class: 'mono' }, m.good.text) : null, h('td', {}, m.after ? '—' : String(m.cost))))))));
    }

    // ------------------------------------------------------------------ diagnosis
    function renderDiag() {
      if (S.mode === 'teach') { diagEl.hidden = true; return; }
      diagEl.hidden = false;
      if (G.done) { rc(diagEl, h('b', {}, 'Diagnosis'), h('p', { class: 't-hint' }, G.solved ? 'Solved — see the explanation below. Keep probing to compare, or start a new job.' : 'Revealed — see the explanation below.'), h('button', { class: 't-btn', type: 'button', onclick: () => start() }, S.mode === 'teach' ? 'Restart' : 'Next job')); return; }
      const c = G.c;
      const partSel = h('select', { class: 't-select', 'aria-label': 'Faulty part' }, h('option', { value: '' }, '— which part? —'), c.parts.map(p => h('option', { value: p.ref }, `${p.ref} — ${CL.TYPES[p.type].label}${p.value ? ' ' + CL.valueText(p) : ''}`)), h('option', { value: FF.BOARD }, G.build === 'pcb' ? 'The board: copper and solder' : 'The breadboard wiring'));
      const kindSel = h('select', { class: 't-select', 'aria-label': 'Fault type' });
      const netsBox = h('div', { class: 'ff-nets' });
      const nets = Object.keys(c.nets);
      const netSel = label => { const s = h('select', { class: 't-select', 'aria-label': label }, h('option', { value: '' }, '— net —'), nets.map(n => h('option', { value: n }, `${n} (${c.nets[n].length} pins)`))); return s; };
      let nA = null, nB = null;
      const fillKinds = () => {
        const ref = partSel.value;
        const p = c.parts.find(x => x.ref === ref);
        const kinds = ref === FF.BOARD ? FF.BOARD_KINDS[G.build] : p ? (FF.PART_KINDS[p.type] || []) : [];
        rc(kindSel, h('option', { value: '' }, '— what is wrong with it? —'), kinds.map(kd => h('option', { value: kd }, FF.KINDS[kd].label)));
        fillNets();
      };
      const fillNets = () => {
        const kd = kindSel.value;
        nA = nB = null;
        if (kd === 'bridge' || kd === 'touch') { nA = netSel('First net'); nB = netSel('Second net'); rc(netsBox, h('span', { class: 't-label' }, 'Which two nets are joined?'), nA, nB); }
        else if (kd === 'track' || kd === 'jumper') { nA = netSel('Broken net'); rc(netsBox, h('span', { class: 't-label' }, 'Which net is broken?'), nA); }
        else rc(netsBox, );
      };
      partSel.addEventListener('change', fillKinds);
      kindSel.addEventListener('change', fillNets);
      fillKinds();
      const msg = h('p', { class: 'ff-msg', 'aria-live': 'polite' });
      const go = () => {
        if (!partSel.value || !kindSel.value) { msg.textContent = 'Pick the part and what is wrong with it.'; return; }
        const guess = { ref: partSel.value, kind: kindSel.value };
        if (nA) { if (!nA.value || (nB && !nB.value)) { msg.textContent = 'Pick the net(s) too.'; return; } if (nB) guess.nets = [nA.value, nB.value]; else guess.net = nA.value; }
        const j = FF.judge(G, guess);
        if (j.ok) { finish(true); return; }
        G.wrong++;
        msg.textContent = j.part ? `Right part, but not that fault (${G.wrong} wrong so far). Measure some more.` : `Not ${guess.ref === FF.BOARD ? 'the wiring' : guess.ref} (${G.wrong} wrong so far) — each wrong call costs 40 % of the points.`;
        renderJob();
      };
      rc(diagEl, h('b', {}, 'Diagnosis'), h('div', { class: 'ff-dg' }, partSel, kindSel), netsBox,
        h('div', { class: 'ff-row' }, h('button', { class: 't-btn', type: 'button', onclick: go }, 'Call it'), h('button', { class: 't-btn ghost', type: 'button', onclick: async () => { if (await k.confirm('Give up and see the answer? The job scores nothing.', { ok: 'Show me' })) finish(false); } }, 'Give up')), msg);
    }
    function finish(solved, teach = false) {
      G.done = true; G.solved = solved;
      G.points = teach ? 0 : FF.score({ time: Math.max(1, G.time), wrong: G.wrong, mode: S.mode, solved });
      if (!teach && S.mode !== 'teach') {
        progress = FF.record(progress, { circuit: G.c.id, kind: G.fault.kind, solved, probes: G.log.filter(m => !m.after).length, time: G.time, points: G.points, mode: S.mode, at: Date.now() });
        st.set('progress', progress);
      }
      renderAll(); renderProgress();
      if (!teach) k.toast(solved ? `Found it — ${G.points} points` : 'Here is what it was');
      resultEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }

    // ------------------------------------------------------------------ expected voltages and the explanation
    function renderTable() {
      const reveal = G.done, show = S.mode !== 'challenge' || reveal;
      tableEl.hidden = !show;
      if (!show) return;
      const EN = CL.CS.EN, fs = s => (s.pp > 0.2 ? `${EN.fmt(s.min, 'V', 3)} … ${EN.fmt(s.max, 'V', 3)}${isFinite(s.freq) ? ' · ' + EN.fmt(s.freq, 'Hz', 3) : ''}` : EN.fmt(s.avg, 'V', 3));
      const rows = FF.voltageTable(G);
      rc(tableEl, h('b', {}, reveal ? 'Expected voltages against this board' : 'Expected voltages (the good circuit)'),
        h('p', { class: 't-hint' }, 'From the negative terminal / 0 V, in the order an expert follows the circuit from the supply. A varying signal shows its range (and frequency) — a DMM would show its average.'),
        h('div', { class: 't-table-wrap' }, h('table', { class: 't-table ff-vt' },
          h('thead', {}, h('tr', {}, h('th', {}, 'Net'), h('th', {}, 'Pins'), h('th', {}, 'Good board'), reveal ? h('th', {}, 'This board') : null)),
          h('tbody', {}, rows.map(r => h('tr', { class: reveal && r.wrong ? 'diff' : '' }, h('td', { class: 'mono' }, r.net), h('td', { class: 'pins' }, r.pins.map(p => FF.pinLabel(G.c, p)).join(', ')), h('td', { class: 'mono' }, fs(r.good)),
            reveal ? h('td', { class: 'mono' }, r.split ? [...new Set(r.badAll.map(fs))].join(' / ') + ' (split)' : fs(r.bad)) : null))))));
    }
    function renderResult() {
      resultEl.hidden = !G.done;
      if (!G.done) return;
      const f = G.fault;
      const sy = G.symptoms.map(s => h('li', {}, cap(s.text)));
      rc(resultEl, 
        h('div', { class: 'ff-title', role: 'heading', 'aria-level': '3' }, G.solved ? (S.mode === 'teach' ? 'What it was' : `Found it — ${G.points} points`) : 'The answer'),
        h('p', { class: 'ff-ans' }, h('b', {}, `${FF.KINDS[f.kind].label}: `), f.desc + '.'),
        S.mode !== 'teach' ? h('p', { class: 't-hint' }, `${G.log.filter(m => !m.after).length} measurements, ${G.time} time units (par ${FF.PAR}), ${G.wrong} wrong call${G.wrong === 1 ? '' : 's'}.`) : null,
        h('b', {}, 'What the simulation shows against a good board'), h('ul', { class: 'ff-ul' }, sy),
        h('b', {}, 'How an expert would find it'), h('ol', { class: 'ff-ol' }, FF.expertPath(G).map(s => h('li', {}, s))),
        h('p', { class: 't-hint' }, 'Every reading here comes from the circuit-sim solver, run on the good netlist and on the faulty one. The table above lists what each net should read.'));
    }

    renderSetup();
    start();
  });

  const CSS = `
  .tool-root .ff-top { display: flex; flex-direction: column; gap: .55rem; }
  .tool-root .ff-setup { display: flex; flex-wrap: wrap; gap: .5rem .9rem; align-items: flex-end; }
  .tool-root .ff-f { display: flex; flex-direction: column; gap: .2rem; min-width: 0; max-width: 100%; }
  .tool-root .ff-f .t-select { max-width: 100%; }
  .tool-root .ff-prog { display: flex; flex-wrap: wrap; gap: .3rem 1.1rem; font-size: .86rem; color: var(--muted); align-items: center; }
  .tool-root .ff-prog b { color: var(--ink); }
  .tool-root .ff-link { border: 0; background: none; color: var(--accent); cursor: pointer; font-size: .85rem; padding: 0; }
  .tool-root .ff-job, .tool-root .ff-teach, .tool-root .ff-log, .tool-root .ff-table, .tool-root .ff-result { margin-top: .8rem; }
  .tool-root .ff-jh { display: flex; flex-wrap: wrap; gap: .35rem .6rem; align-items: center; }
  .tool-root .ff-badge { font: 600 .74rem var(--sans); border: 1px solid var(--line); border-radius: 999px; padding: .05rem .5rem; color: var(--muted); }
  .tool-root .ff-title { margin: .35rem 0 .2rem; font: 700 1.2rem/1.3 var(--sans); color: var(--ink); }
  .tool-root .ff-sum { margin: 0 0 .4rem; color: var(--muted); font-size: .9rem; }
  .tool-root .ff-complaint { margin: .3rem 0; padding: .5rem .7rem; border-left: 4px solid #d97706; background: color-mix(in srgb, #d97706 9%, transparent); border-radius: 6px; }
  .tool-root .ff-time { margin: .3rem 0 0; font-size: .85rem; color: var(--muted); }
  .tool-root .ff-teach p { margin: .4rem 0; }
  .tool-root .ff-after { padding: .45rem .7rem; border-left: 4px solid var(--accent); background: color-mix(in srgb, var(--accent) 8%, transparent); border-radius: 6px; }
  .tool-root .ff-row { display: flex; flex-wrap: wrap; gap: .45rem; align-items: center; margin: .45rem 0; }
  .tool-root .ff-main { display: grid; grid-template-columns: minmax(0, 1fr); gap: .8rem; margin-top: .8rem; }
  @media (min-width: 960px) { .tool-root .ff-main { grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr); align-items: start; } }
  .tool-root .ff-left, .tool-root .ff-right { min-width: 0; }
  .tool-root .ff-right { display: flex; flex-direction: column; gap: .8rem; }
  .tool-root .ff-tabs { display: flex; gap: .3rem; margin-bottom: .5rem; }
  .tool-root .ff-tab { font: 600 .85rem var(--sans); padding: .35rem .8rem; border: 1px solid var(--line); border-radius: 8px; background: var(--surface); color: var(--ink); cursor: pointer; }
  .tool-root .ff-tab.on { background: var(--accent); border-color: var(--accent); color: #fff; }
  .tool-root .ff-view { border: 1px solid var(--line); border-radius: 10px; background: var(--bg); padding: .4rem; overflow: auto; }
  .tool-root .ff-view svg { display: block; width: 100%; height: auto; max-height: 64vh; }
  .tool-root .ff-view.breadboard svg { min-width: 520px; }
  .tool-root .ff-vh { margin: .4rem 0 0; }
  .tool-root .ff-pcb .pboard { fill: #1d5e3a; }
  .tool-root .ff-pcb .trk { stroke-linecap: round; fill: none; }
  .tool-root .ff-pcb .trk.F { stroke: #c98a3a; }
  .tool-root .ff-pcb .trk.B { stroke: #4f86c6; opacity: .65; }
  .tool-root .ff-pcb .pad { fill: #d9a441; }
  .tool-root .ff-pcb .via { fill: #c98a3a; }
  .tool-root .ff-pcb .drill { fill: #10241a; }
  .tool-root .ff-pcb .silk { stroke: #f4f4ee; fill: none; stroke-linecap: round; stroke-linejoin: round; opacity: .9; }
  .tool-root .hit { fill: transparent; stroke: transparent; cursor: crosshair; }
  .tool-root .hit:hover, .tool-root .hit:focus { stroke: #fff; stroke-width: .25; outline: none; }
  .tool-root .ff-bb .hit:hover, .tool-root .ff-bb .hit:focus { stroke: #333; stroke-width: 1; }
  .tool-root .ff-sch .hit:hover, .tool-root .ff-sch .hit:focus { stroke: var(--accent); stroke-width: .12; }
  .tool-root .hit.red { fill: #e1252580; stroke: #e12525; stroke-width: .4; }
  .tool-root .hit.black { fill: #11111180; stroke: #111; stroke-width: .4; }
  .tool-root .ff-bb .hit.red, .tool-root .ff-bb .hit.black { stroke-width: 1.4; }
  .tool-root .ff-sch .hit.red, .tool-root .ff-sch .hit.black { stroke-width: .14; }
  .tool-root .ff-bb .bbody { fill: #f3f1ea; stroke: #cfcab8; }
  .tool-root .ff-bb .trench { fill: #e2ddcd; }
  .tool-root .ff-bb .rail { stroke-width: .8; }
  .tool-root .ff-bb .rail.plus { stroke: #d62828; } .tool-root .ff-bb .rail.minus { stroke: #1d4ed8; }
  .tool-root .ff-bb .hole { fill: #9a9585; }
  .tool-root .ff-bb .bbn { font: 5px var(--mono); fill: #8a8577; text-anchor: middle; }
  .tool-root .ff-bb .jw { fill: none; stroke-width: 2.2; stroke-linecap: round; }
  .tool-root .ff-bb .lead { stroke: #8f8f8f; stroke-width: 1; }
  .tool-root .ff-bb .res { fill: #e9cf9f; stroke: #8b6d3a; stroke-width: .5; }
  .tool-root .ff-bb .dio { fill: #333; stroke: #111; stroke-width: .5; }
  .tool-root .ff-bb .disc { fill: #d9902a; stroke: #8a5410; stroke-width: .5; }
  .tool-root .ff-bb .can { fill: #2a4c8f; stroke: #142a55; stroke-width: .5; }
  .tool-root .ff-bb .ledb { stroke: #0005; stroke-width: .6; }
  .tool-root .ff-bb .to92 { fill: #222; }
  .tool-root .ff-bb .ic { fill: #2b2b2b; }
  .tool-root .ff-bb .notch { fill: #555; }
  .tool-root .ff-bb .iclab { font: 600 5px var(--mono); fill: #eee; text-anchor: middle; }
  .tool-root .ff-bb .plab { font: 600 5px var(--mono); fill: #333; text-anchor: middle; }
  .tool-root .ff-sch .w { stroke: var(--ink); stroke-width: .08; fill: none; stroke-linecap: round; }
  .tool-root .ff-sch .body { fill: var(--surface); stroke: var(--ink); stroke-width: .08; }
  .tool-root .ff-sch .sym { font: 600 .5px var(--mono); fill: var(--ink); text-anchor: middle; }
  .tool-root .ff-sch .lab { font: .5px var(--sans); fill: var(--muted); text-anchor: middle; }
  .tool-root .ff-sch .lab.left { text-anchor: start; }
  .tool-root .ff-sch .probe { font: 600 .45px var(--sans); fill: var(--accent); }
  .tool-root .ff-meter { display: flex; flex-direction: column; gap: .45rem; }
  .tool-root .ff-pw { font: 700 .72rem var(--sans); padding: .05rem .45rem; border-radius: 6px; background: #1e7a4520; color: #1e7a45; }
  .tool-root .ff-pw.off { background: #b4231820; color: #b42318; }
  .tool-root .ff-modes { display: grid; grid-template-columns: repeat(auto-fill, minmax(6.4rem, 1fr)); gap: .3rem; }
  .tool-root .ff-mode { font: 600 .8rem var(--sans); padding: .4rem .45rem; border: 1px solid var(--line); border-radius: 8px; background: var(--surface); color: var(--ink); cursor: pointer; display: flex; justify-content: space-between; gap: .3rem; align-items: center; min-height: 2.3rem; text-align: left; }
  .tool-root .ff-mode small { font-weight: 500; color: var(--muted); border: 1px solid var(--line); border-radius: 999px; padding: 0 .35rem; }
  .tool-root .ff-mode.on { border-color: var(--accent); box-shadow: inset 0 0 0 1px var(--accent); }
  .tool-root .ff-probes { display: grid; grid-template-columns: minmax(0, 1fr); gap: .35rem; }
  .tool-root .ff-pr { display: grid; grid-template-columns: 6.5rem minmax(0, 1fr); gap: .4rem; align-items: center; font-size: .85rem; }
  .tool-root .ff-pr .t-select { width: 100%; min-width: 0; }
  .tool-root .ff-pr.red span { color: #d11; font-weight: 700; } .tool-root .ff-pr.black span { font-weight: 700; }
  .tool-root .ff-chk { font-size: .85rem; }
  .tool-root .ff-disp { background: #c9d4b8; border: 2px solid #59624c; border-radius: 8px; padding: .4rem .6rem; color: #1e2418; }
  .tool-root .ff-lcd { font: 700 1.9rem/1.2 var(--mono); text-align: right; letter-spacing: .02em; }
  .tool-root .ff-lcd.beep::before { content: '♪ '; }
  .tool-root .ff-lcdsub { display: flex; flex-direction: column; gap: .1rem; font-size: .76rem; text-align: right; }
  .tool-root .ff-exp { font-weight: 700; }
  .tool-root .ff-scope { background: #0f1a12; border-radius: 8px; padding: .3rem; }
  .tool-root .ff-scsvg { display: block; width: 100%; height: auto; }
  .tool-root .ff-scsvg .scbg { fill: #0b140d; stroke: #2d4a33; }
  .tool-root .ff-scsvg .scg { stroke: #1f3a25; stroke-width: .6; }
  .tool-root .ff-scsvg .scl { font: 8px var(--mono); fill: #8fd19e; }
  .tool-root .ff-scsvg .scl.good { fill: #f2c94c; }
  .tool-root .ff-scsvg .sctr { fill: none; stroke: #5cf27a; stroke-width: 1.4; }
  .tool-root .ff-scsvg .scgood { fill: none; stroke: #f2c94c; stroke-width: 1.1; stroke-dasharray: 3 2; opacity: .85; }
  .tool-root .ff-sc { font: .8rem var(--mono); color: #8fd19e; text-align: right; padding: .1rem .3rem; }
  .tool-root .ff-lt td, .tool-root .ff-vt td { vertical-align: top; }
  .tool-root .ff-lt .mono, .tool-root .ff-vt .mono { font-family: var(--mono); white-space: nowrap; }
  .tool-root .ff-vt .pins { font-size: .8rem; color: var(--muted); min-width: 10rem; }
  .tool-root tr.diff td { background: color-mix(in srgb, #d97706 12%, transparent); }
  .tool-root .ff-dg { display: grid; grid-template-columns: minmax(0, 1fr); gap: .35rem; margin-top: .35rem; }
  .tool-root .ff-dg .t-select, .tool-root .ff-nets .t-select { width: 100%; min-width: 0; }
  .tool-root .ff-nets { display: grid; grid-template-columns: minmax(0, 1fr); gap: .3rem; margin-top: .35rem; }
  .tool-root .ff-msg { min-height: 1.2em; margin: .2rem 0 0; font-size: .88rem; color: #b45309; }
  .tool-root .ff-ans { font-size: 1.02rem; }
  .tool-root .ff-ul, .tool-root .ff-ol { margin: .3rem 0 .8rem; padding-left: 1.3rem; }
  .tool-root .ff-ul li, .tool-root .ff-ol li { margin: .25rem 0; }
  .tool-root .t-btn.ghost { background: transparent; color: var(--ink); border: 1px solid var(--line); }
  `;
})();

// Shared helpers for /tools/ pages.
//
// A tool script registers itself:
//
//   GW.tool('json', (root, k) => { root.append(k.h('div', {class: 't-panel'}, 'Hello')); });
//
// `k` is the kit below. Tools build their UI with k.h(), keep state in k.store(), and use the
// shared .t-* classes from tools.css so every tool looks and behaves alike.
(() => {
  const registry = {};

  /** Create an element: h('button', {class: 't-btn', onclick: fn}, 'Label', child, ...). */
  function h(tag, attrs, ...children) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === undefined || v === null || v === false) continue;
      if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
      else if (k === 'class') el.className = v;
      else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
      else if (k === 'dataset') Object.assign(el.dataset, v);
      else if (k in el && k !== 'list' && typeof v !== 'string') el[k] = v;
      else el.setAttribute(k, v === true ? '' : v);
    }
    for (const c of children.flat()) {
      if (c === undefined || c === null || c === false) continue;
      el.append(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return el;
  }

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

  // ?embed=1 (see "viewer mode" below): the page template has already swapped localStorage and
  // sessionStorage for in-memory stores, so nothing the reader saved is read and nothing is written.
  // The kit checks for itself too, and keeps its own in-memory store if the swap did not happen.
  const embed = (() => {
    try { return !!(document.documentElement && document.documentElement.classList.contains('gw-embed')); } catch { return false; }
  })();
  const memoryStorage = () => {
    const m = new Map();
    return { getItem: k => m.has(String(k)) ? m.get(String(k)) : null, setItem: (k, v) => { m.set(String(k), String(v)); }, removeItem: k => { m.delete(String(k)); },
      clear: () => m.clear(), key: i => [...m.keys()][i] ?? null, get length() { return m.size; }, __gwMemory: true };
  };
  let ownMemory = null;
  /** The storage behind k.store: localStorage, or an in-memory store for this page load when embedded. */
  function persist() {
    if (!embed) return localStorage;
    try { if (localStorage && localStorage.__gwMemory) return localStorage; } catch { /* blocked */ }
    return ownMemory || (ownMemory = memoryStorage());
  }

  // In the Geeky Tools app, k.store is mirrored to the app (native.store, a JSON file per tool in its
  // data directory). localStorage stays the live store and k.store stays synchronous; the mirror
  // matters because localStorage belongs to the page's origin, http://127.0.0.1:<port>: the app's port
  // is fixed (47800), but it moves when that port is taken, and that would empty localStorage. The app's bridge reads this tool's stored keys at document start
  // (window.__gwNative.store), before the tool mounts; keys localStorage has lost are put back here.
  // Writes go to the app shortly after they happen (and when the page goes away); the first k.store(ns)
  // of a page sends the app any of that namespace's keys it does not have yet.
  const storeMirror = (() => {
    const b = typeof window !== 'undefined' && window.__gwNative;
    const snap = b && b.store;
    if (embed || !snap || !snap.tool || typeof b.fetch !== 'function') return null;
    const have = Object.assign({}, snap.data || {});   // what the app holds: '<ns>:<key>' → value
    const ls = () => { try { return localStorage; } catch { return null; } };
    const l = ls();
    if (!l) return null;
    for (const [key, v] of Object.entries(have)) {
      try { if (l.getItem('gw-tool:' + key) === null) l.setItem('gw-tool:' + key, JSON.stringify(v)); } catch { /* full */ }
    }
    let pending = {}, timer = null;
    const seen = new Set();
    function flush(keepalive = false) {
      clearTimeout(timer); timer = null;
      const body = pending; pending = {};
      if (!Object.keys(body).length) return Promise.resolve();
      return Promise.resolve(b.fetch('/v1/native/store', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), keepalive }))
        .then(() => {}, () => {});
    }
    function put(key, raw) {   // raw: the localStorage string, or null when deleted
      let v = null;
      if (raw !== null) { try { v = JSON.parse(raw); } catch { return; } }
      if (v === null) delete have[key]; else have[key] = v;
      pending[key] = v;
      if (!timer) timer = setTimeout(flush, 400);
    }
    try { addEventListener('pagehide', () => flush(true)); } catch { /* no window events */ }
    return {
      tool: snap.tool, flush, put,
      ns(ns) {
        if (seen.has(ns)) return;
        seen.add(ns);
        const pre = `gw-tool:${ns}:`;
        try {
          for (let i = 0; i < l.length; i++) {
            const key = l.key(i);
            if (!key || !key.startsWith(pre)) continue;
            const raw = l.getItem(key), short = key.slice(8);
            if (!(short in have) || JSON.stringify(have[short]) !== raw) put(short, raw);
          }
        } catch { /* blocked */ }
      },
    };
  })();

  /** Per-tool persistent state in localStorage (survives reloads; never leaves the browser).
   *  Embedded (?embed=1), it lives only for this page load. In the Geeky Tools app it is also kept
   *  in the app (see storeMirror above), so it survives a change of the app's port. */
  function store(ns) {
    const key = k => `gw-tool:${ns}:${k}`;
    if (storeMirror) storeMirror.ns(ns);
    const mirror = (k, raw) => { if (storeMirror && persist() === localStorage) storeMirror.put(`${ns}:${k}`, raw); };
    return {
      get(k, def) { try { const v = persist().getItem(key(k)); return v === null ? def : JSON.parse(v); } catch { return def; } },
      set(k, v) { try { const raw = JSON.stringify(v); persist().setItem(key(k), raw); mirror(k, raw === undefined ? null : raw); } catch {} },
      del(k) { try { persist().removeItem(key(k)); mirror(k, null); } catch {} },
    };
  }

  function debounce(fn, ms = 150) {
    let t;
    return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
  }

  let toastEl;
  function toast(msg, kind = '') {
    if (!toastEl) toastEl = h('div', { class: 't-toast', role: 'status' });
    // inside the element in full screen, if any, or it would be hidden behind it
    const host = fsHost();
    if (toastEl.parentNode !== host) host.append(toastEl);
    toastEl.textContent = msg;
    toastEl.className = 't-toast show ' + kind;
    clearTimeout(toastEl._t);
    toastEl._t = setTimeout(() => (toastEl.className = 't-toast'), 1800);
  }

  async function copy(text) {
    if (typeof text === 'string' && /[?&](?:bare|embed)=/.test(text)) text = unbare(text);   // never share ?bare=1 / ?embed=1
    try { await navigator.clipboard.writeText(text); toast('Copied'); }
    catch {
      const ta = h('textarea', { style: { position: 'fixed', opacity: 0 } }, text);
      document.body.append(ta); ta.select(); document.execCommand('copy'); ta.remove(); toast('Copied');
    }
  }

  /** A small "Copy" button that copies get() (a string or a function returning one). */
  const copyButton = (get, label = 'Copy') =>
    h('button', { class: 't-copy', type: 'button', onclick: () => copy(typeof get === 'function' ? get() : get) }, label);

  /** Save data as a file: a download in a browser; in the Geeky Tools app, the save panel
   *  (resolves to the saved file's info, or null when cancelled). */
  function download(name, data, type = 'text/plain') {
    if (native) return nativeSaveAs(name, data, type);
    webDownload(name, data, type);
  }
  function webDownload(name, data, type = 'text/plain') {
    const blob = data instanceof Blob ? data : new Blob([data], { type });
    const a = h('a', { href: URL.createObjectURL(blob), download: name });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }

  function readFile(file, as = 'text') {
    return new Promise((ok, bad) => {
      const r = new FileReader();
      r.onload = () => ok(r.result); r.onerror = () => bad(r.error);
      if (as === 'arrayBuffer') r.readAsArrayBuffer(file);
      else if (as === 'dataURL') r.readAsDataURL(file);
      else r.readAsText(file);
    });
  }

  /** Open a file picker; resolves with the chosen File (or null). In the Geeky Tools app, the open
   *  panel: the File carries `gwHandle` (its info) so the tool can save back to it (k.doc). */
  function pickFile(accept = '') {
    if (native) return nativePick(accept);
    return webPick(accept);
  }
  function webPick(accept = '') {
    return new Promise(ok => {
      const i = h('input', { type: 'file', accept, style: { display: 'none' } });
      i.onchange = () => { ok(i.files[0] || null); i.remove(); };
      document.body.append(i); i.click();
    });
  }

  /** Segmented control: seg([['a','A'],['b','B']], 'a', v => ...) */
  function seg(options, value, onchange) {
    const wrap = h('div', { class: 't-seg', role: 'group' });
    const set = v => { value = v; $$('button', wrap).forEach(b => b.classList.toggle('on', b.dataset.v === String(v))); };
    for (const [v, label] of options) {
      wrap.append(h('button', { type: 'button', dataset: { v: String(v) }, onclick: () => { set(v); onchange && onchange(v); } }, label));
    }
    set(value);
    wrap.value = () => value;
    wrap.set = set;
    return wrap;
  }

  /** Tabs: tabs([{id, label, render: el => ...}], storeObj). Renders lazily; remembers the tab. */
  function tabs(list, st) {
    const bar = h('div', { class: 't-tabs', role: 'tablist' });
    const body = h('div');
    const panes = {};
    const show = id => {
      $$('button', bar).forEach(b => b.classList.toggle('on', b.dataset.id === id));
      for (const t of list) {
        if (t.id === id && !panes[id]) { panes[id] = h('div'); t.render(panes[id]); body.append(panes[id]); }
        if (panes[t.id]) panes[t.id].hidden = t.id !== id;
      }
      st && st.set('tab', id);
      history.replaceState(null, '', '#' + id);
    };
    for (const t of list) bar.append(h('button', { type: 'button', role: 'tab', dataset: { id: t.id }, onclick: () => show(t.id) }, t.label));
    const fromHash = location.hash.slice(1);
    const start = list.find(t => t.id === fromHash) ? fromHash : (st && st.get('tab', null)) || list[0].id;
    const el = h('div', {}, bar, body);
    el.show = show;
    // A tab id in the hash can also match an element id in the help text (#crc on the CRC
    // page); the browser would then jump down the page. Keep the tool in view instead.
    if (fromHash && list.some(t => t.id === fromHash)) {
      const keep = () => { const other = document.getElementById(fromHash); if (other && !el.contains(other)) window.scrollTo(0, 0); };
      queueMicrotask(keep);
      addEventListener('load', () => setTimeout(keep, 0), { once: true });
    }
    queueMicrotask(() => show(list.find(t => t.id === start) ? start : list[0].id));
    return el;
  }

  /** Labelled field: field('Label', control, 'optional hint'). */
  const field = (label, control, hint) =>
    h('label', { class: 't-field', style: { display: 'block', minWidth: 0 } }, h('span', { class: 't-label' }, label), control, hint && h('p', { class: 't-hint' }, hint));

  const fmtBytes = n => {
    if (!isFinite(n)) return '—';
    const u = ['B', 'KB', 'MB', 'GB', 'TB']; let i = 0;
    while (Math.abs(n) >= 1024 && i < u.length - 1) { n /= 1024; i++; }
    return (i ? n.toFixed(n < 10 ? 2 : 1) : n) + ' ' + u[i];
  };

  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  /** Bind Cmd/Ctrl+Enter inside root to fn. */
  function onRun(root, fn) {
    root.addEventListener('keydown', e => { if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') { e.preventDefault(); fn(); } });
  }

  /** Textarea that keeps Tab as indentation. */
  function codeArea(attrs = {}) {
    const ta = h('textarea', Object.assign({ class: 't-textarea', spellcheck: false, autocapitalize: 'off', autocomplete: 'off' }, attrs));
    ta.addEventListener('keydown', e => {
      if (e.key === 'Tab' && !e.metaKey && !e.ctrlKey) {
        e.preventDefault();
        const s = ta.selectionStart;
        ta.setRangeText('  ', s, ta.selectionEnd, 'end');
        ta.dispatchEvent(new Event('input'));
      }
    });
    return ta;
  }

  // ------------------------------------------------------------------ deep links
  //
  // A tool opts in once its UI is built (call it last in the tool's setup):
  //
  //   k.share({
  //     state: () => ({ re: pattern.value, flags: flags.value }),  // JSON-serialisable
  //     apply: s => { pattern.value = s.re ?? ''; flags.value = s.flags ?? ''; render(); },
  //     readable: ['re', 'flags'],   // optional: emit these as plain ?re=…&flags=… when short
  //   });
  //
  // The kit adds a "Share link" button to the tool header, applies state from the page URL on
  // load, and builds links as /tools/<slug>/?<params>#<tab>. Short flat state listed in
  // `readable` stays human-readable (and hand-writable, e.g. /tools/railroad/?re=a%7Cb);
  // anything else is packed into ?s= (deflate-raw + base64url, or plain JSON as a fallback).
  // Mark the tool with `:deeplink: true` in its .adoc so it gets the link badge.

  const b64url = bytes => {
    let s = '';
    for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  };
  const unb64url = str => {
    const s = atob(str.replace(/-/g, '+').replace(/_/g, '/'));
    const out = new Uint8Array(s.length);
    for (let i = 0; i < s.length; i++) out[i] = s.charCodeAt(i);
    return out;
  };
  async function pipe(bytes, stream) {
    const out = new Response(new Blob([bytes]).stream().pipeThrough(stream));
    return new Uint8Array(await out.arrayBuffer());
  }
  /** Pack a state object for ?s=: 'z' + deflate-raw, or 'j' + plain JSON (both base64url). */
  async function packState(obj) {
    const json = new TextEncoder().encode(JSON.stringify(obj));
    if (typeof CompressionStream === 'function') {
      try { return 'z' + b64url(await pipe(json, new CompressionStream('deflate-raw'))); } catch {}
    }
    return 'j' + b64url(json);
  }
  async function unpackState(s) {
    const body = unb64url(s.slice(1));
    const bytes = s[0] === 'z' ? await pipe(body, new DecompressionStream('deflate-raw')) : body;
    return JSON.parse(new TextDecoder().decode(bytes));
  }
  const isFlat = v => v === null || ['string', 'number', 'boolean'].includes(typeof v);

  /** Build the query string for a state object (readable params when possible). */
  async function encodeState(obj, readable = []) {
    const keys = Object.keys(obj || {});
    const plain = readable.length && keys.every(k => readable.includes(k) && isFlat(obj[k]));
    if (plain) {
      const q = new URLSearchParams();
      for (const k of keys) if (obj[k] !== null && obj[k] !== undefined && obj[k] !== '') q.set(k, String(obj[k]));
      const str = q.toString();
      if (str.length <= 600) return str;
    }
    return 's=' + (await packState(obj));
  }
  /** Read state from a query string. Readable params come back as strings (tools coerce). */
  async function decodeState(search, readable = []) {
    const q = new URLSearchParams(search);
    if (q.has('s')) return unpackState(q.get('s'));
    const obj = {};
    let any = false;
    for (const k of readable) if (q.has(k)) { obj[k] = q.get(k); any = true; }
    return any ? obj : null;
  }

  const linkIcon = () => {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('width', '16'); svg.setAttribute('height', '16');
    svg.setAttribute('aria-hidden', 'true'); svg.setAttribute('fill', 'none'); svg.setAttribute('stroke', 'currentColor');
    svg.setAttribute('stroke-width', '2'); svg.setAttribute('stroke-linecap', 'round'); svg.setAttribute('stroke-linejoin', 'round');
    for (const d of ['M10 13a5 5 0 0 0 7.07 0l3-3a5 5 0 0 0-7.07-7.07l-1.5 1.5', 'M14 11a5 5 0 0 0-7.07 0l-3 3a5 5 0 0 0 7.07 7.07l1.5-1.5']) {
      const p = document.createElementNS(ns, 'path'); p.setAttribute('d', d); svg.append(p);
    }
    return svg;
  };

  /**
   * Copy text produced asynchronously. WebKit (Safari, and the gitwebsite app's preview) only
   * allows clipboard writes inside the click itself, so hand the clipboard a promise via
   * ClipboardItem while still in the gesture; fall back to writeText / execCommand.
   */
  async function copyLater(promiseOfText) {
    if (navigator.clipboard && window.ClipboardItem) {
      try {
        const blob = promiseOfText.then(t => new Blob([t], { type: 'text/plain' }));
        await navigator.clipboard.write([new ClipboardItem({ 'text/plain': blob })]);
        return true;
      } catch {}
    }
    const text = await promiseOfText;
    try { await navigator.clipboard.writeText(text); return true; } catch {}
    try {
      const ta = h('textarea', { style: { position: 'fixed', opacity: 0 } }, text);
      document.body.append(ta); ta.select();
      const ok = document.execCommand('copy'); ta.remove();
      return ok;
    } catch { return false; }
  }

  function canonicalBase() {
    const c = document.querySelector('link[rel=canonical]');
    if (!c || !c.href) return '';
    try { const u = new URL(c.href, location.href); return u.origin + u.pathname; } catch { return ''; }
  }

  /** Make the tool's current configuration shareable as a URL (see the comment above). */
  function share({ state, apply, readable = [], label = 'Share link', autoApply = true }) {
    // Links always point at the public site, even from a local preview (127.0.0.1, the app).
    const slot = document.querySelector('[data-tool-actions]');
    // The page's canonical URL is its address on the live site, so a link copied from a preview
    // (the app serves pages under /preview/) still works once shared.
    const publicBase = (slot && slot.dataset.publicBase) || location.origin;
    const base = () => canonicalBase() || publicBase + location.pathname;
    const link = async () => {
      const q = await encodeState(state(), readable);
      const lp = launchParams();
      const all = [q, lp].filter(Boolean).join('&');
      return unbare(base() + (all ? '?' + all : '') + location.hash);
    };
    const btn = h('button', { type: 'button', class: 't-btn t-share', title: 'Copy a link that opens this tool exactly as configured now' },
      linkIcon(), h('span', {}, label));
    // The link is also shown in a field beside the button, selected, so it can be copied by hand
    // if the clipboard is unavailable.
    const box = h('input', { class: 't-input t-mono t-share-url', readonly: true, hidden: true, 'aria-label': 'Shareable link',
      onfocus: e => e.target.select() });
    btn.addEventListener('click', () => {
      const p = link();
      copyLater(p).then(async ok => {
        const url = await p;
        // Reflect the state in the address bar too (same origin only; the public URL may differ).
        try { history.replaceState(null, '', location.pathname + url.slice(base().length)); } catch { /* ignore */ }
        box.value = url; box.hidden = false; box.focus(); box.select();
        const long = url.length > 8000 ? ' — it is long (' + url.length + ' chars); some apps may cut it off' : '';
        toast(ok ? 'Link copied' + long : 'Copy the selected link (⌘C / Ctrl+C)', ok ? '' : 'err');
      }, e => toast('Could not build a link: ' + e.message, 'err'));
    });
    if (slot) slot.append(btn, box);
    // Link options (presentation / autostart) appear once the tool declares them (k.presentable).
    queueMicrotask(() => setTimeout(() => { const o = shareOptions(); if (o && slot && !slot.querySelector('.t-share-opts')) btn.after(o); }, 0));
    const ready = (async () => {
      if (!autoApply || !location.search) return false;
      try {
        const s = await decodeState(location.search, readable);
        if (s) { apply(s); return true; }
      } catch (e) { console.error(e); toast('This link could not be read: ' + e.message, 'err'); }
      return false;
    })();
    shareReady = ready;
    const handle = { button: btn, link, ready, state, apply };
    window.GW._share = handle;   // for tests: GW._share.state(), await GW._share.link()
    return handle;
  }

  // Values that look like credentials (password=…, "token": …, psk: …) never go into a link.
  const CREDENTIAL = /(\b[\w.-]*(?:passw(?:or)?d|secret|token|api_?key|psk)[\w.-]*\s*[=:]\s*)("[^"\n]*"|'[^'\n]*'|[^\s,;}]+)/gi;
  const redact = v => typeof v === 'string' ? v.replace(CREDENTIAL, '$1***') : Array.isArray(v) ? v.map(redact)
    : v && typeof v === 'object' ? Object.fromEntries(Object.entries(v).map(([a, b]) => [a, redact(b)])) : v;
  const isPlainObject = v => v !== null && typeof v === 'object' && !Array.isArray(v);

  /**
   * Share a tool's saved settings — its k.store entries — the common case for tools whose state
   * already lives in k.store. Await it FIRST, before building the UI, and build from the store as
   * usual:
   *
   *   GW.tool('gears', async (root, k) => {
   *     await k.shareStore('gears', { readable: { m: ['spur.m', 'n'], z1: ['spur.z1', 'n'] } });
   *     const st = k.store('gears');  …
   *   });
   *
   * Options:
   *   readable  short URL parameter → setting, so links can be written by hand: 'key',
   *             'key.field' (a field of an object setting), a shared 'ww:key', or [path, type]
   *             with type 'n' (number) or 'b' (boolean) to coerce hand-written values. An array
   *             ['data', 'dist'] maps each parameter to the setting of the same name. A link is
   *             written with these names when every setting maps onto one; otherwise all the
   *             settings are packed into ?s=.
   *   inbound   extra hand-written parameters: name → (value, allParams) => ({ key: value, … }).
   *   skip      keys never shared (history, personal checklists). 'tab' and keys starting with
   *             '_' are never shared, and credential-looking values are redacted.
   *   shared    { ns, prefix, keys }: settings kept in another tool namespace, carried as
   *             prefix + key (the workshop tools carry woodworking units as ww:units).
   *   scrub     settings => settings: drop tool-specific secrets before a link is built (MQTT
   *             passwords, Wi-Fi keys). Receives a fresh copy of the settings.
   *
   * Opening a link replaces the visitor's saved settings for the tool (a "Restore my settings"
   * button undoes it) and then removes the link from the address bar, so a refresh keeps later
   * edits. Resolves with the share handle.
   */
  async function shareStore(ns, opts = {}) {
    if (isPlainObject(ns)) { opts = ns; ns = opts.ns; }
    const { inbound = {}, skip = [], shared = null, scrub = x => x } = opts;
    const specs = Array.isArray(opts.readable) ? Object.fromEntries(opts.readable.map(p => [p, p])) : (opts.readable || {});
    const R = Object.entries(specs).map(([p, spec]) => {
      const [path, type] = Array.isArray(spec) ? spec : [spec];
      const [key, field] = path.split('.');
      return { p, key, field, type };
    });
    const pre = `gw-tool:${ns}:`, st = store(ns);
    const sh = shared && { st: store(shared.ns), prefix: shared.prefix || shared.ns + ':', keys: shared.keys || [] };
    const omit = n => n === 'tab' || n[0] === '_' || skip.includes(n);
    const own = () => {
      const out = [];
      try { const ls = persist(); for (let i = 0; i < ls.length; i++) { const n = ls.key(i); if (n && n.startsWith(pre) && !omit(n.slice(pre.length))) out.push(n.slice(pre.length)); } } catch {}
      return out.sort();
    };
    const read = () => {
      const o = {};
      for (const n of own()) o[n] = st.get(n);
      if (sh) for (const n of sh.keys) { const v = sh.st.get(n); if (v !== undefined) o[sh.prefix + n] = v; }
      return o;
    };
    const write = o => {
      for (const n of own()) st.del(n);
      if (sh) for (const n of sh.keys) sh.st.del(n);
      for (const [n, v] of Object.entries(o || {})) {
        if (sh && n.startsWith(sh.prefix)) { if (sh.keys.includes(n.slice(sh.prefix.length))) sh.st.set(n.slice(sh.prefix.length), v); }
        else if (!omit(n)) st.set(n, v);
      }
    };
    // Settings as readable parameters, or null when something can't be written that way.
    const flat = o => {
      const out = {};
      for (const [key, v] of Object.entries(o)) {
        if (isPlainObject(v)) {
          for (const [f, fv] of Object.entries(v)) {
            const r = R.find(r => r.key === key && r.field === f);
            if (!r || (fv !== null && typeof fv === 'object')) return null;
            out[r.p] = fv;
          }
        } else {
          const r = R.find(r => r.key === key && !r.field);
          if (!r || Array.isArray(v)) return null;
          out[r.p] = v;
        }
      }
      return out;
    };
    const coerce = (v, type) => typeof v !== 'string' ? v
      : type === 'n' || type === 'num' ? (v.trim() !== '' && isFinite(+v) ? +v : v)
      : type === 'b' || type === 'bool' ? v === 'true' || v === '1'
      : v;
    // Link contents (readable parameters, packed settings, or old links' aliases) → settings.
    const toStore = o => {
      const out = {};
      for (const [n, v] of Object.entries(isPlainObject(o) ? o : {})) {
        if (inbound[n]) { try { Object.assign(out, inbound[n](v, o)); } catch {} continue; }
        const r = R.find(r => r.p === n);
        if (!r) { out[n] = v; continue; }
        if (r.field) (out[r.key] = isPlainObject(out[r.key]) ? out[r.key] : {})[r.field] = coerce(v, r.type);
        else out[r.key] = coerce(v, r.type);
      }
      return out;
    };
    const params = [...R.map(r => r.p), ...Object.keys(inbound)];
    let mine = null;
    if (location.search) {
      try {
        const o = await decodeState(location.search, params);
        if (o) {
          const before = read();
          write(toStore(o));
          // Embedded, the link stays in the address: it is all the embed has, so a reload shows it again.
          if (!embed) history.replaceState(null, '', location.pathname + location.hash);
          if (!embed && Object.keys(before).length && JSON.stringify(before) !== JSON.stringify(read())) mine = before;
        }
      } catch (e) { console.error(e); toast('This link could not be read: ' + e.message, 'err'); }
    }
    const handle = share({
      state: () => { const o = scrub(read()) || {}; return redact(flat(o) || o); },
      apply: async o => {
        if (!embed) { write(toStore(o)); location.reload(); return; }
        // embedded: the settings live only in this page load, so reload into a link that carries them
        write(toStore(o));
        const now = scrub(read()) || {};
        const q = await encodeState(flat(now) || now, params);
        location.replace(keepBare(location.pathname + (q ? '?' + q : '') + location.hash));
      },
      readable: params,
      autoApply: false,
    });
    const slot = document.querySelector('[data-tool-actions]');
    if (mine && slot) {
      slot.append(h('p', { class: 't-hint t-share-note' }, 'Opened from a shared link, which replaced your saved settings for this tool. ',
        h('button', { class: 't-btn small', type: 'button', onclick: () => { write(mine); location.reload(); } }, 'Restore my settings')));
    }
    return handle;
  }


  /** Yes/no question in an in-page dialog. Resolves true/false. Use this, never window.confirm(): some
   *  embedded web views (the gitwebsite desktop app) show nothing for confirm/alert/prompt and answer "no". */
  function confirmBox(message, { ok = 'OK', cancel = 'Cancel', danger = false } = {}) {
    return dialogBox(message, { ok, cancel, danger });
  }
  /** Text question in an in-page dialog. Resolves the text, or null if cancelled. */
  function promptBox(message, value = '', { ok = 'OK', cancel = 'Cancel' } = {}) {
    return dialogBox(message, { ok, cancel, input: String(value ?? '') });
  }
  function dialogBox(message, o) {
    return new Promise(resolve => {
      const input = o.input != null ? h('input', { class: 't-input', type: 'text', value: o.input }) : null;
      const okBtn = h('button', { class: 't-btn ' + (o.danger ? 'danger' : 'primary'), type: 'submit' }, o.ok);
      const cancelBtn = h('button', { class: 't-btn', type: 'button' }, o.cancel);
      const form = h('form', { method: 'dialog', class: 't-dialog-form' },
        h('p', {}, message), input || '', h('div', { class: 't-row t-dialog-actions' }, cancelBtn, okBtn));
      const dlg = h('dialog', { class: 't-dialog' }, form);
      let done = false;
      const finish = v => { if (done) return; done = true; dlg.close(); dlg.remove(); resolve(v); };
      cancelBtn.onclick = () => finish(input ? null : false);
      form.onsubmit = e => { e.preventDefault(); finish(input ? input.value : true); };
      dlg.addEventListener('cancel', e => { e.preventDefault(); finish(input ? null : false); });
      fsHost().append(dlg);
      dlg.showModal();
      (input || okBtn).focus();
      if (input) input.select();
    });
  }



  // ------------------------------------------------------------------ launch flags in links
  //
  // Any tool link may carry ?present=1 (open straight into the presentation view), ?autostart=1
  // (start whatever the tool plays: a timer, a teleprompter, speech…) and ?until=<epoch ms> (count
  // down to a fixed moment, so everyone who opens the link sees the same time left). They are read
  // once, before tools touch the address bar, and survive one reload (tools that apply a link by
  // reloading the page).
  const LAUNCH_KEY = 'gw-launch:' + location.pathname;
  const launch = (() => {
    const q = new URLSearchParams(location.search);
    const on = v => v === '1' || v === 'true' || v === '';
    let L = { present: q.has('present') && on(q.get('present')), autostart: q.has('autostart') && on(q.get('autostart')), at: q.has('until') && isFinite(+q.get('until')) && +q.get('until') > 0 ? +q.get('until') : null };
    try {
      if (L.present || L.autostart || L.at) sessionStorage.setItem(LAUNCH_KEY, JSON.stringify({ ...L, t: Date.now() }));
      else {
        const saved = JSON.parse(sessionStorage.getItem(LAUNCH_KEY) || 'null');
        if (saved && Date.now() - saved.t < 15000) L = { present: !!saved.present, autostart: !!saved.autostart, at: saved.at ?? null };
      }
    } catch { /* storage blocked */ }
    if (L.present || L.autostart || L.at) {
      q.delete('present'); q.delete('autostart'); q.delete('until');
      const qs = q.toString();
      try { history.replaceState(null, '', location.pathname + (qs ? '?' + qs : '') + location.hash); } catch {}
    }
    return L;
  })();
  const consumeLaunch = () => { try { sessionStorage.removeItem(LAUNCH_KEY); } catch {} };
  let shareReady = null;   // the page's k.share() link being applied, if any

  // k.presentable({ title, open(opts) → ctl, start(opts), canAutostart, gesture, fixedTime, fixedEnd() })
  // declares what a tool can do, so the kit can add the ⛶ Present button beside Share link, offer
  // the right options when a link is built, and honour present/autostart/at when a link is opened.
  //   open({ launched })   opens the presentation view (normally via k.present) and returns its ctl.
  //   start({ at })         starts playing; `at` is an absolute end time (ms) for fixed-time links.
  //   gesture               what autostart needs first: false (nothing — timers just start),
  //                         'audio', 'mic', or 'click' (a click/tap is required by the browser).
  //   fixedTime / fixedEnd  the tool can count down to a fixed moment; fixedEnd() gives that
  //                         moment (ms) for the current setup.
  // Each field may also be a function (re-read when needed), e.g. when it depends on the active tab.
  let presentSpec = null;
  const val = (v, ...a) => (typeof v === 'function' ? v(...a) : v);
  function presentable(spec) {
    presentSpec = spec;
    const slot = document.querySelector('[data-tool-actions]');
    if (slot && !slot.querySelector('.t-present-open') && spec.headerButton !== false) {
      slot.prepend(presentButton(() => { if (val(spec.enabled) === false) return toast(spec.disabledHint || 'Nothing to present here'); spec.open({ launched: false }); }));
    }
    const sb = slot && slot.querySelector('.t-share');
    if (sb && !slot.querySelector('.t-share-opts')) { const o = shareOptions(); if (o) sb.after(o); }
    // F opens the presentation, unless the tool already gave F to full screen (k.fullscreen).
    if (spec.key !== false && fKeyOwner !== 'fullscreen') {
      fKeyOwner = 'present';
      document.addEventListener('keydown', e => {
        if (fKeyOwner !== 'present' || presenting || e.metaKey || e.ctrlKey || e.altKey || (e.key !== 'f' && e.key !== 'F')) return;
        const t = e.target;
        if (t && t.matches && (t.matches('textarea, select, input:not([type=checkbox]):not([type=radio]):not([type=range]), canvas, [contenteditable], [contenteditable] *') || t.isContentEditable)) return;
        if (val(spec.enabled) === false) return;
        e.preventDefault(); spec.open({ launched: false });
      });
    }
    if (launch.present || launch.autostart) setTimeout(() => runLaunch(spec), 0);
    return { launch };
  }
  async function runLaunch(spec) {
    // Apply the link's settings first. Some tools apply a link by reloading the page; the saved
    // flags must survive that, so they are only dropped once this page has stayed put a moment.
    if (shareReady) { try { await shareReady; } catch { /* reported by share() */ } }
    let gone = false;
    const onHide = () => { gone = true; };
    addEventListener('pagehide', onHide);
    addEventListener('beforeunload', onHide);
    setTimeout(() => { removeEventListener('pagehide', onHide); removeEventListener('beforeunload', onHide); if (!gone) consumeLaunch(); }, 1500);
    await new Promise(r => setTimeout(r, 0));
    if (gone) return;
    if (spec.ready) { try { await spec.ready(); } catch (e) { console.error(e); } }
    if (val(spec.enabled) === false) return;
    let ctl = null;
    if (launch.present) ctl = await spec.open({ launched: true });
    const gesture = launch.autostart && val(spec.canAutostart) ? val(spec.gesture) || false : false;
    if (launch.autostart && val(spec.canAutostart)) {
      if (gesture) {
        const label = gesture === 'mic' ? '🎤 Click to start listening' : gesture === 'audio' ? '▶ Click to start (with sound)' : '▶ Click to start';
        const sub = 'Browsers need a click before a page may ' + (gesture === 'mic' ? 'use the microphone' : gesture === 'audio' ? 'play sound' : 'start this') + (ctl ? ' or go full screen.' : '.');
        await gateOn(ctl, label, () => { if (ctl) ctl.requestFullscreen(); spec.start({ at: launch.at, launched: true }); }, sub);
        return;
      }
      spec.start({ at: launch.at, launched: true });
    }
    // Real full screen needs a click: offer it without blocking anything.
    if (ctl && !ctl.fullscreen()) {
      // Highlight the bar's own full-screen button for a while rather than covering the view.
      const fsBtn = ctl.el.querySelector('.t-present-fs');
      if (fsBtn) {
        fsBtn.classList.add('t-present-fshint');
        fsBtn.addEventListener('click', () => { fsBtn.classList.remove('t-present-fshint'); if (spec.unlock) spec.unlock(); }, { once: true });
        setTimeout(() => fsBtn.classList.remove('t-present-fshint'), 12000);
      }
    }
  }
  /** A dimmed backdrop with a centred card holding the big "Click to start" button; a click
   *  anywhere on it counts (the view stays visible behind it). */
  function gateEl(label, sub) {
    return h('div', { class: 't-present-gate', role: 'presentation' },
      h('button', { class: 't-present-gate-card', type: 'button' }, h('span', { class: 't-present-gate-big' }, label), sub ? h('span', { class: 't-present-gate-sub' }, sub) : ''));
  }
  function gateOn(ctl, label, fn, sub) {
    if (ctl) return ctl.gate(label, fn, sub);
    return new Promise(resolve => {
      const g = gateEl(label, sub);
      g.classList.add('t-page-gate');
      g.onclick = () => { g.remove(); try { fn(); } catch (e) { console.error(e); } resolve(true); };
      document.body.append(g); g.querySelector('button').focus();
    });
  }
  /** Launch flags appended to a share link from the Share options. */
  const linkOpts = { present: false, autostart: false, mode: 'open' };
  function launchParams() {
    const spec = presentSpec;
    if (!spec) return '';
    const q = new URLSearchParams();
    if (linkOpts.present) q.set('present', '1');
    if (linkOpts.autostart && val(spec.canAutostart)) {
      q.set('autostart', '1');
      if (linkOpts.mode === 'fixed' && val(spec.fixedTime) && spec.fixedEnd) { const at = spec.fixedEnd(); if (isFinite(at)) q.set('until', String(Math.round(at))); }
    }
    return q.toString();
  }
  function shareOptions() {
    const spec = presentSpec;
    if (!spec) return null;
    const pres = h('input', { type: 'checkbox', checked: linkOpts.present });
    pres.onchange = () => { linkOpts.present = pres.checked; };
    const auto = h('input', { type: 'checkbox', checked: linkOpts.autostart });
    const modeOpen = h('input', { type: 'radio', name: 'gw-share-mode', value: 'open', checked: linkOpts.mode !== 'fixed' });
    const modeFixed = h('input', { type: 'radio', name: 'gw-share-mode', value: 'fixed', checked: linkOpts.mode === 'fixed' });
    const modes = h('span', { class: 't-share-modes' },
      h('label', { class: 't-check' }, modeOpen, 'start when opened'),
      h('label', { class: 't-check', title: 'Everyone who opens the link sees the same time left' }, modeFixed, 'count down to a fixed time'));
    const sync = () => {
      const can = !!val(spec.canAutostart);
      auto.disabled = !can; autoLab.hidden = !can;
      modes.hidden = !(can && auto.checked && val(spec.fixedTime));
    };
    auto.onchange = () => { linkOpts.autostart = auto.checked; sync(); };
    modeOpen.onchange = modeFixed.onchange = () => { linkOpts.mode = modeFixed.checked ? 'fixed' : 'open'; };
    const autoLab = h('label', { class: 't-check' }, auto, 'Start automatically');
    const box = h('details', { class: 't-share-opts' }, h('summary', { title: 'Link options' }, 'Link options'),
      h('div', { class: 't-share-opts-body' }, h('label', { class: 't-check' }, pres, 'Open in presentation mode'), autoLab, modes,
        h('p', { class: 't-hint' }, 'Browsers only allow real full screen, sound and the microphone after a click, so a link may show a “Click to start” button.')));
    box.addEventListener('toggle', sync); sync();
    return box;
  }

  // ------------------------------------------------------------------ presentation mode
  //
  // k.present({ title, render(body, ctl), onKey(e, ctl), onExit(), theme, id }) opens a focused,
  // full-screen view of a tool — for things you put on a screen in front of people (a timer, a
  // world clock, a big QR code, live captions). It is a separate layout, not the page scaled up:
  // `render` builds it into `body` and may return { update(), resize() } that the kit calls every
  // animation frame / on resize while the view is open.
  //
  // The overlay asks for real full screen (Fullscreen API). Where that is refused — inside some
  // embedded web views, or iframes without allowfullscreen — the same overlay simply covers the
  // window, so the layout is identical either way. While open it holds a screen wake lock, hides
  // the controls and the cursor after a few idle seconds, and handles keys: Esc (or F) closes,
  // T toggles light/dark; `onKey` sees every other key first (return true when handled).
  //
  // ctl: { el, body, close(), isOpen(), theme(), setTheme('dark'|'light'), fullscreen() (true
  // when the browser granted real full screen), update() }.
  // k.presentButton(onclick, label) makes the standard "⛶ Present" button.
  let presenting = null;
  let fsLeaving = null;
  function present(o = {}) {
    if (presenting) presenting.close();
    const themeKey = 'gw-present:theme' + (o.id ? ':' + o.id : '');
    const forced = embed ? document.documentElement.getAttribute('data-gw-theme') : null;   // ?embed=1&theme=
    let theme = forced || (() => { try { return localStorage.getItem(themeKey) || o.theme || 'dark'; } catch { return o.theme || 'dark'; } })();
    const body = h('div', { class: 't-present-body' });
    const themeBtn = h('button', { class: 't-present-btn', type: 'button', title: 'Light / dark (T)' });
    const fsBtn = h('button', { class: 't-present-btn t-present-fs', type: 'button', title: 'Full screen' }, '⛶');
    const closeBtn = h('button', { class: 't-present-btn', type: 'button', title: 'Close (Esc)' }, '✕ Close');
    const bar = h('div', { class: 't-present-bar' }, h('span', { class: 't-present-title' }, o.title || ''), h('span', { class: 't-present-spacer' }), themeBtn, fsBtn, closeBtn);
    const el = h('div', { class: 't-present', role: 'dialog', 'aria-modal': 'true', 'aria-label': o.title || 'Presentation', tabindex: '-1' }, bar, body);
    let open = true, lock = null, idleT = null, raf = 0, hooks = null, fsGranted = false;
    const prevOverflow = document.documentElement.style.overflow;
    const ctl = {
      el, body,
      isOpen: () => open,
      theme: () => theme,
      fullscreen: () => fsGranted,
      setTheme(t) { theme = t === 'light' ? 'light' : 'dark'; el.dataset.theme = theme; themeBtn.textContent = theme === 'dark' ? '☀ Light' : '☾ Dark'; try { localStorage.setItem(themeKey, theme); } catch { /* private mode */ } hooks && hooks.theme && hooks.theme(theme); },
      update() { hooks && hooks.update && hooks.update(); },
      close,
    };
    ctl.setTheme(theme);
    /** A big centred button over the view, for things that need a click or tap first (real full
     *  screen, sound, the microphone). Resolves when clicked; also runs `fn` inside the gesture. */
    ctl.gate = (label, fn, sub) => new Promise(resolve => {
      const g = gateEl(label, sub);
      g.onclick = e => { e.stopPropagation(); g.remove(); try { fn && fn(); } catch (err) { console.error(err); } resolve(true); };
      el.append(g); g.querySelector('button').focus({ preventScroll: true });
    });
    /** Ask for real full screen from inside a click (links can't do it without one). */
    ctl.requestFullscreen = () => requestFs();
    const wake = async on => {
      try {
        if (on && !lock && navigator.wakeLock && document.visibilityState === 'visible') { lock = await navigator.wakeLock.request('screen'); lock.addEventListener('release', () => { lock = null; }); }
        if (!on && lock) { const l = lock; lock = null; await l.release(); }
      } catch { lock = null; }
    };
    const onVis = () => { if (open && document.visibilityState === 'visible') wake(true); };
    const poke = () => { el.classList.remove('idle'); clearTimeout(idleT); idleT = setTimeout(() => el.classList.add('idle'), 2500); };
    function onKey(e) {
      if (!open) return;
      const tgt = e.target;
      const typing = tgt && tgt.matches && (tgt.matches('textarea, select, input:not([type=checkbox]):not([type=radio]):not([type=range])') || tgt.isContentEditable);
      poke();
      if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); close(); return; }
      if (typing) return;
      if (o.onKey && o.onKey(e, ctl)) { e.preventDefault(); e.stopImmediatePropagation(); return; }
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === 'f' || e.key === 'F') { e.preventDefault(); e.stopImmediatePropagation(); close(); return; }
      if (e.key === 't' || e.key === 'T') { e.preventDefault(); e.stopImmediatePropagation(); ctl.setTheme(theme === 'dark' ? 'light' : 'dark'); return; }
      // keep page shortcuts (e.g. a tab's own Space handler) from firing behind the overlay
      e.stopImmediatePropagation();
    }
    const onFs = () => {
      fsGranted = document.fullscreenElement === el;
      el.classList.toggle('is-fs', fsGranted);
      fsBtn.textContent = fsGranted ? '⤓ Window' : '⛶ Full screen';
    };
    const onResize = () => { hooks && hooks.resize && hooks.resize(); };
    function requestFs() {
      // A view closed a moment ago may still be leaving full screen; asking now would be undone by
      // that exit (and close this view), so wait for it.
      if (fsLeaving) { fsLeaving.then(() => open && requestFs()); return; }
      try {
        const p = el.requestFullscreen && el.requestFullscreen({ navigationUI: 'hide' });
        if (p && p.catch) p.catch(() => { fsGranted = false; onFs(); });
      } catch { fsGranted = false; }
    }
    fsBtn.onclick = () => { if (document.fullscreenElement === el) { try { document.exitFullscreen(); } catch { /* ignore */ } } else requestFs(); };
    themeBtn.onclick = () => ctl.setTheme(theme === 'dark' ? 'light' : 'dark');
    closeBtn.onclick = () => close();
    function close() {
      if (!open) return;
      open = false;
      cancelAnimationFrame(raf); clearTimeout(idleT);
      document.removeEventListener('keydown', onKey, true);
      document.removeEventListener('fullscreenchange', onFsChange);
      document.removeEventListener('visibilitychange', onVis);
      window.removeEventListener('resize', onResize);
      wake(false);
      if (document.fullscreenElement === el) {
        try { const p = document.exitFullscreen(); if (p && p.then) { fsLeaving = p.catch(() => {}).then(() => { fsLeaving = null; }); } } catch { /* ignore */ }
      }
      el.remove();
      document.documentElement.style.overflow = prevOverflow;
      if (presenting === ctl) presenting = null;
      try { o.onExit && o.onExit(ctl); } catch (e) { console.error(e); }
      if (o.returnFocus && o.returnFocus.focus) o.returnFocus.focus();
    }
    // Leaving browser full screen (Esc in real full screen is taken by the browser) closes the view.
    let wasFs = false;
    function onFsChange() { onFs(); if (wasFs && !fsGranted && open && o.closeOnExitFullscreen !== false) close(); wasFs = fsGranted; }
    document.addEventListener('keydown', onKey, true);
    document.addEventListener('fullscreenchange', onFsChange);
    document.addEventListener('visibilitychange', onVis);
    window.addEventListener('resize', onResize);
    el.addEventListener('mousemove', poke); el.addEventListener('pointerdown', poke); el.addEventListener('touchstart', poke, { passive: true });
    document.body.append(el);
    document.documentElement.style.overflow = 'hidden';
    presenting = ctl;
    onFs();
    try { hooks = (o.render && o.render(body, ctl)) || null; } catch (e) { console.error(e); body.append(h('p', {}, 'Could not show this view: ' + e.message)); }
    const frame = () => { if (!open) return; try { ctl.update(); } catch (e) { console.error(e); } raf = requestAnimationFrame(frame); };
    raf = requestAnimationFrame(frame);
    if (o.fullscreen !== false) requestFs();
    wake(true); poke();
    el.focus({ preventScroll: true });
    return ctl;
  }
  present.current = () => presenting;
  const presentButton = (onclick, label = 'Present') =>
    h('button', { class: 't-btn t-present-open', type: 'button', title: 'Present full screen (F)', onclick }, '⛶ ' + label);

  // ------------------------------------------------------------------ full screen (the tool's own UI)
  //
  // Not presentation mode: k.present() opens a separate big-type view for an audience; full screen
  // gives the tool's own UI (a diagram, a simulator, an editor) the whole screen, controls and all.
  //
  //   const fs = k.fullscreen(root, {
  //     visual: canvasWrap,          // the element that fills the free height (or () => el, per tab)
  //     fit: { frac: .68, min: 320 }, // optional: its normal height tracks the viewport too
  //     onResize: ({ on, width, height }) => redraw(),   // re-fit canvases (ResizeObserver)
  //     side: [inspector],           // optional: panels the "◫ Panels" button hides in full screen
  //     sideHidden: false,           // optional: start full screen with those panels hidden (or () => bool)
  //     minFull: 240,                // optional: least full-screen height for the visual (or a getter)
  //     above: [readout, legend],    // optional: moved just above the visual while in full screen
  //                                  //   (a readout or legend that sits below it normally), then back
  //     bar: toolbar,                // optional: where the button goes (default: the tool header)
  //   });
  //
  // A labelled "⛶ Full screen" button; F toggles it (not while typing; a presentable tool keeps F
  // for Present unless it passes key: true); Esc leaves. Uses the Fullscreen API on the target
  // (standard or webkit-prefixed), and where that is missing or refused (iPhone Safari, iframes)
  // the target becomes a fixed full-viewport layer, so both look the same. The page cannot scroll
  // behind it, its scroll position comes back afterwards, and toasts and dialogs open inside it.
  // The visual carries data-fs-visual="on" in full screen and "off" otherwise (style with
  // [data-fs-visual="on"] or .t-fs-visual, never the bare attribute).
  // fs: { button, enter(), exit(), toggle(), on, mode ('native' | 'overlay' | null), host(),
  //       refit() — re-fit and call onResize now, e.g. after a tab or a rebuild replaced the visual }.
  // `visual` and `side` may be functions; they are re-read on every refit (after clicks in the tool,
  // on resize, and on refit()), and ◫ Panels hides itself when there is nothing to hide.

  /** The Fullscreen API for an element, standard or webkit-prefixed; `supported` is false where
   *  element full screen is unavailable (iPhone Safari) or disabled (an iframe without allow). */
  function fsApi(el, doc) {
    const req = el && (el.requestFullscreen || el.webkitRequestFullscreen);
    const enabled = doc && (doc.fullscreenEnabled ?? doc.webkitFullscreenEnabled);
    return {
      supported: !!req && enabled !== false,
      request: () => { try { return Promise.resolve(req.call(el, { navigationUI: 'hide' })); } catch (e) { return Promise.reject(e); } },
      exit: () => { const x = doc.exitFullscreen || doc.webkitExitFullscreen; try { return Promise.resolve(x && x.call(doc)); } catch (e) { return Promise.reject(e); } },
      current: () => doc.fullscreenElement || doc.webkitFullscreenElement || null,
      events: ['fullscreenchange', 'webkitfullscreenchange'],
    };
  }
  let fsActive = null;   // the element in full screen now (toasts and dialogs go inside it)
  const fsHost = () => (fsActive && fsActive.isConnected !== false ? fsActive : document.body);
  /**
   * The full-screen state machine for one element (no UI): while on, it carries `<prefix>-fs`
   * (+ `<prefix>-fs-native` for real full screen) and <html> carries `<prefix>-noscroll`. Works on
   * the document and window it is given, so it can be tested with stand-ins.
   * CloudBuilderKit.screen.controller is this same controller.
   */
  function fsController({ root, prefix = 't', doc = document, win = window, onChange, carry = ['.t-toast'] }) {
    const api = fsApi(root, doc);
    let mode = null, saved = null, carried = [];
    const html = doc.documentElement;
    function apply(m) {
      mode = m;
      root.classList.add(prefix + '-fs');
      root.classList.toggle(prefix + '-fs-native', m === 'native');
      html.classList.add(prefix + '-noscroll');
      fsActive = root;
      onChange && onChange(true, m);
      carried = carry.map(s => doc.querySelector(s)).filter(Boolean);
      carried.forEach(el => root.append(el));
    }
    function cleanup() {
      if (!mode) return;
      mode = null;
      root.classList.remove(prefix + '-fs', prefix + '-fs-native');
      html.classList.remove(prefix + '-noscroll');
      if (fsActive === root) fsActive = null;
      carried.forEach(el => doc.body && doc.body.append(el));
      carried = [];
      onChange && onChange(false, null);
      restore(saved); saved = null;
    }
    // Leaving the browser's full screen can scroll the page again after we restore (the layout
    // changes as the viewport returns), so restore now, on the next frame and once more shortly after.
    function restore(s) {
      if (!s || !win || !win.scrollTo) return;
      const go = () => win.scrollTo(s.x, s.y);
      go();
      if (win.requestAnimationFrame) win.requestAnimationFrame(go);
      if (win.setTimeout) win.setTimeout(go, 120);
    }
    const sync = () => { if (mode === 'native' && api.current() !== root) cleanup(); };
    for (const ev of api.events) doc.addEventListener(ev, sync);
    async function enter() {
      if (mode) return mode;
      saved = { x: (win && win.scrollX) || 0, y: (win && win.scrollY) || 0 };
      if (api.supported) {
        try { await api.request(); apply('native'); return mode; } catch { /* refused: fall back */ }
      }
      apply('overlay');
      return mode;
    }
    async function exit() {
      if (!mode) return;
      const wasNative = mode === 'native' && api.current() === root, s = saved;
      cleanup();
      if (wasNative) { try { await api.exit(); } catch { /* already left */ } restore(s); }
    }
    return {
      enter, exit,
      toggle: () => (mode ? exit() : enter()),
      get on() { return !!mode; },
      get mode() { return mode; },
      /** Where floating UI (a drag ghost) must be appended to be visible. */
      host: () => (mode ? root : doc.body),
    };
  }

  /** Normal-mode height that tracks the viewport: frac × innerHeight, clamped to [min, max]. */
  function fitHeight(viewportH, { frac = 0.68, min = 320, max = 1000 } = {}) {
    const vh = Number(viewportH) > 0 ? Number(viewportH) : 900;
    // never taller than the window itself (so never taller than in full screen)
    return Math.round(Math.min(vh, Math.max(min, Math.min(max, vh * frac))));
  }
  /** Full-screen height for the visual: what is left of the full-screen element below its top. */
  function fillHeight(rootH, offsetTop, padBottom = 0, min = 240) {
    return Math.round(Math.max(min, Number(rootH) - Math.max(0, Number(offsetTop) || 0) - (Number(padBottom) || 0)));
  }
  const isTyping = t => !!(t && t.matches && (t.matches('textarea, select, input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=button]), [contenteditable], [contenteditable] *') || t.isContentEditable));

  let fKeyOwner = null;  // 'present' | 'fullscreen': a tool uses F for one or the other
  function fullscreen(target, o = {}) {
    const visualOf = () => (typeof o.visual === 'function' ? o.visual() : o.visual) || null;
    const label = o.label || 'Full screen';
    const btn = h('button', { type: 'button', class: 't-btn t-fs-btn', 'aria-pressed': 'false', title: '', onclick: () => ctl.toggle() }, '⛶ ' + label);
    const sideEls = () => [].concat(typeof o.side === 'function' ? o.side() : o.side || []).filter(Boolean);
    const sideBtn = sideEls().length || o.side ? h('button', { type: 'button', class: 't-btn t-fs-sidebtn on', 'aria-pressed': 'true', title: 'Show or hide the side panels',
      onclick: () => { const hide = !target.classList.contains('t-fs-hide-side'); target.classList.toggle('t-fs-hide-side', hide); sideBtn.classList.toggle('on', !hide); sideBtn.setAttribute('aria-pressed', String(!hide)); refit(); } }, '◫ Panels') : null;
    for (const el of sideEls()) el.classList.add('t-fs-side');
    // The button lives in the given bar, or the tool header; while on it moves into a bar inside
    // the full-screen element (the header is not visible then) and comes back afterwards.
    const slot = o.bar || document.querySelector('[data-tool-actions]');
    const home = h('span', { class: 't-fs-home' }, sideBtn || '', btn);
    if (slot) { if (o.bar) slot.append(home); else slot.prepend(home); } else target.prepend(home);
    const inside = !!(o.bar && target.contains(o.bar)) || !slot;
    const floatBar = h('div', { class: 't-fs-bar' });
    let fitted = null;
    const ro = typeof ResizeObserver === 'function' ? new ResizeObserver(() => report()) : null;
    let watched = null;
    function refit() {
      const sides = sideEls();
      for (const el of sides) el.classList.add('t-fs-side');   // panels may appear later (tabs)
      if (sideBtn) sideBtn.hidden = !sides.length;             // nothing to hide on this tab
      const v = visualOf();
      if (ro && v !== watched) { if (watched) ro.unobserve(watched); if (v) ro.observe(v); watched = v; }
      if (fitted && fitted !== v) { release(fitted); fitted = null; }
      // `above` follows the visual when a tab switch or rebuild replaces it
      if (ctl.on && o.above && v !== movedFor) { moveAbove(false); if (v) moveAbove(true); }
      if (!v) return;
      v.setAttribute('data-fs-visual', ctl.on ? 'on' : 'off');
      fitted = v;
      if (ctl.on) {
        // remember the tool's own height on the way in, so leaving gives it back
        if (!v._tfsIn) { v._tfsIn = true; v._tfsH = v.style.height; }
        v.classList.add('t-fs-visual');
        const tr = target.getBoundingClientRect(), vr = v.getBoundingClientRect();
        const pad = parseFloat(getComputedStyle(target).paddingBottom) || 0;
        v.style.height = fillHeight(target.clientHeight, vr.top - tr.top + target.scrollTop, pad, val(o.minFull) || 240) + 'px';
      } else {
        if (v._tfsIn) release(v);
        if (o.fit) v.style.height = fitHeight(innerHeight, o.fit === true ? {} : o.fit) + 'px';
      }
    }
    function release(v) {
      v.classList.remove('t-fs-visual');
      if (v._tfsIn) { v.style.height = v._tfsH || ''; v._tfsIn = false; }
      if (v !== visualOf()) v.removeAttribute('data-fs-visual');
    }
    // `above`: readouts/legends shown just above the visual in full screen; a marker keeps their place
    let moved = [], movedFor = null;
    function moveAbove(on) {
      if (on) {
        const v = visualOf();
        movedFor = v;
        const els = [].concat(typeof o.above === 'function' ? o.above() : o.above || []).filter(el => el && el !== v && !(v && el.contains(v)));
        if (!v || !v.parentNode) return;
        for (const el of els) { const mark = document.createComment('t-fs-above'); el.replaceWith(mark); v.before(el); el.classList.add('t-fs-above'); moved.push([el, mark]); }
      } else {
        for (const [el, mark] of moved) { el.classList.remove('t-fs-above'); if (mark.parentNode) mark.replaceWith(el); }
        moved = []; movedFor = null;
      }
    }
    let last = '';
    const report = () => {
      const v = visualOf();
      if (!v || !o.onResize) return;
      const r = { on: ctl.on, width: v.clientWidth, height: v.clientHeight };
      const key = r.on + ':' + r.width + 'x' + r.height;
      if (key === last) return;
      last = key;
      try { o.onResize(r); } catch (e) { console.error(e); }
    };
    const ctl = fsController({
      root: target, prefix: 't', doc: document, win: window,
      onChange: (on, mode) => {
        btn.replaceChildren(on ? '✕ Exit full screen' : '⛶ ' + label);
        btn.setAttribute('aria-pressed', String(on));
        btn.title = (on ? 'Leave full screen' : 'Use the whole screen') + (fKeyOwner === 'fullscreen' ? ' (F; Esc to leave)' : ' (Esc to leave)');
        if (on && !inside) { floatBar.replaceChildren(home); target.prepend(floatBar); }
        moveAbove(on);
        if (!on && !inside) { floatBar.remove(); if (o.bar) slot.append(home); else slot.prepend(home); }
        // side panels: shown again on leaving; `sideHidden` starts full screen with them hidden
        const hide = on && !!val(o.sideHidden) && !!sideBtn && sideEls().length > 0;
        target.classList.toggle('t-fs-hide-side', hide);
        if (sideBtn) { sideBtn.classList.toggle('on', !hide); sideBtn.setAttribute('aria-pressed', String(!hide)); }
        if (on) toast(fKeyOwner === 'fullscreen' ? 'Full screen · F or Esc to leave' : 'Full screen · Esc to leave');
        try { o.onChange && o.onChange(on, mode); } catch (e) { console.error(e); }
        refit();
        requestAnimationFrame(() => { refit(); report(); dispatchEvent(new Event('resize')); });
      },
    });
    const wantKey = o.key === true || (o.key !== false && fKeyOwner !== 'present');
    if (wantKey) fKeyOwner = 'fullscreen';
    btn.title = 'Use the whole screen' + (wantKey ? ' (F; Esc to leave)' : ' (Esc to leave)');
    document.addEventListener('keydown', e => {
      if (presenting || e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey || !target.isConnected) return;
      const t = e.target;
      if (e.key === 'Escape') { if (ctl.on && ctl.mode === 'overlay' && !(t && t.closest && t.closest('dialog[open]'))) { e.preventDefault(); ctl.exit(); } return; }
      if (!wantKey || fKeyOwner !== 'fullscreen' || (e.key !== 'f' && e.key !== 'F') || e.shiftKey || isTyping(t)) return;
      if (t && t !== document.body && t !== document.documentElement && !target.contains(t) && !(slot && slot.contains(t))) return;
      e.preventDefault(); ctl.toggle();
    });
    addEventListener('resize', () => { refit(); });
    // the visual can change with the tab; check again after clicks in the tool
    target.addEventListener('click', () => setTimeout(refit, 0));
    if (typeof ResizeObserver !== 'function') addEventListener('resize', report);
    queueMicrotask(refit);
    return {
      button: btn, sideButton: sideBtn,
      enter: ctl.enter, exit: ctl.exit, toggle: ctl.toggle, host: ctl.host,
      get on() { return ctl.on; }, get mode() { return ctl.mode; },
      /** Re-fit and call onResize now, even at the same size (after a tool rebuilds its visual). */
      fit: () => { refit(); last = ''; report(); },
      refit: () => { refit(); last = ''; report(); },
    };
  }

  // ------------------------------------------------------------------ ?bare=1 viewer mode
  //
  // A tool URL with ?bare=1 shows only the tool: no site header, footer, breadcrumbs, title or help;
  // the header buttons (Share link, Present, Full screen) sit in a compact bar and the tool fills the
  // window. It is for the gitwebsite app's viewer windows and for embedding. The page template turns
  // it on before first paint (html.gw-bare) and remembers it for this tab, so a tool that reloads
  // itself stays bare; the kit keeps `bare=1` whenever a tool rewrites its own address
  // (history.replaceState / pushState on the same page), never puts it into a link the user copies,
  // and opens links that leave the tool in a new window, on the normal site.
  //
  // ?embed=1 (with bare=1: /tools/<slug>/?bare=1&embed=1&<query>#<tab>, in iframes on other pages,
  // several per page) also shares no state with the reader's own copy of the tool: storage is
  // in-memory for the page load (see the template and k.store), so it shows exactly the link's
  // query or the tool's defaults; ?theme=light|dark forces the colour scheme; the Works-with panel
  // and the "Restore my settings" note are hidden. `embed=1` is kept and stripped like `bare=1`.
  const BARE_RE = /([?&])(?:bare|embed)=(?:1|true)(?=&|#|$)&?/g;
  /** Remove bare=1 and embed=1 from a URL (string), leaving the rest untouched. */
  const unbare = url => typeof url !== 'string' ? url
    : url.replace(BARE_RE, (m, sep) => sep).replace(BARE_RE, (m, sep) => sep).replace(/[?&](?=#|$)/, '');
  /** `url` (relative or absolute) with bare=1 (and embed=1, when embedded) added when it is this
   *  page (same origin and path). */
  function keepBare(url, here = location.href, flags = embed ? ['bare', 'embed'] : ['bare']) {
    if (url === undefined || url === null) return url;
    let u;
    try { u = new URL(String(url), here); } catch { return url; }
    const h0 = new URL(here);
    if (u.origin !== h0.origin || u.pathname !== h0.pathname) return url;
    const add = flags.filter(f => !u.searchParams.has(f));
    // an embed's ?theme= stays too
    const theme = flags.includes('embed') && !u.searchParams.has('theme') ? h0.searchParams.get('theme') : null;
    if (!add.length && !theme) return url;
    for (const f of add) u.searchParams.set(f, '1');
    if (theme) u.searchParams.set('theme', theme);
    return u.pathname + u.search + u.hash;
  }
  const bare = (() => {
    try { return !!(document.documentElement && document.documentElement.classList.contains('gw-bare')); } catch { return false; }
  })();
  if (bare || embed) {
    const flags = [bare && 'bare', embed && 'embed'].filter(Boolean);
    for (const m of ['replaceState', 'pushState']) {
      const orig = history[m];
      if (typeof orig !== 'function') continue;
      history[m] = function (st, title, url) { return orig.call(this, st, title, url === undefined ? url : keepBare(url, location.href, flags)); };
    }
    // Links that leave this tool open on the normal site, in a new window (the viewer keeps the tool).
    document.addEventListener('click', e => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const a = e.target && e.target.closest && e.target.closest('a[href]');
      if (!a || a.hasAttribute('download') || (a.target && a.target !== '_self')) return;
      let u;
      try { u = new URL(a.href, location.href); } catch { return; }
      if (!/^https?:$/.test(u.protocol) || (u.origin === location.origin && u.pathname === location.pathname)) return;
      e.preventDefault();
      window.open(unbare(u.href), '_blank', 'noopener');
    });
  }

  /** Embedded (?embed=1), say in the header bar that the reader's own saved data is not shown here
   *  and nothing is saved — for tools that keep the reader's data (logs, inventories), which would
   *  otherwise open empty. Does nothing on the normal page. */
  function embedNote(what = 'your saved data') {
    const slot = embed && document.querySelector('[data-tool-actions]');
    if (!slot) return null;
    const note = h('p', { class: 't-hint t-embed-note' }, `Embedded view: ${what} is not shown here, and nothing you change is saved. `,
      h('a', { href: location.pathname, target: '_blank', rel: 'noopener' }, 'Open the tool'), ' to use your own.');
    if (!slot.querySelector('.t-embed-note')) slot.prepend(note);
    return note;
  }

  // ------------------------------------------------------------------ the gitwebsite app's companion
  //
  // The gitwebsite desktop app (and `gw serve`) runs a small local gateway, the *companion*, on
  // http://127.0.0.1:7317 (fallbacks 7318–7320). It replaces the per-tool relay scripts: HTTP
  // relays to fixed upstreams, TCP over WebSocket, the Docker socket, Kubernetes, a git CORS proxy.
  // Protocol v1 (gitwebsite docs/companion.adoc). A tool asks for it once and keeps its own relay /
  // direct paths as fallbacks:
  //
  //   const c = k.companion({ scopes: ['relay.http'], uses: ['Public ADS-B feeds through the app'] });
  //   if (await c.ready() && c.has('relay.http')) r = await c.fetch('/v1/relay/http/awc/api/data/metar?ids=KSFO');
  //   const ws = c.ws('/v1/relay/tcp?target=127.0.0.1:5432');      // a WebSocket, token in the subprotocol
  //
  // Probing is lazy: on the public site the first c.ready() probes (Chrome may ask the visitor about
  // local-network access, so never on page load), unless this tool has paired before; on a local
  // origin (the app's preview, 127.0.0.1) it probes at once. When the app is absent nothing renders
  // and nothing changes. Pages from the app's own preview are paired without asking; elsewhere
  // c.pair() (or the button from c.offer()) shows the 6-digit code to approve in the app. The token
  // is kept per origin and tool in localStorage under gw-companion:* — outside every tool's k.store,
  // so it never enters share links — and is sent only in headers (never in a URL).
  // Test hooks: ?companion=<port> or localStorage['gw-companion:port'] (a port, or 'off').
  const COMPANION_PORTS = [7317, 7318, 7319, 7320];
  const COMPANION_SCOPES = ['relay.http', 'relay.tcp', 'relay.docker', 'relay.kube', 'relay.git', 'view', 'relay.lan', 'relay.ws', 'relay.s3'];
  class CompanionError extends Error {
    /** code: 'absent' | 'unpaired' | 'lost' | 'refused' | 'denied' | 'cancelled' | 'expired' */
    constructor(code, message, extra) { super(message || code); this.name = 'CompanionError'; this.code = code; Object.assign(this, extra || {}); }
  }
  const isLocalPage = () => { try { return /^(127(?:\.\d+){3}|localhost|\[::1\])$/i.test(location.hostname); } catch { return false; } };
  const lsGet = n => { try { return localStorage.getItem(n); } catch { return null; } };
  const lsSet = (n, v) => { try { if (v === null) localStorage.removeItem(n); else localStorage.setItem(n, v); } catch {} };
  /** Ports to probe: the test hook, or 7317–7320. [] when turned off. */
  function companionPorts() {
    let hook = null;
    try { hook = new URLSearchParams(location.search).get('companion'); } catch {}
    if (hook === null || hook === '') hook = lsGet('gw-companion:port');
    if (hook === 'off' || hook === '0' || hook === 'false') return [];
    if (hook && /^\d{2,5}$/.test(hook) && +hook < 65536) return [+hook];
    return COMPANION_PORTS;
  }
  async function timedFetch(url, init = {}, ms = 800) {
    const ctl = typeof AbortController === 'function' ? new AbortController() : null;
    const t = ctl && setTimeout(() => ctl.abort(), ms);
    try { return await fetch(url, Object.assign({ credentials: 'omit', cache: 'no-store' }, init, ctl ? { signal: ctl.signal } : {})); }
    finally { clearTimeout(t); }
  }
  let companionProbe = null;   // one probe per page: Promise<{port, base, hello} | null>
  /** Find the companion: GET /v1/hello on each port (in parallel, short timeout). Cached per page. */
  function probeCompanion(force = false) {
    if (companionProbe && !force) return companionProbe;
    const ports = companionPorts();
    companionProbe = (async () => {
      if (!ports.length || typeof fetch !== 'function') return null;
      const found = await Promise.all(ports.map(async port => {
        const base = 'http://127.0.0.1:' + port;
        try {
          const r = await timedFetch(base + '/v1/hello', {}, 800);
          if (!r.ok) return null;
          const j = await r.json();
          return j && j.name === 'gitwebsite-companion' && /^1(\.\d+)*$/.test(String(j.version)) ? { port, base, hello: j } : null;
        } catch { return null; }
      }));
      return found.find(Boolean) || null;
    })();
    return companionProbe;
  }
  const companions = {};
  /**
   * The companion for this tool: k.companion({ tool, scopes, uses }) → handle (never null). The
   * handle: ready() → Promise<bool connected>, present, connected, scopes, base, has(scope),
   * url(path), fetch(path, init), ws(path, {binaryType}), connect(path) → Promise<WebSocket>,
   * pair({ quiet }), offer(label) → a "Use the gitwebsite app" button (hidden when absent or
   * connected), status() → GET /v1/status, on(fn) change listener, disconnect(), forget(),
   * setUses(list). Errors are k.CompanionError with a code.
   */
  function companion(opts = {}) {
    const slot = typeof document !== 'undefined' && document.querySelector && document.querySelector('[data-tool-actions]');
    const rootEl = typeof document !== 'undefined' && document.querySelector && document.querySelector('#tool-root[data-tool]');
    const tool = String(opts.tool || (rootEl && rootEl.dataset && rootEl.dataset.tool) || 'tool').replace(/[^\w-]/g, '').slice(0, 64) || 'tool';
    if (companions[tool]) { const c0 = companions[tool]; if (opts.uses) c0.setUses(opts.uses); return c0; }
    const want = (opts.scopes || COMPANION_SCOPES.slice(0, 5)).filter(s => COMPANION_SCOPES.includes(s));
    const KEY = 'gw-companion:token:' + tool, OFF = 'gw-companion:off:' + tool;
    let uses = (opts.uses || []).slice();
    const listeners = [];
    const saved = () => { try { const j = JSON.parse(lsGet(KEY) || 'null'); return j && typeof j.token === 'string' ? j : null; } catch { return null; } };
    let tok = saved();
    let found = null, statusP = null, readyP = null;
    const c = {
      tool, present: false, connected: false, probed: false, scopes: [], base: '', hello: null, app: false,
      get uses() { return uses.slice(); },
      setUses(list) { uses = (list || []).slice(); },
      has(scope) { return c.connected && c.scopes.includes(scope) && (!c.hello || !c.hello.capabilities || c.hello.capabilities.includes(scope) || scope === 'view'); },
      on(fn) { listeners.push(fn); return () => { const i = listeners.indexOf(fn); if (i >= 0) listeners.splice(i, 1); }; },
      /** The companion URL for /v1/… (an absolute URL already on the companion is returned as is). */
      url(path) {
        path = String(path);
        if (/^https?:\/\//i.test(path)) {
          if (c.base && path.startsWith(c.base + '/')) return path;
          throw new CompanionError('refused', 'Not a companion URL: ' + path.split('?')[0]);
        }
        return c.base + (path.startsWith('/') ? '' : '/') + path;
      },
      wsUrl(path) { return c.url(path).replace(/^http/, 'ws'); },
    };
    const emit = () => { renderChip(); for (const f of listeners.slice()) { try { f(c); } catch (e) { console.error(e); } } };
    const setState = (present, connected, scopes) => {
      const changed = present !== c.present || connected !== c.connected || String(scopes) !== String(c.scopes);
      c.present = present; c.connected = connected; c.scopes = connected ? scopes.slice() : [];
      if (changed) emit();
    };
    const keep = t => { tok = t; lsSet(KEY, t ? JSON.stringify(t) : null); };
    const off = () => { try { return sessionStorage.getItem(OFF) === '1'; } catch { return false; } };

    async function check() {
      found = await probeCompanion();
      if (!c.probed) { c.probed = true; if (!found) emit(); }   // offers waiting on the first probe update
      if (!found) { setState(false, false, []); return false; }
      c.base = found.base; c.hello = found.hello; c.app = !!found.hello.app;
      if (off()) { setState(true, false, []); return false; }
      if (tok) {
        // Is the stored token still good (not revoked, same scopes)?
        try {
          const r = await timedFetch(c.base + '/v1/hello', { headers: { Authorization: 'Bearer ' + tok.token } }, 1500);
          const j = r.ok ? await r.json() : null;
          if (j && j.paired) {
            const scopes = j.scopes || tok.scopes || [];
            if (want.every(s => scopes.includes(s))) { setState(true, true, scopes); return true; }
          } else if (j) keep(null);
        } catch { setState(false, false, []); return false; }
      }
      if (c.app) { try { return await c.pair({ quiet: true }); } catch { /* fall through */ } }
      setState(true, false, []);
      return false;
    }
    /** Probe (once) and connect if a token is stored or the page is the app's own preview. */
    c.ready = (force = false) => {
      if (!readyP || force) { if (force) probeCompanion(true); readyP = check(); }
      return readyP.then(() => c.connected, () => c.connected);   // the state now (pairing may have happened since)
    };

    let pairing = null;
    /** Pair this tool: 200 → token at once (the app's own preview); 202 → show the code and long-poll. */
    c.pair = ({ quiet = false } = {}) => {
      if (pairing) return pairing;
      pairing = (async () => {
        if (!found) found = await probeCompanion();
        c.probed = true;
        if (!found) { setState(false, false, []); throw new CompanionError('absent', 'The gitwebsite app did not answer — is it running? (Chrome may also have blocked this page from reaching your computer: allow "local network access" for this site.)'); }
        c.base = found.base; c.hello = found.hello;
        if (off() && tok) { try { sessionStorage.removeItem(OFF); } catch {} if (await c.ready(true)) return true; }
        try { sessionStorage.removeItem(OFF); sessionStorage.removeItem('gw-companion:declined:' + tool); } catch {}
        let r;
        try {
          r = await fetch(c.base + '/v1/pair', { method: 'POST', credentials: 'omit', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ tool, scopes: want }) });
        } catch { setState(false, false, []); throw new CompanionError('lost', 'The gitwebsite app stopped answering'); }
        let j = await r.json().catch(() => ({}));
        if (r.status === 200 && j.token) { keep({ token: j.token, scopes: j.scopes || want }); setState(true, true, j.scopes || want); return true; }
        if (r.status !== 202 || !j.id) throw new CompanionError('refused', j.error || 'Pairing refused (HTTP ' + r.status + ')');
        if (quiet) return false;
        const ui = pairDialog(j.code, tool, want);
        const deadline = Date.now() + (j.expires_in || 300) * 1000;
        try {
          while (!ui.cancelled) {
            if (Date.now() > deadline) throw new CompanionError('expired', 'The pairing request expired');
            let p;
            try { p = await Promise.race([fetch(c.base + (j.poll || '/v1/pair/' + j.id), { credentials: 'omit', cache: 'no-store' }), ui.cancel]); }
            catch { throw new CompanionError('lost', 'The gitwebsite app stopped answering'); }
            if (ui.cancelled || !p) break;
            const pj = await p.json().catch(() => ({}));
            if (pj.status === 'denied' || pj.denied) throw new CompanionError('denied', 'Pairing was denied in the gitwebsite app');
            if (pj.status === 'expired' || pj.expired) throw new CompanionError('expired', 'The pairing request expired');
            if (p.status === 200 && pj.token) { keep({ token: pj.token, scopes: pj.scopes || want }); setState(true, true, pj.scopes || want); toast('Connected to the gitwebsite app'); return true; }
            if (p.status === 403) throw new CompanionError('denied', 'Pairing was denied in the gitwebsite app');
            if (p.status === 404) throw new CompanionError('expired', 'The pairing request expired');
            if (p.status !== 202) throw new CompanionError('refused', pj.error || 'Pairing failed (HTTP ' + p.status + ')');
          }
          throw new CompanionError('cancelled', 'Pairing cancelled');
        } finally { ui.close(); }
      })().finally(() => { pairing = null; });
      return pairing;
    };

    /** For the moment a tool NEEDS the app (the user chose a live source, pressed Connect): probe, and
     *  if the app is running but this page is not paired yet, start pairing right away (the code dialog)
     *  instead of silently falling back. Asked once per page load: a cancel or a deny is remembered for
     *  the session (so polling doesn't nag), and "Disconnect" in the chip panel is respected. */
    let declined = false;
    const DECLINED = 'gw-companion:declined:' + tool;
    c.ensure = async () => {
      if (await c.ready()) return true;
      if (!c.present || off() || declined) return false;
      try { if (sessionStorage.getItem(DECLINED) === '1') return false; } catch {}
      try { return await c.pair(); }
      catch (e) {
        if (e && (e.code === 'cancelled' || e.code === 'denied')) { declined = true; try { sessionStorage.setItem(DECLINED, '1'); } catch {} }
        return false;
      }
    };
    const lost = () => { setState(false, false, []); readyP = null; companionProbe = null; };
    /** fetch() through the companion: path is /v1/…; the token goes in Authorization: Bearer, or in
     *  X-Companion-Token when the caller sends its own Authorization (it then reaches the upstream). */
    c.fetch = async (path, init = {}) => {
      if (!c.connected || !tok) throw new CompanionError(c.present ? 'unpaired' : 'absent', c.present ? 'Not paired with the gitwebsite app' : 'The gitwebsite app is not running');
      const hd = new Headers(init.headers || {});
      if (hd.has('Authorization')) hd.set('X-Companion-Token', tok.token); else hd.set('Authorization', 'Bearer ' + tok.token);
      let r;
      try { r = await fetch(c.url(path), Object.assign({ credentials: 'omit', cache: 'no-store' }, init, { headers: hd })); }
      catch (e) {
        if (e && e.name === 'AbortError') throw e;
        lost(); throw new CompanionError('lost', 'Lost the gitwebsite app (it stopped answering)');
      }
      // A relayed 401 (marked X-Relay-Upstream) is the device asking for its own auth, not a revoked token.
      if (r.status === 401 && !r.headers.get('X-Relay-Upstream')) { keep(null); setState(true, false, []); throw new CompanionError('unpaired', 'The gitwebsite app no longer knows this page (revoked?): connect again'); }
      return r;
    };
    /** The header that carries the token, for a library that makes its own requests (isomorphic-git's
     *  `headers`): X-Companion-Token, or Authorization: Bearer when bearer is true. Never put it in a URL. */
    c.authHeaders = ({ bearer = false } = {}) => {
      if (!c.connected || !tok) throw new CompanionError(c.present ? 'unpaired' : 'absent', 'Not connected to the gitwebsite app');
      return bearer ? { Authorization: 'Bearer ' + tok.token } : { 'X-Companion-Token': tok.token };
    };
    /** A WebSocket to path (e.g. /v1/relay/tcp?target=…), the token in the subprotocol list. */
    c.ws = (path, { binaryType = 'arraybuffer' } = {}) => {
      if (!c.connected || !tok) throw new CompanionError(c.present ? 'unpaired' : 'absent', 'Not connected to the gitwebsite app');
      const ws = new WebSocket(c.wsUrl(path), ['gw-companion.v1', 'gw-companion.codes', 'bearer.' + tok.token]);
      ws.binaryType = binaryType;
      return ws;
    };
    /** Open a WebSocket and resolve once it is open; a failure is diagnosed: 'lost' (app gone),
     *  'unpaired' (token revoked) or 'refused' (e.g. target not on the TCP allow-list). */
    c.connect = (path, o = {}) => new Promise((resolve, reject) => {
      let ws;
      try { ws = c.ws(path, o); } catch (e) { reject(e); return; }
      const fail = async () => {
        ws.onopen = ws.onerror = ws.onclose = null;
        let why = 'refused', msg = 'The gitwebsite app refused the connection (is the target on its TCP allow-list?)';
        try {
          const r = await timedFetch(c.base + '/v1/hello', { headers: { Authorization: 'Bearer ' + tok.token } }, 1500);
          const j = await r.json();
          if (!j.paired) { keep(null); setState(true, false, []); why = 'unpaired'; msg = 'The gitwebsite app no longer knows this page: connect again'; }
        } catch { lost(); why = 'lost'; msg = 'Lost the gitwebsite app (it stopped answering)'; }
        reject(new CompanionError(why, msg));
      };
      ws.onopen = () => {
        // Newer apps accept a refused socket and close it at once with a code; the codes subprotocol
        // is selected only then (never on success).
        if (ws.protocol === 'gw-companion.codes') {
          ws.onerror = null;
          ws.onclose = e => {
            ws.onopen = ws.onclose = null;
            const reason = e.reason || '';
            if (e.code === 4401) { keep(null); setState(true, false, []); reject(new CompanionError('unpaired', reason || 'The gitwebsite app no longer knows this page: connect again')); }
            else if (e.code === 4502) reject(new CompanionError('refused', reason || 'The gitwebsite app could not reach the target'));
            else reject(new CompanionError('refused', reason || 'The gitwebsite app refused the connection (is the target on its TCP allow-list?)'));
          };
          return;
        }
        ws.onopen = ws.onerror = ws.onclose = null; resolve(ws);
      };
      ws.onerror = ws.onclose = fail;
    });
    c.status = (force = false) => {
      if (!statusP || force) statusP = c.fetch('/v1/status').then(r => r.ok ? r.json() : null).catch(() => null);
      return statusP;
    };
    /** Stop using the companion on this page for this browser tab (the token is kept). */
    c.disconnect = () => { try { sessionStorage.setItem(OFF, '1'); } catch {} setState(c.present, false, []); };
    /** Forget the token (revoke it in the app too: Companion page or `gw companion revoke`). */
    c.forget = () => { if (c.connected && tok) c.fetch('/v1/token', { method: 'DELETE' }).catch(() => {}); keep(null); setState(c.present, false, []); };
    /** A "Use the gitwebsite app" button: hidden unless the app is running and this tool isn't connected
     *  (with { unprobed: true } also shown before the first probe, as the user's way to start one). */
    c.offer = (label = '⚡ Use the gitwebsite app', { unprobed = false } = {}) => {
      const btn = h('button', { type: 'button', class: 't-btn small t-companion-offer', hidden: true,
        title: 'The gitwebsite app is running on this computer: let this tool use its relays (you approve it in the app)',
        onclick: async () => {
          try { await c.pair(); }
          catch (e) { if (e.code !== 'cancelled') toast(e.message, 'err'); }
          upd();
        } }, label);
      const upd = () => { btn.hidden = !((c.present || (unprobed && !c.probed && companionPorts().length > 0)) && !c.connected); };
      c.on(upd); upd();
      return btn;
    };

    let chip = null;
    function renderChip() {
      if (!slot) return;
      if (!c.connected) { if (chip) chip.hidden = true; return; }
      if (!chip) {
        chip = h('button', { type: 'button', class: 't-btn t-companion-chip', title: 'This tool is using the gitwebsite app on this computer — details',
          onclick: () => companionPanel(c) }, '⚡ Companion');
        slot.append(chip);
      }
      chip.hidden = false;
    }

    companions[tool] = c;
    // Probe at once only where it cannot prompt the visitor: a local page, or a tool paired before.
    c.eager = !!(companionPorts().length && (isLocalPage() || tok));
    if (c.eager) queueMicrotask(() => c.ready());
    return c;
  }
  /** The in-page pairing dialog: shows the code; cancel resolves ui.cancel. */
  function pairDialog(code, tool, scopes) {
    let cancel;
    const ui = { cancelled: false, cancel: new Promise(r => (cancel = r)) };
    const dlg = h('dialog', { class: 't-dialog t-companion-pair' },
      h('form', { method: 'dialog', class: 't-dialog-form' },
        h('p', {}, h('strong', {}, 'Approve in the gitwebsite app')),
        h('p', {}, 'The app on this computer is asking whether this page may use its relays (', scopes.join(', '), ') for ', h('code', {}, tool), '. Check that it shows this code:'),
        h('p', { class: 't-companion-code', 'aria-label': 'Pairing code' }, String(code).replace(/^(\d{3})(\d{3})$/, '$1 $2')),
        h('p', { class: 't-hint' }, 'Or in a terminal: ', h('code', {}, 'gw companion approve ' + code)),
        h('div', { class: 't-row t-dialog-actions' }, h('button', { class: 't-btn', type: 'button', onclick: () => finish() }, 'Cancel'))));
    const finish = () => { if (ui.cancelled) return; ui.cancelled = true; cancel(null); ui.close(); };
    dlg.addEventListener('cancel', e => { e.preventDefault(); finish(); });
    ui.close = () => { try { dlg.close(); } catch {} dlg.remove(); };
    fsHost().append(dlg);
    try { dlg.showModal(); } catch { dlg.setAttribute('open', ''); }
    return ui;
  }
  /** The ⚡ Companion chip's panel: what the tool uses, where, and disconnect / forget. */
  function companionPanel(c) {
    const close = () => { try { dlg.close(); } catch {} dlg.remove(); };
    const statusEl = h('p', { class: 't-hint' }, 'Gateway ' + c.base + (c.app ? ' (this is the app’s own preview)' : ''));
    const dlg = h('dialog', { class: 't-dialog t-companion-panel' },
      h('form', { method: 'dialog', class: 't-dialog-form' },
        h('p', {}, h('strong', {}, '⚡ Using the gitwebsite app')),
        h('p', {}, 'This tool reaches what a web page cannot through the app’s companion on this computer, instead of a relay script:'),
        c.uses.length ? h('ul', { class: 't-companion-uses' }, c.uses.map(u => h('li', {}, u))) : '',
        h('p', { class: 't-hint' }, 'Permissions: ', c.scopes.join(', ') || '—'),
        statusEl,
        h('div', { class: 't-row t-dialog-actions' },
          h('button', { class: 't-btn', type: 'button', title: 'Stop using the app in this tab (fall back to the other ways); the pairing is kept',
            onclick: () => { c.disconnect(); close(); toast('Disconnected from the gitwebsite app'); } }, 'Disconnect'),
          h('button', { class: 't-btn danger', type: 'button', title: 'Delete this page’s token (also revoke it in the app’s Companion page)',
            onclick: () => { c.forget(); close(); toast('Forgot the pairing — revoke it in the app too'); } }, 'Forget'),
          h('button', { class: 't-btn primary', type: 'button', onclick: close }, 'Close'))));
    dlg.addEventListener('cancel', e => { e.preventDefault(); close(); });
    fsHost().append(dlg);
    try { dlg.showModal(); } catch { dlg.setAttribute('open', ''); }
    return dlg;
  }
  companion.probe = probeCompanion;
  companion.ports = companionPorts;
  companion._reset = () => { companionProbe = null; for (const k of Object.keys(companions)) delete companions[k]; };

  // ------------------------------------------------------------------ the gitwebsite app's native features
  // In the gitwebsite desktop app's tool windows the app injects a bridge (window.__gwNative) to its
  // /v1/native/… endpoints (gitwebsite docs/companion.adoc, "Native features"). k.native wraps it;
  // it is null in an ordinary browser, so a tool keeps its web path and adds the native one:
  //
  //   if (k.native && await k.native.ready() && k.native.has('mac.vision.ocr')) { … }
  //
  //   k.native.window             this window's id ('view-3')
  //   k.native.ready()            Promise<true> once the capabilities are known
  //   k.native.has(cap)           'mac.vision.ocr', 'device.serial', 'fs.panels' … (the 'native.' prefix is optional)
  //   k.native.fetch(path, init)  fetch /v1/native/… with the token; returns the Response
  //   k.native.json(path, body)   GET (no body) or POST JSON; resolves to the parsed answer, throws k.NativeError
  //   k.native.mac(op, args, input, { as })  a gw-mac-helper op; as: 'json' (default), 'blob', 'response'
  //   k.native.ws(path)           Promise<WebSocket>
  //   k.native.on(event, fn)      events from the app (menu items, files to open …); returns off()
  //   k.native.title(name)        the document's name in the window title, before the tool's ('' for none)
  //   k.native.edited(bool)       the unsaved-changes dot in the window's close button
  //   k.native.file(path)         the file the window shows (title-bar icon); '' for none
  //   k.native.status(id, text, menu)  a menu-bar item (a countdown: '⏱ 4:32'); text '' or null removes it
  //   k.native.storeTool          the tool whose k.store is mirrored to the app (see storeMirror)
  // and, in the app and out of it:
  //   k.menu([{ title, items: [{ id, title, key: 'CmdOrCtrl+Shift+R', run() {…}, checked, enabled } | '-'] }])
  //                               the tool's own menus in the app's menu bar (nothing in a browser)
  //   k.notify({ title, body, sound }) a notification: the Mac's in the app, the Web Notification API in a
  //                               browser that allows it, else a toast. k.notify.allowed(), k.notify.request()
  //
  // Menu clicks arrive as the event 'menu' { id } (a menu-bar item's: { id, status }). An item with run()
  // runs it; anything else goes to k.native.on('menu', fn) listeners. The app's File and Edit menus send
  // 'open', 'save', 'save-as', 'print' and 'find'; with no listener, 'print' prints the page and the
  // others say the tool has no such command.
  let menuRuns = {};
  const menuListeners = [];
  class NativeError extends Error {
    constructor(message, status) { super(message); this.name = 'NativeError'; this.status = status || 0; }
  }
  const native = (() => {
    const b = typeof window !== 'undefined' && window.__gwNative;
    if (!b || typeof b.fetch !== 'function') return null;
    let caps = [], capsP = null;
    const fail = async r => {
      let msg = r.status + ' ' + (r.statusText || '');
      try { const t = await r.text(); try { msg = JSON.parse(t).error || t || msg; } catch { msg = t || msg; } } catch { /* no body */ }
      return new NativeError(msg, r.status);
    };
    const n = {
      window: (window.__GW_APP__ && window.__GW_APP__.window) || '',
      get caps() { return caps.slice(); },
      ready(force = false) {
        if (!capsP || force) capsP = Promise.resolve(b.caps()).then(c => { caps = Array.isArray(c) ? c : []; return true; }, () => true);
        return capsP;
      },
      has(cap) { cap = String(cap); return caps.includes(cap) || caps.includes('native.' + cap); },
      fetch: (path, init) => b.fetch(path, init),
      async json(path, body) {
        const init = body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
        const r = await b.fetch(path, init);
        if (!r.ok) throw await fail(r);
        return r.json();
      },
      async mac(op, args = {}, input, { as = 'json' } = {}) {
        const r = await b.fetch('/v1/native/mac/' + op, { method: 'POST', headers: { 'X-Native-Args': JSON.stringify(args || {}) }, body: input === undefined ? '' : input });
        if (!r.ok) throw await fail(r);
        if (as === 'response') return r;
        if (as === 'blob') return r.blob();
        return r.json();
      },
      ws: path => b.ws(path),
      on(event, fn) {
        if (event !== 'menu') return b.on(event, fn);
        menuListeners.push(fn);
        return () => { const i = menuListeners.indexOf(fn); if (i >= 0) menuListeners.splice(i, 1); };
      },
      async patch(p) { await n.ready(); if (!n.has('app.window')) return false; await n.json('/v1/native/app/window', p); return true; },
      title: name => n.patch({ title: String(name ?? '') }),
      edited: on => n.patch({ edited: !!on }),
      file: path => n.patch({ file: String(path ?? '') }),
      async status(id, text, menu) {
        await n.ready();
        if (!n.has('app.status')) return false;
        const path = '/v1/native/app/status/' + encodeURIComponent(id);
        const r = text ? await b.fetch(path, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: String(text), menu: menu ? plainItems(menu) : undefined }) })
          : await b.fetch(path, { method: 'DELETE' });
        if (!r.ok) throw await fail(r);
        return true;
      },
      storeTool: storeMirror ? storeMirror.tool : '',
    };
    b.on('menu', d => runMenu(d || {}));
    n.ready();
    return n;
  })();

  // ------------------------------------------------------------------ files in the Geeky Tools app
  // With native.fs.panels, k.download shows the save panel and k.pickFile the open panel (the
  // File carries gwHandle, its /v1/native/fs info); k.doc gives a tool Mac document semantics.
  // Files the app hands the page (opened from Finder, dropped on the Dock or the window) arrive
  // as 'open-file' events: to the k.doc's apply() if there is one, else as a drop on the page.
  const MIME_EXTS = {
    'application/pdf': ['pdf'], 'application/json': ['json'], 'text/csv': ['csv'], 'text/tab-separated-values': ['tsv'],
    'text/markdown': ['md', 'markdown'], 'text/html': ['html', 'htm'], 'text/xml': ['xml'], 'application/xml': ['xml'],
    'image/svg+xml': ['svg'], 'image/png': ['png'], 'image/jpeg': ['jpg', 'jpeg'], 'image/webp': ['webp'], 'image/gif': ['gif'],
    'image/*': ['png', 'jpg', 'jpeg', 'gif', 'webp', 'heic', 'heif', 'avif', 'svg', 'bmp', 'tif', 'tiff'],
    'text/vtt': ['vtt'], 'application/x-subrip': ['srt'],
  };
  /** An <input accept> list → extensions for the panel ([] = any file). */
  function acceptExts(accept = '') {
    const out = new Set();
    for (const t of String(accept).split(',').map(x => x.trim().toLowerCase()).filter(Boolean)) {
      if (t.startsWith('.')) out.add(t.slice(1));
      else if (MIME_EXTS[t]) MIME_EXTS[t].forEach(e => out.add(e));
      else return [];    // text/plain, */*, video/* …: any file
    }
    return [...out].filter(e => /^[a-z0-9]+$/.test(e));
  }
  const extOf = name => (/\.([A-Za-z0-9]+)$/.exec(name || '') || [])[1] || '';
  const fsPanels = async () => { if (!native) return false; if (!native.caps.length) await native.ready(); return native.has('fs.panels'); };
  const toBlob = (data, type) => (data instanceof Blob ? data : new Blob([data], { type }));
  async function nfsJson(path, body) { return native.json('/v1/native/fs' + path, body); }
  async function nfsWrite(handle, blob) {
    const r = await native.fetch('/v1/native/fs/h/' + handle, { method: 'PUT', body: blob });
    if (!r.ok) { let m = r.status + ''; try { m = (await r.json()).error || m; } catch { /* no body */ } throw new NativeError(m, r.status); }
    return r.json();
  }
  /** A File with the bytes of a /v1/native/fs file (info from open, a listing or an event). */
  async function nativeFile(info) {
    const r = await native.fetch('/v1/native/fs/h/' + info.handle);
    if (!r.ok) throw new NativeError('Could not read ' + info.name + ' (' + r.status + ')', r.status);
    const f = new File([await r.blob()], info.name, { type: info.type || r.headers.get('content-type') || '', lastModified: info.mtime || Date.now() });
    Object.defineProperty(f, 'gwHandle', { value: info });
    return f;
  }
  async function nativeSaveAs(name, data, type = 'text/plain') {
    if (!(await fsPanels())) return webDownload(name, data, type);
    try {
      const ext = extOf(name);
      const { file } = await nfsJson('/save', { name, types: ext ? [ext] : [] });
      if (!file) return null;
      const saved = await nfsWrite(file.handle, toBlob(data, type));
      toast('Saved to ' + saved.name);
      return saved;
    } catch (e) { toast('Could not save: ' + e.message, 'err'); throw e; }
  }
  async function nativePick(accept = '', { multiple = false } = {}) {
    if (!(await fsPanels())) return webPick(accept);
    const { files } = await nfsJson('/open', { types: acceptExts(accept), multiple });
    if (!files.length) return multiple ? [] : null;
    const out = await Promise.all(files.map(nativeFile));
    return multiple ? out : out[0];
  }

  /**
   * A document the tool edits, with Mac Save / Save As in the app and the same buttons in a browser:
   *   const doc = k.doc({ name: 'notes.md', type: 'text/markdown', accept: '.md,.txt',
   *                       get: () => editor.value, apply: async file => { editor.value = await k.readFile(file); } });
   *   doc.save()     write back to the opened file (in the app), else as saveAs()
   *   doc.saveAs()   the save panel (app) or a download (browser); later saves go there
   *   doc.open()     the open panel / file picker → apply(file)
   *   doc.opened(f)  the tool opened a File itself (its own input or drop): remember its handle
   * name, type: strings or functions; get() may return a string, Blob, ArrayBuffer or typed array
   * (or a Promise); without get() the doc only opens files. A doc that adds files to what it has
   * (a PDF workspace) passes empty(): new files become its file only while it is empty. apply(file, files) gets the first file and all of them. In the app ⌘S, ⌘⇧S
   * and ⌘O do the same (keys: false leaves them alone); 'open-file' events from the app call
   * apply() when the files match `accept` (others go to the page as a drop).
   */
  let activeDoc = null;
  function doc(o) {
    const val = v => (typeof v === 'function' ? v() : v);
    let handle = null, fileName = '';
    const d = {
      get handle() { return handle; },
      /** Would this doc open these files (its accept list)? Else they go to the page as a drop. */
      takes(list) { const ex = acceptExts(o.accept || ''); return !ex.length || list.every(f => ex.includes(extOf(f.name).toLowerCase())); },
      get name() { return fileName || val(o.name) || 'document'; },
      opened(file) { handle = (file && file.gwHandle && file.gwHandle.writable) ? file.gwHandle : null; fileName = (native && file && file.name) || ''; return d; },
      async save() {
        if (!o.get) return null;
        if (!native || !handle) return d.saveAs();
        try {
          const b = toBlob(await o.get(), val(o.type) || 'application/octet-stream');
          const saved = await nfsWrite(handle.handle, b);
          handle = Object.assign({}, handle, saved);
          toast('Saved ' + saved.name);
          return saved;
        } catch (e) { toast('Could not save: ' + e.message, 'err'); throw e; }
      },
      async saveAs() {
        if (!o.get) return null;
        const name = fileName || val(o.name) || 'document', type = val(o.type) || 'text/plain';
        if (!native || !(await fsPanels())) return webDownload(name, await o.get(), type);
        try {
          const ext = extOf(name);
          const { file } = await nfsJson('/save', { name, types: ext ? [ext] : [] });
          if (!file) return null;
          const saved = await nfsWrite(file.handle, toBlob(await o.get(), type));
          handle = saved; fileName = saved.name;
          toast('Saved to ' + saved.name);
          return saved;
        } catch (e) { toast('Could not save: ' + e.message, 'err'); throw e; }
      },
      async open() {
        if (!o.apply) return null;
        const files = native ? await nativePick(o.accept || '', { multiple: !!o.multiple }) : [await webPick(o.accept || '')];
        const list = (Array.isArray(files) ? files : [files]).filter(Boolean);
        if (!list.length) return null;
        await d.deliver(list);
        return list[0];
      },
      async deliver(list) {
        // A doc that collects files (o.empty given) keeps its file once it has content.
        if (!o.empty || o.empty()) d.opened(list.length === 1 ? list[0] : null);
        await o.apply(list[0], list);
      },
    };
    d.keys = o.keys !== false;
    d.canSave = !!o.get;
    activeDoc = d;
    if (native) flushOpenFiles();
    return d;
  }

  // 'open-file' events: to the active k.doc, else (after a moment, in case one is on its way)
  // dispatched as a drop where the files were dropped, or on the tool's drop zone.
  const openQueue = [];
  let openTimer = 0;
  function flushOpenFiles() {
    clearTimeout(openTimer);
    while (openQueue.length) {
      const ev = openQueue.shift();
      Promise.all((ev.files || [ev]).map(nativeFile)).then(list => {
        if (activeDoc && activeDoc.takes(list)) return activeDoc.deliver(list);
        return dropFiles(list, ev.x, ev.y);
      }).catch(e => toast('Could not open the file: ' + e.message, 'err'));
    }
  }
  function dropFiles(files, x, y) {
    const D = window.DataTransfer, E = window.DragEvent;
    if (!D || !E) return;
    const dt = new D();
    files.forEach(f => dt.items.add(f));
    const root = document.querySelector('#tool-root') || document.body;
    let el = (x != null && document.elementFromPoint) ? document.elementFromPoint(x, y) : null;
    if (!el || !(root.contains(el) || el === root)) el = root.querySelector('[class*="drop"]') || root;
    const fire = type => { const e = new E(type, { bubbles: true, cancelable: true, dataTransfer: dt, clientX: x || 0, clientY: y || 0 }); el.dispatchEvent(e); return e.defaultPrevented; };
    const took = [fire('dragenter'), fire('dragover'), fire('drop')].some(Boolean);
    if (took) return;
    // No drop zone: the tool's file input, if it has one.
    const input = root.querySelector('input[type=file]');
    if (input) { input.files = dt.files; input.dispatchEvent(new Event('change', { bubbles: true })); return; }
    toast('This tool does not open files', 'err');
  }
  if (native) {
    native.on('open-file', ev => {
      openQueue.push(ev);
      clearTimeout(openTimer);
      openTimer = setTimeout(flushOpenFiles, activeDoc ? 0 : 1200);
    });
    document.addEventListener('keydown', e => {
      if (!activeDoc || activeDoc.keys === false || !(e.metaKey || e.ctrlKey) || e.altKey) return;
      const key = e.key.toLowerCase();
      if (key === 's' && activeDoc.canSave) { e.preventDefault(); (e.shiftKey ? activeDoc.saveAs() : activeDoc.save()).catch(() => {}); }
      else if (key === 'o' && !e.shiftKey) { e.preventDefault(); activeDoc.open().catch(err => toast(err.message, 'err')); }
    });
  }

  // Menus and notifications (see the list above).
  function plainItems(items) {
    return (items || []).map(it => {
      if (it === '-' || !it || typeof it !== 'object') return '-';
      const o = { title: String(it.title ?? it.id ?? '') };
      if (it.items) o.items = plainItems(it.items);
      else o.id = String(it.id);
      if (it.key) o.key = String(it.key);
      if (it.enabled === false) o.enabled = false;
      if (typeof it.checked === 'boolean') o.checked = it.checked;
      return o;
    });
  }
  function collectRuns(items, into) {
    for (const it of items || []) {
      if (!it || typeof it !== 'object') continue;
      if (it.items) collectRuns(it.items, into);
      else if (typeof it.run === 'function') into[it.id] = it.run;
    }
    return into;
  }
  const MENU_NAMES = { open: 'Open', save: 'Save', 'save-as': 'Save As', find: 'Find' };
  function runMenu(d) {
    const fn = menuRuns[d.id];
    if (fn) { try { fn(d); } catch (e) { console.error(e); } return; }
    // A k.doc document takes the File menu's Open / Save / Save As (the menu's ⌘O/⌘S/⇧⌘S reach the
    // page as these events, not as key presses).
    if (activeDoc && (d.id === 'open' || (activeDoc.canSave && (d.id === 'save' || d.id === 'save-as')))) {
      // as with the keys: save errors are reported by the save itself; open's are shown here
      if (d.id === 'open') activeDoc.open().catch(err => toast(err.message, 'err'));
      else (d.id === 'save' ? activeDoc.save() : activeDoc.saveAs()).catch(() => {});
      return;
    }
    if (menuListeners.length) { menuListeners.slice().forEach(f => { try { f(d); } catch (e) { console.error(e); } }); return; }
    if (d.id === 'print') { try { window.print(); } catch { /* no printing here */ } return; }
    if (MENU_NAMES[d.id]) toast(`${MENU_NAMES[d.id]} is not available in this tool`);
  }
  /** The tool's own menus in the app's menu bar; nothing outside the app. Resolves to true when shown. */
  async function menu(menus) {
    menuRuns = {};
    for (const m of menus || []) collectRuns(m.items, menuRuns);
    if (!native) return false;
    return native.patch({ menu: (menus || []).map(m => ({ title: String(m.title || 'Tool'), items: plainItems(m.items) })) }).catch(e => { console.error(e); return false; });
  }

  /** Can k.notify show a real notification now (without asking)? */
  function notifyAllowed() {
    if (native) return !native.caps.length || native.has('app.notify');
    try { return 'Notification' in window && Notification.permission === 'granted'; } catch { return false; }
  }
  /** Ask for permission where it is needed (a browser); resolves to true when notifications can be shown. */
  async function notifyRequest() {
    if (native) { await native.ready(); if (native.has('app.notify')) return true; }
    try {
      if (!('Notification' in window)) return false;
      if (Notification.permission === 'granted') return true;
      return (await Notification.requestPermission()) === 'granted';
    } catch { return false; }
  }
  /** A notification: the Mac's in the app, the Web Notification API elsewhere, a toast without either.
   *  Resolves to 'native', 'web' or 'toast'. */
  async function notify({ title, body = '', sound = true, tag } = {}) {
    title = String(title || ''); body = String(body || '');
    if (native) {
      await native.ready();
      if (native.has('app.notify')) {
        try { await native.json('/v1/native/app/notify', { title, body, sound: !!sound }); return 'native'; } catch (e) { console.error(e); }
      }
    }
    try {
      if ('Notification' in window && Notification.permission === 'granted') { new Notification(title, { body, tag, silent: !sound }); return 'web'; }
    } catch { /* mobile browsers need a service worker */ }
    toast(body ? `${title} — ${body}` : title);
    return 'toast';
  }
  notify.allowed = notifyAllowed;
  notify.request = notifyRequest;

  const kit = { h, $, $$, store, debounce, toast, copy, copyButton, download, readFile, pickFile, seg, tabs, field, fmtBytes, esc, onRun, codeArea, share, shareStore, confirm: confirmBox, prompt: promptBox, present, presentButton, presentable, launch,
    fullscreen, fullscreenController: fsController, fsApi, fitHeight, fillHeight, bare, embed, embedNote, keepBare, unbare, companion, CompanionError, native, NativeError, doc, menu, notify };
  kit._deeplink = { encodeState, decodeState, packState, unpackState, launchParams, linkOpts };

  window.GW = {
    kit,
    tool(name, fn) {
      registry[name] = fn;
      const mount = () => {
        const root = document.querySelector(`#tool-root[data-tool="${name}"]`);
        if (!root || root.dataset.mounted) return;
        root.dataset.mounted = '1';
        root.innerHTML = '';
        const fail = e => { root.append(h('p', { class: 't-err' }, 'This tool failed to start: ' + e.message)); console.error(e); };
        try { const r = fn(root, kit); if (r && typeof r.then === 'function') r.catch(fail); }
        catch (e) { fail(e); }
      };
      if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount); else mount();
    },
  };
})();

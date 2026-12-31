# Known Issues & Limitations

Honest record of remaining limitations after integration. The test suite is
green (848 passed), but these items are deliberate scope/design boundaries or
pre-existing conditions that were preserved rather than rewritten.

## 1. TUI is a framed ANSI terminal UI, not a reactive framework
`tui.py` is a genuine terminal UI: persistent top status bar, left navigation
(10 screens), bottom keybar, box-drawing, ANSI color, keyboard operation. It
is **line-input based** for cross-platform robustness and testability (the
per-screen renderers are pure functions, unit-tested). It is not a
curses/textual reactive, mouse-driven framework. The original `repair>` REPL
remains fully functional as a fallback.

## 2. Two parallel engine ecosystems (by design)
The host engines (`engines/*.py`, `run(method,dict)->EngineResult`) and the
Expansion Pack engines (`diagnose(InputDataclass)->EngineConclusion`) are
**unified at the orchestration/context layer** (`engine_registry.CaseContext`,
`run_case`, `PackEngineShim`), not internally merged. Merging them would
require rewriting working engines, which the integration spec forbids. The
`expansion_pack` bridge and `Integration/host_adapter` are preserved.

## 3. Pack "engines" Boost/Buck/Charger/LDO/VRM are rule data, not classes
These are JSON rule sets consumed by `core/engine.py:DiagnosticEngine`. They
are exposed through the `motherboard`/`power_supply` shims (which select rules
by `rail_family`/`topology`), not as standalone peer engines — pretending they
are classes would add empty wrappers with no logic.

## 4. SPICE sweep/transient/AC are stubs (pre-existing)
`engines/spice.py` `dc_sweep`/`transient`/`ac` return `NOT_APPLICABLE` even
when ngspice is installed ("not exercised in this build"). `dc_op` works (pure
Python MNA fallback). Not touched — pre-existing.

## 5. `knowledge_ad` AFTER-DELETE trigger (pre-existing)
`database.py` ships a broken AFTER-DELETE trigger (references `new.*`) and
patches it at load time with a string replace. Preserved as-is to avoid
touching unrelated code; the runtime patch keeps it correct.

## 6. No mandatory LLM
The deterministic rule engine is authoritative and always runs as a cross
check. Optional local LLM backends (`llama_server`, `llama_cli`) and the
reference `cloud` backend are off by default and degrade gracefully. No
internet is required for any core function.

## 7. Dataset catalog vs knowledge base
Dataset indexing catalogs reference material (paths, hashes, formats). It does
**not** auto-ingest files into the shared knowledge base — that requires
explicit, approved promotion via `case_references.convert_finding_to_kb`
(tier `technician-confirmed`). Board-specific attachments stay in case storage.

## 8. Historical hypothesis states before this release
Hypothesis history is now captured going forward (`hypothesis_history`).
States from before the v3 migration cannot be recovered — the previous engine
deleted-and-reinserted on every analyze, so only the latest snapshot ever
existed. This is unrecoverable pre-existing data, not a regression.

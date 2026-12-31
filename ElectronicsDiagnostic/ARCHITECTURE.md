# EDS Integration Architecture

This documents the integrated architecture added on top of the existing
repository (`github.com/littletheglitch/repair_helper`, baseline commit
`c0ed544`). The goal was **integration, not rewrite**: every existing engine
and its working logic is preserved; new modules layer on top.

## Baseline reality (what already existed)

- **App**: `ElectronicsDiagnostic/src/eda/` — Python package `eda`, entry
  `eda.cli:main`, REPL `repair>`, SQLite (`Config/eda.sqlite3`, WAL, FTS5).
- **Engines** (`engines/base.py` registry): `electrical_math`,
  `measurement_validation`, `datasheet`, `power_sequence`, `hypotheses`,
  `topology`, `next_best_test`, `spice`, `expansion_pack`. Uniform
  `Engine.run(method, inputs: dict) -> EngineResult`; input validation;
  structured errors; never raises.
- **ExpansionPack**: `Motherboard`/`PowerSupply`/`CircuitAnalysis` engines +
  rule/rail data (Boost/Buck/Charger/LDO/VRM/PowerRails), bridged via the
  single `expansion_pack` engine + `ExpansionPackAdapter`.
- **Persistence**: `sessions` (one repair job), `measurements` (append-only),
  `hypotheses`/`hypotheses_v2`, `documents`+FTS5, `knowledge_facts`+FTS5,
  `repair_cases`, learning tables (Phase 4). Forward-only migrations to v2.
- **Learning** (`learning_system/`): 16 skills, exercises, SM-2 spaced review,
  adaptive engine, mastery. Case↔learning link via `repair_to_learning`.
- **LLM** (`llm_backend`, `tool_interface`, `orchestrator`): backend
  abstraction + tool catalog. **`orchestrator.Orchestrator` was missing** —
  this caused 33 test failures.

## What the integration added (additive only)

### 1. Orchestrator (fixed the 33 failing tests)
`orchestrator.Orchestrator` — the LLM reasoning loop over the Tool Router.
Always runs the deterministic rule engine as a cross-check; parses tool calls;
dispatches via `tool_interface`; audits unsourced technical claims (provenance
required); falls back to the rule engine on backend failure / malformed output
/ empty session / iteration cap. Existing `dispatch_expansion_pack` preserved.

### 2. v3 migration (`migrations.py`)
Additive schema (no existing column dropped):
- `sessions.case_status` (rich enum), `measurements.provenance`/`expected_value`/
  `expected_source`, `hypotheses_v2.proposed_by`.
- `case_meta` (1:1 with sessions: device info, reported problem, repair record).
- `case_references` (case↔studies/knowledge links + approval flag).
- `hypothesis_history` (append-only status audit trail).
- `engine_executions` (engine call log: inputs, result, provenance, duration).

### 3. Unified case management (`case_management.py`)
`Case` = session + structured Device/ReportedProblem/RepairRecord + case
status. `CaseStatus` enum (New/Triage/Diagnosing/Awaiting Measurement/Awaiting
Parts/Repair in Progress/Verification/Resolved/Unresolved/Archived) with an
**explicit transition matrix** (invalid transitions refused). Active case
persisted in `Config/app_state.json` (survives restarts). Searchable history.

### 4. Engine registry + context (`engine_registry.py`)
`CaseContext` (session_id + measurements + symptoms + device + hypotheses +
references). `run_case(engine, method, ctx)` validates inputs, calls the
existing `engines.base.call`, validates the output envelope, and records the
execution in `engine_executions`. **One failed engine returns a structured
error and never corrupts the case.** Pack engines are registered as
first-class `PackEngineShim` tools (opt-in via `register_pack_shims()`),
tunneling through the existing `expansion_pack` bridge — no pack logic
duplicated.

### 5. Orchestration layer (`integration.py`)
`run_diagnostic_sequence(case_id)` realizes the §5 workflow: rule-engine
cross-check → power_sequence → measurement_validation → topology → datasheet
→ hypotheses → next_best_test, each via `run_case` (recorded + isolated).
Returns a `DiagnosticSummary` (steps, hypotheses, next test, references).

### 6. Measurement provenance + hypothesis history
`measurements.py`: `provenance` (actual/calculated/datasheet_ref/estimated/
hypothesis) + `expected_value`/`expected_source`. `engines/hypotheses.py`:
records status transitions to `hypothesis_history` (canonical vocabulary:
Proposed/Under Investigation/Supported/Weakened/Rejected/Confirmed) on
analyze/confirm/reject. A hypothesis is **never** confirmed merely by a high
engine confidence (confirmation requires the existing ≥3 supporting + 0
contradicting + 0 required-evidence gate, or explicit technician confirmation).

### 7. Case ↔ studies + approval gate (`case_references.py`)
Typed links (article/book_chapter/datasheet/technical_note/forum/learning/
note/case). **Approval gate**: a case finding is never auto-promoted to the
shared knowledge base; `convert_finding_to_kb` refuses unless the reference is
approved, and then writes with the `technician-confirmed` tier (distinct from
`verified-reference`/`manufacturer-spec`). Educational content never silently
becomes verified repair knowledge.

### 8. Dataset manager (`dataset_manager.py`) + `EDS_DATA_DIR` (`config.py`)
Configurable dataset root via `$EDS_DATA_DIR` (default
`<PROJECT_ROOT>/data/datasets/raw/`). Catalogs files: path, size, SHA-256,
format, status (indexed/unsupported/failed/duplicate). Incremental, idempotent,
honest counts (zero when empty; never fabricated). Does **not** auto-ingest
case-specific material into the KB.

### 9. Reporting (`reporting.py`)
`render_case_report`/`save_case_report` — full per-case report: device info,
reported problem, measurements (with provenance + expected), diagnostic
timeline, hypotheses (v2 + history), **engine execution records**, next tests,
supporting references, repair record, outcome. `search_history` for searchable
repair history. Original `render_markdown`/`save_pdf` preserved.

### 10. TUI (`tui.py`) + CLI wiring (`cli.py`) + registry (`registry.py`)
Retro full-screen TUI in the DOS/BBS style (double-line frames `╔═╗`, cyan
borders, yellow titles, inverse-video status bar with live key hints;
`theme classic|neon|modern` switches). ANSI + Unicode box-drawing only; no
web framework, no external TUI dependency, fully offline.

Two labeled modes (status bar always shows the active one):
- **NAV** — `TAB`/`⇧TAB` cycle screens, `1-9/0/a` jump, arrows/`PgUp/PgDn`
  scroll the viewport, `F1`/`?` opens a scrollable help overlay, `/` or `:`
  opens the command bar, `n`/`d`/`t`/`h` are one-shot hotkeys, `q` quits.
- **CMD** — a full command line (`measure VIN=19.4V`, `repair bench`, …) with
  `TAB` completion and `↑↓` history; `ENTER` runs, `ESC` cancels.

Long tool outputs open in a scrollable **report viewer**. `run()` delegates
every keypress to `_apply_key` (a pure, unit-tested state transition — no
terminal I/O), so the interaction model is testable without a tty
(`tests/test_tui_nav.py`); the raw key reader (full CSI/SS3 parsing) is
covered by `tests/test_key_reader.py`. When stdin+stdout are both ttys the
app boots straight into the TUI (`cli.main`); piped stdin, non-tty consoles
and `EDS_NO_TUI=1` keep the line REPL; `--repl` forces it.

`registry.py` is the **single source of truth** shared by the CLI and the
TUI: `SCREENS` (sidebar + hotkeys), `TOOL_ALIASES`/`TOOL_COMMANDS` (the
routing words for every tool — replacing the tuples previously mirrored in
`cli.py` and `tui.py`), `NAV_HOTKEYS`/`NAV_FILL` (keyboard model),
`STATUS_HINTS` (status-bar text), and the help texts (`cli_help_text`,
`tui_help_text`, `help_rows` for the F1 overlay) plus `complete()`
(TAB completion). Adding a tool or a command means editing one place.

`render_screen`/`dispatch`/`_apply_key` remain pure (testable). CLI
commands: `tui`, `theme`, `case`, `dataset`, `integration` — additive;
existing commands unchanged.

## Failure handling & transparency
- Engines never raise; failures become structured `EngineResult` errors.
- One failed engine never corrupts a case (the sequence continues).
- Measurement provenance distinguishes actual/calculated/datasheet/estimated/
  hypothesis; assumptions never silently become verified facts.
- Dataset counts are never fabricated (zero when empty).
- Missing source files are flagged, not deleted.

## Offline guarantee
No cloud dependency, no mandatory online auth/API/AI/telemetry. All core
functions (cases, engines, measurements, hypotheses, next-best-test, knowledge
retrieval, studies, notes, flashcards/quizzes, search, reports, backup) work
offline. Optional LLM (`llama_server`/`llama_cli`/`cloud`) degrades gracefully
to the deterministic rule engine.

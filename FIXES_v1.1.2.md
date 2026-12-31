# EDS v1.1.2 — Fix & Upgrade Report

Scope chosen by the user: **fix ALL reported gaps**, deliver as **zip + chat
summary**, quiz distractors **from the studied range only**, measurement
parser accepts **Latin input only** (Persian gets guidance), run the **full
test suite**.

## 1. Measurement typing — diode test is now a first-class reading

* `conversation.py`: `diode mode` / `diode test` / `تست دیود` / `دیود مود`
  no longer alias "resistance to ground". A diode reading is detected as
  `kind="diode"` and reported in **VOLTS** (forward drop), never as ohms and
  never as a working voltage. Repro that used to fail:
  `+3VALW diode mode 0.42V` → was `0.42 ohm` (hard-short verdict), now a
  normal junction drop. The Persian variant is typed correctly too.
* `OL` in diode mode is parsed as an open (value `None`, "no junction path").
* `judge_reading()` judges diode ranges: ≤0.05 V short (CRITICAL),
  0.05–0.9 V normal junction (good), >0.9 V suspicious / near-open.
* Diode readings are stored as `DIODE_<rail>` and re-judged with the right
  kind later; `rail report` shows their verdicts.
* `measure` (structured entry) is **Latin-only**: a Persian line gets a
  bilingual guidance message with the correct syntax
  (`measure DIODE_+3VALW = 0.42V`), never a silent misparse. Same guard in
  the natural-language fallback.
* `rail check <rail> <value> [v|ohm|diode|a]` — explicit mode words; a bare
  number stays a live voltage. Works both as a CLI command and in chat.

## 2. Virtual repair bench — honest verdicts

* **`repair check` KeyError 'a' fixed** (schematic and boardview paths both
  returned `ref`, the reader asked for `a`).
* **Objectives with `switches` are now evaluated per switch setting** — one
  solve per setting, mirroring the DEADBOARD evaluator. Before, the
  "LED off with SW1 released" objective could never pass: even a healthy
  Night Light scored 1/2. Now a healthy board scores **2/2**.
* **`repair fix` success is tied to the performance criteria**: "board is
  healthy" + XP + job-logged only when EVERY objective passes. Fixing an
  unrelated part while objectives fail explicitly says "not confirmed
  healthy" and awards nothing.
* `fix` restores the part's electrical value from the pristine board —
  `drift ×3` used to leave R1 at 204 Ω forever while claiming success.
* `_healthy_state` no longer force-populates DNP parts: the Night Light's
  factory-unpopulated R2 used to appear installed, creating a 1 kΩ parallel
  path that masked real faults (a burnt R1 still "lit" the LED).
* **Bench round persists** (`repair_bench_state` table): after closing the
  app, `repair status` offers the saved job and `repair resume` reloads the
  board, re-plants the same faults and restores probe/wrong counters.

## 3. PDF quiz

* **`options_json` crash fixed** — `pdfquiz make` renders the generated
  questions inline (make_quiz returns in-memory dicts; the renderer now
  accepts both shapes).
* **`-n` flag honored** (`-n 10`, `-n=10`, `--n 10`) with 1–30 validation;
  it used to fall into the positional words silently.
* **Wrong options come from the studied range only**: recall distractors are
  mutations of in-range sentences (numbers perturbed; word swaps use
  in-range terms), and a variant that appears verbatim anywhere in the range
  is dropped. Outside pages are no longer used at all.
* `pdf list` crashed on JSON-string meta (`'str' object has no attribute
  'get'`) — parsed now.

## 4. One case, one pipeline — board / netlist / simulation / real data

* **`case netlist <path.cir>`** attaches a SPICE deck to the case; `where` /
  `net` / `rail list` work on it, and `rail inject` performs a TRUE netlist
  injection (bench source appended to the deck, both decks solved, ground
  refused honestly).
* **`repair load case [id]`** pulls the case's attached boardview or
  netlist into the virtual bench — the bench and the case chat now share
  one input pipeline.
* **`rail inject` outcomes are stored per case** (`case_rail_injections`).
* **`rail check` compares against THAT injection**: real rail voltage vs
  model voltage under injection; real supply current (`a`) vs model current
  with source-conflict direction handling; diode-mode judgments; resistance
  as before. Current without a stored injection gets honest guidance.
* **`repair scope <node> real <vpp> <freq_hz>`** overlays the technician's
  real capture with the model transient (frequency + amplitude verdicts,
  DC-model vs oscillating-node detection). Schematic decks got a real
  transient solver (engine `.tran`, honoring a `.tran` directive).

## 5. Unified learning path + Electronics Math Path

* **`study`** — one dashboard: math-path position, placement status, next
  general lesson, open answer sessions (routed by generator), due reviews
  and the adaptive exercise, each with the exact next command.
* **Electronics Math Path** (`math-path`, 8 stage-gated lessons):
  engineering notation → Ohm → power → Kirchhoff/networks → Thevenin →
  reactance & impedance → time & frequency domain → AC power/RMS/power
  factor. Every quiz answer is recomputed and asserted in tests.
* **`edu place`** — 6-question placement; the first missed band pins the
  start stage, earlier stages are marked completed (0 XP, honestly noted).
  Stage-gating refuses out-of-order lessons; `edu path` shows the track.
* `task board` shows the math-path position and labels placement sessions.

## 6. Tests

* New `tests/test_v112_fixes.py` — 28 regression tests, one per fix/capability
  above, including numeric verification of every math-path answer key and a
  restart simulation for the bench persistence.
* **Full suite: all tests pass** (including the 2 catalog-contract tests
  updated for the new course).

## Files changed

`src/eda/conversation.py`, `measurements.py`, `cli.py`, `board_assist.py`,
`pdfstudy.py`, `taskmgr.py`, `edu.py`, `migrations.py`,
`src/eda/dbspice/solver.py`, `src/eda/tools/repair_scenario.py`,
`src/eda/tools/__init__.py`, `tests/test_edu.py`, `tests/test_v112_fixes.py` (new).

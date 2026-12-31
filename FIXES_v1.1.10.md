# EDS v1.1.10 — Verification Round-5 Repair Patch

This patch applies to `EDS v1.1.9`. A fifth verification round confirmed
the round-4 fixes and prioritized four repairs, implemented here in the
requested order. Full test suite: **1,246 tests collected — 1,236
passed, 10 skipped (pre-existing), 0 failed, 0 errors** (complete run,
exit code 0). 8 new regression tests lock the fixes
(`tests/test_v1110_fixes.py`).

## 1. Repairs (in the priority order you requested)

1. **Rail diagnosis: the model's expected load is no longer a "short"**
   (`board_assist.py`)
   Repro: a netlist whose only load is a healthy `Rload = 4.7 Ω` — the
   solved current matched the model and the entered resistance exactly
   equaled the model reference — yet BOTH reports labeled `HARD_SHORT`.
   The generic <5 Ω / >500 mA thresholds were outranking the model's own
   evidence. Fixed:
   - `rail check <rail> <R> r` now compares the reading against EVERY
     load-to-GND reference the model itself provides
     (`_model_resistance_references`): the stored injection of that rail
     (R = |V|/|I|), the powertree estimate at nominal, and the deck's own
     rail→GND resistors. The deck-resistor candidate matters because a
     deck that feeds its own rail shares the load current between sources
     (the round-5 repro deck solved to 526 mA bench current → the
     bench-implied R alone would read 9.5 Ω and MISS the 4.7 Ω load).
     A reading matching any reference reports "consistent with the
     modeled circuit … the generic short verdict does NOT apply when the
     model itself predicts this load (check what the model's load
     actually is)" — neutral, because a deck that literally contains the
     low resistance is modeling it, and the user must look at what the
     model's load is.
   - A reading the model does NOT predict still alarms: `CRITICAL —
     HARD_SHORT` stands, now with the model reference shown
     ("your reading is below it").
   - The inject reports (`rail inject`, both the true-solve and SPICE
     boardview paths) no longer call a big bench current a "hard short":
     with a model expectation they compare against it (match / far above
     / off); without one, high draw is an OBSERVATION — the implied
     resistance decides the phrasing: near-zero → "a hard short is
     POSSIBLE … to decide", resistor-scale (≥1 Ω) → "this is the modeled
     circuit's own load, not a diagnosed short. The 'high draw = hard
     short' rule of thumb applies to REAL boards, not to the model's own
     solution."
   - The output stays an observation in every uncertain branch — per
     your instruction: "جریان بالا" is never a verdict by itself, and
     none of these lines should alone justify replacing parts on a real
     board.

2. **PDF contradiction detection moved BEFORE question selection**
   (`pdfstudy.py`)
   The question-level drop only saw the FIRST value of each sentence, so
   a sentence carrying two facts ("جریان … 120mA … ولتاژ … 10V") could
   hide the second value and leave another page's contradictory value
   marked as the one true answer. `make_quiz` now runs
   `_conflicted_sentences` over the whole range BEFORE selection — it
   reads EVERY value+unit in every sentence, applies the same
   quantity/condition compatibility rules, and excludes conflicting
   sentences from the value-question pool entirely (they remain usable
   for definition/recall questions, and the summary-conflict warning of
   v1.1.9 still applies). The post-build drop remains as a second net.

3. **`where Rload` no longer stored as a symptom** (`board_assist.py`)
   The chat-hook designator pattern `[A-Za-z]+\d+` only accepted
   R47-style refs, so `where Rload` (a valid netlist element name) fell
   through the hook into freeform parsing and was RECORDED AS A SYMPTOM
   even though the part existed. The pattern now accepts element-style
   designators (`Rload`, `Cfilter`, `U_main`): `where` / `part` resolve
   them against the attached board or netlist.

4. **`pdf notes … --save` (bare flag) actually saves** (`taskmgr.py`)
   The generic flag parser turned a bare `--save` into `""` (falsy), so
   the notes were DISPLAYED but never stored; only `--save=1` worked. A
   bare flag now means PRESENCE (`True`), so both `--save` and
   `--save=1` store the study notes (value-taking flags like
   `--pages 12-40` and `--prio high` are unchanged).

## 2. Confirmed as documented boundaries (unchanged, by design)

- The repair game plays supported sample models (.pcbfix.json, some
  .brd, SPICE netlists); it is not a real motherboard, raw-BOD values
  may be placeholders, and simulation numbers are not board references.
- Education is a usable step-by-step structure, not full
  "beginner → professional repairer" mastery coverage.
- The case assistant guides probing; `case html` is an extracted-
  connections map, not the device's original schematic; conversational
  input parity between CLI and TUI remains partial (TUI chat has its own
  route).
- Task management interleaves activities; `task run` executes `$ …`
  commands concurrently — it does not run interactive repair/study/quiz
  flows in the background.
- The PDF pipeline is extractive: tables/figures/formulas/layout-bound
  qualifiers are not reconstructed; OCR stays off by default; the source
  pages remain the reference for numbers and conditions.
- Diode/resistance reference comparison needs a valid passive model;
  diode readings depend on probe direction and meter test current; rail
  signal comparison is Vpp + frequency, not waveform shape.

## 3. Files changed

| File | Change |
|---|---|
| `src/eda/board_assist.py` | `_high_draw_note`, `_model_resistance_references`, model-aware resistance check, observation-based inject reports, `where` designator pattern |
| `src/eda/pdfstudy.py` | `_conflicted_sentences` + pre-selection exclusion in `make_quiz` |
| `src/eda/taskmgr.py` | bare `--flag` = presence |
| `tests/test_v1110_fixes.py` | 8 new regression tests |

## 4. How to verify

```bash
cd ElectronicsDiagnostic
python -m pytest tests -q                     # 0 failed (pre-existing skips only)
python -m pytest tests/test_v1110_fixes.py -q # the 8 new locks
# original repros:
#   deck: V1 N001 0 5 / R0 N001 +5V 0.1 / Rload +5V 0 4.7
#   rail inject +5V 5      → high draw = OBSERVATION (resistor-scale), no hard short
#   rail check +5V 4.7 r   → matches the model's load reference (≈4.7 Ω)
#   rail check +5V 0.01 r  → CRITICAL — HARD_SHORT (a reading the model does NOT predict)
#   where Rload            → PART Rload … (not stored as a symptom)
#   pdf notes 1 --pages 1-1 --save → "Saved as study-notes #N."
```

Not yet validated on a physical motherboard; verified against SPICE
decks and text fixtures only.

# EDS v1.1.11 — Verification Round-6 Repair Patch

Applies to `EDS v1.1.10`. Round 6 confirmed the round-5 fixes (`where
Rload` resolves and is not stored as a symptom; `pdf notes … --save`
(bare) stores; the healthy 4.7 Ω load's high draw is reported as an
observation and a matching resistance no longer gets HARD_SHORT) and
prioritized two new repairs, implemented here. Full test suite:
**1,254 tests collected — 1,244 passed, 10 skipped (pre-existing),
0 failed, 0 errors** (complete run, exit code 0). 8 new regression
tests lock the fixes (`tests/test_v1111_fixes.py`).

## 1. Repairs

1. **PDF: units normalized BEFORE conflict detection; conflicted
   sentences also leave the quote pool** (`pdfstudy.py`)
   Round-6 repro: the same rail, the same state, one page says 5 V and
   another says 10000 mV — the raw-unit comparison saw two different
   unit tokens and never flagged the pair, so a value question kept 5 V
   as the answer and a QUOTE question still quoted the 10000 mV
   sentence. Fixed:
   - `_unit_to_base` maps every unit the extractor recognizes to a base
     unit + multiplier (mV→V ×10⁻³, mA→A, kΩ→Ω, MHz→Hz, mF→F, ms→s,
     mm→m …). The conflict scan now compares (base unit, normalized
     value) pairs, so 5 V vs 10000 mV is the same contradiction as
     5 V vs 10 V. Equal values in different units (5 V vs 5000 mV)
     still agree — no false conflict.
   - A sentence involved in a value conflict is now excluded from the
     RECALL pool as well, not only from value questions: a quote
     asserting one side of a contradictory pair is technically "what
     the text says", but useless for learning the right value.
     Definition questions are unaffected (a term explanation is not a
     value claim). A range whose only sentences contradict each other
     builds NO question at all instead of marking one side as the
     answer.
   - Accepted limitation (documented in the code): case-folded matching
     means "MΩ" (megaohm) also reads as milli in the normalizer —
     rare in repair documents, flagged here for honesty.

2. **Rail resistance: the rail TOTAL is the reference, not one branch**
   (`board_assist.py`)
   Round-6 repro: a deck with TWO 4.7 Ω branches in parallel — the
   program correctly computed the rail equivalent 2.35 Ω, but entering
   4.7 Ω was accepted as "model-consistent" because it equaled ONE
   branch's value. A single branch is exactly what a rail looks like
   when its sibling branch is open — the difference the assistant must
   surface, not confirm. Fixed:
   - `_rail_resistor_network_ohms` computes the deck's own two-terminal
     rail→GND resistance by star-mesh elimination of every intermediate
     node — series, parallel and mixed layouts reduce correctly
     (verified: 2×4.7 parallel → 2.35 Ω; rail→MID→GND chain → 9.4 Ω;
     a single load → its own value). Sources are removed OPEN, not
     shorted: a deck's voltage source models a regulator, not a
     physical short, so its series impedance must not join the load
     reference.
   - `_model_resistance_references` now returns structured candidates:
     `rail_total` (the network equivalent), `injection` (R = |V|/|I|
     from the stored injection), `powertree` (estimate), and `branch`
     (a direct rail→GND resistor's own value — present ONLY when two
     or more branches exist).
   - When the network can be solved, `rail_total` is THE matching
     reference. This ordering matters: in a source-sharing deck the
     bench current is only the bench's SHARE of the load, so the
     injection-derived R ≈ the branch value for two equal branches —
     exactly how the round-6 discrepancy got masked; the network total
     must outrank it.
   - Reading matches `rail_total` → "matches the rail's modeled load
     reference (≈2.35 Ω — the deck's own rail→GND network (R1=4.7 Ω ∥
     R2=4.7 Ω = parallel equivalent))".
   - Reading matches a BRANCH but not the total → HIGHLIGHTED
     discrepancy: "⚠ a single branch is NOT the rail's total reference:
     a reading equal to one branch while the model expects the parallel
     combination is exactly the signature of an OPEN SIBLING BRANCH
     (unsoldered / dead / disabled) — this is a DISCREPANCY against the
     model, not a clean pass and not a short verdict. next: probe the
     other branch(es) power-off; if they read open or far too high,
     that branch is your fault. Treat this rail as unproven." The
     generic table's name for the reading is shown for context only.
   - Reading matches neither → the generic verdict stands, with the
     model reference shown ("your reading is below it").
   - The inject high-draw report is unchanged from v1.1.10
     (observation, never a verdict).

## 2. Confirmed as documented boundaries (unchanged, by design)

- The repair game plays supported sample models (.pcbfix.json, some
  .brd, SPICE netlists); raw boardviews may lack part values or IC
  behavioral models, some values there are placeholders, and turning an
  arbitrary motherboard boardview into a validated simulator remains
  unverified. Simulation numbers are not board references.
- Education covers a usable step-by-step structure; the
  "any level → professional repairer" goal still needs more hands-on
  exercises, multi-step scenarios on real motherboards, and transfer
  tests on unfamiliar boards.
- The case assistant guides probing; with only a netlist attached it
  has no physical placement; `case html` is an extracted-connections
  map, not the device's original schematic; TUI chat keeps its own
  conversational route.
- Task management interleaves activities; `task run` executes `$ …`
  commands concurrently — it does not run interactive repair/study/quiz
  flows in the background.
- The PDF pipeline is extractive: tables/figures/formulas/layout-bound
  qualifiers are not reconstructed; OCR stays optional; page numbers
  remain the reference for numbers and conditions.
- Diode/resistance comparison depends on a valid passive model, probe
  direction and meter test current; rail signal comparison is Vpp +
  frequency, not waveform shape.

## 3. Files changed

| File | Change |
|---|---|
| `src/eda/board_assist.py` | `_rail_resistor_network_ohms` (star-mesh), structured `_model_resistance_references`, rail-total-first matching, branch-discrepancy highlight |
| `src/eda/pdfstudy.py` | `_UNIT_BASE` / `_unit_to_base`, normalized conflict scan, conflicted sentences leave the recall pool |
| `tests/test_v1110_fixes.py` | wording asserts updated to the v1.1.11 message |
| `tests/test_v1111_fixes.py` | 8 new regression tests |

## 4. How to verify

```bash
cd ElectronicsDiagnostic
python -m pytest tests -q                     # 0 failed (pre-existing skips only)
python -m pytest tests/test_v1111_fixes.py -q # the 8 new locks
# round-6 repros:
#   deck: V1 N001 0 5 / R0 N001 +5V 0.1 / R1 +5V 0 4.7 / R2 +5V 0 4.7
#   rail inject +5V 5 ; rail check +5V 4.7 r
#     → ⚠ NOT the rail's total reference — OPEN SIBLING BRANCH, ≈2.35 Ω modeled
#   rail check +5V 2.35 r → matches the rail's modeled load reference
#   deck: … R1 +5V MID 4.7 / R2 MID 0 4.7 ; rail check +5V 9.4 r → matches
#   pdf range with 5V and 10000mV on the same quantity:
#     both sentences flagged; no value question with 5/10; no quote of either
```

Not yet validated on a physical motherboard; verified against SPICE
decks and text fixtures only.

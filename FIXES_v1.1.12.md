# EDS v1.1.12 — Verification Round-7 Repair Patch

Applies to `EDS v1.1.11`. Round 7 confirmed the v1.1.11 fixes (the
parallel-branch 2.35 Ω rail total, unit-normalized 5 V / 10000 mV quiz
conflict) and reported two priority groups of new defects, all
implemented here. Full test suite: **1,275 tests collected — 1,265
passed, 10 skipped (pre-existing), 0 failed, 0 errors** (complete
run, exit code 0). 21 new regression tests lock the fixes
(`tests/test_v1112_fixes.py`).

## P1 — rail-diagnosis verdicts (priority 1: a wrong call here
misleads a repair on a real board)

1. **A reading ABOVE the reference is never a short.** Repro: 3.3 Ω
   against a 2.35 Ω reference (and 4 Ω against 0.5 Ω) printed BOTH
   "above the model" AND "CRITICAL — HARD_SHORT" — the generic
   absolute table outranked the direction. Now, when a modeled load
   reference exists and the reading is ABOVE it, the verdict is "NOT a
   short: a short pulls R DOWN and yours is HIGHER — suspect an open
   or degraded branch, a partly shut load, a wrong rail/test point, or
   probe contact; compare power-off against a known-good board", with
   the generic table's label shown only as overridden context. BELOW
   the reference keeps the short alarm (a short pulls R down).
2. **Inductor-fed loads join the power-off reference.** Repro: 100 Ω
   direct + a 1 Ω branch through an inductor — the passive solve said
   0.99 Ω, but the resistors-only network claimed 100 Ω; the program
   called 0.99 Ω HARD_SHORT and 100 Ω model-consistent. Inductors are
   DC shorts to an ohmmeter: `_rail_resistor_network_ohms` now merges
   inductor-connected nodes (union-find) before the star-mesh
   elimination, so the rail total is 0.99 Ω — the valid passive
   reference is the basis, and the resistors-only view can no longer
   override it. (Also fixed a KeyError on first-seen nodes in the graph
   builder, caught while locking this repro.)
3. **The diode verdict follows the SOLVED model reference.** The
   reference solve (`_passive_reference`, extracted from the old text
   helper so the printed line and the verdict use the SAME number) now
   decides: within max(0.15 V, 25%) of the modeled drop → "matches the
   model's diode reference"; outside → "DEVIATION from the model —
   NOT 'normal'" (0.2 V vs a modeled ≈0.72 V is no longer 'normal
   junction'). REVERSE with no solved reverse reference → explicit
   "INDETERMINATE (do not read this as OK)". Without any reference the
   silicon band is labeled a RULE OF THUMB, never a verdict. **OL is
   now parseable input** (`rail check <net> ol`): OL alone is not a
   verdict; against a modeled junction it says the junction is NOT
   there — investigate.
4. **Source-opposition current is not a load reference.** Repro: a
   deck already at 1 V, injected at 2 V → 10 A between the sources,
   and `rail check` called it "matches the model". The netlist
   injection now STORES its source-conflict flag (`stiff_sources`,
   which the boardview path already stored — the netlist path was
   blind), and the current comparison is SKIPPED with the reason: the
   stored mA is bench-vs-deck-source circulation; isolate the rail
   from its own supply and re-inject before comparing. Near-zero
   stored currents (< 0.5 mA) keep the normal chain — a tiny shared
   current carries no circulation verdict either way, and the v1.1.4
   'near-zero is not an open-path verdict' guidance survives.
5. **A reduced model is disclosed, verdicts provisional.** Elements
   the parser leaves out (recorded only as comments) and .subckt
   instances are now captured on the synthesized board
   (`dropped`/`opaque`) and reported at attach ("REDUCED MODEL: N
   element(s) left OUT at parse (…)" / "OPAQUE BLOCKS: X1 (.subckt …
   — internals not addressable by where/net)"). Every rail
   resistance/diode/current verdict on a case with dropped elements
   carries "NOT a full-circuit solve; treat the verdict above as
   provisional", and a verdict on a rail through an opaque .subckt is
   likewise marked provisional. `where <ref>` for a part inside a
   .subckt now says it is not addressable there and suggests a
   flattened deck — instead of a bare "not on this board".
6. **Hypotheses, not verdicts.** The analytic-estimate path now says a
   tripped current limit means a short is SUSPECTED, not proven (a big
   low-ohm load trips a tight limit too). The parallel-branch match
   reads "consistent with (but NOT proof of) an OPEN SIBLING BRANCH —
   a HYPOTHESIS to test". And when the only resistance reference is
   the injection's V/I or the power-tree estimate (no solvable
   passive network), the match line says so: a RUNNING-model V/I is
   not a power-off R-to-GND; diodes and IC inputs legitimately read
   differently power-off.

## P2 — study, scoring and CLI

7. **Notes share the quiz's conflict detection.** Repro: the 2-page
   5 V / 10000 mV document — the quiz dropped both sentences, but the
   saved summary carried both unmarked. `_summary_conflicts` now
   normalizes units with the SAME `_unit_to_base` as the quiz scan
   (so the warning reads "5 vs 10 V"), and every summary or key-point
   sentence the shared range scan rejects is tagged
   "⚠ [contradicted elsewhere in this range]" — in the displayed AND
   the `--save`d copy.
8. **Multi-value sentences never become single-answer facts, and Ω
   prefixes keep their case.** A sentence like "5 V or 10000 mV" (two
   values, same quantity+unit, one sentence) is now treated as
   self-contradictory/multi-valued and excluded from the value AND
   recall pools — the text may legitimately allow several values; the
   generator cannot quiz it as one answer. `_unit_to_base` reads the
   matched token's original case: MΩ/Mohm = MEGA, mΩ/mohm = MILLI
   (both used to fold to milli, so equal values could read
   contradictory and different values as agreeing — 4.7 mΩ vs 4.7 MΩ
   is now correctly a conflict).
9. **Stray positional arguments are rejected.** `pdfquiz make 1 1-2 5`
   silently ignored the positional range and used the WHOLE file
   (questions from unread pages). Extra positionals now fail with the
   documented form: "The page range belongs in --pages 12-40, not as a
   positional argument."
10. **A lesson retake scores per attempt.** Repro: a 3-question
    lesson retaken perfectly printed "6/3 correct (100%)" and
    re-granted the completion and perfect bonuses. The lesson's
    previous `quiz_attempts` are wiped at reopen (per-attempt
    scoring), and completion/perfect XP is granted only on the FIRST
    completion — a retake prints "counts as practice (best score
    kept at N%); no repeat completion XP". Per-question XP on retakes
    is unchanged (small, deliberate practice incentive), and the
    mastery bonus stays a one-time award.

## Confirmed as documented boundaries (unchanged, by design)

- The repair game plays supported models; turning an arbitrary
  motherboard boardview into a validated simulator remains unverified
  (the MNT Reform 2 sample in the package was NOT end-to-end repair-
  verified this round either). Simulation numbers are not board
  references.
- Education keeps its step-by-step structure; multi-session workspaces
  (several independent repairs/lessons suspended and resumed) and
  transfer tests on unfamiliar boards are still open.
- Boardview and netlist are still NOT merged in rail analysis; `case
  html` remains an extracted-connections map, not the device's
  original schematic; `case chat` is not a CLI command (TUI-only).
- The PDF pipeline stays extractive (tables/figures/formulas/layout
  qualifiers are not reconstructed; OCR may err; source pages remain
  the reference). Signal comparison remains Vpp + frequency only —
  waveform shape, DC level and duty cycle are not compared.
- Not validated on a physical motherboard; all repros here run
  against SPICE decks and text fixtures.

## Files changed

| File | Change |
|---|---|
| `src/eda/board_assist.py` | direction-dominant resistance verdict; inductor merge in the rail network; `_passive_reference` split with statuses; diode verdict vs the model + OL input; stiff flag stored (netlist path) and gated in the current compare; `_reduced_model_caveat`; attach/where disclosure; wording downgrades |
| `src/eda/tools/repair_scenario.py` | `board["dropped"]` / `board["opaque"]` recorded by `_synth_board_from_netlist` |
| `src/eda/pdfstudy.py` | unit-normalized `_summary_conflicts`; conflicted sentences flagged in `render_notes`; within-sentence multi-value exclusion; case-preserving Ω prefixes |
| `src/eda/cli.py` | `pdfquiz make` rejects stray positional arguments |
| `src/eda/edu.py` | per-attempt lesson retake scoring; one-time completion/perfect bonuses |
| `tests/test_v112_fixes.py` | one wording assert updated to the v1.1.12 diode message |
| `tests/test_v1112_fixes.py` | 21 new regression tests |

## How to verify

```bash
cd ElectronicsDiagnostic
python -m pytest tests -q                      # 0 failed (pre-existing skips only)
python -m pytest tests/test_v1112_fixes.py -q  # the 21 new locks
# round-7 repros:
#   2×4.7 Ω parallel deck, inject 5 V:
#     rail check +5V 3.3 r → ABOVE the modeled load reference — NOT a short
#   100 Ω direct + 1 Ω through L, inject 5 V:
#     rail check +5V 0.99 r → matches (inductor merges into the rail total)
#   diode deck (R+D only): rail check OUT 0.2 diode rail-positive 1mA
#     → DEVIATION from the model; ground-positive → INDETERMINATE; OL parses
#   V1-fed rail at 1 V, inject 2 V, check 10 a
#     → SKIPPED as a load reference (source circulation)
#   X1/.subckt deck: attach reports OPAQUE BLOCKS; where R2 explains;
#     rail check … → provisional
#   pdf notes on the 5 V / 10000 mV doc → ⚠ CONFLICTING values + flags,
#     also in the --save copy; '5 V or 10000 mV' yields no question;
#     4.7 mΩ vs 4.7 MΩ is a conflict (prefix case kept)
#   pdfquiz make 1 1-2 5 → Unexpected extra arguments …
#   3-question lesson retaken perfectly → 3/3, practice, no repeat XP
```

# EDS v1.1.8 — Verification Round-3 Repair Patch

This patch applies to `EDS v1.1.7`. A third verification round confirmed
the v1.1.7 fixes (quoted TUI paths, mode phrases kept in MCQ stems, no
cross-category key-point duplication, case switching swaps the bench
board) and found 6 NEW edge defects. All 6 are fixed here with regression
tests; the documented scope boundaries (per-model references, OCR,
extraction limits) are unchanged.

Full test suite: **1,230 tests collected — 1,220 passed, 10 skipped
(pre-existing skips), 0 failed, 0 errors** (complete run, exit code 0).
11 new regression tests lock the fixes (`tests/test_v118_fixes.py`).

## 1. Defects fixed

1. **P0 — a Unicode minus fell back to the POSITIVE rail spec**
   (`board_assist.py`, `built_in_knowledge.py`, `dbspice/powertree.py`)
   Repro: `rail check -5V -5` (ASCII) was correct after v1.1.7, but the
   same rail typed with a Unicode minus (`−5V`, U+2212) was compared
   against the +5 V reference again. The v1.1.7 sign detection matched
   only the ASCII hyphen. Fixed everywhere a rail name flows:
   - new `norm_sign()` normalizes U+2212 / U+2013 / U+2014 / fullwidth
     minus to the ASCII hyphen;
   - `_resolve_net`/`_fuzzy_net_candidates` normalize BOTH sides, so a
     net literally STORED as `−5V` also resolves for `rail check -5V`
     (and vice versa);
   - `expected_for_net`, `BK.find_rail` and `powertree.rail_voltage`
     normalize their input, so `−5V` resolves the −5 V spec, never a
     magnitude match against `+5V`.

2. **P0 — on a negative rail, over-voltage was described as "sagging"**
   (`board_assist.check`, `built_in_knowledge.judge`)
   Repro: on the −5 V rail, a reading of −7 V (|−7| > |−5|, i.e. too
   HIGH) was reported as `LOW — rail sagging or barely enabled`. The
   LOW/HIGH direction ignored the sign. Now the direction follows the
   nominal's sign: on a negative rail a MORE-negative reading is HIGH
   (over-voltage / regulator drift) and a less-negative one is LOW
   (sagging / under-voltage). Positive rails behave exactly as before.

3. **`rail inject -5V -5` rejected the negative voltage** (`cli.cmd_rail`)
   The v1.1.7 negative-rail check fix did not complete the injection
   path: the CLI voltage regex accepted only unsigned numbers, so the
   command returned the usage line. The regex now accepts an optional
   sign (and Unicode minus variants), e.g. `rail inject -5V -5`.
   `BA.inject` normalizes the rail name, so `rail inject −5V −5` works
   too. (A negative supply value is a legal SPICE source.)

4. **MCQ parsed the thousands separator as a decimal comma**
   (`pdfstudy.py`)
   Repro: text `1,000 mA` produced a question whose marked answer was
   `1 mA`. The number parser replaced every comma with a dot. New
   `_parse_number()`: `1,000` / `12,500` / `1,000.5` are thousands
   groups (comma stripped), `3,3` stays a decimal comma, and both the
   value-question builder and the recall-distractor mutator use it —
   `1,000 mA` now yields the answer `1000 mA`.

5. **MCQ kept an ambiguous question when the text gives two values for
   the same quantity under the same condition** (`pdfstudy.py`)
   Repro: the text stated both 5 V and 10 V for one and the same
   condition; instead of dropping the ambiguous question, the generator
   marked one of them as "the" answer. Two new guards:
   - in the question builder: a second value in the SAME unit inside the
     quoted span is acceptable only in a different clause that carries
     its own condition token ("3.3 V in S0 … but 0 V in standby") —
     otherwise the question is not built at all;
   - across the quiz: `_drop_conflicting_value_questions` compares a
     quantity key (content words before the value, condition/hedge words
     removed) plus a condition key (حالت عادی / استندبای / S3 / maximum
     / in … mode …); equal keys with different values drop EVERY
     question of that conflict. Mode-qualified pairs (normal vs
     standby) survive — each question quotes its own condition.

6. **The same sentence appeared in the summary AND the key points**
   (`pdfstudy.py`)
   `render_notes` now passes the summary sentences to `key_points` as an
   exclusion set, so a sentence quoted in the summary is not repeated in
   any key-point category (the direct `key_points(pages)` API is
   unchanged for other callers).

7. **repair: switching to a case WITHOUT a board kept playing silently
   on the previous case's board** (`tools/repair_scenario.py`)
   Repro: with case 1's round loaded, switching to case 2 (which has no
   boardview/netlist attached) let `repair random` plant a new fault on
   case 1's board with no warning. `sync_active_case` now returns
   `(ok, note)`; when the active case has no board of its own, the
   round-start commands (`random` / `inject` / `bench`) REFUSE with the
   attach hint instead of continuing on the wrong board, and the loaded
   round is left untouched. (Raw-file loads stay pinned, as in v1.1.7.)

8. **Raw `.brd` placeholder values were not disclosed on the case path**
   (`board_assist.attach`)
   The repair bench already warned that a raw boardview's part values
   are placeholders; the case-attach path did not. `case boardview
   <file.brd>` now reports `⚠ N parts carry PLACEHOLDER values (raw
   boardview import, no BOM) — model numbers built on them are
   estimates, not the real schematic's values.`

## 2. Confirmed as documented boundaries (unchanged, by design)

- Resistance/diode reference comparison needs a suitable POWER-OFF
  model; diode readings also depend on probe direction and the meter's
  test current. Rail signal comparison measures peak-to-peak amplitude
  and frequency, not the whole waveform shape.
- Per-motherboard-model references, placement for every path, table/
  figure/formula reconstruction, and OCR (off by default) remain the
  documented limits listed in FIXES_v1.1.6/1.1.7 §2.

## 3. Files changed

| File | Change |
|---|---|
| `src/eda/board_assist.py` | `norm_sign`, two-sided Unicode-minus net resolution, sign-aware LOW/HIGH, attach placeholder notice |
| `src/eda/built_in_knowledge.py` | Unicode-minus-tolerant `find_rail`, sign-aware `judge` direction |
| `src/eda/dbspice/powertree.py` | dash-variant normalization in `rail_voltage` |
| `src/eda/pdfstudy.py` | `_parse_number` (thousands), condition/quantity keys + conflict drop, summary exclusion in `key_points` |
| `src/eda/cli.py` | `rail inject` accepts signed (incl. Unicode) voltages |
| `src/eda/tools/repair_scenario.py` | `sync_active_case` returns (ok, note); random/inject/bench refuse on board-less active case |
| `tests/test_v118_fixes.py` | 11 new regression tests (all repros above) |

## 4. How to verify

```bash
cd ElectronicsDiagnostic
python -m pytest tests -q            # 1,230 collected · 0 failed (10 pre-existing skips)
python -m pytest tests/test_v118_fixes.py -q    # the 11 new locks
# the original repros:
#   rail check −5V −5        → OK (was: compared against +5V)
#   (on -5V rail) reading -7 → HIGH over-voltage (was: "sagging")
#   rail inject -5V -5       → injection report (was: usage error)
```

Not yet validated on a physical motherboard; verified against SPICE
decks and the BRD2/pcbfix fixtures only.

# EDS v1.1.7 — Independent-Verification Repair Patch

This patch applies to `EDS v1.1.6` (Verification & MVP build). A second,
independent verification round re-ran the shipped scenarios against the
running system and reported 5 reproducible defects and 2 quality issues.
All 7 findings are addressed in this release — the 6 code defects are
fixed, 1 scope finding is re-confirmed as a documented design boundary.

Full test suite: **1,219 tests collected — 1,209 passed, 10 skipped
(pre-existing skips), 0 failed, 0 errors** (two consecutive complete
runs, exit code 0 in both). 15 new regression tests lock the fixes
(`tests/test_v117_fixes.py`).

## 1. Defects fixed

1. **P1 — rail check on NEGATIVE rails** (`board_assist.py`,
   `dbspice/powertree.py`, `built_in_knowledge.py`)
   Repro: `rail check -5V -5V` compared a correct −5 V reading against
   the **+5 V** spec and reported LOW. Root causes, all fixed:
   - `expected_for_net()` extracted the voltage digits and lost the
     sign — the net name `-5V` matched the `+5V` spec by magnitude.
     The sign is now part of the identity: a negative net name only
     matches a negative rail spec, never the positive twin.
   - The tolerance bounds `nominal*(1−tol) … nominal*(1+tol)` invert for
     negative nominals (`lo > hi`), so NO negative rail could ever pass —
     a latent bug that also broke the existing `-3V_LCD` spec. All four
     bound computations are now sign-safe (ordered with `min/max`).
   - Added the common negative rails `-5V` (analog/op-amp) and `-12V`
     (RS-232/amp) to `built_in_knowledge.RAILS`.
   - `rail_voltage()` now parses `-5V`, `PP-5V`, `−5V` → −5.0, so the
     powertree/solver treat negative rails as rails with the right
     nominal voltage.

2. **MCQ — value questions dropped the mode-deciding phrase**
   (`pdfstudy.py`)
   Repro: the text stated two different voltages for "normal mode" and
   "the other mode"; the generated stem used a 6-word subject window
   that cut the qualifying phrase away, leaving two values in the text
   with only one marked correct — an unanswerable question. Fixed by
   re-shaping value questions as CLOZE quotes: the stem now quotes the
   studied sentence with the value masked (`«… در حالت عادی روشن ___
   است …»`), long sentences (>24 words) quote just their clause, and
   clause splitting never cuts a number (`3.3`, `1,000`, `3٫3`).
   Additionally an ambiguity guard refuses a second value question whose
   stem is structurally identical to an existing one but states a
   different value. Bonus: the Persian decimal separator `٫` now
   translates during text cleaning, so `۳٫۳V` produces questions too.

3. **TUI — quoted paths with spaces broke** (`tui.py`)
   Repro: `pdf import "my docs/with space.pdf"` failed in the terminal
   UI while the same quoted path worked on the CLI. The v1.1.6
   CLI-bridge tokenized with `arg.split()`; the CLI itself uses
   `shlex`. The bridge now tokenizes identically (`shlex.split`, POSIX
   rules on POSIX systems, raw split fallback on an unbalanced quote).

4. **repair — the bench stayed on the previous case's board**
   (`tools/repair_scenario.py`)
   Repro: after switching from case 1 to case 2, `repair random` still
   planted faults on case 1's board, and the user had to remember
   `repair load case` by hand. Root cause: the case fallback only fired
   when NOTHING was loaded. Fixed with `sync_active_case()`: the
   round-start commands (`repair random` / `inject` / `bench`) re-sync
   with the ACTIVE case — when the loaded board came from a case and a
   different case is now active, the new case's board is loaded first
   and a note line announces the switch. A raw-file load
   (`repair load <path>`) pins the bench to that file and is never
   hijacked by case switches. Mid-round commands (probe/diagnose/fix)
   intentionally stay on the loaded round; the note tells you which
   case's board the round plays on.

5. **Apply — measurements were recorded twice** (`case_analysis_keyboard_tui.py`)
   Repro: in the keyboard case-analysis flow, re-running Apply inserted
   the same readings again. Symptoms were already deduplicated;
   measurements now are too — a reading is skipped when the case already
   holds the same (name, value, unit) triple, and the status line
   reports `(N duplicates skipped)`. A genuinely new value for the same
   rail is still recorded.

6. **key_points — one sentence listed under 2–3 categories**
   (`pdfstudy.py`)
   The categorizer appended a sentence to EVERY matching category (a
   "… rating is 20 V …" sentence matched both the definition pattern
   `is` and the value pattern), and the "core statements" loop only
   checked against core itself, re-listing sentences other categories
   already had. Now every sentence lands in exactly ONE category
   (priority: warnings > formulas > values > definitions), and the core
   loop skips anything already placed. Safety warnings are never
   demoted, numbered facts no longer disappear into generic definitions.

## 2. Findings re-confirmed as documented boundaries (unchanged by design)

- **Repair game / task manager:** the bench holds ONE shared round; the
  task manager runs stored `$` commands in parallel processes but does
  not give each task its own bench session. `task run` executes a stored
  command with the current user's privileges — review unknown task
  content first.
- **Boardview alone is not a full electrical model:** netlist/SPICE
  decks drive the deep rail/injection checks; signal comparison on a
  rail measures peak-to-peak amplitude and frequency, not the whole
  waveform.
- **Learning system:** placement testing covers the math path; complete
  per-path placement and professional-level practical skill assessment
  remain out of scope.
- **Assistant judgments:** some verdicts use generic thresholds rather
  than per-motherboard-model references; schematic display shows part,
  pads, net and textual path, not a rendered device schematic.
- **PDF pipeline:** extraction does not reconstruct tables, figures,
  formulas or multi-column layout; OCR stays optional and off by
  default; scanned output must be compared against the original page.

## 3. Files changed

| File | Change |
|---|---|
| `src/eda/board_assist.py` | sign-aware `expected_for_net`, ordered tolerance bounds (3 sites) |
| `src/eda/built_in_knowledge.py` | `-5V` / `-12V` specs, sign-safe `_bounds` |
| `src/eda/dbspice/powertree.py` | `rail_voltage` parses negative rail names |
| `src/eda/pdfstudy.py` | cloze value questions, ambiguity guard, `٫` translation, single-category key points |
| `src/eda/tui.py` | shlex tokenization in the CLI-feature bridge |
| `src/eda/case_analysis_keyboard_tui.py` | measurement dedup in `apply_to_case` |
| `src/eda/tools/repair_scenario.py` | `case_id` binding + `sync_active_case()` on random/inject/bench |
| `tests/test_v117_fixes.py` | 15 new regression tests (all listed above) |

## 4. How to verify

```bash
cd ElectronicsDiagnostic
python -m pytest tests -q          # 1,219 collected · 0 failed (10 pre-existing skips)
python -m pytest tests/test_v117_fixes.py -q   # the 15 new locks
# the original repro:
#   case new t1 · case netlist negrail.cir (V1 -5V 0 -5) · rail check -5V -5V  → OK
```

Not yet validated on a physical motherboard; the negative-rail and
case-follow behaviors were verified against SPICE decks and the boardview
fixtures only.

# EDS v1.1.9 — Verification Round-4 Repair Patch

This patch applies to `EDS v1.1.8`. A fourth verification round confirmed
the v1.1.8 fixes (Unicode-minus rail names resolve the negative spec both
ways, −7 V on a −5 V rail reports over-voltage, `rail inject -5V -5`
works, `1,000 mA` → `1000 mA`, summary/key-point exclusion, `repair
random` refuses on a board-less active case, raw-`.brd` placeholder
disclosure) and found 3 remaining defects plus one reporting gap. All
are fixed here with regression tests.

Full test suite: **1,238 tests collected — 1,228 passed, 10 skipped
(pre-existing), 0 failed, 0 errors** (complete run, exit code 0). 8 new
regression tests lock the fixes (`tests/test_v119_fixes.py`).

## 1. Defects fixed

1. **`repair probe` read the previous case's board silently**
   (`tools/repair_scenario.py`, `tools/__init__.py`)
   Repro (round-4 audit, item 4): after loading case 1's round and
   switching to a board-less case 2, `repair random` correctly refused —
   but `repair probe` kept reading case 1's board with no warning.
   Round-start commands (random/inject/bench) still re-sync or refuse as
   in v1.1.8; the READ-ONLY mid-round commands (`probe`, `ohm`, `diode`,
   `scope`, `ac`, `logic`, `compare`, `diagnose`) do not swap the board
   mid-diagnosis, but they now prepend a `⚠ board-ownership` warning
   naming the loaded round's case, the active case, and the switch hint.
   The MUTATING `repair fix` (part replacement) REFUSES outright on an
   ownership mismatch — same class of protection as inject/random.
   Full per-case bench isolation remains a documented scope limit: the
   bench holds ONE round (loaded file or one case's board), never a
   sandbox per case.

2. **MCQ: a reworded same-condition pair slipped through**
   (`pdfstudy.py`)
   Repro: the text stated 5 V and 10 V for the same rail in the same
   working mode across two differently-worded sentences ("ولتاژ ریل اصلی
   در حالت کاری … 5V" vs "در همان حالت کاری، ولتاژ ریل … 10V") and one
   was still marked as the definitive answer. The v1.1.8 exact
   quantity-key match depended on word order. Now:
   - quantities match by word SETS with a ONE-SIDED difference (an extra
     descriptor on one side only, e.g. "ریل اصلی" ≈ "ریل") — a SYMMETRIC
     difference stays a different quantity ("ورودی" vs "خروجی",
     "دیجیتال" vs "آنالوگ" never merge);
   - condition keys are compatible when unqualified (None), equal, or in
     a subset relation ("حالت کاری عادی" ≈ "همان حالت کاری"); a symmetric
     difference ("عادی" vs "استندبای") keeps a mode-qualified pair alive;
   - units must be equal for a conflict.
   Conflicting pairs are dropped ENTIRELY, as in v1.1.8.

3. **MCQ: "0,125 A" was keyed as 125 A** (`pdfstudy.py`)
   The v1.1.8 thousands rule matched `0,125` (group of three) and turned
   it into 125. Thousands numbers never start with 0: the pattern now
   requires a non-zero leading group, so `0,125` → 0.125 A while
   `1,000` → 1000 and `12,500` → 12500 are unchanged.

4. **The summary carried contradictory values silently** (`pdfstudy.py`)
   An extractive summary can quote two sentences that give different
   values for the same quantity under the same condition. `render_notes`
   now runs the same quantity/condition comparison over the summary and
   appends `⚠ the summary mixes CONFLICTING values for the same quantity
   (5 vs 10 V; pX vs pY) — the source pages remain the reference …` when
   a conflict is detected. Extraction itself is unchanged (tables,
   figures, formulas and layout-bound qualifiers remain out of scope).

5. **A negative current on a negative rail was called back-feed**
   (`board_assist.py`)
   Repro: on a −5 V rail with a plain resistive load, the solved model
   current is negative; the program named it "flows back INTO the
   virtual supply" and declared a positive same-magnitude reading a
   "current direction mismatch". The SIGN of a rail current is a
   convention: on a negative rail (or with a series meter placed the
   other way) a negative reading is the normal delivery direction. Now:
   - the model line explains the convention ("on a NEGATIVE rail — the
     sign follows the source polarity (normal delivery direction); the
     magnitude is the draw, not back-feed");
   - a sign flip on a negative rail never triggers the mismatch verdict;
     the output compares MAGNITUDES ("|10.0 mA| matches the model's
     |10.0 mA| — the signs differ, which on this negative rail only
     reflects meter orientation / source convention, not a fault") and a
     magnitude mismatch still diagnoses;
   - on a POSITIVE rail the direction-mismatch warning stays (with a
     note that a reversed series meter also flips the sign), and the
     "backfeeding the bench supply" wording applies to positive rails
     only.

## 2. Confirmed as documented boundaries (unchanged, by design)

- The repair bench keeps ONE round (a loaded file or one case's board) —
  it is not a per-case sandbox; the v1.1.9 ownership warnings make the
  boundary visible instead of silent.
- Education: a step-by-step math path with placement exists; an equally
  adaptive placement for the components / PSU / repair paths and full
  "beginner → professional repairer" coverage evidence remain roadmap
  items, not shipping claims.
- The case assistant works from boardview/netlist extraction: `where D1`
  shows pads, nets, position and connectivity — not the device's
  original schematic; attaching a device model does not create a
  per-motherboard reference library.
- Resistance/diode reference comparison needs a power-off model; diode
  readings depend on probe direction and meter test current; signal
  comparison is Vpp + frequency, not waveform shape; OCR stays off by
  default; tables/figures/formulas are not reconstructed (FIXES_v1.1.6
  through v1.1.9 §2).

## 3. Files changed

| File | Change |
|---|---|
| `src/eda/tools/repair_scenario.py` | `case_ownership_note()` / `case_ownership_block()` |
| `src/eda/tools/__init__.py` | ownership warning on read-only bench commands; `repair fix` refusal |
| `src/eda/pdfstudy.py` | set-based quantity matching, condition compatibility, `0,125` decimal rule, `_summary_conflicts` warning |
| `src/eda/board_assist.py` | sign-aware current interpretation in `rail check` |
| `tests/test_v119_fixes.py` | 8 new regression tests (all repros above) |

## 4. How to verify

```bash
cd ElectronicsDiagnostic
python -m pytest tests -q                    # 0 failed (pre-existing skips only)
python -m pytest tests/test_v119_fixes.py -q # the 8 new locks
# original repros:
#   repair probe R1   (active case != round's case) → ⚠ board-ownership …
#   "هم ۵ و هم ۱۰ ولت" reworded pair → no question claims either value
#   "0,125 A"         → answer 0.125 A (was 125 A)
#   rail check -5V 10ma after inject -5V -5 → sign convention note,
#                                        magnitude verdict — no back-feed
```

Not yet validated on a physical motherboard; verified against SPICE
decks and text fixtures only.

# EDS v1.1.13 — Verification Round-8 Repair Patch

Applies to `EDS v1.1.11`/`v1.1.12` (drop-in on the same tree). Round 8
re-verified the seven request areas and reported four NEW defects, all
fixed and locked here. Full test suite: **1,284 tests collected —
1,274 passed, 10 skipped (pre-existing), 0 failed, 0 errors** (complete
run, exit code 0). 9 new regression tests (`tests/test_v1113_fixes.py`).

## 1. Repair game on the bundled motherboard sample (P1 — crash)

**Repro:** `repair load` on `demo-mnt-reform2-mb30.pcbfix.json` died
with `'list' object has no attribute 'any'` — the game never even
reached fault planting.

**Root cause:** `points_in_polygon_np` (`dbspice/connectivity.py`)
documents a numpy-free fallback ("falls back to the scalar loop") that
returned a bare **list** — while its only caller, `zone_touches`
(pour-zone connectivity), called `.any()` on the result, which only
exists on ndarrays. Pour-heavy boards hit the path (the MNT Reform 2
sample carries 692 copper islands; the training Night-Light board has
none, which is why the game worked there).

**Fix:** the fallback now returns a `_BoolMask` (list subclass with
`.any()`), honoring the same contract as the ndarray path. Verified
with numpy blocked: pour-zone connectivity on a synthetic board
connects a pad inside a zone (net merge) without the crash, and
`repair load` on the MNT sample loads in a numpy-free process.

**End-to-end on the MNT sample (with numpy), actually measured:** load
(≈25 s) → `repair random` (fresh round, hidden fault planted with a
proven golden-vs-faulty effect, e.g. `Net-_D2-K_ 29.437 V → 0.000 V ⚠`)
→ `repair bench` all run. A deterministic round trip also verified:
`repair inject C27 burnt` → bench → `repair fix C27` → bench — the
board returns EXACTLY to its as-shipped state (identical node values),
and the game says so honestly ("the injected fault is cleared but the
board still misbehaves"). Note the demo file itself is a designed
puzzle ("dead 3.3 V rail", difficulty 4): the as-shipped board already
fails the +3V3 objective (C29 solves to 0.639 V vs the healthy-golden
3.300 V), so 2/3 objectives IS its correct starting point — solving the
shipped puzzle (the "crusty" pull-down the hints describe) was not part
of this round's fixes and remains demo content to play through.
**Honest caveat you raised and we keep:** 34 parts carry PLACEHOLDER
values (raw boardview, no BOM) — the loader itself warns "probe results
reflect the placeholders — treat absolute numbers as estimates".
Without values, IC models and per-rail health criteria, the simulation
is a topology-accurate training board, not a claim of equivalence to
the physical motherboard. Performance note: each solve-heavy step on
this board takes tens of seconds to a few minutes (pure-Python
solver) — usable, but far slower than the training board; optimization
was not attempted this round.

## 2. Free speech naming the case's own nets (P2)

**Repro:** with a netlist attached that really contains `CUSTOM_RAIL`,
the sentence "CUSTOM_RAIL is 2 volts" parsed as NO measurement, while
`rail check CUSTOM_RAIL 2` accepted the same rail.

**Root cause:** the conversation's rail-mention finder only knew the
BUILT-IN alias families; it never saw the attached circuit's net names.

**Fix:** `parse_measurements(text, extra_rails=[...])` accepts the
case's net names (netlist or boardview — same pseudo-boundary rules as
built-in aliases; ground/digit-only nets excluded; a span already
claimed by a built-in alias keeps the built-in), and `reply()` passes
`_case_net_names(case_id)`. "CUSTOM_RAIL is 2 volts" now records
CUSTOM_RAIL = 2.0 V (voltage), judges it and lists the parts on the
net — the free-speech path and the `rail check` path finally agree.
Backward compatible: no argument → old behavior.

## 3. The sign belongs to the answer (P2)

**Repro:** a "-5 V" sentence masked as "-___" while the marked answer
was the unsigned "5 V" — the question could not be answered as stated.

**Fix (`_make_value_q`):** a leading `-`/`−`/`–` directly before the
number joins the value when it is a SIGN — the character before it
must not be a digit/decimal ("4.75-5.25 V" stays a range) — so the
mask covers sign+digits (`___`), the correct option is "-5 V", and
`_perturb` now perturbs by MAGNITUDE and keeps the sign (it used to
skip every non-positive candidate, so a negative reading could never
build three distractors). Distractors never cross zero; for positive
values the candidate set is byte-identical to before.

## 4. Percentages seed value questions (P2)

**Repro:** "50%" in a direct generator test produced no numeric
question.

**Root cause:** `_NUM_UNIT` ended in `\b` — a word boundary can never
exist after a NON-word unit character, so "%" never matched at all.

**Fix:** the tail is now a lookahead `(?![A-Za-z0-9])` — same intent
(a unit followed by a letter/digit still refuses partial matches, so
"5" inside "5 Volts" does not match), and "%" matches. "The efficiency
… is 50% …" now yields a value question whose marked answer is
"50 %".

## Confirmed as documented boundaries (round-8 items with no code defect)

- **Education:** the step-wise Duolingo-style infrastructure exists
  (26 lessons across 6 paths, placement, spaced review, XP/badges/
  streaks, repair-case conversion) — but "mastery from any entry level
  in all three domains" is NOT demonstrated by XP and lesson passes;
  applying skills to an UNFAMILIAR board without step-by-step guidance
  remains an open goal, not a feature.
- **Workspaces:** one interactive workbench (single global repair
  session; opening a second lesson replaces the first of its kind).
  `task run` parallelizes explicit commands, not independent
  suspended activities. Unchanged.
- **Case integration:** boardview and netlist are still not merged in
  rail analysis (boardview wins if both are attached); `case html`
  remains an extracted-connections map, not the device's schematic.
- **PDF notes:** extractive by design — quoting a sentence does not
  preserve its row/column context; tables, figures, formulas and layout
  qualifiers are not reconstructed and OCR errors flow through. Read
  notes next to the source pages, especially for reference values and
  warnings.
- **Injection/signal:** worked numbers on simple resistive netlists are
  model results, not board references; diode comparison needs a
  supported passive deck + direction + test current; signal comparison
  needs a `.tran` deck and still compares only Vpp and frequency (not
  waveform shape, DC level or duty cycle).

## Files changed

| File | Change |
|---|---|
| `src/eda/dbspice/connectivity.py` | `_BoolMask` — numpy-free fallback honors the `.any()` contract |
| `src/eda/conversation.py` | `extra_rails` in `parse_measurements`; `_case_net_names`; `reply` passes the case's nets |
| `src/eda/pdfstudy.py` | `_NUM_UNIT` tail lookahead (%-capable); sign joins the masked value + signed answer; `_perturb` keeps the sign |
| `tests/test_v1113_fixes.py` | 9 new regression tests |

## How to verify

```bash
cd ElectronicsDiagnostic
python -m pytest tests -q                       # 0 failed
python -m pytest tests/test_v1113_fixes.py -q   # the 9 new locks
# round-8 repros:
#   repair load vendor/deadboard/public/demos/demo-mnt-reform2-mb30.pcbfix.json
#     → boardview loaded — MNT Reform 2 (also with numpy blocked)
#   case netlist <deck with CUSTOM_RAIL>; then say in the assistant:
#     "CUSTOM_RAIL is 2 volts" → recorded 2.0 V + parts on the net
#   value question from "…reads -5 V…" → stem «…reads ___…», answer "-5 V"
#   value question from "…is 50%…" → answer "50 %"
```

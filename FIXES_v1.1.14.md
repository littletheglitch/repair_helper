# EDS v1.1.14 — Verification Round-9 Repair Patch

Applies to `EDS v1.1.11`–`v1.1.13` (drop-in on the same tree). Round 9
re-verified v1.1.13 (MNT load without the `.any()` crash, the numpy-free
pour-zone path, CUSTOM_RAIL in free speech incl. the Persian equivalent,
selective-page PDF quizzes, the "-5 V" and "50%" fixes) and reported ONE
new defect, fixed and locked here, plus one acceptance requirement.

Full test suite: **1,291 tests collected — 1,281 passed, 10 skipped
(pre-existing), 0 failed, 0 errors (complete run, exit code 0)**.
7 new regression tests (`tests/test_v1114_fixes.py`).

## 1. "VIN-SENSE is 2 volts" registered to the WRONG net (P1)

**Repro (reviewer):** in a netlist where VIN and VIN-SENSE are two
separate nets, the sentence "VIN-SENSE is 2 volts" was recorded as
VIN = 2 V and the assistant warned about a droop on VIN ("expected
19.0 V") — while the explicit `rail check VIN-SENSE 2` picked the
correct net. The wrong registration changes the diagnosis path.

**Root cause:** the rail-mention finder's pseudo word boundary
(`(?<![\w.])alias(?![\w.])`) did not treat `'-'` as an identifier
character, so the built-in "vin" alias fired INSIDE "vin-sense"; the
v1.1.13 extra-rails overlap rule (built-in first) then dropped the
longer full-name mention. Free speech has no such problem for
`CUSTOM_RAIL` because no built-in alias is a substring of it.

**Fix (as the reviewer specified — full name over partial name):**
- the pseudo boundary is now hyphen-aware on BOTH sides
  (`(?<![\w.-])` / `(?![\w.-])`), so no alias fires inside a
  hyphen-joined compound at all;
- mentions from the built-in aliases AND the case's net names are
  merged longest-span-first: a longer exact net name always beats a
  shorter partial match over the same characters.

Verified in one case carrying both nets: "VIN-SENSE is 2 volts" →
VIN-SENSE = 2.0 V (no VIN droop verdict, parts R0/R1 listed);
"VIN is 19.4 volts" → VIN = 19.4; "VIN 19.4 and VIN-SENSE 2" → both,
each on its own net; the Persian equivalent "ولتاژ VIN-SENSE دو ولت
است" → VIN-SENSE = 2.0; `rail check VIN-SENSE 2` unchanged.

## 2. Acceptance path on a named motherboard (reviewer requirement)

`scripts/acceptance_v1114_mnt.py` (in the full-source zip; the logged
run ships as `FIXES_v1.1.14_ACCEPTANCE.log`) runs the complete
repair-game arc on the MNT Reform 2 motherboard following THE SAME net
and THE SAME test point from load through a virtual fault to the
comparison against the healthy board. Result: **ACCEPTANCE PASS** —
all six checks green. Two arcs, one session:

**Arc A — leak on the +5 V objective test point (C35):**
probe C35.1 healthy **5.000 V** → `repair inject C35 leak 1` →
probe C35.1 **4.975 V** (measurable, repeatable sag) →
`repair fix C35` → probe C35.1 **exactly 5.000 V** again; objectives
back to the as-shipped baseline each time. Honest finding: this
synthesized deck feeds +5 V from an (almost) ideal source, so even a
1 Ω leak shifts the point only ~25 mV and never below spec — 50 Ω
moved it just 1 mV. The arc demonstrates same-point before/during/
after measurement against the healthy reading, not a spec violation.

**Arc B — open series feed in the gated 30 V string (L2):**
the board models its inductor L2 (0.02 Ω) as the series feed from
bat1fused into the D2/D29 string. Bench node `Net-_D2-K_` golden
**29.437 V** → `repair inject L2 burnt` → **0.0 V** (collapsed; probe
L2.1 still reads 29.447 V — the source side stays live) →
`repair fix L2` → the SAME node returns to golden (**29.4 V**);
objectives back to the as-shipped baseline. (burnt on D2 itself does
nothing — D2 is the clamp to GND, a parallel part: exactly why the
game's "proven effect" mechanism exists — not every fault moves every
node.)

Standing honest notes (unchanged from v1.1.13): the as-shipped MNT
file is a designed puzzle ("dead 3.3 V rail", difficulty 4) — its
baseline is 2/3 objectives (+3V3/C29 deliberately dead), which the
acceptance path treats as the baseline and does not "fix"; 34 parts
carry PLACEHOLDER values (no BOM) and the loader warns that absolute
numbers are estimates; each solve-heavy step takes tens of seconds to
a couple of minutes (pure-Python solver; the full acceptance run took
~12 minutes wall clock).

## Confirmed as documented boundaries (round-9, unchanged)

- Interactive tasks: `task run` parallelizes explicit commands; there
  is still no independent suspended workbench/lesson you can switch
  between and resume mid-state.
- Case integration: boardview + netlist are not merged in rail
  analysis (boardview wins); `case html` is the extracted-connections
  map, not the device's original schematic.
- PDF notes: extractive with page references; table/figure/formula
  context and OCR errors still require reading next to the source page.
- Simulation/education: signal comparison remains Vpp + frequency
  only; the simulation is not validated against real-board
  measurements; mastery on an unfamiliar board is not yet demonstrated.

## Files changed

| File | Change |
|---|---|
| `src/eda/conversation.py` | hyphen-aware pseudo boundary; longest-span-first merge of built-in + case-net mentions |
| `tests/test_v1114_fixes.py` | 7 new regression tests (VIN/VIN-SENSE coexistence: EN/FA/mixed/reply/finder/rail-check) |
| `scripts/acceptance_v1114_mnt.py` | the motherboard acceptance path (full-source zip) |

## How to verify

```bash
cd ElectronicsDiagnostic
python -m pytest tests -q                        # 1,281 passed, 0 failed
python -m pytest tests/test_v1114_fixes.py -q    # the 7 new locks
# round-9 repro: a case whose netlist has VIN AND VIN-SENSE, then say
#   "VIN-SENSE is 2 volts"  → VIN-SENSE = 2.0 V (NOT VIN, no droop call)
```

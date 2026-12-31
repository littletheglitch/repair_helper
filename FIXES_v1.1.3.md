# EDS v1.1.3 — Fix & Upgrade Report

Addressed the auditor's v1.1.2 findings on raw file support, the learning
catalog's coverage, and the parallel-work interference around placement.

## 1. Raw `.brd` boardviews accepted directly in the repair path

* **New Python importer `src/eda/dbspice/brd.py`** — a faithful port of
  the DEADBOARD web importer (`src/io/brd.ts`), so the SAME raw files the
  web app reads work in the terminal suite:
  * **TopTest / OpenBoardView `.brd`** — plain text (`str_length:` /
    `var_data:` sections) AND the obfuscated stream (magic `23 e2 63 28`,
    byte-rotated bitwise-NOT, decoded exactly like the original).
  * **BRD2** — `BRDOUT/NETS/PARTS/PINS/NAILS` sections, bottom-side
    mirroring (y → maxY − y), through-hole detection, completeness checks
    ("PINS declares 9 entries, found 8" style errors).
* Classification by refdes (R/C/D/F/L/TP/U-Q-Y/J/XW-SL), pad sizing from
  pin geometry, nails → single-sided test points, and a bench supply
  (J_PWR) placed between a likely positive rail and GND — same rules as
  the DEADBOARD importer.
* Integrated in **one pipeline**: `repair load x.brd` (the bench) and
  `case boardview x.brd` (the case assistant) both accept raw boardviews
  now — `trace.load_pcbfix` routes `.brd` through the new parser.
* **Honest about limits**: values are placeholders — every guessed part is
  flagged `valueGuessed` and the load message warns that absolute probe
  numbers are estimates until a BOM refines them.
* `.tvw` (Tebo-ICT binary) and Fritzing `.fz`/`.fzz` are NOT half-parsed:
  `repair load` / `case boardview` give clear guidance to convert them
  with the DEADBOARD web importer (a partial converter would silently
  mis-wire a board).

## 2. Parallel-work interference fixed (placement vs open sessions)

* **`edu place` no longer wipes every open quiz session** — it replaces
  only a previous placement. An open PDF quiz or lesson quiz stays open
  (auditor: "edu place wipes the state of all open quizzes").
* **`pdfquiz answer` no longer touches placement sessions** — its lookup
  excluded only `edu-lesson`, so an open placement could swallow PDF
  answers; it now excludes both edu generators.
* **`edu answer` routes to the most recently OPENED edu session**
  (placement vs lesson), so a placement and a lesson can coexist and each
  answer grades the session the learner last opened.

## 3. Learning catalog: full-difficulty coverage in every domain

* Every one of the 24 lessons now carries a **difficulty level**
  (`beginner` / `intermediate` / `advanced`), shown in `edu courses` —
  each course visibly runs from beginner to advanced.
* **Placement generalized beyond math (auditor: "the placement is only
  for the math path")**: 9 rising bands — 6 math stages plus three
  general-domain bands (components: diodes & BJTs · power: converters ·
  repair: fault isolation). A correct domain band marks that general
  lesson completed; the math bands still pin the step-by-step start
  stage. The result screen reports both.
* All placement answer keys are recomputed/asserted in
  `tests/test_v113_fixes.py`.

## Tests

* New `tests/test_v113_fixes.py` — 10 regression tests: BRD2 and
  TopTest parsing (mirrored fixtures from `brd.test.ts`: sides, nets,
  mirroring, nails, connectivity, J_PWR), truncated-BRD2 errors, raw
  `.brd` through `repair load` (bench + probe) and `case boardview`
  (where/net), honest `.tvw`/`.fz` guidance, placement coexisting with
  an open PDF quiz, answer routing, and catalog levels.
* **Full test suite passes** (the one v1.1.2 placement test was updated
  for the 9-band flow).

## Files changed (v1.1.3)

`src/eda/dbspice/brd.py` (new), `src/eda/tools/trace.py`,
`src/eda/tools/repair_scenario.py`, `src/eda/board_assist.py`,
`src/eda/pdfstudy.py`, `src/eda/edu.py`,
`tests/test_v113_fixes.py` (new), `tests/test_v112_fixes.py`.

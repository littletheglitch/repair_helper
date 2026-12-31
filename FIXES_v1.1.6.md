# EDS v1.1.6 — Verification & Repair Patch

This patch applies to `EDS_MultiScreen_v1.1.5_REPAIR_PATCH`. It verifies the
received 7-point feature analysis against the actual source code, fixes 4 real
defects found during verification, and closes the genuine remaining gaps with
MVP code in the package's existing CLI/TUI style (English). The full test suite
passes: **1,204 tests collected, 0 failures** (21 new regression tests added).

## 1. What the verification found (7-point analysis vs. reality)

| # | Claim | Verdict | Reality |
|---|-------|---------|---------|
| 1 | Random fault engine missing from host UI | PARTIAL | `repair random` (tools/repair_scenario.py) exists, 43 tests lock it; only the one-step path from a case was missing → added |
| 2 | Duolingo-like learning system | TRUE | `edu.py`: XP ledger, streaks, levels, badges, placement, lesson MCQs (1,556 lines) |
| 3 | Keyboard case analysis works, no chat | PARTIAL | Screen wired; `conversation.py` is the free-text engine. But 3 real bugs found (see §2) |
| 4 | No parallel task manager | FALSE | `taskmgr.py` + `task board` exist on CLI and TUI. Concurrent execution was missing → added |
| 5/6 | PDF→MCQ pipeline missing from host screens | PARTIAL | `pdfstudy.py` does page-range MCQs + extractive notes (seeded, anti-hallucination). TUI could not reach it → bridged |
| 7 | Rail inject real, scope/signal missing | PARTIAL | `rail inject` / `rail check` / `rail signal` all real (dbspice MNA solve). TUI-hidden → bridged. ngspice sweep stubs are a documented pre-existing boundary |

## 2. Defects fixed

1. **Persian parser loses the reading after a comma** (`conversation.py`)
   `"آداپتور رو زدم، ۱۹ ولت اومد ولی ۵ ولت استندبای صفره"` recorded only
   `+5VALW=0`; the `VIN=19` reading was truncated at the comma. Fixed with a
   guarded window extension (unit-tied values or dead wording only; unit-less
   numbers in the next clause are still refused). 2 previously failing tests
   now pass.
2. **`apply_to_case()` was a silent no-op** (`case_analysis_keyboard_tui.py`)
   The ACTIONS→Apply path returned success but stored nothing (`pass` stubs).
   Now records judged measurements + new symptoms (deduplicated), returns counts.
3. **Enter ignored the selected action** (`case_analysis_keyboard_tui.py`)
   Enter always applied regardless of the highlighted entry. Now
   `run_selected_action()` executes the selection (apply / clear / search /
   record measurement / diagnose) and shows captured output.
4. **Graded reviews stayed due forever** (`learning_system/spaced_review.py`)
   `due_now()` filtered by due date before collapsing to the latest version,
   so a graded item's superseded row re-appeared as due every day. Now
   collapse-latest-then-filter in `due_now()` and `upcoming()`.

## 3. MVP additions

| Gap | What was added |
|-----|----------------|
| B1 | `repair random` auto-loads the **active case's** attached board — the fault game plays on your own board in one command |
| B2 | New **BOARD** section in the keyboard case-analysis screen (Tab cycle): attached board title, parts/nets, rail list with expected voltages, attach hints |
| B3 | TUI dispatch bridge: `pdf`, `pdfquiz`, `task`, `rail` now work in the TUI (same handlers as the CLI) |
| B4 | **Parallel task executor** (`taskrunner.py` + `task run [--jobs N] [--timeout S] [--dry]`): tasks carrying a `$ <command>` line run concurrently in subprocesses; outcomes (rc, duration, output tail) are written to task notes; tasks move to done/blocked |
| B5 | **Campus review XP loop** (`edu review [list]` / `edu review <0-5> <skill>`): due spaced reviews feed the XP economy (5 XP pass, 1 XP fail) |

## 4. Files changed

```
src/eda/conversation.py                  defect 1
src/eda/case_analysis_keyboard_tui.py    defects 2+3, BOARD section (B2)
src/eda/learning_system/spaced_review.py defect 4
src/eda/tools/repair_scenario.py         B1
src/eda/tui.py                           B3 (dispatch bridge)
src/eda/cli.py                           B4 (task run) + B5 (edu review)
src/eda/taskrunner.py                    NEW — parallel executor (B4)
tests/test_v116_fixes.py                 NEW — 21 regression tests
```

## 5. How to apply

Copy the changed files over your v1.1.5 tree (paths above), or replace the
whole `ElectronicsDiagnostic` directory with the one in this patch. Then:

```bash
python -m pytest tests            # expect: 1204 passed / skipped, 0 failed
python -m eda help                # CLI surface unchanged + new subcommands
```

No schema migration is needed; the patch uses the existing tables and APIs.

## 6. Command quick reference (new surface)

```
repair random [1-5] [--seed K]              fault game on the active case board
rail list | rail inject <net> <volts>       rail analysis (TUI now too)
rail check <net> <reading>                  compare bench reading to the model
rail signal <node> <Vpp> <Hz>               compare observed signal to the model
pdf add <file.pdf>                          import (OCR for scanned pages)
pdf notes <doc> --pages 12-40               extractive notes for the range
pdfquiz make <doc> --pages 12-40 -n 10      page-range MCQs (seeded)
task note <id> '$ <command>'                attach an executable command
task run [--jobs N] [--timeout S] [--dry]   parallel execution
task board                                  cross-feature dashboard
edu review [list]                           due spaced reviews
edu review <0-5> <skill>                    grade a review, earn XP
```

## 7. Remaining documented boundaries (unchanged, by design)

- `engines/spice.py` dc_sweep/transient/ac remain NOT_APPLICABLE stubs
  (KNOWN_ISSUES.md #4). `dbspice` (native solver) handles .op/.dc/.tran.
- Bench supply is modelled as a single series impedance; no calibration flow.
- OCR caps scanned PDFs at 20 pages by default.
- No mandatory LLM: the deterministic engine stays authoritative.

See `EDS_v1.1.6_Verification_and_MVP_Report.docx` for the full technical
report (evidence, architecture, roadmap).

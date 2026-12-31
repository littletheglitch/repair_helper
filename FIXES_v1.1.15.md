# EDS v1.1.15 — Round-10 Audit: Wrong-Result & Data-Loss Prevention

Applies to `EDS v1.1.11`–`v1.1.14` (drop-in on the same tree). This
round implements the reviewer's two priority lists. Full suite:
**1,328 tests collected — 1,318 passed, 10 skipped (pre-existing),
0 failed, 0 errors (complete independent run, exit code 0)**. New
regression file: `tests/test_v1115_fixes.py`
(35 locks). The Persian FA→EN test corpora were converted to English
twins so every historical behavior stays tested.

## Priority 1 — prevent wrong results and data loss

**1. Persian processing DISABLED (product decision).** The whole
Persian parsing layer was REMOVED from the conversation path — digits
۰-۹, word-numbers ("دو"), Persian rail/symptom/unit aliases, bilingual
replies — not just gated at one entry point, because a half-parse is
exactly how a wrong reading gets recorded. Any input with Arabic
script is refused with an English message (`PERSIAN_NOT_SUPPORTED`)
and NOTHING is recorded (verified: 0 rows, 0 symptoms). Wired into:
`conversation.reply/parse_measurements/parse_observations`,
`text_analyzer.analyze`, `symptom_parser.parse`, TUI `/c` + intake
wizard, structured `measure` (existing), `documents.import_file`
(mostly-Persian PDF rejected, file NOT stored), `pdfstudy.make_quiz`
and `pdf notes` (Persian range → English refusal). Persian PDF digits
are no longer silently translated to ASCII in `_clean`.

**2. Measurements register ONLY on an exact, unique net.** The v1.1.14
longest-span merge stays; NEW: a span matching TWO different case
nets is AMBIGUOUS — dropped from the measurement list and surfaced as
an explicit ask (`AMBIGUOUS NET 'x' — matches N nets: … Nothing
recorded; name the net exactly`). No nearest/closest net is ever
picked (no such fallback exists; the ambiguity guard makes it
impossible). Unknown rail → "Not recorded: 'X' is not a known rail…"
+ `rail list` hint. The English VIN/VIN-SENSE regression tests stay
green.

**3. No confident diagnosis without evidence.** Measured value /
reference / assumption are kept apart: a net with no valid reference
reports **"Unknown: no valid reference for this net on this board.
Recorded as measured; attach a spec/datasheet or a healthy-board
reading to compare."** The old always-Persian "spec نیست" line is
gone. The cause ranking is now printed as *"Candidate cause
(heuristic ranking of the recorded evidence — not a probability)"*
— the unsupported "35%" percentage is removed.

**4. Simulation kept apart from real measurement.** Every bench output
carries the footer: "SIMULATED bench model — not a measurement of
your physical board" + (when applicable) "⚠ PLACEHOLDER part values
present (no BOM): absolute numbers are estimates" + "returning to the
baseline here does NOT certify the real board is healthy". `probe`
appends the PLACEHOLDER note + SIMULATED label per reading;
`compare` labels golden-vs-faulty as the all-healthy model of the SAME
board. A NON-CONVERGED solve prints NO numbers: bench marks node
values "NOT valid readings", and probe/compare/check refuse with the
reason (hard-short clue) instead of plausible-looking values.

**5. Result source is named; conflicts are surfaced.** `rail check`
prints "source: boardview attachment" / "source: netlist attachment".
When BOTH are attached the boardview wins (physical geometry) but the
choice is ANNOUNCED: "NOTE: both a boardview and a SPICE netlist are
attached — results below come from the BOARDVIEW; the netlist is not
merged" — plus a CONFLICT CHECK that NAMES the nets existing in only
one source (e.g. netlist-only VIN/VIN-SENSE) and states that netlist
-only nets cannot be measured from the chosen source. No silent pick.

**6. No confident quiz/summary from incomplete English PDFs.** New
quality gates in `make_quiz`: every question MUST carry a page
citation AND a textual answer witness (else dropped, never stored);
sentences deferring to tables/figures/equations ("see table 3",
"as shown in fig. 2") are excluded from every pool; pages that look
like unreadable OCR (garbage-ratio / single-character-ratio) are
excluded. If fewer questions than requested are built, the existing
explicit announcement stays ("Only N distinct questions could be
generated (requested M)"). Zero verifiable questions → clear error
instead of a sparse quiz. Sign/unit preservation ("-5 V", "50%")
regressions stay green.

**7. Atomic saves, single-transaction dependent writes.** New
`config.atomic_write_text` (temp file + fsync + os.replace) now
backs `save_settings` and `app_state.json` — a crash can never leave
a torn JSON. New `database.transaction()` context manager: inside
it, all `execute()` calls share ONE transaction (rollback on
exception, commit once on success). `documents.import_file` (row +
ALL chunks + timeline) and `pdfstudy.make_quiz` (set + ALL
questions) now run inside it; a failed import also removes the
orphaned Documents/ copy and reports "Import failed, nothing was
saved".

**8. Backup + verified restore.** `migrations.backup()` is now
SQLite-CONSISTENT: `PRAGMA wal_checkpoint(TRUNCATE)` +
`Connection.backup()` (the old raw `copy2` of the live WAL-mode file
could be inconsistent). It writes a single .zip archive published
atomically, carrying the DB **plus** Documents/, Reports/ and
Config/settings.json + app_state.json. `migrations.restore()` stages
everything, swaps the DB atomically, restores the folders/state, and
runs init + migrate + `integrity_check` BEFORE reporting ok — on
failure the previous data is untouched. New CLI: `db restore <zip>`
(prints "integrity check OK"); `db backup` output explains the
archive. Round-trip regression: the archived DB really contains the
case, its measurements and the imported doc; restore succeeds.

**9. Crash & full-disk tested.** Regression simulates a crash
mid-import (monkeypatched `database.execute` explodes inside the
chunk loop): NOTHING is saved — 0 document rows, no orphan chunks,
orphaned copy removed, message says so. `atomic_write_text` leaves
no `.tmp` residue (torn-settings test) — and a FAILED write (disk
full at the replace) removes the temp file and keeps the previous
file. ENOSPC locks: settings save with `os.replace` raising OSError
(28) keeps the OLD settings.json and leaves no temp artifact; a DB
insert failing with ENOSPC inside a transaction rolls back to the
pre-existing state. The 2-11 lock covers "missing OCR binary
disables only OCR — import still works".

## Priority 2 — the offline app never hangs mid-work

**10-11. Heavy operations are trackable and cancellable (was the
round's main gap — now implemented).** New `eda/jobs.py`: a job has an
id, progress notes, a cooperative cancel flag and an optional
deadline; ONE running heavy job per case (a second is refused in
English). The solver checks the hook at EVERY Newton iteration
(`dbspice/engine.py` cancel_check; plumbed through `solver.solve_board`
and every DMM solve in `dmm.py`), so a cancel/timeout abandons the
solve promptly and NOTHING is written — bench solves are assigned only
after BOTH complete, and imports check cancel right BEFORE their
transaction (an abandoned import leaves no row and no stored copy).
CLI: `repair bench --job` / `--timeout N`, `repair random --job` /
`--timeout N`, `add-file --job <paths>`, `task jobs`, `task cancel
<id>`; a cancelled/timed-out job reports "nothing was written".
Dependency-missing behavior keeps the existing convention (precise
English "what's missing / what still works" notes: tesseract,
ngspice, FTS5, llama.cpp; verified by the 2-11 regression lock).

**12. Corrupt/unsupported files rejected without hanging.**
Boardview with 0 components or 0 nets → "REJECTED: '<path>' is an
incomplete boardview — <reason>. Nothing was attached…". Netlist
with zero elements → "REJECTED: '<path>' contains no circuit
elements…". Encrypted PDF → dedicated "the PDF is
password-protected/encrypted — remove the password and re-export"
instead of a generic failure, and the CLI prints "REJECTED: <file>
— <reason>" (never "Imported #N") for failed imports. Each message
names the file and the reason in English.

**13. Concurrent writes to one case are serialized.** New
`case_management.case_lock(case_id)` (per-case RLock, context
manager). Two writers on the SAME case can no longer erase each
other's rows mid-flight; different cases stay concurrent. Lock
covered by an 8-thread regression.

**14. Offline end-to-end test — RUN, result OFFLINE PASS.**
`scripts/offline_final_v1115.py` runs TWO SEPARATE interpreter
processes on this machine with no network: phase A opens a case with
own files (VIN netlist), imports a generated English 2-page PDF,
records the English measurement "VIN is 19.4 volts" in free speech,
builds the quiz, runs the repair scenario (load + bench on the
training board), takes a `db backup`, and proves Persian input is
refused with ZERO store changes; phase B (the "program closed") reopens
the SAME app directory — case, measurement, document and quiz all
survive — Persian is STILL refused and changes nothing, then
`db restore` runs and the same data is re-verified after the restore.
Log shipped as `FIXES_v1.1.15_OFFLINE.log`.

## Known gaps (honest notes)

- Job progress is stage-level for imports (per file / per stage, not
  per PDF page — the extraction itself is one library call) and
  iteration-level for solves; `case_lock` serializes writes made
  THROUGH it, and the CLI conversation path does not yet acquire the
  lock around every mutation (the regression lock proves the
  primitive; full call-site adoption is follow-up).
- The boundaries from earlier rounds stand (no multi-workbench
  sessions, boardview+netlist not merged in analysis, extractive PDF
  summaries, Vpp+frequency signal comparison).
- Restore re-reads Documents/ text files via utf-8; binary
  attachments (if any were imported as images) restore by row path
  only if the file still exists at its original absolute path
  (boardview/netlist attachments store the original path, not a
  copy — unchanged from before).

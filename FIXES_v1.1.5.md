# EDS v1.1.5 — Fix & Upgrade Report

Both of the auditor's v1.1.4 release blockers are fixed: the rail
injection could run on the WRONG net (number-based matching), and a
session reopened within the same second was still answered wrong.

## 1. STRICT rail selection (release priority)

**The finding:** on a deck that has a net `IO3` but no `3V` rail,
`rail inject 3V 3` ran the simulation on `IO3`. Rejecting
multi-candidate matches was not enough — the number-canonicalization
tier lifted the "3" out of "IO3", produced a SINGLE (wrong) candidate,
and the injection ran. Diagnosis-changing commands must not match by
shared number.

**The fix (exactly as recommended):**
* `rail inject` and `rail check` accept **exact net names only**
  (case-insensitive; the compact tier that only ignores
  spaces/underscores stays). Anything else is rejected with
  `'3V' is not an exact net name on this board. … See 'rail list' and
  retry with the full net name.`
* The canonicalization tier itself is now number-strict for the
  display lookups that still use it (`rail <name>`, `net <name>`): the
  digits must be glued to a V (`3v3` → `3v`), never lifted from
  anywhere in a name (`io3` stays `io3`), so `net 3V` no longer shows
  IO3's parts either.
* Exact names keep working in every case, including case-insensitive
  (`io3` → `IO3`).

## 2. Session open order: `open_seq` (schema v7)

**The finding:** with a frozen clock, `lesson → placement → same
lesson reopened → answer` graded the PLACEMENT. The v1.1.4
`ORDER BY rowid` tie-break was a no-op: `quiz_state.set_id` is
`INTEGER PRIMARY KEY`, which in SQLite is an ALIAS for the rowid — so
the "open order" was really set_id order.

**The fix (as recommended):** every session open now records a fresh
sequence number — `quiz_state.open_seq` (migration v7,
`SCHEMA_VERSION` 7), `max(open_seq)+1` at each open in `edu lesson`,
`edu place` and `pdfquiz start`. `edu answer` orders by
`started_at DESC, open_seq DESC`, so the session opened LAST is always
the one graded, frozen clock included, and a reopened session
outranks everything opened before it.

## Tests

* New `tests/test_v115_fixes.py` — 9 regression tests: `inject 3V` on
  the IO3 deck rejected, `check 3V` rejected, `net 3V` no cross-match,
  exact + case-insensitive names still work, compact-tier ambiguity
  still rejected, and three frozen-clock routing tests (lesson
  reopened last is graded, placement reopened last is graded, plain
  same-second order), plus open_seq recorded for PDF quizzes.
* **Full test suite passes** (all files, 100%) — including every
  earlier v1.1.2–v1.1.4 regression test.

## Files changed (v1.1.5)

`src/eda/board_assist.py` (strict `_resolve_net`/`_fuzzy_net_candidates`,
number-strict canon tier, inject/check call sites),
`src/eda/edu.py` (`next_open_seq`, open_seq in both session inserts,
answer ordering), `src/eda/pdfstudy.py` (open_seq on quiz start),
`src/eda/migrations.py` (v7, SCHEMA_VERSION 7),
`tests/test_v115_fixes.py` (new).

# EDS v1.1.4 — Fix & Upgrade Report

Addressed the auditor's v1.1.3 findings: the reverse-direction session
interference and the rail-injection issues, plus the suggested
extracted-connections HTML view.

## 1. Session isolation completed (both directions)

* **`pdfquiz start` no longer closes an open placement** — it excluded
  only `edu-lesson`; the placement's `edu-placement` generator was
  still being wiped when the PDF quiz opened AFTER it (the auditor's
  reverse-order repro). Both edu generators are now excluded; a PDF
  quiz replaces only a previous PDF quiz.
* **`pdfquiz stop` is scoped**: it closes only the open PDF-quiz
  session(s) and says which ones; lesson and placement sessions stay
  open (before, `stop` closed everything except lessons).
* **Deterministic `edu answer` routing on same-second ties**: the
  routing ordered by `started_at` (second resolution), so a lesson and
  a placement opened within one second could answer the wrong session.
  Ordering is now `started_at DESC, rowid DESC` — the session opened
  LAST always wins, ties included.

## 2. Rail injection — model versioning, ambiguity, zero current

* **Injections are bound to the exact circuit** (`model_hash`, a
  SHA-1 of the netlist text / serialized board, stored with every
  injection row + schema v6 migration). After swapping the netlist,
  `rail check` refuses the stale comparison with "SKIPPED — the
  attached circuit changed … re-run rail inject" instead of silently
  comparing against the old model.
* **Ambiguous rail names are rejected, never auto-picked.** The canon
  tier is loose (`IO3` also canonicalizes to `3v`), so the old
  `cands[0]` pick could silently inject on the wrong rail.
  `rail inject/check/report` and `net` now print "AMBIGUOUS NET — N
  nets match: … name one explicitly". The chat `enrich` decoration is
  ambiguity-safe too: an ambiguous name only resolves when exactly one
  candidate is a power-tree source output, else the line stays silent.
* **Near-zero current is an observation, not a verdict.** A healthy
  circuit could read "open path downstream — find the break" from the
  injection source's net-zero current. Now:
  * a rail already fed by its own source gets the source-sharing note
    ("near-zero BENCH current is source-vs-source sharing, not an open
    path — isolate the rail first") — detected on netlist decks too,
    not only boardviews;
  * otherwise near-zero draw reads "an OBSERVATION, not a diagnosis —
    possible causes: light/standby load, gated enable, or an open
    path; probe downstream nets / PGOOD to tell them apart";
  * `rail check … current` says the same instead of asserting an open
    path.

## 3. Extracted-connections HTML view (`case html [out.html]`)

The auditor's suggested next step, named exactly as they asked:
"**EXTRACTED CONNECTIONS**", never "schematic" — the page header says
it is derived from the attached file and is *not* the device's
original schematic.

* Self-contained HTML (no build, inline CSS/JS): SVG board map with
  parts at true coordinates, pads colored by net, top/bottom layer
  buttons, vias/test points.
* Click a part → pin-by-pin connections (pad, net, who else is on the
  net); click a net chip → every part on it highlighted on the board;
  search filters the part table (ref / kind / net) and the net list.
* Guessed placeholder values are flagged "guess — no BOM" in the popup
  and the table.
* Responsive (viewport meta, flex wrap, `overflow-x` table container,
  no horizontal overflow at 375 px) — verified in a headless browser
  along with the click interactions and zero JS errors.
* Works for both input kinds: boardview AND attached SPICE netlist.
* Default output: `Reports/case<N>_connections.html`, or pass a path.

## Tests

* New `tests/test_v114_fixes.py` — 15 regression tests: both session
  orders, `pdfquiz stop` scoping, same-second ties in both orders,
  netlist-swap refusal + re-inject recovery, self-fed rail
  (source-sharing), light-load near-zero (observation), check-current
  phrasing, ambiguous rejection across all four commands, and the
  HTML view (markers, embedded data, cli command, netlist source).
* One v1.1.3 test updated to the new deterministic last-opened rule;
  schema-version tests updated for migration v6; a missing `json`
  import in board_assist (masked by a `try/except`) fixed.
* **Full test suite passes** (all files, 100%).

## Files changed (v1.1.4)

`src/eda/board_assist.py` (model_hash, _resolve_net, stiff/zero-current,
enrich), `src/eda/connections_html.py` (new), `src/eda/cli.py`
(pdfquiz stop scope, case html), `src/eda/pdfstudy.py` (start scope),
`src/eda/edu.py` (rowid tie-break), `src/eda/migrations.py` (v6,
SCHEMA_VERSION 6), `tests/test_v114_fixes.py` (new),
`tests/test_v113_fixes.py` (updated to the new rule).

"""v1.1.5 regression tests — the auditor's two release blockers.

1. STRICT rail selection: `rail inject` / `rail check` accept exact net
   names only (case-insensitive). On a deck that has 'IO3' but no '3V'
   rail, `rail inject 3V 3` must NOT run the simulation on IO3 — v1.1.4
   resolved it there via number-canonicalization even though only ONE
   candidate came back. Display lookups (`net`) must not cross-match on
   a shared digit either.
2. open_seq: a fresh sequence number on every session open. The v1.1.4
   rowid tie-break was a no-op — set_id is INTEGER PRIMARY KEY, an
   alias for the rowid — so `lesson → placement → SAME lesson reopened
   → answer` (all within one frozen second) graded the placement. The
   session opened LAST must always be graded.
"""
from __future__ import annotations

from pathlib import Path

from eda import board_assist as BA
from eda import case_management as CM
from eda import database
from eda import edu as EDU
from eda.cli import dispatch


def _open_cursors():
    return {r["g"]: int(r["c"]) for r in database.query_all(
        "SELECT quiz_sets.generator AS g, quiz_state.cursor AS c FROM "
        "quiz_state JOIN quiz_sets ON quiz_sets.id = quiz_state.set_id")}


def _netlist_case(tmp_path, name, deck):
    c = CM.create_case(name)
    CM.set_active_case(c.id)
    p = tmp_path / f"{name}.cir"
    p.write_text(deck, encoding="utf-8")
    assert "SPICE netlist attached" in BA.attach_netlist(c.id, str(p))
    return c


# ---------------------------------------------------------------------------
# 1. strict rail selection — the auditor's 3V / IO3 deck
# ---------------------------------------------------------------------------

IO3_DECK = """IO3 deck — has IO3, no 3V rail
V1 N1 0 DC 5
R1 N1 IO3 1k
R2 IO3 0 2k
"""


def test_inject_rejects_number_fuzzy_match(tmp_app, tmp_path):
    c = _netlist_case(tmp_path, "io3", IO3_DECK)
    out = BA.inject(c.id, "3V", 3.0)
    assert "not an exact net name" in out, \
        "3V must NOT resolve to IO3 — the injection ran on the wrong net"
    assert "rail list" in out


def test_check_rejects_number_fuzzy_match(tmp_app, tmp_path):
    c = _netlist_case(tmp_path, "io3c", IO3_DECK)
    out = BA.check(c.id, "3V", 3.0, "voltage")
    assert "not an exact net name" in out


def test_display_lookup_does_not_cross_match_on_digits(tmp_app, tmp_path):
    c = _netlist_case(tmp_path, "io3n", IO3_DECK)
    out = BA.net(c.id, "3V")
    assert "No net '3V'" in out, \
        "the canon tier must not lift a number from anywhere in a name"


def test_exact_and_case_insensitive_names_still_work(tmp_app, tmp_path):
    c = _netlist_case(tmp_path, "io3x", IO3_DECK)
    out = BA.inject(c.id, "IO3", 3.0)
    assert "SPICE INJECTION" in out
    out = BA.inject(c.id, "io3", 3.0)      # case-insensitive exact
    assert "SPICE INJECTION" in out
    out = BA.check(c.id, "io3", 3.0, "voltage")
    assert "RAIL CHECK" in out


def test_ambiguity_still_rejected(tmp_app, tmp_path):
    c = _netlist_case(tmp_path, "amb", (
        "Ambiguity deck\nV1 N1 0 DC 5\nR1 N1 OUT_A 1k\nR2 OUT_A 0 1k\n"
        "R3 N1 OUTA 2k\nR4 OUTA 0 2k\n"))
    out = BA.inject(c.id, "OUT_A", 5.0)   # exact — no ambiguity
    assert "SPICE INJECTION" in out
    out = BA.inject(c.id, "Out A", 5.0)   # …but the compact tier sees 2
    assert "AMBIGUOUS" in out


# ---------------------------------------------------------------------------
# 2. open_seq — deterministic routing with a frozen clock
# ---------------------------------------------------------------------------

def test_same_lesson_reopened_last_is_graded(tmp_app, monkeypatch):
    monkeypatch.setattr(database, "now_iso",
                        lambda: "2026-12-07 10:00:00")
    EDU.lesson_start("math_units")
    EDU.place_start()
    EDU.lesson_start("math_units")   # SAME lesson, reopened in the same second
    seqs = {r["g"]: int(r["s"]) for r in database.query_all(
        "SELECT quiz_sets.generator AS g, quiz_state.open_seq AS s FROM "
        "quiz_state JOIN quiz_sets ON quiz_sets.id = quiz_state.set_id")}
    assert seqs["edu-lesson"] > seqs["edu-placement"], \
        "the reopened lesson must carry the higher open_seq"
    EDU.answer(2)
    cursors = _open_cursors()
    assert cursors.get("edu-lesson") == 1, \
        "the auditor's repro: the answer must grade the reopened lesson"
    assert cursors.get("edu-placement") == 0


def test_same_placement_reopened_last_is_graded(tmp_app, monkeypatch):
    monkeypatch.setattr(database, "now_iso",
                        lambda: "2026-12-07 10:00:00")
    EDU.place_start()
    EDU.lesson_start("math_units")
    EDU.place_start()                 # placement reopened — now the last one
    EDU.answer(2)
    cursors = _open_cursors()
    assert cursors.get("edu-placement") == 1
    assert cursors.get("edu-lesson") == 0


def test_frozen_clock_simple_order(tmp_app, monkeypatch):
    monkeypatch.setattr(database, "now_iso",
                        lambda: "2026-12-07 10:00:00")
    EDU.place_start()
    EDU.lesson_start("math_units")
    EDU.answer(2)
    cursors = _open_cursors()
    assert cursors.get("edu-lesson") == 1
    assert cursors.get("edu-placement") == 0


def test_open_seq_recorded_for_pdf_quiz(tmp_app, monkeypatch):
    monkeypatch.setattr(database, "now_iso",
                        lambda: "2026-12-07 10:00:00")
    from eda import documents as D
    from eda import pdfstudy as PS
    pdf = (Path(__file__).resolve().parents[1] / "sample_documents"
           / "sample_charger_ic.pdf")
    doc = PS.find_pdf_doc(str(D.import_file(pdf).doc_id))
    sid, _ = PS.make_quiz(doc, 1, 1, 4, seed="v115")
    PS.start(sid)
    row = database.query_one(
        "SELECT open_seq FROM quiz_state WHERE set_id=?", (sid,))
    assert int(row["open_seq"]) >= 1

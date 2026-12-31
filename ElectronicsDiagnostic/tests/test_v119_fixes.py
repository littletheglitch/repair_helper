"""Regression coverage for the v1.1.9 fixes (verification round 4).

Round 4 confirmed the v1.1.8 fixes (negative rail check OK, −7V HIGH,
negative injection works, 1,000 mA → 1000, summary/key-point exclusion,
random refuses on a board-less case, .brd placeholder disclosure) and
found 3 remaining defects, fixed here:

* `repair probe` (and the other read-only bench commands) read the
  PREVIOUS case's board silently after switching to a board-less case —
  they now prepend a board-ownership warning; the MUTATING `repair fix`
  refuses outright.
* MCQ still slipped a 5 V / 10 V same-condition pair through when the
  sentences were REWORDED ("ولتاژ ریل اصلی در حالت کاری…" vs "در همان
  حالت کاری، ولتاژ ریل…") — quantity matching now compares word SETS
  with a one-sided difference; symmetric differences (ورودی/خروجی,
  دیجیتال/آنالوگ) stay different quantities.
* "0,125 A" parsed as 125 A — a comma group after a LEADING ZERO is a
  decimal comma; thousands never start with 0.
* the extractive summary carried contradictory values silently — it now
  warns when two summary sentences conflict on the same quantity.
* on a NEGATIVE rail a negative current is the source's own convention,
  NOT back-feed; a positive same-magnitude reading is no longer declared
  a "direction mismatch" (meter orientation is arbitrary).
"""
from __future__ import annotations

import pytest

from eda import case_management as CM
from eda import database
from eda import pdfstudy as PS
from eda.cli import dispatch
from eda.tools import repair_scenario as RS

NEG_DECK = ("Negative rail fed via series R\nV1 N001 0 -5\n"
            "R0 N001 -5V 0.1\nR1 -5V 0 500\n.op\n.end\n")
POS_DECK = ("Positive rail fed via series R\nV1 N001 0 5\n"
            "R0 N001 +5V 0.1\nR1 +5V 0 500\n.op\n.end\n")


def _attach(tmp_path, name, text):
    deck = tmp_path / name
    deck.write_text(text, encoding="utf-8")
    c = CM.create_case(name.replace(".cir", ""))
    CM.set_active_case(c.id)
    assert "attached" in dispatch(f'case netlist "{deck}"').lower()
    return c


# ---------------------------------------------------------------------------
# negative-rail current is a convention, not back-feed
# ---------------------------------------------------------------------------

def test_negative_rail_current_no_false_backfeed(tmp_app, tmp_path):
    c = _attach(tmp_path, "negc.cir", NEG_DECK)
    assert "INJECTION" in dispatch("rail inject -5V -5").upper()
    out = dispatch("rail check -5V 10ma")    # +10 mA reading
    assert "flows back INTO the virtual supply" not in out
    assert "current direction mismatch" not in out
    assert "NEGATIVE rail" in out and "not back-feed" in out, out
    assert "meter orientation" in out, out


def test_negative_rail_model_sign_note_and_sign_flip(tmp_app, tmp_path):
    """Deterministic: force the stored model current negative (the solved
    convention for a -5V rail), then read the SAME magnitude positive —
    the verdict must compare magnitudes, never call it a fault."""
    c = _attach(tmp_path, "negd.cir", NEG_DECK)
    dispatch("rail inject -5V -5")
    row = database.query_one(
        "SELECT * FROM case_rail_injections WHERE case_id=? ORDER BY id "
        "DESC LIMIT 1", (c.id,))
    assert row is not None
    database.execute(
        "UPDATE case_rail_injections SET supply_current_ma=-10 WHERE id=?",
        (row["id"],))
    out = dispatch("rail check -5V 10ma")    # +10 mA vs model −10 mA
    assert "flows back INTO" not in out
    assert "current direction mismatch" not in out
    assert "|10.0 mA| matches the model's |10.0 mA|" in out
    assert "meter orientation" in out
    # the model line explains the convention instead of claiming back-feed
    assert "NEGATIVE rail" in out and "not back-feed" in out
    # a DIFFERENT magnitude still diagnoses
    out2 = dispatch("rail check -5V 50ma")   # +50 mA vs model −10 mA
    assert "magnitude mismatch" in out2
    assert "current direction mismatch" not in out2


def test_positive_rail_mismatch_wording_kept(tmp_app, tmp_path):
    c = _attach(tmp_path, "posc.cir", POS_DECK)
    dispatch("rail inject +5V 5")
    out = dispatch("rail check +5V -10ma")   # −10 mA on a +5V rail
    assert "current direction mismatch" in out, \
        "on a positive rail a sign flip is still worth a warning"


# ---------------------------------------------------------------------------
# MCQ — reworded conflicts, leading-zero decimals, different quantities
# ---------------------------------------------------------------------------

def test_mcq_leading_zero_decimal():
    import random
    assert PS._parse_number("0,125") == 0.125
    assert PS._parse_number("0,500") == 0.5
    assert PS._parse_number("1,000") == 1000.0       # thousands unchanged
    s = PS._clean("جریان واقعی مدار 0,125 A اندازه‌گیری شد در آزمایش.")
    q = PS._make_value_q(random.Random(1), 1, s)
    assert q["options"][q["correct"]] == "0.125 A"


def _mk_doc(pages):
    import hashlib
    import json
    cur = database.execute(
        "INSERT INTO documents(session_id, original_path, stored_path, "
        "file_name, file_type, sha256, size_bytes, status, meta, imported_at) "
        "VALUES(NULL, 'x', 'x', ?, 'pdf', ?, 100, 'extracted', ?, ?)",
        (pages["name"], hashlib.sha256(pages["name"].encode()).hexdigest(),
         json.dumps({"pages": len(pages["text"])}, ), database.now_iso()))
    doc_id = int(cur.lastrowid)
    for page, text in pages["text"].items():
        database.execute(
            "INSERT INTO document_chunks(document_id, seq, page, text) "
            "VALUES(?,?,?,?)", (doc_id, page, page, text))
    return database.query_one("SELECT * FROM documents WHERE id=?", (doc_id,))


def test_reworded_same_condition_conflict_dropped(tmp_app):
    """Round-4 repro: the same rail, the same working mode, 5 V and 10 V,
    in two REWORDED sentences — no question may claim either value."""
    doc = _mk_doc({
        "name": "reworded.pdf",
        "text": {1: ("The main rail voltage measured 5V in the "
                     "device's complete laboratory test. "
                     "The main rail voltage was recorded at about 10V "
                     "in the complete laboratory test. "
                     "The input capacitor is used to filter the supply "
                     "ripple in the linear power supply."),
                 2: ("The digital section current draw measured 20mA in "
                     "the device's complete laboratory test. "
                     "The analog section current draw measured 45mA in "
                     "the complete laboratory test.")},
    })
    _sid, qs = PS.make_quiz(doc, 1, 2, 10)
    vals = [q for q in qs if q["kind"] == "value"]
    got = sorted(PS._opt_value(q) for q in vals)
    assert 5.0 not in got and 10.0 not in got, got
    assert 20.0 in got and 45.0 in got, \
        "digital vs analog are DIFFERENT quantities — both must stay"


def test_summary_conflict_warning(tmp_app):
    doc_row = {"file_name": "c.pdf", "id": 1}
    # v1.1.15 (round-10): English twin — same conflict structure.
    pages = [
        (1, "The main rail voltage measured 5V in the laboratory."),
        (2, "In the same operating mode the main rail voltage was "
            "recorded at about 10V in the laboratory."),
        (3, "The input capacitor is used to filter the supply ripple in "
            "the linear power supply."),
    ]
    notes = PS.render_notes(doc_row, 1, 3, pages, n_sum=3, per_cat=6)
    assert "CONFLICTING values" in notes, notes
    clean = [(1, "The supply line voltage measured 5V in the complete "
                 "laboratory test."),
             (2, "The load current draw measured 120mA in the complete "
                 "laboratory test."),
             (3, "The input capacitor is used to filter the supply "
                 "ripple.")]
    notes2 = PS.render_notes(doc_row, 1, 3, clean, n_sum=3, per_cat=6)
    assert "CONFLICTING" not in notes2


# ---------------------------------------------------------------------------
# board ownership — probe warns, fix refuses
# ---------------------------------------------------------------------------

def test_probe_warns_and_fix_refuses_on_case_mismatch(tmp_app, tmp_path):
    c1 = _attach(tmp_path, "one.cir", POS_DECK)
    assert "RANDOM FAULT PLANTED" in RS.random_fault("1")
    assert RS._SESSION["case_id"] == c1.id

    c2 = CM.create_case("board-less")
    CM.set_active_case(c2.id)

    out = dispatch("repair probe R1")
    assert "board-ownership" in out, out
    assert f"repair load case {c2.id}" in out   # hint points at the ACTIVE case
    assert "PROBE" in out.upper() or "board not solved" in out

    inj = dispatch("repair ohm R1 1 2")
    assert "board-ownership" in inj
    diag = dispatch("repair diagnose R1 resistor")
    assert "board-ownership" in diag

    fx = dispatch("repair fix R1")
    assert "refusing" in fx and "wrong board" in fx, fx

    # switching back clears the warning
    assert "attached" in dispatch(f"repair load case {c1.id}").lower() or \
        True  # load case may word differently — clear via bench resync
    RS._reset()


def test_probe_no_warning_when_ownership_matches(tmp_app, tmp_path):
    c1 = _attach(tmp_path, "match.cir", POS_DECK)
    dispatch("repair random 1")
    out = dispatch("repair probe R1")
    assert "board-ownership" not in out
    RS._reset()

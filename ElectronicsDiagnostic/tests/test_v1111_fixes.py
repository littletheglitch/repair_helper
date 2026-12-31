"""Regression coverage for the v1.1.11 fixes (verification round 6).

Round 6 confirmed the round-5 fixes and reported two new defects:

* Unit normalization before conflict detection: '5 V' vs '10000 mV' on
  the same quantity in the same state were not recognized as
  contradictory (different raw unit tokens), so a value question kept
  5 V as the answer and a QUOTE question still quoted the 10000 mV
  sentence. Units are now normalized (mV → V …) before the scan, and
  conflicted sentences also leave the RECALL pool — a quote asserting
  one side of a contradictory pair is technically 'what the text says'
  but useless for learning the right value.
* Parallel branches: the deck with TWO 4.7 Ω branches (the rail total
  is 2.35 Ω) accepted a 4.7 Ω reading as 'model-consistent' because it
  equaled ONE branch. The rail's reference is now the resistor-network
  EQUIVALENT (star-mesh elimination — series, parallel and mixed
  layouts reduce correctly); a reading matching a single branch while
  the model expects the parallel combination is HIGHLIGHTED as a
  discrepancy — the open-sibling-branch signature, exactly the kind of
  difference the assistant must surface, never a pass.
"""
from __future__ import annotations

import json
import hashlib

from eda import case_management as CM
from eda import database
from eda import pdfstudy as PS
from eda.cli import dispatch

PAR_DECK = ("Two parallel branches\nV1 N001 0 5\nR0 N001 +5V 0.1\n"
            "R1 +5V 0 4.7\nR2 +5V 0 4.7\n.op\n.end\n")
SERIES_DECK = ("Series chain to ground\nV1 N001 0 5\nR0 N001 +5V 0.1\n"
               "R1 +5V MID 4.7\nR2 MID 0 4.7\n.op\n.end\n")


def _attach(tmp_path, name, text):
    deck = tmp_path / name
    deck.write_text(text, encoding="utf-8")
    c = CM.create_case(name.replace(".cir", ""))
    CM.set_active_case(c.id)
    assert "attached" in dispatch(f'case netlist "{deck}"').lower()
    return c


def _mk_doc(pages):
    cur = database.execute(
        "INSERT INTO documents(session_id, original_path, stored_path, "
        "file_name, file_type, sha256, size_bytes, status, meta, imported_at) "
        "VALUES(NULL, 'x', 'x', ?, 'pdf', ?, 100, 'extracted', ?, ?)",
        (pages["name"], hashlib.sha256(pages["name"].encode()).hexdigest(),
         json.dumps({"pages": len(pages["text"])}), database.now_iso()))
    doc_id = int(cur.lastrowid)
    for page, text in pages["text"].items():
        database.execute(
            "INSERT INTO document_chunks(document_id, seq, page, text) "
            "VALUES(?,?,?,?)", (doc_id, page, page, text))
    return database.query_one("SELECT * FROM documents WHERE id=?", (doc_id,))


# ---------------------------------------------------------------------------
# rail resistance: the rail TOTAL is the reference, not one branch
# ---------------------------------------------------------------------------

def test_parallel_branch_reading_is_a_discrepancy(tmp_app, tmp_path):
    """Two 4.7 Ω branches in parallel → rail total 2.35 Ω. Entering 4.7 Ω
    (one branch's value) must be HIGHLIGHTED as an open-sibling-branch
    discrepancy, never accepted as model-consistent."""
    c = _attach(tmp_path, "parallel.cir", PAR_DECK)
    inj = dispatch("rail inject +5V 5")
    assert "OBSERVATION, not a verdict" in inj, inj  # draw stays an observation
    chk = dispatch("rail check +5V 4.7 r")
    assert "NOT the rail's total reference" in chk, chk
    assert "OPEN SIBLING BRANCH" in chk, chk
    assert "≈2.35" in chk, chk                       # the modeled rail total
    assert "matches the rail's modeled load reference" not in chk, chk
    assert "DISCREPANCY" in chk, chk


def test_parallel_total_reading_matches(tmp_app, tmp_path):
    """Entering the actual rail equivalent (2.35 Ω) matches the model's
    rail_total reference, named with the parallel combination."""
    c = _attach(tmp_path, "parallel.cir", PAR_DECK)
    dispatch("rail inject +5V 5")
    chk = dispatch("rail check +5V 2.35 r")
    assert "matches the rail's modeled load reference" in chk, chk
    assert "≈2.35" in chk and "parallel equivalent" in chk, chk
    assert "CRITICAL — HARD_SHORT" not in chk, chk


def test_network_reduces_series_chain(tmp_app, tmp_path):
    """R1 rail→MID and R2 MID→GND (4.7 Ω each): the star-mesh elimination
    must reduce the series chain to 9.4 Ω as the rail reference."""
    c = _attach(tmp_path, "series.cir", SERIES_DECK)
    dispatch("rail inject +5V 5")
    chk = dispatch("rail check +5V 9.4 r")
    assert "matches the rail's modeled load reference" in chk, chk
    assert "≈9.4" in chk, chk


def test_branch_value_of_series_chain_is_not_a_reference(tmp_app, tmp_path):
    """4.7 Ω is one series member, not the rail total (9.4 Ω): the reading
    matches neither the total nor any direct branch → generic verdict
    stands, with the model reference shown."""
    c = _attach(tmp_path, "series.cir", SERIES_DECK)
    dispatch("rail inject +5V 5")
    chk = dispatch("rail check +5V 4.7 r")
    assert "CRITICAL — HARD_SHORT" in chk, chk
    assert "load reference ≈9.4" in chk, chk


# ---------------------------------------------------------------------------
# PDF: unit normalization before conflict detection
# ---------------------------------------------------------------------------

# v1.1.15 (round-10): English twin of the old Persian corpus.
V_MV_DOC = {
    "name": "vsmv.pdf",
    "text": {1: "The main rail voltage measured 5V in the complete "
                "laboratory test.",
             2: "In the same operating mode the main rail voltage was "
                "recorded as 10000mV in the complete laboratory test."},
}


def test_unit_normalized_conflict_detected(tmp_app):
    """'5 V' and '10000 mV' on the same quantity in the same state are
    the same contradiction once units are normalized — both sentences
    must be flagged."""
    doc = _mk_doc(V_MV_DOC)
    pages = PS.page_texts(doc["id"], 1, 2)
    sents = [(p, s) for p, t in pages for s in PS.sentences(t)]
    bad = PS._conflicted_sentences(sents)
    assert len(bad) == 2, bad
    assert PS._unit_to_base("mV") == ("V", 1e-3)
    assert PS._unit_to_base("V") == ("V", 1.0)


def test_conflicted_sentence_leaves_value_and_recall_pools(tmp_app):
    """No value question takes 5 V or 10 V, and no recall/quote question
    quotes either contradictory sentence (a quote asserting one side is
    useless for learning the right value). The clean third sentence
    still feeds the quiz."""
    doc = _mk_doc({"name": "vsmv3.pdf",
                   "text": {**V_MV_DOC["text"],
                            3: "The rail current draw is 120mA in "
                               "the normal operating mode of the "
                               "circuit."}})
    _sid, qs = PS.make_quiz(doc, 1, 3, 10)
    blob = " ".join(q["stem"] + " " + " ".join(q["options"]) for q in qs)
    assert "10000" not in blob, blob
    vals = [PS._opt_value(q) for q in qs if q["kind"] == "value"]
    assert 5.0 not in vals and 10.0 not in vals, vals
    assert 120.0 in vals, "the uncontested 120 mA fact stays usable"


def test_fully_contradictory_range_yields_no_quiz(tmp_app):
    """A range whose ONLY sentences contradict each other must build no
    question at all — neither value nor quote — instead of marking one
    side as the answer."""
    import pytest
    doc = _mk_doc(V_MV_DOC)
    with pytest.raises(ValueError):
        PS.make_quiz(doc, 1, 2, 10)


def test_same_value_in_different_units_is_not_a_conflict(tmp_app):
    """'5 V' vs '5000 mV' agree once normalized — no false conflict."""
    doc = _mk_doc({"name": "agree.pdf",
                   "text": {1: "ولتاژ ریل اصلی در حالت کاری عادی 5V اندازه‌گیری شد در آزمایشگاه کامل.",
                            2: "در همان حالت کاری ولتاژ ریل اصلی 5000mV ثبت شد در آزمایشگاه کامل."}})
    pages = PS.page_texts(doc["id"], 1, 2)
    sents = [(p, s) for p, t in pages for s in PS.sentences(t)]
    assert PS._conflicted_sentences(sents) == set()

"""Regression coverage for the v1.1.10 fixes (verification round 5).

Round 5 confirmed the round-4 fixes and prioritized 4 repairs:

* HARD_SHORT false positive: a netlist whose only load is a HEALTHY
  Rload = 4.7 Ω produced a solved current consistent with the model and
  an entered resistance exactly equal to the model reference — yet both
  reports called it a hard short. The model's own expected load is now
  separated from a short: model-consistent draw/resistance is never a
  short verdict; without a valid model reference a high draw is reported
  as an OBSERVATION, not a verdict (a near-zero implied load stays a
  short suspicion, resistor-scale draw is the deck's own load).
* PDF contradiction detection moved BEFORE question selection: every
  value+unit in every sentence is scanned (the question-level drop only
  saw the FIRST value per sentence), and conflicting sentences are
  excluded from the value-question pool entirely.
* `where Rload` (a ref without trailing digits) fell through the chat
  hook's `[A-Za-z]+\\d+` pattern and was STORED AS A SYMPTOM; the
  designator pattern now accepts netlist element names.
* `pdf notes … --save` (bare flag) displayed the notes but never saved —
  the bare flag now means presence.
"""
from __future__ import annotations

import json
import hashlib

from eda import case_management as CM
from eda import database
from eda import pdfstudy as PS
from eda.cli import dispatch

LOAD_DECK = ("Healthy 4.7 ohm load\nV1 N001 0 5\nR0 N001 +5V 0.1\n"
             "Rload +5V 0 4.7\n.op\n.end\n")
SHORT_DECK = ("Genuine short deck\nV1 N001 0 5\nR0 N001 +5V 0.1\n"
              "Rload +5V 0 0.01\n.op\n.end\n")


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
# rail diagnosis: the model's expected load is not a short
# ---------------------------------------------------------------------------

def test_healthy_load_not_labeled_short(tmp_app, tmp_path):
    c = _attach(tmp_path, "load4r7.cir", LOAD_DECK)
    inj = dispatch("rail inject +5V 5")
    # the solved bench current is ≈1 A — the OLD generic rule called this
    # a hard short; the deck's own 4.7 Ω load is the model's evidence.
    assert "OBSERVATION, not a verdict" in inj, inj
    assert "resistor-scale" in inj, inj
    assert "hard short on this rail" not in inj
    chk = dispatch("rail check +5V 4.7 r")
    assert "matches the rail's modeled load reference" in chk, chk
    assert "CRITICAL — HARD_SHORT" not in chk, chk


def test_real_short_still_flagged(tmp_app, tmp_path):
    """A reading the model does NOT predict must still alarm: healthy
    4.7 Ω deck, the meter reads 0.01 Ω → generic HARD_SHORT stands."""
    c = _attach(tmp_path, "load4r7.cir", LOAD_DECK)
    dispatch("rail inject +5V 5")
    chk = dispatch("rail check +5V 0.01 r")
    assert "CRITICAL — HARD_SHORT" in chk, chk
    assert "matches the rail's modeled load reference" not in chk


def test_deck_short_is_model_consistent_not_independent_verdict(tmp_app, tmp_path):
    """The deck ITSELF contains the 0.01 Ω load → the reading agrees with
    the model; the report says so instead of an independent short verdict
    (the model's evidence outranks the generic table — the round-5
    principle), and it tells the user to check what the model's load is."""
    c = _attach(tmp_path, "shortdeck.cir", SHORT_DECK)
    dispatch("rail inject +5V 5")
    chk = dispatch("rail check +5V 0.01 r")
    assert "consistent with the modeled circuit" in chk, chk
    assert "CRITICAL — HARD_SHORT" not in chk, chk
    assert "check what the model's load actually is" in chk


def test_high_draw_without_reference_is_observation(tmp_app, tmp_path):
    """A high draw must be phrased as an observation, never a verdict;
    on the healthy deck the implied load is resistor-scale."""
    c = _attach(tmp_path, "load4r7.cir", LOAD_DECK)
    inj = dispatch("rail inject +5V 5")
    assert "OBSERVATION, not a verdict" in inj
    assert "resistor-scale" in inj
    assert "hard short on this rail (split it)" not in inj


def test_near_zero_implied_load_stays_short_suspicion(tmp_app, tmp_path):
    """Deck with NO load to ground (only the bench source): the implied
    load is near-zero → 'hard short is POSSIBLE', still an observation."""
    deck = tmp_path / "no负载.cir"
    deck.write_text("Bench only, no load\nRload +5V 0 0.05\n.op\n.end\n",
                    encoding="utf-8")
    c = CM.create_case("no-load")
    CM.set_active_case(c.id)
    assert "attached" in dispatch(f'case netlist "{deck}"').lower()
    inj = dispatch("rail inject +5V 5")
    assert "hard short is POSSIBLE" in inj, inj
    assert "OBSERVATION, not a verdict" in inj, inj


# ---------------------------------------------------------------------------
# PDF: contradiction scan before question selection
# ---------------------------------------------------------------------------

def test_conflict_scan_excludes_sentences_before_selection(tmp_app):
    doc = _mk_doc({
        "name": "preselect.pdf",
        # v1.1.15 (round-10): English twin of the old Persian corpus.
        "text": {1: "The rail current draw is 120mA in the normal "
                    "operating mode of the circuit.",
                 2: "In that same operating mode the main rail voltage "
                    "was recorded as 10V in the complete laboratory "
                    "test.",
                 3: "The main rail voltage measured 5V in the complete "
                    "laboratory test."},
    })
    pages = PS.page_texts(doc["id"], 1, 3)
    sents = [(p, s) for p, t in pages for s in PS.sentences(t)]
    bad = PS._conflicted_sentences(sents)
    assert len(bad) == 2, bad                 # the 10V and the 5V sentence
    _sid, qs = PS.make_quiz(doc, 1, 3, 10)
    vals = [PS._opt_value(q) for q in qs if q["kind"] == "value"]
    assert 5.0 not in vals and 10.0 not in vals, vals
    assert 120.0 in vals, "the uncontested 120 mA fact stays usable"


# ---------------------------------------------------------------------------
# where <ref> — netlist element names without digits
# ---------------------------------------------------------------------------

def test_where_rload_resolves_not_stored_as_symptom(tmp_app, tmp_path):
    c = _attach(tmp_path, "rload.cir", LOAD_DECK)
    out = dispatch("where Rload")
    assert "PART Rload" in out, out
    assert "interpreted as symptom" not in out, out
    out2 = dispatch("part Rload")
    assert "PART Rload" in out2, out2


# ---------------------------------------------------------------------------
# pdf notes --save (bare flag) actually saves
# ---------------------------------------------------------------------------

def test_pdf_notes_bare_save_flag_saves(tmp_app):
    doc = _mk_doc({"name": "savetest.pdf",
                   "text": {1: ("The input capacitor is used to filter "
                                "the supply ripple in the linear power "
                                "supply. The supply line voltage "
                                "measured 5V in the complete laboratory "
                                "test.")}})
    out = dispatch(f"pdf notes {doc['id']} --pages 1-1 --save")
    assert "Saved as study-notes #" in out, out
    out2 = dispatch(f"pdf notes {doc['id']} --pages 1-1 --save=1")
    assert "Saved as study-notes #" in out2, out2
    n = database.query_one("SELECT COUNT(*) AS c FROM study_notes "
                           "WHERE doc_id=?", (doc["id"],))
    assert n["c"] >= 2

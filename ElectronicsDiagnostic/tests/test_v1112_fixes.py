"""Regression coverage for the v1.1.12 fixes (verification round 7).

Round 7 confirmed the v1.1.11 fixes and reported two priority groups:

P1 — rail diagnosis verdicts that could mislead a real repair:
* a reading ABOVE the modeled reference was labeled CRITICAL/HARD_SHORT
  by the generic absolute table (3.3 Ω vs a 2.35 Ω reference; 4 Ω vs
  0.5 Ω) — direction vs the reference must dominate, and 'higher than
  the model' is never a short;
* an inductor-fed load was invisible to the resistors-only network
  (100 Ω direct + 1 Ω through an inductor: passive solve said 0.99 Ω,
  the program called 0.99 Ω HARD_SHORT and 100 Ω model-consistent) —
  inductors are DC shorts to an ohmmeter, so they merge nodes in the
  power-off network;
* diode readings were judged on fixed silicon bands while a SOLVED
  model reference existed (0.2 V vs a modeled 0.715 V = 'normal'), the
  reverse direction got an OK with no solved reference, and 'OL' was
  unparseable input;
* the current of two FIGHTING sources (a 1 V deck injected at 2 V →
  10 A between sources) was accepted as 'matches the model' — the
  injection now stores the source-conflict flag and rail check refuses
  it as a load reference;
* a deck with X1/.subckt solved as a reduced model but presented
  itself as the full file (its internal R2 was invisible to `where`)
  — unsupported elements and opaque .subckt blocks are now reported at
  attach and every verdict on an affected rail is marked provisional;
* over-definitive wording downgraded: a tripped current limit is a
  SUSPECTED short (not proven), a branch-value match is a HYPOTHESIS
  (not proof), and a V/I or power-tree reference is explicitly not a
  power-off R-to-GND.

P2 — study and scoring:
* the PDF summary carried the 5 V / 10000 mV contradiction unmarked
  while the quiz dropped it — notes now share the unit-normalized
  conflict scan and flag contested sentences (display + saved copy);
* a multi-value sentence ('5 V or 10000 mV') still produced single-
  answer value and quote questions; Ω prefixes are now case-sensitive
  (MΩ = mega, mΩ = milli — they used to read identical);
* 'pdfquiz make 1 1-2 5' silently ignored the positional range and
  used the whole file — extra positionals are now rejected with the
  documented form;
* a lesson quiz retake accumulated the previous attempt's answers
  ('6/3 correct') and re-granted the completion and perfect bonuses —
  retakes now score per attempt as practice, with no repeat awards.
"""
from __future__ import annotations

import json

from eda import case_management as CM
from eda import database
from eda import edu
from eda import pdfstudy as PS
from eda.cli import dispatch

PAR_DECK = ("Two parallel branches\nV1 N001 0 5\nR0 N001 +5V 0.1\n"
            "R1 +5V 0 4.7\nR2 +5V 0 4.7\n.op\n.end\n")
IND_DECK = ("Load through inductor\nV1 N001 0 5\nR0 N001 +5V 0.1\n"
            "R1 +5V 0 100\nL1 +5V MID 1\nR2 MID 0 1\n.op\n.end\n")
DIODE_DECK = ("Diode deck\nR1 IN OUT 100\nD1 OUT 0 DMOD\n"
              ".model DMOD D(IS=1e-14 N=1.1)\n.op\n.end\n")
STIFF_DECK = ("Rail already fed\nV1 +5V 0 1\nR1 +5V 0 100\n.op\n.end\n")
SUBCKT_DECK = ("Amp block\nX1 IN OUT AMP\nR0 IN OUT 1k\n"
               ".subckt AMP IN OUT\nR1 IN MID 1k\nR2 MID OUT 1k\n.ends\n"
               ".op\n.end\n")
DROPPED_DECK = ("Deck with an unknown element\nR1 +5V 0 100\n"
                "Z1 weird element line\n.op\n.end\n")
DIODE_LOAD_DECK = ("Diode load\nV1 N001 0 5\nR0 N001 +5V 0.1\n"
                   "D1 +5V 0 DMOD\n.model DMOD D(IS=1e-14 N=1.1)\n"
                   ".op\n.end\n")


def _attach(tmp_path, name, text):
    deck = tmp_path / name
    deck.write_text(text, encoding="utf-8")
    c = CM.create_case(name.replace(".cir", ""))
    CM.set_active_case(c.id)
    assert "attached" in dispatch(f'case netlist "{deck}"').lower()
    return c


def _mk_doc(pages):
    import hashlib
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
# P1-a: a reading ABOVE the reference is never a short
# ---------------------------------------------------------------------------

def test_reading_above_reference_is_not_a_short(tmp_app, tmp_path):
    c = _attach(tmp_path, "par.cir", PAR_DECK)
    dispatch("rail inject +5V 5")
    chk = dispatch("rail check +5V 3.3 r")
    assert "ABOVE the modeled load reference" in chk, chk
    assert "NOT a short" in chk, chk
    assert "CRITICAL — HARD_SHORT" not in chk, chk


def test_reading_above_low_ohm_reference_is_not_a_short(tmp_app, tmp_path):
    """The round-7 second repro: reference 0.5 Ω, reading 4 Ω — the old
    generic table called it HARD_SHORT while the reading was ABOVE."""
    deck = ("Two heavy branches\nV1 N001 0 5\nR0 N001 +5V 0.1\n"
            "R1 +5V 0 1\nR2 +5V 0 1\n.op\n.end\n")
    c = _attach(tmp_path, "heavy.cir", deck)
    dispatch("rail inject +5V 5")
    chk = dispatch("rail check +5V 4 r")
    assert "ABOVE the modeled load reference" in chk, chk
    assert "NOT a short" in chk, chk
    assert "CRITICAL — HARD_SHORT" not in chk, chk


def test_reading_below_reference_keeps_the_short_alarm(tmp_app, tmp_path):
    """A short still pulls R DOWN: below the reference the alarm stands."""
    c = _attach(tmp_path, "par.cir", PAR_DECK)
    dispatch("rail inject +5V 5")
    chk = dispatch("rail check +5V 0.01 r")
    assert "CRITICAL — HARD_SHORT" in chk, chk


# ---------------------------------------------------------------------------
# P1-b: an inductor-fed load belongs to the power-off reference
# ---------------------------------------------------------------------------

def test_inductor_path_joins_the_poweroff_reference(tmp_app, tmp_path):
    c = _attach(tmp_path, "ind.cir", IND_DECK)
    dispatch("rail inject +5V 5")
    chk = dispatch("rail check +5V 0.99 r")
    assert "matches the rail's modeled load reference" in chk, chk
    assert "≈0.99" in chk, chk
    assert "CRITICAL — HARD_SHORT" not in chk, chk


def test_direct_branch_value_no_longer_model_consistent(tmp_app, tmp_path):
    """100 Ω (the direct branch alone) vs a modeled 0.99 Ω total: an
    ABOVE reading, not a match — the resistors-only network must not
    override the valid passive reference."""
    c = _attach(tmp_path, "ind.cir", IND_DECK)
    dispatch("rail inject +5V 5")
    chk = dispatch("rail check +5V 100 r")
    assert "ABOVE the modeled load reference" in chk, chk
    assert "NOT a short" in chk, chk
    assert "matches the rail's modeled load reference" not in chk, chk


# ---------------------------------------------------------------------------
# P1-c: the diode verdict follows the solved model reference
# ---------------------------------------------------------------------------

def test_diode_deviation_from_model_is_not_ok(tmp_app, tmp_path):
    c = _attach(tmp_path, "diode.cir", DIODE_DECK)
    chk = dispatch("rail check OUT 0.2 diode rail-positive 1mA")
    assert "DEVIATION from the model" in chk, chk
    assert "NOT 'normal'" in chk, chk
    assert "matches the model's diode reference" not in chk, chk


def test_diode_match_and_reference_line(tmp_app, tmp_path):
    c = _attach(tmp_path, "diode.cir", DIODE_DECK)
    chk = dispatch("rail check OUT 0.65 diode rail-positive 1mA")
    assert "matches the model's diode reference" in chk, chk
    assert "passive deck reference" in chk, chk


def test_diode_reverse_without_reference_is_indeterminate(tmp_app, tmp_path):
    c = _attach(tmp_path, "diode.cir", DIODE_DECK)
    chk = dispatch("rail check OUT 0.7 diode ground-positive 1mA")
    assert "INDETERMINATE" in chk, chk
    assert "do not read this as OK" in chk, chk


def test_diode_ol_input_accepted(tmp_app, tmp_path):
    c = _attach(tmp_path, "diode.cir", DIODE_DECK)
    chk = dispatch("rail check OUT ol")
    assert "OL" in chk.split("═")[0] or "reading OL" in chk, chk
    assert "no modeled reference; OL alone is not a verdict" in chk, chk


# ---------------------------------------------------------------------------
# P1-d: source-opposition current is not a load reference
# ---------------------------------------------------------------------------

def test_source_conflict_current_not_a_match(tmp_app, tmp_path):
    c = _attach(tmp_path, "stiff.cir", STIFF_DECK)
    dispatch("rail inject +5V 2")
    chk = dispatch("rail check +5V 10 a")
    assert "SKIPPED as a load reference" in chk, chk
    assert "circulation" in chk and "V1" in chk, chk
    assert "matches the injection model" not in chk, chk


# ---------------------------------------------------------------------------
# P1-e: a reduced model is disclosed, verdicts provisional
# ---------------------------------------------------------------------------

def test_subckt_reported_as_opaque_and_provisional(tmp_app, tmp_path):
    c = _attach(tmp_path, "sub.cir", SUBCKT_DECK)
    attach_out = dispatch(f'case netlist "{tmp_path / "sub.cir"}"')
    # re-attach to capture the report (already attached above)
    chk = dispatch("rail check IN 1 r")
    assert "OPAQUE BLOCK" in chk, chk
    assert "provisional" in chk, chk


def test_where_hints_at_subckt_internals(tmp_app, tmp_path):
    c = _attach(tmp_path, "sub.cir", SUBCKT_DECK)
    out = dispatch("where R2")
    assert "not addressable" in out, out
    assert "opaque .subckt blocks" in out, out


def test_unsupported_element_reported_at_attach(tmp_app, tmp_path):
    deck = tmp_path / "dropped.cir"
    deck.write_text(DROPPED_DECK, encoding="utf-8")
    c = CM.create_case("dropped")
    CM.set_active_case(c.id)
    out = dispatch(f'case netlist "{deck}"')
    assert "REDUCED MODEL" in out, out
    assert "Z1" in out, out
    chk = dispatch("rail check +5V 1 r")
    assert "REDUCED MODEL" in chk, chk
    assert "NOT a full-circuit solve" in chk, chk


# ---------------------------------------------------------------------------
# P1-f: hypotheses, not verdicts
# ---------------------------------------------------------------------------

def test_branch_match_is_a_hypothesis(tmp_app, tmp_path):
    c = _attach(tmp_path, "par.cir", PAR_DECK)
    dispatch("rail inject +5V 5")
    chk = dispatch("rail check +5V 4.7 r")
    assert "OPEN SIBLING BRANCH" in chk, chk
    assert "NOT proof of" in chk and "HYPOTHESIS" in chk, chk


def test_running_vi_reference_carries_the_caveat(tmp_app, tmp_path):
    """When the only reference is the injection's V/I (no solvable
    passive network), the match line says it is NOT a power-off R."""
    c = _attach(tmp_path, "dload.cir", DIODE_LOAD_DECK)
    dispatch("rail inject +5V 5")
    chk = dispatch("rail check +5V 0.117 r")
    assert "matches the rail's modeled load reference" in chk, chk
    assert "RUNNING model's V/I, not a power-off R-to-GND" in chk, chk


# ---------------------------------------------------------------------------
# P2-a: notes share the quiz's unit-normalized conflict scan
# ---------------------------------------------------------------------------

# v1.1.15 (round-10): English twin of the old Persian corpus — the
# unit-normalized conflict scan (5V vs 10000mV) keeps its old behavior.
V_MV_DOC = {
    "name": "vsmv.pdf",
    "text": {1: "The main rail voltage measured 5V in the complete "
                "laboratory test.",
             2: "In the same operating mode the main rail voltage was "
                "recorded as 10000mV in the complete laboratory test."},
}


def test_notes_flag_the_unit_normalized_conflict(tmp_app):
    doc = _mk_doc(V_MV_DOC)
    out = dispatch("pdf notes 1 --pages 1-2")
    assert "CONFLICTING values" in out, out
    assert "contradicted elsewhere in this range" in out, out


def test_saved_notes_carry_the_conflict_warning(tmp_app):
    doc = _mk_doc(V_MV_DOC)
    out = dispatch("pdf notes 1 --pages 1-2 --save")
    assert "Saved as study-notes #" in out
    nid = int(out.strip().split("#")[-1].rstrip("."))
    row = database.query_one("SELECT summary FROM study_notes WHERE id=?",
                             (nid,))
    assert "CONFLICTING values" in row["summary"], row["summary"][:200]


# ---------------------------------------------------------------------------
# P2-b: multi-value sentences and Ω prefix case
# ---------------------------------------------------------------------------

def test_multi_value_sentence_not_a_single_answer_fact(tmp_app):
    doc = _mk_doc({"name": "multi.pdf",
                   "text": {
                       1: "The main rail voltage in normal operation is "
                          "5V or 10000mV acceptable in the complete "
                          "laboratory test.",
                       2: "The rail current draw is 120mA in the normal "
                          "operating mode of the circuit."}})
    pages = PS.page_texts(doc["id"], 1, 2)
    sents = [(p, s) for p, t in pages for s in PS.sentences(t)]
    bad = PS._conflicted_sentences(sents)
    assert len(bad) == 1, bad
    _sid, qs = PS.make_quiz(doc, 1, 2, 10)
    blob = " ".join(q["stem"] + " " + " ".join(q["options"]) for q in qs)
    assert "10000" not in blob, blob


def test_ohm_prefix_case_is_preserved(tmp_app):
    assert PS._unit_to_base("MΩ") == ("Ω", 1e6)
    assert PS._unit_to_base("mΩ") == ("Ω", 1e-3)
    assert PS._unit_to_base("Mohm") == ("Ω", 1e6)
    assert PS._unit_to_base("mohm") == ("Ω", 1e-3)
    doc = _mk_doc({"name": "ohmcase.pdf",
                   "text": {
                       1: "The ground path resistance in normal operation "
                          "measured 4.7 mΩ in the complete laboratory test.",
                       2: "In the same normal operation the ground path "
                          "resistance was recorded as 4.7 MΩ in the "
                          "complete laboratory test."}})
    pages = PS.page_texts(doc["id"], 1, 2)
    sents = [(p, s) for p, t in pages for s in PS.sentences(t)]
    bad = PS._conflicted_sentences(sents)
    assert len(bad) == 2, bad   # 4.7 mΩ vs 4.7 MΩ now DIFFER (case kept)


# ---------------------------------------------------------------------------
# P2-c: stray positional arguments are rejected
# ---------------------------------------------------------------------------

def test_pdfquiz_rejects_positional_range(tmp_app):
    doc = _mk_doc(V_MV_DOC)
    out = dispatch("pdfquiz make 1 1-2 5")
    assert "Unexpected extra arguments" in out, out
    assert "--pages" in out, out


# ---------------------------------------------------------------------------
# P2-d: a retake scores per attempt, no repeat awards
# ---------------------------------------------------------------------------

def _three_question_lesson():
    for k, (_ck, v) in edu.LESSONS.items():
        if len(v["quiz"]) == 3 and all(q["correct"] == 0 for q in v["quiz"]):
            return k
    raise AssertionError("no 3-question all-option-1 lesson found")


def test_lesson_retake_scores_per_attempt(tmp_app):
    lkey = _three_question_lesson()
    dispatch(f"edu lesson {lkey}")
    for _ in range(3):
        last = dispatch("edu answer 1")
    assert "3/3 correct" in last, last
    assert "completed" in last, last
    xp_after_first = edu.total_xp(edu._profile_id())
    # retake the same lesson
    dispatch(f"edu lesson {lkey}")
    for _ in range(3):
        last = dispatch("edu answer 1")
    assert "6/3" not in last, last
    assert "3/3 correct" in last, last
    assert "counts as practice" in last, last
    assert "no repeat completion XP" in last, last
    # only per-question XP is granted again — NOT the completion/perfect
    # bonuses
    delta = edu.total_xp(edu._profile_id()) - xp_after_first
    assert delta <= edu.XP["lesson_question_correct"] * 3, delta

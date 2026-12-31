"""Tests for the v1.1 PDF study module (summary, key points, MCQs)."""
from __future__ import annotations

import json

import pytest

from eda import database
from eda import pdfstudy as PS


PAGES = {
    1: ("A buck converter is a DC-DC power stage that steps a voltage down. "
        "The output voltage equals the duty cycle multiplied by the input "
        "voltage. Warning: never probe a switching node with a cheap meter "
        "at full load. Vout = D * Vin."),
    2: ("The input capacitor supplies pulsating current to the high-side "
        "MOSFET. A typical input ripple rating is 20 V for a 19 V adapter "
        "design. Caution: discharge all electrolytic capacitors before "
        "resistance measurements. The inductor value is commonly 4.7 uH."),
    3: ("A Schottky diode is a rectifier with a low forward drop near 0.3 V. "
        "The freewheel diode conducts during the off-time of the buck cycle. "
        "Important: the diode reverse voltage rating must exceed the input "
        "voltage. ESR of the output capacitor matters."),
}


@pytest.fixture()
def fake_doc(tmp_app):
    """A fake 'extracted' PDF document with 3 paginated chunks."""
    import hashlib
    cur = database.execute(
        "INSERT INTO documents(session_id, original_path, stored_path, "
        "file_name, file_type, sha256, size_bytes, status, meta, imported_at) "
        "VALUES(NULL, 'x', 'x', 'buck_converters.pdf', 'pdf', ?, 100, "
        "'extracted', ?, ?)",
        (hashlib.sha256(b"buck").hexdigest(),
         json.dumps({"pages": 3}), database.now_iso()))
    doc_id = int(cur.lastrowid)
    for page, text in PAGES.items():
        database.execute(
            "INSERT INTO document_chunks(document_id, seq, page, text) "
            "VALUES(?,?,?,?)", (doc_id, page, page, text))
    row = database.query_one("SELECT * FROM documents WHERE id=?", (doc_id,))
    return row


def test_page_texts_range(fake_doc):
    pages = PS.page_texts(fake_doc["id"], 2, 3)
    assert [p for p, _t in pages] == [2, 3]
    assert "inductor" in pages[0][1]


def test_summary_is_extractive(fake_doc):
    pages = PS.page_texts(fake_doc["id"])
    summ = PS.summarize(pages, 5)
    assert 1 <= len(summ) <= 5
    every_text = " ".join(t for _p, t in pages).lower()
    for s in summ:
        assert s["text"].lower()[:40] in every_text  # quoted, not invented


def test_key_points_categories(fake_doc):
    pages = PS.page_texts(fake_doc["id"])
    kps = PS.key_points(pages)
    assert kps.get("warnings"), "warning sentences should be caught"
    assert any("Warning" in w["text"] or "Caution" in w["text"]
               for w in kps["warnings"])
    assert kps.get("values")
    assert any("20 V" in v["text"] or "4.7 uH" in v["text"]
               for v in kps["values"])


def test_quiz_generation_all_kinds(fake_doc):
    set_id, qs = PS.make_quiz(fake_doc, 1, 3, 10)
    assert set_id > 0 and 4 <= len(qs) <= 10
    kinds = {q["kind"] for q in qs}
    assert "value" in kinds and "recall" in kinds
    for q in qs:
        assert len(q["options"]) == 4
        assert len(set(q["options"])) == 4
        assert 0 <= q["correct"] < 4
        assert q["source_page"] in (1, 2, 3)
    # determinism: same seed → same set
    _sid2, qs2 = PS.make_quiz(fake_doc, 1, 3, 10)
    assert [q["stem"] for q in qs] == [q["stem"] for q in qs2]
    assert [q["correct"] for q in qs] == [q["correct"] for q in qs2]


def test_value_question_has_textual_answer(fake_doc):
    _set_id, qs = PS.make_quiz(fake_doc, 1, 3, 10)
    val = next(q for q in qs if q["kind"] == "value")
    correct = val["options"][val["correct"]]
    # the correct option literally appears in the source sentence
    page = val["source_page"]
    assert correct[:3] in PAGES[page]


def test_recall_distractors_outside_range(fake_doc):
    # study only page 1 → recall distractors must come from pages 2-3
    _set_id, qs = PS.make_quiz(fake_doc, 1, 1, 6)
    for q in qs:
        if q["kind"] == "recall":
            correct = q["options"][q["correct"]]
            assert q["source_page"] == 1
            for o in q["options"]:
                if o != correct:
                    assert o not in PAGES[1]


def test_answer_flow_and_xp(fake_doc):
    from eda import edu as EDU
    set_id, qs = PS.make_quiz(fake_doc, 1, 3, 6)
    out = PS.start(set_id)
    assert "QUIZ SET" in out and "Q1." in out
    for q in qs:
        out = PS.answer(q["correct"] + 1)
    assert "FINISHED" in out and "100%" in out
    assert EDU.total_xp() > 0
    # attempts recorded
    n = database.query_one(
        "SELECT COUNT(*) AS n FROM quiz_attempts WHERE set_id=?", (set_id,))
    assert int(n["n"]) == len(qs)


def test_export_markdown(fake_doc, tmp_app):
    set_id, _qs = PS.make_quiz(fake_doc, 1, 2, 4)
    path = PS.export_markdown(set_id)
    text = open(path, encoding="utf-8").read()
    assert "Answer key" in text
    assert "Q1." in text

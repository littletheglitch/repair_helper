"""Regression coverage for the v1.1.7 fixes (independent verification round).

Covers the 5 reproducible defects found while verifying v1.1.6 against the
running system:
* P1 — rail check on NEGATIVE rails: "rail check -5V -5V" was judged against
  the +5V spec (the sign was lost in expected_for_net) and reported LOW.
* MCQ — the value-question stem now QUOTES the studied text with the value
  masked, so the phrase deciding the mode ("normal" vs "standby") can never
  be cut away; structurally identical stems with different answers are
  refused by an ambiguity guard.
* TUI — the pdf/pdfquiz/task/rail bridge tokenizes with shlex, so a quoted
  path containing spaces reaches the CLI handlers intact (the CLI accepted
  it, the TUI broke it).
* repair — 'repair random' / 'inject' / 'bench' re-sync with the ACTIVE
  case: after switching cases the fault game ran on the PREVIOUS case's
  board and the user had to remember 'repair load case' by hand.
* Apply — re-running Apply duplicated the already-recorded measurements
  (symptoms were deduped, measurements were not).
* key_points — a sentence could appear under 2–3 categories at once.
"""
from __future__ import annotations

import re

import pytest

from eda import board_assist as BA
from eda import built_in_knowledge as BK
from eda import case_analysis_keyboard_tui as CAK
from eda import case_management as CM
from eda import cli
from eda import measurements as M
from eda import pdfstudy as PS
from eda import sessions
from eda.dbspice.powertree import rail_voltage
from eda.tools import repair_scenario as RS


# ---------------------------------------------------------------------------
# P1 — negative rails keep their sign
# ---------------------------------------------------------------------------

def test_negative_rail_names_resolve_negative_specs():
    assert rail_voltage("-5V") == -5.0
    assert rail_voltage("PP-5V") == -5.0
    assert rail_voltage("-12V") == -12.0
    assert rail_voltage("+5VALW") == 5.0          # positives unchanged
    assert BA.expected_for_net("-5V")["nominal"] == -5.0
    assert BA.expected_for_net("-12V")["nominal"] == -12.0
    assert BA.expected_for_net("+5V")["nominal"] == 5.0
    assert BA.expected_for_net("-3V_LCD")["nominal"] == -3.0


def test_negative_rail_reading_judged_good_not_low():
    j = BK.judge("-5V", -5.0)
    assert j["status"] == "good", j["verdict"]
    # and the magnitudes never bleed across the sign
    assert BK.judge("-5V", -1.0)["status"] == "bad"
    assert BK.judge("+5V", -5.0)["status"] == "bad"


def test_negative_rail_range_bounds_are_ordered():
    # tolerance bounds used to invert for negative nominals
    lo, hi, nom = BK._bounds(BK.RAILS["-5V"])
    assert lo < nom < hi
    lo3, hi3, _ = BK._bounds(BK.RAILS["-3V_LCD"])
    assert lo3 < -3.0 < hi3


def test_rail_check_minus5v_end_to_end(tmp_app, tmp_path):
    """The reported repro: rail check -5V -5V compared against +5V → LOW."""
    deck = tmp_path / "negrail.cir"
    deck.write_text(
        "Negative rail\nV1 -5V 0 -5\nR1 -5V 0 100\n.op\n.end\n",
        encoding="utf-8")
    c = CM.create_case("neg rail board")
    CM.set_active_case(c.id)
    assert "attached" in cli.dispatch(f'case netlist "{deck}"').lower()
    out = cli.dispatch("rail check -5V -5V")
    assert "RAIL CHECK" in out
    assert "OK" in out and "LOW" not in out


# ---------------------------------------------------------------------------
# MCQ — the deciding words stay in the stem
# ---------------------------------------------------------------------------

def test_value_question_keeps_mode_phrase(tmp_app):
    """v1.1.15 (round-10): the English twin — the mode-deciding phrase
    ('normal mode' / 'standby') must stay in the stem."""
    s = ("According to the repair manual, the main supply line voltage of "
         "the board is 3.3V in normal mode but measures zeroV in "
         "standby mode.")
    q = PS._make_value_q(__import__("random").Random(1), 4, s)
    assert q and "___" in q["stem"]
    assert "normal mode" in q["stem"], "mode-deciding phrase was cut away"
    correct = q["options"][q["correct"]]
    assert correct.startswith("3.3")


def test_value_question_english_mode_phrase():
    s = ("The main rail reads 3.3 V when the system is in S0 working mode, "
         "but it drops to 0 V in standby state as the manual describes.")
    q = PS._make_value_q(__import__("random").Random(1), 4, s)
    assert q and "S0" in q["stem"] and "standby" in q["stem"]


# v1.1.15 (round-10): English twin of the old Persian corpus — the
# two-same-shape-different-number ambiguity keeps its old behavior.
_FA_PAGES = {
    1: ("The output voltage is 3.3V in the normal mode of the device. "
        "The output voltage is 0.9V in the normal mode of the device "
        "after the firmware change. "
        "The current draw in normal mode measured 120mA. "
        "The input capacitor is used to filter the ripple."),
}


@pytest.fixture()
def fa_doc(tmp_app):
    import hashlib
    import json
    from eda import database
    cur = database.execute(
        "INSERT INTO documents(session_id, original_path, stored_path, "
        "file_name, file_type, sha256, size_bytes, status, meta, imported_at) "
        "VALUES(NULL, 'x', 'x', 'fa_modes.pdf', 'pdf', ?, 100, "
        "'extracted', ?, ?)",
        (hashlib.sha256(b"fa").hexdigest(),
         json.dumps({"pages": 1}), database.now_iso()))
    doc_id = int(cur.lastrowid)
    for page, text in _FA_PAGES.items():
        database.execute(
            "INSERT INTO document_chunks(document_id, seq, page, text) "
            "VALUES(?,?,?,?)", (doc_id, page, page, text))
    return database.query_one("SELECT * FROM documents WHERE id=?", (doc_id,))


def test_ambiguous_value_questions_are_refused(fa_doc):
    """Two sentences identical except the number → only ONE value question
    (the old generator produced both, each claiming a different answer)."""
    _set_id, qs = PS.make_quiz(fa_doc, 1, 1, 10)
    shapes = [re.sub(r"\d+(?:[.,]\d+)?", "#", PS._norm(q["stem"]))
              for q in qs if q["kind"] == "value"]
    assert len(shapes) == len(set(shapes)), shapes


def test_persian_decimal_sentence_is_refused(fa_doc):
    """v1.1.15 (round-10): '۳٫۳V' (Persian digits + decimal sign) is NOT
    translated anymore — a Persian page is refused at the language gate
    instead of producing a quiz from misread numbers."""
    import pytest
    from eda import database
    doc_id = fa_doc["id"]
    database.execute(
        "INSERT INTO document_chunks(document_id, seq, page, text) "
        "VALUES(?,?,?,?)",
        (doc_id, 9, 1, "ولتاژ خروجی ۳٫۳V است در حالت عادی دستگاه."))
    with pytest.raises(ValueError, match="Persian"):
        PS.make_quiz(fa_doc, 1, 1, 10)


# ---------------------------------------------------------------------------
# TUI — quoted paths with spaces survive the bridge
# ---------------------------------------------------------------------------

def test_tui_bridge_shlex_quoted_path(tmp_app, tmp_path, monkeypatch):
    import eda.tui as TUI
    seen = {}

    def fake_cmd_pdf(toks):
        seen["toks"] = toks
        return "pdf ok"

    monkeypatch.setattr(cli, "cmd_pdf", fake_cmd_pdf)
    TUI.dispatch('pdf import "my docs/with space.pdf"', "home")
    assert seen["toks"] == ["import", "my docs/with space.pdf"]

    def fake_cmd_rail(toks):
        seen["rail"] = toks
        return "rail ok"

    monkeypatch.setattr(cli, "cmd_rail", fake_cmd_rail)
    TUI.dispatch("rail check -5V -5V", "home")
    assert seen["rail"] == ["check", "-5V", "-5V"]


# ---------------------------------------------------------------------------
# repair — the bench follows the ACTIVE case
# ---------------------------------------------------------------------------

_DECK = "Divider\nV1 IN 0 19\nR1 IN MID 100\nR2 MID 0 100\n.op\n.end\n"


def _mk_case_with_deck(title, tmp_path, name):
    deck = tmp_path / name
    deck.write_text(_DECK, encoding="utf-8")
    c = CM.create_case(title)
    CM.set_active_case(c.id)
    assert "attached" in cli.dispatch(f'case netlist "{deck}"').lower()
    return c, deck


def test_repair_random_follows_active_case(tmp_app, tmp_path):
    c1, deck1 = _mk_case_with_deck("first", tmp_path, "first.cir")
    out1 = RS.random_fault("1")
    assert "RANDOM FAULT PLANTED" in out1
    assert RS._SESSION["case_id"] == c1.id
    assert RS._SESSION["path"] == str(deck1)

    c2, deck2 = _mk_case_with_deck("second", tmp_path, "second.cir")
    out2 = RS.random_fault("1")
    # v1.1.7: the round now runs on the NEW case's board, not case 1's
    assert RS._SESSION["case_id"] == c2.id
    assert RS._SESSION["path"] == str(deck2)
    assert "RANDOM FAULT PLANTED" in out2
    assert "active case changed" in out2
    RS._reset()


def test_repair_bench_and_inject_follow_active_case(tmp_app, tmp_path):
    c1, _d1 = _mk_case_with_deck("bench first", tmp_path, "b1.cir")
    assert "RANDOM FAULT PLANTED" in RS.random_fault("1")
    assert RS._SESSION["case_id"] == c1.id
    c2, d2 = _mk_case_with_deck("bench second", tmp_path, "b2.cir")
    b_out = RS.bench()
    assert RS._SESSION["path"] == str(d2)
    assert "active case changed" in b_out
    inj = RS.inject("R1 drift 2.0")
    assert RS._SESSION["case_id"] == c2.id
    assert "no board loaded" not in inj
    RS._reset()


def test_raw_file_load_pins_bench_against_case_switch(tmp_app, tmp_path):
    deck = tmp_path / "pinned.cir"
    deck.write_text(_DECK, encoding="utf-8")
    out = RS.load(str(deck))
    assert "loaded" in out.lower()
    assert RS._SESSION["case_id"] is None        # pinned to the file
    c, _d = _mk_case_with_deck("other case", tmp_path, "other.cir")
    RS.bench()                                   # must NOT hijack the file
    assert RS._SESSION["case_id"] is None
    assert RS._SESSION["path"] == str(deck)
    RS._reset()


# ---------------------------------------------------------------------------
# Apply — measurements are deduplicated like symptoms
# ---------------------------------------------------------------------------

def _cak_case(case_title):
    c = CM.create_case(
        case_title, "Lenovo",
        CM.Device(device_category="laptop", manufacturer="Lenovo"),
        CM.ReportedProblem(complaint="no power",
                           initial_symptoms=["no power", "no LEDs"]))
    CM.set_active_case(c.id)
    CAK.reset_state(case_id=c.id)
    CAK.run_analysis("Lenovo laptop wont turn on. VIN 19V and +5VALW is zero")
    return c


def test_apply_twice_does_not_duplicate_measurements(tmp_app):
    c = _cak_case("dedup")
    msg1 = CAK.apply_to_case()
    n1 = len(M.list_for(c.id))
    assert n1 >= 1
    msg2 = CAK.apply_to_case()
    assert len(M.list_for(c.id)) == n1, "Apply re-recorded the measurements"
    assert "duplicates skipped" in msg2
    assert f"case #{c.id}" in msg1


def test_new_different_reading_still_recorded(tmp_app):
    c = _cak_case("dedup2")
    CAK.apply_to_case()
    n1 = len(M.list_for(c.id))
    # a DIFFERENT value for the same rail is a new fact, not a duplicate
    CAK._state.analysis_result["measurements"].append(
        {"rail": "VIN", "value": 0.0, "unit": "V"})
    CAK.apply_to_case()
    n2 = len(M.list_for(c.id))
    assert n2 == n1 + 1


# ---------------------------------------------------------------------------
# key_points — one sentence, exactly one category
# ---------------------------------------------------------------------------

def test_key_points_single_category():
    pages = [
        (1, "A buck converter is a DC-DC power stage that steps voltage "
            "down. A typical input ripple rating is 20 V for a 19 V "
            "adapter design. Warning: never probe a switching node with a "
            "cheap meter. Vout = D * Vin."),
        (2, "The freewheel diode conducts during the off-time of the "
            "cycle. The inductor value is commonly 4.7 uH for such "
            "designs."),
    ]
    kps = PS.key_points(pages)
    where = {}
    for cat, items in kps.items():
        for it in items:
            k = PS._norm(it["text"])[:90]
            assert k not in where, f"duplicated across {where[k]} and {cat}"
            where[k] = cat
    assert kps.get("warnings")
    assert any("20 V" in v["text"] for v in kps["values"])

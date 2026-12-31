"""Regression coverage for the v1.1.8 fixes (verification round 3).

Covers the 6 edge defects found while re-verifying v1.1.7:
* P0 — a Unicode minus in a rail name ('−5V', U+2212) fell back to the
  POSITIVE rail spec again; now normalized on BOTH sides (typed name and
  stored net name), in expected_for_net / find_rail / rail_voltage /
  _resolve_net / check / check_input / inject.
* P0 — on a negative rail a MORE-negative reading (-7V on -5V) was
  described as "sagging" (LOW); direction now follows the sign.
* rail inject rejected negative supply voltages; now legal.
* MCQ parsed the thousands separator as a decimal comma ("1,000 mA" → 1).
* MCQ kept a value question when the text gives two DIFFERENT values for
  the same quantity under the same condition; such conflicts are now
  dropped entirely (mode-qualified pairs survive).
* the same sentence could appear in BOTH the summary and the key-point
  sections of the notes; key_points now excludes summary sentences.
* repair: switching to a case WITHOUT a board silently kept playing on
  the previous case's board; random/inject/bench now REFUSE with the
  attach hint.
* attaching a raw .brd (placeholder part values) now discloses that on
  the case-attach path too (the repair bench already did).
"""
from __future__ import annotations

import pytest

from eda import board_assist as BA
from eda import built_in_knowledge as BK
from eda import case_management as CM
from eda import pdfstudy as PS
from eda.cli import dispatch
from eda.dbspice.powertree import rail_voltage
from eda.tools import repair_scenario as RS

BRD2 = """BRDOUT: 4 2000 1000
0 0
2000 0
2000 1000
0 1000

NETS: 3
1 GND
2 +5V
3 LED_A

PARTS: 4
R1 480 280 620 320 0 1
D1 780 280 920 320 2 1
C1 480 280 620 320 4 2
J1 150 350 250 650 6 1

PINS: 8
500 300 2 1
600 300 3 1
800 300 3 1
900 300 1 1
500 300 2 2
600 300 1 2
200 600 2 2
200 500 1 2

NAILS: 2
1 550 300 1 2
2 850 300 3 1
"""

NEG_DECK = "Negative rail\nV1 -5V 0 -5\nR1 -5V 0 100\n.op\n.end\n"


def _mk_deck(tmp_path, name, text=NEG_DECK, encoding="utf-8"):
    p = tmp_path / name
    p.write_text(text, encoding=encoding)
    return p


# ---------------------------------------------------------------------------
# P0 — Unicode minus never falls back to the positive spec
# ---------------------------------------------------------------------------

def test_unicode_minus_resolves_negative_spec():
    assert BA.expected_for_net("−5V")["nominal"] == -5.0
    assert BA.expected_for_net("–5V")["nominal"] == -5.0   # en dash
    assert BA.expected_for_net("-5V")["nominal"] == -5.0
    assert BA.expected_for_net("+5V")["nominal"] == 5.0
    assert BK.find_rail("−5V")["nominal"] == -5.0
    assert rail_voltage("−5V") == -5.0
    assert rail_voltage("PP−5V") == -5.0


def test_unicode_minus_net_resolution_both_ways(tmp_app, tmp_path):
    c = CM.create_case("unicode minus")
    CM.set_active_case(c.id)
    deck = _mk_deck(tmp_path, "ascii_rail.cir")
    assert "attached" in dispatch(f'case netlist "{deck}"').lower()
    out = dispatch("rail check −5V −5")       # typed with U+2212
    assert "RAIL CHECK" in out and "OK" in out
    out2 = dispatch("rail check -5V -5")
    assert "RAIL CHECK" in out2 and "OK" in out2


def test_unicode_minus_net_stored_on_board(tmp_app, tmp_path):
    """A net literally STORED with a Unicode minus still resolves for the
    ASCII spelling (and its spec stays negative)."""
    c = CM.create_case("unicode net name")
    CM.set_active_case(c.id)
    deck = _mk_deck(tmp_path, "uni_rail.cir",
                    "Negative rail\nV1 −5V 0 −5\nR1 −5V 0 100\n.op\n.end\n")
    assert "attached" in dispatch(f'case netlist "{deck}"').lower()
    out = dispatch("rail check -5V -5")
    assert "RAIL CHECK" in out and "OK" in out
    assert "+5V" not in out.splitlines()[0]


# ---------------------------------------------------------------------------
# sign-aware LOW/HIGH on negative rails
# ---------------------------------------------------------------------------

def test_negative_overvoltage_is_high_not_low(tmp_app, tmp_path):
    c = CM.create_case("neg rail dirs")
    CM.set_active_case(c.id)
    deck = _mk_deck(tmp_path, "dirs.cir")
    assert "attached" in dispatch(f'case netlist "{deck}"').lower()
    out = BA.check(c.id, "-5V", -7.0)
    assert "HIGH" in out and "sagging" not in out, \
        "on a -5V rail, -7V is over-voltage, not sag"
    out_lo = BA.check(c.id, "-5V", -4.0)
    assert "LOW" in out_lo and "sagging" in out_lo
    j = BK.judge("-5V", -7.0)
    assert j["status"] == "bad" and "HIGH" in j["verdict"]
    assert "HIGH" in BK.judge("-5V", -6.5)["verdict"]
    assert "LOW" in BK.judge("-5V", -4.2)["verdict"]
    # positives unchanged
    assert "LOW" in BK.judge("+5V", 3.0)["verdict"]
    assert "HIGH" in BK.judge("+5V", 7.0)["verdict"]


def test_rail_inject_accepts_negative_volts(tmp_app, tmp_path):
    c = CM.create_case("neg inject")
    CM.set_active_case(c.id)
    deck = _mk_deck(tmp_path, "inj.cir")
    assert "attached" in dispatch(f'case netlist "{deck}"').lower()
    out = dispatch("rail inject -5V -5")
    assert "Usage:" not in out, out
    assert "INJECTION" in out.upper()
    out2 = dispatch("rail inject −5V −5")     # Unicode minus variant
    assert "Usage:" not in out2 and "INJECTION" in out2.upper()


# ---------------------------------------------------------------------------
# MCQ — thousands separator + same-condition conflicts
# ---------------------------------------------------------------------------

def test_mcq_thousands_separator():
    import random
    s = PS._clean("جریان مصرفی مدار 1,000 mA اندازه‌گیری شد.")
    q = PS._make_value_q(random.Random(1), 1, s)
    assert q["options"][q["correct"]] == "1000 mA"
    s2 = PS._clean("مقاومت این بخش 12,500 Ω است.")
    q2 = PS._make_value_q(random.Random(1), 1, s2)
    assert q2["options"][q2["correct"]] == "12500 Ω"
    assert PS._parse_number("3,3") == 3.3       # decimal comma still works
    assert PS._parse_number("1,000") == 1000.0
    assert PS._parse_number("1,000.5") == 1000.5


# v1.1.15 (round-10): English twin of the old Persian corpus — the
# same-condition conflict and the mode-qualified pair keep old behavior.
_KO_PAGES = {
    1: ("The circuit output voltage is 5V for every operating condition "
        "of the device. "
        "The circuit output voltage is about 10V for every operating "
        "condition of the device. "
        "The digital section current draw measured 120mA in the "
        "laboratory test. "
        "The input capacitor is used to filter the supply ripple."),
    2: ("In normal mode the supply line voltage measured 5V in the "
        "complete test. "
        "In standby mode the supply line voltage measured 10V in the "
        "complete test."),
}


@pytest.fixture()
def ko_doc(tmp_app):
    import hashlib
    import json
    from eda import database
    cur = database.execute(
        "INSERT INTO documents(session_id, original_path, stored_path, "
        "file_name, file_type, sha256, size_bytes, status, meta, imported_at) "
        "VALUES(NULL, 'x', 'x', 'ko_conflict.pdf', 'pdf', ?, 100, "
        "'extracted', ?, ?)",
        (hashlib.sha256(b"ko").hexdigest(),
         json.dumps({"pages": 2}), database.now_iso()))
    doc_id = int(cur.lastrowid)
    for page, text in _KO_PAGES.items():
        database.execute(
            "INSERT INTO document_chunks(document_id, seq, page, text) "
            "VALUES(?,?,?,?)", (doc_id, page, page, text))
    return database.query_one("SELECT * FROM documents WHERE id=?", (doc_id,))


def _correct_value(q):
    return PS._opt_value(q)


def test_same_condition_dual_values_dropped(ko_doc):
    """The text gives 5V AND 10V for the same quantity under the same
    condition → NO value question claims either as "the" answer."""
    _sid, qs = PS.make_quiz(ko_doc, 1, 1, 10)
    vals = [q for q in qs if q["kind"] == "value"]
    assert vals, "the control sentence (120mA) should still produce a value question"
    for q in vals:
        v = _correct_value(q)
        assert v not in (5.0, 10.0), \
            f"ambiguous same-condition value leaked as an answer: {v}"


def test_mode_qualified_dual_values_survive(ko_doc):
    """Normal-vs-standby pairs are legitimate — both stay, each quoting
    its own condition."""
    _sid, qs = PS.make_quiz(ko_doc, 1, 2, 10)
    vals = [q for q in qs if q["kind"] == "value"]
    got = sorted(_correct_value(q) for q in vals
                 if "mode" in q["stem"] and _correct_value(q) in (5.0, 10.0))
    assert got == [5.0, 10.0], got


def test_summary_and_keypoints_do_not_overlap(tmp_app):
    pages = [(1, "A typical input ripple rating is 20 V for a 19 V adapter "
                "design. The freewheel diode conducts during the off-time "
                "of the switching cycle every period. Another plain "
                "sentence describes the board layout in general terms.")]
    doc_row = {"file_name": "overlap.pdf", "id": 1}
    notes = PS.render_notes(doc_row, 1, 1, pages, n_sum=3, per_cat=6)
    val_sentence = ("A typical input ripple rating is 20 V for a 19 V "
                    "adapter design.")
    assert notes.count(val_sentence) == 1, \
        "a summary sentence must not repeat in the key-point section"


# ---------------------------------------------------------------------------
# repair — refuse to play on the wrong board when the active case has none
# ---------------------------------------------------------------------------

_DECK = "Divider\nV1 IN 0 19\nR1 IN MID 100\nR2 MID 0 100\n.op\n.end\n"


def _case_with_deck(title, tmp_path, name):
    deck = tmp_path / name
    deck.write_text(_DECK, encoding="utf-8")
    c = CM.create_case(title)
    CM.set_active_case(c.id)
    assert "attached" in dispatch(f'case netlist "{deck}"').lower()
    return c


def test_repair_refuses_when_active_case_has_no_board(tmp_app, tmp_path):
    c1 = _case_with_deck("has board", tmp_path, "one.cir")
    assert "RANDOM FAULT PLANTED" in RS.random_fault("1")
    faults = len(RS._SESSION["injected"])
    assert RS._SESSION["case_id"] == c1.id

    c2 = CM.create_case("board-less case")     # no boardview / netlist
    CM.set_active_case(c2.id)
    out = RS.random_fault("1")
    assert "no boardview or netlist attached" in out
    assert "RANDOM FAULT PLANTED" not in out
    assert len(RS._SESSION["injected"]) == faults   # nothing planted
    assert RS._SESSION["case_id"] == c1.id          # round untouched

    inj = RS.inject("R1 drift 2.0")
    assert "no boardview or netlist attached" in inj
    b_out = RS.bench()
    assert "no boardview or netlist attached" in b_out
    RS._reset()


def test_brd_attach_discloses_placeholder_values(tmp_app, tmp_path):
    from eda.dbspice import brd as BRD
    p = tmp_path / "demo.brd"
    p.write_text(BRD2, encoding="latin-1")
    assert BRD.parse_brd(p)                     # fixture sanity
    c = CM.create_case("brd case")
    CM.set_active_case(c.id)
    out = BA.attach(c.id, str(p))
    assert "attached" in out.lower()
    assert "PLACEHOLDER" in out, \
        "a raw .brd without a BOM must disclose its estimated part values"

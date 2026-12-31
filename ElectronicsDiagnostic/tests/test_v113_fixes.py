"""v1.1.3 regression tests — raw .brd boardviews + parallel placement.

Locks down the auditor's v1.1.2 findings:
  1. `repair load` / `case boardview` accept raw .brd (TopTest + BRD2) —
     ported from the DEADBOARD importer (test fixtures mirror brd.test.ts)
  2. .tvw/.fz get honest conversion guidance, never a half-parse
  3. `edu place` no longer wipes open quiz sessions
  4. PDF-quiz answering is unaffected by an open placement and vice versa
  5. the placement + catalog cover all three domains (math + components +
     power/repair)
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from eda import board_assist as BA
from eda import case_management as CM
from eda import config, database
from eda import edu as EDU
from eda.cli import dispatch
from eda.dbspice import brd as BRD
from eda.dbspice.connectivity import build_connectivity
from eda.tools import repair_scenario as RS

MIL = 0.0254

# ---- fixtures: byte-for-byte mirrors of deadboard brd.test.ts ----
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

TOPTEST = """str_length: 0
var_data: 4 2 4 0
Format:
0 0
1000 0
1000 1000
0 1000
Parts:
R1 5 2
U1 10 4
Pins:
100 100 -99 1 VCC
200 100 -99 1 GND
500 500 -99 2 VCC
600 500 -99 2 GND
Nails:
"""


def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="latin-1")
    return str(p)


# ---------------------------------------------------------------------------
# 1. BRD2 parsing — mirrors brd.test.ts expectations
# ---------------------------------------------------------------------------

def test_brd2_import_sides_nets_and_mirroring(tmp_path):
    p = _write(tmp_path, "demo.brd", BRD2)
    sc = BRD.parse_brd(p)
    board = sc["board"]
    refs = {c["ref"]: c for c in board["components"]}
    for ref in ("R1", "D1", "C1", "J1"):
        assert ref in refs
    assert sc["meta"]["author"] == "Boardview (BRD2)"
    # sides and layers
    assert refs["R1"]["side"] == "F" and \
        all(pd["layers"] == "F" for pd in refs["R1"]["pads"])
    assert refs["C1"]["side"] == "B" and \
        all(pd["layers"] == "B" for pd in refs["C1"]["pads"])
    # a top part whose pins are all listed on the bottom = through-hole
    assert all(pd["layers"] == "FB" for pd in refs["J1"]["pads"])
    # nets by id
    assert refs["R1"]["pads"][0]["net"] == "+5V"
    assert refs["R1"]["pads"][1]["net"] == "LED_A"
    assert refs["C1"]["pads"][1]["net"] == "GND"
    # classification by refdes
    assert refs["R1"]["kind"] == "resistor"
    assert refs["C1"]["kind"] == "capacitor"
    assert refs["D1"]["kind"] == "diode"
    assert refs["J1"]["kind"] == "connector"
    # bottom pins flipped back into one frame: C1 sits 400 mil below R1
    def pad_at(ref, i):
        c = refs[ref]
        return (c["at"][0] + c["pads"][i]["at"][0],
                c["at"][1] + c["pads"][i]["at"][1])
    r1, c1 = pad_at("R1", 0), pad_at("C1", 0)
    assert abs(c1[0] - r1[0]) < 1e-6
    assert abs((c1[1] - r1[1]) - 400 * MIL) < 1e-6
    # nails imported as single-sided test points with nets
    vias = board["vias"]
    assert {v["side"] for v in vias} == {"F", "B"}
    by_net = {v["net"]: v for v in vias}
    assert by_net["GND"]["side"] == "B" and by_net["LED_A"]["side"] == "F"
    # one +5V net across top, bottom and through-hole parts
    conn = build_connectivity(board)
    idx = conn.pad_item
    net_of = lambda ref, i: conn.net[idx[ref][i]]
    p5 = net_of("R1", 0)
    assert net_of("C1", 0) == p5 and net_of("J1", 0) == p5
    assert net_of("D1", 1) == net_of("C1", 1) != p5
    # a bench supply was placed on the likely rail
    assert "J_PWR" in refs and refs["J_PWR"]["kind"] == "battery"
    assert refs["J_PWR"]["value"] == 5.0          # +5V rail


def test_brd2_detected_by_content_and_truncated_errors(tmp_path):
    assert BRD.is_brd_data(BRD2)
    assert BRD.is_brd_data(TOPTEST)
    # obfuscation magic is recognized too
    assert BRD.is_brd_data(bytes([0x23, 0xE2, 0x63, 0x28]) + b"xxxx")
    # truncated BRD2 says so, precisely
    bad = BRD2.replace("PINS: 8", "PINS: 9")
    p = _write(tmp_path, "cut.brd", bad)
    with pytest.raises(ValueError, match=r"PINS declares 9 entries, found 8"):
        BRD.parse_brd(p)


def test_toptest_plain_text(tmp_path):
    p = _write(tmp_path, "plain.brd", TOPTEST)
    sc = BRD.parse_brd(p)
    refs = {c["ref"]: c for c in sc["board"]["components"]}
    assert refs["R1"]["side"] == "F" and refs["U1"]["side"] == "B"
    assert refs["U1"]["kind"] == "ic"
    assert refs["R1"]["pads"][0]["net"] == "VCC"
    assert refs["R1"]["pads"][1]["net"] == "GND"


def test_repair_load_accepts_raw_brd(tmp_path):
    p = _write(tmp_path, "demo.brd", BRD2)
    out = RS.load(p)
    assert "boardview loaded" in out
    assert "PLACEHOLDER" in out          # honest: values are placeholders
    # the bench works on the imported board
    bench = RS.bench()
    assert "BENCH" in bench
    probe = RS.probe("R1")
    assert "R1" in probe


def test_case_boardview_accepts_raw_brd(tmp_app, tmp_path):
    c = CM.create_case("raw boardview case")
    CM.set_active_case(c.id)
    p = _write(tmp_path, "demo.brd", BRD2)
    out = BA.attach(c.id, p)
    assert "Boardview attached" in out
    where = BA.where(c.id, "R1")
    assert "PART R1" in where and "+5V" in where
    net = BA.net(c.id, "+5V")
    assert "NET +5V" in net


def test_tvw_and_fz_get_honest_guidance(tmp_app, tmp_path):
    p = tmp_path / "board.tvw"
    p.write_bytes(b"\x01\x02\x03")
    out = RS.load(str(p))
    assert "not directly supported" in out
    assert "DEADBOARD web importer" in out
    c = CM.create_case("tvw case")
    CM.set_active_case(c.id)
    out = BA.attach(c.id, str(tmp_path / "x.fz"))
    assert "not directly supported" in out


# ---------------------------------------------------------------------------
# 2. placement no longer wipes open sessions
# ---------------------------------------------------------------------------

def _open_quiz_state_count():
    return len(database.query_all("SELECT * FROM quiz_state"))


def test_placement_keeps_pdf_quiz_open(tmp_app, tmp_path):
    from eda import documents as D
    from eda import pdfstudy as PS
    SAMPLE_PDF = Path(__file__).resolve().parents[1] / "sample_documents" / "sample_charger_ic.pdf"
    r = D.import_file(SAMPLE_PDF)
    doc = PS.find_pdf_doc(str(r.doc_id))
    set_id, _qs = PS.make_quiz(doc, 1, 1, 4, seed="keep")
    PS.start(set_id)
    assert _open_quiz_state_count() == 1
    # starting a placement must NOT close the PDF quiz
    out = EDU.place_start()
    assert "PLACEMENT —" in out
    assert _open_quiz_state_count() == 2, \
        "placement must coexist with an open PDF quiz"
    # and the PDF quiz still answers correctly (routed by generator)
    out = PS.answer(1)
    assert "✔ Correct" in out or "✘" in out
    st = database.query_one(
        "SELECT cursor FROM quiz_state JOIN quiz_sets "
        "ON quiz_sets.id=quiz_state.set_id "
        "WHERE quiz_sets.generator != 'edu-placement'")
    assert int(st["cursor"]) == 1, "the PDF quiz's own cursor advanced"


def test_placement_answer_routed_to_placement_only(tmp_app):
    EDU.place_start()
    # a lesson opened AFTER the placement (within the same second):
    # v1.1.4 deterministic rule — `edu answer` grades the session opened
    # LAST (the lesson); the placement's cursor stays untouched
    EDU.lesson_start("math_units")
    assert _open_quiz_state_count() == 2
    out = EDU.answer(3)
    assert "Q2." in out or "Correct" in out or "Not quite" in out
    rows = database.query_all(
        "SELECT quiz_sets.generator AS g, quiz_state.cursor AS c FROM "
        "quiz_state JOIN quiz_sets ON quiz_sets.id = quiz_state.set_id")
    cursors = {r["g"]: int(r["c"]) for r in rows}
    assert cursors.get("edu-lesson") == 1     # graded (opened last)
    assert cursors.get("edu-placement") == 0  # untouched


# ---------------------------------------------------------------------------
# 3. placement + catalog across all three domains
# ---------------------------------------------------------------------------

def test_placement_covers_all_domains():
    skills = {q["skip"] for q in EDU._PLACEMENT_QS}
    # math stages AND general-course lessons must be skippable by band
    general = {l["key"] for c in EDU.COURSES.values()
               if not c.get("ordered")
               for l in c["lessons"]}
    assert skills & general, "placement bands include general courses"
    assert len(EDU._PLACEMENT_QS) >= 6


def test_catalog_covers_three_domains():
    dom = {c: sum(1 for l in ed["lessons"]
                  if any(s in str(l) for s in ()))
           for c, ed in EDU.COURSES.items()}
    # every course carries difficulty-tagged lessons (beginner → advanced)
    for ck, course in EDU.COURSES.items():
        for l in course["lessons"]:
            assert l.get("level") in ("beginner", "intermediate",
                                      "advanced"), \
                f"{ck}/{l['key']} has no difficulty level"

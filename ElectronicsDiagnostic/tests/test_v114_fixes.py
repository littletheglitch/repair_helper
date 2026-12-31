"""v1.1.4 regression tests — session isolation BOTH ways + rail injection.

Locks down the auditor's v1.1.3 findings:
  1. `pdfquiz start` after `edu place` must NOT close the placement
     (the reverse-direction wipe), and `pdfquiz stop` closes only the
     PDF quiz when lesson + placement + PDF are all open.
  2. Same-second ties: `edu answer` grades the session opened LAST
     (rowid tie-break, not an arbitrary one).
  3. `rail check` after a netlist SWAP refuses the stale model
     (injections are bound to the exact circuit by model_hash).
  4. A healthy circuit's near-zero injection current is an observation
     with possible causes — not an automatic "open path" verdict; a rail
     already fed by its own source gets the source-sharing note.
  5. An ambiguous rail name is REJECTED with the candidate list, never
     silently mapped to one of the options.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from eda import board_assist as BA
from eda import case_management as CM
from eda import database
from eda import documents as D
from eda import edu as EDU
from eda import pdfstudy as PS
from eda.cli import dispatch

SAMPLE_PDF = (Path(__file__).resolve().parents[1] / "sample_documents"
              / "sample_charger_ic.pdf")


def _open_sessions():
    """{generator: (set_id, cursor)} of every open quiz_state row."""
    rows = database.query_all(
        "SELECT quiz_sets.generator AS g, quiz_state.set_id AS sid, "
        "quiz_state.cursor AS c FROM quiz_state "
        "JOIN quiz_sets ON quiz_sets.id = quiz_state.set_id")
    return {r["g"]: (int(r["sid"]), int(r["c"])) for r in rows}


def _start_pdf_quiz():
    r = D.import_file(SAMPLE_PDF)
    doc = PS.find_pdf_doc(str(r.doc_id))
    set_id, _qs = PS.make_quiz(doc, 1, 1, 4, seed="v114")
    out = PS.start(set_id)
    assert "QUIZ SET" in out
    return set_id


# ---------------------------------------------------------------------------
# 1. session isolation, both directions
# ---------------------------------------------------------------------------

def test_pdfquiz_start_keeps_placement_open(tmp_app):
    EDU.place_start()
    _start_pdf_quiz()
    gens = _open_sessions()
    assert "edu-placement" in gens, "pdfquiz start closed the placement"
    assert any(g not in ("edu-lesson", "edu-placement") for g in gens)
    # and pdfquiz answer still lands on the PDF quiz, not the placement
    out = dispatch("pdfquiz answer 1")
    assert "Correct" in out or "✘" in out or "Not quite" in out or "/" in out
    st = _open_sessions()["edu-placement"]
    assert st[1] == 0, "the placement's cursor moved — it was graded"


def test_placement_keeps_pdf_quiz_open(tmp_app):
    _start_pdf_quiz()
    EDU.place_start()
    gens = _open_sessions()
    assert "edu-placement" in gens
    pdf_sid = [g for g in gens if g not in ("edu-lesson", "edu-placement")]
    assert pdf_sid, "edu place closed the open PDF quiz"


def test_pdfquiz_stop_closes_only_the_pdf_quiz(tmp_app):
    EDU.lesson_start("math_units")
    EDU.place_start()
    _start_pdf_quiz()
    assert len(_open_sessions()) == 3
    out = dispatch("pdfquiz stop")
    gens = _open_sessions()
    assert set(gens) == {"edu-lesson", "edu-placement"}, \
        "pdfquiz stop must not close lesson/placement sessions"
    assert "left open" in out


def test_pdfquiz_answer_ignores_open_placement(tmp_app):
    EDU.place_start()
    set_id = _start_pdf_quiz()
    out = PS.answer(1)
    # graded + advanced on the PDF quiz itself (Q2 rendered), placement
    # cursor untouched
    assert "Q2." in out or "FINISHED" in out, "answer did not reach the PDF quiz"
    assert _open_sessions()["edu-placement"][1] == 0


# ---------------------------------------------------------------------------
# 2. same-second ties: the last-opened session wins
# ---------------------------------------------------------------------------

def test_same_second_lesson_after_placement(tmp_app):
    EDU.place_start()
    EDU.lesson_start("math_units")      # same second as the placement
    EDU.answer(2)                       # graded wherever it lands
    gens = _open_sessions()
    assert gens["edu-lesson"][1] == 1, \
        "answer must grade the lesson — it was opened last"
    assert gens["edu-placement"][1] == 0


def test_same_second_placement_after_lesson(tmp_app):
    EDU.lesson_start("math_units")
    EDU.place_start()                   # same second as the lesson
    EDU.answer(2)
    gens = _open_sessions()
    assert gens["edu-placement"][1] == 1, \
        "answer must grade the placement — it was opened last"
    assert gens["edu-lesson"][1] == 0


# ---------------------------------------------------------------------------
# 3. rail check after a netlist swap: refuse the stale model
# ---------------------------------------------------------------------------

DECK_A = """Deck A — one load
V1 OUT_A 0 DC 5
R1 OUT_A 0 1k
"""

DECK_B = """Deck B — two loads (different circuit, same rail name)
V1 OUT_A 0 DC 5
R1 OUT_A 0 2k
R2 OUT_A 0 3k
"""


def _netlist_case(tmp_path, name, deck):
    c = CM.create_case(name)
    CM.set_active_case(c.id)
    p = tmp_path / f"{name}.cir"
    p.write_text(deck, encoding="utf-8")
    out = BA.attach_netlist(c.id, str(p))
    assert "SPICE netlist attached" in out
    return c


def test_rail_check_refuses_stale_model_after_netlist_swap(tmp_app, tmp_path):
    c = _netlist_case(tmp_path, "swapA", DECK_A)
    out = BA.inject(c.id, "OUT_A", 5.0)
    assert "SPICE INJECTION" in out
    # swap the netlist: same rail name, DIFFERENT circuit
    p = tmp_path / "swapB.cir"
    p.write_text(DECK_B, encoding="utf-8")
    out = BA.attach_netlist(c.id, str(p))
    assert "SPICE netlist attached" in out
    out = BA.check(c.id, "OUT_A", 5.0, "voltage")
    assert "SKIPPED" in out and "changed" in out, \
        "rail check must refuse the OLD model's injection after a swap"
    # re-inject on the new circuit, and the comparison works again
    BA.inject(c.id, "OUT_A", 5.0)
    out = BA.check(c.id, "OUT_A", 5.0, "voltage")
    assert "matches" in out
    assert "SKIPPED" not in out


# ---------------------------------------------------------------------------
# 4. near-zero current is an observation, not an open-path verdict
# ---------------------------------------------------------------------------

def test_injection_on_self_fed_rail_is_not_open_path(tmp_app, tmp_path):
    c = _netlist_case(tmp_path, "healthy",
                      "Healthy rail\nV1 RAIL 0 DC 5\nR1 RAIL 0 100k\n")
    out = BA.inject(c.id, "RAIL", 5.0)
    # the rail's own V1 holds it at 5 V → the bench source carries ~0 mA
    assert "source-vs-source" in out, \
        "a self-fed rail must read as source sharing, not an open path"
    assert "V1" in out
    assert "find the break" not in out


def test_near_zero_current_lists_causes_not_verdict(tmp_app, tmp_path):
    # no source on RAIL itself; held by a 1k/10M divider, injected at its
    # own natural voltage → bench current ≈ 5 µA (well under 1 mA)
    c = _netlist_case(tmp_path, "light",
                      "Light load\nV1 N1 0 DC 5\nR1 N1 RAIL 1k\n"
                      "R2 RAIL 0 10000k\n")
    natural = 5.0 * 10_000_000 / (1_000 + 10_000_000)
    out = BA.inject(c.id, "RAIL", natural)
    assert "OBSERVATION" in out, "near-zero draw must not be a verdict"
    assert "Possible causes" in out
    assert "find the break" not in out


def test_check_current_near_zero_is_not_open_path_verdict(tmp_app, tmp_path):
    c = _netlist_case(tmp_path, "healthy2",
                      "Healthy rail 2\nV1 RAIL 0 DC 5\nR1 RAIL 0 100k\n")
    BA.inject(c.id, "RAIL", 5.0)
    out = BA.check(c.id, "RAIL", 0.0, "current")
    assert "NOT an open-path verdict" in out


# ---------------------------------------------------------------------------
# 5. ambiguous rail names are rejected, never silently resolved
# ---------------------------------------------------------------------------

AMBIG_DECK = """Ambiguity deck — OUT_A and OUTA both exist
V1 N1 0 DC 5
R1 N1 OUT_A 1k
R2 OUT_A 0 1k
R3 N1 OUTA 2k
R4 OUTA 0 2k
"""


def test_ambiguous_rail_name_rejected(tmp_app, tmp_path):
    c = _netlist_case(tmp_path, "ambig", AMBIG_DECK)
    for call in (
        BA.inject(c.id, "Out A", 5.0),
        BA.check(c.id, "OUT A", 5.0, "voltage"),
        BA.net(c.id, "Out A"),
        BA.rail_report(c.id, "OUT A"),
    ):
        assert "AMBIGUOUS" in call, call
        assert "OUT_A" in call and "OUTA" in call, \
            "both candidates must be listed for the user to pick"


def test_unambiguous_rail_still_works(tmp_app, tmp_path):
    c = _netlist_case(tmp_path, "ok", AMBIG_DECK)
    out = BA.inject(c.id, "OUTA", 5.0)      # exact name → no ambiguity
    assert "AMBIGUOUS" not in out
    assert "SPICE INJECTION" in out or "INJECTION" in out


# ---------------------------------------------------------------------------
# 6. extracted-connections HTML view (case html)
# ---------------------------------------------------------------------------

def test_case_html_boardview(tmp_app, tmp_path):
    from eda import connections_html as CH
    c = CM.create_case("html-board")
    CM.set_active_case(c.id)
    p = tmp_path / "b.brd"
    p.write_text("BRDOUT: 4 2000 1000\n0 0\n2000 0\n2000 1000\n0 1000\n"
                 "\nNETS: 3\n1 GND\n2 +5V\n3 LED_A\n\nPARTS: 2\n"
                 "R1 480 280 620 320 0 1\nD1 780 280 920 320 2 1\n\n"
                 "PINS: 4\n500 300 2 1\n600 300 3 1\n800 300 3 1\n"
                 "900 300 1 1\n\nNAILS: 0\n", encoding="latin-1")
    assert "Boardview attached" in BA.attach(c.id, str(p))
    out = str(tmp_path / "out.html")
    msg = CH.render_case_html(c.id, out)
    assert "EXTRACTED CONNECTIONS" in msg
    text = Path(out).read_text(encoding="utf-8")
    assert "EXTRACTED CONNECTIONS" in text
    assert "not the device's original schematic" in text
    assert "const DATA" in text and "<svg" in text
    assert 'name="viewport"' in text          # responsive
    assert "R1" in text and "+5V" in text


def test_case_html_netlist(tmp_app, tmp_path):
    from eda import connections_html as CH
    c = _netlist_case(tmp_path, "htmlnet",
                      "Deck\nV1 OUT_A 0 DC 5\nR1 OUT_A 0 1k\n")
    out = str(tmp_path / "net.html")
    msg = CH.render_case_html(c.id, out)
    assert "SPICE netlist" in msg
    text = Path(out).read_text(encoding="utf-8")
    assert "OUT_A" in text and "V1" in text


def test_case_html_cli_command(tmp_app, tmp_path):
    c = CM.create_case("html-cli")
    CM.set_active_case(c.id)
    p = tmp_path / "d.cir"
    p.write_text("Deck\nV1 N1 0 DC 5\nR1 N1 0 1k\n", encoding="utf-8")
    BA.attach_netlist(c.id, str(p))
    out = dispatch("case html " + str(tmp_path / "cli.html"))
    assert "EXTRACTED CONNECTIONS" in out
    assert (tmp_path / "cli.html").exists()

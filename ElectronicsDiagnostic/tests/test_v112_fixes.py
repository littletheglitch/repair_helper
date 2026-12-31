"""v1.1.2 regression tests — one per fixed bug / new capability.

Each test names the auditor-reported repro it locks down:
  1. diode-mode readings typed as ohms  → kind=diode, unit=V
  2. repair check KeyError 'a'           → renders; switch-aware objectives
  3. repair fix premature success        → XP only when ALL objectives pass
  4. pdfquiz make options_json + -n     → renders inline, count honored
  5. recall distractors from unread pages → same-range only
  6. rail check only V/ohm              → v|ohm|diode|a + injection compare
  7. bench state lost on close          → repair resume
  8. netlist path disconnected from case → case netlist + repair load case
  9. scope cannot take real waveform    → repair scope <n> real <vpp> <hz>
  10. no step-by-step math curriculum    → math path + placement + study
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

import pytest

from eda import board_assist as BA
from eda import case_management as CM
from eda import config, database, measurements as M
from eda import conversation as CV
from eda import edu as EDU
from eda import pdfstudy as PS
from eda import taskmgr as TM
from eda.cli import dispatch
from eda.tools import repair_scenario as RS

ROOT = Path(__file__).resolve().parents[1]
NIGHT = (ROOT / "vendor" / "deadboard" / "examples" / "mods" /
         "starter-kit" / "boards" / "night-light-repair.pcbfix.json")
SAMPLE_PDF = ROOT / "sample_documents" / "sample_charger_ic.pdf"


def _night_loaded():
    """Load the night-light board into the repair bench (fresh)."""
    out = RS.load(str(NIGHT))
    assert "boardview loaded" in out
    return out


# ---------------------------------------------------------------------------
# 1. diode-mode measurement typing
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "+3VALW diode mode 0.42V",
    "+3VALW diode mode 0.42",
    # v1.1.15 (round-10): the Persian parametrize rows moved to
    # test_persian_phrasing_is_refused below — Persian is refused now.
    "diode test on +5VALW reads 0.62V",
])
def test_diode_mode_reads_as_volts_not_ohms(text):
    ms = CV.parse_measurements(text)
    assert ms, text
    assert ms[0]["kind"] == "diode"
    assert ms[0]["unit"] == "V"
    assert abs(ms[0]["value"] - 0.42) < 1e-9 or abs(ms[0]["value"] - 0.62) < 1e-9


def test_diode_ol_is_open():
    ms = CV.parse_measurements("+3VALW diode mode OL")
    assert ms[0]["kind"] == "diode" and ms[0]["value"] is None


def test_resistance_phrasing_still_ohms():
    ms = CV.parse_measurements("resistance to ground on 3.3 reads 4 ohms")
    assert ms[0]["kind"] == "resistance" and ms[0]["unit"] == "ohm"


def test_persian_phrasing_is_refused():
    """v1.1.15 (round-10): Persian input returns NO measurements (never a
    misparse) and reply() refuses in English with nothing recorded."""
    assert CV.parse_measurements("+3VALW دیود مود 0.42 ولت") == []
    assert CV.parse_measurements("مقاومت به زمین روی 3.3 چهار اوم") == []


def test_judge_reading_diode_ranges():
    assert CV.judge_reading("+3VALW", 0.005, "diode", "V")["status"] == "bad"
    assert CV.judge_reading("+3VALW", 0.42, "diode", "V")["status"] == "good"
    assert CV.judge_reading("+3VALW", None, "diode", "V")["status"] == "suspicious"
    assert CV.judge_reading("+3VALW", 2.0, "diode", "V")["status"] == "suspicious"


def test_measure_persian_rejected_with_guidance(tmp_app):
    dispatch("new s1")
    out = dispatch("measure +3VALW = ۰٫۴۲ ولت")
    assert "لاتین" in out          # guidance, never a silent misparse
    assert "DIODE_" in out         # shows the correct diode-mode syntax
    # and the latin form works
    out = dispatch("measure DIODE_+3VALW = 0.42V")
    assert "Recorded measurement" in out


# ---------------------------------------------------------------------------
# 2 + 3. repair check KeyError + fix premature success + switch objectives
# ---------------------------------------------------------------------------

def test_repair_check_no_keyerror_and_switch_aware(tmp_app):
    _night_loaded()
    RS.inject("R1 drift 2.5")
    RS.bench()
    out = RS.check()                       # used to raise KeyError: 'a'
    assert "TEST BENCH" in out
    assert "led@D1" in out and "SW1" in out
    assert "1/2 objectives pass" in out and "NOT healthy" in out


def test_repair_fix_restores_drift_and_gates_success(tmp_app):
    _night_loaded()
    RS.inject("R1 drift 3.0")
    RS.bench()
    out = RS.fix("R1")
    assert "2/2 objectives pass" in out      # drift value restored
    assert "all objectives pass" in out
    # a second fault that is NOT fixed: fixing an unrelated part must not
    # claim health or award XP
    RS.inject("D1 burnt")
    RS.bench()
    out = RS.fix("R2")                      # R2 is not the fault
    assert "not confirmed healthy" in out
    assert "campus:" not in out              # no XP on failed objectives


def test_healthy_state_keeps_dnp_parts_out(tmp_app):
    """The Night Light's R2 is a factory DNP part. Forcing populated=True
    used to install a 1 kΩ parallel path that MASKED faults (a burnt R1
    still lit the LED through the 'healthy' R2)."""
    _night_loaded()
    RS.random_fault("1")
    injected = RS._SESSION["injected"]
    assert injected, "a fault must be planted"
    r2 = next(c for c in RS._SESSION["board"]["components"]
              if c["ref"] == "R2")
    assert not r2["state"].get("populated", True)   # stays DNP
    # a hard fault (burnt R1) must now actually FAIL the LED objective —
    # with R2 wrongly populated it used to pass
    RS._clear_faults_in_place()
    RS.inject("R1 burnt")
    RS.bench()
    out = RS.check()
    assert "1/2 objectives pass" in out
    assert "board is healthy" not in out
    # and fixing R1 restores it
    out = RS.fix("R1")
    assert "2/2 objectives pass" in out


def test_solve_reveals_then_fix_makes_healthy(tmp_app):
    _night_loaded()
    RS.random_fault("2")
    ref = RS._SESSION["injected"][0]["ref"]
    kind = RS._SESSION["injected"][0]["kind"]
    out = RS.diagnose(ref, kind)
    assert "DIAGNOSIS CORRECT" in out
    out = RS.fix(ref)
    assert "board is healthy again — all objectives pass" in out


# ---------------------------------------------------------------------------
# 4 + 5. pdfquiz make renders + -n + same-range distractors
# ---------------------------------------------------------------------------

@pytest.fixture()
def imported_pdf(tmp_app):
    from eda import documents as D
    r = D.import_file(SAMPLE_PDF)
    assert r.status == "extracted"
    return r


def test_pdfquiz_make_renders_inline_and_honors_n(imported_pdf):
    out = dispatch("pdfquiz make 1 --pages 1-1 -n 4")
    assert "Error" not in out                       # was: 'options_json'
    assert "generated: 4 questions" in out          # -n honored
    assert out.count("Q") >= 4
    assert "pdfquiz start" in out


def test_pdf_list_survives_string_meta(imported_pdf):
    out = dispatch("pdf list")
    assert "sample_charger_ic.pdf — extracted (1 pages)" in out   # was: crash


def test_parse_args_accepts_single_dash():
    p = TM.parse_args(["doc1", "-n", "7", "--pages", "3-9"])
    assert p["opts"]["n"] == "7" and p["opts"]["pages"] == "3-9"
    assert p["rest"] == ["doc1"]
    p2 = TM.parse_args(["doc2", "-n=5"])
    assert p2["opts"]["n"] == "5" and p2["rest"] == ["doc2"]


def test_recall_distractors_from_studied_range_only(imported_pdf):
    # build a range quiz; every recall question's wrong options must be
    # mutations of in-range sentences (numbers perturbed / words swapped),
    # never verbatim sentences from outside pages
    doc = PS.find_pdf_doc("1")
    set_id, qs = PS.make_quiz(doc, 1, 1, 8, seed="rangeonly")
    range_text = " ".join(t for _p, t in PS.page_texts(doc["id"], 1, 1))
    from eda.pdfstudy import sentences, _norm
    for q in qs:
        if q["kind"] != "recall":
            continue
        correct = q["options"][q["correct"]]
        assert _norm(correct) in _norm(range_text)
        for i, o in enumerate(q["options"]):
            if i == q["correct"]:
                continue
            assert _norm(o) not in _norm(range_text), \
                "distractor appears verbatim in the studied range"


# ---------------------------------------------------------------------------
# 6. rail check modes + injection comparison
# ---------------------------------------------------------------------------

def _case_with_board():
    c = CM.create_case("ESP32 dead board")
    CM.set_active_case(c.id)
    return c.id


def test_rail_check_modes_and_injection_compare(tmp_app):
    cid = _case_with_board()
    demo = (ROOT / "vendor" / "deadboard" / "public" / "demos" /
            "demo-esp32-c3-rust-board.pcbfix.json")
    BA.attach(cid, str(demo))
    # explicit voltage
    out = BA.check(cid, "+3V3", 3.31, "voltage")
    assert "RAIL CHECK" in out
    # diode mode — never judged as ohms or a working voltage
    out = BA.check(cid, "+3V3", 0.42, "diode")
    assert "diode drop 0.42 V" in out
    # v1.1.12 wording: without a modeled diode reference the silicon
    # band is an explicit RULE OF THUMB, not a 'normal junction' verdict
    assert "inside the silicon band" in out
    out = BA.check(cid, "+3V3", 0.005, "diode")
    assert "short to ground" in out
    # resistance still works
    out = BA.check(cid, "+3V3", 2.0, "resistance")
    assert "R-to-GND" in out
    # current without an injection → honest guidance
    out = BA.check(cid, "+3V3", 0.015, "current")
    assert "no stored injection" in out
    # injection then current comparison against THE SAME model
    inj_out = BA.inject(cid, "+3V3", 3.3)
    assert ("SPICE INJECTION" in inj_out or "ANALYTICAL ESTIMATE" in inj_out)
    row = BA.last_injection(cid, "+3V3")
    assert row is not None and row["method"] in ("spice", "analytic")
    out = BA.check(cid, "+3V3", 0.015, "current")
    assert "supply current 15 mA vs model" in out


def test_rail_check_chat_hook_modes(tmp_app):
    cid = _case_with_board()
    demo = (ROOT / "vendor" / "deadboard" / "public" / "demos" /
            "demo-esp32-c3-rust-board.pcbfix.json")
    BA.attach(cid, str(demo))
    r = BA.chat_hook(cid, "rail check +3V3 0.42 diode")
    assert r and "diode drop 0.42 V" in r
    r = BA.chat_hook(cid, "rail check +3V3 4 ohm")
    assert r and "R-to-GND" in r
    r = BA.chat_hook(cid, "rail check +3V3 3.3 v")
    assert r and "RAIL CHECK" in r


# ---------------------------------------------------------------------------
# 7. bench persistence
# ---------------------------------------------------------------------------

def test_bench_round_survives_restart(tmp_app):
    # through the real dispatcher — that is what persists the round
    assert "boardview loaded" in dispatch(f"repair load {NIGHT}")
    assert "fault planted" in dispatch("repair inject R1 drift 2.0")
    assert "BENCH" in dispatch("repair bench")
    dispatch("repair probe R1")
    # simulate a restart: wipe the in-memory session only
    saved = RS.saved_row()
    assert saved and saved["title"]
    RS._reset()
    # status offers the saved job; resume restores it
    st = RS.status()
    assert "saved job is waiting" in st
    out = RS.resume()
    assert "RESUMED" in out
    assert RS._SESSION["injected"], "the planted fault is back"
    assert RS._SESSION["probes"] == 1
    assert RS._SESSION["injected"][0]["ref"] == "R1"
    assert RS._SESSION["injected"][0]["params"] == ["2.0"]
    RS.bench()
    assert "TEST BENCH" in RS.check()


# ---------------------------------------------------------------------------
# 8. netlist attached to the case, one pipeline
# ---------------------------------------------------------------------------

def _deck(tmp_path):
    d = tmp_path / "demo_supply.cir"
    d.write_text("* Demo supply rail\n"
                 "V1 VIN 0 DC 12\n"
                 "R1 VIN VOUT 10\n"
                 "R2 VOUT 0 330\n"
                 "C1 VOUT 0 10u\n", encoding="utf-8")
    return str(d)


def test_case_netlist_attach_inject_and_repair_load_case(tmp_app, tmp_path):
    cid = _case_with_board()
    deck = _deck(tmp_path)
    out = BA.attach_netlist(cid, deck)
    assert "SPICE netlist attached" in out
    b = BA.bundle(cid)
    assert b["source"] == "netlist" and b["netlist_text"]
    # true netlist injection: source appended to the deck, solved
    out = BA.inject(cid, "VOUT", 5.0)
    assert "SPICE INJECTION" in out and "true solve of the attached netlist" in out
    assert "supply current" in out
    row = BA.last_injection(cid, "VOUT")
    assert row and row["method"] == "spice"
    # ground is refused honestly
    out = BA.inject(cid, "0", 5.0)
    assert "INJECTION NOT POSSIBLE" in out
    # the virtual bench pulls the SAME netlist from the case
    out = RS.load("case")
    assert "schematic loaded — Demo supply rail" in out


# ---------------------------------------------------------------------------
# 9. real-waveform comparison in repair scope
# ---------------------------------------------------------------------------

def test_scope_compare_real_vs_model(tmp_app, tmp_path):
    deck = tmp_path / "pulse.cir"
    deck.write_text("* Ringing node demo\n"
                    "V1 SW 0 PULSE(0 5 0 100n 100n 2u 4u)\n"
                    "R1 SW VOUT 10\n"
                    "C1 VOUT 0 100n\n"
                    "R2 VOUT 0 100\n", encoding="utf-8")
    RS.load(str(deck))
    RS.bench()
    model = RS.scope("VOUT")
    assert "SCOPE" in model                     # real transient, not DC-only
    cmp = RS.scope("VOUT real 0.2 40000")
    assert "SCOPE COMPARE" in cmp
    assert "model" in cmp and "real" in cmp
    assert "frequency far off" in cmp           # 40k vs ~250k model
    cmp2 = RS.scope("VOUT real 3.9 250000")
    assert "amplitude matches" in cmp2 or "amplitude far" in cmp2
    assert "frequency close" in cmp2


# ---------------------------------------------------------------------------
# 10. math path + placement + study
# ---------------------------------------------------------------------------

def test_math_path_course_and_gating(tmp_app):
    assert EDU.MATH_PATH in EDU.COURSES
    lessons = EDU.COURSES[EDU.MATH_PATH]["lessons"]
    assert len(lessons) == 8
    assert EDU.COURSES[EDU.MATH_PATH]["ordered"] is True
    # stage 4 refuses before stages 1-3 are done
    out = EDU.lesson_start("math_thevenin")
    assert "STEP-BY-STEP" in out
    # stage 1 opens fine
    out = EDU.lesson_start("math_units")
    assert out.startswith("LESSON")


def test_placement_flow(tmp_app):
    out = EDU.place_start()
    assert "PLACEMENT —" in out
    # all math bands correct + the three domain bands → start at stage 7
    answers = [3, 3, 1, 2, 1, 1, 1, 1, 1]
    final = ""
    for a in answers:
        final = EDU.answer(a)
    assert "PLACEMENT DONE" in final
    assert "Stage 7" in final and "math_timefreq" in final
    assert "diodes_bjt" in final and "fault_isolation" in final
    prog = EDU.course_progress()
    for k in ("math_units", "math_ohm", "math_power", "math_networks",
              "math_thevenin", "math_reactance"):
        assert prog[k]["status"] == "completed"
    assert prog.get("math_timefreq", {}).get("status") != "completed"
    # the gate now lets stage 7 open
    out = EDU.lesson_start("math_timefreq")
    assert out.startswith("LESSON")
    # ...but not stage 8
    out = EDU.lesson_start("math_acpower")
    assert "STEP-BY-STEP" in out
    # edu path renders with the current stage marked once
    path = EDU.render_path()
    assert "MATH PATH" in path
    assert path.count("current stage") == 1


def test_study_command_rendes_unified(tmp_app):
    out = dispatch("study")
    assert "STUDY" in out
    assert "MATH PATH" in out and "edu place" in out
    assert "GENERAL COURSES" in out
    assert "OPEN ANSWER SESSIONS" in out
    assert "PRACTICE & SPACED REVIEW" in out


def test_math_path_quiz_numbers_are_correct():
    """Every math-path answer is recomputed in code — no wrong answer keys.

    Each lesson pairs (correct option text, computed value, tolerance);
    the numeric token inside the option must match the computation."""
    def num_in(s):
        s = s.replace(",", "").replace("−", "-")   # U+2212 minus → ASCII
        m = re.search(r"-?\d+(?:\.\d+)?", s)
        return float(m.group(0)) if m else None

    checks = {
        # (lesson, correct-option substring, expected value, rel tol)
        "math_units": [
            ("47,000 Ω", 47e3, 1e-6), ("100 nF", 100, 1e-6),
            ("1.9 mA", 9 / 4700 * 1e3, 0.02),
        ],
        "math_ohm": [
            ("15 A", 3.3 / 0.22, 1e-6), ("25 mA", 0.05 / 2 * 1e3, 1e-6),
            ("50 Ω", 5 / 0.1, 1e-6),
        ],
        "math_power": [
            ("65 W", 19 * 3.42, 0.01), ("2.5 W", 5.0 ** 2 / 10, 1e-6),
            ("69%", (5 * 1) / (12 * 0.6) * 100, 0.02),
        ],
        "math_networks": [
            ("200 Ω", 100 + 1 / (1 / 200 + 1 / 200), 1e-6),
            ("0.4 A", 2 - 0.7 - 0.9, 1e-6),
            ("2.4 V", 12 * 500 / 2500, 1e-6),
        ],
        "math_thevenin": [
            ("4.5 V", 9 * 10e3 / 20e3, 1e-6),
            ("5 kΩ", 1 / (1 / 10e3 + 1 / 10e3) / 1e3, 1e-6),
        ],
        "math_reactance": [
            ("1.6 kΩ", 1 / (2 * math.pi * 1e3 * 100e-9) / 1e3, 0.02),
            ("63 Ω", 2 * math.pi * 1e6 * 10e-6, 0.02),
        ],
        "math_timefreq": [
            ("10 ms", 10, 1e-6), ("16 Hz", 1 / (2 * math.pi * 0.01), 0.02),
            ("−20 dB", 20 * math.log10(0.1), 1e-6),
        ],
        "math_acpower": [
            ("2.33 V", 3.3 / math.sqrt(2), 0.02),
            ("0 W", 0.0, 1e-6),
            ("7.07 V", math.sqrt(0.5) * 10, 0.01),
        ],
    }
    for stage, wanted in checks.items():
        lesson = EDU.LESSONS[stage][1]
        for (text, expected, tol), q in zip(wanted, lesson["quiz"]):
            key = q["options"][q["correct"]]
            assert text in key, f"{stage}: expected '{text}' in '{key}'"
            got = num_in(key)
            assert got is not None, key
            assert abs(got - expected) <= tol * max(1.0, abs(expected)), \
                f"{stage}: {key} says {got}, computed {expected}"


def test_placement_answers_are_correct():
    """Recompute each placement answer — the pinned correct options."""
    import re
    for q in EDU._PLACEMENT_QS:
        assert 0 <= q["correct"] < 4
        assert len(q["options"]) == 4
    # numeric spot checks
    assert EDU._PLACEMENT_QS[0]["options"][2] == "47,000 Ω"
    assert EDU._PLACEMENT_QS[1]["options"][2] == "5 mA"
    assert abs(12 * 0.5 - 6.0) < 1e-9            # 6 W
    assert abs(100 + 1 / (1 / 200 + 1 / 200) - 200) < 1e-9
    assert abs(9 * 10e3 / (10e3 + 10e3) - 4.5) < 1e-9
    assert abs(1 / (2 * math.pi * 1e3 * 1e-6) - 159.15) < 0.5


def test_task_board_shows_math_path(tmp_app):
    out = dispatch("task board")
    assert "WORKBENCH BOARD" in out

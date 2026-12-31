"""Tests for the v1.1 campus (edu) gamification layer."""
from __future__ import annotations

import pytest

from eda import database
from eda import edu as EDU


def test_level_curve():
    assert EDU.level_of(0) == 1
    assert EDU.level_of(49) == 1   # level 2 floor = 50 XP (triangular curve)
    assert EDU.level_of(50) == 2
    # monotonic growth
    xs = [0, 50, 150, 400, 1000, 5000]
    levels = [EDU.level_of(x) for x in xs]
    assert levels == sorted(levels)
    assert EDU.level_of(10_000_000) >= 50
    assert EDU.xp_for_level(1) == 0
    assert EDU.xp_for_level(EDU.level_of(10_000)) <= 10_000


def test_award_xp_and_badges(tmp_app):
    b = EDU.award(10, "exercise solved", "exercise", 1)
    assert b["xp"] == 10
    b = EDU.award(100, "big solve")
    assert b["xp"] == 110
    keys = {x["key"] for x in EDU.badge_list()}
    assert "first_steps" in keys and "scholar_100" in keys


def test_streak_counts_consecutive_days(tmp_app):
    from datetime import date, timedelta
    today = date.today()
    # three consecutive days including today
    for d in (0, 1, 2):
        day = (today - timedelta(days=d)).isoformat()
        database.execute(
            "INSERT OR REPLACE INTO daily_activity(day, profile_id, xp, events) "
            "VALUES(?,?,?,1)", (day, EDU._profile_id(), 30 + d))
    cur, best = EDU.streaks()
    assert cur >= 3 and best >= 3


def test_lesson_flow_completes_and_awards(tmp_app):
    out = EDU.lesson_start("units_math")
    assert "SI units" in out and "Q1." in out
    # find the correct answers by looking them up from the course bank
    _ck, lesson = EDU.LESSONS["units_math"]
    for i, q in enumerate(lesson["quiz"], 1):
        out = EDU.lesson_answer(q["correct"] + 1)
    assert "completed" in out
    prog = EDU.course_progress()
    assert prog["units_math"]["status"] == "completed"
    assert prog["units_math"]["score"] == 1.0
    # XP awarded: 3 × question + completion + perfect bonus
    assert EDU.total_xp() >= 3 * EDU.XP["lesson_question_correct"] \
        + EDU.XP["lesson_complete"] + EDU.XP["lesson_perfect"]
    keys = {x["key"] for x in EDU.badge_list()}
    assert "lesson_first" in keys


def test_lesson_wrong_answer_still_advances(tmp_app):
    EDU.lesson_start("ohm_kirchhoff")
    out = EDU.lesson_answer(3)  # the answers are index 0 → 3 is wrong
    assert "Correct answer was 1)" in out
    st = database.query_one("SELECT * FROM quiz_state")
    assert st["cursor"] == 1 and st["correct_count"] == 0


def test_courses_catalog(tmp_app):
    text = EDU.render_courses()
    for course in ("Electronics Foundations", "Components & ICs",
                   "Power Systems", "Repair Skills",
                   "Electronics Math Path"):
        assert course in text
    n_lessons = sum(len(c["lessons"]) for c in EDU.COURSES.values())
    assert n_lessons == 26   # 16 general + 8 math stages + 2 advanced lab lessons
    # every question is a well-formed MCQ
    for ck, c in EDU.COURSES.items():
        for l in c["lessons"]:
            assert len(l["theory"]) >= 3
            for q in l["quiz"]:
                assert len(q["options"]) == 4
                assert 0 <= q["correct"] < 4
                assert len(set(q["options"])) == 4

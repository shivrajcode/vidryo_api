from decimal import Decimal

import pytest

from app.modules.report_cards.facts import SubjectMark, compute_facts, facts_to_prompt


def m(subject: str, obtained: int, full: int = 100) -> SubjectMark:
    return SubjectMark(subject, Decimal(obtained), Decimal(full))


NOW = [m("English", 82), m("Mathematics", 91), m("Science", 64), m("Nepali", 35)]
BEFORE = [m("English", 70), m("Mathematics", 72), m("Science", 66), m("Nepali", 40)]


def test_averages_strengths_and_weaknesses_from_marks():
    f = compute_facts(student_name="Sita Rai", class_name="Grade 8 A", exam_name="Second Terminal", marks=NOW)
    assert f["average_percent"] == 68.0          # (82+91+64+35)/400
    assert f["strongest_subjects"] == ["Mathematics", "English"]
    assert f["weakest_subjects"] == ["Nepali", "Science"]
    assert f["subjects_below_pass"] == ["Nepali"]
    assert f["previous"] is None and f["attendance"] is None and f["homework"] is None


def test_percent_uses_full_marks():
    f = compute_facts(student_name="X", class_name="C", exam_name="E", marks=[m("Art", 40, 50)])
    assert f["subjects"][0]["percent"] == 80.0


def test_trend_against_previous_exam():
    f = compute_facts(student_name="X", class_name="C", exam_name="Second", marks=NOW,
                      previous_exam_name="First", previous_marks=BEFORE)
    p = f["previous"]
    assert p["average_percent"] == 62.0 and p["change_points"] == 6.0 and p["trend"] == "improved"
    assert p["most_improved_subject"] == {"subject": "Mathematics", "change_points": 19.0}
    assert p["most_declined_subject"] == {"subject": "Nepali", "change_points": -5.0}


def test_small_change_is_steady():
    f = compute_facts(student_name="X", class_name="C", exam_name="E2", marks=[m("A", 71)],
                      previous_exam_name="E1", previous_marks=[m("A", 70)])
    assert f["previous"]["trend"] == "steady"


def test_attendance_and_homework_counts():
    f = compute_facts(
        student_name="X", class_name="C", exam_name="E", marks=[m("A", 50)],
        attendance_statuses=["present"] * 8 + ["late", "absent", "excused"],
        homework_statuses=["submitted", "late", "missing", "missing"],
    )
    assert f["attendance"] == {"days_attended": 9, "days_recorded": 10, "days_absent": 1, "percent": 90.0}
    assert f["homework"] == {"completed": 2, "assigned": 4, "missing": 2, "percent": 50.0}


def test_no_marks_is_an_error():
    with pytest.raises(ValueError):
        compute_facts(student_name="X", class_name="C", exam_name="E", marks=[])


def test_prompt_contains_only_computed_numbers_and_language():
    f = compute_facts(student_name="Sita Rai", class_name="Grade 8 A", exam_name="Second", marks=NOW,
                      previous_exam_name="First", previous_marks=BEFORE)
    p = facts_to_prompt(f, "ne")
    assert "Average: 68.0%" in p and "improved (+6.0 points" in p
    assert "Nepali (Devanagari script)" in p
    assert "English." in facts_to_prompt(f, "en")

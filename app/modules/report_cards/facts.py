"""Report-card facts. Every number here is calculated by code; the AI only
turns these facts into words. Pure functions, no I/O.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

PASS_PERCENT = Decimal(40)
STEADY_BAND = Decimal(3)  # +/- points treated as "steady"


@dataclass(frozen=True)
class SubjectMark:
    subject: str
    obtained: Decimal
    full: Decimal

    @property
    def percent(self) -> Decimal:
        return self.obtained * 100 / self.full if self.full else Decimal(0)


def _r(x: Decimal) -> float:
    return float(x.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def _average(marks: Iterable[SubjectMark]) -> Decimal | None:
    marks = list(marks)
    full = sum((m.full for m in marks), Decimal(0))
    if not marks or full == 0:
        return None
    return sum((m.obtained for m in marks), Decimal(0)) * 100 / full


def compute_facts(
    *,
    student_name: str,
    class_name: str,
    exam_name: str,
    marks: list[SubjectMark],
    previous_exam_name: str | None = None,
    previous_marks: list[SubjectMark] | None = None,
    attendance_statuses: Iterable[str] = (),
    homework_statuses: Iterable[str] = (),
) -> dict:
    """Build the facts dict stored in report_card_comments.facts."""
    if not marks:
        raise ValueError("No marks for this student in this exam")

    avg = _average(marks)
    ranked = sorted(marks, key=lambda m: (m.percent, m.subject), reverse=True)
    above = [m for m in ranked if m.percent >= avg]
    below = [m for m in reversed(ranked) if m.percent < avg]

    facts: dict = {
        "student_name": student_name,
        "class": class_name,
        "exam": exam_name,
        "subjects": [
            {"subject": m.subject, "marks": float(m.obtained), "full_marks": float(m.full),
             "percent": _r(m.percent)}
            for m in sorted(marks, key=lambda m: m.subject)
        ],
        "average_percent": _r(avg),
        "strongest_subjects": [m.subject for m in above[:2]],
        "weakest_subjects": [m.subject for m in below[:2]],
        "subjects_below_pass": sorted(m.subject for m in marks if m.percent < PASS_PERCENT),
        "pass_percent": float(PASS_PERCENT),
    }

    # ---- trend vs previous exam ----
    prev_avg = _average(previous_marks or [])
    if previous_exam_name and prev_avg is not None:
        change = avg - prev_avg
        trend = "steady" if abs(change) < STEADY_BAND else ("improved" if change > 0 else "declined")
        prev_by_subject = {m.subject: m.percent for m in previous_marks or []}
        deltas = sorted(
            ((m.subject, m.percent - prev_by_subject[m.subject]) for m in marks if m.subject in prev_by_subject),
            key=lambda x: (x[1], x[0]),
        )
        facts["previous"] = {
            "exam": previous_exam_name,
            "average_percent": _r(prev_avg),
            "change_points": _r(change),
            "trend": trend,
            "most_improved_subject": (
                {"subject": deltas[-1][0], "change_points": _r(deltas[-1][1])}
                if deltas and deltas[-1][1] > 0 else None
            ),
            "most_declined_subject": (
                {"subject": deltas[0][0], "change_points": _r(deltas[0][1])}
                if deltas and deltas[0][1] < 0 else None
            ),
        }
    else:
        facts["previous"] = None

    # ---- attendance: present + late count as attended; excused days are not counted ----
    statuses = [s for s in attendance_statuses if s != "excused"]
    if statuses:
        attended = sum(1 for s in statuses if s in ("present", "late"))
        facts["attendance"] = {
            "days_attended": attended,
            "days_recorded": len(statuses),
            "days_absent": sum(1 for s in statuses if s == "absent"),
            "percent": _r(Decimal(attended) * 100 / len(statuses)),
        }
    else:
        facts["attendance"] = None

    # ---- homework: submitted + late count as done ----
    hw = list(homework_statuses)
    if hw:
        done = sum(1 for s in hw if s in ("submitted", "late"))
        facts["homework"] = {
            "completed": done,
            "assigned": len(hw),
            "missing": sum(1 for s in hw if s == "missing"),
            "percent": _r(Decimal(done) * 100 / len(hw)),
        }
    else:
        facts["homework"] = None

    return facts


def facts_to_prompt(facts: dict, language: str = "en") -> str:
    """Turn facts into the user prompt for the AI. Names here are masked by the gateway."""
    lines = [
        f"Student: {facts['student_name']}",
        f"Class: {facts['class']}   Exam: {facts['exam']}",
        f"Average: {facts['average_percent']}%",
        "Subjects: " + ", ".join(f"{s['subject']} {s['percent']}%" for s in facts["subjects"]),
        f"Strongest: {', '.join(facts['strongest_subjects']) or 'none'}",
        f"Needs work: {', '.join(facts['weakest_subjects']) or 'none'}",
    ]
    if facts["subjects_below_pass"]:
        lines.append(f"Below pass mark ({facts['pass_percent']:.0f}%): {', '.join(facts['subjects_below_pass'])}")
    prev = facts.get("previous")
    if prev:
        lines.append(
            f"Compared with {prev['exam']}: {prev['trend']} ({prev['change_points']:+} points, "
            f"was {prev['average_percent']}%)"
        )
        if prev.get("most_improved_subject"):
            s = prev["most_improved_subject"]
            lines.append(f"Most improved: {s['subject']} ({s['change_points']:+} points)")
        if prev.get("most_declined_subject"):
            s = prev["most_declined_subject"]
            lines.append(f"Most declined: {s['subject']} ({s['change_points']:+} points)")
    if facts.get("attendance"):
        a = facts["attendance"]
        lines.append(f"Attendance: {a['percent']}% ({a['days_attended']}/{a['days_recorded']} days)")
    if facts.get("homework"):
        h = facts["homework"]
        lines.append(f"Homework completed: {h['percent']}% ({h['completed']}/{h['assigned']}, {h['missing']} missing)")

    lang = "Nepali (Devanagari script)" if language == "ne" else "English"
    return (
        "Write the teacher's comment for this student's report card.\n\n"
        + "\n".join(lines)
        + f"\n\nWrite it in {lang}."
    )

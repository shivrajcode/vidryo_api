"""Create (or refresh) demo data and demo logins in the Supabase project.

    python -m scripts.seed_demo

Safe to run many times: every row has a fixed id derived from its natural
key, so re-running updates instead of duplicating. Needs SUPABASE_SECRET_KEY
and DEMO_PASSWORD in .env. Refuses to run unless APP_ENV=local.

Creates two schools:
  DEMO-A  full data: 2 classes, 14 students, 5 subjects, 2 exams,
          attendance + homework for the second term, logins for every role
  DEMO-B  small school used to show tenant isolation
"""

from __future__ import annotations

import asyncio
import random
import sys
import uuid
from datetime import date, timedelta

from supabase import AsyncClient

from app.core.config import get_settings
from app.core.demo import DEMO_ACCOUNTS
from app.core.supabase import init_supabase

NS = uuid.UUID("6f1d4a52-6a35-4f0e-9a43-2a7f1b0c9d11")
ACADEMIC_YEAR = "2083"
SUBJECTS = ["English", "Nepali", "Mathematics", "Science", "Social Studies"]

TERM1 = ("First Terminal", date(2026, 8, 10), date(2026, 8, 20))
TERM2 = ("Second Terminal", date(2026, 11, 20), date(2026, 11, 30))
TERM2_WINDOW = (date(2026, 8, 21), date(2026, 11, 30))

STUDENTS_A = {
    "Grade 8": [
        "Aarav Shrestha", "Sita Rai", "Prabin Magar", "Anjali Thapa",
        "Roshan Bhandari", "Puja Khadka", "Nabin Gurung", "Srijana Basnet",
    ],
    "Grade 9": [
        "Kiran Poudel", "Asmita Lama", "Suman KC", "Rita Maharjan",
        "Bibek Ghimire", "Nisha Tamang",
    ],
}
STUDENTS_B = ["Tenzing Sherpa", "Laxmi Chaudhary", "Dipesh Yadav", "Sarita Joshi"]

# Shapes so report-card comments have something to say:
# (ability %, change from term 1 to term 2, attendance rate, homework rate)
PROFILES = [
    (68, +12, 0.97, 0.95),  # improving strongly
    (88, +2, 0.98, 1.00),   # consistent top student
    (74, -11, 0.80, 0.60),  # declining, missing homework
    (55, +5, 0.90, 0.85),
    (38, -3, 0.72, 0.50),   # struggling
    (80, 0, 0.94, 0.90),
    (62, +8, 0.88, 0.80),
    (92, -2, 0.99, 1.00),
]


def sid(*parts: object) -> str:
    return str(uuid.uuid5(NS, ":".join(str(p) for p in parts)))


async def upsert(sb: AsyncClient, table: str, rows: list[dict], on_conflict: str = "id") -> None:
    for i in range(0, len(rows), 500):
        await sb.table(table).upsert(rows[i : i + 500], on_conflict=on_conflict).execute()


async def ensure_user(sb: AsyncClient, email: str, password: str, existing: dict[str, str]) -> str:
    if email in existing:
        await sb.auth.admin.update_user_by_id(existing[email], {"password": password})
        return existing[email]
    res = await sb.auth.admin.create_user({"email": email, "password": password, "email_confirm": True})
    return res.user.id


def school_days(start: date, end: date) -> list[date]:
    # Nepal schools: Saturday off
    days, d = [], start
    while d <= end:
        if d.weekday() != 5:
            days.append(d)
        d += timedelta(days=1)
    return days


async def main() -> None:
    settings = get_settings()
    if not settings.is_local:
        sys.exit("Refusing to seed: APP_ENV is not 'local'.")
    if settings.demo_password is None:
        sys.exit("Set DEMO_PASSWORD in .env first.")
    password = settings.demo_password.get_secret_value()
    sb = await init_supabase()
    rng = random.Random(2083)

    # ---------------- schools & limits ----------------
    schools = {
        "DEMO-A": {"id": sid("school", "DEMO-A"), "name": "Shree Vidyro Demo Secondary School",
                   "code": "DEMO-A", "address": "Kathmandu", "phone": "01-4000000"},
        "DEMO-B": {"id": sid("school", "DEMO-B"), "name": "Himalaya Demo Academy",
                   "code": "DEMO-B", "address": "Pokhara", "phone": "061-500000"},
    }
    await upsert(sb, "schools", list(schools.values()))
    a, b = schools["DEMO-A"]["id"], schools["DEMO-B"]["id"]
    await upsert(sb, "school_ai_limits", [
        {"school_id": a, "monthly_cost_limit_usd": 5, "monthly_request_limit": 2000,
         "daily_request_limit": 200, "alert_threshold_pct": 80, "hard_block": True},
        {"school_id": b, "monthly_cost_limit_usd": 2, "monthly_request_limit": 300,
         "daily_request_limit": 30, "alert_threshold_pct": 80, "hard_block": True},
    ], on_conflict="school_id")

    # ---------------- auth users & profiles ----------------
    existing = {u.email: u.id for u in await sb.auth.admin.list_users(per_page=1000)}
    user_ids: dict[str, str] = {}
    for acc in DEMO_ACCOUNTS:
        user_ids[acc.email] = await ensure_user(sb, acc.email, password, existing)
    await upsert(sb, "profiles", [
        {"id": user_ids[acc.email], "role": acc.role, "full_name": acc.full_name,
         "school_id": schools[acc.school]["id"] if acc.school else None}
        for acc in DEMO_ACCOUNTS
    ])

    # ---------------- staff ----------------
    staff = [
        ("A", "Sunita Karki", "Teacher", "teaching", 42000, user_ids["teacher@vidyro.test"]),
        ("A", "Bikash Thapa", "Teacher", "teaching", 40000, None),
        ("A", "Mina Gurung", "Principal", "admin", 65000, user_ids["admin@vidyro.test"]),
        ("A", "Ramesh Adhikari", "Accountant", "accounts", 38000, user_ids["accountant@vidyro.test"]),
        ("A", "Kamala Tamang", "Receptionist", "reception", 28000, user_ids["staff@vidyro.test"]),
        ("B", "Pemba Sherpa", "Principal", "admin", 60000, user_ids["adminb@vidyro.test"]),
        ("B", "Gita Pandey", "Teacher", "teaching", 39000, None),
    ]
    staff_rows = [
        {"id": sid("staff", s, n), "school_id": a if s == "A" else b, "full_name": n,
         "designation": d, "department": dep, "basic_salary": sal, "profile_id": pid,
         "joined_on": "2022-04-14"}
        for s, n, d, dep, sal, pid in staff
    ]
    await upsert(sb, "staff_members", staff_rows)
    st = {r["full_name"]: r["id"] for r in staff_rows}

    # ---------------- classes & subjects ----------------
    classes = {
        ("A", "Grade 8"): st["Sunita Karki"],
        ("A", "Grade 9"): st["Bikash Thapa"],
        ("B", "Grade 8"): st["Gita Pandey"],
    }
    class_rows = [
        {"id": sid("class", s, n), "school_id": a if s == "A" else b, "name": n, "section": "A",
         "academic_year": ACADEMIC_YEAR, "class_teacher_id": t}
        for (s, n), t in classes.items()
    ]
    await upsert(sb, "classes", class_rows)
    subj_rows = [
        {"id": sid("subject", s, name), "school_id": a if s == "A" else b, "name": name,
         "code": name[:3].upper()}
        for s in ("A", "B") for name in SUBJECTS
    ]
    await upsert(sb, "subjects", subj_rows)

    def teacher_for(school: str, cls: str, subject: str) -> str:
        if school == "B":
            return st["Gita Pandey"]
        if subject in ("English", "Nepali", "Social Studies"):
            return st["Sunita Karki"]
        return st["Bikash Thapa"]

    await upsert(sb, "class_subjects", [
        {"id": sid("cs", s, c, subj), "school_id": a if s == "A" else b,
         "class_id": sid("class", s, c), "subject_id": sid("subject", s, subj),
         "teacher_id": teacher_for(s, c, subj)}
        for (s, c) in classes for subj in SUBJECTS
    ])

    # ---------------- students ----------------
    roster: list[tuple[str, str, str, int]] = []  # (school, class, name, profile index)
    for cls, names in STUDENTS_A.items():
        roster += [("A", cls, n, i) for i, n in enumerate(names)]
    roster += [("B", "Grade 8", n, i) for i, n in enumerate(STUDENTS_B)]

    student_rows = []
    for s, cls, name, i in roster:
        grade = cls.split()[-1]
        student_rows.append({
            "id": sid("student", s, name), "school_id": a if s == "A" else b,
            "class_id": sid("class", s, cls), "full_name": name,
            "student_code": f"{'VDA' if s == 'A' else 'HDA'}-{grade}-{i + 1:03d}",
            "roll_no": i + 1, "gender": "female" if name.split()[0] in
            {"Sita", "Anjali", "Puja", "Srijana", "Asmita", "Rita", "Nisha", "Laxmi", "Sarita"} else "male",
            "date_of_birth": f"20{12 if grade == '8' else 11}-0{(i % 9) + 1}-15",
            "profile_id": user_ids["student@vidyro.test"] if name == "Aarav Shrestha" else None,
        })
    await upsert(sb, "students", student_rows)
    aarav = sid("student", "A", "Aarav Shrestha")
    await upsert(sb, "parent_students", [
        {"parent_profile_id": user_ids["parent@vidyro.test"], "student_id": aarav,
         "school_id": a, "relation": "father"},
    ], on_conflict="parent_profile_id,student_id")

    # ---------------- exams & marks ----------------
    exam_rows = []
    for s in ("A", "B"):
        for name, start, end in (TERM1, TERM2):
            exam_rows.append({"id": sid("exam", s, name), "school_id": a if s == "A" else b,
                              "name": name, "academic_year": ACADEMIC_YEAR,
                              "start_date": start.isoformat(), "end_date": end.isoformat()})
    await upsert(sb, "exams", exam_rows)

    results = []
    for s, cls, name, i in roster:
        ability, change, _, _ = PROFILES[i % len(PROFILES)]
        for subj in SUBJECTS:
            bias = rng.randint(-8, 8)
            for term, delta in ((TERM1[0], 0), (TERM2[0], change)):
                marks = max(5, min(100, ability + bias + delta + rng.randint(-4, 4)))
                results.append({
                    "id": sid("result", s, name, term, subj), "school_id": a if s == "A" else b,
                    "exam_id": sid("exam", s, term), "student_id": sid("student", s, name),
                    "subject_id": sid("subject", s, subj), "marks_obtained": marks, "full_marks": 100,
                })
    await upsert(sb, "exam_results", results)

    # ---------------- attendance (second term window) ----------------
    days = school_days(*TERM2_WINDOW)
    attendance = []
    for s, cls, name, i in roster:
        rate = PROFILES[i % len(PROFILES)][2]
        for d in days:
            r = rng.random()
            status = "present" if r < rate else ("late" if r < rate + 0.03 else "absent")
            attendance.append({
                "id": sid("att", s, name, d), "school_id": a if s == "A" else b,
                "student_id": sid("student", s, name), "class_id": sid("class", s, cls),
                "date": d.isoformat(), "status": status,
            })
    await upsert(sb, "attendance_records", attendance)

    # ---------------- homework (second term window) ----------------
    assignments, submissions = [], []
    for (s, cls) in classes:
        for k in range(8):
            due = TERM2_WINDOW[0] + timedelta(days=10 + k * 12)
            subj = SUBJECTS[k % len(SUBJECTS)]
            aid = sid("assignment", s, cls, k)
            assignments.append({
                "id": aid, "school_id": a if s == "A" else b, "class_id": sid("class", s, cls),
                "subject_id": sid("subject", s, subj), "title": f"{subj} worksheet {k + 1}",
                "assigned_by": teacher_for(s, cls, subj),
                "assigned_on": (due - timedelta(days=5)).isoformat(), "due_date": due.isoformat(),
            })
            for s2, cls2, name, i in roster:
                if (s2, cls2) != (s, cls):
                    continue
                rate = PROFILES[i % len(PROFILES)][3]
                r = rng.random()
                status = "submitted" if r < rate else ("late" if r < rate + 0.05 else "missing")
                submissions.append({
                    "id": sid("submission", aid, name), "school_id": a if s == "A" else b,
                    "assignment_id": aid, "student_id": sid("student", s2, name), "status": status,
                    "submitted_at": None if status == "missing" else f"{due.isoformat()}T09:00:00+05:45",
                })
    await upsert(sb, "assignments", assignments)
    await upsert(sb, "assignment_submissions", submissions)

    print(f"Seeded: 2 schools, {len(student_rows)} students, {len(results)} marks, "
          f"{len(attendance)} attendance rows, {len(submissions)} homework submissions.")
    print("Demo logins (password = DEMO_PASSWORD in .env):")
    for acc in DEMO_ACCOUNTS:
        print(f"  {acc.label:<18} {acc.email}")


if __name__ == "__main__":
    asyncio.run(main())

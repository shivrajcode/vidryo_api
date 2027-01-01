"""Taking attendance and reading it back.

Teachers work with the classes they are class teacher of; school admins with
every class in their school. All counts and percentages are computed here.
"""

from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException

from app.core.auth import User
from app.modules.notifications import events
from app.modules.report_cards.facts import attendance_facts

from .schemas import ClassToday, ReportOut, ReportRow, RosterOut, RosterRow, SaveIn, TodayOut

KATHMANDU = timezone(timedelta(hours=5, minutes=45))
PAGE = 1000


def today() -> date:
    return datetime.now(KATHMANDU).date()


def is_holiday(day: date) -> bool:
    return day.weekday() == 5  # Saturday


def percent(statuses) -> float | None:
    facts = attendance_facts(statuses)
    return float(facts["percent"]) if facts else None


class AttendanceService:
    def __init__(self, db) -> None:
        self._db = db

    async def _all(self, make_query) -> list[dict]:
        rows: list[dict] = []
        while True:
            data = (await make_query().order("id").range(len(rows), len(rows) + PAGE - 1).execute()).data or []
            rows += data
            if len(data) < PAGE:
                return rows

    # ---------- scope ----------
    async def classes(self, user: User) -> list[dict]:
        """Classes this person may mark and ask about: [{id, label, academic_year}]."""
        if user.role not in ("teacher", "school_admin") or not user.school_id:
            raise HTTPException(403, "Only teachers and school admins can use attendance")
        school = str(user.school_id)
        staff_ids = None
        if user.role == "teacher":
            staff = (
                await self._db.table("staff_members").select("id")
                .eq("profile_id", str(user.id)).eq("school_id", school).execute()
            ).data or []
            if not staff:
                return []
            staff_ids = [s["id"] for s in staff]

        def query():
            q = self._db.table("classes").select("id, name, section, academic_year").eq("school_id", school)
            return q.in_("class_teacher_id", staff_ids) if staff_ids else q

        rows = await self._all(query)
        rows.sort(key=lambda c: (c["name"], c["section"], c["academic_year"]))
        return [{"id": c["id"], "label": f"{c['name']} {c['section']}", "academic_year": c["academic_year"]} for c in rows]

    async def _class(self, user: User, class_id: UUID) -> dict:
        found = next((c for c in await self.classes(user) if c["id"] == str(class_id)), None)
        if found is None:
            raise HTTPException(404, "Class not found")
        return found

    async def students(self, user: User, class_ids: list[str]) -> list[dict]:
        if not class_ids:
            return []
        rows = await self._all(lambda: (
            self._db.table("students").select("id, full_name, student_code, roll_no, class_id")
            .eq("school_id", str(user.school_id)).in_("class_id", class_ids).eq("is_active", True)
        ))
        return sorted(rows, key=lambda s: (s["roll_no"] is None, s["roll_no"] or 0, s["full_name"]))

    async def records(self, user: User, class_ids: list[str], start: date, end: date) -> list[dict]:
        if not class_ids:
            return []
        return await self._all(lambda: (
            self._db.table("attendance_records").select("id, student_id, class_id, date, status, marked_at")
            .eq("school_id", str(user.school_id)).in_("class_id", class_ids)
            .gte("date", str(start)).lte("date", str(end))
        ))

    # ---------- pages ----------
    async def today(self, user: User) -> TodayOut:
        day = today()
        classes = await self.classes(user)
        ids = [c["id"] for c in classes]
        students = await self.students(user, ids)
        active = {s["id"] for s in students}
        size = Counter(s["class_id"] for s in students)
        by_class: dict[str, Counter] = defaultdict(Counter)
        for r in await self.records(user, ids, day, day):
            if r["student_id"] in active:
                by_class[r["class_id"]][r["status"]] += 1
        return TodayOut(date=day, is_holiday=is_holiday(day), classes=[
            ClassToday(**c, students=size[c["id"]], marked=by_class[c["id"]].total(),
                       present=by_class[c["id"]]["present"] + by_class[c["id"]]["late"],
                       absent=by_class[c["id"]]["absent"])
            for c in classes
        ])

    async def roster(self, user: User, class_id: UUID, day: date) -> RosterOut:
        self._not_future(day)
        cls = await self._class(user, class_id)
        students = await self.students(user, [cls["id"]])
        records = {r["student_id"]: r for r in await self.records(user, [cls["id"]], day, day)}
        return RosterOut(
            date=day, is_holiday=is_holiday(day),
            last_marked_at=max((r["marked_at"] for r in records.values()), default=None),
            rows=[RosterRow(
                student_id=s["id"], full_name=s["full_name"], student_code=s["student_code"], roll_no=s["roll_no"],
                status=records[s["id"]]["status"] if s["id"] in records else None,
            ) for s in students],
        )

    async def save(self, user: User, body: SaveIn) -> None:
        self._not_future(body.date)
        cls = await self._class(user, body.class_id)
        names = {s["id"]: s["full_name"] for s in await self.students(user, [cls["id"]])}
        given = {str(e.student_id) for e in body.entries}
        if given != set(names):
            # A half-marked class would look complete in reports, so save all or nothing.
            raise HTTPException(409, "The class list has changed or some students are not marked. Reload and try again.")
        now = datetime.now(UTC).isoformat()
        await self._db.table("attendance_records").upsert([
            {"school_id": str(user.school_id), "class_id": cls["id"], "student_id": str(e.student_id),
             "date": str(body.date), "status": e.status, "marked_by": str(user.id), "marked_at": now}
            for e in body.entries
        ], on_conflict="student_id,date").execute()
        await events.attendance_saved(
            self._db, str(user.school_id), cls["id"], body.date, names,
            {str(e.student_id) for e in body.entries if e.status == "absent"}, today(),
        )

    async def report(self, user: User, class_id: UUID, start: date, end: date) -> ReportOut:
        if start > end or (end - start).days > 366:
            raise HTTPException(422, "Choose a period of up to one year, with the start before the end")
        cls = await self._class(user, class_id)
        students = await self.students(user, [cls["id"]])
        records = await self.records(user, [cls["id"]], start, end)
        by_student: dict[str, list[str]] = defaultdict(list)
        for r in records:
            by_student[r["student_id"]].append(r["status"])
        rows = []
        for s in students:
            n = Counter(by_student[s["id"]])
            rows.append(ReportRow(
                student_id=s["id"], full_name=s["full_name"], roll_no=s["roll_no"], present=n["present"],
                late=n["late"], absent=n["absent"], excused=n["excused"], percent=percent(by_student[s["id"]]),
            ))
        active = [st for s in students for st in by_student[s["id"]]]
        return ReportOut(start=start, end=end, days_marked=len({r["date"] for r in records}),
                         percent=percent(active), rows=rows)

    @staticmethod
    def _not_future(day: date) -> None:
        if day > today():
            raise HTTPException(422, "Attendance cannot be taken for a future date")

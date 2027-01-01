"""Numbers for the family and platform dashboards. Owner: Shivraj.

The family view reuses the family assistant's record readers, so the dashboard and the
assistant always show the same figures. The platform view is for the super admin:
counts per school, never a name or a record. Nothing here calls the AI.
"""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.auth import CurrentUser, User, require_roles
from app.core.supabase import get_supabase
from app.modules.assistant.records import cards_for
from app.modules.assistant.service import students_for

router = APIRouter()

MAX_LIST = 4


class DueHomework(BaseModel):
    title: str
    subject: str | None
    due: str


class ChildOut(BaseModel):
    student_id: str
    full_name: str
    class_label: str | None
    attendance_percent: float | None
    days_absent: int
    days_marked: int
    fees_outstanding: str | None
    fees_next_due: str | None
    homework: list[DueHomework]
    homework_due: int
    next_exam: str | None
    next_exam_date: str | None


@router.get("/family")
async def family(user: CurrentUser) -> list[ChildOut]:
    """This month's picture for each linked child (or the student themselves)."""
    db = get_supabase()
    children = await students_for(db, user)  # refuses anyone who is not a parent or student

    async def one(child: dict) -> ChildOut:
        cards = {c["type"]: c for c in await cards_for(
            db, user, child, "", ["attendance", "fees", "homework", "exams"], "en")}
        attendance, fees = cards["attendance"]["metrics"], cards["fees"]["metrics"]
        todo = [r for r in cards["homework"]["rows"] if r["Submission"] not in ("submitted", "late")]
        exam = next((r for r in cards["exams"]["rows"] if r["Starts"]), None)
        cls = child.get("classes")
        return ChildOut(
            student_id=child["id"], full_name=child["full_name"],
            class_label=f"{cls['name']} {cls['section']}" if cls else None,
            attendance_percent=attendance["Attendance (%)"], days_absent=attendance["Absent"],
            days_marked=attendance["Marked days"],
            fees_outstanding=fees.get("Outstanding"), fees_next_due=fees.get("Next due"),
            homework=[DueHomework(title=r["Assignment"], subject=r["Subject"], due=r["Due"]) for r in todo[:MAX_LIST]],
            homework_due=len(todo),
            next_exam=exam["Exam"] if exam else None, next_exam_date=exam["Starts"] if exam else None,
        )

    return list(await asyncio.gather(*(one(c) for c in children)))


class SchoolCounts(BaseModel):
    id: str
    name: str
    code: str
    is_active: bool
    joined: str
    students: int
    classes: int
    staff: int
    logins: int


@router.get("/platform")
async def platform(_: Annotated[User, Depends(require_roles("super_admin"))]) -> list[SchoolCounts]:
    """How big each school on the platform is."""
    db = get_supabase()
    rows: list[dict] = []
    while True:  # Supabase returns at most 1000 rows at a time
        page = (
            await db.table("schools")
            .select("id, name, code, is_active, created_at, "
                    "students(count), classes(count), staff_members(count), profiles(count)")
            .eq("students.is_active", True).eq("staff_members.is_active", True)
            .order("name").order("id").range(len(rows), len(rows) + 999).execute()
        ).data or []
        rows += page
        if len(page) < 1000:
            break

    def count(row: dict, table: str) -> int:
        return row[table][0]["count"] if row[table] else 0

    return [SchoolCounts(
        id=r["id"], name=r["name"], code=r["code"], is_active=r["is_active"], joined=r["created_at"][:10],
        students=count(r, "students"), classes=count(r, "classes"), staff=count(r, "staff_members"),
        logins=count(r, "profiles"),
    ) for r in rows]

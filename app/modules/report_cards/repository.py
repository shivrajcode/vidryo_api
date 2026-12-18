"""Database access for report-card comments (Supabase, secret key).

All queries that take ids from a request are re-checked against the
caller's school in the service layer before anything is returned.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from supabase import AsyncClient

from app.modules.report_cards.facts import SubjectMark
from app.modules.report_cards.schemas import ClassInfo, ExamInfo, StudentInfo


class ReportCardRepository(Protocol):
    async def get_class(self, class_id: UUID) -> ClassInfo | None: ...
    async def class_teacher_profile_ids(self, class_id: UUID) -> set[UUID]: ...
    async def classes_for_school(self, school_id: UUID | None) -> list[ClassInfo]: ...
    async def classes_for_teacher(self, profile_id: UUID) -> list[ClassInfo]: ...
    async def get_exam(self, exam_id: UUID) -> ExamInfo | None: ...
    async def exams_for_school(self, school_id: UUID | None) -> list[ExamInfo]: ...
    async def previous_exam(self, exam: ExamInfo) -> ExamInfo | None: ...
    async def students_in_class(self, class_id: UUID) -> list[StudentInfo]: ...
    async def marks(self, exam_id: UUID, student_ids: list[UUID]) -> dict[UUID, list[SubjectMark]]: ...
    async def attendance(self, class_id: UUID, start: date, end: date) -> dict[UUID, list[str]]: ...
    async def homework(self, class_id: UUID, start: date, end: date) -> dict[UUID, list[str]]: ...
    async def comments(self, exam_id: UUID, student_ids: list[UUID]) -> dict[UUID, dict]: ...
    async def get_comment(self, comment_id: UUID) -> dict | None: ...
    async def save_draft(self, row: dict) -> dict: ...
    async def update_comment(self, comment_id: UUID, fields: dict,
                             only_status: set[str] | None = None) -> dict | None: ...
    async def student_class_id(self, student_id: UUID) -> UUID | None: ...
    async def school_name(self, school_id: UUID) -> str: ...


_COMMENT_COLS = (
    "id, school_id, student_id, exam_id, facts, ai_draft, final_text, status, "
    "ai_request_id, approved_by, approved_at, printed_at, updated_at"
)


def _class(r: dict) -> ClassInfo:
    return ClassInfo(id=UUID(r["id"]), school_id=UUID(r["school_id"]), name=r["name"],
                     section=r["section"], academic_year=r["academic_year"])


def _exam(r: dict) -> ExamInfo:
    return ExamInfo(
        id=UUID(r["id"]), school_id=UUID(r["school_id"]), name=r["name"],
        academic_year=r["academic_year"],
        start_date=date.fromisoformat(r["start_date"]) if r.get("start_date") else None,
        end_date=date.fromisoformat(r["end_date"]) if r.get("end_date") else None,
    )


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SupabaseReportCardRepository:
    def __init__(self, client: AsyncClient) -> None:
        self._sb = client

    # ---------- classes ----------
    async def get_class(self, class_id: UUID) -> ClassInfo | None:
        res = await self._sb.table("classes").select("id, school_id, name, section, academic_year").eq(
            "id", str(class_id)).limit(1).execute()
        return _class(res.data[0]) if res.data else None

    async def class_teacher_profile_ids(self, class_id: UUID) -> set[UUID]:
        cls = await self._sb.table("classes").select("class_teacher_id").eq("id", str(class_id)).execute()
        subj = await self._sb.table("class_subjects").select("teacher_id").eq("class_id", str(class_id)).execute()
        staff_ids = {r["class_teacher_id"] for r in cls.data or [] if r["class_teacher_id"]}
        staff_ids |= {r["teacher_id"] for r in subj.data or [] if r["teacher_id"]}
        if not staff_ids:
            return set()
        res = await self._sb.table("staff_members").select("profile_id").in_("id", list(staff_ids)).execute()
        return {UUID(r["profile_id"]) for r in res.data or [] if r["profile_id"]}

    async def classes_for_school(self, school_id: UUID | None) -> list[ClassInfo]:
        q = self._sb.table("classes").select("id, school_id, name, section, academic_year")
        if school_id is not None:
            q = q.eq("school_id", str(school_id))
        res = await q.order("name").order("section").execute()
        return [_class(r) for r in res.data or []]

    async def classes_for_teacher(self, profile_id: UUID) -> list[ClassInfo]:
        staff = await self._sb.table("staff_members").select("id").eq("profile_id", str(profile_id)).execute()
        if not staff.data:
            return []
        sid = staff.data[0]["id"]
        own = await self._sb.table("classes").select("id").eq("class_teacher_id", sid).execute()
        taught = await self._sb.table("class_subjects").select("class_id").eq("teacher_id", sid).execute()
        ids = {r["id"] for r in own.data or []} | {r["class_id"] for r in taught.data or []}
        if not ids:
            return []
        res = await self._sb.table("classes").select("id, school_id, name, section, academic_year").in_(
            "id", list(ids)).order("name").order("section").execute()
        return [_class(r) for r in res.data or []]

    # ---------- exams ----------
    async def get_exam(self, exam_id: UUID) -> ExamInfo | None:
        res = await self._sb.table("exams").select("*").eq("id", str(exam_id)).limit(1).execute()
        return _exam(res.data[0]) if res.data else None

    async def exams_for_school(self, school_id: UUID | None) -> list[ExamInfo]:
        q = self._sb.table("exams").select("*")
        if school_id is not None:
            q = q.eq("school_id", str(school_id))
        res = await q.order("start_date", desc=True).execute()
        return [_exam(r) for r in res.data or []]

    async def previous_exam(self, exam: ExamInfo) -> ExamInfo | None:
        if exam.start_date is None:
            return None
        res = await (
            self._sb.table("exams").select("*")
            .eq("school_id", str(exam.school_id))
            .eq("academic_year", exam.academic_year)
            .lt("start_date", exam.start_date.isoformat())
            .order("start_date", desc=True).limit(1).execute()
        )
        return _exam(res.data[0]) if res.data else None

    # ---------- students & data ----------
    async def students_in_class(self, class_id: UUID) -> list[StudentInfo]:
        res = await (
            self._sb.table("students").select("id, full_name, student_code, roll_no")
            .eq("class_id", str(class_id)).eq("is_active", True).order("roll_no").execute()
        )
        return [StudentInfo(id=UUID(r["id"]), full_name=r["full_name"], student_code=r["student_code"],
                            roll_no=r["roll_no"]) for r in res.data or []]

    async def marks(self, exam_id: UUID, student_ids: list[UUID]) -> dict[UUID, list[SubjectMark]]:
        out: dict[UUID, list[SubjectMark]] = {s: [] for s in student_ids}
        if not student_ids:
            return out
        res = await (
            self._sb.table("exam_results").select("student_id, marks_obtained, full_marks, subjects(name)")
            .eq("exam_id", str(exam_id)).in_("student_id", [str(s) for s in student_ids]).execute()
        )
        for r in res.data or []:
            out[UUID(r["student_id"])].append(SubjectMark(
                subject=r["subjects"]["name"],
                obtained=Decimal(str(r["marks_obtained"])),
                full=Decimal(str(r["full_marks"])),
            ))
        return out

    async def attendance(self, class_id: UUID, start: date, end: date) -> dict[UUID, list[str]]:
        out: dict[UUID, list[str]] = {}
        offset = 0
        while True:
            res = await (
                self._sb.table("attendance_records").select("student_id, status")
                .eq("class_id", str(class_id)).gte("date", start.isoformat()).lte("date", end.isoformat())
                .order("id").range(offset, offset + 999).execute()
            )
            rows = res.data or []
            for r in rows:
                out.setdefault(UUID(r["student_id"]), []).append(r["status"])
            if len(rows) < 1000:
                return out
            offset += 1000

    async def homework(self, class_id: UUID, start: date, end: date) -> dict[UUID, list[str]]:
        assignments = await (
            self._sb.table("assignments").select("id").eq("class_id", str(class_id))
            .gte("due_date", start.isoformat()).lte("due_date", end.isoformat()).execute()
        )
        ids = [r["id"] for r in assignments.data or []]
        out: dict[UUID, list[str]] = {}
        if not ids:
            return out
        res = await self._sb.table("assignment_submissions").select("student_id, status").in_(
            "assignment_id", ids).execute()
        for r in res.data or []:
            out.setdefault(UUID(r["student_id"]), []).append(r["status"])
        return out

    # ---------- comments ----------
    async def comments(self, exam_id: UUID, student_ids: list[UUID]) -> dict[UUID, dict]:
        if not student_ids:
            return {}
        res = await (
            self._sb.table("report_card_comments").select(_COMMENT_COLS)
            .eq("exam_id", str(exam_id)).in_("student_id", [str(s) for s in student_ids]).execute()
        )
        return {UUID(r["student_id"]): r for r in res.data or []}

    async def get_comment(self, comment_id: UUID) -> dict | None:
        res = await self._sb.table("report_card_comments").select(_COMMENT_COLS).eq(
            "id", str(comment_id)).limit(1).execute()
        return res.data[0] if res.data else None

    async def save_draft(self, row: dict) -> dict:
        res = await self._sb.table("report_card_comments").upsert(
            row, on_conflict="student_id,exam_id").execute()
        return res.data[0]

    async def update_comment(self, comment_id: UUID, fields: dict,
                             only_status: set[str] | None = None) -> dict | None:
        """Update one comment. With only_status, the update happens only if the row is
        still in one of those statuses (guards against two people acting at once).
        Returns None when nothing was updated."""
        q = self._sb.table("report_card_comments").update(fields).eq("id", str(comment_id))
        if only_status:
            q = q.in_("status", sorted(only_status))
        res = await q.execute()
        return res.data[0] if res.data else None

    async def student_class_id(self, student_id: UUID) -> UUID | None:
        res = await self._sb.table("students").select("class_id").eq("id", str(student_id)).limit(1).execute()
        return UUID(res.data[0]["class_id"]) if res.data and res.data[0]["class_id"] else None

    async def school_name(self, school_id: UUID) -> str:
        res = await self._sb.table("schools").select("name").eq("id", str(school_id)).limit(1).execute()
        return res.data[0]["name"] if res.data else ""

"""Report-card comments: facts by code, text by AI, teacher approval before printing.

Workflow (status column):

    (none) --generate--> draft --approve--> approved --print--> printed
                           |  ^                (locked: cannot be regenerated or edited)
                    reject |  | edit / regenerate
                           v  |
                         rejected

Access:
    teacher       only classes they teach (class teacher or subject teacher)
    school_admin  any class in their school
    super_admin   any class
    others        no access
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta
from uuid import UUID

from fastapi import HTTPException, status

from app.core.auth import User
from app.modules.ai_layer.errors import GatewayError, LimitExceeded
from app.modules.ai_layer.gateway import AIGateway
from app.modules.ai_layer.schemas import PiiKind, PiiTerm
from app.modules.report_cards.facts import compute_facts, facts_to_prompt
from app.modules.report_cards.repository import ReportCardRepository, now_iso
from app.modules.report_cards.schemas import (
    ClassInfo,
    ClassOut,
    CommentOut,
    ExamInfo,
    ExamOut,
    GenerateItem,
    GenerateOut,
    PrintItem,
    PrintOut,
    StudentInfo,
)
from app.modules.report_cards.tools import TOOL_KEY

logger = logging.getLogger("vidyro.report_cards")

ALLOWED_ROLES = {"teacher", "school_admin", "super_admin"}
EDITABLE = {"draft", "rejected"}
LOCKED = {"approved", "printed", "sent"}
DEFAULT_WINDOW_DAYS = 120  # attendance/homework window when there is no earlier exam


class ReportCardService:
    def __init__(self, repo: ReportCardRepository, gateway: AIGateway, max_concurrency: int = 3) -> None:
        self._repo = repo
        self._gateway = gateway
        self._max_concurrency = max_concurrency

    # ------------------------------------------------------------------ access

    def _require_role(self, user: User) -> None:
        if user.role not in ALLOWED_ROLES:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only teachers and admins can manage report cards")

    async def _class_for(self, user: User, class_id: UUID) -> ClassInfo:
        self._require_role(user)
        cls = await self._repo.get_class(class_id)
        # another school's class is reported as "not found" so ids cannot be probed
        if cls is None or (user.role != "super_admin" and cls.school_id != user.school_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Class not found")
        if user.role == "teacher" and user.id not in await self._repo.class_teacher_profile_ids(class_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not teach this class")
        return cls

    async def _exam_for(self, cls: ClassInfo, exam_id: UUID) -> ExamInfo:
        exam = await self._repo.get_exam(exam_id)
        if exam is None or exam.school_id != cls.school_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Exam not found")
        return exam

    async def _comment_for(self, user: User, comment_id: UUID) -> tuple[dict, ClassInfo]:
        self._require_role(user)
        row = await self._repo.get_comment(comment_id)
        if row is None or (user.role != "super_admin" and row["school_id"] != str(user.school_id)):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Comment not found")
        class_id = await self._repo.student_class_id(UUID(row["student_id"]))
        if class_id is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "Student is not in a class")
        return row, await self._class_for(user, class_id)

    # ------------------------------------------------------------------ reads

    async def list_classes(self, user: User) -> list[ClassOut]:
        self._require_role(user)
        if user.role == "teacher":
            classes = await self._repo.classes_for_teacher(user.id)
        else:
            classes = await self._repo.classes_for_school(None if user.role == "super_admin" else user.school_id)
        return [ClassOut(id=c.id, label=c.label, academic_year=c.academic_year) for c in classes]

    async def list_exams(self, user: User, class_id: UUID) -> list[ExamOut]:
        cls = await self._class_for(user, class_id)
        exams = await self._repo.exams_for_school(cls.school_id)
        return [ExamOut(id=e.id, name=e.name, academic_year=e.academic_year,
                        start_date=e.start_date, end_date=e.end_date)
                for e in exams if e.academic_year == cls.academic_year]

    async def list_comments(self, user: User, class_id: UUID, exam_id: UUID) -> list[CommentOut]:
        cls = await self._class_for(user, class_id)
        exam = await self._exam_for(cls, exam_id)
        students = await self._repo.students_in_class(cls.id)
        rows = await self._repo.comments(exam.id, [s.id for s in students])
        return [_comment_out(s, rows.get(s.id)) for s in students]

    # ------------------------------------------------------------------ generate

    async def generate(self, user: User, class_id: UUID, exam_id: UUID,
                       student_ids: list[UUID] | None, language: str) -> GenerateOut:
        cls = await self._class_for(user, class_id)
        exam = await self._exam_for(cls, exam_id)
        students = await self._repo.students_in_class(cls.id)
        if student_ids is not None:
            wanted = set(student_ids)
            if not wanted <= {s.id for s in students}:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                                    "Some students are not in this class")
            students = [s for s in students if s.id in wanted]
        if not students:
            return GenerateOut(generated=0, skipped=0, failed=0, items=[])

        ids = [s.id for s in students]
        prev = await self._repo.previous_exam(exam)
        start, end = _window(exam, prev)
        marks = await self._repo.marks(exam.id, ids)
        prev_marks = await self._repo.marks(prev.id, ids) if prev else {}
        attendance = await self._repo.attendance(cls.id, start, end)
        homework = await self._repo.homework(cls.id, start, end)
        existing = await self._repo.comments(exam.id, ids)

        sem = asyncio.Semaphore(self._max_concurrency)
        limit_hit = asyncio.Event()

        async def one(st: StudentInfo) -> GenerateItem:
            def item(outcome: str, reason: str | None = None) -> GenerateItem:
                return GenerateItem(student_id=st.id, student_name=st.full_name, outcome=outcome, reason=reason)

            current = existing.get(st.id)
            if current and current["status"] in LOCKED:
                return item("skipped", "Already approved")
            if not marks.get(st.id):
                return item("skipped", "No marks entered for this exam")

            facts = compute_facts(
                student_name=st.full_name, class_name=cls.label, exam_name=exam.name,
                marks=marks[st.id],
                previous_exam_name=prev.name if prev else None,
                previous_marks=prev_marks.get(st.id),
                attendance_statuses=attendance.get(st.id, []),
                homework_statuses=homework.get(st.id, []),
            )
            async with sem:
                if limit_hit.is_set():
                    return item("skipped", "School AI limit reached")
                try:
                    result = await self._gateway.run(
                        user, TOOL_KEY, facts_to_prompt(facts, language),
                        pii_terms=[PiiTerm(PiiKind.STUDENT, st.full_name),
                                   PiiTerm(PiiKind.ID, st.student_code)],
                    )
                except LimitExceeded:
                    limit_hit.set()
                    return item("skipped", "School AI limit reached")
                except GatewayError as e:
                    return item("failed", e.message)

            fields = {
                "facts": facts, "ai_draft": result.text, "final_text": None, "status": "draft",
                "ai_request_id": result.request_id, "generated_by": str(user.id),
                "approved_by": None, "approved_at": None, "printed_at": None,
            }
            if current:
                saved = await self._repo.update_comment(UUID(current["id"]), fields, only_status=EDITABLE)
                if saved is None:
                    return item("skipped", "Approved by someone else meanwhile")
            else:
                await self._repo.save_draft({**fields, "school_id": str(cls.school_id),
                                             "student_id": str(st.id), "exam_id": str(exam.id)})
            return item("generated")

        items = list(await asyncio.gather(*(one(s) for s in students)))
        return GenerateOut(
            generated=sum(i.outcome == "generated" for i in items),
            skipped=sum(i.outcome == "skipped" for i in items),
            failed=sum(i.outcome == "failed" for i in items),
            items=items,
        )

    async def regenerate(self, user: User, comment_id: UUID, language: str) -> CommentOut:
        row, cls = await self._comment_for(user, comment_id)
        if row["status"] in LOCKED:
            raise HTTPException(status.HTTP_409_CONFLICT, "Approved comments cannot be regenerated")
        out = await self.generate(user, cls.id, UUID(row["exam_id"]), [UUID(row["student_id"])], language)
        if out.failed or out.skipped:
            reason = out.items[0].reason if out.items else "Could not regenerate"
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE if out.failed else status.HTTP_409_CONFLICT,
                                reason)
        return await self._one_out(UUID(row["student_id"]), cls, UUID(row["exam_id"]))

    # ------------------------------------------------------------------ review

    async def update_text(self, user: User, comment_id: UUID, text: str) -> CommentOut:
        row, cls = await self._comment_for(user, comment_id)
        if row["status"] not in EDITABLE:
            raise HTTPException(status.HTTP_409_CONFLICT, "Only draft or rejected comments can be edited")
        saved = await self._repo.update_comment(comment_id, {"final_text": text, "status": "draft"},
                                                only_status=EDITABLE)
        if saved is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "Comment changed meanwhile; reload")
        return await self._one_out(UUID(row["student_id"]), cls, UUID(row["exam_id"]))

    async def approve(self, user: User, comment_id: UUID, text: str | None) -> CommentOut:
        row, cls = await self._comment_for(user, comment_id)
        if row["status"] not in EDITABLE:
            raise HTTPException(status.HTTP_409_CONFLICT, f"Comment is already {row['status']}")
        final = (text or row.get("final_text") or row.get("ai_draft") or "").strip()
        if len(final) < 10:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Comment text is empty")
        saved = await self._repo.update_comment(
            comment_id,
            {"status": "approved", "final_text": final, "approved_by": str(user.id), "approved_at": now_iso()},
            only_status=EDITABLE,
        )
        if saved is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "Comment changed meanwhile; reload")
        return await self._one_out(UUID(row["student_id"]), cls, UUID(row["exam_id"]))

    async def reject(self, user: User, comment_id: UUID) -> CommentOut:
        row, cls = await self._comment_for(user, comment_id)
        if row["status"] != "draft":
            raise HTTPException(status.HTTP_409_CONFLICT, "Only draft comments can be rejected")
        saved = await self._repo.update_comment(comment_id, {"status": "rejected"}, only_status={"draft"})
        if saved is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "Comment changed meanwhile; reload")
        return await self._one_out(UUID(row["student_id"]), cls, UUID(row["exam_id"]))

    # ------------------------------------------------------------------ print

    async def print_class(self, user: User, class_id: UUID, exam_id: UUID) -> PrintOut:
        cls = await self._class_for(user, class_id)
        exam = await self._exam_for(cls, exam_id)
        students = await self._repo.students_in_class(cls.id)
        rows = await self._repo.comments(exam.id, [s.id for s in students])

        items: list[PrintItem] = []
        printed_at = now_iso()
        for st in students:
            row = rows.get(st.id)
            if not row or row["status"] not in ("approved", "printed"):
                continue  # never print anything a teacher has not approved
            if row["status"] == "approved":
                await self._repo.update_comment(UUID(row["id"]), {"status": "printed", "printed_at": printed_at},
                                                only_status={"approved"})
            items.append(PrintItem(student_name=st.full_name, student_code=st.student_code,
                                   roll_no=st.roll_no, comment=row["final_text"], facts=row["facts"]))
        return PrintOut(
            school_name=await self._repo.school_name(cls.school_id),
            class_label=cls.label, exam_name=exam.name, academic_year=exam.academic_year,
            items=items, not_approved=len(students) - len(items),
        )

    # ------------------------------------------------------------------ helpers

    async def _one_out(self, student_id: UUID, cls: ClassInfo, exam_id: UUID) -> CommentOut:
        students = {s.id: s for s in await self._repo.students_in_class(cls.id)}
        rows = await self._repo.comments(exam_id, [student_id])
        return _comment_out(students[student_id], rows.get(student_id))


def _window(exam: ExamInfo, prev: ExamInfo | None) -> tuple[date, date]:
    end = exam.end_date or exam.start_date or date.today()
    if prev and prev.end_date and prev.end_date < end:
        return prev.end_date + timedelta(days=1), end
    return end - timedelta(days=DEFAULT_WINDOW_DAYS), end


def _comment_out(st: StudentInfo, row: dict | None) -> CommentOut:
    base = CommentOut(student_id=st.id, student_name=st.full_name, student_code=st.student_code,
                      roll_no=st.roll_no)
    if not row:
        return base
    return base.model_copy(update={
        "comment_id": UUID(row["id"]), "status": row["status"], "facts": row["facts"],
        "ai_draft": row["ai_draft"], "final_text": row["final_text"],
        "approved_at": row["approved_at"], "printed_at": row["printed_at"],
    })

"""Report-card workflow with an in-memory repository and a fake gateway."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.core.auth import User
from app.modules.ai_layer.errors import AIProviderError, LimitExceeded
from app.modules.ai_layer.schemas import GatewayResult, Route
from app.modules.report_cards.facts import SubjectMark
from app.modules.report_cards.schemas import ClassInfo, ExamInfo, StudentInfo
from app.modules.report_cards.service import ReportCardService

pytestmark = pytest.mark.anyio

SCHOOL, OTHER_SCHOOL = uuid4(), uuid4()


class FakeRepo:
    def __init__(self) -> None:
        self.cls = ClassInfo(uuid4(), SCHOOL, "Grade 8", "A", "2083")
        self.other_cls = ClassInfo(uuid4(), OTHER_SCHOOL, "Grade 8", "A", "2083")
        self.exam1 = ExamInfo(uuid4(), SCHOOL, "First Terminal", "2083", date(2026, 8, 10), date(2026, 8, 20))
        self.exam2 = ExamInfo(uuid4(), SCHOOL, "Second Terminal", "2083", date(2026, 11, 20), date(2026, 11, 30))
        self.students = [StudentInfo(uuid4(), "Ram Sharma", "VDA-8-001", 1),
                         StudentInfo(uuid4(), "Sita Rai", "VDA-8-002", 2),
                         StudentInfo(uuid4(), "Hari KC", "VDA-8-003", 3)]
        self.teacher_profiles = {uuid4()}
        self.rows: dict[str, dict] = {}
        self.no_marks: set = {self.students[2].id}

    async def get_class(self, class_id):
        return {self.cls.id: self.cls, self.other_cls.id: self.other_cls}.get(class_id)

    async def class_teacher_profile_ids(self, class_id): return self.teacher_profiles
    async def classes_for_school(self, school_id): return [self.cls]
    async def classes_for_teacher(self, profile_id):
        return [self.cls] if profile_id in self.teacher_profiles else []
    async def get_exam(self, exam_id): return {self.exam1.id: self.exam1, self.exam2.id: self.exam2}.get(exam_id)
    async def exams_for_school(self, school_id): return [self.exam2, self.exam1]
    async def previous_exam(self, exam): return self.exam1 if exam is self.exam2 else None
    async def students_in_class(self, class_id): return self.students if class_id == self.cls.id else []

    async def marks(self, exam_id, ids):
        base = 60 if exam_id == self.exam1.id else 75
        return {i: [] if i in self.no_marks else [SubjectMark("Maths", Decimal(base), Decimal(100))] for i in ids}

    async def attendance(self, class_id, start, end): return {s.id: ["present"] * 9 + ["absent"] for s in self.students}
    async def homework(self, class_id, start, end): return {s.id: ["submitted", "missing"] for s in self.students}

    async def comments(self, exam_id, ids):
        return {r["_sid"]: r for r in self.rows.values() if r["exam_id"] == str(exam_id) and r["_sid"] in ids}

    async def get_comment(self, comment_id): return self.rows.get(str(comment_id))

    async def save_draft(self, row):
        sid = next(s.id for s in self.students if str(s.id) == row["student_id"])
        new = {**row, "id": str(uuid4()), "_sid": sid}
        self.rows[new["id"]] = new
        return new

    async def update_comment(self, comment_id, fields, only_status=None):
        row = self.rows.get(str(comment_id))
        if row is None or (only_status and row["status"] not in only_status):
            return None
        row.update(fields)
        return row

    async def student_class_id(self, student_id): return self.cls.id
    async def school_name(self, school_id): return "Demo School"


class FakeGateway:
    def __init__(self, fail_after: int | None = None, error=None) -> None:
        self.prompts: list[str] = []
        self.fail_after = fail_after
        self.error = error

    async def run(self, user, tool_key, prompt, *, context=None, pii_terms=()):
        if self.error:
            raise self.error
        if self.fail_after is not None and len(self.prompts) >= self.fail_after:
            raise LimitExceeded()
        self.prompts.append(prompt)
        return GatewayResult(request_id=None, tool_key=tool_key, route=Route.AI, text="Good progress this term.")


def user(role="teacher", repo: FakeRepo | None = None, school=SCHOOL) -> User:
    uid = next(iter(repo.teacher_profiles)) if repo and role == "teacher" else uuid4()
    return User(id=uid, school_id=school, role=role, full_name="T", preferred_language="en")


def svc(repo=None, gw=None):
    repo = repo or FakeRepo()
    return ReportCardService(repo, gw or FakeGateway(), max_concurrency=1), repo


# ---------------------------------------------------------------- access

async def test_super_admin_cannot_use_report_cards():
    s, repo = svc()
    boss = user("super_admin", school=None)
    for call in (s.list_classes(boss), s.list_comments(boss, repo.cls.id, repo.exam2.id)):
        with pytest.raises(HTTPException) as e:
            await call
        assert e.value.status_code == 403


async def test_parent_cannot_use_report_cards():
    s, repo = svc()
    with pytest.raises(HTTPException) as e:
        await s.list_comments(user("parent"), repo.cls.id, repo.exam2.id)
    assert e.value.status_code == 403


async def test_teacher_who_does_not_teach_class_is_blocked():
    s, repo = svc()
    stranger = User(id=uuid4(), school_id=SCHOOL, role="teacher", full_name="X", preferred_language="en")
    with pytest.raises(HTTPException) as e:
        await s.generate(stranger, repo.cls.id, repo.exam2.id, None, "en")
    assert e.value.status_code == 403


async def test_other_school_class_looks_not_found():
    s, repo = svc()
    with pytest.raises(HTTPException) as e:
        await s.list_comments(user("school_admin"), repo.other_cls.id, repo.exam2.id)
    assert e.value.status_code == 404


# ---------------------------------------------------------------- generate

async def test_generate_creates_drafts_from_code_facts():
    gw = FakeGateway()
    s, repo = svc(gw=gw)
    out = await s.generate(user("teacher", repo), repo.cls.id, repo.exam2.id, None, "en")
    assert (out.generated, out.skipped, out.failed) == (2, 1, 0)  # 3rd student has no marks
    row = next(iter(repo.rows.values()))
    assert row["status"] == "draft" and row["final_text"] is None
    assert row["facts"]["average_percent"] == 75.0
    assert row["facts"]["previous"]["change_points"] == 15.0
    assert row["facts"]["attendance"]["percent"] == 90.0
    assert "Average: 75.0%" in gw.prompts[0]


async def test_limit_reached_skips_the_rest():
    s, repo = svc(gw=FakeGateway(fail_after=1))
    out = await s.generate(user("teacher", repo), repo.cls.id, repo.exam2.id, None, "en")
    assert out.generated == 1
    assert [i.reason for i in out.items if i.outcome == "skipped"].count("School AI limit reached") == 1


async def test_provider_failure_marks_failed():
    s, repo = svc(gw=FakeGateway(error=AIProviderError()))
    out = await s.generate(user("teacher", repo), repo.cls.id, repo.exam2.id, None, "en")
    assert out.failed == 2 and repo.rows == {}


async def test_students_from_other_class_rejected():
    s, repo = svc()
    with pytest.raises(HTTPException) as e:
        await s.generate(user("teacher", repo), repo.cls.id, repo.exam2.id, [uuid4()], "en")
    assert e.value.status_code == 422


# ---------------------------------------------------------------- approval & print

async def _one_draft(s, repo):
    await s.generate(user("teacher", repo), repo.cls.id, repo.exam2.id, [repo.students[0].id], "en")
    return next(iter(repo.rows.values()))


async def test_cannot_print_unapproved():
    s, repo = svc()
    await _one_draft(s, repo)
    out = await s.print_class(user("teacher", repo), repo.cls.id, repo.exam2.id)
    assert out.items == [] and out.not_approved == 3


async def test_approve_then_print_marks_printed():
    s, repo = svc()
    row = await _one_draft(s, repo)
    t = user("teacher", repo)
    approved = await s.approve(t, row["id"], "Ram worked hard and improved well this term.")
    assert approved.status == "approved" and row["approved_by"] == str(t.id)
    out = await s.print_class(t, repo.cls.id, repo.exam2.id)
    assert [i.comment for i in out.items] == ["Ram worked hard and improved well this term."]
    assert row["status"] == "printed" and row["printed_at"]


async def test_approve_uses_ai_draft_when_no_edit():
    s, repo = svc()
    row = await _one_draft(s, repo)
    await s.approve(user("teacher", repo), row["id"], None)
    assert row["final_text"] == "Good progress this term."


async def test_approved_comment_is_locked():
    s, repo = svc()
    row = await _one_draft(s, repo)
    t = user("teacher", repo)
    await s.approve(t, row["id"], None)
    for action in (lambda: s.update_text(t, row["id"], "Changed after approval!!"),
                   lambda: s.reject(t, row["id"]),
                   lambda: s.regenerate(t, row["id"], "en")):
        with pytest.raises(HTTPException) as e:
            await action()
        assert e.value.status_code == 409
    out = await s.generate(t, repo.cls.id, repo.exam2.id, [repo.students[0].id], "en")
    assert out.items[0].reason == "Already approved"


async def test_reject_then_edit_returns_to_draft():
    s, repo = svc()
    row = await _one_draft(s, repo)
    t = user("teacher", repo)
    assert (await s.reject(t, row["id"])).status == "rejected"
    edited = await s.update_text(t, row["id"], "A teacher-written comment instead.")
    assert edited.status == "draft" and edited.final_text == "A teacher-written comment instead."

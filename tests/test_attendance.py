"""Taking attendance and asking about it, with an in-memory database and a fake gateway."""

from datetime import date, timedelta
from fnmatch import fnmatch
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.core.auth import User
from app.modules.ai_layer.errors import AIProviderError
from app.modules.attendance import assistant, service as service_module
from app.modules.attendance.schemas import AskIn, SaveIn
from app.modules.attendance.service import AttendanceService

pytestmark = pytest.mark.anyio

TODAY = date(2026, 12, 31)  # a Thursday


class Query:
    def __init__(self, rows): self.rows, self.tests, self.window, self.new, self.changes, self.keep = rows, [], None, None, None, False
    def select(self, _): return self
    def order(self, _): return self
    def eq(self, k, v): self.tests.append(lambda r: r.get(k) == v); return self
    def in_(self, k, v): self.tests.append(lambda r: r.get(k) in v); return self
    def gte(self, k, v): self.tests.append(lambda r: r[k] >= v); return self
    def lte(self, k, v): self.tests.append(lambda r: r[k] <= v); return self
    def range(self, a, b): self.window = slice(a, b + 1); return self
    @property
    def not_(self): return SimpleNamespace(is_=self.not_null)
    def not_null(self, k, _): self.tests.append(lambda r: r.get(k) is not None); return self
    def like(self, k, v): self.tests.append(lambda r: fnmatch(r[k], v.replace("%", "*"))); return self
    def update(self, changes): self.changes = changes; return self
    def upsert(self, rows, on_conflict, ignore_duplicates=False):
        self.new, self.keys, self.keep = rows, on_conflict.split(","), ignore_duplicates
        return self

    async def execute(self):
        if self.new is not None:
            written = []
            for row in self.new:
                old = next((r for r in self.rows if all(r[k] == row[k] for k in self.keys)), None)
                if old and self.keep: continue
                if old: old.update(row)
                else: self.rows.append({"id": str(uuid4()), **row})
                written.append(row)
            return SimpleNamespace(data=written)
        hits = [r for r in self.rows if all(t(r) for t in self.tests)]
        for r in hits if self.changes else []: r.update(self.changes)
        return SimpleNamespace(data=hits[self.window] if self.window else hits)


class World:
    """School A: Grade 8 A (our teacher) and Grade 9 A (someone else). School B: another school."""

    def __init__(self):
        self.a, self.b = uuid4(), uuid4()
        self.teacher = self.person("teacher", self.a)
        self.admin = self.person("school_admin", self.a)
        staff, other = str(uuid4()), str(uuid4())
        self.g8, self.g9, self.b8 = (str(uuid4()) for _ in range(3))
        cls = lambda i, school, name, t: {"id": i, "school_id": str(school), "name": name, "section": "A", "academic_year": "2083", "class_teacher_id": t}
        self.tables = {
            "staff_members": [{"id": staff, "school_id": str(self.a), "profile_id": str(self.teacher.id)}],
            "classes": [cls(self.g8, self.a, "Grade 8", staff), cls(self.g9, self.a, "Grade 9", other), cls(self.b8, self.b, "Grade 8", other)],
            "students": [], "attendance_records": [], "profiles": [], "parent_students": [], "notifications": [],
        }
        self.ids = {name: self.student(name, c, s, i) for i, (name, c, s) in enumerate([
            ("Aarav Shrestha", self.g8, self.a), ("Sita Rai", self.g8, self.a), ("Sita Lama", self.g8, self.a),
            ("Hari KC", self.g9, self.a), ("Pasang Sherpa", self.b8, self.b)], 1)}

    @staticmethod
    def person(role, school): return User(id=uuid4(), school_id=school, role=role, full_name="X", preferred_language="en")
    def table(self, name): return Query(self.tables[name])

    def student(self, name, cls, school, n):
        sid = str(uuid4())
        self.tables["students"].append({"id": sid, "school_id": str(school), "class_id": cls, "full_name": name,
                                        "student_code": f"VDA-{n:03d}", "roll_no": n, "is_active": True, "profile_id": None})
        return sid

    def mark(self, name, status, day=TODAY):
        s = next(s for s in self.tables["students"] if s["full_name"] == name)
        self.tables["attendance_records"].append({"id": str(uuid4()), "school_id": s["school_id"], "class_id": s["class_id"],
            "student_id": s["id"], "date": str(day), "status": status, "marked_at": "2026-12-31T05:00:00+00:00"})


class Gateway:
    def __init__(self, reply="unknown", error=None): self.reply, self.error, self.calls = reply, error, []

    async def run(self, user, tool, prompt, *, context=None, pii_terms=()):
        self.calls.append(context["intent"])
        if context["intent"]:
            return SimpleNamespace(text=context["intent"], route="no_ai")
        if self.error:
            raise self.error
        return SimpleNamespace(text=self.reply, route="ai")


@pytest.fixture
def world(monkeypatch):
    for module in (service_module, assistant):
        monkeypatch.setattr(module, "today", lambda: TODAY)
    return World()


@pytest.fixture
def service(world): return AttendanceService(world)


def entries(world, **status):
    return [{"student_id": world.ids[n], "status": status.get(n.split()[0], "present")} for n in ("Aarav Shrestha", "Sita Rai", "Sita Lama")]


async def status_of(call):
    with pytest.raises(HTTPException) as e:
        await call
    return e.value.status_code


async def test_save_then_correct_keeps_one_row_per_day(world, service):
    for first in ("absent", "late"):
        await service.save(world.teacher, SaveIn(class_id=world.g8, date=TODAY, entries=entries(world, Aarav=first)))
    rows = world.tables["attendance_records"]
    assert len(rows) == 3
    assert {r["marked_by"] for r in rows} == {str(world.teacher.id)}
    roster = await service.roster(world.teacher, UUID(world.g8), TODAY)
    assert [r.status for r in roster.rows] == ["late", "present", "present"]


async def test_cannot_mark_other_classes_schools_or_the_future(world, service):
    body = lambda cls, day=TODAY: SaveIn(class_id=cls, date=day, entries=entries(world))
    assert await status_of(service.save(world.teacher, body(world.g9))) == 404
    assert await status_of(service.save(world.admin, body(world.b8))) == 404
    assert await status_of(service.save(world.teacher, body(world.g8, TODAY + timedelta(days=1)))) == 422
    assert world.tables["attendance_records"] == []


async def test_every_student_in_the_class_must_be_marked(world, service):
    some = entries(world)[:2]
    assert await status_of(service.save(world.teacher, SaveIn(class_id=world.g8, date=TODAY, entries=some))) == 409
    stranger = entries(world)[:2] + [{"student_id": world.ids["Hari KC"], "status": "present"}]
    assert await status_of(service.save(world.teacher, SaveIn(class_id=world.g8, date=TODAY, entries=stranger))) == 409


@pytest.mark.parametrize("role", ["parent", "student", "staff", "accountant", "super_admin"])
async def test_other_roles_are_refused(world, service, role):
    assert await status_of(service.today(world.person(role, world.a))) == 403


async def test_admin_sees_every_class_in_own_school_only(world, service):
    world.mark("Hari KC", "absent")
    out = await service.today(world.admin)
    assert [(c.label, c.students, c.marked, c.absent) for c in out.classes] == [("Grade 8 A", 3, 0, 0), ("Grade 9 A", 1, 1, 1)]


async def test_report_percent_ignores_excused_days(world, service):
    for i, s in enumerate(("present", "late", "absent", "excused")):
        world.mark("Aarav Shrestha", s, TODAY - timedelta(days=i))
    report = await service.report(world.teacher, UUID(world.g8), TODAY - timedelta(days=9), TODAY)
    assert report.rows[0].percent == pytest.approx(66.7, abs=0.05)
    assert report.days_marked == 4 and report.rows[1].percent is None


@pytest.mark.parametrize("question,intent", [
    ("Who is absent today?", "absent"), ("who did not come yesterday", "absent"), ("Aaja ko anupasthit chha?", "absent"),
    ("आज को अनुपस्थित छ?", "absent"), ("Which classes are not marked today?", "unmarked"), ("aaja kasko hajiri bhayeko chhaina", "unmarked"),
    ("Who has low attendance this month?", "low"), ("students below 75%", "low"), ("who was late this week", "late"),
    ("Show attendance this month", "summary"), ("यो महिनाको हाजिरी", "summary"), ("what is the weather", None),
])
def test_questions_are_understood_without_ai(question, intent):
    assert assistant.find_intent(assistant._clean(question)) == intent


async def ask(world, service, question, user=None, gateway=None, **extra):
    return await assistant.answer(service, gateway or Gateway(), user or world.teacher, AskIn(question=question, **extra))


async def test_absent_today_lists_only_own_class(world, service):
    world.mark("Aarav Shrestha", "absent")
    world.mark("Sita Rai", "present")
    world.mark("Hari KC", "absent")
    out = await ask(world, service, "Who is absent today?")
    assert out.rows == [["Aarav Shrestha", "Grade 8 A", 1]] and "Hari" not in out.answer
    out = await ask(world, service, "Who is absent today?", world.admin)
    assert {r[0] for r in out.rows} == {"Aarav Shrestha", "Hari KC"}


async def test_other_classes_and_students_are_not_revealed(world, service):
    world.mark("Hari KC", "absent")
    assert (await ask(world, service, "Who is absent in grade 9 today?")).rows == []
    world.mark("Aarav Shrestha", "present")
    for question in ("Attendance of Hari KC this month", "Hari's attendance", "was Hari absent today", "Pasang ko hajiri"):
        out = await ask(world, service, question)
        assert "can't find" in out.answer or "bhetiyena" in out.answer, question
        assert out.rows == []


@pytest.mark.parametrize("question", [
    "attendance for this month", "attendance of grade 8", "today's attendance", "is anyone absent today", "was everyone present today",
    "attendance of all students", "mero kaksha ko hajiri",
])
def test_general_questions_are_not_mistaken_for_names(question):
    assert not assistant.names_someone_else(question)


async def test_one_student_and_same_first_name(world, service):
    for i, s in enumerate(("present", "absent")):
        world.mark("Aarav Shrestha", s, TODAY - timedelta(days=i))
    out = await ask(world, service, "How is Aarav's attendance this month?")
    assert "50%" in out.answer and len(out.rows) == 2
    out = await ask(world, service, "Sita attendance this month")
    assert [r[0] for r in out.rows] == ["Sita Rai", "Sita Lama"]
    assert "Sita Rai" in (await ask(world, service, "was Sita Rai absent today")).answer


async def test_low_uses_the_number_asked_for(world, service):
    for i, s in enumerate(("present", "present", "present", "absent")):
        world.mark("Aarav Shrestha", s, TODAY - timedelta(days=i))
    assert len((await ask(world, service, "who is below 80% this month")).rows) == 1
    assert (await ask(world, service, "who is below 70% this month")).rows == []


async def test_nepali_answer_and_digits(world, service):
    world.mark("Aarav Shrestha", "absent")
    out = await ask(world, service, "आज कक्षा ८ मा को अनुपस्थित छ?")
    assert out.language == "ne" and out.rows[0][0] == "Aarav Shrestha"


async def test_unmarked_classes(world, service):
    world.mark("Hari KC", "present")
    out = await ask(world, service, "Which classes are not marked today?", world.admin)
    assert out.rows == [["Grade 8 A"]]


async def test_ai_only_picks_from_the_list_and_every_question_is_logged(world, service):
    world.mark("Aarav Shrestha", "absent")
    gateway = Gateway(reply="Absent.")
    out = await ask(world, service, "Anybody skipping?", gateway=gateway)
    assert out.route == "ai" and out.rows[0][0] == "Aarav Shrestha" and gateway.calls == [None]
    odd = await ask(world, service, "Anybody skipping?", gateway=Gateway(reply="Everyone has 100% attendance!"))
    assert odd.rows == [] and "100%" not in odd.answer
    await ask(world, service, "Who is absent today?", gateway=gateway)
    assert gateway.calls == [None, "absent"]


async def test_ai_outage_gives_help_instead_of_an_error(world, service):
    out = await ask(world, service, "Anybody skipping?", gateway=Gateway(error=AIProviderError()))
    assert "Who is absent today?" in out.answer


async def test_teacher_without_a_class(world, service):
    out = await ask(world, service, "Who is absent today?", world.person("teacher", world.a))
    assert "not the class teacher" in out.answer

"""Adding people to a school, against a small in-memory stand-in for Supabase."""

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.auth import User, get_current_user
from app.main import app
from app.modules.users.router import get_service
from app.modules.users.schemas import AccessIn, AddUserIn
from app.modules.users.service import UserService

pytestmark = pytest.mark.anyio


class Query:
    def __init__(self, db, table):
        self.db, self.name, self.rows, self.tests, self.op, self.window = db, table, db.tables[table], [], None, None

    def select(self, _): return self
    def order(self, _): return self
    def eq(self, k, v): self.tests.append(lambda r: r.get(k) == v); return self
    def in_(self, k, v): self.tests.append(lambda r: r.get(k) in v); return self
    def is_(self, k, _): self.tests.append(lambda r: r.get(k) is None); return self
    def range(self, a, b): self.window = (a, b + 1); return self
    def insert(self, rows): self.op = ("insert", rows if isinstance(rows, list) else [rows]); return self
    def update(self, fields): self.op = ("update", fields); return self
    def delete(self): self.op = ("delete", None); return self

    async def execute(self):
        kind, value = self.op or (None, None)
        if kind and (kind, self.name) == self.db.fail_on:
            raise RuntimeError("database down")
        if kind == "insert":
            self.rows.extend(dict(r) for r in value)
            return SimpleNamespace(data=value)
        hits = [r for r in self.rows if all(t(r) for t in self.tests)]
        if kind == "update":
            for r in hits:
                r.update(value)
        if kind == "delete":
            self.rows[:] = [r for r in self.rows if r not in hits]
        return SimpleNamespace(data=[dict(r) for r in (hits[slice(*self.window)] if self.window else hits)])


class FakeDb:
    def __init__(self):
        self.fail_on = None
        self.a, self.b = str(uuid4()), str(uuid4())
        self.accounts = []
        self.tables = {
            "schools": [{"id": self.a, "name": "A", "is_active": True}, {"id": self.b, "name": "B", "is_active": True}],
            "profiles": [], "parent_students": [], "classes": [],
            "staff_members": [self.record(self.a, "Sunita Karki", designation="Teacher")],
            "students": [self.record(self.a, "Aarav"), self.record(self.a, "Sita"), self.record(self.b, "Pasang")],
        }
        self.auth = SimpleNamespace(admin=SimpleNamespace(list_users=self.list_users))

    @staticmethod
    def record(school, name, **extra):
        return {"id": str(uuid4()), "school_id": school, "full_name": name, "profile_id": None, "is_active": True,
                "student_code": "X", "class_id": None, **extra}

    async def list_users(self, page=1, per_page=1000): return self.accounts[(page - 1) * per_page: page * per_page]
    def table(self, name): return Query(self, name)

    def signed_up(self, email, name="Typed Name", confirmed=True):
        user = SimpleNamespace(id=str(uuid4()), email=email, user_metadata={"full_name": name},
                               created_at=datetime.now(UTC), email_confirmed_at=datetime.now(UTC) if confirmed else None)
        self.accounts.append(user)
        return user

    def member(self, school, role):
        row = {"id": str(uuid4()), "school_id": school, "role": role, "full_name": role}
        self.tables["profiles"].append(row)
        return row

    def student(self, name): return next(s for s in self.tables["students"] if s["full_name"] == name)


def caller(school, role="school_admin"):
    return User(id=uuid4(), school_id=UUID(school) if school else None, role=role, full_name="Admin", preferred_language="en")


@pytest.fixture
def db(): return FakeDb()


@pytest.fixture
def service(db): return UserService(db)


async def status_of(call):
    with pytest.raises(HTTPException) as e:
        await call
    return e.value.status_code


async def test_add_teacher_uses_school_record_name_and_links_it(db, service):
    user = db.signed_up("Sunita@School.np")
    staff = db.tables["staff_members"][0]
    await service.add(caller(db.a), AddUserIn(email=" sunita@school.np ", role="teacher", staff_id=staff["id"]))
    assert db.tables["profiles"] == [{"id": user.id, "school_id": db.a, "role": "teacher", "full_name": "Sunita Karki"}]
    assert staff["profile_id"] == user.id


async def test_school_admin_cannot_choose_another_school(db, service):
    db.signed_up("x@y.np")
    await service.add(caller(db.a), AddUserIn(email="x@y.np", role="staff", school_id=db.b))
    assert db.tables["profiles"][0]["school_id"] == db.a


async def test_missing_unconfirmed_and_taken_accounts_look_the_same(db, service):
    db.signed_up("new@y.np", confirmed=False)
    db.accounts.append(SimpleNamespace(**{**vars(db.signed_up("t@y.np")), "id": db.member(db.b, "teacher")["id"], "email": "taken@y.np"}))
    details = set()
    for email in ("nobody@y.np", "new@y.np", "taken@y.np"):
        with pytest.raises(HTTPException) as e:
            await service.add(caller(db.a), AddUserIn(email=email, role="staff"))
        details.add((e.value.status_code, e.value.detail))
    assert len(details) == 1


async def test_cannot_link_other_schools_or_used_records(db, service):
    db.signed_up("p@y.np")
    child_b = db.student("Pasang")["id"]
    assert await status_of(service.add(caller(db.a), AddUserIn(email="p@y.np", role="parent", student_ids=[child_b]))) == 404
    db.student("Aarav")["profile_id"] = str(uuid4())
    body = AddUserIn(email="p@y.np", role="student", student_ids=[db.student("Aarav")["id"]])
    assert await status_of(service.add(caller(db.a), body)) == 409
    assert db.tables["profiles"] == []


async def test_failed_link_removes_the_new_profile(db, service):
    db.signed_up("p@y.np")
    db.fail_on = ("insert", "parent_students")
    with pytest.raises(RuntimeError):
        await service.add(caller(db.a), AddUserIn(email="p@y.np", role="parent", student_ids=[db.student("Aarav")["id"]]))
    assert db.tables["profiles"] == []


async def test_update_replaces_children_then_role(db, service):
    parent = db.member(db.a, "parent")
    aarav, sita = db.student("Aarav")["id"], db.student("Sita")["id"]
    db.tables["parent_students"].append(
        {"parent_profile_id": parent["id"], "student_id": aarav, "school_id": db.a, "relation": "father"})
    await service.update(caller(db.a), UUID(parent["id"]), AccessIn(role="parent", student_ids=[aarav, sita]))
    links = {r["student_id"]: r.get("relation") for r in db.tables["parent_students"]}
    assert links == {aarav: "father", sita: None}  # the existing link was kept as it was
    await service.update(caller(db.a), UUID(parent["id"]), AccessIn(role="staff"))
    assert parent["role"] == "staff" and db.tables["parent_students"] == []


async def test_update_is_limited_to_own_school_and_other_people(db, service):
    other, boss = db.member(db.b, "teacher"), db.member(None, "super_admin")
    me = caller(db.a)
    db.tables["profiles"].append({"id": str(me.id), "school_id": db.a, "role": "school_admin", "full_name": "Me"})
    body = AccessIn(role="staff")
    assert await status_of(service.update(me, UUID(other["id"]), body)) == 404
    assert await status_of(service.update(me, UUID(boss["id"]), body)) == 404
    assert await status_of(service.update(caller(None, "super_admin"), UUID(other["id"]), body)) == 403
    assert await status_of(service.update(me, me.id, body)) == 409


async def test_lists_are_scoped(db, service):
    mine, _ = db.member(db.a, "teacher"), db.member(db.b, "teacher")
    assert [str(u.id) for u in await service.list_users(caller(db.a), UUID(db.b))] == [mine["id"]]
    assert {s.full_name for s in (await service.options(caller(db.a))).students} == {"Aarav", "Sita"}


async def test_super_admin_only_sees_and_adds_school_admins(db, service):
    boss = caller(None, "super_admin")
    admin = db.member(db.a, "school_admin")
    for role in ("teacher", "parent", "student"):
        db.member(db.a, role)
    assert [str(u.id) for u in await service.list_users(boss, None)] == [admin["id"]]
    assert await service.list_users(boss, UUID(db.b)) == []

    user = db.signed_up("head@b.np")
    for body in (AddUserIn(email="head@b.np", role="teacher", school_id=db.b),
                 AddUserIn(email="head@b.np", role="student", student_ids=[db.student("Pasang")["id"]], school_id=db.b)):
        assert await status_of(service.add(boss, body)) == 403
    await service.add(boss, AddUserIn(email="head@b.np", role="school_admin", school_id=db.b))
    assert [str(u.id) for u in await service.list_users(boss, UUID(db.b))] == [user.id]


def test_super_admin_can_never_be_granted():
    with pytest.raises(ValidationError):
        AccessIn(role="super_admin")


@pytest.mark.parametrize("fields", [
    {"role": "parent"}, {"role": "student"}, {"role": "teacher", "student_ids": [uuid4()]},
    {"role": "student", "student_ids": [uuid4(), uuid4()]}, {"role": "parent", "student_ids": [uuid4()], "staff_id": uuid4()},
])
def test_links_must_match_role(fields):
    with pytest.raises(ValidationError):
        AccessIn(**fields)


def test_routes_check_roles(db):
    app.dependency_overrides[get_service] = lambda: UserService(db)
    try:
        with TestClient(app) as client:
            assert client.get("/api/users").status_code == 401
            for role in ("teacher", "staff", "accountant", "parent", "student"):
                app.dependency_overrides[get_current_user] = lambda role=role: caller(db.a, role)
                assert client.get("/api/users").status_code == 403
                assert client.post("/api/users", json={"email": "a@b.np", "role": "staff"}).status_code == 403
            app.dependency_overrides[get_current_user] = lambda: caller(db.a)
            assert client.get("/api/users").status_code == 200
            assert client.get("/api/users/schools").status_code == 403
            db.signed_up("a@b.np")
            assert client.post("/api/users", json={"email": "a@b.np", "role": "super_admin"}).status_code == 422
            assert client.post("/api/users", json={"email": "a@b.np", "role": "staff"}).status_code == 204
            app.dependency_overrides[get_current_user] = lambda: caller(None, "super_admin")
            assert client.get("/api/users/schools").status_code == 200
            assert client.get("/api/users/options").status_code == 403  # student and staff names
            assert client.patch(f"/api/users/{uuid4()}", json={"role": "staff"}).status_code == 403
    finally:
        app.dependency_overrides.clear()

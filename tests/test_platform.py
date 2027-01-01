"""The super admin runs the platform: totals yes, student records no."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.auth import User, get_current_user
from app.main import app
from app.modules.ai_layer.dependencies import get_ai_repo
from app.modules.dashboard import router as dashboard

SCHOOL = str(uuid4())


@pytest.fixture
def as_role():
    def use(role):
        app.dependency_overrides[get_current_user] = lambda: User(
            id=uuid4(), school_id=None if role == "super_admin" else SCHOOL, role=role, full_name="X", preferred_language="en")
    yield use
    app.dependency_overrides.clear()


class Query:
    def __init__(self, table): assert table == "schools"
    def select(self, columns):
        for table in ("students", "classes", "staff_members", "profiles"):
            assert f"{table}(count)" in columns  # counts, never rows
        return self
    def eq(self, *_): return self
    def order(self, *_): return self
    def range(self, *_): return self
    async def execute(self):
        return SimpleNamespace(data=[{
            "id": SCHOOL, "name": "A", "code": "DEMO-A", "is_active": True, "created_at": "2026-12-14T05:00:00+00:00",
            "students": [{"count": 30}], "classes": [{"count": 2}], "staff_members": [{"count": 5}], "profiles": [{"count": 9}]}])


def test_platform_counts_are_for_the_super_admin_only(as_role, monkeypatch):
    monkeypatch.setattr(dashboard, "get_supabase", lambda: SimpleNamespace(table=Query))
    client = TestClient(app)
    for role in ("school_admin", "teacher", "parent", "student", "staff", "accountant"):
        as_role(role)
        assert client.get("/api/dashboard/platform").status_code == 403
    as_role("super_admin")
    assert client.get("/api/dashboard/platform").json() == [{
        "id": SCHOOL, "name": "A", "code": "DEMO-A", "is_active": True, "joined": "2026-12-14",
        "students": 30, "classes": 2, "staff": 5, "logins": 9}]


def test_super_admin_does_not_see_what_schools_wrote(as_role):
    row = dict(id=str(uuid4()), created_at="now", school_id=SCHOOL, role="teacher", tool_key="t", module="m", route="ai",
               status="success", model_id=None, input_tokens=1, output_tokens=1, cost_usd="0", latency_ms=1,
               error_message=None, request_summary="[STUDENT_1] scored 40%")

    class Repo:
        async def recent_requests(self, *_): return [row]

    app.dependency_overrides[get_ai_repo] = Repo
    client = TestClient(app)
    for role, text in (("super_admin", None), ("school_admin", row["request_summary"])):
        as_role(role)
        assert client.get("/api/ai/requests").json()[0]["request_summary"] == text

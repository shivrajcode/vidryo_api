from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.auth import User, get_current_user
from app.main import app


ENDPOINTS = [
    "/api/operations/transport",
    "/api/operations/reception",
    "/api/operations/library",
    "/api/operations/canteen",
]


def make_user(role, school_id=None):
    return User(
        id=uuid4(),
        school_id=school_id,
        role=role,
        full_name="Test User",
        preferred_language="en",
    )


class MockQuery:
    def __init__(self, school):
        self.school = school

    def select(self, *args, **kwargs):
        return self

    def eq(self, *args, **kwargs):
        return self

    def maybe_single(self):
        return self

    async def execute(self):
        return SimpleNamespace(data=self.school)


class MockSupabase:
    def __init__(self, school):
        self.school = school

    def table(self, name):
        assert name == "schools"
        return MockQuery(self.school)

@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_super_admin_access_with_valid_school(monkeypatch, endpoint):
    import app.modules.operations.school_context as context

    school_id = uuid4()
    user = make_user("super_admin")

    monkeypatch.setattr(
        context,
        "get_supabase",
        lambda: MockSupabase({
            "id": str(school_id),
            "is_active": True,
        }),
    )

    app.dependency_overrides[get_current_user] = lambda: user
    try:
        with TestClient(app) as client:
            response = client.get(
                endpoint,
                headers={"X-School-ID": str(school_id)},
            )

        assert response.status_code == 200
        assert response.json()["school_id"] == str(school_id)
        assert response.json()["access"] == "granted"
        assert response.json()["read_only"] is True
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_super_admin_access_without_school_is_rejected(endpoint):
    user = make_user("super_admin")
    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.get(endpoint)

        assert response.status_code == 400
    finally:
        app.dependency_overrides.pop(get_current_user, None)

@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_school_admin_uses_assigned_school(endpoint):
    school_id = uuid4()
    user = make_user("school_admin", school_id)
    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.get(endpoint)

        assert response.status_code == 200
        assert response.json()["school_id"] == str(school_id)
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_student_cannot_access_reception():
    user = make_user("student", uuid4())
    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.get("/api/operations/reception")

        assert response.status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)
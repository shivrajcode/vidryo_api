from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.core.auth import User
from app.modules.operations.school_context import get_school_context


def make_user(role, school_id):
    return User(
        id=uuid4(),
        school_id=school_id,
        role=role,
        full_name="Test User",
        preferred_language="en",
    )


class MockSchoolQuery:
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


class MockSchoolSupabase:
    def __init__(self, school):
        self.school = school

    def table(self, name):
        assert name == "schools"
        return MockSchoolQuery(self.school)


@pytest.mark.anyio
async def test_super_admin_must_select_school():
    user = make_user("super_admin", None)

    with pytest.raises(HTTPException) as exc:
        await get_school_context(user, None)

    assert exc.value.status_code == 400


@pytest.mark.anyio
async def test_super_admin_can_select_active_school(monkeypatch):
    import app.modules.operations.school_context as context

    school_id = uuid4()
    user = make_user("super_admin", None)

    monkeypatch.setattr(
        context,
        "get_supabase",
        lambda: MockSchoolSupabase(
            {"id": str(school_id), "is_active": True}
        ),
    )

    result = await get_school_context(user, school_id)

    assert result == school_id


@pytest.mark.anyio
@pytest.mark.parametrize(
    "school",
    [
        None,
        {"id": str(uuid4()), "is_active": False},
    ],
)
async def test_super_admin_cannot_select_missing_or_inactive_school(
    monkeypatch, school
):
    import app.modules.operations.school_context as context

    user = make_user("super_admin", None)

    monkeypatch.setattr(
        context,
        "get_supabase",
        lambda: MockSchoolSupabase(school),
    )

    with pytest.raises(HTTPException) as exc:
        await get_school_context(user, uuid4())

    assert exc.value.status_code == 404


@pytest.mark.anyio
async def test_school_database_error_fails_closed(monkeypatch):
    import app.modules.operations.school_context as context

    class BrokenQuery(MockSchoolQuery):
        async def execute(self):
            raise RuntimeError("Database unavailable")

    class BrokenSupabase:
        def table(self, name):
            return BrokenQuery(None)

    monkeypatch.setattr(
        context,
        "get_supabase",
        lambda: BrokenSupabase(),
    )

    user = make_user("super_admin", None)

    with pytest.raises(HTTPException) as exc:
        await get_school_context(user, uuid4())

    assert exc.value.status_code == 503


@pytest.mark.anyio
async def test_regular_user_uses_assigned_school():
    school_id = uuid4()
    user = make_user("school_admin", school_id)

    result = await get_school_context(user, None)

    assert result == school_id


@pytest.mark.anyio
async def test_regular_user_cannot_override_school():
    assigned_school_id = uuid4()
    another_school_id = uuid4()
    user = make_user("school_admin", assigned_school_id)

    with pytest.raises(HTTPException) as exc:
        await get_school_context(user, another_school_id)

    assert exc.value.status_code == 403


@pytest.mark.anyio
async def test_regular_user_without_school_is_denied():
    user = make_user("school_admin", None)

    with pytest.raises(HTTPException) as exc:
        await get_school_context(user, None)

    assert exc.value.status_code == 403

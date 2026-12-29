from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.core.auth import User
from app.modules.operations.permissions import (
    require_assistant_access,
    require_transport_management_access,
)


def make_user(role: str, school_id=None) -> User:
    return User(
        id=uuid4(),
        school_id=school_id if school_id is not None else uuid4(),
        role=role,
        full_name="Test User",
        preferred_language="en",
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("role", "assistant"),
    [
        ("super_admin", "transport"),
        ("super_admin", "reception"),
        ("super_admin", "library"),
        ("super_admin", "canteen"),
        ("school_admin", "transport"),
        ("school_admin", "reception"),
        ("school_admin", "library"),
        ("school_admin", "canteen"),
        ("student", "transport"),
        ("student", "library"),
        ("student", "canteen"),
        ("parent", "transport"),
        ("parent", "reception"),
        ("parent", "library"),
        ("parent", "canteen"),
        ("teacher", "transport"),
        ("teacher", "library"),
        ("teacher", "canteen"),
    ],
)
async def test_allowed_role_assistant_access(role, assistant):
    user = make_user(role)
    await require_assistant_access(user, assistant)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("role", "assistant"),
    [
        ("accountant", "transport"),
        ("accountant", "reception"),
        ("accountant", "library"),
        ("accountant", "canteen"),
        ("student", "reception"),
        ("teacher", "reception"),
    ],
)
async def test_denied_role_assistant_access(role, assistant):
    user = make_user(role)

    with pytest.raises(HTTPException) as exc:
        await require_assistant_access(user, assistant)

    assert exc.value.status_code == 403


@pytest.mark.anyio
async def test_non_super_admin_without_school_is_denied():
    user = User(
        id=uuid4(),
        school_id=None,
        role="school_admin",
        full_name="Test User",
        preferred_language="en",
    )

    with pytest.raises(HTTPException) as exc:
        await require_assistant_access(user, "transport")

    assert exc.value.status_code == 403


@pytest.mark.anyio
async def test_unknown_assistant_is_not_found():
    user = make_user("super_admin")

    with pytest.raises(HTTPException) as exc:
        await require_assistant_access(user, "unknown")

    assert exc.value.status_code == 404


class MockStaffQuery:
    def __init__(self, records):
        self.records = records

    def select(self, *args, **kwargs):
        return self

    def eq(self, *args, **kwargs):
        return self

    def limit(self, *args, **kwargs):
        return self

    async def execute(self):
        from types import SimpleNamespace
        return SimpleNamespace(data=self.records)


class MockStaffSupabase:
    def __init__(self, records):
        self.records = records

    def table(self, name):
        assert name == "staff_members"
        return MockStaffQuery(self.records)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "department",
    ["transport", "reception", "library", "canteen"],
)
async def test_staff_can_access_matching_department(monkeypatch, department):
    import app.modules.operations.permissions as permissions

    user = make_user("staff")
    monkeypatch.setattr(
        permissions,
        "get_supabase",
        lambda: MockStaffSupabase([{"department": department}]),
    )

    await require_assistant_access(user, department)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("department", "assistant"),
    [
        ("transport", "reception"),
        ("reception", "transport"),
        ("library", "canteen"),
        ("canteen", "library"),
        ("teaching", "transport"),
        ("admin", "reception"),
        ("accounts", "library"),
        ("other", "canteen"),
    ],
)
async def test_staff_cannot_access_other_departments(
    monkeypatch, department, assistant
):
    import app.modules.operations.permissions as permissions

    user = make_user("staff")
    monkeypatch.setattr(
        permissions,
        "get_supabase",
        lambda: MockStaffSupabase([{"department": department}]),
    )

    with pytest.raises(HTTPException) as exc:
        await require_assistant_access(user, assistant)

    assert exc.value.status_code == 403


@pytest.mark.anyio
@pytest.mark.parametrize("records", [[], [{"department": "transport"}, {"department": "transport"}]])
async def test_staff_without_unique_record_is_denied(monkeypatch, records):
    import app.modules.operations.permissions as permissions

    user = make_user("staff")
    monkeypatch.setattr(
        permissions,
        "get_supabase",
        lambda: MockStaffSupabase(records),
    )

    with pytest.raises(HTTPException) as exc:
        await require_assistant_access(user, "transport")

    assert exc.value.status_code == 403


@pytest.mark.anyio
async def test_super_admin_can_manage_transport_tracking():
    user = User(
        id=uuid4(),
        school_id=None,
        role="super_admin",
        full_name="Test Super Admin",
        preferred_language="en",
    )

    await require_transport_management_access(user, uuid4())


@pytest.mark.anyio
async def test_school_admin_can_manage_own_school():
    school_id = uuid4()
    user = make_user("school_admin", school_id)

    await require_transport_management_access(user, school_id)


@pytest.mark.anyio
async def test_school_admin_cannot_manage_another_school():
    user = make_user("school_admin")

    with pytest.raises(HTTPException) as exc:
        await require_transport_management_access(user, uuid4())

    assert exc.value.status_code == 403


@pytest.mark.anyio
async def test_transport_staff_can_manage_tracking(monkeypatch):
    import app.modules.operations.permissions as permissions

    user = make_user("staff")
    monkeypatch.setattr(
        permissions,
        "get_supabase",
        lambda: MockStaffSupabase([
            {
                "id": str(uuid4()),
                "department": "transport",
                "is_active": True,
            }
        ]),
    )

    await require_transport_management_access(user, user.school_id)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "role",
    ["parent", "student", "teacher", "accountant"],
)
async def test_non_management_roles_cannot_manage_tracking(role):
    user = make_user(role)

    with pytest.raises(HTTPException) as exc:
        await require_transport_management_access(user, user.school_id)

    assert exc.value.status_code == 403


@pytest.mark.anyio
async def test_staff_from_another_school_cannot_manage_tracking(monkeypatch):
    import app.modules.operations.permissions as permissions

    user = make_user("staff")
    other_school_id = uuid4()

    monkeypatch.setattr(
        permissions,
        "get_supabase",
        lambda: MockStaffSupabase([
            {
                "id": str(uuid4()),
                "department": "transport",
                "is_active": True,
            }
        ]),
    )

    with pytest.raises(HTTPException) as exc:
        await require_transport_management_access(user, other_school_id)

    assert exc.value.status_code == 403


@pytest.mark.anyio
@pytest.mark.parametrize(
    "records",
    [
        [],
        [
            {
                "id": str(uuid4()),
                "department": "reception",
                "is_active": True,
            }
        ],
        [
            {
                "id": str(uuid4()),
                "department": "transport",
                "is_active": False,
            }
        ],
        [
            {
                "id": str(uuid4()),
                "department": "transport",
                "is_active": True,
            },
            {
                "id": str(uuid4()),
                "department": "transport",
                "is_active": True,
            },
        ],
    ],
)
async def test_invalid_transport_staff_records_are_denied(
    monkeypatch, records
):
    import app.modules.operations.permissions as permissions

    user = make_user("staff")
    monkeypatch.setattr(
        permissions,
        "get_supabase",
        lambda: MockStaffSupabase(records),
    )

    with pytest.raises(HTTPException) as exc:
        await require_transport_management_access(user, user.school_id)

    assert exc.value.status_code == 403

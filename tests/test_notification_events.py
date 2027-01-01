"""Who gets an inbox notification when a notice is published or attendance is saved."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.modules.assistant.notices import transition, validate_target
from app.modules.assistant.schemas import Draft
from app.modules.attendance.schemas import SaveIn
from app.modules.notifications import events
from tests.test_attendance import TODAY, entries, service, world  # noqa: F401  (fixtures)

pytestmark = pytest.mark.anyio


@pytest.fixture
def family(world):  # noqa: F811
    """Aarav and Hari (another class) have logins and a parent each; Pasang is in another school."""
    people = {}
    for name in ("Aarav Shrestha", "Hari KC", "Pasang Sherpa"):
        first, student = name.split()[0], next(s for s in world.tables["students"] if s["full_name"] == name)
        for role in ("student", "parent"):
            people[f"{first} {role}"] = pid = str(uuid4())
            world.tables["profiles"].append({"id": pid, "school_id": student["school_id"], "role": role})
        student["profile_id"] = people[f"{first} student"]
        world.tables["parent_students"].append({"school_id": student["school_id"], "student_id": student["id"],
                                                "parent_profile_id": people[f"{first} parent"]})
    people["admin"] = str(world.admin.id)
    world.tables["profiles"].append({"id": people["admin"], "school_id": str(world.a), "role": "school_admin"})
    return people


def told(world, family):  # noqa: F811
    names = {v: k for k, v in family.items()}
    return sorted(names[n["recipient_profile_id"]] for n in world.tables["notifications"] if n["status"] != "cancelled")


def notice(**extra):
    return {"id": str(uuid4()), "title": "Holiday", "body": "Closed on Friday", "audience": "all",
            "class_id": None, "expires_at": None, **extra}


@pytest.mark.parametrize("audience, expected", [
    ("students", ["Aarav student", "Hari student"]),
    ("parents", ["Aarav parent", "Hari parent"]),
    ("all", ["Aarav parent", "Aarav student", "Hari parent", "Hari student"]),
])
async def test_published_notice_reaches_its_audience_once(world, family, audience, expected):  # noqa: F811
    n = notice(audience=audience)
    assert await events.notice_published(world, str(world.a), n) == len(expected)
    assert await events.notice_published(world, str(world.a), n) == 0
    assert told(world, family) == expected


async def test_class_notice_and_expired_notice(world, family):  # noqa: F811
    old = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    assert await events.notice_published(world, str(world.a), notice(expires_at=old)) == 0
    await events.notice_published(world, str(world.a), notice(class_id=world.g8))
    assert told(world, family) == ["Aarav parent", "Aarav student"]


async def test_notice_reaches_students_only_when_published(world, family):  # noqa: F811
    row = {**notice(audience="students", class_id=world.g8), "school_id": str(world.a), "created_by": str(world.teacher.id), "status": "draft"}
    world.tables["notice_drafts"] = [row]
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(supabase=world)))
    await transition(row["id"], "submit", request, world.teacher)
    assert told(world, family) == ["admin"]
    await transition(row["id"], "approve", request, world.admin)
    assert told(world, family) == ["admin"]
    assert await transition(row["id"], "publish", request, world.admin) == {"status": "published", "notified": 1}
    assert told(world, family) == ["Aarav student", "admin"]


async def test_absence_alert_follows_corrections(world, service, family):  # noqa: F811
    async def save(status, day=TODAY):
        await service.save(world.teacher, SaveIn(class_id=world.g8, date=day, entries=entries(world, Aarav=status)))

    await save("absent", TODAY - timedelta(days=7))
    assert told(world, family) == []  # too old to be news
    await save("absent")
    await save("absent")
    assert told(world, family) == ["Aarav parent", "Aarav student"]
    assert world.tables["notifications"][0]["body"] == f"Aarav Shrestha: Marked absent on {TODAY}"
    await save("present")
    assert told(world, family) == []
    await save("absent")
    assert told(world, family) == ["Aarav parent", "Aarav student"]
    assert len(world.tables["notifications"]) == 2


async def test_attendance_is_saved_even_if_notifications_fail(world, service):  # noqa: F811
    del world.tables["notifications"]
    await service.save(world.teacher, SaveIn(class_id=world.g8, date=TODAY, entries=entries(world, Aarav="absent")))
    assert len(world.tables["attendance_records"]) == 3


async def test_teacher_must_choose_a_class_but_admin_may_send_to_everyone(world):  # noqa: F811
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(supabase=world)))
    everyone = Draft(title="T", body="B")
    with pytest.raises(HTTPException) as error:
        await validate_target(everyone, request, world.teacher)
    assert error.value.status_code == 422
    await validate_target(everyone, request, world.admin)

    row = {**notice(), "school_id": str(world.a), "created_by": str(world.teacher.id), "status": "draft"}
    world.tables["notice_drafts"] = [row]
    with pytest.raises(HTTPException) as error:
        await transition(row["id"], "submit", request, world.teacher)
    assert error.value.status_code == 409 and row["status"] == "draft"

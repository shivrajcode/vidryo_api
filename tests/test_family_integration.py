from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.modules.assistant.router import ask, AskIn
from app.modules.assistant.records import cards_for
from app.modules.assistant.notices import transition
from app.modules.assistant.language import detect_topics


@pytest.mark.anyio
@pytest.mark.parametrize(
    "question,label",
    [
        ("my attendance", "Attendance"),
        ("मेरो हाजिरी", "हाजिरी"),
        ("mero hajiri", "Hajiri"),
    ],
)
async def test_attendance_reads_only_owned_records(question, label):
    db = MagicMock()
    query = db.table.return_value.select.return_value
    query.gte.return_value = query.eq.return_value = query.lte.return_value = (
        query.order.return_value
    ) = query.limit.return_value = query
    query.execute = AsyncMock(
        side_effect=[
            SimpleNamespace(data=[{"status": "present", "date": "2026-12-20"}]),
            SimpleNamespace(data=[]),
        ]
    )
    cards = await cards_for(
        db,
        SimpleNamespace(school_id="school"),
        {"id": "student"},
        question,
        detect_topics(question),
    )
    assert cards[0]["title"] == label and cards[0]["metrics"]["Present"] == 1
    query.eq.assert_any_call("student_id", "student")
    query.eq.assert_any_call("school_id", "school")


@pytest.mark.anyio
async def test_unlinked_parent_denied_before_ai():
    db = MagicMock()
    query = db.table.return_value.select.return_value
    query.eq.return_value = query
    query.execute = AsyncMock(return_value=SimpleNamespace(data=[]))
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(supabase=db)))
    gateway = AsyncMock()
    with pytest.raises(HTTPException) as exc:
        await ask(
            AskIn(student_id=uuid4(), question="fees"),
            req,
            SimpleNamespace(id=uuid4(), school_id=uuid4(), role="parent"),
            gateway,
        )
    assert exc.value.status_code == 403
    gateway.run.assert_not_called()


@pytest.mark.anyio
async def test_teacher_cannot_publish():
    with pytest.raises(HTTPException) as exc:
        await transition(
            uuid4(), "publish", None, SimpleNamespace(role="teacher", school_id=uuid4())
        )
    assert exc.value.status_code == 403

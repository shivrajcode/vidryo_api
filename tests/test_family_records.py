from datetime import date
from types import SimpleNamespace as Row
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.assistant.records import cards_for, period
from app.modules.assistant.router import AskIn, ask
from app.modules.assistant.service import students_for
from app.modules.ai_layer.errors import AIProviderError
from app.modules.notifications.router import read_all
from scripts.evaluate_family import evaluate


def database(data):
    db = MagicMock()
    queries = {}
    for table, rows in data.items():
        q = MagicMock()
        for operation in (
            "select",
            "eq",
            "neq",
            "is_",
            "in_",
            "or_",
            "lte",
            "gte",
            "lt",
            "order",
            "limit",
            "range",
            "update",
        ):
            getattr(q, operation).return_value = q
        q.execute = AsyncMock(return_value=Row(data=rows))
        queries[table] = q
    db.table.side_effect = queries.__getitem__
    return db, queries


def user(role="parent"):
    return Row(id=uuid4(), school_id=uuid4(), role=role)


@pytest.mark.anyio
async def test_exact_partial_and_waived_balances():
    db, queries = database(
        {
            "fee_invoices": [
                dict(
                    id="a",
                    title="Term",
                    amount="100.10",
                    status="partial",
                    due_date="2020-01-01",
                ),
                dict(
                    id="b",
                    title="Books",
                    amount="50",
                    status="waived",
                    due_date="2020-01-01",
                ),
            ],
            "fee_payments": [dict(invoice_id="a", amount="33.33")],
        }
    )
    (card,) = await cards_for(db, user(), {"id": "s"}, "How much do I owe?", ["fees"])
    assert card["metrics"]["Outstanding"] == card["metrics"]["Overdue"] == "NPR 66.77"
    assert card["metrics"]["Recorded payments"] == "NPR 33.33"
    queries["fee_invoices"].eq.assert_any_call("student_id", "s")


@pytest.mark.anyio
async def test_linked_children_and_cross_school_class():
    u = user()
    db, q = database(
        {
            "parent_students": [{"student_id": "a"}, {"student_id": "b"}],
            "students": [
                {"id": "a", "class_id": "c", "classes": {"school_id": "foreign"}},
                {"id": "b"},
            ],
        }
    )
    rows = await students_for(db, u)
    assert len(rows) == 2 and rows[0]["class_id"] is None
    q["students"].in_.assert_called_once_with("id", ["a", "b"])
    q["students"].eq.assert_any_call("school_id", str(u.school_id))
    q["parent_students"].eq.assert_any_call("parent_profile_id", str(u.id))


@pytest.mark.anyio
async def test_quota_fallback_and_private_prompt():
    u = user("student")
    sid = uuid4()
    db, queries = database(
        {
            "students": [dict(id=str(sid), class_id=None)],
            "attendance_records": [],
            "family_attendance_days": [],
        }
    )
    gateway = AsyncMock()
    gateway.run.side_effect = AIProviderError()
    req = Row(app=Row(state=Row(supabase=db)))
    reply = await ask(
        AskIn(student_id=sid, question="Was Synthetic Person present today?"),
        req,
        u,
        gateway,
    )
    assert (
        reply["route"] == "local fallback"
        and reply["cards"][0]["metrics"]["Present / marked (%)"] is None
    )
    assert "Synthetic Person" not in gateway.run.call_args.args[2]
    queries["students"].eq.assert_any_call("profile_id", str(u.id))


@pytest.mark.anyio
async def test_read_all_only_updates_own_visible_unread():
    u = user()
    db, q = database({"notifications": []})
    await read_all(Row(app=Row(state=Row(supabase=db))), u)
    for key, value in [
        ("school_id", str(u.school_id)),
        ("recipient_profile_id", str(u.id)),
        ("channel", "in_app"),
    ]:
        q["notifications"].eq.assert_any_call(key, value)
    q["notifications"].is_.assert_called_with("read_at", "null")
    q["notifications"].neq.assert_called_with("status", "cancelled")


@pytest.mark.anyio
async def test_published_audience_class_and_school_filters():
    u = user()
    db, q = database({"family_published_notices": []})
    await cards_for(db, u, {"id": "s", "class_id": "c"}, "notices", ["notices"])
    q["family_published_notices"].in_.assert_called_with("audience", ["all", "parents"])
    q["family_published_notices"].or_.assert_called_with(
        "class_id.is.null,class_id.eq.c"
    )
    assert q["family_published_notices"].lte.call_args.args[0] == "published_at"


@pytest.mark.anyio
async def test_homework_and_exams_use_verified_class():
    u = user("student")
    db, q = database(
        {
            "assignments": [
                dict(id="a", title="Write", subject_id="b", due_date="2026-12-22")
            ],
            "assignment_submissions": [dict(assignment_id="a", status="submitted")],
            "subjects": [dict(id="b", name="English")],
            "exams": [],
        }
    )
    homework, exams = await cards_for(
        db,
        u,
        {"id": "s", "class_id": "c", "classes": {"academic_year": "2083"}},
        "homework tomorrow and exams",
        ["homework", "exams"],
    )
    assert homework["rows"][0]["Submission"] == "submitted" and not exams["rows"]
    q["assignments"].eq.assert_any_call("class_id", "c")
    q["assignment_submissions"].eq.assert_any_call("student_id", "s")
    q["exams"].eq.assert_any_call("academic_year", "2083")


def test_date_and_input_boundaries():
    today = date(2024, 3, 1)
    assert period("last month", today) == (date(2024, 2, 1), date(2024, 2, 29))
    with pytest.raises(ValidationError):
        AskIn(student_id=uuid4(), question="   ")


def test_synthetic_routing_regression():
    results = evaluate()
    assert results["exact"] >= 0.90 and results["macro_f1"] >= 0.90


@pytest.mark.anyio
@pytest.mark.parametrize("school_day,eligible,unmarked", [(True, 1, 1), (False, 0, 0)])
async def test_missing_mark_and_calendar(school_day, eligible, unmarked):
    day = "2026-12-21"
    db, _ = database(
        {
            "attendance_records": [],
            "family_attendance_days": [{"day": day, "is_school_day": school_day}],
        }
    )
    (card,) = await cards_for(
        db, user(), {"id": "s"}, "Attendance on " + day, ["attendance"]
    )
    metrics = card["metrics"]
    assert (metrics["Eligible days"], metrics["Unmarked days"], metrics["Absent"]) == (
        eligible,
        unmarked,
        0,
    )
    assert metrics["Present / marked (%)"] is None


@pytest.mark.anyio
async def test_invalid_model_label_cannot_select_a_table():
    u, sid = user("student"), uuid4()
    db, _ = database({"students": [{"id": str(sid)}]})
    gateway = AsyncMock()
    gateway.run.return_value = Row(text="unrecognized category")
    req = Row(app=Row(state=Row(supabase=db)))
    reply = await ask(
        AskIn(student_id=sid, question="Was that on the register?"), req, u, gateway
    )
    assert reply["cards"] == []
    db.table.assert_called_once_with("students")


@pytest.mark.anyio
async def test_notice_suggestion_keeps_personal_text_local():
    from app.modules.assistant.notices import wording, Draft

    gateway = AsyncMock()
    gateway.run.return_value = Row(text="Please review the following school update.")
    body = Draft(title="Fee reminder", body="Synthetic Name paid NPR 321 yesterday.")
    result = await wording(body, user("teacher"), gateway)
    assert result["body"].endswith(body.body)
    assert (
        "Synthetic" not in gateway.run.call_args.args[2]
        and "321" not in gateway.run.call_args.args[2]
    )

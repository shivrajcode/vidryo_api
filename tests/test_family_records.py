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
            "delete",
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
            "students": [dict(id=str(sid), full_name="Synthetic Person", class_id=None)],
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
        and reply["cards"][0]["metrics"]["Attendance (%)"] is None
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
    assert metrics["Attendance (%)"] is None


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


@pytest.mark.anyio
@pytest.mark.parametrize("question,topic", [
    ("Aarav's attendance", "attendance"),
    ("Can you show my fees?", "fees"),
    ("Was she absent yesterday?", "attendance"),
    ("शुल्क कति बाँकी छ?", "fees"),
    ("Hello", None),
    ("bholi ko homework ke cha", "homework"),
    ("भोलिको गृहकार्य के छ?", "homework"),
    ("yo mahina ko hajiri", "attendance"),
    ("शुल्कको विवरण", "fees"),
    ("What is the fee for transport?", "fees"),
    ("Notice for parents", "notices"),
    ("Aarav attendance", "attendance"),
    ("Show cumulative attendance", "attendance"),
    ("Show monthly attendance for January", "attendance"),
    ("Could you kindly check my attendance?", "attendance"),
    ("Aarav ko hajiri", "attendance"),
    ("Show Aarav Sharma’s attendance", "attendance"),
])
async def test_normal_questions_with_multiple_linked_children(question, topic):
    sid = uuid4()
    linked = [
        {"id": str(sid), "full_name": "Aarav Sharma", "class_id": "class-a"},
        {"id": str(uuid4()), "full_name": "Riya Sharma"},
    ]
    db, queries = database({
        "students": linked,
        "parent_students": [{"student_id": row["id"]} for row in linked],
        "attendance_records": [], "family_attendance_days": [], "fee_invoices": [],
        "assignments": [], "subjects": [], "family_published_notices": [],
    })
    gateway = AsyncMock()
    gateway.run.return_value = Row(text=topic or "unknown")
    reply = await ask(
        AskIn(student_id=sid, question=question),
        Row(app=Row(state=Row(supabase=db))), user(), gateway,
    )
    assert reply["route"] != "privacy"
    assert reply["answer"].startswith("Aarav Sharma: ")
    assert [card["type"] for card in reply["cards"]] == ([topic] if topic else [])
    if topic in ("fees", "attendance"):
        table = "attendance_records" if topic == "attendance" else "fee_invoices"
        queries[table].eq.assert_any_call("student_id", str(sid))
    elif topic == "homework":
        queries["assignments"].eq.assert_any_call("class_id", "class-a")
    elif topic == "notices":
        queries["family_published_notices"].in_.assert_called_with("audience", ["all", "parents"])
    else:
        assert "Try asking" in reply["answer"]


@pytest.mark.anyio
@pytest.mark.parametrize("question,previous", [
    ("Show Sita Rai's attendance", ""),
    ("Sita attendance", ""),
    ("Show Sita attendance", ""),
    ("show fees for sita rai", ""),
    ("Was Sita present today?", ""),
    ("Sita Rai ko homework dekhau", ""),
    ("सीता राईको नतिजा देखाउनुहोस्", ""),
    ("Explain this in Nepali", "Show Sita Rai's marks"),
    ("Show Second Child’s attendance", ""),
    ("Show Sita’s fees", ""),
    ("Show Sita Rai attendance", ""),
    ("Show S1234 homework", ""),
])
@pytest.mark.parametrize("role", ["parent", "student"])
async def test_identity_refusal_precedes_records_and_gateway(question, previous, role):
    sid = uuid4()
    linked = [{"id": str(sid), "full_name": "Selected Child"}]
    if role == "parent":
        linked.append({"id": str(uuid4()), "full_name": "Second Child"})
    db, queries = database({
        "students": linked,
        "parent_students": [{"student_id": row["id"]} for row in linked],
    })
    gateway = AsyncMock()
    reply = await ask(AskIn(student_id=sid, question=question, previous_question=previous,
                            previous_topic="attendance"), Row(app=Row(state=Row(supabase=db))),
                      user(role), gateway)
    assert reply["answer"].startswith("Selected Child: ")
    assert reply["route"] == "privacy" and reply["cards"] == [] and reply["answer"]
    gateway.run.assert_not_awaited()
    assert all(call.args[0] in queries for call in db.table.call_args_list)


@pytest.mark.anyio
@pytest.mark.parametrize("question", ["What is my child's attendance?", "मेरो छोराको हाजिरी",
                                     "mero chhora ko hajiri", "Show Selected Child’s attendance"])
async def test_selected_child_can_read_attendance(question):
    sid = uuid4()
    db, queries = database({
        "students": [{"id": str(sid), "full_name": "Selected Child"}],
        "parent_students": [{"student_id": str(sid)}],
        "attendance_records": [], "family_attendance_days": [],
    })
    reply = await ask(AskIn(student_id=sid, question=question), Row(app=Row(state=Row(supabase=db))),
                      user(), AsyncMock())
    assert reply["cards"][0]["type"] == "attendance"
    queries["attendance_records"].eq.assert_any_call("student_id", str(sid))


@pytest.mark.anyio
@pytest.mark.parametrize("statuses,percent", [
    ([], None), (["excused"], None), (["present"], 100), (["absent"], 0),
    (["late"], 100), (["present", "absent", "late", "excused"], 66.7),
])
async def test_assistant_and_report_card_attendance(statuses, percent):
    from decimal import Decimal
    from app.modules.report_cards.facts import compute_facts, SubjectMark

    rows = [{"date": f"2026-12-{i+1:02}", "status": status} for i, status in enumerate(statuses)]
    db, _ = database({"attendance_records": rows, "family_attendance_days": []})
    (card,) = await cards_for(db, user(), {"id": "s"}, "attendance trend", ["attendance"])
    facts = compute_facts(student_name="Fixture", class_name="A", exam_name="Term",
                          marks=[SubjectMark("Math", Decimal(1), Decimal(2))],
                          attendance_statuses=statuses)
    assert card["metrics"]["Attendance (%)"] == percent
    assert (facts["attendance"] or {}).get("percent") == percent


@pytest.mark.anyio
@pytest.mark.parametrize("marks", [[], [{"marks_obtained": 50}]])
@pytest.mark.parametrize("language", ["en", "ne", "roman"])
async def test_unreleased_exam_marks_are_never_read(marks, language):
    sid = uuid4()
    db, queries = database({"students": [{"id": str(sid)}], "exam_results": marks})
    reply = await ask(AskIn(student_id=sid, question="What marks did my child get?", language=language),
                      Row(app=Row(state=Row(supabase=db))), user("student"), AsyncMock())
    assert reply["language"] == language and reply["cards"][0]["type"] == "results"
    assert reply["cards"][0]["rows"] == [] and reply["answer"]
    queries["exam_results"].execute.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize("role", ["teacher", "school_admin"])
@pytest.mark.parametrize("action", ["edit", "delete"])
async def test_draft_mutations_are_conditional(role, action):
    from fastapi import HTTPException
    from app.modules.assistant import notices

    u, draft_id = user(role), uuid4()
    class_id = uuid4()
    db, q = database({"notice_drafts": [{"id": str(draft_id)}],
                      "staff_members": [{"id": "t"}], "classes": [{"id": str(class_id)}]})
    req = Row(app=Row(state=Row(supabase=db)))
    async def mutate():
        if action == "edit":
            return await notices.edit(draft_id, notices.Draft(title="Title", body="Body", class_id=class_id), req, u)
        return await notices.delete(draft_id, req, u)
    await mutate()
    query = q["notice_drafts"]
    for key, value in [("id", str(draft_id)), ("school_id", str(u.school_id)), ("status", "draft")]:
        query.eq.assert_any_call(key, value)
    if role == "teacher":
        query.eq.assert_any_call("created_by", str(u.id))
    query.execute.return_value = Row(data=[])
    with pytest.raises(HTTPException) as error:
        await mutate()
    assert error.value.status_code == 409


@pytest.mark.anyio
@pytest.mark.parametrize("role", ["teacher", "student", "parent", "school_admin"])
async def test_only_school_admin_can_reject_review(role):
    from fastapi import HTTPException
    from app.modules.assistant.notices import transition

    u = user(role)
    db, q = database({"notice_drafts": [{"status": "rejected"}]})
    args = (uuid4(), "reject", Row(app=Row(state=Row(supabase=db))), u)
    if role != "school_admin":
        with pytest.raises(HTTPException) as error:
            await transition(*args)
        assert error.value.status_code == 403
        db.table.assert_not_called()
        return
    assert await transition(*args) == {"status": "rejected"}
    q["notice_drafts"].eq.assert_any_call("status", "review")
    q["notice_drafts"].eq.assert_any_call("school_id", str(u.school_id))
    assert q["notice_drafts"].update.call_args.args[0]["rejected_by"] == str(u.id)
    q["notice_drafts"].execute.return_value = Row(data=[])
    with pytest.raises(HTTPException) as error:
        await transition(*args)
    assert error.value.status_code == 409


@pytest.mark.anyio
@pytest.mark.parametrize("action", ["edit", "delete"])
@pytest.mark.parametrize("role", ["student", "parent"])
async def test_family_cannot_mutate_drafts(action, role):
    from fastapi import HTTPException
    from app.modules.assistant import notices

    with pytest.raises(HTTPException) as error:
        if action == "edit":
            await notices.edit(uuid4(), notices.Draft(title="T", body="B"), None, user(role))
        else:
            await notices.delete(uuid4(), None, user(role))
    assert error.value.status_code == 403


@pytest.mark.parametrize("fields", [
    {"body": " "}, {"title": " "}, {"audience": "unknown"}, {"language": "invalid"}
])
def test_notice_content_validation(fields):
    from app.modules.assistant.schemas import Draft

    with pytest.raises(ValidationError):
        Draft(**({"title": "Title", "body": "Body"} | fields))


@pytest.mark.anyio
@pytest.mark.parametrize("role", ["parent", "student"])
async def test_foreign_student_id_denied_before_results_or_ai(role):
    from fastapi import HTTPException

    u = user(role)
    allowed_id, foreign_id = uuid4(), uuid4()
    db, queries = database({"students": [{"id": str(allowed_id)}],
                            "parent_students": [{"student_id": str(allowed_id)}]})
    gateway = AsyncMock()
    with pytest.raises(HTTPException) as error:
        await ask(AskIn(student_id=foreign_id, question="What marks did my child get?"),
                  Row(app=Row(state=Row(supabase=db))), u, gateway)
    assert error.value.status_code == 403
    queries["students"].eq.assert_any_call("school_id", str(u.school_id))
    if role == "parent":
        queries["parent_students"].eq.assert_any_call("school_id", str(u.school_id))
    gateway.run.assert_not_awaited()

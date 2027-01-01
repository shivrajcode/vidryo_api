"""Read-only school record projections. Call only after verifying the family relationship."""

import asyncio
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import re

from fastapi import HTTPException
from postgrest.exceptions import APIError

from app.modules.assistant.language import asks_about_today, detect_language
from app.modules.assistant.service import LABELS
from app.modules.report_cards.facts import attendance_facts
from app.modules.notifications.service import visible

KATHMANDU = timezone(timedelta(hours=5, minutes=45))


def period(question, today):
    text = question.casefold()
    explicit = re.search(r"\b\d{4}-\d{2}-\d{2}\b", text)
    if explicit:
        try:
            day = date.fromisoformat(explicit[0])
        except ValueError:
            raise HTTPException(422, "Enter a valid date in YYYY-MM-DD format.")
        return day, day
    if asks_about_today(text):
        return today, today
    if any(word in text for word in ("yesterday", "hijo", "हिजो")):
        return today - timedelta(days=1), today - timedelta(days=1)
    if any(
        w in text for w in ("last month", "गत महिना", "pohor mahina", "gako mahina")
    ):
        end = today.replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end
    if any(word in text for word in ("week", "हप्ता", "saptaha", "hapta")):
        sunday = today - timedelta(days=(today.weekday() + 1) % 7)
        if "last week" in text:
            return sunday - timedelta(days=7), sunday - timedelta(days=1)
        return sunday, today
    return today.replace(day=1), today


async def all_rows(query):
    rows = []
    while True:
        page = (await query.range(len(rows), len(rows) + 199).execute()).data or []
        rows.extend(page)
        if len(page) < 200:
            return rows


async def cards_for(db, user, student, question, topics, language="auto"):
    today = datetime.now(KATHMANDU).date()
    lang = detect_language(question) if language == "auto" else language
    index = ("en", "ne", "roman").index(lang)
    school = str(user.school_id)
    sid = student["id"]
    cls = student.get("class_id")

    def query(table, fields):
        return db.table(table).select(fields).eq("school_id", school)

    async def card(topic):
        rows, metrics = [], {}
        heading = LABELS.get(
            topic, ("Personal notifications", "व्यक्तिगत सूचना", "Mera alerts")
        )[index]
        if topic == "attendance":
            start, end = period(question, today)
            rows = (
                await query("attendance_records", "date,status")
                .eq("student_id", sid)
                .gte("date", str(start))
                .lte("date", str(end))
                .order("date", desc=True)
                .execute()
            ).data
            attendance = attendance_facts(r["status"] for r in rows)
            metrics = {
                "Period": f"{start} – {end}",
                "Marked days": len(rows),
                "Present": sum(r["status"] == "present" for r in rows),
                "Late": sum(r["status"] == "late" for r in rows),
                "Excused": sum(r["status"] == "excused" for r in rows),
                "Absent": sum(r["status"] == "absent" for r in rows),
                "Attendance (%)": attendance["percent"] if attendance else None,
                "Eligible days": None,
                "Unmarked days": None,
            }
            try:
                calendar = (
                    await query("family_attendance_days", "day,is_school_day")
                    .eq("student_id", sid)
                    .gte("day", str(start))
                    .lte("day", str(end))
                    .execute()
                ).data
            except APIError as err:
                if err.code not in ("PGRST205", "42P01"):
                    raise
                calendar = []
            if len(calendar) == (end - start).days + 1:
                eligible = {day["day"] for day in calendar if day["is_school_day"]}
                metrics["Eligible days"] = len(eligible)
                metrics["Unmarked days"] = len(eligible - {r["date"] for r in rows})
            if "trend" in question.casefold():
                by_week = {}
                for record in rows:
                    day = date.fromisoformat(record["date"])
                    week = str(day - timedelta(days=(day.weekday() + 1) % 7))
                    by_week.setdefault(week, []).append(record["status"])
                for week, statuses in sorted(by_week.items()):
                    weekly = attendance_facts(statuses)
                    metrics["Week of " + week + " (%)"] = weekly["percent"] if weekly else None
        elif topic == "results":
            # Exam marks have no family release state. The localized summary explains access.
            return {"type": topic, "title": heading, "metrics": {}, "rows": []}
        elif topic == "fees":
            invoices = await all_rows(
                query("fee_invoices", "id,title,amount,due_date,status")
                .eq("student_id", sid)
                .order("id")
            )
            paid = {}
            for offset in range(0, len(invoices), 100):
                ids = [i["id"] for i in invoices[offset : offset + 100]]
                payments = await all_rows(
                    query("fee_payments", "invoice_id,amount,id")
                    .in_("invoice_id", ids)
                    .order("id")
                )
                for p in payments:
                    key = p["invoice_id"]
                    paid[key] = paid.get(key, Decimal(0)) + Decimal(str(p["amount"]))
            total = received = outstanding = overdue = Decimal(0)
            upcoming = []
            for inv in sorted(invoices, key=lambda i: i["due_date"]):
                amount = Decimal(str(inv["amount"]))
                receipt = paid.get(inv["id"], Decimal(0))
                balance = (
                    Decimal(0)
                    if inv["status"] in ("paid", "waived")
                    else max(Decimal(0), amount - receipt)
                )
                total += amount
                received += receipt
                outstanding += balance
                if inv["due_date"] < str(today):
                    overdue += balance
                elif balance:
                    upcoming.append(inv["due_date"])
                rows.append(
                    {
                        "Invoice": inv["title"],
                        "Due": inv["due_date"],
                        "Status": inv["status"],
                        "Balance (NPR)": f"{balance:,.2f}",
                    }
                )
            if invoices:
                metrics = {
                    k: f"NPR {v:,.2f}"
                    for k, v in [
                        ("Invoiced", total),
                        ("Recorded payments", received),
                        ("Outstanding", outstanding),
                        ("Overdue", overdue),
                    ]
                }
                metrics["Next due"] = min(upcoming, default=None)
        elif topic == "homework" and cls:
            q = (
                query("assignments", "id,title,due_date,subject_id")
                .eq("class_id", cls)
                .lte("assigned_on", str(today))
            )
            subjects = (await query("subjects", "id,name").order("id").execute()).data
            names = {row["id"]: row["name"] for row in subjects}
            requested = [key for key, name in names.items() if name.casefold() in question.casefold()]
            if requested:
                q = q.in_("subject_id", requested)
            if any(w in question.lower() for w in ("tomorrow", "bholi", "भोलि")):
                q = q.eq("due_date", str(today + timedelta(days=1)))
            elif "overdue" in question.lower():
                q = q.lt("due_date", str(today))
            else:
                q = q.gte("due_date", str(today))
            assignments = (
                await q.order("due_date", desc="overdue" in question.lower())
                .limit(50)
                .execute()
            ).data
            if assignments:
                subs = (
                    await query("assignment_submissions", "assignment_id,status")
                    .eq("student_id", sid)
                    .in_("assignment_id", [a["id"] for a in assignments])
                    .execute()
                ).data
                statuses = {s["assignment_id"]: s["status"] for s in subs}
                for a in assignments:
                    status = statuses.get(a["id"])
                    if "overdue" in question.lower() and status in (
                        "submitted",
                        "late",
                    ):
                        continue
                    rows.append(
                        {
                            "Assignment": a["title"],
                            "Subject": names.get(a["subject_id"]),
                            "Due": a["due_date"],
                            "Submission": status,
                            "Due status": "Past due date" if a["due_date"] < str(today) else "Due today" if a["due_date"] == str(today) else "Upcoming",
                        }
                    )
        elif topic == "exams" and cls:
            classes = [student["classes"]] if student.get("classes") else []
            if classes:
                exams = (
                    await query("exams", "name,start_date,end_date")
                    .eq("academic_year", classes[0]["academic_year"])
                    .or_(f"end_date.gte.{today},start_date.gte.{today}")
                    .order("start_date")
                    .limit(50)
                    .execute()
                ).data
                rows = [
                    {
                        "Exam": e["name"],
                        "Starts": e["start_date"],
                        "Ends": e["end_date"],
                        "Days until start": (
                            max(0, (date.fromisoformat(e["start_date"]) - today).days)
                            if e["start_date"]
                            else None
                        ),
                    }
                    for e in exams
                ]
        elif topic == "notices":
            audience = "parents" if user.role == "parent" else "students"

            async def published(table):
                q = (
                    query(table, "title,body,audience,published_at")
                    .in_("audience", ["all", audience])
                    .lte("published_at", datetime.now(timezone.utc).isoformat())
                )
                q = (
                    q.or_(f"class_id.is.null,class_id.eq.{cls}")
                    if cls
                    else q.is_("class_id", "null")
                )
                return (
                    await q.order("published_at", desc=True).limit(50).execute()
                ).data

            try:
                rows = await published("family_published_notices")
            except APIError as err:
                if err.code not in ("PGRST205", "42P01"):
                    raise
                rows = await published("notices")
        elif topic == "notifications":
            q = (
                visible(db.table("notifications").select("title,body,created_at"), user)
            )
            rows = (
                await q.or_(f"student_id.is.null,student_id.eq.{sid}")
                .order("created_at", desc=True)
                .limit(30)
                .execute()
            ).data
        return {"type": topic, "title": heading, "metrics": metrics, "rows": rows}

    return await asyncio.gather(
        *(card(t) for t in topics if t in LABELS or t == "notifications")
    )

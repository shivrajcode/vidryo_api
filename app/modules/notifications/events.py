"""Create in-app notifications the moment something happens.

These use the same dedupe keys as the SQL rule run (generate_family_alerts), so an
event and a later rule run never tell the same person twice. The notification is
an extra: if it fails, the notice or attendance that caused it is still saved.
"""

import logging
from datetime import UTC, date, datetime, timedelta

log = logging.getLogger(__name__)
PAGE = 1000
ABSENCE_DAYS = 6  # same window as generate_family_alerts


async def _all(make_query, *order: str) -> list[dict]:
    rows: list[dict] = []
    while True:
        query = make_query()
        for column in order:
            query = query.order(column)
        data = (await query.range(len(rows), len(rows) + PAGE - 1).execute()).data or []
        rows += data
        if len(data) < PAGE:
            return rows


async def _profiles(db, school: str, role: str) -> set[str]:
    rows = await _all(lambda: db.table("profiles").select("id").eq("school_id", school).eq("role", role), "id")
    return {r["id"] for r in rows}


async def _family(db, school: str, class_id: str | None, audience: str = "all") -> dict[str, set[str]]:
    """{student_id: login ids of that student and/or their parents}, active students only."""
    def students():
        q = db.table("students").select("id, profile_id").eq("school_id", school).eq("is_active", True)
        return q.eq("class_id", class_id) if class_id else q

    rows = await _all(students, "id")
    people: dict[str, set[str]] = {r["id"]: set() for r in rows}
    if audience in ("all", "students"):
        logins = await _profiles(db, school, "student")
        for r in rows:
            if r["profile_id"] in logins:
                people[r["id"]].add(r["profile_id"])
    if audience in ("all", "parents"):
        logins = await _profiles(db, school, "parent")
        links = await _all(
            lambda: db.table("parent_students").select("student_id, parent_profile_id").eq("school_id", school),
            "student_id", "parent_profile_id",
        )
        for link in links:
            if link["student_id"] in people and link["parent_profile_id"] in logins:
                people[link["student_id"]].add(link["parent_profile_id"])
    return people


async def _send(db, school: str, rows: list[dict]) -> int:
    now = datetime.now(UTC).isoformat()
    created = 0
    for i in range(0, len(rows), 500):
        result = await db.table("notifications").upsert(
            [{"school_id": school, "status": "sent", "sent_at": now, **r} for r in rows[i:i + 500]],
            on_conflict="school_id,dedupe_key", ignore_duplicates=True,
        ).execute()
        created += len(result.data or [])
    return created


async def notice_submitted(db, school: str, notice: dict) -> int | None:
    """Tell the school admins that a notice is waiting for them."""
    try:
        return await _send(db, school, [{
            "recipient_profile_id": person, "type": "other", "title": "Notice waiting for approval",
            "body": notice["title"], "dedupe_key": f"notice_review:{notice['id']}:{person}",
        } for person in sorted(await _profiles(db, school, "school_admin"))])
    except Exception:
        log.exception("Could not notify admins about notice %s", notice.get("id"))
        return None


async def notice_published(db, school: str, notice: dict) -> int | None:
    """Tell everyone the notice is for. Returns how many people, or None if it failed."""
    try:
        expires = notice.get("expires_at")
        if expires and datetime.fromisoformat(expires) <= datetime.now(UTC):
            return 0
        people = await _family(db, school, notice.get("class_id"), notice["audience"])
        return await _send(db, school, [{
            "recipient_profile_id": person, "class_id": notice.get("class_id"), "type": "other",
            "title": notice["title"], "body": notice["body"], "dedupe_key": f"notice:{notice['id']}:{person}",
        } for person in sorted(set().union(*people.values()))])
    except Exception:
        log.exception("Could not notify people about notice %s", notice.get("id"))
        return None


async def attendance_saved(
    db, school: str, class_id: str, day: date, names: dict[str, str], absent: set[str], today: date,
) -> None:
    """Tell absent students and their parents; withdraw the alert if the mark was corrected."""
    try:
        def alerts(values: dict, students: set[str]):
            return (
                db.table("notifications").update(values).eq("school_id", school).eq("type", "student_absent")
                .in_("student_id", sorted(students)).like("dedupe_key", f"student_absent:%:{day}:%")
            )

        if corrected := set(names) - absent:
            await alerts({"status": "cancelled"}, corrected).execute()
        if not absent or day < today - timedelta(days=ABSENCE_DAYS):
            return
        # Absent again after a correction: bring the withdrawn alert back as unread.
        await alerts({"status": "sent", "read_at": None}, absent).eq("status", "cancelled").execute()
        people = await _family(db, school, class_id)
        await _send(db, school, [{
            "recipient_profile_id": person, "student_id": sid, "class_id": class_id, "type": "student_absent",
            "title": "student absent", "body": f"{names[sid]}: Marked absent on {day}",
            "dedupe_key": f"student_absent:{sid}:{day}:{person}",
        } for sid in sorted(absent) for person in sorted(people.get(sid, ()))])
    except Exception:
        log.exception("Could not send absence notifications for class %s on %s", class_id, day)

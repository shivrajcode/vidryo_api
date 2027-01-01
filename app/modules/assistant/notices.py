from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request

from app.core.auth import CurrentUser
from app.modules.ai_layer.dependencies import Gateway
from app.modules.ai_layer.errors import AIProviderError, LimitExceeded

from app.modules.assistant.schemas import Draft
from app.modules.assistant.language import detect_language, detect_topics
from app.modules.notifications import events

router = APIRouter(prefix="/notices")


def scope(user):
    if not user.school_id or user.role not in ("school_admin", "teacher"):
        raise HTTPException(403, "School editor required")
    return str(user.school_id)


@router.get("/classes")
async def target_classes(request: Request, user: CurrentUser):
    school = scope(user)
    db = request.app.state.supabase
    query = (
        db.table("classes")
        .select("id,name,section,academic_year")
        .eq("school_id", school)
    )
    if user.role == "teacher":
        staff = (
            await db.table("staff_members")
            .select("id")
            .eq("school_id", school)
            .eq("profile_id", str(user.id))
            .eq("is_active", True)
            .execute()
        ).data
        if not staff:
            return []
        query = query.in_("class_teacher_id", [s["id"] for s in staff])
    return (await query.order("name").order("section").execute()).data


@router.get("")
async def list_drafts(request: Request, user: CurrentUser):
    query = (
        request.app.state.supabase.table("notice_drafts")
        .select("id,title,body,audience,status,class_id,expires_at,language")
        .eq("school_id", scope(user))
    )
    if user.role == "teacher":
        query = query.eq("created_by", str(user.id))
    return (await query.execute()).data


async def validate_target(body: Draft, request: Request, user: CurrentUser):
    if body.expires_at and body.expires_at <= datetime.now(timezone.utc):
        raise HTTPException(422, "Choose a future expiry time.")
    if user.role == "teacher" and not body.class_id:
        raise HTTPException(422, "Choose one of your classes. Only a school admin can send to the whole school.")
    if body.class_id and not any(
        row["id"] == str(body.class_id) for row in await target_classes(request, user)
    ):
        raise HTTPException(403, "You cannot target that class.")


@router.post("")
async def create(body: Draft, request: Request, user: CurrentUser):
    await validate_target(body, request, user)
    row = dict(
        school_id=scope(user),
        created_by=str(user.id),
        **body.model_dump(mode="json", exclude_none=True),
    )
    return (
        await request.app.state.supabase.table("notice_drafts").insert(row).execute()
    ).data[0]


def editable(query, draft_id, user):
    query = query.eq("school_id", scope(user)).eq("id", str(draft_id)).eq("status", "draft")
    return query.eq("created_by", str(user.id)) if user.role == "teacher" else query


@router.put("/{draft_id}")
async def edit(draft_id: UUID, body: Draft, request: Request, user: CurrentUser):
    scope(user)
    await validate_target(body, request, user)
    query = request.app.state.supabase.table("notice_drafts").update(body.model_dump(mode="json"))
    if not (await editable(query, draft_id, user).execute()).data:
        raise HTTPException(409, "Draft unavailable or already transitioned")
    return {"status": "draft"}


@router.delete("/{draft_id}")
async def delete(draft_id: UUID, request: Request, user: CurrentUser):
    scope(user)
    query = request.app.state.supabase.table("notice_drafts").delete()
    if not (await editable(query, draft_id, user).execute()).data:
        raise HTTPException(409, "Draft unavailable or already transitioned")
    return {"status": "deleted"}


@router.post("/wording")
async def wording(body: Draft, user: CurrentUser, gateway: Gateway):
    scope(user)
    # Send only controlled metadata. The original notice stays inside the application.
    subjects = ", ".join(detect_topics(body.title + " " + body.body)) or "school update"
    language = {"en": "English", "ne": "Nepali", "roman": "Roman Nepali"}[
        body.language if body.language != "auto" else detect_language(body.body)
    ]
    prompt = (
        f"Draft one short polite introductory sentence in {language} for a {subjects} notice "
        f"to {body.audience}. Include no dates, names, amounts, events or claims. Plain text only."
    )
    try:
        result = await gateway.run(user, "notice_wording", prompt)
        intro = result.text.strip()
        suggested = intro + "\n\n" + body.body
        if intro and len(intro) <= 250 and len(suggested) <= 3000:
            return {
                "body": suggested,
                "status": "Review the suggested introduction before saving.",
            }
    except (AIProviderError, LimitExceeded):
        pass
    return {
        "body": body.body,
        "status": "Suggestion unavailable. You can continue editing your draft.",
    }


@router.post("/{draft_id}/{action}")
async def transition(
    draft_id: UUID,
    action: Literal["submit", "approve", "reject", "publish"],
    request: Request,
    user: CurrentUser,
):
    school = scope(user)
    if action != "submit" and user.role != "school_admin":
        raise HTTPException(403, "School admin review required")
    before, after = {
        "submit": ("draft", "review"),
        "reject": ("review", "rejected"),
        "approve": ("review", "approved"),
        "publish": ("approved", "published"),
    }[action]
    changes = {"status": after}
    if action == "reject":
        changes.update(rejected_by=str(user.id), rejected_at=datetime.now(timezone.utc).isoformat())
    if action == "approve":
        changes["approved_by"] = str(user.id)
    query = (
        request.app.state.supabase.table("notice_drafts")
        .update(changes)
        .eq("school_id", school)
        .eq("id", str(draft_id))
        .eq("status", before)
    )
    if user.role == "teacher":
        # Older drafts may still target the whole school; a class must be chosen first.
        query = query.eq("created_by", str(user.id)).not_.is_("class_id", "null")
    rows = (await query.execute()).data
    if not rows:
        if user.role == "teacher":
            raise HTTPException(409, "Edit the notice and choose a class first, or it was already sent.")
        raise HTTPException(409, "Notice unavailable or already transitioned")
    if action == "submit":
        await events.notice_submitted(request.app.state.supabase, school, rows[0])
    if action == "publish":
        notified = await events.notice_published(request.app.state.supabase, school, rows[0])
        return {"status": after, "notified": notified}
    return {"status": after}

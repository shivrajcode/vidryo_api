from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request

from app.core.auth import CurrentUser
from app.modules.notifications.service import visible

router = APIRouter()


@router.get("")
async def inbox(request: Request, user: CurrentUser, offset: int = Query(0, ge=0)):
    table = request.app.state.supabase.table("notifications")
    query = visible(table.select("id,type,title,body,created_at,read_at"), user)
    result = (
        await query.order("created_at", desc=True)
        .order("id")
        .range(offset, offset + 99)
        .execute()
    )
    return result.data or []


@router.post("/{notification_id}/read")
async def mark_read(notification_id: UUID, request: Request, user: CurrentUser):
    table = request.app.state.supabase.table("notifications")
    query = visible(
        table.update({"read_at": datetime.now(timezone.utc).isoformat()}), user
    )
    if not (await query.eq("id", str(notification_id)).execute()).data:
        raise HTTPException(404, "Notification not found")
    return {"ok": True}


@router.post("/read-all")
async def read_all(request: Request, user: CurrentUser):
    table = request.app.state.supabase.table("notifications")
    query = visible(
        table.update({"read_at": datetime.now(timezone.utc).isoformat()}), user
    )
    await query.is_("read_at", "null").execute()
    return {"ok": True}


@router.post("/generate")
async def generate(request: Request, user: CurrentUser):
    if user.role != "school_admin" or not user.school_id:
        raise HTTPException(403, "School admin required")
    result = await request.app.state.supabase.rpc(
        "generate_family_alerts", {"target_school": str(user.school_id)}
    ).execute()
    return {"created": result.data}

"""Take attendance, see reports and ask about it. Owner: Shivraj. Table: attendance_records."""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.core.auth import CurrentUser
from app.core.supabase import get_supabase
from app.modules.ai_layer.dependencies import Gateway

from . import assistant
from .schemas import AskIn, AskOut, ReportOut, RosterOut, SaveIn, TodayOut
from .service import AttendanceService

router = APIRouter()


def get_service() -> AttendanceService:
    return AttendanceService(get_supabase())


Service = Annotated[AttendanceService, Depends(get_service)]


@router.get("/today")
async def today(user: CurrentUser, service: Service) -> TodayOut:
    """The caller's classes and how far today's attendance is."""
    return await service.today(user)


@router.get("/roster")
async def roster(class_id: UUID, day: date, user: CurrentUser, service: Service) -> RosterOut:
    return await service.roster(user, class_id, day)


@router.put("", status_code=status.HTTP_204_NO_CONTENT)
async def save(body: SaveIn, user: CurrentUser, service: Service) -> None:
    await service.save(user, body)


@router.get("/report")
async def report(class_id: UUID, start: date, end: date, user: CurrentUser, service: Service) -> ReportOut:
    return await service.report(user, class_id, start, end)


@router.post("/ask")
async def ask(body: AskIn, user: CurrentUser, service: Service, gateway: Gateway) -> AskOut:
    return await assistant.answer(service, gateway, user, body)

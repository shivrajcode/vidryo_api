"""Report-card comments API. Owner: Shivraj.

GET   /api/report-cards/classes                         classes the caller can manage
GET   /api/report-cards/exams?class_id=                 exams for that class's year
GET   /api/report-cards?class_id=&exam_id=              students + comment status
POST  /api/report-cards/generate                        facts by code, AI drafts
PATCH /api/report-cards/{comment_id}                    teacher edits the text
POST  /api/report-cards/{comment_id}/approve            teacher approves (locks it)
POST  /api/report-cards/{comment_id}/reject             teacher rejects the draft
POST  /api/report-cards/{comment_id}/regenerate         new AI draft
POST  /api/report-cards/print                           approved comments only
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from app.core.auth import CurrentUser
from app.modules.ai_layer.dependencies import Gateway
from app.modules.report_cards import tools as _tools  # noqa: F401  (registers the gateway tool)
from app.modules.report_cards.repository import SupabaseReportCardRepository
from app.modules.report_cards.schemas import (
    ApproveIn,
    ClassOut,
    CommentOut,
    ExamOut,
    GenerateIn,
    GenerateOut,
    PrintIn,
    PrintOut,
    RegenerateIn,
    TextIn,
)
from app.modules.report_cards.service import ReportCardService

router = APIRouter()


def get_service(request: Request, gateway: Gateway) -> ReportCardService:
    return ReportCardService(SupabaseReportCardRepository(request.app.state.supabase), gateway)


Service = Annotated[ReportCardService, Depends(get_service)]


@router.get("/classes", response_model=list[ClassOut])
async def classes(user: CurrentUser, svc: Service):
    return await svc.list_classes(user)


@router.get("/exams", response_model=list[ExamOut])
async def exams(class_id: UUID, user: CurrentUser, svc: Service):
    return await svc.list_exams(user, class_id)


@router.get("", response_model=list[CommentOut])
async def comments(class_id: UUID, exam_id: UUID, user: CurrentUser, svc: Service):
    return await svc.list_comments(user, class_id, exam_id)


@router.post("/generate", response_model=GenerateOut)
async def generate(body: GenerateIn, user: CurrentUser, svc: Service):
    return await svc.generate(user, body.class_id, body.exam_id, body.student_ids, body.language)


@router.post("/print", response_model=PrintOut)
async def print_class(body: PrintIn, user: CurrentUser, svc: Service):
    return await svc.print_class(user, body.class_id, body.exam_id)


@router.patch("/{comment_id}", response_model=CommentOut)
async def update_text(comment_id: UUID, body: TextIn, user: CurrentUser, svc: Service):
    return await svc.update_text(user, comment_id, body.final_text)


@router.post("/{comment_id}/approve", response_model=CommentOut)
async def approve(comment_id: UUID, body: ApproveIn, user: CurrentUser, svc: Service):
    return await svc.approve(user, comment_id, body.final_text)


@router.post("/{comment_id}/reject", response_model=CommentOut)
async def reject(comment_id: UUID, user: CurrentUser, svc: Service):
    return await svc.reject(user, comment_id)


@router.post("/{comment_id}/regenerate", response_model=CommentOut)
async def regenerate(comment_id: UUID, body: RegenerateIn, user: CurrentUser, svc: Service):
    return await svc.regenerate(user, comment_id, body.language)

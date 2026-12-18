"""FastAPI wiring: one gateway (and one repository) per process, created in the app lifespan."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from supabase import AsyncClient

from app.core.config import Settings
from app.modules.ai_layer.gateway import AIGateway
from app.modules.ai_layer.llm_client import LLMClient, build_llm_client
from app.modules.ai_layer.registry import registry
from app.modules.ai_layer.repository import SupabaseAIRepository


def build_gateway(
    settings: Settings, supabase: AsyncClient
) -> tuple[AIGateway, SupabaseAIRepository, LLMClient]:
    llm = build_llm_client(settings)
    repo = SupabaseAIRepository(
        supabase,
        cache_ttl=settings.ai_cache_ttl_seconds,
        limits_ttl=settings.ai_limits_cache_ttl_seconds,
    )
    return AIGateway(repo, llm, registry, settings), repo, llm


def get_gateway(request: Request) -> AIGateway:
    return request.app.state.ai_gateway


def get_ai_repo(request: Request) -> SupabaseAIRepository:
    return request.app.state.ai_repo


Gateway = Annotated[AIGateway, Depends(get_gateway)]
AIRepo = Annotated[SupabaseAIRepository, Depends(get_ai_repo)]

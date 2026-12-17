"""Vidyro authentication using Supabase Authentication."""

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, EmailStr, Field

from supabase import create_async_client

from app.core.config import get_settings
from app.core.supabase import get_supabase

router = APIRouter()
logger = logging.getLogger(__name__)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


# class RefreshRequest(BaseModel):
#     refresh_token: str
class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1)

class LoginResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user_id: str
    role: str
    full_name: str


class RefreshResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


@router.post("/login", response_model=LoginResponse)
async def login(request: LoginRequest):
    """Authenticate a user and return their Vidyro profile and tokens."""

    settings = get_settings()

    try:
        auth_client = await create_async_client(
            settings.supabase_url,
            settings.supabase_publishable_key,
        )
    except Exception:
        logger.exception("Could not initialize Supabase authentication client")
        raise HTTPException(
            status_code=503,
            detail="Authentication service is temporarily unavailable",
        )

    try:
        auth_result = await auth_client.auth.sign_in_with_password(
            {
                "email": str(request.email),
                "password": request.password,
            }
        )
    except Exception:
        logger.exception("Supabase authentication failed")
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password",
        )

    session = auth_result.session

    if session is None:
        raise HTTPException(
            status_code=401,
            detail="Supabase did not return a login session",
        )

    try:
        sb = get_supabase()

        profile_result = await (
            sb.table("profiles")
            .select("id, role, full_name")
            .eq("id", str(session.user.id))
            .limit(1)
            .execute()
        )

        profiles = profile_result.data if profile_result else []

        if not profiles:
            raise HTTPException(
                status_code=403,
                detail="No Vidyro profile for this account",
            )

        profile = profiles[0]

    except HTTPException:
        raise

    except Exception:
        logger.exception("Supabase profile lookup failed")
        raise HTTPException(
            status_code=503,
            detail="Login succeeded, but the Vidyro profile could not be retrieved",
        )

    return LoginResponse(
        access_token=session.access_token,
        refresh_token=session.refresh_token,
        expires_in=session.expires_in,
        user_id=profile["id"],
        role=profile["role"],
        full_name=profile["full_name"],
    )


@router.post("/refresh", response_model=RefreshResponse)
async def refresh_access_token(request: RefreshRequest):
    """Refresh an expired or expiring Supabase access token."""

    settings = get_settings()

    try:
        auth_client = await create_async_client(
            settings.supabase_url,
            settings.supabase_publishable_key,
        )

        auth_result = await auth_client.auth.refresh_session(
            request.refresh_token
        )

    except Exception:
        logger.exception("Supabase token refresh failed")
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired refresh token",
        )

    session = auth_result.session

    if session is None:
        raise HTTPException(
            status_code=401,
            detail="Supabase did not return a refreshed session",
        )

    try:
        sb = get_supabase()

        profile_result = await (
            sb.table("profiles")
            .select("id")
            .eq("id", str(session.user.id))
            .limit(1)
            .execute()
        )

        profiles = profile_result.data if profile_result else []

        if not profiles:
            raise HTTPException(
                status_code=403,
                detail="No Vidyro profile for this account",
            )

    except HTTPException:
        raise

    except Exception:
        logger.exception("Profile verification during token refresh failed")
        raise HTTPException(
            status_code=503,
            detail="Unable to verify the Vidyro profile",
        )

    return RefreshResponse(
        access_token=session.access_token,
        refresh_token=session.refresh_token,
        expires_in=session.expires_in,
    )

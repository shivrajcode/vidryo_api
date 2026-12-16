
"""Vidyro user login using Supabase Authentication."""

import logging

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, EmailStr
from supabase import create_async_client

from app.core.config import get_settings
from app.core.supabase import get_supabase

router = APIRouter()
logger = logging.getLogger(__name__)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class LoginResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user_id: str
    role: str
    full_name: str


# @router.post("/login", response_model=LoginResponse)
# async def login(request: LoginRequest):
#     """Authenticate a user and return their Vidyro profile and tokens."""

#     settings = get_settings()

#     try:
#         auth_client = await create_async_client(
#             settings.supabase_url,
#             settings.supabase_publishable_key,
#         )

#         auth_result = await auth_client.auth.sign_in_with_password(
#             {
#                 "email": str(request.email),
#                 "password": request.password,
#             }
#         )

#         session = auth_result.session

#         if session is None:
#             raise HTTPException(
#                 status_code=status.HTTP_401_UNAUTHORIZED,
#                 detail="Invalid email or password",
#             )

#         sb = get_supabase()

#         profile_result = await (
#             sb.table("profiles")
#             .select("id, role, full_name")
#             .eq("id", str(session.user.id))
#             .maybe_single()
#             .execute()
#         )

#         profile = profile_result.data

#         if not profile:
#             raise HTTPException(
#                 status_code=status.HTTP_403_FORBIDDEN,
#                 detail="This account has no Vidyro profile",
#             )

#         return LoginResponse(
#             access_token=session.access_token,
#             refresh_token=session.refresh_token,
#             expires_in=session.expires_in,
#             user_id=profile["id"],
#             role=profile["role"],
#             full_name=profile["full_name"],
#         )

#     except HTTPException:
#         raise
#     except Exception:
#         logger.exception("Vidyro login failed")
#         raise HTTPException(
#             status_code=status.HTTP_401_UNAUTHORIZED,
#             detail="Login failed. Check your email and password.",
#         )

@router.post("/login", response_model=LoginResponse)
async def login(request: LoginRequest):
    """Authenticate a user and return their Vidyro profile and tokens."""

    settings = get_settings()

    # Step 1: Create the Supabase authentication client.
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

    # Step 2: Verify the user's email and password.
    try:
        auth_result = await auth_client.auth.sign_in_with_password(
            {
                "email": str(request.email),
                "password": request.password,
            }
        )
    except Exception:
        logger.exception("Supabase rejected or could not process the login")
        raise HTTPException(
            status_code=401,
            detail="Supabase authentication failed. Check the server log.",
        )

    session = auth_result.session

    if session is None:
        raise HTTPException(
            status_code=401,
            detail="Supabase did not return a login session",
        )

    # Step 3: Retrieve the Vidyro profile.
    try:
        sb = get_supabase()

        profile_result = await (
            sb.table("profiles")
            .select("id, role, full_name")
            .eq("id", str(session.user.id))
            .maybe_single()
            .execute()
        )

        profile = profile_result.data

    except Exception:
        logger.exception("Supabase login succeeded, but profile lookup failed")
        raise HTTPException(
            status_code=503,
            detail="Login succeeded, but the Vidyro profile could not be retrieved",
        )

    if not profile:
        raise HTTPException(
            status_code=403,
            detail="This account has no Vidyro profile",
        )

    return LoginResponse(
        access_token=session.access_token,
        refresh_token=session.refresh_token,
        expires_in=session.expires_in,
        user_id=profile["id"],
        role=profile["role"],
        full_name=profile["full_name"],
    )


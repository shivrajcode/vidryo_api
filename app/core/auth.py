"""Who is calling? Verifies the Supabase login token and loads the profile.

Usage in a router:

    from app.core.auth import CurrentUser, require_roles

    @router.get("/something")
    async def something(user: CurrentUser): ...

    @router.get("/admin-only", dependencies=[Depends(require_roles("school_admin"))])
    async def admin_only(): ...

school_id and role ALWAYS come from the profile row, never from the request body.
"""

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.supabase import get_supabase

bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class User:
    id: UUID
    school_id: UUID | None  # None only for super_admin
    role: str
    full_name: str
    preferred_language: str


async def get_current_user(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token")

    sb = get_supabase()
    token_received = creds.credentials

    print("TOKEN DIAGNOSTIC:", {
        "length": len(token_received),
        "dot_count": token_received.count("."),
        "starts_with_bearer": token_received.lower().startswith("bearer "),
        "contains_spaces": " " in token_received,
        "starts_with_jwt_header": token_received.startswith("eyJ"),
    })
    try:
        result = await sb.auth.get_claims(creds.credentials)
    except Exception as exc:
        print(
            "SUPABASE TOKEN VALIDATION ERROR:",
            type(exc).__name__,
            str(exc),
        )
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Invalid or expired token",
        )
    sub = (result or {}).get("claims", {}).get("sub")
    if not sub:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token")

    res = (
        await sb.table("profiles")
        .select("id, school_id, role, full_name, preferred_language")
        .eq("id", sub)
        .maybe_single()
        .execute()
    )
    row = res.data if res else None
    if not row:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "No Vidyro profile for this account")

    return User(
        id=UUID(row["id"]),
        school_id=UUID(row["school_id"]) if row["school_id"] else None,
        role=row["role"],
        full_name=row["full_name"],
        preferred_language=row["preferred_language"],
    )


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: str):
    """Dependency: allow only the given roles (super_admin always allowed)."""

    async def checker(user: CurrentUser) -> User:
        if user.role != "super_admin" and user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role cannot use this")
        return user

    return checker

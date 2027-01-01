from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.core.auth import User, require_roles
from app.core.supabase import get_supabase

from .schemas import AccessIn, AddUserIn, OptionsOut, SchoolOption, UserOut
from .service import UserService

router = APIRouter()

# super_admin appoints school admins; each school admin looks after everyone else.
Admin = Annotated[User, Depends(require_roles("school_admin", "super_admin"))]
SchoolAdmin = Annotated[User, Depends(require_roles("school_admin"))]
SuperAdmin = Annotated[User, Depends(require_roles("super_admin"))]


def get_service() -> UserService:
    return UserService(get_supabase())


Service = Annotated[UserService, Depends(get_service)]


@router.get("")
async def list_users(user: Admin, service: Service, school_id: UUID | None = None) -> list[UserOut]:
    return await service.list_users(user, school_id)


@router.get("/options")
async def options(user: SchoolAdmin, service: Service) -> OptionsOut:
    """Staff and student records a login can be linked to."""
    return await service.options(user)


@router.get("/schools")
async def schools(_: SuperAdmin, service: Service) -> list[SchoolOption]:
    return await service.schools()


@router.post("", status_code=status.HTTP_204_NO_CONTENT)
async def add_user(body: AddUserIn, user: Admin, service: Service) -> None:
    await service.add(user, body)


@router.patch("/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
async def update_user(profile_id: UUID, body: AccessIn, user: SchoolAdmin, service: Service) -> None:
    await service.update(user, profile_id, body)

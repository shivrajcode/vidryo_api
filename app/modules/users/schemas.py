from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

# super_admin is never granted from the app.
GrantableRole = Literal["school_admin", "teacher", "staff", "accountant", "parent", "student"]


class AccessIn(BaseModel):
    """What a person may open, and which school record they are."""

    role: GrantableRole
    staff_id: UUID | None = None  # teacher, staff, accountant, school_admin (optional)
    student_ids: list[UUID] = Field(default_factory=list, max_length=20)  # parent: children, student: themselves

    @model_validator(mode="after")
    def links_match_role(self) -> "AccessIn":
        self.student_ids = list(dict.fromkeys(self.student_ids))
        if self.role == "student" and len(self.student_ids) != 1:
            raise ValueError("Choose the student this login belongs to")
        if self.role == "parent" and not self.student_ids:
            raise ValueError("Choose at least one child for a parent")
        if self.role not in ("parent", "student") and self.student_ids:
            raise ValueError("Only parents and students are linked to student records")
        if self.role in ("parent", "student") and self.staff_id:
            raise ValueError("Parents and students are not linked to staff records")
        return self


class AddUserIn(AccessIn):
    email: str = Field(min_length=3, max_length=254)
    school_id: UUID | None = None  # read for super_admin only; school admins always use their own school


class UserOut(BaseModel):
    id: UUID
    full_name: str
    role: str
    school_id: UUID | None
    school_name: str | None
    staff_id: UUID | None
    student_ids: list[UUID]
    linked_to: list[str]


class StaffOption(BaseModel):
    id: UUID
    full_name: str
    designation: str
    profile_id: UUID | None


class StudentOption(BaseModel):
    id: UUID
    full_name: str
    student_code: str
    class_label: str
    profile_id: UUID | None


class OptionsOut(BaseModel):
    staff: list[StaffOption]
    students: list[StudentOption]


class SchoolOption(BaseModel):
    id: UUID
    name: str

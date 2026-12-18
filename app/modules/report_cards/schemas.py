"""Report-card comment types and API models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

Language = Literal["en", "ne"]
CommentStatus = Literal["draft", "approved", "rejected", "sent", "printed"]


@dataclass(frozen=True)
class ClassInfo:
    id: UUID
    school_id: UUID
    name: str
    section: str
    academic_year: str

    @property
    def label(self) -> str:
        return f"{self.name} {self.section}"


@dataclass(frozen=True)
class ExamInfo:
    id: UUID
    school_id: UUID
    name: str
    academic_year: str
    start_date: date | None
    end_date: date | None


@dataclass(frozen=True)
class StudentInfo:
    id: UUID
    full_name: str
    student_code: str
    roll_no: int | None


# ---------------------------------------------------------------- API

class ClassOut(BaseModel):
    id: UUID
    label: str
    academic_year: str


class ExamOut(BaseModel):
    id: UUID
    name: str
    academic_year: str
    start_date: date | None
    end_date: date | None


class CommentOut(BaseModel):
    student_id: UUID
    student_name: str
    student_code: str
    roll_no: int | None
    comment_id: UUID | None = None
    status: CommentStatus | None = None
    facts: dict | None = None
    ai_draft: str | None = None
    final_text: str | None = None
    approved_at: str | None = None
    printed_at: str | None = None


class GenerateIn(BaseModel):
    class_id: UUID
    exam_id: UUID
    student_ids: list[UUID] | None = Field(default=None, max_length=200)
    language: Language = "en"


class GenerateItem(BaseModel):
    student_id: UUID
    student_name: str
    outcome: Literal["generated", "skipped", "failed"]
    reason: str | None = None


class GenerateOut(BaseModel):
    generated: int
    skipped: int
    failed: int
    items: list[GenerateItem]


class TextIn(BaseModel):
    final_text: str = Field(min_length=10, max_length=1000)

    @field_validator("final_text")
    @classmethod
    def strip(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 10:
            raise ValueError("Comment is too short")
        return v


class ApproveIn(BaseModel):
    final_text: str | None = Field(default=None, min_length=10, max_length=1000)


class RegenerateIn(BaseModel):
    language: Language = "en"


class PrintIn(BaseModel):
    class_id: UUID
    exam_id: UUID


class PrintItem(BaseModel):
    student_name: str
    student_code: str
    roll_no: int | None
    comment: str
    facts: dict


class PrintOut(BaseModel):
    school_name: str
    class_label: str
    exam_name: str
    academic_year: str
    items: list[PrintItem]
    not_approved: int  # students left out because their comment is not approved yet

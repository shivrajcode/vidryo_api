"""Request models for the family assistant and notice editor."""

from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, field_validator


Topic = Literal["attendance", "fees", "homework", "exams", "results", "notices", "notifications"]


class AskIn(BaseModel):
    student_id: UUID
    question: str = Field(min_length=1, max_length=2000)
    previous_question: str = Field(default="", max_length=2000)
    previous_topic: Topic | None = None
    language: Literal["auto", "en", "ne", "roman"] = "auto"

    @field_validator("question")
    @classmethod
    def nonempty(cls, value):
        if not value.strip():
            raise ValueError("Enter a question.")
        return value.strip()


class Draft(BaseModel):
    language: Literal["auto", "en", "ne", "roman"] = "auto"

    @field_validator("title", "body", mode="before")
    @classmethod
    def trim_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=3000)
    class_id: UUID | None = None
    expires_at: AwareDatetime | None = None
    audience: Literal["all", "parents", "students"] = "all"

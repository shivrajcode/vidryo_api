from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

Status = Literal["present", "absent", "late", "excused"]


class ClassToday(BaseModel):
    id: UUID
    label: str
    academic_year: str
    students: int
    marked: int
    present: int  # present + late
    absent: int


class TodayOut(BaseModel):
    date: date
    is_holiday: bool  # Saturday
    classes: list[ClassToday]


class RosterRow(BaseModel):
    student_id: UUID
    full_name: str
    student_code: str
    roll_no: int | None
    status: Status | None


class RosterOut(BaseModel):
    date: date
    is_holiday: bool
    last_marked_at: datetime | None
    rows: list[RosterRow]


class Entry(BaseModel):
    student_id: UUID
    status: Status


class SaveIn(BaseModel):
    class_id: UUID
    date: date
    entries: list[Entry] = Field(min_length=1, max_length=300)

    @field_validator("entries")
    @classmethod
    def one_per_student(cls, entries: list[Entry]) -> list[Entry]:
        if len({e.student_id for e in entries}) != len(entries):
            raise ValueError("A student is listed twice")
        return entries


class ReportRow(BaseModel):
    student_id: UUID
    full_name: str
    roll_no: int | None
    present: int
    late: int
    absent: int
    excused: int
    percent: float | None


class ReportOut(BaseModel):
    start: date
    end: date
    days_marked: int
    percent: float | None
    rows: list[ReportRow]


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    class_id: UUID | None = None

    @field_validator("question")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Enter a question.")
        return value.strip()


class AskOut(BaseModel):
    answer: str
    columns: list[str] = []
    rows: list[list[str | int | float | None]] = []
    route: str  # no_ai = understood by code, ai = AI worked out what was asked
    language: str

"""Pydantic models for Super Admin school selection."""

from uuid import UUID

from pydantic import BaseModel


class SchoolOption(BaseModel):
    id: UUID
    name: str
    code: str


class SchoolSelectionRequest(BaseModel):
    school_id: UUID


class SchoolSelectionResponse(BaseModel):
    selected_school_id: UUID
    selected_school_name: str
    message: str

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.jobs import Job
from app.schemas.preferences import CareerPreference


class Intent(StrEnum):
    SEARCH_JOBS = "search_jobs"
    RECOMMEND_JOBS = "recommend_jobs"
    SAVE_JOB = "save_job"
    COMPARE_JOBS = "compare_jobs"
    UPDATE_PREFERENCES = "update_preferences"
    EXPLAIN_MATCH = "explain_match"
    GENERAL = "general"


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = None


class ToolCallRecord(BaseModel):
    name: str
    success: bool
    arguments: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class ChatResponse(BaseModel):
    session_id: str
    message: str
    intent: Intent
    tools: list[ToolCallRecord] = Field(default_factory=list)
    jobs: list[Job] = Field(default_factory=list)
    preferences: CareerPreference
    grounded: bool
    warnings: list[str] = Field(default_factory=list)
    request_id: str | None = None


class SessionResponse(BaseModel):
    session_id: str

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from app.schemas.preferences import CareerPreference


class Job(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    title: str
    company: str
    location: str
    remote: bool = False
    employment_type: str = "full-time"
    description: str = ""
    skills: list[str] = Field(default_factory=list)
    salary_min: int | None = None
    salary_max: int | None = None
    apply_url: HttpUrl | None = None
    posted_at: datetime | None = None
    score: float | None = Field(default=None, ge=0, le=1)
    match_reasons: list[str] = Field(default_factory=list)


class SearchJobsRequest(BaseModel):
    query: str = Field(default="", max_length=300)
    locations: list[str] = Field(default_factory=list, max_length=20)
    skills: list[str] = Field(default_factory=list, max_length=50)
    remote_only: bool = False
    limit: int = Field(default=10, ge=1, le=50)


class RecommendationRequest(BaseModel):
    preferences: CareerPreference
    limit: int = Field(default=10, ge=1, le=50)


class JobListResponse(BaseModel):
    jobs: list[Job]
    source: Literal["career_match_engine", "sample_catalog"]
    degraded: bool = False
    warnings: list[str] = Field(default_factory=list)


class MatchExplanation(BaseModel):
    job_id: str
    score: float = Field(ge=0, le=1)
    matching_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    grounded_in_job_data: bool = True


class CompareJobsRequest(BaseModel):
    job_ids: list[str] = Field(min_length=2, max_length=5)


class JobComparison(BaseModel):
    jobs: list[Job]
    dimensions: dict[str, dict[str, str | float | int | bool | None]]
    recommendation: str

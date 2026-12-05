from app.schemas.chat import ChatRequest, ChatResponse, Intent, SessionResponse
from app.schemas.jobs import Job, JobListResponse, SearchJobsRequest
from app.schemas.preferences import CareerPreference, PreferencePatch, PreferenceResponse

__all__ = [
    "CareerPreference",
    "ChatRequest",
    "ChatResponse",
    "Intent",
    "Job",
    "JobListResponse",
    "PreferencePatch",
    "PreferenceResponse",
    "SearchJobsRequest",
    "SessionResponse",
]

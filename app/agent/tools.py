from dataclasses import dataclass, field
from typing import Any

from app.integrations.career_match import CareerMatchGateway
from app.schemas.jobs import Job, JobComparison, MatchExplanation, SearchJobsRequest
from app.schemas.preferences import CareerPreference, PreferencePatch, RemotePreference
from app.services.memory import MemoryService


@dataclass(slots=True)
class ToolExecution:
    name: str
    arguments: dict[str, Any]
    success: bool = True
    jobs: list[Job] = field(default_factory=list)
    data: Any = None
    source: str | None = None
    warnings: list[str] = field(default_factory=list)
    error: str | None = None


class AgentTools:
    """Explicit, testable tool boundary used by the graph."""

    def __init__(self, memory: MemoryService, jobs: CareerMatchGateway) -> None:
        self.memory = memory
        self.jobs = jobs

    async def search_jobs(
        self, query: str, preferences: CareerPreference, limit: int = 10
    ) -> ToolExecution:
        request = SearchJobsRequest(
            query=query,
            locations=preferences.preferred_locations,
            skills=preferences.skills,
            remote_only=preferences.remote_preference == RemotePreference.REMOTE,
            limit=limit,
        )
        result = await self.jobs.search(request)
        return ToolExecution(
            name="search_jobs",
            arguments=request.model_dump(),
            jobs=result.jobs,
            source=result.source,
            warnings=result.warnings,
        )

    async def recommend_jobs(self, preferences: CareerPreference, limit: int = 10) -> ToolExecution:
        result = await self.jobs.recommend(preferences, limit)
        return ToolExecution(
            name="recommend_jobs",
            arguments={"limit": limit},
            jobs=result.jobs,
            source=result.source,
            warnings=result.warnings,
        )

    async def save_job(self, session_id: str, job_id: str) -> ToolExecution:
        if not job_id:
            return ToolExecution(
                name="save_job",
                arguments={"job_id": job_id},
                success=False,
                error="A job ID is required. Use an ID from search results.",
            )
        job = await self.jobs.get_job(job_id)
        if job is None:
            return ToolExecution(
                name="save_job",
                arguments={"job_id": job_id},
                success=False,
                error="Job not found in the configured provider.",
            )
        created = await self.memory.save_job(session_id, job)
        return ToolExecution(
            name="save_job",
            arguments={"job_id": job_id},
            jobs=[job],
            data={"saved": created, "already_saved": not created},
        )

    async def compare_jobs(
        self, job_ids: list[str], preferences: CareerPreference
    ) -> ToolExecution:
        if len(job_ids) < 2:
            return ToolExecution(
                name="compare_jobs",
                arguments={"job_ids": job_ids},
                success=False,
                error="Provide at least two job IDs from search results.",
            )
        jobs = [job for job_id in job_ids if (job := await self.jobs.get_job(job_id))]
        if len(jobs) < 2:
            return ToolExecution(
                name="compare_jobs",
                arguments={"job_ids": job_ids},
                success=False,
                error="At least two of the supplied jobs could not be resolved.",
            )
        explanations = [await self.jobs.explain(job.id, preferences) for job in jobs]
        best = max(explanations, key=lambda item: item.score)
        comparison = JobComparison(
            jobs=jobs,
            dimensions={
                job.id: {
                    "title": job.title,
                    "company": job.company,
                    "location": job.location,
                    "remote": job.remote,
                    "salary_min": job.salary_min,
                    "match_score": explanation.score,
                }
                for job, explanation in zip(jobs, explanations, strict=True)
            },
            recommendation=(
                f"{best.job_id} has the highest computed preference match. "
                "Review the source listing before applying."
            ),
        )
        return ToolExecution(
            name="compare_jobs",
            arguments={"job_ids": job_ids},
            jobs=jobs,
            data=comparison,
        )

    async def update_preferences(self, session_id: str, patch: PreferencePatch) -> ToolExecution:
        preferences = await self.memory.update_preferences(session_id, patch)
        return ToolExecution(
            name="update_preferences",
            arguments=patch.model_dump(mode="json", exclude_none=True),
            data=preferences,
        )

    async def explain_match(self, job_id: str, preferences: CareerPreference) -> ToolExecution:
        if not job_id:
            return ToolExecution(
                name="explain_match",
                arguments={"job_id": job_id},
                success=False,
                error="A job ID is required. Use an ID from search results.",
            )
        try:
            explanation: MatchExplanation = await self.jobs.explain(job_id, preferences)
        except LookupError:
            return ToolExecution(
                name="explain_match",
                arguments={"job_id": job_id},
                success=False,
                error="Job not found in the configured provider.",
            )
        job = await self.jobs.get_job(job_id)
        return ToolExecution(
            name="explain_match",
            arguments={"job_id": job_id},
            jobs=[job] if job else [],
            data=explanation,
        )

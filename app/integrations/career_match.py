import asyncio
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

import httpx

from app.integrations.sample_jobs import SAMPLE_JOBS
from app.schemas.jobs import Job, MatchExplanation, SearchJobsRequest
from app.schemas.preferences import CareerPreference, RemotePreference


class MatchEngineUnavailableError(RuntimeError):
    pass


@dataclass(slots=True)
class ProviderResult:
    jobs: list[Job]
    source: Literal["career_match_engine", "sample_catalog"]
    degraded: bool = False
    warnings: list[str] = field(default_factory=list)


class JobProvider(Protocol):
    async def search(self, request: SearchJobsRequest) -> ProviderResult: ...

    async def recommend(self, preferences: CareerPreference, limit: int = 10) -> ProviderResult: ...

    async def get_job(self, job_id: str) -> Job | None: ...

    async def explain(self, job_id: str, preferences: CareerPreference) -> MatchExplanation: ...

    async def health(self) -> bool: ...

    async def close(self) -> None: ...


class RestCareerMatchClient:
    """Adapter for the separate career-match-engine HTTP contract."""

    def __init__(
        self,
        base_url: str,
        timeout_seconds: float = 3.0,
        max_retries: int = 2,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=timeout_seconds,
            transport=transport,
        )
        self.max_retries = max_retries

    async def search(self, request: SearchJobsRequest) -> ProviderResult:
        response = await self._request("POST", "/v1/jobs/search", json=request.model_dump())
        return ProviderResult(jobs=self._parse_jobs(response.json()), source="career_match_engine")

    async def recommend(self, preferences: CareerPreference, limit: int = 10) -> ProviderResult:
        response = await self._request(
            "POST",
            "/v1/recommendations",
            json={"preferences": preferences.model_dump(mode="json"), "limit": limit},
        )
        return ProviderResult(jobs=self._parse_jobs(response.json()), source="career_match_engine")

    async def get_job(self, job_id: str) -> Job | None:
        try:
            response = await self._request("GET", f"/v1/jobs/{job_id}")
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return None
            raise
        payload = response.json()
        return Job.model_validate(payload.get("job", payload))

    async def explain(self, job_id: str, preferences: CareerPreference) -> MatchExplanation:
        response = await self._request(
            "POST",
            f"/v1/jobs/{job_id}/explain",
            json={"preferences": preferences.model_dump(mode="json")},
        )
        return MatchExplanation.model_validate(response.json())

    async def health(self) -> bool:
        try:
            response = await self.client.get("/health")
            return response.status_code < 500
        except httpx.HTTPError:
            return False

    async def close(self) -> None:
        await self.client.aclose()

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = await self.client.request(method, path, **kwargs)
                response.raise_for_status()
                return response
            except (httpx.TimeoutException, httpx.NetworkError, httpx.HTTPStatusError) as exc:
                last_error = exc
                retryable = (
                    not isinstance(exc, httpx.HTTPStatusError) or exc.response.status_code >= 500
                )
                if not retryable or attempt >= self.max_retries:
                    raise
                await asyncio.sleep(0.1 * (2**attempt))
        raise MatchEngineUnavailableError(str(last_error))

    @staticmethod
    def _parse_jobs(payload: object) -> list[Job]:
        items = payload.get("jobs", []) if isinstance(payload, dict) else payload
        if not isinstance(items, list):
            raise ValueError("career-match-engine returned an invalid jobs payload")
        return [Job.model_validate(item) for item in items]


class SampleCatalogClient:
    """Deterministic local provider. Its data is labelled sample data in every response."""

    async def search(self, request: SearchJobsRequest) -> ProviderResult:
        terms = {term.casefold() for term in request.query.split() if len(term) > 1}
        skills = {skill.casefold() for skill in request.skills}
        locations = [location.casefold() for location in request.locations]

        def matches(job: Job) -> bool:
            searchable = " ".join(
                [job.title, job.company, job.location, job.description, *job.skills]
            ).casefold()
            query_match = not terms or any(term in searchable for term in terms)
            skill_match = not skills or bool(skills & {item.casefold() for item in job.skills})
            location_match = not locations or any(
                item in job.location.casefold() for item in locations
            )
            remote_match = not request.remote_only or job.remote
            return query_match and skill_match and location_match and remote_match

        jobs = [job.model_copy(deep=True) for job in SAMPLE_JOBS if matches(job)]
        return ProviderResult(jobs=jobs[: request.limit], source="sample_catalog")

    async def recommend(self, preferences: CareerPreference, limit: int = 10) -> ProviderResult:
        scored = [(self._score(job, preferences), job) for job in SAMPLE_JOBS]
        scored.sort(key=lambda item: item[0][0], reverse=True)
        jobs: list[Job] = []
        for (score, reasons), job in scored[:limit]:
            copy = job.model_copy(deep=True)
            copy.score = score
            copy.match_reasons = reasons
            jobs.append(copy)
        return ProviderResult(jobs=jobs, source="sample_catalog")

    async def get_job(self, job_id: str) -> Job | None:
        return next(
            (job.model_copy(deep=True) for job in SAMPLE_JOBS if job.id == job_id),
            None,
        )

    async def explain(self, job_id: str, preferences: CareerPreference) -> MatchExplanation:
        job = await self.get_job(job_id)
        if job is None:
            raise LookupError(job_id)
        score, reasons = self._score(job, preferences)
        wanted = {skill.casefold(): skill for skill in preferences.skills}
        offered = {skill.casefold(): skill for skill in job.skills}
        return MatchExplanation(
            job_id=job.id,
            score=score,
            matching_skills=[wanted[key] for key in wanted.keys() & offered.keys()],
            missing_skills=[wanted[key] for key in wanted.keys() - offered.keys()],
            reasons=reasons,
        )

    async def health(self) -> bool:
        return True

    async def close(self) -> None:
        return None

    @staticmethod
    def _score(job: Job, preferences: CareerPreference) -> tuple[float, list[str]]:
        score = 0.2
        reasons: list[str] = []
        role_text = " ".join(preferences.target_roles).casefold()
        if role_text and any(term in job.title.casefold() for term in role_text.split()):
            score += 0.3
            reasons.append("title overlaps a target role")
        wanted_skills = {item.casefold() for item in preferences.skills}
        job_skills = {item.casefold() for item in job.skills}
        if wanted_skills:
            overlap = wanted_skills & job_skills
            score += 0.3 * len(overlap) / len(wanted_skills)
            if overlap:
                reasons.append(f"matching skills: {', '.join(sorted(overlap))}")
        if preferences.preferred_locations and any(
            location.casefold() in job.location.casefold()
            for location in preferences.preferred_locations
        ):
            score += 0.1
            reasons.append("preferred location")
        if preferences.remote_preference == RemotePreference.REMOTE and job.remote:
            score += 0.1
            reasons.append("remote role")
        return round(min(score, 1.0), 3), reasons or ["available in the sample catalog"]


class CareerMatchGateway:
    """Uses the remote engine when configured and can degrade explicitly to local sample data."""

    def __init__(
        self,
        remote: RestCareerMatchClient | None,
        allow_fallback: bool = True,
        fallback: SampleCatalogClient | None = None,
    ) -> None:
        self.remote = remote
        self.allow_fallback = allow_fallback
        self.fallback = fallback or SampleCatalogClient()

    async def search(self, request: SearchJobsRequest) -> ProviderResult:
        return await self._call("search", request)

    async def recommend(self, preferences: CareerPreference, limit: int = 10) -> ProviderResult:
        return await self._call("recommend", preferences, limit)

    async def get_job(self, job_id: str) -> Job | None:
        if self.remote is None:
            return await self.fallback.get_job(job_id)
        try:
            job = await self.remote.get_job(job_id)
            if job is not None:
                return job
        except Exception as exc:
            if not self.allow_fallback:
                raise MatchEngineUnavailableError(str(exc)) from exc
        return await self.fallback.get_job(job_id) if self.allow_fallback else None

    async def explain(self, job_id: str, preferences: CareerPreference) -> MatchExplanation:
        if self.remote is not None:
            try:
                return await self.remote.explain(job_id, preferences)
            except Exception as exc:
                if not self.allow_fallback:
                    raise MatchEngineUnavailableError(str(exc)) from exc
        return await self.fallback.explain(job_id, preferences)

    async def health(self) -> bool | None:
        if self.remote is None:
            return None
        return await self.remote.health()

    async def close(self) -> None:
        if self.remote is not None:
            await self.remote.close()

    async def _call(self, method: str, *args: Any) -> ProviderResult:
        if self.remote is None:
            return await getattr(self.fallback, method)(*args)
        try:
            return await getattr(self.remote, method)(*args)
        except Exception as exc:
            if not self.allow_fallback:
                raise MatchEngineUnavailableError(str(exc)) from exc
            result: ProviderResult = await getattr(self.fallback, method)(*args)
            result.degraded = True
            result.warnings.append(
                "career-match-engine was unavailable; returned labelled sample catalog data"
            )
            return result

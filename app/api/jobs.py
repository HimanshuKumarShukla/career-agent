from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.dependencies import get_container
from app.container import Container
from app.schemas.jobs import JobListResponse, RecommendationRequest, SearchJobsRequest

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.post("/search", response_model=JobListResponse)
async def search_jobs(
    request: SearchJobsRequest,
    container: Annotated[Container, Depends(get_container)],
) -> JobListResponse:
    result = await container.jobs.search(request)
    return JobListResponse(
        jobs=result.jobs,
        source=result.source,
        degraded=result.degraded,
        warnings=result.warnings,
    )


@router.post("/recommend", response_model=JobListResponse)
async def recommend_jobs(
    request: RecommendationRequest,
    container: Annotated[Container, Depends(get_container)],
) -> JobListResponse:
    result = await container.jobs.recommend(request.preferences, request.limit)
    return JobListResponse(
        jobs=result.jobs,
        source=result.source,
        degraded=result.degraded,
        warnings=result.warnings,
    )

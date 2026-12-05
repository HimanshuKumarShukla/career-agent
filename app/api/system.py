from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.api.dependencies import get_container
from app.container import Container

router = APIRouter(tags=["system"])


@router.get("/health", summary="Backward-compatible liveness check")
@router.get("/health/live", summary="Process liveness")
async def liveness() -> dict[str, str]:
    return {"status": "ok", "service": "careerpilot"}


@router.get("/health/ready", summary="Dependency readiness")
async def readiness(
    response: Response,
    container: Annotated[Container, Depends(get_container)],
) -> dict[str, object]:
    database_ok = await container.database.ping()
    redis_ok = await container.memory.ping_cache()
    match_engine_ok = await container.jobs.health()
    required_ok = database_ok
    if not required_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    optional_degraded = redis_ok is False or match_engine_ok is False
    return {
        "status": "ok" if required_ok and not optional_degraded else "degraded",
        "dependencies": {
            "database": database_ok,
            "redis": redis_ok if redis_ok is not None else "not_configured",
            "career_match_engine": (
                match_engine_ok if match_engine_ok is not None else "sample_catalog"
            ),
        },
    }

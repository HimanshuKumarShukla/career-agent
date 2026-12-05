from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.dependencies import get_container
from app.container import Container
from app.schemas.chat import SessionResponse
from app.schemas.jobs import Job
from app.schemas.preferences import PreferencePatch, PreferenceResponse

router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.post("", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
async def create_session(
    container: Annotated[Container, Depends(get_container)],
) -> SessionResponse:
    return SessionResponse(session_id=await container.memory.create_session())


@router.get("/{session_id}/preferences", response_model=PreferenceResponse)
async def get_preferences(
    session_id: str,
    container: Annotated[Container, Depends(get_container)],
) -> PreferenceResponse:
    preferences = await container.memory.get_preferences(session_id)
    return PreferenceResponse(session_id=session_id, **preferences.model_dump())


@router.patch("/{session_id}/preferences", response_model=PreferenceResponse)
async def update_preferences(
    session_id: str,
    patch: PreferencePatch,
    container: Annotated[Container, Depends(get_container)],
) -> PreferenceResponse:
    preferences = await container.memory.update_preferences(session_id, patch)
    return PreferenceResponse(session_id=session_id, **preferences.model_dump())


@router.get("/{session_id}/saved-jobs", response_model=list[Job])
async def list_saved_jobs(
    session_id: str,
    container: Annotated[Container, Depends(get_container)],
) -> list[Job]:
    return await container.memory.list_saved_jobs(session_id)

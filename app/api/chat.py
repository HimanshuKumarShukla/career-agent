from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.api.dependencies import get_container
from app.container import Container
from app.schemas.chat import ChatRequest, ChatResponse

router = APIRouter(prefix="/chat", tags=["agent"])


@router.post("", response_model=ChatResponse)
async def chat(
    payload: ChatRequest,
    request: Request,
    container: Annotated[Container, Depends(get_container)],
) -> ChatResponse:
    response = await container.agent.run(payload.message, payload.session_id)
    response.request_id = getattr(request.state, "request_id", None)
    return response

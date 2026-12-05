import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.router import api_router
from app.api.system import router as system_router
from app.config import Settings, get_settings
from app.container import build_container
from app.db.repository import SessionNotFoundError
from app.integrations.career_match import MatchEngineUnavailableError


def create_app(settings: Settings | None = None) -> FastAPI:
    runtime_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        container = build_container(runtime_settings)
        application.state.container = container
        if runtime_settings.auto_create_schema:
            await container.database.create_schema()
        yield
        await container.close()

    application = FastAPI(
        title="CareerPilot",
        description=(
            "Tool-using career agent with structured preference memory and grounded job data."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=runtime_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID", str(uuid4()))
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    @application.exception_handler(SessionNotFoundError)
    async def session_not_found(request: Request, exc: SessionNotFoundError) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={
                "error": "session_not_found",
                "message": "The requested career session does not exist.",
                "request_id": getattr(request.state, "request_id", None),
            },
        )

    @application.exception_handler(MatchEngineUnavailableError)
    async def match_engine_unavailable(
        request: Request, exc: MatchEngineUnavailableError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={
                "error": "career_match_engine_unavailable",
                "message": "Job retrieval is temporarily unavailable.",
                "request_id": getattr(request.state, "request_id", None),
            },
        )

    application.include_router(system_router)
    application.include_router(api_router, prefix=runtime_settings.api_prefix)
    return application


logging.basicConfig(level=get_settings().log_level)
app = create_app()

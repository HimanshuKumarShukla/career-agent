from fastapi import APIRouter

from app.api import chat, jobs, sessions, system

api_router = APIRouter()
api_router.include_router(chat.router)
api_router.include_router(jobs.router)
api_router.include_router(sessions.router)
api_router.include_router(system.router)

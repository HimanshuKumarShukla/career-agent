import logging
from dataclasses import dataclass

from langchain_openai import ChatOpenAI
from redis.asyncio import Redis

from app.agent.graph import CareerAgent
from app.agent.planner import IntentPlanner
from app.agent.preferences import PreferenceExtractor
from app.agent.tools import AgentTools
from app.config import Settings
from app.db.database import Database
from app.integrations.career_match import CareerMatchGateway, RestCareerMatchClient
from app.services.memory import MemoryService

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class Container:
    settings: Settings
    database: Database
    memory: MemoryService
    jobs: CareerMatchGateway
    agent: CareerAgent

    async def close(self) -> None:
        await self.jobs.close()
        await self.memory.close()
        await self.database.close()


def build_container(settings: Settings) -> Container:
    database = Database(settings.database_url)
    redis_client = Redis.from_url(settings.redis_url) if settings.redis_url else None
    memory = MemoryService(database, redis_client)
    remote = (
        RestCareerMatchClient(
            settings.career_match_engine_url,
            timeout_seconds=settings.match_engine_timeout_seconds,
            max_retries=settings.match_engine_max_retries,
        )
        if settings.career_match_engine_url
        else None
    )
    jobs = CareerMatchGateway(remote, allow_fallback=settings.allow_mock_match_fallback)
    llm = _build_llm(settings)
    tools = AgentTools(memory, jobs)
    agent = CareerAgent(memory, tools, IntentPlanner(llm), PreferenceExtractor(llm))
    return Container(settings, database, memory, jobs, agent)


def _build_llm(settings: Settings) -> ChatOpenAI | None:
    if not settings.use_llm:
        return None
    if settings.openai_api_key is None:
        logger.warning("USE_LLM is enabled but OPENAI_API_KEY is absent; using deterministic mode")
        return None
    return ChatOpenAI(
        model=settings.openai_model,
        api_key=settings.openai_api_key.get_secret_value(),
        temperature=0,
        max_retries=2,
    )

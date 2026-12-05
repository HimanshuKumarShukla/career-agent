import json
import logging

from redis.asyncio import Redis

from app.db.database import Database
from app.db.repository import CareerRepository
from app.schemas.jobs import Job
from app.schemas.preferences import CareerPreference, PreferencePatch

logger = logging.getLogger(__name__)


class MemoryService:
    """Durable SQL memory with Redis as an optional, disposable read-through cache."""

    def __init__(self, database: Database, redis_client: Redis | None = None) -> None:
        self.database = database
        self.redis = redis_client

    async def create_session(self) -> str:
        async with self.database.session() as db_session:
            return await CareerRepository(db_session).create_session()

    async def get_preferences(self, session_id: str) -> CareerPreference:
        cache_key = f"careerpilot:preferences:{session_id}"
        if self.redis is not None:
            try:
                cached = await self.redis.get(cache_key)
                if cached:
                    return CareerPreference.model_validate_json(cached)
            except Exception as exc:
                logger.warning("Preference cache read failed: %s", exc)

        async with self.database.session() as db_session:
            preferences = await CareerRepository(db_session).get_preferences(session_id)
        await self._cache_preferences(cache_key, preferences)
        return preferences

    async def update_preferences(self, session_id: str, patch: PreferencePatch) -> CareerPreference:
        async with self.database.session() as db_session:
            preferences = await CareerRepository(db_session).update_preferences(session_id, patch)
        await self._cache_preferences(f"careerpilot:preferences:{session_id}", preferences)
        return preferences

    async def save_job(self, session_id: str, job: Job) -> bool:
        async with self.database.session() as db_session:
            return await CareerRepository(db_session).save_job(session_id, job)

    async def list_saved_jobs(self, session_id: str) -> list[Job]:
        async with self.database.session() as db_session:
            return await CareerRepository(db_session).list_saved_jobs(session_id)

    async def append_event(
        self,
        session_id: str,
        role: str,
        content: str,
        tool_name: str | None = None,
        metadata: dict[str, object] | None = None,
    ) -> None:
        async with self.database.session() as db_session:
            await CareerRepository(db_session).append_event(
                session_id, role, content, tool_name, metadata
            )

    async def ping_cache(self) -> bool | None:
        if self.redis is None:
            return None
        try:
            return bool(await self.redis.ping())
        except Exception:
            return False

    async def close(self) -> None:
        if self.redis is not None:
            await self.redis.aclose()

    async def _cache_preferences(
        self, key: str, preferences: CareerPreference, ttl_seconds: int = 900
    ) -> None:
        if self.redis is None:
            return
        try:
            await self.redis.setex(
                key,
                ttl_seconds,
                json.dumps(preferences.model_dump(mode="json")),
            )
        except Exception as exc:
            logger.warning("Preference cache write failed: %s", exc)

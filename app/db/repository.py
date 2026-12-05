from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import CareerSession, ConversationEvent, PreferenceRecord, SavedJobRecord
from app.schemas.jobs import Job
from app.schemas.preferences import CareerPreference, PreferencePatch


class SessionNotFoundError(LookupError):
    pass


class CareerRepository:
    """Database operations kept separate from agent and transport concerns."""

    def __init__(self, db_session: AsyncSession) -> None:
        self.db_session = db_session

    async def create_session(self) -> str:
        record = CareerSession()
        self.db_session.add(record)
        await self.db_session.flush()
        self.db_session.add(PreferenceRecord(session_id=record.id))
        await self.db_session.flush()
        return record.id

    async def require_session(self, session_id: str) -> CareerSession:
        record = await self.db_session.get(CareerSession, session_id)
        if record is None:
            raise SessionNotFoundError(session_id)
        return record

    async def get_preferences(self, session_id: str) -> CareerPreference:
        await self.require_session(session_id)
        result = await self.db_session.execute(
            select(PreferenceRecord).where(PreferenceRecord.session_id == session_id)
        )
        record = result.scalar_one_or_none()
        if record is None:
            record = PreferenceRecord(session_id=session_id)
            self.db_session.add(record)
            await self.db_session.flush()
        return self._preference_from_record(record)

    async def update_preferences(self, session_id: str, patch: PreferencePatch) -> CareerPreference:
        await self.require_session(session_id)
        result = await self.db_session.execute(
            select(PreferenceRecord).where(PreferenceRecord.session_id == session_id)
        )
        record = result.scalar_one_or_none()
        if record is None:
            record = PreferenceRecord(session_id=session_id)
            self.db_session.add(record)

        for field, value in patch.model_dump(exclude_none=True).items():
            if isinstance(value, list):
                current = list(getattr(record, field) or [])
                existing = {item.casefold() for item in current}
                current.extend(item for item in value if item.casefold() not in existing)
                value = current
            setattr(record, field, value)
        await self.db_session.flush()
        return self._preference_from_record(record)

    async def save_job(self, session_id: str, job: Job) -> bool:
        await self.require_session(session_id)
        existing = await self.db_session.execute(
            select(SavedJobRecord).where(
                SavedJobRecord.session_id == session_id,
                SavedJobRecord.job_id == job.id,
            )
        )
        if existing.scalar_one_or_none() is not None:
            return False
        self.db_session.add(
            SavedJobRecord(
                session_id=session_id,
                job_id=job.id,
                snapshot=job.model_dump(mode="json"),
            )
        )
        try:
            await self.db_session.flush()
        except IntegrityError:
            await self.db_session.rollback()
            return False
        return True

    async def list_saved_jobs(self, session_id: str) -> list[Job]:
        await self.require_session(session_id)
        result = await self.db_session.execute(
            select(SavedJobRecord)
            .where(SavedJobRecord.session_id == session_id)
            .order_by(SavedJobRecord.created_at.desc())
        )
        return [Job.model_validate(record.snapshot) for record in result.scalars().all()]

    async def append_event(
        self,
        session_id: str,
        role: str,
        content: str,
        tool_name: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        await self.require_session(session_id)
        self.db_session.add(
            ConversationEvent(
                session_id=session_id,
                role=role,
                content=content,
                tool_name=tool_name,
                event_metadata=metadata or {},
            )
        )
        await self.db_session.flush()

    @staticmethod
    def _preference_from_record(record: PreferenceRecord) -> CareerPreference:
        return CareerPreference(
            target_roles=record.target_roles or [],
            preferred_locations=record.preferred_locations or [],
            skills=record.skills or [],
            industries=record.industries or [],
            employment_types=record.employment_types or [],
            remote_preference=record.remote_preference,
            experience_level=record.experience_level,
            minimum_salary=record.minimum_salary,
        )

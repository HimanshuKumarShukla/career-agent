from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RemotePreference(StrEnum):
    ANY = "any"
    REMOTE = "remote"
    HYBRID = "hybrid"
    ONSITE = "onsite"


class ExperienceLevel(StrEnum):
    INTERNSHIP = "internship"
    ENTRY = "entry"
    MID = "mid"
    SENIOR = "senior"
    LEAD = "lead"


class CareerPreference(BaseModel):
    """Durable user preferences used to ground job retrieval and explanations."""

    model_config = ConfigDict(extra="forbid")

    target_roles: list[str] = Field(default_factory=list, max_length=20)
    preferred_locations: list[str] = Field(default_factory=list, max_length=20)
    skills: list[str] = Field(default_factory=list, max_length=50)
    industries: list[str] = Field(default_factory=list, max_length=20)
    employment_types: list[str] = Field(default_factory=list, max_length=10)
    remote_preference: RemotePreference = RemotePreference.ANY
    experience_level: ExperienceLevel | None = None
    minimum_salary: int | None = Field(default=None, ge=0, le=10_000_000)

    @field_validator(
        "target_roles",
        "preferred_locations",
        "skills",
        "industries",
        "employment_types",
    )
    @classmethod
    def normalize_lists(cls, values: list[str]) -> list[str]:
        result: list[str] = []
        seen: set[str] = set()
        for raw in values:
            value = " ".join(raw.strip().split())
            key = value.casefold()
            if value and key not in seen:
                seen.add(key)
                result.append(value)
        return result


class PreferencePatch(BaseModel):
    """Partial structured output produced by preference extraction."""

    model_config = ConfigDict(extra="forbid")

    target_roles: list[str] | None = None
    preferred_locations: list[str] | None = None
    skills: list[str] | None = None
    industries: list[str] | None = None
    employment_types: list[str] | None = None
    remote_preference: RemotePreference | None = None
    experience_level: ExperienceLevel | None = None
    minimum_salary: int | None = Field(default=None, ge=0, le=10_000_000)

    def is_empty(self) -> bool:
        return not self.model_dump(exclude_none=True)


class PreferenceResponse(CareerPreference):
    session_id: str

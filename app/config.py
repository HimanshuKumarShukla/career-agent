from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables or a local .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "CareerPilot"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    api_prefix: str = "/v1"
    database_url: str = "sqlite+aiosqlite:///./careerpilot.db"
    auto_create_schema: bool = True
    redis_url: str | None = None

    career_match_engine_url: str | None = None
    allow_mock_match_fallback: bool = True
    match_engine_timeout_seconds: float = 3.0
    match_engine_max_retries: int = 2

    use_llm: bool = False
    openai_api_key: SecretStr | None = None
    openai_model: str = "gpt-4.1-mini"

    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()

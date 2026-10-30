from functools import lru_cache
import re

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_title: str = "AI Support"
    app_secret_key: SecretStr = SecretStr("")

    openrouter_api_key: SecretStr = SecretStr("")
    openrouter_chat_model: str = "openai/gpt-6-luna"
    openrouter_embedding_model: str = "openai/text-embedding-3-small"
    openrouter_http_referer: str = ""
    openrouter_app_title: str = "AI Support"
    openrouter_timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    chat_max_tokens: int = Field(default=700, ge=64, le=4000)
    chat_temperature: float = Field(default=0.2, ge=0, le=2)

    qdrant_url: str = "http://qdrant:6333"
    qdrant_api_key: SecretStr = SecretStr("")
    qdrant_collection: str = "ai_support_demo_openai_text_embedding_3_small"
    qdrant_vector_size: int = Field(default=1536, gt=0)
    knowledge_dir: str = "knowledge/demo"
    qdrant_retrieval_limit: int = Field(default=5, ge=1, le=20)
    qdrant_retrieval_score_threshold: float = Field(default=0.15, ge=0, le=1)

    redis_url: str = "redis://redis:6379/0"
    database_url: str = "postgresql+asyncpg://aisupport:change-me@postgres:5432/aisupport"
    postgres_db: str = "aisupport"
    postgres_user: str = "aisupport"
    postgres_password: SecretStr = SecretStr("")

    telegram_bot_token: SecretStr = SecretStr("")
    telegram_admin_chat_id: str = ""
    telegram_http_timeout_seconds: float = Field(default=5.0, gt=0, le=30)

    session_ttl_seconds: int = Field(default=3600, ge=1800, le=3600)
    session_cookie_name: str = "ai_support_session"
    session_cookie_secure: bool | None = None
    max_chat_history_chars: int = Field(default=20000, ge=1000, le=100000)
    max_chat_context_chars: int = Field(default=8000, ge=500, le=40000)
    max_chat_message_chars: int = Field(default=2000, ge=1, le=10000)
    max_chat_history_messages: int = Field(default=20, ge=2, le=100)
    chat_rate_limit_per_minute: int = Field(default=10, ge=1, le=120)
    application_rate_limit_per_hour: int = Field(default=5, ge=1, le=100)
    chunk_size: int = Field(default=800, ge=100, le=5000)
    chunk_overlap: int = Field(default=100, ge=0, le=1000)

    @field_validator("session_cookie_secure", mode="before")
    @classmethod
    def blank_cookie_setting_uses_default(cls, value: object) -> object:
        return None if value == "" else value

    @model_validator(mode="after")
    def overlap_must_be_smaller_than_chunk_size(self) -> "Settings":
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        return self




@lru_cache
def get_settings() -> Settings:
    return Settings()

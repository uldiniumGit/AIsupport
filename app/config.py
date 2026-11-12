from functools import lru_cache
from pathlib import Path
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
    trusted_proxy_hosts: str = ""
    public_base_url: str = ""

    openrouter_api_key: SecretStr = SecretStr("")
    openrouter_chat_model: str = "openai/gpt-6-luna"
    openrouter_http_referer: str = ""
    openrouter_app_title: str = "AI Support"
    openrouter_timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    chat_max_tokens: int = Field(default=700, ge=64, le=4000)
    chat_temperature: float = Field(default=0.2, ge=0, le=2)


    redis_url: str = "redis://redis:6379/0"
    database_url: str = "postgresql+asyncpg://aisupport:change-me@postgres:5432/aisupport"
    postgres_db: str = "aisupport"
    postgres_user: str = "aisupport"
    postgres_password: SecretStr = SecretStr("")

    telegram_client_bot_token: SecretStr = SecretStr("")
    telegram_bot_username: str = ""
    telegram_admin_chat_id: str = ""
    telegram_admin_bot_token: SecretStr = SecretStr("")
    telegram_webhook_secret: SecretStr = SecretStr("")
    telegram_http_timeout_seconds: float = Field(default=5.0, gt=0, le=30)

    session_ttl_seconds: int = Field(default=3600, ge=1800, le=3600)
    session_cookie_name: str = "ai_support_session"
    session_cookie_secure: bool | None = None
    max_chat_history_chars: int = Field(default=20000, ge=1000, le=100000)
    csrf_cookie_name: str = "ai_support_csrf"
    max_chat_message_chars: int = Field(default=2000, ge=1, le=10000)
    max_chat_history_messages: int = Field(default=20, ge=2, le=100)
    chat_rate_limit_per_minute: int = Field(default=10, ge=1, le=120)
    application_rate_limit_per_hour: int = Field(default=5, ge=1, le=100)
    booking_enabled: bool = False
    booking_reservation_ttl_seconds: int = Field(default=18000, ge=300, le=18000)
    booking_timezone: str = "Europe/Moscow"
    consultation_cleanup_interval_seconds: int = Field(default=86400, ge=60, le=86400)
    agent_tools_enabled: bool = False
    prompt_only_chat_enabled: bool = False
    agent_review_mode: bool = False
    default_language: str = "ru"

    @property
    def system_prompt_path(self) -> Path:
        return Path(__file__).resolve().parent / "prompts" / "consultant_system.md"

    @property
    def post_slots_prompt_path(self) -> Path:
        return Path(__file__).resolve().parent / "prompts" / "consultant_after_slots.md"

    @property
    def confirmed_prompt_path(self) -> Path:
        return Path(__file__).resolve().parent / "prompts" / "consultant_confirmed.md"

    @field_validator("session_cookie_secure", mode="before")
    @classmethod
    def blank_cookie_setting_uses_default(cls, value: object) -> object:
        return None if value == "" else value

    @model_validator(mode="after")
    def production_requires_secure_configuration(self) -> "Settings":
        if self.app_env.lower() != "production":
            return self

        required_secrets = {
            "APP_SECRET_KEY": self.app_secret_key.get_secret_value(),
            "OPENROUTER_API_KEY": self.openrouter_api_key.get_secret_value(),
            "TELEGRAM_CLIENT_BOT_TOKEN": self.telegram_client_bot_token.get_secret_value(),
            "TELEGRAM_ADMIN_BOT_TOKEN": self.telegram_admin_bot_token.get_secret_value(),
            "TELEGRAM_ADMIN_CHAT_ID": self.telegram_admin_chat_id,
            "POSTGRES_PASSWORD": self.postgres_password.get_secret_value(),
        }
        missing = [name for name, value in required_secrets.items() if not value.strip()]
        if missing:
            raise ValueError("Missing required production settings: " + ", ".join(missing))

        weak_values = [
            name
            for name, value in required_secrets.items()
            if value.strip().lower() in {"change-me", "changeme", "password", "secret", "dev"}
        ]
        if weak_values:
            raise ValueError("Weak production settings are not allowed: " + ", ".join(weak_values))

        if not self.telegram_bot_username:
            raise ValueError("TELEGRAM_BOT_USERNAME must be configured in production")
        if not self.telegram_webhook_secret.get_secret_value():
            raise ValueError("TELEGRAM_WEBHOOK_SECRET must be configured in production")
        if not self.telegram_webhook_secret.get_secret_value():
            raise ValueError("TELEGRAM_WEBHOOK_SECRET must be configured in production")
        if not self.telegram_webhook_secret.get_secret_value().isascii() or not all(
            char.isalnum() or char in "_-" for char in self.telegram_webhook_secret.get_secret_value()
        ):
            raise ValueError("TELEGRAM_WEBHOOK_SECRET contains unsupported characters")

        if not self.public_base_url.startswith("https://"):
            raise ValueError("PUBLIC_BASE_URL must use https:// in production")
        if "example.com" in self.public_base_url.lower():
            raise ValueError("PUBLIC_BASE_URL must not use the example placeholder domain")
        if "example.com" in self.trusted_proxy_hosts.lower():
            raise ValueError("TRUSTED_PROXY_HOSTS must not use the example placeholder domain")
        if not any(host.strip() for host in self.trusted_proxy_hosts.split(",")):
            raise ValueError("TRUSTED_PROXY_HOSTS must contain at least one allowed hostname")
        if self.session_cookie_secure is False:
            raise ValueError("SESSION_COOKIE_SECURE cannot be false in production")
        return self




@lru_cache
def get_settings() -> Settings:
    return Settings()

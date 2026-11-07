import pytest
from pydantic import ValidationError

from app.config import Settings


def test_settings_load_defaults_and_validate_limits() -> None:
    settings = Settings(_env_file=None)

    assert settings.app_env == "development"
    assert settings.session_ttl_seconds == 3600
    assert settings.max_chat_history_chars == 20000
    assert settings.booking_enabled is False
    assert settings.booking_reservation_ttl_seconds == 18000
    assert settings.booking_timezone == "Europe/Moscow"
    assert settings.telegram_bot_username == ""
    assert settings.telegram_admin_bot_token.get_secret_value() == ""
    assert settings.telegram_client_bot_token.get_secret_value() == ""
    assert settings.telegram_webhook_secret.get_secret_value() == ""
    assert settings.agent_tools_enabled is False
    assert settings.prompt_only_chat_enabled is False
    assert settings.agent_review_mode is False
    assert settings.default_language == "ru"
    assert settings.system_prompt_path.name == "consultant_system.md"
    assert settings.consultation_cleanup_interval_seconds == 86400
    assert settings.openrouter_chat_model == "openai/gpt-6-luna"


def test_blank_session_cookie_secure_setting_uses_environment_default(monkeypatch) -> None:
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "")

    settings = Settings(_env_file=None)

    assert settings.session_cookie_secure is None


def test_production_settings_fail_fast_when_required_secrets_missing() -> None:
    with pytest.raises(ValidationError, match="Missing required production settings"):
        Settings(_env_file=None, app_env="production")


def test_production_settings_require_https_and_secure_cookies() -> None:
    values = {
        "_env_file": None,
        "app_env": "production",
        "app_secret_key": "a-unique-secret-value-that-is-not-default",
        "openrouter_api_key": "openrouter-secret-value",
        "telegram_client_bot_token": "telegram-client-secret-value",
        "telegram_admin_bot_token": "admin-telegram-secret-value",
        "telegram_bot_username": "rado_ai_test_bot",
        "telegram_webhook_secret": "unique-webhook-secret",
        "telegram_admin_chat_id": "123456",
        "postgres_password": "a-unique-postgres-password",
        "trusted_proxy_hosts": "rado.example.test",
    }
    with pytest.raises(ValidationError, match="PUBLIC_BASE_URL must use https"):
        Settings(**values)
    with pytest.raises(ValidationError, match="example placeholder"):
        Settings(
            **(values | {
                "public_base_url": "https://example.com",
                "trusted_proxy_hosts": "example.com",
            }),
        )
    with pytest.raises(ValidationError, match="SESSION_COOKIE_SECURE cannot be false"):
        Settings(**values, public_base_url="https://rado.example.test", session_cookie_secure=False)


def test_production_settings_accept_secure_complete_configuration() -> None:
    settings = Settings(
        _env_file=None,
        app_env="production",
        app_secret_key="unique-app-secret",
        openrouter_api_key="openrouter-secret",
        telegram_client_bot_token="telegram-client-secret",
        telegram_admin_bot_token="admin-telegram-secret",
        telegram_bot_username="rado_ai_test_bot",
        telegram_webhook_secret="unique-webhook-secret",
        telegram_admin_chat_id="123456",
        postgres_password="unique-database-secret",
        public_base_url="https://rado.example.test",
        trusted_proxy_hosts="rado.example.test",
        session_cookie_secure=True,
    )
    assert settings.app_env == "production"


def test_production_settings_reject_known_development_secrets() -> None:
    with pytest.raises(ValidationError, match="Weak production settings"):
        Settings(
            _env_file=None,
            app_env="production",
            app_secret_key="change-me",
            openrouter_api_key="openrouter-secret",
            telegram_client_bot_token="telegram-client-secret",
            telegram_admin_bot_token="admin-telegram-secret",
            telegram_bot_username="rado_ai_test_bot",
            telegram_webhook_secret="unique-webhook-secret",
            telegram_admin_chat_id="123456",
            postgres_password="unique-database-secret",
            public_base_url="https://rado.example.test",
            trusted_proxy_hosts="rado.example.test",
        )


def test_production_settings_require_a_trusted_host_allowlist() -> None:
    values = {
        "_env_file": None,
        "app_env": "production",
        "app_secret_key": "unique-app-secret",
        "openrouter_api_key": "openrouter-secret",
        "telegram_client_bot_token": "telegram-client-secret",
        "telegram_admin_bot_token": "admin-telegram-secret",
        "telegram_bot_username": "rado_ai_test_bot",
        "telegram_webhook_secret": "unique-webhook-secret",
        "telegram_admin_chat_id": "123456",
        "postgres_password": "unique-database-secret",
        "public_base_url": "https://rado.example.test",
        "session_cookie_secure": True,
    }
    with pytest.raises(ValidationError, match="TRUSTED_PROXY_HOSTS"):
        Settings(**values)


def test_migration_service_passes_every_required_production_setting() -> None:
    from pathlib import Path

    production_compose = (
        Path(__file__).resolve().parents[1] / "compose.prod.yaml"
    ).read_text(encoding="utf-8")
    migration_block = production_compose.split("  migrate:", 1)[1].split("  postgres:", 1)[0]

    for variable in (
        "APP_SECRET_KEY",
        "OPENROUTER_API_KEY",
        "TELEGRAM_CLIENT_BOT_TOKEN",
        "TELEGRAM_ADMIN_BOT_TOKEN",
        "TELEGRAM_BOT_USERNAME",
        "TELEGRAM_ADMIN_CHAT_ID",
        "TELEGRAM_WEBHOOK_SECRET",
        "POSTGRES_PASSWORD",
        "PUBLIC_BASE_URL",
        "TRUSTED_PROXY_HOSTS",
    ):
        assert f"{variable}: ${{{variable}:?" in migration_block

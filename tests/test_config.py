import pytest
from pydantic import ValidationError

from app.config import Settings


def test_settings_load_defaults_and_validate_limits() -> None:
    settings = Settings(_env_file=None)

    assert settings.app_env == "development"
    assert settings.session_ttl_seconds == 3600
    assert settings.max_chat_history_chars == 20000
    assert settings.chunk_overlap < settings.chunk_size
    assert settings.openrouter_chat_model == "openai/gpt-6-luna"


def test_blank_session_cookie_secure_setting_uses_environment_default(monkeypatch) -> None:
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "")

    settings = Settings(_env_file=None)

    assert settings.session_cookie_secure is None


def test_settings_reject_chunk_overlap_equal_to_chunk_size() -> None:
    with pytest.raises(ValidationError, match="chunk_overlap must be smaller"):
        Settings(_env_file=None, chunk_size=200, chunk_overlap=200)

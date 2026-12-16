"""Unit tests for Pydantic application configuration."""

import pytest
from pydantic import ValidationError

from app.config import Settings, get_settings


@pytest.mark.unit
def test_default_settings_without_credentials() -> None:
    """Settings should initialize cleanly without Telegram, Gemini, or DB secrets."""
    settings = Settings(_env_file=None)

    assert settings.app_name == "DukaanLedger"
    assert settings.app_env == "development"
    assert settings.app_version == "0.1.0"
    assert settings.port == 8000
    assert settings.log_level == "INFO"
    assert settings.log_format == "json"
    assert settings.telegram_mode == "polling"
    assert settings.require_transaction_confirmation is True
    assert settings.is_telegram_configured is False
    assert settings.is_gemini_configured is False
    assert settings.is_database_configured is False


@pytest.mark.unit
def test_settings_load_and_normalize_environment_variables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Environment variables should load into typed Settings including aliases."""
    monkeypatch.setenv("APP_NAME", "DukaanLedger-Custom")
    monkeypatch.setenv("ENVIRONMENT", "Staging")
    monkeypatch.setenv("PORT", "9000")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv("LOG_FORMAT", "CONSOLE")
    monkeypatch.setenv("TELEGRAM_MODE", "WEBHOOK")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "bot-token-placeholder")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key-placeholder")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key-placeholder")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@localhost:5432/db")

    settings = Settings(_env_file=None)

    assert settings.app_name == "DukaanLedger-Custom"
    assert settings.app_env == "staging"
    assert settings.port == 9000
    assert settings.log_level == "DEBUG"
    assert settings.log_format == "console"
    assert settings.telegram_mode == "webhook"
    assert settings.is_telegram_configured is True
    assert settings.is_gemini_configured is True
    assert settings.is_database_configured is True
    assert settings.supabase_key is not None
    assert settings.telegram_bot_token is not None
    assert "bot-token-placeholder" not in repr(settings.telegram_bot_token)


@pytest.mark.unit
def test_settings_treat_blank_credentials_as_unconfigured() -> None:
    """Whitespace-only secret values must not mark integrations as configured."""
    settings = Settings(
        _env_file=None,
        telegram_bot_token="   ",
        gemini_api_key="",
        database_url="  ",
    )

    assert settings.is_telegram_configured is False
    assert settings.is_gemini_configured is False
    assert settings.is_database_configured is False


@pytest.mark.unit
@pytest.mark.parametrize(
    ("field_name", "bad_value"),
    [
        ("port", 0),
        ("port", 70000),
        ("app_env", "invalid_env"),
        ("log_level", "VERBOSE"),
        ("log_format", "xml"),
        ("telegram_mode", "socket"),
        ("confirmation_ttl_seconds", 0),
    ],
)
def test_settings_reject_invalid_values(field_name: str, bad_value: object) -> None:
    """Invalid configuration values should raise Pydantic ValidationError."""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{field_name: bad_value})


@pytest.mark.unit
def test_get_settings_returns_cached_instance(monkeypatch: pytest.MonkeyPatch) -> None:
    """get_settings should return a cached Settings object until cache_clear is called."""
    monkeypatch.setenv("APP_ENV", "test")
    first = get_settings()
    second = get_settings()
    assert first is second

    get_settings.cache_clear()
    monkeypatch.setenv("APP_ENV", "production")
    third = get_settings()
    assert third is not first
    assert third.app_env == "production"

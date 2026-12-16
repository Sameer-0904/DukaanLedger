"""Application configuration management using Pydantic Settings."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables and `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = Field(default="DukaanLedger", min_length=1)
    app_env: Literal["development", "staging", "production", "test"] = "development"
    app_version: str = Field(default="0.1.0", min_length=1)
    debug: bool = False
    host: str = "0.0.0.0"
    port: int = Field(default=8000, ge=1, le=65535)

    # Logging
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: Literal["json", "console"] = "json"

    # Telegram Bot API
    telegram_bot_token: SecretStr | None = None
    telegram_webhook_url: str | None = None
    telegram_webhook_secret: SecretStr | None = None

    # Google Gemini / Gemini Live API
    gemini_api_key: SecretStr | None = None
    gemini_model: str | None = None
    gemini_live_model: str | None = None

    # Supabase / PostgreSQL
    database_url: SecretStr | None = None
    supabase_url: str | None = None
    supabase_key: SecretStr | None = None
    db_echo: bool = False

    # Safety & Confirmation Guardrails
    require_transaction_confirmation: bool = True
    confirmation_ttl_seconds: int = Field(default=300, ge=1)

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("log_format", mode="before")
    @classmethod
    def _normalize_log_format(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("app_env", mode="before")
    @classmethod
    def _normalize_app_env(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @property
    def is_telegram_configured(self) -> bool:
        """Return True when a Telegram bot token is provided."""
        return bool(self.telegram_bot_token and self.telegram_bot_token.get_secret_value().strip())

    @property
    def is_gemini_configured(self) -> bool:
        """Return True when a Gemini API key is provided."""
        return bool(self.gemini_api_key and self.gemini_api_key.get_secret_value().strip())

    @property
    def is_database_configured(self) -> bool:
        """Return True when a database connection URL is provided."""
        return bool(self.database_url and self.database_url.get_secret_value().strip())


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()

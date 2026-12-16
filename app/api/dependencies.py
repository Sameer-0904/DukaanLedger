"""FastAPI dependency injection providers.

Dependencies return protocol-typed interfaces so transport, AI, persistence,
and business logic layers stay decoupled and easy to test.
"""

from typing import Annotated

from fastapi import Depends

from app.ai.gemini_client import GeminiClientProtocol, GenAIGeminiClient
from app.bot.telegram_handler import TelegramBotProtocol, TelegramWebhookHandler
from app.config import Settings, get_settings
from app.database.connection import DatabaseManager, DatabaseProtocol


def get_app_settings() -> Settings:
    """Provide cached application settings."""
    return get_settings()


def get_database_manager(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> DatabaseProtocol:
    """Provide the configured database manager placeholder interface."""
    database_url = (
        settings.database_url.get_secret_value() if settings.database_url is not None else None
    )
    return DatabaseManager(database_url=database_url, echo=settings.db_echo)


def get_gemini_client(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> GeminiClientProtocol:
    """Provide the configured Gemini client placeholder interface."""
    api_key = (
        settings.gemini_api_key.get_secret_value() if settings.gemini_api_key is not None else None
    )
    return GenAIGeminiClient(
        api_key=api_key,
        model=settings.gemini_model,
        live_model=settings.gemini_live_model,
    )


def get_telegram_handler(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> TelegramBotProtocol:
    """Provide the configured Telegram handler placeholder interface."""
    bot_token = (
        settings.telegram_bot_token.get_secret_value()
        if settings.telegram_bot_token is not None
        else None
    )
    webhook_secret = (
        settings.telegram_webhook_secret.get_secret_value()
        if settings.telegram_webhook_secret is not None
        else None
    )
    return TelegramWebhookHandler(
        bot_token=bot_token,
        webhook_secret=webhook_secret,
    )

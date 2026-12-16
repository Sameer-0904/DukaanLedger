"""FastAPI dependency injection providers and runtime service wiring."""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request

from app.ai.audio_processor import AudioProcessor, AudioProcessorProtocol
from app.ai.extraction_service import ExtractionService, ExtractionServiceProtocol
from app.ai.gemini_client import GeminiClientProtocol, GenAIGeminiClient
from app.bot.message_router import MessageRouter, MessageRouterProtocol
from app.bot.response_formatter import ResponseFormatter
from app.bot.telegram_handler import TelegramBotProtocol, TelegramWebhookHandler
from app.config import Settings, get_settings
from app.core.security import InMemoryRateLimiter
from app.database.connection import DatabaseManager, DatabaseProtocol


@dataclass(slots=True)
class RuntimeContainer:
    """Holds long-lived runtime dependencies bound to a FastAPI app lifecycle."""

    settings: Settings
    database: DatabaseProtocol
    audio_processor: AudioProcessorProtocol
    gemini_client: GeminiClientProtocol
    extraction_service: ExtractionServiceProtocol
    message_router: MessageRouterProtocol
    telegram_handler: TelegramWebhookHandler


def build_runtime_container(settings: Settings) -> RuntimeContainer:
    """Construct wired runtime dependencies from Settings."""
    database_url = (
        settings.database_url.get_secret_value() if settings.database_url is not None else None
    )
    database = DatabaseManager(database_url=database_url, echo=settings.db_echo)
    audio_processor = AudioProcessor(
        ffmpeg_binary=settings.ffmpeg_binary,
        max_file_size_bytes=settings.max_audio_file_size_bytes,
        max_duration_seconds=settings.max_audio_duration_seconds,
    )
    api_key = (
        settings.gemini_api_key.get_secret_value() if settings.gemini_api_key is not None else None
    )
    gemini_client = GenAIGeminiClient(
        api_key=api_key,
        model=settings.gemini_model,
        live_model=settings.gemini_live_model,
        audio_extraction_mode=settings.audio_extraction_mode,
        timeout_seconds=settings.gemini_timeout_seconds,
    )
    extraction_service = ExtractionService(
        gemini_client=gemini_client,
        audio_processor=audio_processor,
    )
    rate_limiter = InMemoryRateLimiter(
        max_requests=settings.rate_limit_requests_per_minute,
        window_seconds=60,
    )
    message_router = MessageRouter(
        database=database,
        extraction_service=extraction_service,
        response_formatter=ResponseFormatter(),
        rate_limiter=rate_limiter,
        confirmation_ttl_seconds=settings.confirmation_ttl_seconds,
    )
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
    telegram_handler = TelegramWebhookHandler(
        bot_token=bot_token,
        webhook_secret=webhook_secret,
        message_router=message_router,
        audio_processor=audio_processor,
        gemini_client=gemini_client,
        max_audio_file_size_bytes=settings.max_audio_file_size_bytes,
        max_audio_duration_seconds=settings.max_audio_duration_seconds,
        enable_voice_replies=settings.enable_voice_replies,
    )
    return RuntimeContainer(
        settings=settings,
        database=database,
        audio_processor=audio_processor,
        gemini_client=gemini_client,
        extraction_service=extraction_service,
        message_router=message_router,
        telegram_handler=telegram_handler,
    )


def get_app_settings() -> Settings:
    """Provide cached application settings."""
    return get_settings()


def get_database_manager(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> DatabaseProtocol:
    """Provide the app-scoped DatabaseManager or construct one from settings."""
    container: RuntimeContainer | None = getattr(request.app.state, "container", None)
    if container is not None:
        return container.database
    database_url = (
        settings.database_url.get_secret_value() if settings.database_url is not None else None
    )
    return DatabaseManager(database_url=database_url, echo=settings.db_echo)


def get_gemini_client(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> GeminiClientProtocol:
    """Provide the app-scoped GeminiClient or construct one from settings."""
    container: RuntimeContainer | None = getattr(request.app.state, "container", None)
    if container is not None:
        return container.gemini_client
    api_key = (
        settings.gemini_api_key.get_secret_value() if settings.gemini_api_key is not None else None
    )
    return GenAIGeminiClient(
        api_key=api_key,
        model=settings.gemini_model,
        live_model=settings.gemini_live_model,
        audio_extraction_mode=settings.audio_extraction_mode,
        timeout_seconds=settings.gemini_timeout_seconds,
    )


def get_telegram_handler(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> TelegramBotProtocol:
    """Provide the app-scoped Telegram handler or construct one from settings."""
    container: RuntimeContainer | None = getattr(request.app.state, "container", None)
    if container is not None:
        return container.telegram_handler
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
    return TelegramWebhookHandler(bot_token=bot_token, webhook_secret=webhook_secret)

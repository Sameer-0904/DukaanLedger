"""FastAPI application factory and ASGI entrypoint."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.dependencies import RuntimeContainer, build_runtime_container, get_app_settings
from app.api.routes import api_router
from app.config import Settings, get_settings
from app.core.logging import configure_logging, get_logger

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage application startup and graceful resource disposal on shutdown."""
    settings: Settings = getattr(app.state, "settings", None) or get_settings()
    configure_logging(level=settings.log_level, log_format=settings.log_format)

    container: RuntimeContainer | None = getattr(app.state, "container", None)
    if container is None:
        container = build_runtime_container(settings)
        app.state.container = container

    logger.info(
        "Starting DukaanLedger service",
        extra={
            "app_name": settings.app_name,
            "app_env": settings.app_env,
            "version": settings.app_version,
            "telegram_mode": settings.telegram_mode,
            "telegram_configured": settings.is_telegram_configured,
            "gemini_configured": settings.is_gemini_configured,
            "database_configured": settings.is_database_configured,
        },
    )
    yield
    await container.database.dispose()
    logger.info("Shutting down DukaanLedger service")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    resolved_settings = settings or get_settings()
    configure_logging(
        level=resolved_settings.log_level,
        log_format=resolved_settings.log_format,
    )

    application = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        debug=resolved_settings.debug,
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.state.container = build_runtime_container(resolved_settings)

    if settings is not None:
        application.dependency_overrides[get_app_settings] = lambda: resolved_settings

    application.include_router(api_router)
    return application


app = create_app()

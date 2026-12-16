"""Telegram Bot API webhook endpoint with secret verification and async dispatch."""

from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, status

from app.api.dependencies import get_app_settings, get_telegram_handler
from app.bot.telegram_handler import TelegramBotProtocol
from app.config import Settings
from app.core.logging import get_logger
from app.core.security import verify_telegram_secret_token

logger = get_logger(__name__)

router = APIRouter(prefix="/webhooks", tags=["telegram"])


@router.post("/telegram", status_code=status.HTTP_200_OK, summary="Telegram webhook receiver")
async def telegram_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    settings: Annotated[Settings, Depends(get_app_settings)],
    handler: Annotated[TelegramBotProtocol, Depends(get_telegram_handler)],
    x_telegram_bot_api_secret_token: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    """Receive Telegram updates, verify secret token, and process asynchronously."""
    expected_secret = (
        settings.telegram_webhook_secret.get_secret_value()
        if settings.telegram_webhook_secret is not None
        else None
    )
    if expected_secret:
        if not verify_telegram_secret_token(x_telegram_bot_api_secret_token, expected_secret):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid Telegram webhook secret token.",
            )
    elif settings.app_env == "production":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Webhook secret must be configured in production.",
        )

    try:
        payload: dict[str, Any] = await request.json()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON payload.",
        ) from exc

    if not handler.is_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Telegram bot token is not configured.",
        )

    background_tasks.add_task(handler.handle_update, payload)
    return {"status": "accepted"}

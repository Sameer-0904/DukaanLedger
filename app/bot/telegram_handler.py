"""Telegram Bot API transport interface and webhook handler skeleton."""

from typing import Any, Protocol, runtime_checkable

from app.bot.message_router import MessageRouterProtocol
from app.core.exceptions import TelegramIntegrationError
from app.schemas.conversation import IncomingMessage


@runtime_checkable
class TelegramBotProtocol(Protocol):
    """Protocol abstracting Telegram Bot API transport operations."""

    @property
    def is_configured(self) -> bool:
        """Return True when a Telegram bot token has been provided."""
        ...

    async def handle_update(self, payload: dict[str, Any]) -> None:
        """Process an incoming Telegram webhook update payload."""
        ...

    async def download_voice_file(self, file_id: str) -> tuple[bytes, str]:
        """Download voice audio bytes and MIME type from Telegram."""
        ...

    async def send_message(self, *, chat_id: str, text: str) -> None:
        """Send a text message to a Telegram chat."""
        ...


class TelegramWebhookHandler:
    """Placeholder Telegram handler keeping SDK specifics out of core services."""

    def __init__(
        self,
        *,
        bot_token: str | None = None,
        webhook_secret: str | None = None,
        message_router: MessageRouterProtocol | None = None,
    ) -> None:
        self._bot_token = bot_token
        self._webhook_secret = webhook_secret
        self._message_router = message_router

    @property
    def is_configured(self) -> bool:
        """Return True when a non-empty Telegram bot token is configured."""
        return bool(self._bot_token and self._bot_token.strip())

    def _ensure_configured(self) -> None:
        if not self.is_configured:
            raise TelegramIntegrationError("Telegram bot token is not configured.")

    async def handle_update(self, payload: dict[str, Any]) -> None:
        """Placeholder for parsing Telegram updates and forwarding to MessageRouter."""
        self._ensure_configured()
        raise NotImplementedError("Telegram webhook update handling is not yet implemented.")

    async def download_voice_file(self, file_id: str) -> tuple[bytes, str]:
        """Placeholder for downloading voice notes from Telegram Bot API."""
        self._ensure_configured()
        raise NotImplementedError("Telegram voice download is not yet implemented.")

    async def send_message(self, *, chat_id: str, text: str) -> None:
        """Placeholder for sending messages via Telegram Bot API."""
        self._ensure_configured()
        raise NotImplementedError("Telegram message sending is not yet implemented.")

    def to_incoming_message(self, payload: dict[str, Any]) -> IncomingMessage:
        """Placeholder mapper from Telegram update JSON to IncomingMessage schema."""
        raise NotImplementedError("Telegram update mapping is not yet implemented.")

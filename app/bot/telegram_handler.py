"""Telegram Bot API transport handler supporting webhook and local polling modes."""

from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable

from telegram import Bot, Update
from telegram.error import TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from app.ai.audio_processor import AudioProcessorProtocol
from app.ai.gemini_client import GeminiClientProtocol
from app.bot.keyboards import build_confirmation_keyboard
from app.bot.message_router import MessageRouterProtocol, RoutedReply
from app.core.exceptions import (
    AudioProcessingError,
    RateLimitExceededError,
    TelegramIntegrationError,
)
from app.core.logging import get_logger
from app.core.security import sanitize_error_message
from app.schemas.conversation import IncomingMessage, MessageModality

logger = get_logger(__name__)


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
    """Telegram Bot API integration supporting webhook delivery and local polling."""

    def __init__(
        self,
        *,
        bot_token: str | None = None,
        webhook_secret: str | None = None,
        message_router: MessageRouterProtocol | None = None,
        audio_processor: AudioProcessorProtocol | None = None,
        gemini_client: GeminiClientProtocol | None = None,
        max_audio_file_size_bytes: int = 5_242_880,
        max_audio_duration_seconds: int = 60,
        enable_voice_replies: bool = False,
    ) -> None:
        self._bot_token = bot_token.strip() if bot_token and bot_token.strip() else None
        self._webhook_secret = webhook_secret
        self._message_router = message_router
        self._audio_processor = audio_processor
        self._gemini_client = gemini_client
        self._max_audio_file_size_bytes = max_audio_file_size_bytes
        self._max_audio_duration_seconds = max_audio_duration_seconds
        self._enable_voice_replies = enable_voice_replies
        self._bot: Bot | None = Bot(token=self._bot_token) if self._bot_token else None

    @property
    def is_configured(self) -> bool:
        """Return True when a non-empty Telegram bot token is configured."""
        return self._bot_token is not None

    def _ensure_configured(self) -> Bot:
        if not self.is_configured or self._bot is None:
            raise TelegramIntegrationError("Telegram bot token is not configured.")
        return self._bot

    def _safe_err(self, exc: Exception) -> str:
        return sanitize_error_message(str(exc), [self._bot_token, self._webhook_secret])

    async def handle_update(self, payload: dict[str, Any]) -> None:
        """Parse a Telegram update payload and dispatch it through MessageRouter."""
        bot = self._ensure_configured()
        update = Update.de_json(payload, bot)
        if update is None:
            raise TelegramIntegrationError("Unable to parse Telegram update payload.")
        await self.process_telegram_update(update)

    async def process_telegram_update(self, update: Update) -> RoutedReply | None:
        """Process a parsed `telegram.Update` object for webhook or polling mode."""
        if self._message_router is None:
            raise TelegramIntegrationError("MessageRouter is not wired to Telegram handler.")
        bot = self._ensure_configured()

        incoming = self.to_incoming_message(update)
        if incoming is None:
            return None

        if incoming.modality == MessageModality.VOICE and incoming.audio_file_id:
            try:
                self._validate_voice_metadata(incoming)
                audio_bytes, mime_type = await self.download_voice_file(incoming.audio_file_id)
                incoming = incoming.model_copy(
                    update={"audio_bytes": audio_bytes, "audio_mime_type": mime_type}
                )
            except AudioProcessingError as exc:
                await self._safe_send_text(bot=bot, chat_id=incoming.chat_id, text=str(exc))
                return None

        try:
            reply = await self._message_router.route_message(incoming)
        except RateLimitExceededError as exc:
            await self._safe_send_text(bot=bot, chat_id=incoming.chat_id, text=str(exc))
            return None
        except Exception as exc:
            logger.exception(
                "Failed to route Telegram update",
                extra={"update_id": incoming.update_id, "error": self._safe_err(exc)},
            )
            await self._safe_send_text(
                bot=bot,
                chat_id=incoming.chat_id,
                text=(
                    "Maaf kijiye, request process karne mein samasya aayi. "
                    "Kripya dobara koshish karein."
                ),
            )
            return None

        if update.callback_query is not None:
            try:
                await update.callback_query.answer()
            except TelegramError as exc:
                logger.warning(
                    "Failed to answer callback query", extra={"error": self._safe_err(exc)}
                )

        if reply.duplicate or not reply.text:
            return reply

        reply_markup = (
            build_confirmation_keyboard(reply.confirmation_id)
            if reply.show_confirmation_keyboard and reply.confirmation_id is not None
            else None
        )
        await self._safe_send_text(
            bot=bot,
            chat_id=incoming.chat_id,
            text=reply.text,
            reply_markup=reply_markup,
        )

        if self._enable_voice_replies:
            await self._try_send_voice_reply(bot=bot, chat_id=incoming.chat_id, reply=reply)

        return reply

    def _validate_voice_metadata(self, message: IncomingMessage) -> None:
        if (
            message.audio_file_size_bytes is not None
            and message.audio_file_size_bytes > self._max_audio_file_size_bytes
        ):
            raise AudioProcessingError(
                f"Voice note exceeds maximum allowed size "
                f"({self._max_audio_file_size_bytes} bytes)."
            )
        if (
            message.audio_duration_seconds is not None
            and message.audio_duration_seconds > self._max_audio_duration_seconds
        ):
            raise AudioProcessingError(
                f"Voice note duration exceeds {self._max_audio_duration_seconds}s limit."
            )

    async def _try_send_voice_reply(
        self,
        *,
        bot: Bot,
        chat_id: str,
        reply: RoutedReply,
    ) -> None:
        if self._gemini_client is None or self._audio_processor is None:
            return
        try:
            pcm_audio = await self._gemini_client.synthesize_reply_audio(
                text=reply.text,
                language=reply.language,
            )
            if not pcm_audio:
                return
            ogg_bytes = await self._audio_processor.encode_voice_reply(pcm_bytes=pcm_audio)
            await bot.send_voice(chat_id=chat_id, voice=ogg_bytes)
        except Exception as exc:
            logger.warning(
                "Optional voice reply skipped; text fallback delivered",
                extra={"error": self._safe_err(exc)},
            )

    async def _safe_send_text(
        self,
        *,
        bot: Bot,
        chat_id: str,
        text: str,
        reply_markup: Any = None,
    ) -> None:
        try:
            await bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup)
        except TelegramError as exc:
            logger.error(
                "Telegram send_message failed",
                extra={"chat_id": chat_id, "error": self._safe_err(exc)},
            )
            raise TelegramIntegrationError(
                f"Telegram API error sending message: {self._safe_err(exc)}"
            ) from exc

    async def download_voice_file(self, file_id: str) -> tuple[bytes, str]:
        """Download Telegram OGG/Opus voice message bytes safely."""
        bot = self._ensure_configured()
        try:
            tg_file = await bot.get_file(file_id)
            if tg_file.file_size and tg_file.file_size > self._max_audio_file_size_bytes:
                raise AudioProcessingError(
                    f"Voice file size exceeds {self._max_audio_file_size_bytes} bytes."
                )
            data = bytes(await tg_file.download_as_bytearray())
            return data, "audio/ogg"
        except AudioProcessingError:
            raise
        except TelegramError as exc:
            raise TelegramIntegrationError(
                f"Failed to download Telegram voice file: {self._safe_err(exc)}"
            ) from exc

    async def send_message(self, *, chat_id: str, text: str) -> None:
        """Send a plain text message to a Telegram chat."""
        bot = self._ensure_configured()
        await self._safe_send_text(bot=bot, chat_id=chat_id, text=text)

    def to_incoming_message(self, update: Update) -> IncomingMessage | None:
        """Map a `telegram.Update` into a transport-agnostic `IncomingMessage`."""
        if update.callback_query is not None:
            cq = update.callback_query
            msg = cq.message
            chat_id = str(msg.chat_id) if msg else str(cq.from_user.id)
            return IncomingMessage(
                update_id=str(update.update_id),
                message_id=str(msg.message_id if msg else cq.id),
                chat_id=chat_id,
                user_id=str(cq.from_user.id),
                username=cq.from_user.username,
                modality=MessageModality.CALLBACK,
                callback_data=cq.data,
                received_at=datetime.now(UTC),
            )

        msg = update.effective_message
        user = update.effective_user
        if msg is None or user is None:
            return None

        if msg.voice is not None:
            return IncomingMessage(
                update_id=str(update.update_id),
                message_id=str(msg.message_id),
                chat_id=str(msg.chat_id),
                user_id=str(user.id),
                username=user.username,
                modality=MessageModality.VOICE,
                audio_file_id=msg.voice.file_id,
                audio_mime_type=msg.voice.mime_type or "audio/ogg",
                audio_duration_seconds=msg.voice.duration,
                audio_file_size_bytes=msg.voice.file_size,
                received_at=msg.date or datetime.now(UTC),
            )

        if msg.text:
            modality = (
                MessageModality.COMMAND
                if msg.text.strip().startswith("/")
                else MessageModality.TEXT
            )
            return IncomingMessage(
                update_id=str(update.update_id),
                message_id=str(msg.message_id),
                chat_id=str(msg.chat_id),
                user_id=str(user.id),
                username=user.username,
                modality=modality,
                text=msg.text,
                received_at=msg.date or datetime.now(UTC),
            )

        return None

    def build_polling_application(
        self,
        *,
        post_init: Callable[[Application], Coroutine[Any, Any, None]] | None = None,
        post_shutdown: Callable[[Application], Coroutine[Any, Any, None]] | None = None,
    ) -> Application:
        """Build a configured `python-telegram-bot` Application for local long polling."""
        if not self.is_configured or self._bot_token is None:
            raise TelegramIntegrationError("TELEGRAM_BOT_TOKEN is required for polling mode.")

        builder = Application.builder().token(self._bot_token)
        if post_init is not None:
            builder = builder.post_init(post_init)
        if post_shutdown is not None:
            builder = builder.post_shutdown(post_shutdown)
        application = builder.build()

        async def _dispatch(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
            await self.process_telegram_update(update)

        for cmd in ("start", "help", "balance", "customers", "today", "history", "cancel"):
            application.add_handler(CommandHandler(cmd, _dispatch))

        application.add_handler(CallbackQueryHandler(_dispatch))
        application.add_handler(
            MessageHandler(filters.VOICE | (filters.TEXT & ~filters.COMMAND), _dispatch)
        )
        return application

    def run_polling(
        self,
        *,
        post_init: Callable[[Application], Coroutine[Any, Any, None]] | None = None,
        post_shutdown: Callable[[Application], Coroutine[Any, Any, None]] | None = None,
    ) -> None:
        """Run local long-polling loop (for local development without webhook)."""
        application = self.build_polling_application(
            post_init=post_init,
            post_shutdown=post_shutdown,
        )
        logger.info("Starting DukaanLedger Telegram bot in local polling mode")
        application.run_polling(drop_pending_updates=False)


def run_local_polling_cli() -> None:
    """Entrypoint for running local Telegram polling from command line."""
    from app.api.dependencies import build_runtime_container
    from app.config import get_settings
    from app.core.logging import configure_logging

    settings = get_settings()
    configure_logging(level=settings.log_level, log_format=settings.log_format)
    container = build_runtime_container(settings)

    async def _on_startup(_: Application) -> None:
        if container.database.is_configured:
            await container.database.create_all_tables()

    async def _on_shutdown(_: Application) -> None:
        await container.database.dispose()

    container.telegram_handler.run_polling(
        post_init=_on_startup,
        post_shutdown=_on_shutdown,
    )


if __name__ == "__main__":
    run_local_polling_cli()

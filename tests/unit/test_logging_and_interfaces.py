"""Unit tests for structured logging, security helpers, and placeholder boundaries."""

import json
import logging
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.ai.gemini_client import GeminiClientProtocol, GenAIGeminiClient
from app.bot.telegram_handler import TelegramBotProtocol, TelegramWebhookHandler
from app.core.exceptions import (
    ConfirmationRequiredError,
    DatabaseError,
    GeminiIntegrationError,
    TelegramIntegrationError,
)
from app.core.logging import StructuredJsonFormatter, configure_logging, get_logger
from app.core.security import mask_secret, verify_telegram_secret_token
from app.database.connection import DatabaseManager, DatabaseProtocol
from app.schemas.transaction import TransactionConfirmation
from app.services.confirmation_service import ConfirmationService
from app.services.transaction_service import TransactionService


@pytest.mark.unit
def test_structured_json_formatter_outputs_valid_json() -> None:
    """StructuredJsonFormatter should emit parseable JSON with extra context."""
    formatter = StructuredJsonFormatter()
    record = logging.LogRecord(
        name="dukaanledger.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Health probe checked",
        args=(),
        exc_info=None,
    )
    record.request_id = "req-123"

    rendered = formatter.format(record)
    parsed = json.loads(rendered)

    assert parsed["level"] == "INFO"
    assert parsed["logger"] == "dukaanledger.test"
    assert parsed["message"] == "Health probe checked"
    assert parsed["context"] == {"request_id": "req-123"}
    assert datetime.fromisoformat(parsed["timestamp"]).tzinfo is not None


@pytest.mark.unit
def test_configure_logging_sets_root_level_and_returns_logger() -> None:
    """configure_logging should apply requested log level cleanly."""
    configure_logging(level="WARNING", log_format="console")
    logger = get_logger("app.test")
    assert logging.getLogger().level == logging.WARNING
    assert logger.name == "app.test"

    configure_logging(level="INFO", log_format="json")


@pytest.mark.unit
def test_telegram_webhook_secret_verification_and_masking() -> None:
    """Security helpers should compare tokens safely and mask secrets."""
    assert verify_telegram_secret_token("secret-abc", "secret-abc") is True
    assert verify_telegram_secret_token("secret-abc", "secret-xyz") is False
    assert verify_telegram_secret_token(None, "secret-abc") is False
    assert verify_telegram_secret_token("", "secret-abc") is False

    assert mask_secret(None) == "<unset>"
    assert mask_secret("1234") == "****"
    assert mask_secret("abcdefgh1234") == "********1234"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_placeholder_interfaces_fail_safely_without_credentials() -> None:
    """Placeholder integrations must conform to protocols and never fake success."""
    gemini = GenAIGeminiClient()
    telegram = TelegramWebhookHandler()
    database = DatabaseManager()

    assert isinstance(gemini, GeminiClientProtocol)
    assert isinstance(telegram, TelegramBotProtocol)
    assert isinstance(database, DatabaseProtocol)

    with pytest.raises(GeminiIntegrationError):
        await gemini.process_audio_stream(audio_bytes=b"00", mime_type="audio/ogg")

    with pytest.raises(TelegramIntegrationError):
        await telegram.send_message(chat_id="1", text="test")

    with pytest.raises(DatabaseError):
        async with database.session():
            pass


@pytest.mark.unit
@pytest.mark.asyncio
async def test_transaction_service_blocks_unconfirmed_commits() -> None:
    """TransactionService must reject attempts to commit without explicit confirmation."""

    class DummyTransactionRepo:
        async def create_confirmed(self, **kwargs: object) -> None:
            raise AssertionError("Repository must never be called when unconfirmed")

        async def get_by_id(self, transaction_id: object) -> None:
            return None

    service = TransactionService(
        transaction_repository=DummyTransactionRepo(),  # type: ignore[arg-type]
        confirmation_service=ConfirmationService(),
    )
    unconfirmed = TransactionConfirmation(
        draft_id=uuid4(),
        confirmed=False,
        confirmed_by="shopkeeper-1",
        confirmed_at=datetime.now(UTC),
    )

    with pytest.raises(ConfirmationRequiredError):
        await service.commit_confirmed_transaction(
            customer_id=uuid4(),
            confirmation=unconfirmed,
        )

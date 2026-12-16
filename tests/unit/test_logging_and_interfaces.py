"""Unit tests for structured logging, security helpers, and protocol boundaries."""

import json
import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal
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
from app.core.security import (
    InMemoryRateLimiter,
    mask_secret,
    sanitize_error_message,
    verify_telegram_secret_token,
)
from app.database.connection import DatabaseManager, DatabaseProtocol
from app.schemas.conversation import ConfirmationStatus, PendingConfirmationRecord
from app.schemas.transaction import TransactionDraft, TransactionType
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
def test_security_helpers_verify_mask_sanitize_and_rate_limit() -> None:
    """Security helpers should verify tokens, redact secrets, and enforce rate limits."""
    assert verify_telegram_secret_token("secret-abc", "secret-abc") is True
    assert verify_telegram_secret_token("secret-abc", "secret-xyz") is False
    assert verify_telegram_secret_token(None, "secret-abc") is False
    assert verify_telegram_secret_token("", "secret-abc") is False

    assert mask_secret(None) == "<unset>"
    assert mask_secret("1234") == "****"
    assert mask_secret("abcdefgh1234") == "********1234"

    scrubbed = sanitize_error_message(
        "Request failed for token 123456:ABCDEF_SECRET",
        ["123456:ABCDEF_SECRET"],
    )
    assert "ABCDEF_SECRET" not in scrubbed
    assert "[REDACTED]" in scrubbed

    limiter = InMemoryRateLimiter(max_requests=2, window_seconds=60)
    assert limiter.allow("chat-1", now=100.0) is True
    assert limiter.allow("chat-1", now=101.0) is True
    assert limiter.allow("chat-1", now=102.0) is False
    assert limiter.allow("chat-1", now=161.0) is True


@pytest.mark.unit
@pytest.mark.asyncio
async def test_unconfigured_integrations_fail_safely() -> None:
    """Unconfigured clients must conform to protocols and raise typed errors."""
    gemini = GenAIGeminiClient()
    telegram = TelegramWebhookHandler()
    database = DatabaseManager()

    assert isinstance(gemini, GeminiClientProtocol)
    assert isinstance(telegram, TelegramBotProtocol)
    assert isinstance(database, DatabaseProtocol)

    with pytest.raises(GeminiIntegrationError):
        await gemini.extract_from_text(text="test", reference_date=datetime.now(UTC).date())

    with pytest.raises(TelegramIntegrationError):
        await telegram.send_message(chat_id="1", text="test")

    with pytest.raises(DatabaseError):
        async with database.session():
            pass


@pytest.mark.unit
@pytest.mark.asyncio
async def test_transaction_service_blocks_unconfirmed_commits() -> None:
    """TransactionService must reject attempts to commit non-confirmed pending records."""

    class DummyTransactionRepo:
        async def create(self, **kwargs: object) -> None:
            raise AssertionError("Repository must never be called when unconfirmed")

        async def get_by_idempotency_key(self, **kwargs: object) -> None:
            return None

    class DummyAuditRepo:
        async def record_event(self, **kwargs: object) -> None:
            raise AssertionError("Audit repo must never be called when unconfirmed")

    shop_id = uuid4()
    service = TransactionService(
        transaction_repository=DummyTransactionRepo(),  # type: ignore[arg-type]
        audit_repository=DummyAuditRepo(),  # type: ignore[arg-type]
    )
    pending_unconfirmed = PendingConfirmationRecord(
        id=uuid4(),
        shop_id=shop_id,
        telegram_chat_id="chat-1",
        proposed_action="record_credit",
        extracted_data={},
        status=ConfirmationStatus.PENDING,
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
        created_at=datetime.now(UTC),
    )
    draft = TransactionDraft(
        customer_id=uuid4(),
        customer_name="Ramesh",
        amount=Decimal("240"),
        transaction_type=TransactionType.CREDIT_SALE,
    )

    with pytest.raises(ConfirmationRequiredError):
        await service.commit_draft(
            shop_id=shop_id,
            confirmation=pending_unconfirmed,
            draft=draft,
            actor_id="shopkeeper-1",
        )

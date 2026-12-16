"""Integration and safety tests for Telegram webhook, workflow transitions, and DB isolation."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from telegram import Bot, Update

from app.ai.audio_processor import AudioProcessor
from app.ai.extraction_service import ExtractionService
from app.bot.message_router import MessageRouter
from app.bot.telegram_handler import TelegramWebhookHandler
from app.config import Settings
from app.database.connection import DatabaseManager
from app.database.models import AuditLog, PendingConfirmation, Transaction
from app.database.repositories import (
    SQLAlchemyCustomerRepository,
    SQLAlchemyShopRepository,
    SQLAlchemyTransactionRepository,
)
from app.main import create_app
from app.schemas.conversation import IncomingMessage, MessageModality
from app.schemas.customer import CustomerBase
from app.services.ledger_service import LedgerService


class ScriptedGeminiClient:
    """Deterministic mock Gemini client mapping known phrases to structured outputs."""

    is_configured = True

    def __init__(self, responses: dict[str, dict[str, Any]]) -> None:
        self._responses = responses

    async def extract_from_pcm_audio(
        self,
        *,
        pcm_bytes: bytes,
        mime_type: str,
        reference_date: date,
    ) -> dict[str, Any]:
        return next(iter(self._responses.values()))

    async def extract_from_text(self, *, text: str, reference_date: date) -> dict[str, Any]:
        if text in self._responses:
            return self._responses[text]
        return {"intent": "unsupported", "language": "Hindi", "confidence": 0.9}

    async def synthesize_reply_audio(self, *, text: str, language: str = "mixed") -> bytes | None:
        return None


@pytest.mark.integration
def test_telegram_webhook_security_and_update_parsing() -> None:
    """Webhook validates secret header, parses JSON, and handles Update.de_json cleanly."""
    settings = Settings(
        _env_file=None,
        app_env="test",
        telegram_bot_token="123456:TEST_BOT_TOKEN_FOR_PARSING",
        telegram_webhook_secret="my-secret-token",
        database_url="sqlite+aiosqlite:///:memory:",
    )
    app = create_app(settings=settings)

    called_payloads: list[dict[str, Any]] = []

    class StubHandler:
        is_configured = True

        async def handle_update(self, payload: dict[str, Any]) -> None:
            called_payloads.append(payload)

    from app.api.dependencies import get_telegram_handler

    app.dependency_overrides[get_telegram_handler] = lambda: StubHandler()

    with TestClient(app) as client:
        unauth = client.post(
            "/webhooks/telegram",
            json={"update_id": 1},
            headers={"X-Telegram-Bot-Api-Secret-Token": "wrong-secret"},
        )
        assert unauth.status_code == 401

        bad_json = client.post(
            "/webhooks/telegram",
            content=b"not-json",
            headers={
                "Content-Type": "application/json",
                "X-Telegram-Bot-Api-Secret-Token": "my-secret-token",
            },
        )
        assert bad_json.status_code == 400

        accepted = client.post(
            "/webhooks/telegram",
            json={"update_id": 42, "message": {"message_id": 1, "text": "/start"}},
            headers={"X-Telegram-Bot-Api-Secret-Token": "my-secret-token"},
        )
        assert accepted.status_code == 200
        assert accepted.json() == {"status": "accepted"}
        assert len(called_payloads) == 1

    # Verify Telegram Update.de_json mapping for text, voice, and callback queries
    handler = TelegramWebhookHandler(bot_token="123456:TEST_BOT_TOKEN_FOR_PARSING")
    bot = Bot(token="123456:TEST_BOT_TOKEN_FOR_PARSING")
    voice_update = Update.de_json(
        {
            "update_id": 1001,
            "message": {
                "message_id": 10,
                "date": 1765890000,
                "chat": {"id": 999, "type": "private"},
                "from": {"id": 999, "is_bot": False, "first_name": "Shopkeeper"},
                "voice": {
                    "file_id": "file_abc",
                    "file_unique_id": "uniq_abc",
                    "duration": 4,
                    "mime_type": "audio/ogg",
                    "file_size": 4096,
                },
            },
        },
        bot,
    )
    assert voice_update is not None
    mapped_voice = handler.to_incoming_message(voice_update)
    assert mapped_voice is not None
    assert mapped_voice.modality == MessageModality.VOICE
    assert mapped_voice.audio_file_id == "file_abc"
    assert mapped_voice.audio_duration_seconds == 4


@pytest.mark.integration
@pytest.mark.asyncio
async def test_safety_guarantees_and_end_to_end_workflow() -> None:
    """Verify all 6 safety invariants across extraction, LangGraph, confirmation, and DB."""
    db = DatabaseManager(database_url="sqlite+aiosqlite:///:memory:")
    await db.create_all_tables()

    gemini = ScriptedGeminiClient(
        {
            "Ramesh bhai ne 3 kilo chawal udhaar aapyu, 240 rupiya.": {
                "intent": "record_credit",
                "language": "Gujarati-Hindi mixed",
                "customer_name": "Ramesh bhai",
                "normalized_customer_name": "Ramesh",
                "transaction_type": "credit_sale",
                "amount": 240,
                "currency": "INR",
                "items": [{"name": "chawal", "quantity": 3, "unit": "kg", "amount": 240}],
                "confidence": 0.96,
            },
            "Suresh ko 100 rupiya udhaar diya": {
                "intent": "record_credit",
                "language": "Hindi",
                "customer_name": "Suresh",
                "normalized_customer_name": "Suresh",
                "transaction_type": "credit_sale",
                "amount": 100,
                "currency": "INR",
                "confidence": 0.95,
            },
            "Ramesh ka kitna baaki hai?": {
                "intent": "customer_balance",
                "language": "Hindi",
                "customer_name": "Ramesh",
                "normalized_customer_name": "Ramesh",
                "confidence": 0.97,
            },
            "Mukesh ko 2 kilo shakkar udhaar diya": {
                "intent": "record_credit",
                "language": "Hindi",
                "customer_name": "Mukesh",
                "normalized_customer_name": "Mukesh",
                "transaction_type": "credit_sale",
                "amount": None,
                "confidence": 0.90,
            },
        }
    )
    router = MessageRouter(
        database=db,
        extraction_service=ExtractionService(
            gemini_client=gemini,
            audio_processor=AudioProcessor(),
        ),
    )

    try:
        # Safety 1: No financial write occurs without explicit confirmation
        r1 = await router.route_message(
            IncomingMessage(
                update_id="upd-1",
                message_id="m1",
                chat_id="shop-A",
                user_id="user-A",
                modality=MessageModality.VOICE,
                audio_bytes=b"\x00" * 3200,
                audio_mime_type="audio/pcm;rate=16000",
                received_at=datetime.now(UTC),
            )
        )
        assert r1.show_confirmation_keyboard is True
        assert r1.confirmation_id is not None

        async with db.session() as s:
            tx_count = (await s.execute(select(func.count()).select_from(Transaction))).scalar_one()
            pending_count = (
                await s.execute(select(func.count()).select_from(PendingConfirmation))
            ).scalar_one()
            assert tx_count == 0
            assert pending_count == 1

        # Safety 4: Repeated Telegram update_id cannot create duplicate pending/committed entries
        dup_reply = await router.route_message(
            IncomingMessage(
                update_id="upd-1",
                message_id="m1",
                chat_id="shop-A",
                user_id="user-A",
                modality=MessageModality.VOICE,
                audio_bytes=b"\x00" * 3200,
                audio_mime_type="audio/pcm;rate=16000",
                received_at=datetime.now(UTC),
            )
        )
        assert dup_reply.duplicate is True

        # Create a second pending transaction so we test confirmation isolation
        r2 = await router.route_message(
            IncomingMessage(
                update_id="upd-2",
                message_id="m2",
                chat_id="shop-A",
                user_id="user-A",
                modality=MessageModality.TEXT,
                text="Suresh ko 100 rupiya udhaar diya",
                received_at=datetime.now(UTC),
            )
        )
        assert r2.confirmation_id is not None
        assert r2.confirmation_id != r1.confirmation_id

        # Ambiguous plain-text 'haan' when 2 pending actions exist must NOT commit either
        ambig_haan = await router.route_message(
            IncomingMessage(
                update_id="upd-3",
                message_id="m3",
                chat_id="shop-A",
                user_id="user-A",
                modality=MessageModality.TEXT,
                text="haan",
                received_at=datetime.now(UTC),
            )
        )
        assert "Multiple pending actions" in ambig_haan.text
        async with db.session() as s:
            assert (
                await s.execute(select(func.count()).select_from(Transaction))
            ).scalar_one() == 0

        # Safety 5: Confirming r1 commits ONLY r1 (240 INR), NOT r2; replay fails
        confirm_r1 = await router.route_message(
            IncomingMessage(
                update_id="upd-4",
                message_id="m4",
                chat_id="shop-A",
                user_id="user-A",
                modality=MessageModality.CALLBACK,
                callback_data=f"confirm:{r1.confirmation_id}",
                received_at=datetime.now(UTC),
            )
        )
        assert "240" in confirm_r1.text

        reuse_r1 = await router.route_message(
            IncomingMessage(
                update_id="upd-5",
                message_id="m5",
                chat_id="shop-A",
                user_id="user-A",
                modality=MessageModality.CALLBACK,
                callback_data=f"confirm:{r1.confirmation_id}",
                received_at=datetime.now(UTC),
            )
        )
        assert "confirmed" in reuse_r1.text.lower() or "reused" in reuse_r1.text.lower()

        async with db.session() as s:
            txs = (await s.execute(select(Transaction))).scalars().all()
            assert len(txs) == 1
            assert txs[0].amount == Decimal("240.00")
            audits = (await s.execute(select(AuditLog))).scalars().all()
            assert len(audits) == 1

        # Cancel r2 cleanly
        cancel_r2 = await router.route_message(
            IncomingMessage(
                update_id="upd-6",
                message_id="m6",
                chat_id="shop-A",
                user_id="user-A",
                modality=MessageModality.CALLBACK,
                callback_data=f"cancel:{r2.confirmation_id}",
                received_at=datetime.now(UTC),
            )
        )
        assert "cancel" in cancel_r2.text.lower()

        # Safety 2: Read-only query answers accurately and never creates a transaction
        bal_reply = await router.route_message(
            IncomingMessage(
                update_id="upd-7",
                message_id="m7",
                chat_id="shop-A",
                user_id="user-A",
                modality=MessageModality.TEXT,
                text="Ramesh ka kitna baaki hai?",
                received_at=datetime.now(UTC),
            )
        )
        assert "240" in bal_reply.text
        async with db.session() as s:
            assert (
                await s.execute(select(func.count()).select_from(Transaction))
            ).scalar_one() == 1

        # Safety 3: Missing amount produces clarification and never reaches the ledger
        missing_amt = await router.route_message(
            IncomingMessage(
                update_id="upd-8",
                message_id="m8",
                chat_id="shop-A",
                user_id="user-A",
                modality=MessageModality.TEXT,
                text="Mukesh ko 2 kilo shakkar udhaar diya",
                received_at=datetime.now(UTC),
            )
        )
        assert missing_amt.show_confirmation_keyboard is False
        assert "amount" in missing_amt.text.lower()
        async with db.session() as s:
            assert (
                await s.execute(select(func.count()).select_from(Transaction))
            ).scalar_one() == 1

        # Safety 6: Shop B cannot see or access Shop A's Ramesh customer or balance
        shop_b_bal = await router.route_message(
            IncomingMessage(
                update_id="upd-9",
                message_id="m9",
                chat_id="shop-B",
                user_id="user-B",
                modality=MessageModality.TEXT,
                text="Ramesh ka kitna baaki hai?",
                received_at=datetime.now(UTC),
            )
        )
        assert "nahi mila" in shop_b_bal.text.lower()
        assert "240" not in shop_b_bal.text

        # Direct repository cross-shop isolation check
        async with db.session() as s:
            shop_repo = SQLAlchemyShopRepository(s)
            cust_repo = SQLAlchemyCustomerRepository(s)
            tx_repo = SQLAlchemyTransactionRepository(s)
            ledger_svc = LedgerService(
                transaction_repository=tx_repo,
                customer_repository=cust_repo,
            )
            shop_a = await shop_repo.get_by_chat_id("shop-A")
            shop_b = await shop_repo.get_by_chat_id("shop-B")
            assert shop_a is not None and shop_b is not None
            ramesh_a = await cust_repo.find_by_normalized_name(
                shop_id=shop_a.id,
                normalized_name="ramesh",
            )
            assert ramesh_a is not None
            # Attempt cross-shop customer creation & balance query isolation
            await cust_repo.create(
                shop_id=shop_b.id,
                customer=CustomerBase(customer_name="ShopB Only"),
            )
            assert await cust_repo.get_by_id(shop_id=shop_b.id, customer_id=ramesh_a.id) is None
            assert (await ledger_svc.get_all_outstanding_balances(shop_id=shop_b.id)) == []
            await s.commit()
    finally:
        await db.dispose()

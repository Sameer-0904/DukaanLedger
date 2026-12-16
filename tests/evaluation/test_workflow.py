"""End-to-end workflow evaluation confirming write-commit and read-query behavior."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.ai.audio_processor import AudioProcessor
from app.ai.extraction_service import ExtractionService
from app.bot.message_router import MessageRouter
from app.database.connection import DatabaseManager
from app.database.models import AuditLog, Transaction
from app.database.repositories import (
    SQLAlchemyCustomerRepository,
    SQLAlchemyShopRepository,
)
from app.schemas.conversation import IncomingMessage, MessageModality
from app.services.ledger_service import LedgerService
from tests.evaluation.test_extraction import (
    EVAL_REFERENCE_DATE,
    _seed_case_context,
    build_deterministic_mock_outputs,
    load_ledger_test_set,
)


@pytest.mark.evaluation
@pytest.mark.asyncio
async def test_workflow_commit_lifecycle_on_write_categories() -> None:
    """Write cases must preview first and commit cleanly only after Confirm callback."""
    cases = {c["id"]: c for c in load_ledger_test_set()}
    mock_map = build_deterministic_mock_outputs()
    text_to_payload = {cases[cid]["input_text"]: payload for cid, payload in mock_map.items()}

    class _MockGemini:
        is_configured = True

        async def extract_from_pcm_audio(self, **kwargs: object):
            return {}

        async def extract_from_text(self, *, text: str, reference_date):
            return text_to_payload[text]

        async def synthesize_reply_audio(self, **kwargs: object):
            return None

    extraction_svc = ExtractionService(
        gemini_client=_MockGemini(),
        audio_processor=AudioProcessor(),
    )

    write_ids = [
        "TC001",  # credit_sale
        "TC002",  # cash_sale
        "TC003",  # partial_payment
        "TC004",  # full_payment
        "TC005",  # multiple_items
        "TC006",  # multiple_customers batch
        "TC012",  # customer_creation
        "TC014",  # transaction_correction
        "TC015",  # transaction_deletion / reversal
        "TC016",  # debt_settlement
    ]

    for cid in write_ids:
        case = cases[cid]
        db = DatabaseManager(database_url="sqlite+aiosqlite:///:memory:")
        await db.create_all_tables()
        chat_id = f"wf-{cid}"
        try:
            await _seed_case_context(db=db, chat_id=chat_id)
            router = MessageRouter(database=db, extraction_service=extraction_svc)

            # Step 1: Send initial utterance -> preview + confirmation_id, NO DB commit yet
            preview = await router.route_message(
                IncomingMessage(
                    update_id=f"u1-{cid}",
                    message_id=f"m1-{cid}",
                    chat_id=chat_id,
                    user_id="owner",
                    modality=MessageModality.TEXT,
                    text=case["input_text"],
                    received_at=datetime(2026, 12, 16, 12, 0, tzinfo=UTC),
                ),
                reference_date=EVAL_REFERENCE_DATE,
            )
            assert preview.show_confirmation_keyboard is True, f"{cid} did not request confirmation"
            assert preview.confirmation_id is not None

            # Step 2: Explicit Confirm callback -> atomic commit + audit trail
            confirmed = await router.route_message(
                IncomingMessage(
                    update_id=f"u2-{cid}",
                    message_id=f"m2-{cid}",
                    chat_id=chat_id,
                    user_id="owner",
                    modality=MessageModality.CALLBACK,
                    callback_data=f"confirm:{preview.confirmation_id}",
                    received_at=datetime(2026, 12, 16, 12, 1, tzinfo=UTC),
                ),
                reference_date=EVAL_REFERENCE_DATE,
            )
            assert "✅" in confirmed.text, f"{cid} failed confirm: {confirmed.text}"

            async with db.session() as s:
                audit_count = (
                    await s.execute(select(func.count()).select_from(AuditLog))
                ).scalar_one()
                assert audit_count >= 1
                if cid == "TC016":
                    shop = await SQLAlchemyShopRepository(s).get_by_chat_id(chat_id)
                    assert shop is not None
                    cust_repo = SQLAlchemyCustomerRepository(s)
                    harish = await cust_repo.find_by_normalized_name(
                        shop_id=shop.id,
                        normalized_name="harish",
                    )
                    assert harish is not None
                    from app.database.repositories import SQLAlchemyTransactionRepository

                    bal = await LedgerService(
                        transaction_repository=SQLAlchemyTransactionRepository(s),
                        customer_repository=cust_repo,
                    ).get_customer_balance(shop_id=shop.id, customer_id=harish.id)
                    assert bal.outstanding_balance == Decimal("0.00")
                if cid == "TC015":
                    txs = (await s.execute(select(Transaction))).scalars().all()
                    assert any(t.status == "reversed" for t in txs)
        finally:
            await db.dispose()

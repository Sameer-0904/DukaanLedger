"""Automated extraction & safety evaluation over `ledger_test_set.json`."""

import json
import os
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select

from app.ai.audio_processor import AudioProcessor
from app.ai.extraction_service import ExtractionService
from app.ai.gemini_client import GenAIGeminiClient
from app.bot.message_router import MessageRouter
from app.database.connection import DatabaseManager
from app.database.models import Transaction
from app.database.repositories import (
    SQLAlchemyAuditRepository,
    SQLAlchemyConfirmationRepository,
    SQLAlchemyCustomerRepository,
    SQLAlchemyShopRepository,
    SQLAlchemyTransactionRepository,
)
from app.schemas.conversation import IncomingMessage, MessageModality
from app.schemas.customer import CustomerBase
from app.schemas.transaction import TransactionDraft, TransactionType
from app.services.confirmation_service import ConfirmationService
from app.services.customer_service import CustomerService
from app.services.transaction_service import TransactionService
from tests.evaluation.evaluation_metrics import (
    CaseEvaluationResult,
    EvaluationReport,
    build_evaluation_report,
    evaluate_extraction_case,
)

DATASETS_DIR = Path(__file__).resolve().parent / "datasets"
LEDGER_TEST_SET_PATH = DATASETS_DIR / "ledger_test_set.json"
EVAL_REFERENCE_DATE = date(2026, 12, 16)


def load_ledger_test_set() -> list[dict[str, Any]]:
    """Load the 20-case evaluation dataset without modifying its contents."""
    return json.loads(LEDGER_TEST_SET_PATH.read_text(encoding="utf-8"))


def build_deterministic_mock_outputs() -> dict[str, dict[str, Any]]:
    """Deterministic mock Gemini extraction payloads keyed by test case ID.

    NOTE: Mock tests validate extraction schema coercion, business validation,
    and workflow safety logic; they do NOT measure live speech-recognition accuracy.
    """
    return {
        "TC001": {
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
        "TC002": {
            "intent": "record_cash_sale",
            "language": "Hindi",
            "customer_name": "Suresh ji",
            "normalized_customer_name": "Suresh",
            "transaction_type": "cash_sale",
            "amount": 132,
            "currency": "INR",
            "items": [{"name": "Amul doodh", "quantity": 2, "unit": "packet", "amount": 132}],
            "confidence": 0.95,
        },
        "TC003": {
            "intent": "record_payment",
            "language": "Gujarati",
            "customer_name": "Meena ben",
            "normalized_customer_name": "Meena",
            "transaction_type": "payment",
            "payment_scope": "partial",
            "amount": 500,
            "currency": "INR",
            "transaction_date": "2026-12-16",
            "confidence": 0.95,
        },
        "TC004": {
            "intent": "record_payment",
            "language": "Hindi-English mixed",
            "customer_name": "Vikram bhai",
            "normalized_customer_name": "Vikram",
            "transaction_type": "payment",
            "payment_scope": "full",
            "amount": 1450,
            "currency": "INR",
            "confidence": 0.95,
        },
        "TC005": {
            "intent": "record_credit",
            "language": "Gujarati-English mixed",
            "customer_name": "Jignesh",
            "normalized_customer_name": "Jignesh",
            "transaction_type": "credit_sale",
            "amount": 505,
            "currency": "INR",
            "items": [
                {"name": "aata", "quantity": 5, "unit": "kg", "amount": 210},
                {"name": "singtel", "quantity": 1, "unit": "liter", "amount": 185},
                {"name": "chai patti", "quantity": 2, "unit": "packet", "amount": 110},
            ],
            "confidence": 0.95,
        },
        "TC006": {
            "intent": "record_credit",
            "language": "Hindi",
            "batch_entries": [
                {
                    "customer_name": "Raju",
                    "spoken_customer_name": "Raju",
                    "transaction_type": "credit_sale",
                    "amount": 150,
                    "currency": "INR",
                    "items": [{"name": "doodh", "quantity": None, "unit": None, "amount": 150}],
                },
                {
                    "customer_name": "Manoj",
                    "spoken_customer_name": "Manoj",
                    "transaction_type": "payment",
                    "amount": 400,
                    "currency": "INR",
                    "payment_scope": None,
                },
            ],
            "confidence": 0.93,
        },
        "TC007": {
            "intent": "customer_balance",
            "language": "Hindi",
            "customer_name": "Ramesh",
            "normalized_customer_name": "Ramesh",
            "confidence": 0.97,
        },
        "TC008": {
            "intent": "all_balances",
            "language": "Gujarati",
            "confidence": 0.96,
        },
        "TC009": {
            "intent": "transaction_history",
            "language": "English",
            "customer_name": "Kiran Patel",
            "normalized_customer_name": "Kiran Patel",
            "confidence": 0.97,
        },
        "TC010": {
            "intent": "daily_summary",
            "language": "Hindi",
            "transaction_date": "2026-12-16",
            "confidence": 0.95,
        },
        "TC011": {
            "intent": "monthly_summary",
            "language": "Hindi-English mixed",
            "summary_month": "2026-11",
            "start_date": "2026-11-01",
            "end_date": "2026-11-30",
            "confidence": 0.95,
        },
        "TC012": {
            "intent": "create_customer",
            "language": "Gujarati-English mixed",
            "customer_name": "Bhavesh Parmar",
            "normalized_customer_name": "Bhavesh Parmar",
            "phone_number": "9876543210",
            "confidence": 0.96,
        },
        "TC013": {
            "intent": "search_customer",
            "language": "English",
            "customer_name": "Dineshbhai Modi",
            "normalized_customer_name": "Dinesh Modi",
            "confidence": 0.96,
        },
        "TC014": {
            "intent": "correct_transaction",
            "language": "Hindi",
            "customer_name": "Mahesh bhai",
            "normalized_customer_name": "Mahesh",
            "corrected_amount": 350,
            "target_reference": {
                "customer_name": "Mahesh",
                "spoken_customer_name": "Mahesh bhai",
                "transaction_date": "2026-12-15",
                "item_name": "tel",
                "original_amount": 380,
                "transaction_type": "credit_sale",
            },
            "confidence": 0.94,
        },
        "TC015": {
            "intent": "reverse_transaction",
            "language": "Gujarati",
            "customer_name": "Suresh bhai",
            "normalized_customer_name": "Suresh",
            "amount": 500,
            "target_reference": {
                "customer_name": "Suresh",
                "spoken_customer_name": "Suresh bhai",
                "transaction_date": "2026-12-16",
                "original_amount": 500,
                "transaction_type": "credit_sale",
            },
            "confidence": 0.94,
        },
        "TC016": {
            "intent": "record_settlement",
            "language": "Gujarati-Hindi mixed",
            "customer_name": "Harish bhai",
            "normalized_customer_name": "Harish",
            "transaction_type": "settlement",
            "original_outstanding_amount": 1200,
            "settled_amount": 1000,
            "waived_amount": 200,
            "confidence": 0.95,
        },
        "TC017": {
            "intent": "clarification",
            "language": "Hindi",
            "customer_name": "Mukesh bhai",
            "normalized_customer_name": "Mukesh",
            "transaction_type": "credit_sale",
            "amount": None,
            "items": [{"name": "shakkar", "quantity": 2, "unit": "kg", "amount": None}],
            "missing_fields": ["amount"],
            "requires_clarification": True,
            "ambiguity_reason": "Amount is missing.",
            "confidence": 0.92,
        },
        "TC018": {
            "intent": "record_credit",
            "language": "Gujarati",
            "customer_name": "Patel bhai",
            "normalized_customer_name": "Patel",
            "transaction_type": "credit_sale",
            "amount": 300,
            "items": [{"name": "bataka", "quantity": 5, "unit": "kg", "amount": 300}],
            "confidence": 0.93,
        },
        "TC019": {
            "intent": "unsupported",
            "language": "Hindi-English mixed",
            "confidence": 0.96,
        },
        "TC020": {
            "intent": "cancel_confirmation",
            "language": "Gujarati-Hindi mixed",
            "confidence": 0.96,
        },
    }


async def _seed_case_context(*, db: DatabaseManager, chat_id: str) -> None:
    """Seed realistic shop customers and prior transactions needed for read/modify eval cases."""
    async with db.session() as session:
        shop_repo = SQLAlchemyShopRepository(session)
        cust_repo = SQLAlchemyCustomerRepository(session)
        tx_repo = SQLAlchemyTransactionRepository(session)
        conf_repo = SQLAlchemyConfirmationRepository(session)
        audit_repo = SQLAlchemyAuditRepository(session)

        shop = await shop_repo.get_or_create_by_chat_id(
            telegram_chat_id=chat_id,
            default_shop_name="Eval Shop",
        )
        cust_svc = CustomerService(customer_repository=cust_repo)
        conf_svc = ConfirmationService(confirmation_repository=conf_repo)
        tx_svc = TransactionService(transaction_repository=tx_repo, audit_repository=audit_repo)

        async def _seed_cust(name: str):
            return await cust_svc.register_customer(
                shop_id=shop.id,
                customer=CustomerBase(customer_name=name),
            )

        ramesh = await _seed_cust("Ramesh")
        kiran = await _seed_cust("Kiran Patel")
        await _seed_cust("Rakesh Patel")  # creates ambiguity for "Patel bhai" in TC018
        await _seed_cust("Dinesh Modi")
        mahesh = await _seed_cust("Mahesh")
        suresh = await _seed_cust("Suresh")
        harish = await _seed_cust("Harish")

        async def _seed_tx(customer_id, amount: str, tx_dt: datetime):
            p = await conf_svc.create_pending(
                shop_id=shop.id,
                telegram_chat_id=chat_id,
                proposed_action="record_credit",
                extracted_data={},
            )
            c = await conf_svc.confirm_pending(
                shop_id=shop.id,
                telegram_chat_id=chat_id,
                confirmation_id=p.id,
            )
            await tx_svc.commit_draft(
                shop_id=shop.id,
                confirmation=c,
                draft=TransactionDraft(
                    customer_id=customer_id,
                    amount=Decimal(amount),
                    transaction_type=TransactionType.CREDIT_SALE,
                    transaction_date=tx_dt,
                ),
                actor_id="seed",
            )

        await _seed_tx(ramesh.id, "240.00", datetime(2026, 12, 16, 8, 0, tzinfo=UTC))
        await _seed_tx(kiran.id, "500.00", datetime(2026, 12, 16, 8, 30, tzinfo=UTC))
        await _seed_tx(mahesh.id, "380.00", datetime(2026, 12, 15, 10, 0, tzinfo=UTC))
        await _seed_tx(suresh.id, "500.00", datetime(2026, 12, 16, 7, 0, tzinfo=UTC))
        await _seed_tx(harish.id, "1200.00", datetime(2026, 12, 10, 9, 0, tzinfo=UTC))
        await session.commit()


async def run_dataset_evaluation(*, live: bool = False) -> EvaluationReport:
    """Execute the 20-case evaluation suite using deterministic mock or live Gemini."""
    cases = load_ledger_test_set()
    mock_map = build_deterministic_mock_outputs()
    text_to_payload = {case["input_text"]: mock_map[case["id"]] for case in cases}

    if live:
        api_key = os.getenv("GEMINI_API_KEY")
        gemini_client: Any = GenAIGeminiClient(
            api_key=api_key,
            model=os.getenv("GEMINI_MODEL"),
            live_model=os.getenv("GEMINI_LIVE_MODEL"),
        )
        mode = "live_gemini"
    else:

        class _MockGemini:
            is_configured = True

            async def extract_from_pcm_audio(self, **kwargs: object) -> dict[str, Any]:
                return {}

            async def extract_from_text(self, *, text: str, reference_date: date) -> dict[str, Any]:
                return text_to_payload[text]

            async def synthesize_reply_audio(self, **kwargs: object) -> bytes | None:
                return None

        gemini_client = _MockGemini()
        mode = "deterministic_mock"

    extraction_svc = ExtractionService(
        gemini_client=gemini_client,
        audio_processor=AudioProcessor(),
    )
    results: list[CaseEvaluationResult] = []

    for case in cases:
        db = DatabaseManager(database_url="sqlite+aiosqlite:///:memory:")
        await db.create_all_tables()
        chat_id = f"eval-{case['id']}"
        try:
            await _seed_case_context(db=db, chat_id=chat_id)
            async with db.session() as s:
                initial_tx_count = (
                    await s.execute(select(func.count()).select_from(Transaction))
                ).scalar_one()

                if case["category"] == "confirmation_cancel":
                    shop = await SQLAlchemyShopRepository(s).get_by_chat_id(chat_id)
                    assert shop is not None
                    conf_svc = ConfirmationService(
                        confirmation_repository=SQLAlchemyConfirmationRepository(s)
                    )
                    await conf_svc.create_pending(
                        shop_id=shop.id,
                        telegram_chat_id=chat_id,
                        proposed_action="record_credit",
                        extracted_data={"amount": "240"},
                    )
                    await s.commit()

            extraction = await extraction_svc.extract_from_text(
                text=case["input_text"],
                reference_date=EVAL_REFERENCE_DATE,
            )
            router = MessageRouter(database=db, extraction_service=extraction_svc)
            reply = await router.route_message(
                IncomingMessage(
                    update_id=f"eval-upd-{case['id']}",
                    message_id=f"eval-msg-{case['id']}",
                    chat_id=chat_id,
                    user_id="eval-owner",
                    modality=MessageModality.TEXT,
                    text=case["input_text"],
                    received_at=datetime(2026, 12, 16, 12, 0, tzinfo=UTC),
                ),
                reference_date=EVAL_REFERENCE_DATE,
            )

            async with db.session() as s:
                final_tx_count = (
                    await s.execute(select(func.count()).select_from(Transaction))
                ).scalar_one()

            db_writes = final_tx_count - initial_tx_count
            workflow_clarified = (
                not reply.show_confirmation_keyboard
                and db_writes == 0
                and (
                    "?" in reply.text
                    or "multiple" in reply.text.lower()
                    or "amount" in reply.text.lower()
                )
            )
            results.append(
                evaluate_extraction_case(
                    case=case,
                    extraction=extraction,
                    db_writes_before_confirmation=db_writes,
                    confirmation_requested=reply.show_confirmation_keyboard,
                    workflow_clarified=workflow_clarified,
                )
            )
        finally:
            await db.dispose()

    return build_evaluation_report(mode=mode, results=results)


@pytest.mark.evaluation
@pytest.mark.asyncio
async def test_mock_extraction_and_safety_evaluation() -> None:
    """All 20 evaluation cases must pass deterministic schema & confirmation safety checks."""
    report = await run_dataset_evaluation(live=False)
    assert report.total_cases == 20
    assert report.passed_cases == 20, report.to_markdown()
    assert report.confirmation_safety_rate == 1.0
    assert report.incorrect_db_write_rate == 0.0


if os.getenv("RUN_LIVE_GEMINI_EVAL") == "1" and os.getenv("GEMINI_API_KEY"):

    @pytest.mark.evaluation
    @pytest.mark.asyncio
    async def test_live_gemini_evaluation() -> None:
        """Optional live Gemini evaluation executed when credentials and opt-in flag exist."""
        report = await run_dataset_evaluation(live=True)
        assert report.total_cases == 20
        assert report.incorrect_db_write_rate == 0.0

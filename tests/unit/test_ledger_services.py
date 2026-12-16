"""Unit tests for deterministic ledger calculations, confirmations, and services."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from app.core.exceptions import (
    AmbiguousEntityError,
    ConfirmationExpiredError,
    ConfirmationRequiredError,
    EntityNotFoundError,
    ValidationError,
)
from app.database.connection import DatabaseManager
from app.database.repositories import (
    SQLAlchemyAuditRepository,
    SQLAlchemyConfirmationRepository,
    SQLAlchemyCustomerRepository,
    SQLAlchemyShopRepository,
    SQLAlchemyTransactionRepository,
)
from app.schemas.customer import CustomerBase
from app.schemas.transaction import (
    TransactionDraft,
    TransactionItem,
    TransactionStatus,
    TransactionType,
)
from app.services.confirmation_service import ConfirmationService
from app.services.customer_service import CustomerService
from app.services.ledger_service import LedgerService
from app.services.report_service import ReportService
from app.services.transaction_service import TransactionService
from app.utils.date_parser import parse_month_range, parse_relative_date
from app.utils.language import normalize_customer_name


@pytest.mark.unit
def test_customer_name_normalization_and_date_parsing() -> None:
    """Honorific stripping and date parsing should be deterministic."""
    assert normalize_customer_name("Ramesh bhai") == "ramesh"
    assert normalize_customer_name("Meena ben") == "meena"
    assert normalize_customer_name("Dineshbhai Modi") == "dinesh modi"
    assert normalize_customer_name("Kiran Patel") == "kiran patel"

    ref = date(2026, 12, 16)
    assert parse_relative_date("aaje", reference_date=ref) == date(2026, 12, 16)
    assert parse_relative_date("kal 15 December", reference_date=ref) == date(2026, 12, 15)
    assert parse_relative_date("15 December 2026", reference_date=ref) == date(2026, 12, 15)
    assert parse_month_range("November 2026", reference_date=ref) == (
        2026,
        11,
        date(2026, 11, 1),
        date(2026, 11, 30),
    )
    assert parse_month_range("pichhle mahine", reference_date=ref) == (
        2026,
        11,
        date(2026, 11, 1),
        date(2026, 11, 30),
    )


@pytest.mark.unit
@pytest.mark.asyncio
async def test_full_ledger_financial_lifecycle() -> None:
    """Exercise customer resolution, credit/cash/payment/settlement, corrections, and reversals."""
    db = DatabaseManager(database_url="sqlite+aiosqlite:///:memory:")
    await db.create_all_tables()

    try:
        async with db.session() as session:
            shop_repo = SQLAlchemyShopRepository(session)
            cust_repo = SQLAlchemyCustomerRepository(session)
            tx_repo = SQLAlchemyTransactionRepository(session)
            conf_repo = SQLAlchemyConfirmationRepository(session)
            audit_repo = SQLAlchemyAuditRepository(session)

            shop = await shop_repo.get_or_create_by_chat_id(
                telegram_chat_id="shop-chat-1",
                default_shop_name="Patel Kirana",
            )
            cust_svc = CustomerService(customer_repository=cust_repo)
            conf_svc = ConfirmationService(confirmation_repository=conf_repo)
            tx_svc = TransactionService(
                transaction_repository=tx_repo,
                audit_repository=audit_repo,
            )
            ledger_svc = LedgerService(
                transaction_repository=tx_repo,
                customer_repository=cust_repo,
            )
            report_svc = ReportService(transaction_repository=tx_repo)

            # 1. Customer creation & ambiguous matching
            ramesh = await cust_svc.register_customer(
                shop_id=shop.id,
                customer=CustomerBase(customer_name="Ramesh Patel", phone_number="9876543210"),
            )
            await cust_svc.register_customer(
                shop_id=shop.id,
                customer=CustomerBase(customer_name="Kiran Patel"),
            )
            ambiguous = await cust_svc.resolve_customer(shop_id=shop.id, name="Patel bhai")
            assert ambiguous.status == "ambiguous"
            assert len(ambiguous.candidates or []) == 2

            exact = await cust_svc.resolve_customer(shop_id=shop.id, name="Ramesh Patel")
            assert exact.status == "matched"
            assert exact.customer is not None and exact.customer.id == ramesh.id

            # 2. Credit sale (₹240)
            p1 = await conf_svc.create_pending(
                shop_id=shop.id,
                telegram_chat_id="shop-chat-1",
                proposed_action="record_credit",
                extracted_data={"amount": "240"},
            )
            c1 = await conf_svc.confirm_pending(
                shop_id=shop.id,
                telegram_chat_id="shop-chat-1",
                confirmation_id=p1.id,
            )
            tx1 = await tx_svc.commit_draft(
                shop_id=shop.id,
                confirmation=c1,
                draft=TransactionDraft(
                    customer_id=ramesh.id,
                    customer_name="Ramesh Patel",
                    amount=Decimal("240.00"),
                    transaction_type=TransactionType.CREDIT_SALE,
                    items=[TransactionItem(name="chawal", quantity=Decimal("3"), unit="kg")],
                    transaction_date=datetime(2026, 12, 16, 10, 0, tzinfo=UTC),
                ),
                actor_id="owner-1",
            )

            # 3. Cash sale (₹132) — must NOT increase Ramesh's outstanding balance
            p2 = await conf_svc.create_pending(
                shop_id=shop.id,
                telegram_chat_id="shop-chat-1",
                proposed_action="record_cash_sale",
                extracted_data={"amount": "132"},
            )
            c2 = await conf_svc.confirm_pending(
                shop_id=shop.id,
                telegram_chat_id="shop-chat-1",
                confirmation_id=p2.id,
            )
            await tx_svc.commit_draft(
                shop_id=shop.id,
                confirmation=c2,
                draft=TransactionDraft(
                    customer_id=ramesh.id,
                    customer_name="Ramesh Patel",
                    amount=Decimal("132.00"),
                    transaction_type=TransactionType.CASH_SALE,
                    transaction_date=datetime(2026, 12, 16, 11, 0, tzinfo=UTC),
                ),
                actor_id="owner-1",
            )
            bal_after_cash = await ledger_svc.get_customer_balance(
                shop_id=shop.id,
                customer_id=ramesh.id,
            )
            assert bal_after_cash.outstanding_balance == Decimal("240.00")

            # 4. Partial payment (₹100)
            p3 = await conf_svc.create_pending(
                shop_id=shop.id,
                telegram_chat_id="shop-chat-1",
                proposed_action="record_payment",
                extracted_data={"amount": "100"},
            )
            c3 = await conf_svc.confirm_pending(
                shop_id=shop.id,
                telegram_chat_id="shop-chat-1",
                confirmation_id=p3.id,
            )
            await tx_svc.commit_draft(
                shop_id=shop.id,
                confirmation=c3,
                draft=TransactionDraft(
                    customer_id=ramesh.id,
                    customer_name="Ramesh Patel",
                    amount=Decimal("100.00"),
                    transaction_type=TransactionType.PAYMENT,
                    transaction_date=datetime(2026, 12, 16, 12, 0, tzinfo=UTC),
                ),
                actor_id="owner-1",
            )
            bal_after_pay = await ledger_svc.get_customer_balance(
                shop_id=shop.id,
                customer_id=ramesh.id,
            )
            assert bal_after_pay.outstanding_balance == Decimal("140.00")

            # 5. Correction (₹240 credit -> ₹300 credit); original preserved + audit trail
            p4 = await conf_svc.create_pending(
                shop_id=shop.id,
                telegram_chat_id="shop-chat-1",
                proposed_action="correct_transaction",
                extracted_data={},
            )
            c4 = await conf_svc.confirm_pending(
                shop_id=shop.id,
                telegram_chat_id="shop-chat-1",
                confirmation_id=p4.id,
            )
            corrected_tx = await tx_svc.correct_transaction(
                shop_id=shop.id,
                confirmation=c4,
                target_transaction_id=tx1.id,
                new_amount=Decimal("300.00"),
                actor_id="owner-1",
            )
            orig_preserved = await tx_repo.get_by_id(shop_id=shop.id, transaction_id=tx1.id)
            assert orig_preserved is not None
            assert orig_preserved.status == TransactionStatus.CORRECTED
            assert orig_preserved.amount == Decimal("240.00")
            assert (
                len(await audit_repo.list_for_transaction(shop_id=shop.id, transaction_id=tx1.id))
                >= 2
            )

            bal_after_corr = await ledger_svc.get_customer_balance(
                shop_id=shop.id,
                customer_id=ramesh.id,
            )
            assert bal_after_corr.outstanding_balance == Decimal("200.00")

            # 6. Negotiated settlement of ₹200 remaining (₹150 paid + ₹50 waived) -> ₹0
            p5 = await conf_svc.create_pending(
                shop_id=shop.id,
                telegram_chat_id="shop-chat-1",
                proposed_action="record_settlement",
                extracted_data={},
            )
            c5 = await conf_svc.confirm_pending(
                shop_id=shop.id,
                telegram_chat_id="shop-chat-1",
                confirmation_id=p5.id,
            )
            await tx_svc.commit_settlement(
                shop_id=shop.id,
                confirmation=c5,
                customer_id=ramesh.id,
                settled_amount=Decimal("150.00"),
                waived_amount=Decimal("50.00"),
                actor_id="owner-1",
            )
            bal_after_settle = await ledger_svc.get_customer_balance(
                shop_id=shop.id,
                customer_id=ramesh.id,
            )
            assert bal_after_settle.outstanding_balance == Decimal("0.00")

            # 7. Reversal of corrected_tx (₹300 credit) -> preserves history + audit event
            p6 = await conf_svc.create_pending(
                shop_id=shop.id,
                telegram_chat_id="shop-chat-1",
                proposed_action="reverse_transaction",
                extracted_data={},
            )
            c6 = await conf_svc.confirm_pending(
                shop_id=shop.id,
                telegram_chat_id="shop-chat-1",
                confirmation_id=p6.id,
            )
            rev = await tx_svc.reverse_transaction(
                shop_id=shop.id,
                confirmation=c6,
                target_transaction_id=corrected_tx.id,
                actor_id="owner-1",
                reason="Mistakenly recorded",
            )
            assert rev.status == TransactionStatus.REVERSED
            assert (
                len(
                    await audit_repo.list_for_transaction(
                        shop_id=shop.id, transaction_id=corrected_tx.id
                    )
                )
                == 2
            )

            # 8. Daily & Monthly reports (cash 132, pay 100, settle pay 150, waiver 50)
            daily = await report_svc.get_daily_summary(
                shop_id=shop.id,
                target_date=date(2026, 12, 16),
            )
            assert daily.cash_sales == Decimal("132.00")
            assert daily.credit_sales == Decimal("0.00")
            assert daily.collections == Decimal("250.00")
            assert daily.settlement_waivers == Decimal("50.00")

            monthly = await report_svc.get_monthly_summary(
                shop_id=shop.id,
                year=2026,
                month=12,
            )
            assert monthly.total_sales == Decimal("132.00")
            assert monthly.collections == Decimal("250.00")

            # 9. Idempotency key returns existing record instead of duplicating
            dup_check = await tx_svc.commit_draft(
                shop_id=shop.id,
                confirmation=c2,
                draft=TransactionDraft(
                    customer_id=ramesh.id,
                    amount=Decimal("132.00"),
                    transaction_type=TransactionType.CASH_SALE,
                ),
                actor_id="owner-1",
            )
            assert dup_check.amount == Decimal("132.00")

            await session.commit()
    finally:
        await db.dispose()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_confirmation_expiry_cancellation_and_ambiguity_guards() -> None:
    """Confirmations must expire, cancel safely, prevent reuse, and reject ambiguous text 'haan'."""
    db = DatabaseManager(database_url="sqlite+aiosqlite:///:memory:")
    await db.create_all_tables()

    try:
        async with db.session() as session:
            shop_repo = SQLAlchemyShopRepository(session)
            conf_repo = SQLAlchemyConfirmationRepository(session)
            shop = await shop_repo.get_or_create_by_chat_id(
                telegram_chat_id="chat-guard",
                default_shop_name="Guard Shop",
            )
            conf_svc = ConfirmationService(confirmation_repository=conf_repo)

            # Expired confirmation rejected
            expired = await conf_svc.create_pending(
                shop_id=shop.id,
                telegram_chat_id="chat-guard",
                proposed_action="record_credit",
                extracted_data={"amount": "100"},
                ttl_seconds=1,
            )
            with pytest.raises(ConfirmationExpiredError):
                await conf_svc.confirm_pending(
                    shop_id=shop.id,
                    telegram_chat_id="chat-guard",
                    confirmation_id=expired.id,
                    now=datetime.now(UTC) + timedelta(seconds=10),
                )

            # Cancelled confirmation cannot be confirmed later
            p_cancel = await conf_svc.create_pending(
                shop_id=shop.id,
                telegram_chat_id="chat-guard",
                proposed_action="record_credit",
                extracted_data={"amount": "200"},
            )
            await conf_svc.cancel_pending(
                shop_id=shop.id,
                telegram_chat_id="chat-guard",
                confirmation_id=p_cancel.id,
            )
            with pytest.raises(ConfirmationRequiredError):
                await conf_svc.confirm_pending(
                    shop_id=shop.id,
                    telegram_chat_id="chat-guard",
                    confirmation_id=p_cancel.id,
                )

            # Multiple pending confirmations make plain-text 'haan' ambiguous
            await conf_svc.create_pending(
                shop_id=shop.id,
                telegram_chat_id="chat-guard",
                proposed_action="record_credit",
                extracted_data={"amount": "300"},
            )
            await conf_svc.create_pending(
                shop_id=shop.id,
                telegram_chat_id="chat-guard",
                proposed_action="record_credit",
                extracted_data={"amount": "400"},
            )
            with pytest.raises(AmbiguousEntityError):
                await conf_svc.confirm_single_from_text(
                    shop_id=shop.id,
                    telegram_chat_id="chat-guard",
                )

            # Missing confirmation raises EntityNotFoundError
            with pytest.raises(EntityNotFoundError):
                await conf_svc.confirm_pending(
                    shop_id=shop.id,
                    telegram_chat_id="chat-guard",
                    confirmation_id=uuid4(),
                )
    finally:
        await db.dispose()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_negative_or_zero_amount_rejected() -> None:
    """Zero or negative transaction amounts must raise ValidationError."""
    db = DatabaseManager(database_url="sqlite+aiosqlite:///:memory:")
    await db.create_all_tables()
    try:
        async with db.session() as session:
            shop_repo = SQLAlchemyShopRepository(session)
            tx_repo = SQLAlchemyTransactionRepository(session)
            shop = await shop_repo.get_or_create_by_chat_id(
                telegram_chat_id="chat-neg",
                default_shop_name="Neg Shop",
            )
            with pytest.raises(ValidationError):
                await tx_repo.create(
                    shop_id=shop.id,
                    customer_id=None,
                    transaction_type=TransactionType.CASH_SALE,
                    amount=Decimal("0.00"),
                    description=None,
                    items=None,
                    transaction_date=datetime.now(UTC),
                    created_by="owner",
                    source="test",
                )
    finally:
        await db.dispose()

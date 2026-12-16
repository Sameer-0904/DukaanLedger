"""Idempotent development seed script populating realistic shop data for Telegram testing.

Usage:
    .venv\\Scripts\\python.exe -m scripts.seed_dev_data --list-shops
    .venv\\Scripts\\python.exe -m scripts.seed_dev_data --chat-id <telegram_chat_id>
    .venv\\Scripts\\python.exe -m scripts.seed_dev_data             # uses sole registered shop
    .venv\\Scripts\\python.exe -m scripts.seed_dev_data --clean     # resets seeded dev shop data

Blocked automatically when ENVIRONMENT=production.
"""

import argparse
import asyncio
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, select

from app.config import Settings, get_settings
from app.database.connection import DatabaseManager, DatabaseProtocol
from app.database.models import (
    AuditLog,
    ConversationStateRecord,
    Customer,
    PendingConfirmation,
    ProcessedUpdate,
    Shop,
    Transaction,
)
from app.database.repositories import (
    SQLAlchemyAuditRepository,
    SQLAlchemyCustomerRepository,
    SQLAlchemyShopRepository,
    SQLAlchemyTransactionRepository,
)
from app.schemas.customer import CustomerBase
from app.schemas.transaction import TransactionType
from app.services.customer_service import CustomerService
from app.services.ledger_service import LedgerService


def _previous_month_midpoint(now: datetime) -> datetime:
    first_of_this_month = now.replace(day=1, hour=11, minute=0, second=0, microsecond=0)
    last_month_end = first_of_this_month - timedelta(days=1)
    return last_month_end.replace(day=min(15, last_month_end.day))


async def seed_shop_data(
    *,
    database: DatabaseProtocol,
    chat_id: str | None = None,
    shop_name: str = "Patel Kirana Store (Dev)",
    clean_first: bool = False,
    now: datetime | None = None,
) -> tuple[str, dict[str, Decimal]]:
    """Seed deterministic sample customers and transactions for a single dev shop."""
    ref_now = now or datetime.now(UTC)
    yesterday = ref_now - timedelta(days=1)
    two_days_ago = ref_now - timedelta(days=2)
    three_days_ago = ref_now - timedelta(days=3)
    five_days_ago = ref_now - timedelta(days=5)
    last_month = _previous_month_midpoint(ref_now)

    async with database.session() as session:
        shop_repo = SQLAlchemyShopRepository(session)

        if chat_id is None:
            shops = list((await session.execute(select(Shop))).scalars().all())
            if len(shops) == 1:
                target_chat_id = shops[0].telegram_chat_id
            elif len(shops) == 0:
                raise ValueError(
                    "No shops exist in the database yet. Send /start to your Telegram bot first "
                    "or pass --chat-id <telegram_chat_id>."
                )
            else:
                ids = ", ".join(s.telegram_chat_id for s in shops)
                raise ValueError(
                    f"Multiple shops exist ({ids}). Please specify --chat-id <telegram_chat_id>."
                )
        else:
            target_chat_id = chat_id.strip()

        shop = await shop_repo.get_or_create_by_chat_id(
            telegram_chat_id=target_chat_id,
            default_shop_name=shop_name,
        )

        if clean_first:
            await _clear_shop_records(session=session, shop_id=shop.id, chat_id=target_chat_id)
            shop = await shop_repo.get_or_create_by_chat_id(
                telegram_chat_id=target_chat_id,
                default_shop_name=shop_name,
            )

        cust_repo = SQLAlchemyCustomerRepository(session)
        tx_repo = SQLAlchemyTransactionRepository(session)
        audit_repo = SQLAlchemyAuditRepository(session)
        cust_svc = CustomerService(customer_repository=cust_repo)
        ledger_svc = LedgerService(
            transaction_repository=tx_repo,
            customer_repository=cust_repo,
        )

        async def _ensure_customer(name: str, phone: str | None) -> UUID:
            resolved = await cust_svc.resolve_customer(shop_id=shop.id, name=name)
            if resolved.status == "matched" and resolved.customer is not None:
                return resolved.customer.id
            created = await cust_svc.register_customer(
                shop_id=shop.id,
                customer=CustomerBase(customer_name=name, phone_number=phone),
            )
            return created.id

        ramesh_id = await _ensure_customer("Ramesh", "9825011111")
        rakesh_patel_id = await _ensure_customer("Rakesh Patel", "9825022222")
        kiran_patel_id = await _ensure_customer("Kiran Patel", "9825033333")
        await _ensure_customer("Dinesh Modi", "9825044444")
        mahesh_id = await _ensure_customer("Mahesh", "9825055555")
        suresh_id = await _ensure_customer("Suresh", "9825066666")
        harish_id = await _ensure_customer("Harish", "9825077777")
        meena_id = await _ensure_customer("Meena", "9825088888")
        vikram_id = await _ensure_customer("Vikram", "9825099999")

        seed_entries = [
            (
                "seed:ramesh:credit_240",
                ramesh_id,
                TransactionType.CREDIT_SALE,
                Decimal("240.00"),
                "3 kg chawal on udhaar",
                [{"name": "chawal", "quantity": 3, "unit": "kg", "amount": 240}],
                ref_now,
            ),
            (
                "seed:kiran:credit_500",
                kiran_patel_id,
                TransactionType.CREDIT_SALE,
                Decimal("500.00"),
                "5 kg tuvar dal",
                [{"name": "tuvar dal", "quantity": 5, "unit": "kg", "amount": 500}],
                two_days_ago,
            ),
            (
                "seed:kiran:payment_200",
                kiran_patel_id,
                TransactionType.PAYMENT,
                Decimal("200.00"),
                "Partial cash payment",
                None,
                yesterday,
            ),
            (
                "seed:mahesh:yesterday_380",
                mahesh_id,
                TransactionType.CREDIT_SALE,
                Decimal("380.00"),
                "2 liter tel (correction test target)",
                [{"name": "tel", "quantity": 2, "unit": "liter", "amount": 380}],
                yesterday,
            ),
            (
                "seed:suresh:today_500",
                suresh_id,
                TransactionType.CREDIT_SALE,
                Decimal("500.00"),
                "Grocery udhaar (reversal test target)",
                [{"name": "grocery", "quantity": 1, "unit": "lot", "amount": 500}],
                ref_now,
            ),
            (
                "seed:harish:credit_1200",
                harish_id,
                TransactionType.CREDIT_SALE,
                Decimal("1200.00"),
                "Monthly ration udhaar (settlement test target)",
                None,
                five_days_ago,
            ),
            (
                "seed:meena:credit_750",
                meena_id,
                TransactionType.CREDIT_SALE,
                Decimal("750.00"),
                "Atta and sugar udhaar",
                None,
                two_days_ago,
            ),
            (
                "seed:vikram:credit_1450",
                vikram_id,
                TransactionType.CREDIT_SALE,
                Decimal("1450.00"),
                "Kirana bulk udhaar",
                None,
                three_days_ago,
            ),
            (
                "seed:rakesh:last_month_credit_900",
                rakesh_patel_id,
                TransactionType.CREDIT_SALE,
                Decimal("900.00"),
                "Last month credit sale",
                None,
                last_month,
            ),
            (
                "seed:rakesh:last_month_payment_400",
                rakesh_patel_id,
                TransactionType.PAYMENT,
                Decimal("400.00"),
                "Last month payment",
                None,
                last_month + timedelta(days=2),
            ),
            (
                "seed:walkin:last_month_cash_350",
                None,
                TransactionType.CASH_SALE,
                Decimal("350.00"),
                "Last month walk-in cash sale",
                None,
                last_month + timedelta(days=1),
            ),
        ]

        for idemp_key, cust_id, tx_type, amt, desc, items, tx_dt in seed_entries:
            existing = await tx_repo.get_by_idempotency_key(
                shop_id=shop.id,
                idempotency_key=idemp_key,
            )
            if existing is not None:
                continue
            created_tx = await tx_repo.create(
                shop_id=shop.id,
                customer_id=cust_id,
                transaction_type=tx_type,
                amount=amt,
                description=desc,
                items=items,
                transaction_date=tx_dt,
                created_by="seed_dev_data",
                source="seed_script",
                idempotency_key=idemp_key,
            )
            await audit_repo.record_event(
                shop_id=shop.id,
                transaction_id=created_tx.id,
                action="seed_create",
                previous_data=None,
                new_data={
                    "id": str(created_tx.id),
                    "transaction_type": tx_type.value,
                    "amount": str(amt),
                },
                performed_by="seed_dev_data",
            )

        balances = await ledger_svc.get_all_outstanding_balances(shop_id=shop.id)
        balance_map = {b.customer_name: b.outstanding_balance for b in balances}
        await session.commit()
        return target_chat_id, balance_map


async def _clear_shop_records(*, session: object, shop_id: UUID, chat_id: str) -> None:
    from sqlalchemy.ext.asyncio import AsyncSession

    assert isinstance(session, AsyncSession)
    await session.execute(delete(AuditLog).where(AuditLog.shop_id == shop_id))
    await session.execute(delete(PendingConfirmation).where(PendingConfirmation.shop_id == shop_id))
    await session.execute(delete(Transaction).where(Transaction.shop_id == shop_id))
    await session.execute(delete(Customer).where(Customer.shop_id == shop_id))
    await session.execute(
        delete(ConversationStateRecord).where(ConversationStateRecord.shop_id == shop_id)
    )
    await session.execute(
        delete(ProcessedUpdate).where(ProcessedUpdate.telegram_chat_id == chat_id)
    )


async def _list_shops(database: DatabaseProtocol) -> list[tuple[str, str]]:
    async with database.session() as session:
        rows = (await session.execute(select(Shop))).scalars().all()
        return [(s.telegram_chat_id, s.shop_name) for s in rows]


async def _async_main(args: argparse.Namespace, settings: Settings) -> int:
    if settings.app_env == "production":
        print("Error: seed_dev_data cannot run when ENVIRONMENT=production.", file=sys.stderr)
        return 1
    if not settings.is_database_configured or settings.database_url is None:
        print("Error: DATABASE_URL is not configured in .env.", file=sys.stderr)
        return 1

    db = DatabaseManager(
        database_url=settings.database_url.get_secret_value(),
        echo=settings.db_echo,
    )
    try:
        if settings.database_url.get_secret_value().startswith("sqlite"):
            await db.create_all_tables()

        if args.list_shops:
            shops = await _list_shops(db)
            if not shops:
                print("No shops found yet. Send /start to your Telegram bot first.")
            else:
                print("Registered shops:")
                for cid, name in shops:
                    print(f"  - chat_id={cid} ({name})")
            return 0

        chat_id, balances = await seed_shop_data(
            database=db,
            chat_id=args.chat_id,
            clean_first=args.clean,
        )
        print(f"Seeded dev data for telegram_chat_id={chat_id}")
        print("\nCurrent outstanding balances:")
        for name, amount in balances.items():
            print(f"  - {name}: ₹{amount}")
        print("\nSuggested Telegram test messages:")
        print('  1. "Ramesh ka kitna baaki hai?"')
        print('  2. "Patel bhai na 300 rupiya udhaar lakhjo" (tests ambiguous customer)')
        print('  3. "Check if we have an account for Dineshbhai Modi"')
        print('  4. "Kal Mahesh bhai ke 380 wale tel ko 350 kar do" (tests correction)')
        print('  5. "Aaje Suresh bhai na 500 rupiya delete karjo" (tests reversal)')
        print('  6. "Harish bhai sathe 1200 no hisab 1000 ma patavi didho, 200 maaf" (settlement)')
        print('  7. "Pichhle mahine ka monthly summary batao" (tests monthly report)')
        return 0
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        await db.dispose()


def main() -> int:
    """CLI entrypoint for seeding development test data."""
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Seed realistic DukaanLedger dev data.")
    parser.add_argument("--chat-id", dest="chat_id", default=None, help="Target Telegram chat ID.")
    parser.add_argument(
        "--list-shops",
        action="store_true",
        help="List existing shops and their telegram_chat_id values.",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Clear existing records for the target dev shop before seeding.",
    )
    args = parser.parse_args()
    settings = get_settings()
    return asyncio.run(_async_main(args, settings))


if __name__ == "__main__":
    raise SystemExit(main())

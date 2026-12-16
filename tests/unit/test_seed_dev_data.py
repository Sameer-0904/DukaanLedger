"""Unit tests for the idempotent development data seed script."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.config import Settings
from app.database.connection import DatabaseManager
from app.database.repositories import SQLAlchemyCustomerRepository, SQLAlchemyShopRepository
from app.services.customer_service import CustomerService
from scripts.seed_dev_data import _async_main, seed_shop_data


@pytest.mark.unit
@pytest.mark.asyncio
async def test_seed_shop_data_is_idempotent_and_supports_clean_reset() -> None:
    """Running seed_shop_data multiple times must not duplicate customers or transactions."""
    db = DatabaseManager(database_url="sqlite+aiosqlite:///:memory:")
    await db.create_all_tables()
    fixed_now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)

    try:
        chat_id, balances_first = await seed_shop_data(
            database=db,
            chat_id="dev-chat-1",
            now=fixed_now,
        )
        assert chat_id == "dev-chat-1"
        assert balances_first["Ramesh"] == Decimal("240.00")
        assert balances_first["Kiran Patel"] == Decimal("300.00")
        assert balances_first["Rakesh Patel"] == Decimal("500.00")
        assert balances_first["Mahesh"] == Decimal("380.00")
        assert balances_first["Suresh"] == Decimal("500.00")
        assert balances_first["Harish"] == Decimal("1200.00")
        assert balances_first["Meena"] == Decimal("750.00")
        assert balances_first["Vikram"] == Decimal("1450.00")

        # Second run without --clean should keep identical balances (idempotent)
        _, balances_second = await seed_shop_data(
            database=db,
            chat_id=None,  # tests auto-discovery when sole shop exists
            now=fixed_now,
        )
        assert balances_second == balances_first

        # Ambiguity check for "Patel"
        async with db.session() as session:
            shop = await SQLAlchemyShopRepository(session).get_by_chat_id("dev-chat-1")
            assert shop is not None
            res = await CustomerService(
                customer_repository=SQLAlchemyCustomerRepository(session)
            ).resolve_customer(shop_id=shop.id, name="Patel bhai")
            assert res.status == "ambiguous"
            assert len(res.candidates or []) == 2

        # Clean reset run succeeds cleanly
        _, balances_clean = await seed_shop_data(
            database=db,
            chat_id="dev-chat-1",
            clean_first=True,
            now=fixed_now,
        )
        assert balances_clean == balances_first
    finally:
        await db.dispose()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_seed_script_blocks_production_environment() -> None:
    """CLI entrypoint must refuse to run when ENVIRONMENT=production."""
    import argparse

    prod_settings = Settings(
        _env_file=None,
        app_env="production",
        database_url="sqlite+aiosqlite:///:memory:",
    )
    args = argparse.Namespace(chat_id="prod-1", list_shops=False, clean=False)
    exit_code = await _async_main(args, prod_settings)
    assert exit_code == 1

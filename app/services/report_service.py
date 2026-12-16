"""Deterministic daily and monthly ledger reporting service."""

import calendar
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Protocol, runtime_checkable
from uuid import UUID

from app.database.repositories.base import TransactionRepositoryProtocol
from app.schemas.ledger import DailySummary, MonthlySummary
from app.schemas.transaction import TransactionRecord, TransactionStatus, TransactionType

IST_TIMEZONE = timezone(timedelta(hours=5, minutes=30))


def _aggregate_transactions(
    transactions: list[TransactionRecord],
) -> tuple[Decimal, Decimal, Decimal, Decimal, Decimal, Decimal, int]:
    cash_sales = Decimal("0.00")
    credit_sales = Decimal("0.00")
    collections = Decimal("0.00")
    settlement_waivers = Decimal("0.00")
    debit_adjustments = Decimal("0.00")
    count = 0

    for tx in transactions:
        if tx.status != TransactionStatus.ACTIVE:
            continue
        count += 1
        amount = Decimal(tx.amount)
        if tx.transaction_type == TransactionType.CASH_SALE:
            cash_sales += amount
        elif tx.transaction_type == TransactionType.CREDIT_SALE:
            credit_sales += amount
        elif tx.transaction_type == TransactionType.PAYMENT:
            collections += amount
        elif tx.transaction_type == TransactionType.SETTLEMENT:
            settlement_waivers += amount
        elif (
            tx.transaction_type == TransactionType.ADJUSTMENT
            and isinstance(tx.items, dict)
            and tx.items.get("direction") == "debit"
        ):
            debit_adjustments += amount

    total_sales = cash_sales + credit_sales
    return (
        total_sales.quantize(Decimal("0.01")),
        cash_sales.quantize(Decimal("0.01")),
        credit_sales.quantize(Decimal("0.01")),
        collections.quantize(Decimal("0.01")),
        settlement_waivers.quantize(Decimal("0.01")),
        debit_adjustments.quantize(Decimal("0.01")),
        count,
    )


@runtime_checkable
class ReportServiceProtocol(Protocol):
    """Protocol for generating deterministic shop financial summaries."""

    async def get_daily_summary(
        self,
        *,
        shop_id: UUID,
        target_date: date,
    ) -> DailySummary:
        """Compute daily sales, collections, and credit summary."""
        ...

    async def get_monthly_summary(
        self,
        *,
        shop_id: UUID,
        year: int,
        month: int,
    ) -> MonthlySummary:
        """Compute monthly sales, collections, and credit summary."""
        ...


class ReportService:
    """Service generating daily and monthly reports from persisted transactions."""

    def __init__(
        self,
        *,
        transaction_repository: TransactionRepositoryProtocol,
        tz: timezone = IST_TIMEZONE,
    ) -> None:
        self._transaction_repository = transaction_repository
        self._tz = tz

    async def get_daily_summary(
        self,
        *,
        shop_id: UUID,
        target_date: date,
    ) -> DailySummary:
        """Compute deterministic daily report for ``target_date``."""
        start_dt = datetime.combine(target_date, time.min, tzinfo=self._tz)
        end_dt = start_dt + timedelta(days=1)
        transactions = await self._transaction_repository.list_for_shop(
            shop_id=shop_id,
            start_date=start_dt,
            end_date=end_dt,
            status=TransactionStatus.ACTIVE,
        )
        (
            total_sales,
            cash_sales,
            credit_sales,
            collections,
            settlement_waivers,
            debit_adjustments,
            count,
        ) = _aggregate_transactions(transactions)

        return DailySummary(
            shop_id=shop_id,
            summary_date=target_date,
            total_sales=total_sales,
            cash_sales=cash_sales,
            credit_sales=credit_sales,
            collections=collections,
            settlement_waivers=settlement_waivers,
            debit_adjustments=debit_adjustments,
            transaction_count=count,
            currency="INR",
        )

    async def get_monthly_summary(
        self,
        *,
        shop_id: UUID,
        year: int,
        month: int,
    ) -> MonthlySummary:
        """Compute deterministic monthly report for ``(year, month)``."""
        last_day = calendar.monthrange(year, month)[1]
        start_date = date(year, month, 1)
        end_date = date(year, month, last_day)

        start_dt = datetime.combine(start_date, time.min, tzinfo=self._tz)
        end_dt = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=self._tz)

        transactions = await self._transaction_repository.list_for_shop(
            shop_id=shop_id,
            start_date=start_dt,
            end_date=end_dt,
            status=TransactionStatus.ACTIVE,
        )
        (
            total_sales,
            cash_sales,
            credit_sales,
            collections,
            settlement_waivers,
            debit_adjustments,
            count,
        ) = _aggregate_transactions(transactions)

        return MonthlySummary(
            shop_id=shop_id,
            year=year,
            month=month,
            start_date=start_date,
            end_date=end_date,
            total_sales=total_sales,
            cash_sales=cash_sales,
            credit_sales=credit_sales,
            collections=collections,
            settlement_waivers=settlement_waivers,
            debit_adjustments=debit_adjustments,
            transaction_count=count,
            currency="INR",
        )

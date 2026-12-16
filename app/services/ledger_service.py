"""Deterministic ledger balance and transaction history service."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Protocol, runtime_checkable
from uuid import UUID

from app.core.exceptions import EntityNotFoundError
from app.database.repositories.base import (
    CustomerRepositoryProtocol,
    TransactionRepositoryProtocol,
)
from app.schemas.ledger import CustomerBalance, LedgerEntry
from app.schemas.transaction import TransactionRecord, TransactionStatus, TransactionType


def compute_balance_from_transactions(
    *,
    customer_id: UUID,
    customer_name: str,
    transactions: list[TransactionRecord],
    as_of: datetime | None = None,
) -> CustomerBalance:
    """Compute customer outstanding balance deterministically using Decimal arithmetic.

    Formula:
        Outstanding balance = Total credit sales
                            - Total payments
                            - Applicable settlement reductions
                            + Applicable debit adjustments

    Cash sales and non-active (corrected/reversed) entries are excluded.
    """
    total_credit_sales = Decimal("0.00")
    total_payments = Decimal("0.00")
    total_settlement_reductions = Decimal("0.00")
    total_debit_adjustments = Decimal("0.00")

    for tx in transactions:
        if tx.status != TransactionStatus.ACTIVE:
            continue
        amount = Decimal(tx.amount)
        if tx.transaction_type == TransactionType.CREDIT_SALE:
            total_credit_sales += amount
        elif tx.transaction_type == TransactionType.PAYMENT:
            total_payments += amount
        elif tx.transaction_type == TransactionType.SETTLEMENT:
            total_settlement_reductions += amount
        elif tx.transaction_type == TransactionType.ADJUSTMENT and _is_debit_adjustment(tx):
            total_debit_adjustments += amount

    outstanding = (
        total_credit_sales - total_payments - total_settlement_reductions + total_debit_adjustments
    )

    return CustomerBalance(
        customer_id=customer_id,
        customer_name=customer_name,
        total_credit_sales=total_credit_sales.quantize(Decimal("0.01")),
        total_payments=total_payments.quantize(Decimal("0.01")),
        total_settlement_reductions=total_settlement_reductions.quantize(Decimal("0.01")),
        total_debit_adjustments=total_debit_adjustments.quantize(Decimal("0.01")),
        outstanding_balance=outstanding.quantize(Decimal("0.01")),
        currency="INR",
        as_of=as_of or datetime.now(UTC),
    )


def _is_debit_adjustment(tx: TransactionRecord) -> bool:
    if isinstance(tx.items, dict):
        return tx.items.get("direction") == "debit"
    return False


@runtime_checkable
class LedgerServiceProtocol(Protocol):
    """Protocol for answering balance and history queries from database records."""

    async def get_customer_balance(
        self,
        *,
        shop_id: UUID,
        customer_id: UUID,
    ) -> CustomerBalance:
        """Compute a customer's current outstanding balance from persisted records."""
        ...

    async def get_all_outstanding_balances(self, *, shop_id: UUID) -> list[CustomerBalance]:
        """Return balances for all customers in `shop_id` with non-zero balance."""
        ...

    async def get_customer_history(
        self,
        *,
        shop_id: UUID,
        customer_id: UUID,
        include_inactive: bool = False,
        limit: int = 20,
    ) -> list[LedgerEntry]:
        """Retrieve transaction history for a customer."""
        ...


class LedgerService:
    """Read-only ledger service computing balances from valid database entries."""

    def __init__(
        self,
        *,
        transaction_repository: TransactionRepositoryProtocol,
        customer_repository: CustomerRepositoryProtocol,
    ) -> None:
        self._transaction_repository = transaction_repository
        self._customer_repository = customer_repository

    async def get_customer_balance(
        self,
        *,
        shop_id: UUID,
        customer_id: UUID,
    ) -> CustomerBalance:
        """Compute deterministic balance for a customer within `shop_id`."""
        customer = await self._customer_repository.get_by_id(
            shop_id=shop_id,
            customer_id=customer_id,
        )
        if customer is None:
            raise EntityNotFoundError(f"Customer {customer_id} not found for this shop.")

        transactions = await self._transaction_repository.list_for_customer(
            shop_id=shop_id,
            customer_id=customer_id,
            include_inactive=False,
            limit=10_000,
        )
        return compute_balance_from_transactions(
            customer_id=customer.id,
            customer_name=customer.customer_name,
            transactions=transactions,
        )

    async def get_all_outstanding_balances(self, *, shop_id: UUID) -> list[CustomerBalance]:
        """Compute outstanding balances across all customers belonging to `shop_id`."""
        customers = await self._customer_repository.list_for_shop(shop_id=shop_id)
        active_txs = await self._transaction_repository.list_for_shop(
            shop_id=shop_id,
            status=TransactionStatus.ACTIVE,
        )

        tx_by_customer: dict[UUID, list[TransactionRecord]] = {}
        for tx in active_txs:
            if tx.customer_id is not None:
                tx_by_customer.setdefault(tx.customer_id, []).append(tx)

        balances: list[CustomerBalance] = []
        for customer in customers:
            balance = compute_balance_from_transactions(
                customer_id=customer.id,
                customer_name=customer.customer_name,
                transactions=tx_by_customer.get(customer.id, []),
            )
            if balance.outstanding_balance != Decimal("0.00"):
                balances.append(balance)

        balances.sort(key=lambda item: item.outstanding_balance, reverse=True)
        return balances

    async def get_customer_history(
        self,
        *,
        shop_id: UUID,
        customer_id: UUID,
        include_inactive: bool = False,
        limit: int = 20,
    ) -> list[LedgerEntry]:
        """Return chronological transaction history for a customer."""
        customer = await self._customer_repository.get_by_id(
            shop_id=shop_id,
            customer_id=customer_id,
        )
        if customer is None:
            raise EntityNotFoundError(f"Customer {customer_id} not found for this shop.")

        records = await self._transaction_repository.list_for_customer(
            shop_id=shop_id,
            customer_id=customer_id,
            include_inactive=include_inactive,
            limit=limit,
        )
        return [
            LedgerEntry(
                transaction_id=rec.id,
                transaction_type=rec.transaction_type,
                amount=rec.amount,
                description=rec.description,
                items=rec.items,
                status=rec.status,
                transaction_date=rec.transaction_date,
                created_at=rec.created_at,
            )
            for rec in records
        ]

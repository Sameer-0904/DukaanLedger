"""SQLAlchemy repository for shop-isolated financial transactions."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DuplicateUpdateError, EntityNotFoundError, ValidationError
from app.database.models import Transaction
from app.schemas.transaction import TransactionRecord, TransactionStatus, TransactionType


class SQLAlchemyTransactionRepository:
    """Repository managing append-only transactions with strict shop isolation."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        shop_id: UUID,
        customer_id: UUID | None,
        transaction_type: TransactionType,
        amount: Decimal,
        description: str | None,
        items: dict[str, Any] | list[dict[str, Any]] | None,
        transaction_date: datetime,
        created_by: str,
        source: str,
        idempotency_key: str | None = None,
        status: TransactionStatus = TransactionStatus.ACTIVE,
    ) -> TransactionRecord:
        """Insert a validated positive-amount transaction record."""
        if amount <= Decimal("0"):
            raise ValidationError("Transaction amount must be greater than zero.")

        record = Transaction(
            shop_id=shop_id,
            customer_id=customer_id,
            transaction_type=transaction_type.value,
            amount=amount,
            description=description,
            items=items,
            transaction_date=transaction_date,
            status=status.value,
            created_by=created_by,
            source=source,
            idempotency_key=idempotency_key,
        )
        self._session.add(record)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            if idempotency_key is not None:
                raise DuplicateUpdateError(
                    f"Duplicate transaction prevented for idempotency key '{idempotency_key}'."
                ) from exc
            raise
        await self._session.refresh(record)
        return TransactionRecord.model_validate(record)

    async def get_by_id(
        self,
        *,
        shop_id: UUID,
        transaction_id: UUID,
    ) -> TransactionRecord | None:
        """Fetch a single transaction strictly scoped to `shop_id`."""
        stmt = select(Transaction).where(
            Transaction.id == transaction_id,
            Transaction.shop_id == shop_id,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return TransactionRecord.model_validate(row) if row is not None else None

    async def get_by_idempotency_key(
        self,
        *,
        shop_id: UUID,
        idempotency_key: str,
    ) -> TransactionRecord | None:
        """Fetch an existing transaction matching `(shop_id, idempotency_key)`."""
        stmt = select(Transaction).where(
            Transaction.shop_id == shop_id,
            Transaction.idempotency_key == idempotency_key,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return TransactionRecord.model_validate(row) if row is not None else None

    async def list_for_customer(
        self,
        *,
        shop_id: UUID,
        customer_id: UUID,
        include_inactive: bool = True,
        limit: int = 50,
    ) -> list[TransactionRecord]:
        """List chronological transactions for a customer within `shop_id`."""
        stmt = select(Transaction).where(
            Transaction.shop_id == shop_id,
            Transaction.customer_id == customer_id,
        )
        if not include_inactive:
            stmt = stmt.where(Transaction.status == TransactionStatus.ACTIVE.value)
        stmt = stmt.order_by(
            Transaction.transaction_date.desc(), Transaction.created_at.desc()
        ).limit(limit)
        rows = (await self._session.execute(stmt)).scalars().all()
        return [TransactionRecord.model_validate(row) for row in rows]

    async def list_for_shop(
        self,
        *,
        shop_id: UUID,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        status: TransactionStatus | None = TransactionStatus.ACTIVE,
    ) -> list[TransactionRecord]:
        """List shop transactions filtered optionally by date window and status."""
        stmt = select(Transaction).where(Transaction.shop_id == shop_id)
        if status is not None:
            stmt = stmt.where(Transaction.status == status.value)
        if start_date is not None:
            stmt = stmt.where(Transaction.transaction_date >= start_date)
        if end_date is not None:
            stmt = stmt.where(Transaction.transaction_date < end_date)
        stmt = stmt.order_by(Transaction.transaction_date.desc(), Transaction.created_at.desc())
        rows = (await self._session.execute(stmt)).scalars().all()
        return [TransactionRecord.model_validate(row) for row in rows]

    async def update_status(
        self,
        *,
        shop_id: UUID,
        transaction_id: UUID,
        new_status: TransactionStatus,
    ) -> TransactionRecord:
        """Transition a transaction's status (`active` -> `corrected` / `reversed`)."""
        stmt = select(Transaction).where(
            Transaction.id == transaction_id,
            Transaction.shop_id == shop_id,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        if row is None:
            raise EntityNotFoundError(f"Transaction {transaction_id} not found for shop.")
        row.status = new_status.value
        await self._session.flush()
        await self._session.refresh(row)
        return TransactionRecord.model_validate(row)

"""SQLAlchemy repository for persistent pending confirmations."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import PendingConfirmation
from app.schemas.conversation import ConfirmationStatus, PendingConfirmationRecord


class SQLAlchemyConfirmationRepository:
    """Repository managing durable pending confirmation gates."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        shop_id: UUID,
        telegram_chat_id: str,
        proposed_action: str,
        extracted_data: dict[str, Any],
        expires_at: datetime,
    ) -> PendingConfirmationRecord:
        """Store a new pending confirmation awaiting shopkeeper action."""
        record = PendingConfirmation(
            shop_id=shop_id,
            telegram_chat_id=telegram_chat_id,
            proposed_action=proposed_action,
            extracted_data=extracted_data,
            status=ConfirmationStatus.PENDING.value,
            expires_at=expires_at,
        )
        self._session.add(record)
        await self._session.flush()
        await self._session.refresh(record)
        return PendingConfirmationRecord.model_validate(record)

    async def get_by_id(
        self,
        *,
        shop_id: UUID,
        confirmation_id: UUID,
    ) -> PendingConfirmationRecord | None:
        """Fetch a confirmation record scoped to `shop_id`."""
        stmt = select(PendingConfirmation).where(
            PendingConfirmation.id == confirmation_id,
            PendingConfirmation.shop_id == shop_id,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return PendingConfirmationRecord.model_validate(row) if row is not None else None

    async def list_pending_for_chat(
        self,
        *,
        shop_id: UUID,
        telegram_chat_id: str,
        now: datetime,
    ) -> list[PendingConfirmationRecord]:
        """List non-expired pending confirmations for a chat ordered newest first."""
        stmt = (
            select(PendingConfirmation)
            .where(
                PendingConfirmation.shop_id == shop_id,
                PendingConfirmation.telegram_chat_id == telegram_chat_id,
                PendingConfirmation.status == ConfirmationStatus.PENDING.value,
                PendingConfirmation.expires_at > now,
            )
            .order_by(PendingConfirmation.created_at.desc())
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [PendingConfirmationRecord.model_validate(row) for row in rows]

    async def claim_pending(
        self,
        *,
        shop_id: UUID,
        confirmation_id: UUID,
        target_status: ConfirmationStatus,
        now: datetime,
    ) -> PendingConfirmationRecord | None:
        """Atomically transition a pending confirmation if active and unexpired."""
        stmt = (
            update(PendingConfirmation)
            .where(
                PendingConfirmation.id == confirmation_id,
                PendingConfirmation.shop_id == shop_id,
                PendingConfirmation.status == ConfirmationStatus.PENDING.value,
                PendingConfirmation.expires_at > now,
            )
            .values(status=target_status.value)
        )
        result = await self._session.execute(stmt)
        if result.rowcount != 1:
            return None
        return await self.get_by_id(shop_id=shop_id, confirmation_id=confirmation_id)

    async def expire_stale(
        self,
        *,
        shop_id: UUID,
        telegram_chat_id: str,
        now: datetime,
    ) -> int:
        """Mark expired pending rows as `expired` and return count."""
        stmt = (
            update(PendingConfirmation)
            .where(
                PendingConfirmation.shop_id == shop_id,
                PendingConfirmation.telegram_chat_id == telegram_chat_id,
                PendingConfirmation.status == ConfirmationStatus.PENDING.value,
                PendingConfirmation.expires_at <= now,
            )
            .values(status=ConfirmationStatus.EXPIRED.value)
        )
        result = await self._session.execute(stmt)
        return int(result.rowcount or 0)

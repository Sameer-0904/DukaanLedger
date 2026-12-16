"""SQLAlchemy repositories for append-only audit logs and update deduplication."""

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import AuditLog, ConversationStateRecord, ProcessedUpdate


class SQLAlchemyAuditRepository:
    """Repository recording immutable audit trails for financial mutations."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record_event(
        self,
        *,
        shop_id: UUID,
        transaction_id: UUID,
        action: str,
        previous_data: dict[str, Any] | None,
        new_data: dict[str, Any] | None,
        performed_by: str,
    ) -> AuditLog:
        """Append an audit trail entry for a transaction."""
        entry = AuditLog(
            shop_id=shop_id,
            transaction_id=transaction_id,
            action=action,
            previous_data=previous_data,
            new_data=new_data,
            performed_by=performed_by,
        )
        self._session.add(entry)
        await self._session.flush()
        await self._session.refresh(entry)
        return entry

    async def list_for_transaction(
        self,
        *,
        shop_id: UUID,
        transaction_id: UUID,
    ) -> list[AuditLog]:
        """List audit log records for a transaction within `shop_id`."""
        stmt = (
            select(AuditLog)
            .where(
                AuditLog.shop_id == shop_id,
                AuditLog.transaction_id == transaction_id,
            )
            .order_by(AuditLog.performed_at.asc())
        )
        return list((await self._session.execute(stmt)).scalars().all())


class SQLAlchemyUpdateRepository:
    """Repository tracking processed Telegram updates and persisted workflow context."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def claim_update(self, *, update_id: str, telegram_chat_id: str) -> bool:
        """Claim a Telegram update ID idempotently.

        Returns True when claimed for the first time, False if already processed.
        """
        existing = (
            await self._session.execute(
                select(ProcessedUpdate).where(ProcessedUpdate.update_id == update_id)
            )
        ).scalar_one_or_none()
        if existing is not None:
            return False

        self._session.add(ProcessedUpdate(update_id=update_id, telegram_chat_id=telegram_chat_id))
        try:
            await self._session.flush()
            return True
        except IntegrityError:
            await self._session.rollback()
            return False

    async def get_conversation_state(
        self,
        *,
        shop_id: UUID,
        telegram_chat_id: str,
    ) -> dict[str, Any]:
        """Retrieve persisted conversation state payload for a chat."""
        stmt = select(ConversationStateRecord).where(
            ConversationStateRecord.shop_id == shop_id,
            ConversationStateRecord.telegram_chat_id == telegram_chat_id,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return dict(row.state_payload) if row is not None else {}

    async def save_conversation_state(
        self,
        *,
        shop_id: UUID,
        telegram_chat_id: str,
        state_payload: dict[str, Any],
    ) -> None:
        """Persist updated conversation state payload for restart resilience."""
        stmt = select(ConversationStateRecord).where(
            ConversationStateRecord.shop_id == shop_id,
            ConversationStateRecord.telegram_chat_id == telegram_chat_id,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        if row is None:
            row = ConversationStateRecord(
                shop_id=shop_id,
                telegram_chat_id=telegram_chat_id,
                state_payload=state_payload,
            )
            self._session.add(row)
        else:
            row.state_payload = state_payload
        await self._session.flush()

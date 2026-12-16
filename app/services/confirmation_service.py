"""Confirmation gate service managing durable pending actions."""

from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from app.core.exceptions import (
    AmbiguousEntityError,
    ConfirmationExpiredError,
    ConfirmationRequiredError,
    EntityNotFoundError,
)
from app.database.repositories.base import ConfirmationRepositoryProtocol
from app.schemas.conversation import ConfirmationStatus, PendingConfirmationRecord


def _ensure_aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


@runtime_checkable
class ConfirmationServiceProtocol(Protocol):
    """Protocol managing pending drafts and explicit shopkeeper confirmations."""

    async def create_pending(
        self,
        *,
        shop_id: UUID,
        telegram_chat_id: str,
        proposed_action: str,
        extracted_data: dict[str, Any],
        ttl_seconds: int = 300,
    ) -> PendingConfirmationRecord:
        """Persist a new unconfirmed action awaiting explicit confirmation."""
        ...

    async def list_active_pending(
        self,
        *,
        shop_id: UUID,
        telegram_chat_id: str,
        now: datetime | None = None,
    ) -> list[PendingConfirmationRecord]:
        """Expire stale records and return currently active pending actions."""
        ...

    async def confirm_pending(
        self,
        *,
        shop_id: UUID,
        telegram_chat_id: str,
        confirmation_id: UUID,
        now: datetime | None = None,
    ) -> PendingConfirmationRecord:
        """Atomically confirm a specific pending action."""
        ...

    async def confirm_single_from_text(
        self,
        *,
        shop_id: UUID,
        telegram_chat_id: str,
        now: datetime | None = None,
    ) -> PendingConfirmationRecord:
        """Confirm via text reply ONLY when exactly one active pending action exists."""
        ...

    async def cancel_pending(
        self,
        *,
        shop_id: UUID,
        telegram_chat_id: str,
        confirmation_id: UUID | None = None,
        now: datetime | None = None,
    ) -> PendingConfirmationRecord:
        """Cancel a specific pending action or the sole active pending action."""
        ...


class ConfirmationService:
    """Durable confirmation gate enforcing explicit shopkeeper approval before writes."""

    def __init__(self, *, confirmation_repository: ConfirmationRepositoryProtocol) -> None:
        self._confirmation_repository = confirmation_repository

    async def create_pending(
        self,
        *,
        shop_id: UUID,
        telegram_chat_id: str,
        proposed_action: str,
        extracted_data: dict[str, Any],
        ttl_seconds: int = 300,
    ) -> PendingConfirmationRecord:
        """Create and persist a pending confirmation with an explicit TTL."""
        expires_at = datetime.now(UTC) + timedelta(seconds=ttl_seconds)
        return await self._confirmation_repository.create(
            shop_id=shop_id,
            telegram_chat_id=telegram_chat_id,
            proposed_action=proposed_action,
            extracted_data=extracted_data,
            expires_at=expires_at,
        )

    async def list_active_pending(
        self,
        *,
        shop_id: UUID,
        telegram_chat_id: str,
        now: datetime | None = None,
    ) -> list[PendingConfirmationRecord]:
        """Expire stale rows first, then return active pending confirmations."""
        current_time = now or datetime.now(UTC)
        await self._confirmation_repository.expire_stale(
            shop_id=shop_id,
            telegram_chat_id=telegram_chat_id,
            now=current_time,
        )
        return await self._confirmation_repository.list_pending_for_chat(
            shop_id=shop_id,
            telegram_chat_id=telegram_chat_id,
            now=current_time,
        )

    async def confirm_pending(
        self,
        *,
        shop_id: UUID,
        telegram_chat_id: str,
        confirmation_id: UUID,
        now: datetime | None = None,
    ) -> PendingConfirmationRecord:
        """Claim and confirm a specific pending action, rejecting stale/duplicate confirmations."""
        current_time = now or datetime.now(UTC)
        existing = await self._confirmation_repository.get_by_id(
            shop_id=shop_id,
            confirmation_id=confirmation_id,
        )
        if existing is None or existing.telegram_chat_id != telegram_chat_id:
            raise EntityNotFoundError("No matching pending confirmation found.")

        if existing.status == ConfirmationStatus.EXPIRED or _ensure_aware(
            existing.expires_at
        ) <= _ensure_aware(current_time):
            await self._confirmation_repository.expire_stale(
                shop_id=shop_id,
                telegram_chat_id=telegram_chat_id,
                now=current_time,
            )
            raise ConfirmationExpiredError(
                "This confirmation has expired. Please repeat your entry."
            )

        if existing.status != ConfirmationStatus.PENDING:
            raise ConfirmationRequiredError(
                f"Confirmation has already been {existing.status.value} and cannot be reused."
            )

        claimed = await self._confirmation_repository.claim_pending(
            shop_id=shop_id,
            confirmation_id=confirmation_id,
            target_status=ConfirmationStatus.CONFIRMED,
            now=current_time,
        )
        if claimed is None:
            raise ConfirmationRequiredError(
                "Confirmation could not be claimed; it is no longer pending."
            )
        return claimed

    async def confirm_single_from_text(
        self,
        *,
        shop_id: UUID,
        telegram_chat_id: str,
        now: datetime | None = None,
    ) -> PendingConfirmationRecord:
        """Confirm via plain text (`haan`/`yes`) only if unambiguous (1 pending action)."""
        current_time = now or datetime.now(UTC)
        active = await self.list_active_pending(
            shop_id=shop_id,
            telegram_chat_id=telegram_chat_id,
            now=current_time,
        )
        if not active:
            raise EntityNotFoundError("There is no pending transaction awaiting confirmation.")
        if len(active) > 1:
            raise AmbiguousEntityError(
                "Multiple pending actions exist. Please tap the Confirm button "
                "on the specific item."
            )
        return await self.confirm_pending(
            shop_id=shop_id,
            telegram_chat_id=telegram_chat_id,
            confirmation_id=active[0].id,
            now=current_time,
        )

    async def cancel_pending(
        self,
        *,
        shop_id: UUID,
        telegram_chat_id: str,
        confirmation_id: UUID | None = None,
        now: datetime | None = None,
    ) -> PendingConfirmationRecord:
        """Cancel a specific pending action or the latest active pending action."""
        current_time = now or datetime.now(UTC)
        target_id = confirmation_id
        if target_id is None:
            active = await self.list_active_pending(
                shop_id=shop_id,
                telegram_chat_id=telegram_chat_id,
                now=current_time,
            )
            if not active:
                raise EntityNotFoundError("There is no pending action to cancel.")
            if len(active) > 1:
                raise AmbiguousEntityError(
                    "Multiple pending actions exist. Please tap Cancel on the specific item."
                )
            target_id = active[0].id

        existing = await self._confirmation_repository.get_by_id(
            shop_id=shop_id,
            confirmation_id=target_id,
        )
        if existing is None or existing.telegram_chat_id != telegram_chat_id:
            raise EntityNotFoundError("Pending action not found.")
        if existing.status != ConfirmationStatus.PENDING:
            raise ConfirmationRequiredError(
                f"Action is already {existing.status.value} and cannot be cancelled."
            )

        cancelled = await self._confirmation_repository.claim_pending(
            shop_id=shop_id,
            confirmation_id=target_id,
            target_status=ConfirmationStatus.CANCELLED,
            now=current_time,
        )
        if cancelled is None:
            raise ConfirmationRequiredError("Action is no longer pending.")
        return cancelled

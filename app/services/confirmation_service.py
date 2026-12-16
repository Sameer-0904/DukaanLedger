"""Confirmation gate service enforcing explicit approval before ledger writes."""

from typing import Protocol, runtime_checkable
from uuid import UUID

from app.schemas.conversation import ConfirmationStatus
from app.schemas.transaction import TransactionConfirmation, TransactionDraft


@runtime_checkable
class ConfirmationServiceProtocol(Protocol):
    """Protocol managing pending drafts and explicit shopkeeper confirmations."""

    async def create_pending_confirmation(
        self,
        *,
        chat_id: str,
        draft: TransactionDraft,
    ) -> UUID:
        """Store an unconfirmed draft and return a pending confirmation ID."""
        ...

    async def confirm_draft(self, confirmation: TransactionConfirmation) -> TransactionDraft:
        """Verify explicit confirmation and return the approved draft."""
        ...

    async def reject_draft(self, *, draft_id: UUID, actor_id: str) -> ConfirmationStatus:
        """Mark a pending draft as rejected without persisting a transaction."""
        ...


class ConfirmationService:
    """Placeholder confirmation service acting as the safety gate before DB writes."""

    async def create_pending_confirmation(
        self,
        *,
        chat_id: str,
        draft: TransactionDraft,
    ) -> UUID:
        """Placeholder for creating a pending draft confirmation."""
        raise NotImplementedError("Confirmation creation is not yet implemented.")

    async def confirm_draft(self, confirmation: TransactionConfirmation) -> TransactionDraft:
        """Placeholder for validating explicit shopkeeper confirmation."""
        raise NotImplementedError("Draft confirmation is not yet implemented.")

    async def reject_draft(self, *, draft_id: UUID, actor_id: str) -> ConfirmationStatus:
        """Placeholder for rejecting a pending draft."""
        raise NotImplementedError("Draft rejection is not yet implemented.")

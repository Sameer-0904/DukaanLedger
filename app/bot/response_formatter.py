"""Multilingual response formatting interface for readbacks and confirmations."""

from typing import Protocol, runtime_checkable

from app.schemas.ledger import CustomerBalance
from app.schemas.transaction import TransactionDraft


@runtime_checkable
class ResponseFormatterProtocol(Protocol):
    """Protocol for rendering shopkeeper-friendly multilingual messages."""

    def format_confirmation_readback(
        self,
        *,
        draft: TransactionDraft,
        language: str | None = None,
    ) -> str:
        """Format a human-readable confirmation prompt for a draft transaction."""
        ...

    def format_balance_response(
        self,
        *,
        balance: CustomerBalance,
        language: str | None = None,
    ) -> str:
        """Format a customer balance summary response."""
        ...


class ResponseFormatter:
    """Placeholder formatter for Gujarati, Hindi, English, and mixed responses."""

    def format_confirmation_readback(
        self,
        *,
        draft: TransactionDraft,
        language: str | None = None,
    ) -> str:
        """Placeholder for confirmation readback formatting."""
        raise NotImplementedError("Confirmation readback formatting is not yet implemented.")

    def format_balance_response(
        self,
        *,
        balance: CustomerBalance,
        language: str | None = None,
    ) -> str:
        """Placeholder for ledger balance formatting."""
        raise NotImplementedError("Balance response formatting is not yet implemented.")

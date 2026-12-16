"""Transaction execution service separated from AI extraction."""

from typing import Protocol, runtime_checkable
from uuid import UUID

from app.core.exceptions import ConfirmationRequiredError
from app.database.repositories.base import TransactionRepositoryProtocol
from app.schemas.transaction import TransactionConfirmation, TransactionRecord
from app.services.confirmation_service import ConfirmationServiceProtocol


@runtime_checkable
class TransactionServiceProtocol(Protocol):
    """Protocol for committing confirmed udhaar transactions."""

    async def commit_confirmed_transaction(
        self,
        *,
        customer_id: UUID,
        confirmation: TransactionConfirmation,
    ) -> TransactionRecord:
        """Persist a transaction only when explicitly confirmed."""
        ...


class TransactionService:
    """Placeholder transaction service guarded by explicit confirmation."""

    def __init__(
        self,
        *,
        transaction_repository: TransactionRepositoryProtocol,
        confirmation_service: ConfirmationServiceProtocol,
    ) -> None:
        self._transaction_repository = transaction_repository
        self._confirmation_service = confirmation_service

    async def commit_confirmed_transaction(
        self,
        *,
        customer_id: UUID,
        confirmation: TransactionConfirmation,
    ) -> TransactionRecord:
        """Commit a transaction after validating explicit confirmation."""
        if not confirmation.confirmed:
            raise ConfirmationRequiredError(
                "Transaction cannot be committed without explicit shopkeeper confirmation."
            )
        raise NotImplementedError("Transaction commit is not yet implemented.")

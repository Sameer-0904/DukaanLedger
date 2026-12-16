"""Ledger query and balance calculation service interface."""

from typing import Protocol, runtime_checkable
from uuid import UUID

from app.database.repositories.base import CustomerRepositoryProtocol, LedgerRepositoryProtocol
from app.schemas.ledger import CustomerBalance, LedgerEntry


@runtime_checkable
class LedgerServiceProtocol(Protocol):
    """Protocol for answering balance and history queries."""

    async def get_customer_balance(self, customer_id: UUID) -> CustomerBalance:
        """Compute or retrieve a customer's current outstanding balance."""
        ...

    async def get_customer_history(
        self,
        customer_id: UUID,
        *,
        limit: int = 20,
    ) -> list[LedgerEntry]:
        """Retrieve recent ledger transactions for a customer."""
        ...


class LedgerService:
    """Placeholder ledger service backed by repository abstractions."""

    def __init__(
        self,
        *,
        ledger_repository: LedgerRepositoryProtocol,
        customer_repository: CustomerRepositoryProtocol,
    ) -> None:
        self._ledger_repository = ledger_repository
        self._customer_repository = customer_repository

    async def get_customer_balance(self, customer_id: UUID) -> CustomerBalance:
        """Placeholder for balance lookup."""
        raise NotImplementedError("Ledger balance lookup is not yet implemented.")

    async def get_customer_history(
        self,
        customer_id: UUID,
        *,
        limit: int = 20,
    ) -> list[LedgerEntry]:
        """Placeholder for ledger history lookup."""
        raise NotImplementedError("Ledger history lookup is not yet implemented.")

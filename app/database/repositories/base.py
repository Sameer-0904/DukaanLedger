"""Repository protocol interfaces isolating persistence from business services."""

from typing import Protocol, runtime_checkable
from uuid import UUID

from app.schemas.customer import CustomerBase, CustomerSummary
from app.schemas.ledger import CustomerBalance, LedgerEntry
from app.schemas.transaction import TransactionDraft, TransactionRecord


@runtime_checkable
class CustomerRepositoryProtocol(Protocol):
    """Data access interface for customer records."""

    async def get_by_id(self, customer_id: UUID) -> CustomerSummary | None:
        """Fetch a customer by unique ID."""
        ...

    async def find_by_name(self, name: str) -> list[CustomerSummary]:
        """Search customers by name."""
        ...

    async def create(self, customer: CustomerBase) -> CustomerSummary:
        """Persist a new customer record."""
        ...


@runtime_checkable
class TransactionRepositoryProtocol(Protocol):
    """Data access interface for confirmed ledger transactions."""

    async def create_confirmed(
        self,
        *,
        customer_id: UUID,
        draft: TransactionDraft,
    ) -> TransactionRecord:
        """Persist a transaction after explicit confirmation."""
        ...

    async def get_by_id(self, transaction_id: UUID) -> TransactionRecord | None:
        """Fetch a single committed transaction."""
        ...


@runtime_checkable
class LedgerRepositoryProtocol(Protocol):
    """Data access interface for computed balances and ledger history."""

    async def get_customer_balance(self, customer_id: UUID) -> CustomerBalance | None:
        """Retrieve current computed balance for a customer."""
        ...

    async def list_customer_entries(
        self,
        customer_id: UUID,
        *,
        limit: int = 20,
    ) -> list[LedgerEntry]:
        """Retrieve recent ledger history entries for a customer."""
        ...

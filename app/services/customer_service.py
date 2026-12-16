"""Customer management service interface decoupled from external channels."""

from typing import Protocol, runtime_checkable
from uuid import UUID

from app.database.repositories.base import CustomerRepositoryProtocol
from app.schemas.customer import CustomerBase, CustomerSummary


@runtime_checkable
class CustomerServiceProtocol(Protocol):
    """Protocol for customer lookup and creation operations."""

    async def resolve_customer(self, name: str) -> list[CustomerSummary]:
        """Find candidate customers matching a spoken or written name."""
        ...

    async def get_customer(self, customer_id: UUID) -> CustomerSummary:
        """Retrieve a customer by ID."""
        ...

    async def register_customer(self, customer: CustomerBase) -> CustomerSummary:
        """Create a new customer profile."""
        ...


class CustomerService:
    """Placeholder customer service delegating persistence to a repository."""

    def __init__(self, *, customer_repository: CustomerRepositoryProtocol) -> None:
        self._customer_repository = customer_repository

    async def resolve_customer(self, name: str) -> list[CustomerSummary]:
        """Placeholder for customer name resolution."""
        raise NotImplementedError("Customer resolution is not yet implemented.")

    async def get_customer(self, customer_id: UUID) -> CustomerSummary:
        """Placeholder for customer retrieval."""
        raise NotImplementedError("Customer retrieval is not yet implemented.")

    async def register_customer(self, customer: CustomerBase) -> CustomerSummary:
        """Placeholder for customer registration."""
        raise NotImplementedError("Customer registration is not yet implemented.")

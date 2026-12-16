"""Customer management service with shop isolation and ambiguity detection."""

from dataclasses import dataclass
from typing import Literal, Protocol, runtime_checkable
from uuid import UUID

from app.core.exceptions import EntityNotFoundError
from app.database.repositories.base import CustomerRepositoryProtocol
from app.schemas.customer import CustomerBase, CustomerSummary


@dataclass(frozen=True, slots=True)
class CustomerResolutionResult:
    """Result of resolving a spoken customer name inside a shop."""

    status: Literal["matched", "ambiguous", "not_found"]
    customer: CustomerSummary | None = None
    candidates: list[CustomerSummary] | None = None


@runtime_checkable
class CustomerServiceProtocol(Protocol):
    """Protocol for customer lookup, resolution, and creation."""

    async def resolve_customer(
        self,
        *,
        shop_id: UUID,
        name: str,
    ) -> CustomerResolutionResult:
        """Resolve a spoken customer name within a shop."""
        ...

    async def get_customer(self, *, shop_id: UUID, customer_id: UUID) -> CustomerSummary:
        """Retrieve a customer strictly scoped to `shop_id`."""
        ...

    async def register_customer(
        self,
        *,
        shop_id: UUID,
        customer: CustomerBase,
    ) -> CustomerSummary:
        """Create a new customer profile within `shop_id`."""
        ...

    async def list_customers(self, *, shop_id: UUID) -> list[CustomerSummary]:
        """List all customers for a shop."""
        ...


class CustomerService:
    """Service coordinating shop-scoped customer lookups and creation."""

    def __init__(self, *, customer_repository: CustomerRepositoryProtocol) -> None:
        self._customer_repository = customer_repository

    async def resolve_customer(
        self,
        *,
        shop_id: UUID,
        name: str,
    ) -> CustomerResolutionResult:
        """Match a customer name deterministically, flagging multiple matches as ambiguous."""
        matches = await self._customer_repository.search_matches(shop_id=shop_id, query=name)
        if not matches:
            return CustomerResolutionResult(status="not_found", candidates=[])
        if len(matches) == 1:
            return CustomerResolutionResult(
                status="matched", customer=matches[0], candidates=matches
            )
        return CustomerResolutionResult(status="ambiguous", candidates=matches)

    async def get_customer(self, *, shop_id: UUID, customer_id: UUID) -> CustomerSummary:
        """Return a customer within `shop_id` or raise EntityNotFoundError."""
        customer = await self._customer_repository.get_by_id(
            shop_id=shop_id,
            customer_id=customer_id,
        )
        if customer is None:
            raise EntityNotFoundError(f"Customer {customer_id} not found for this shop.")
        return customer

    async def register_customer(
        self,
        *,
        shop_id: UUID,
        customer: CustomerBase,
    ) -> CustomerSummary:
        """Create a new customer inside `shop_id`."""
        return await self._customer_repository.create(shop_id=shop_id, customer=customer)

    async def list_customers(self, *, shop_id: UUID) -> list[CustomerSummary]:
        """Return all customers registered in `shop_id`."""
        return await self._customer_repository.list_for_shop(shop_id=shop_id)

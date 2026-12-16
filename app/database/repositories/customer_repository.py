"""SQLAlchemy repository for shop-isolated customer records."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationError
from app.database.models import Customer
from app.schemas.customer import CustomerBase, CustomerSummary
from app.utils.language import normalize_customer_name


class SQLAlchemyCustomerRepository:
    """Repository enforcing shop-level isolation and normalized name matching."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(
        self,
        *,
        shop_id: UUID,
        customer_id: UUID,
    ) -> CustomerSummary | None:
        """Fetch a customer strictly scoped to `shop_id`."""
        stmt = select(Customer).where(
            Customer.id == customer_id,
            Customer.shop_id == shop_id,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return CustomerSummary.model_validate(row) if row is not None else None

    async def find_by_normalized_name(
        self,
        *,
        shop_id: UUID,
        normalized_name: str,
    ) -> CustomerSummary | None:
        """Find exact normalized customer match within a shop."""
        stmt = select(Customer).where(
            Customer.shop_id == shop_id,
            Customer.normalized_name == normalized_name,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return CustomerSummary.model_validate(row) if row is not None else None

    async def search_matches(
        self,
        *,
        shop_id: UUID,
        query: str,
    ) -> list[CustomerSummary]:
        """Find exact or partial customer matches within `shop_id`.

        Returns exact normalized match alone if one exists; otherwise returns all
        token/substring matches so callers can detect ambiguity cleanly.
        """
        normalized_query = normalize_customer_name(query)
        if not normalized_query:
            return []

        exact = await self.find_by_normalized_name(
            shop_id=shop_id,
            normalized_name=normalized_query,
        )
        if exact is not None:
            return [exact]

        stmt = (
            select(Customer)
            .where(Customer.shop_id == shop_id)
            .order_by(Customer.customer_name.asc())
        )
        all_customers = (await self._session.execute(stmt)).scalars().all()

        query_tokens = normalized_query.split()
        matches: list[CustomerSummary] = []
        for customer in all_customers:
            candidate_tokens = customer.normalized_name.split()
            if normalized_query in customer.normalized_name or all(
                any(ct.startswith(qt) or qt == ct for ct in candidate_tokens) for qt in query_tokens
            ):
                matches.append(CustomerSummary.model_validate(customer))
        return matches

    async def list_for_shop(self, *, shop_id: UUID) -> list[CustomerSummary]:
        """Return all customers belonging to `shop_id` ordered by name."""
        stmt = (
            select(Customer)
            .where(Customer.shop_id == shop_id)
            .order_by(Customer.customer_name.asc())
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [CustomerSummary.model_validate(row) for row in rows]

    async def create(self, *, shop_id: UUID, customer: CustomerBase) -> CustomerSummary:
        """Create a new customer scoped to `shop_id`."""
        normalized = normalize_customer_name(customer.customer_name)
        if not normalized:
            raise ValidationError("Customer name cannot be empty after normalization.")

        entity = Customer(
            shop_id=shop_id,
            customer_name=customer.customer_name.strip(),
            normalized_name=normalized,
            phone_number=customer.phone_number.strip() if customer.phone_number else None,
        )
        self._session.add(entity)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ValidationError(
                f"Customer '{customer.customer_name}' already exists in this shop."
            ) from exc
        await self._session.refresh(entity)
        return CustomerSummary.model_validate(entity)

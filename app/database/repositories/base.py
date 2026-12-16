"""Repository protocol interfaces isolating persistence from business services."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from app.schemas.conversation import ConfirmationStatus, PendingConfirmationRecord
from app.schemas.customer import CustomerBase, CustomerSummary
from app.schemas.transaction import TransactionRecord, TransactionStatus, TransactionType


@runtime_checkable
class ShopRepositoryProtocol(Protocol):
    """Data access interface for shopkeeper tenants."""

    async def get_by_chat_id(self, telegram_chat_id: str) -> Any | None:
        """Fetch shop by Telegram chat ID."""
        ...

    async def get_or_create_by_chat_id(
        self,
        *,
        telegram_chat_id: str,
        default_shop_name: str,
        preferred_language: str = "mixed",
    ) -> Any:
        """Return existing shop or register a new tenant for the Telegram chat."""
        ...


@runtime_checkable
class CustomerRepositoryProtocol(Protocol):
    """Data access interface for shop-scoped customer records."""

    async def get_by_id(self, *, shop_id: UUID, customer_id: UUID) -> CustomerSummary | None:
        """Fetch a customer scoped to the given shop."""
        ...

    async def find_by_normalized_name(
        self,
        *,
        shop_id: UUID,
        normalized_name: str,
    ) -> CustomerSummary | None:
        """Fetch an exact normalized match within a shop."""
        ...

    async def search_matches(
        self,
        *,
        shop_id: UUID,
        query: str,
    ) -> list[CustomerSummary]:
        """Search candidate customers matching a spoken/written name within a shop."""
        ...

    async def list_for_shop(self, *, shop_id: UUID) -> list[CustomerSummary]:
        """List all customers belonging to a shop."""
        ...

    async def create(self, *, shop_id: UUID, customer: CustomerBase) -> CustomerSummary:
        """Persist a new customer inside a shop."""
        ...


@runtime_checkable
class TransactionRepositoryProtocol(Protocol):
    """Data access interface for shop-scoped financial transactions."""

    async def create(
        self,
        *,
        shop_id: UUID,
        customer_id: UUID | None,
        transaction_type: TransactionType,
        amount: Decimal,
        description: str | None,
        items: dict[str, Any] | list[dict[str, Any]] | None,
        transaction_date: datetime,
        created_by: str,
        source: str,
        idempotency_key: str | None = None,
        status: TransactionStatus = TransactionStatus.ACTIVE,
    ) -> TransactionRecord:
        """Insert a new transaction row."""
        ...

    async def get_by_id(
        self,
        *,
        shop_id: UUID,
        transaction_id: UUID,
    ) -> TransactionRecord | None:
        """Fetch a transaction strictly scoped to `shop_id`."""
        ...

    async def get_by_idempotency_key(
        self,
        *,
        shop_id: UUID,
        idempotency_key: str,
    ) -> TransactionRecord | None:
        """Fetch an existing transaction matching an idempotency key."""
        ...

    async def list_for_customer(
        self,
        *,
        shop_id: UUID,
        customer_id: UUID,
        include_inactive: bool = True,
        limit: int = 50,
    ) -> list[TransactionRecord]:
        """List transactions for a customer within a shop."""
        ...

    async def list_for_shop(
        self,
        *,
        shop_id: UUID,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        status: TransactionStatus | None = TransactionStatus.ACTIVE,
    ) -> list[TransactionRecord]:
        """List transactions for a shop optionally filtered by date window and status."""
        ...

    async def update_status(
        self,
        *,
        shop_id: UUID,
        transaction_id: UUID,
        new_status: TransactionStatus,
    ) -> TransactionRecord:
        """Transition a transaction status without overwriting amounts or deleting history."""
        ...


@runtime_checkable
class ConfirmationRepositoryProtocol(Protocol):
    """Data access interface for persisted pending confirmations."""

    async def create(
        self,
        *,
        shop_id: UUID,
        telegram_chat_id: str,
        proposed_action: str,
        extracted_data: dict[str, Any],
        expires_at: datetime,
    ) -> PendingConfirmationRecord:
        """Persist a new pending confirmation."""
        ...

    async def get_by_id(
        self,
        *,
        shop_id: UUID,
        confirmation_id: UUID,
    ) -> PendingConfirmationRecord | None:
        """Fetch a pending confirmation scoped to a shop."""
        ...

    async def list_pending_for_chat(
        self,
        *,
        shop_id: UUID,
        telegram_chat_id: str,
        now: datetime,
    ) -> list[PendingConfirmationRecord]:
        """Return currently active non-expired pending confirmations for a chat."""
        ...

    async def claim_pending(
        self,
        *,
        shop_id: UUID,
        confirmation_id: UUID,
        target_status: ConfirmationStatus,
        now: datetime,
    ) -> PendingConfirmationRecord | None:
        """Atomically transition a pending confirmation if still pending and unexpired."""
        ...

    async def expire_stale(
        self,
        *,
        shop_id: UUID,
        telegram_chat_id: str,
        now: datetime,
    ) -> int:
        """Mark expired pending records as expired and return updated count."""
        ...


@runtime_checkable
class AuditRepositoryProtocol(Protocol):
    """Data access interface for append-only audit logs."""

    async def record_event(
        self,
        *,
        shop_id: UUID,
        transaction_id: UUID,
        action: str,
        previous_data: dict[str, Any] | None,
        new_data: dict[str, Any] | None,
        performed_by: str,
    ) -> Any:
        """Append an immutable audit log entry."""
        ...

    async def list_for_transaction(
        self,
        *,
        shop_id: UUID,
        transaction_id: UUID,
    ) -> list[Any]:
        """Return audit log history for a transaction within a shop."""
        ...

"""SQLAlchemy ORM models for DukaanLedger's multi-tenant udhaar ledger."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JSON_VARIANT = JSON().with_variant(JSONB(), "postgresql")


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


class Shop(Base):
    """Registered shopkeeper tenant mapped to a Telegram chat."""

    __tablename__ = "shops"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    shop_name: Mapped[str] = mapped_column(String(200), nullable=False)
    telegram_chat_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
        index=True,
    )
    preferred_language: Mapped[str] = mapped_column(String(32), nullable=False, default="mixed")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )

    customers: Mapped[list["Customer"]] = relationship(back_populates="shop")
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="shop")


class Customer(Base):
    """Customer belonging to a single shop."""

    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("shop_id", "normalized_name", name="uq_customers_shop_normalized_name"),
        Index("ix_customers_shop_name", "shop_id", "normalized_name"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    shop_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("shops.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    customer_name: Mapped[str] = mapped_column(String(150), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(150), nullable=False)
    phone_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        onupdate=_utcnow,
    )

    shop: Mapped[Shop] = relationship(back_populates="customers")
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="customer")


class Transaction(Base):
    """Immutable financial ledger entry (active, corrected, or reversed)."""

    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_transactions_amount_positive"),
        CheckConstraint(
            "transaction_type IN "
            "('credit_sale', 'cash_sale', 'payment', 'settlement', 'adjustment')",
            name="ck_transactions_type_valid",
        ),
        CheckConstraint(
            "status IN ('active', 'corrected', 'reversed')",
            name="ck_transactions_status_valid",
        ),
        UniqueConstraint(
            "shop_id",
            "idempotency_key",
            name="uq_transactions_shop_idempotency",
        ),
        Index("ix_transactions_shop_customer_status", "shop_id", "customer_id", "status"),
        Index("ix_transactions_shop_date", "shop_id", "transaction_date"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    shop_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("shops.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    transaction_type: Mapped[str] = mapped_column(String(32), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2, asdecimal=True), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    items: Mapped[dict[str, Any] | list[dict[str, Any]] | None] = mapped_column(
        JSON_VARIANT,
        nullable=True,
    )
    transaction_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )
    created_by: Mapped[str] = mapped_column(String(100), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="telegram")
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)

    shop: Mapped[Shop] = relationship(back_populates="transactions")
    customer: Mapped[Customer | None] = relationship(back_populates="transactions")


class PendingConfirmation(Base):
    """Database-persisted confirmation gate holding unconfirmed extracted actions."""

    __tablename__ = "pending_confirmations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'confirmed', 'cancelled', 'expired')",
            name="ck_pending_confirmations_status_valid",
        ),
        Index("ix_pending_confirmations_shop_chat_status", "shop_id", "telegram_chat_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    shop_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("shops.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    telegram_chat_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    proposed_action: Mapped[str] = mapped_column(String(64), nullable=False)
    extracted_data: Mapped[dict[str, Any]] = mapped_column(JSON_VARIANT, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )


class AuditLog(Base):
    """Append-only audit log for every ledger creation, correction, and reversal."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_shop_tx", "shop_id", "transaction_id"),)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    shop_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("shops.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    transaction_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("transactions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    previous_data: Mapped[dict[str, Any] | None] = mapped_column(JSON_VARIANT, nullable=True)
    new_data: Mapped[dict[str, Any] | None] = mapped_column(JSON_VARIANT, nullable=True)
    performed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )
    performed_by: Mapped[str] = mapped_column(String(100), nullable=False)


class ProcessedUpdate(Base):
    """Idempotency ledger for Telegram update IDs across restarts and retries."""

    __tablename__ = "processed_updates"

    update_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    telegram_chat_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )


class ConversationStateRecord(Base):
    """Persisted conversational workflow state per shop chat."""

    __tablename__ = "conversation_states"
    __table_args__ = (
        UniqueConstraint("shop_id", "telegram_chat_id", name="uq_conversation_states_shop_chat"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    shop_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("shops.id", ondelete="CASCADE"),
        nullable=False,
    )
    telegram_chat_id: Mapped[str] = mapped_column(String(64), nullable=False)
    state_payload: Mapped[dict[str, Any]] = mapped_column(
        JSON_VARIANT, nullable=False, default=dict
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        onupdate=_utcnow,
    )

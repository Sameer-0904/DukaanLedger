"""Schemas separating unconfirmed AI transaction drafts from committed records."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class TransactionType(StrEnum):
    """Supported financial transaction types in DukaanLedger."""

    CREDIT_SALE = "credit_sale"
    CASH_SALE = "cash_sale"
    PAYMENT = "payment"
    SETTLEMENT = "settlement"
    ADJUSTMENT = "adjustment"


class TransactionStatus(StrEnum):
    """Lifecycle states of a persisted ledger transaction."""

    ACTIVE = "active"
    CORRECTED = "corrected"
    REVERSED = "reversed"


class TransactionItem(BaseModel):
    """Line item belonging to a sale transaction."""

    name: str = Field(..., min_length=1)
    quantity: Decimal | None = Field(default=None, gt=Decimal("0"))
    unit: str | None = None
    amount: Decimal | None = Field(default=None, gt=Decimal("0"))


class TransactionDraft(BaseModel):
    """Unconfirmed transaction candidate awaiting explicit shopkeeper confirmation."""

    customer_name: str | None = None
    spoken_customer_name: str | None = None
    customer_id: UUID | None = None
    amount: Decimal = Field(..., gt=Decimal("0"))
    currency: str = Field(default="INR", min_length=3, max_length=3)
    transaction_type: TransactionType
    items: list[TransactionItem] = Field(default_factory=list)
    description: str | None = None
    transaction_date: datetime | None = None
    payment_scope: Literal["partial", "full"] | None = None
    adjustment_direction: Literal["debit", "credit"] | None = None
    source_language: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    raw_transcript: str | None = None


class TransactionConfirmation(BaseModel):
    """Explicit shopkeeper confirmation decision bound to a specific pending action."""

    confirmation_id: UUID
    confirmed: bool
    confirmed_by: str = Field(..., min_length=1)
    confirmed_at: datetime


class TransactionRecord(BaseModel):
    """Persisted ledger transaction record created inside a confirmed DB transaction."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    shop_id: UUID
    customer_id: UUID | None = None
    transaction_type: TransactionType
    amount: Decimal = Field(..., gt=Decimal("0"))
    description: str | None = None
    items: dict[str, Any] | list[dict[str, Any]] | None = None
    transaction_date: datetime
    status: TransactionStatus
    created_at: datetime
    created_by: str
    source: str
    idempotency_key: str | None = None

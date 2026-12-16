"""Schemas separating unconfirmed AI transaction drafts from committed records."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, Field


class TransactionType(StrEnum):
    """Supported udhaar ledger transaction directions."""

    UDHAAR_GIVEN = "udhaar_given"
    PAYMENT_RECEIVED = "payment_received"


class TransactionDraft(BaseModel):
    """Unconfirmed transaction candidate produced by AI extraction.

    Drafts must be explicitly confirmed by the shopkeeper before persistence.
    """

    customer_name: str = Field(..., min_length=1)
    amount: Decimal = Field(..., gt=Decimal("0"))
    currency: str = Field(default="INR", min_length=3, max_length=3)
    transaction_type: TransactionType
    item_description: str | None = None
    quantity: Decimal | None = Field(default=None, gt=Decimal("0"))
    unit: str | None = None
    source_language: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    raw_transcript: str | None = None


class TransactionConfirmation(BaseModel):
    """Explicit shopkeeper confirmation decision for a pending draft."""

    draft_id: UUID
    confirmed: bool
    confirmed_by: str = Field(..., min_length=1)
    confirmed_at: datetime


class TransactionRecord(BaseModel):
    """Persisted ledger transaction record created only after confirmation."""

    id: UUID
    customer_id: UUID
    amount: Decimal = Field(..., gt=Decimal("0"))
    currency: str = Field(default="INR", min_length=3, max_length=3)
    transaction_type: TransactionType
    item_description: str | None = None
    quantity: Decimal | None = Field(default=None, gt=Decimal("0"))
    unit: str | None = None
    created_at: datetime

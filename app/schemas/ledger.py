"""Pydantic schemas for ledger balance queries and transaction history."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.transaction import TransactionType


class LedgerQuery(BaseModel):
    """Structured query extracted from a shopkeeper's balance/history question."""

    customer_name: str = Field(..., min_length=1)
    raw_query: str | None = None
    language: str | None = None


class LedgerEntry(BaseModel):
    """Single historical entry in a customer's ledger."""

    transaction_id: UUID
    transaction_type: TransactionType
    amount: Decimal = Field(..., gt=Decimal("0"))
    item_description: str | None = None
    created_at: datetime


class CustomerBalance(BaseModel):
    """Current computed udhaar balance for a customer."""

    customer_id: UUID
    customer_name: str
    outstanding_balance: Decimal
    currency: str = Field(default="INR", min_length=3, max_length=3)
    as_of: datetime

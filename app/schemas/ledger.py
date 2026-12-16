"""Pydantic schemas for ledger balance queries, transaction history, and reports."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.transaction import TransactionStatus, TransactionType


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
    description: str | None = None
    items: dict[str, Any] | list[dict[str, Any]] | None = None
    status: TransactionStatus = TransactionStatus.ACTIVE
    transaction_date: datetime
    created_at: datetime


class CustomerBalance(BaseModel):
    """Deterministic udhaar balance breakdown computed from valid ledger entries."""

    customer_id: UUID
    customer_name: str
    total_credit_sales: Decimal = Field(default=Decimal("0.00"))
    total_payments: Decimal = Field(default=Decimal("0.00"))
    total_settlement_reductions: Decimal = Field(default=Decimal("0.00"))
    total_debit_adjustments: Decimal = Field(default=Decimal("0.00"))
    outstanding_balance: Decimal = Field(default=Decimal("0.00"))
    currency: str = Field(default="INR", min_length=3, max_length=3)
    as_of: datetime


class DailySummary(BaseModel):
    """Deterministic daily financial summary for a shop."""

    shop_id: UUID
    summary_date: date
    total_sales: Decimal = Field(default=Decimal("0.00"))
    cash_sales: Decimal = Field(default=Decimal("0.00"))
    credit_sales: Decimal = Field(default=Decimal("0.00"))
    collections: Decimal = Field(default=Decimal("0.00"))
    settlement_waivers: Decimal = Field(default=Decimal("0.00"))
    debit_adjustments: Decimal = Field(default=Decimal("0.00"))
    transaction_count: int = 0
    currency: str = Field(default="INR", min_length=3, max_length=3)


class MonthlySummary(BaseModel):
    """Deterministic monthly financial summary for a shop."""

    shop_id: UUID
    year: int
    month: int
    start_date: date
    end_date: date
    total_sales: Decimal = Field(default=Decimal("0.00"))
    cash_sales: Decimal = Field(default=Decimal("0.00"))
    credit_sales: Decimal = Field(default=Decimal("0.00"))
    collections: Decimal = Field(default=Decimal("0.00"))
    settlement_waivers: Decimal = Field(default=Decimal("0.00"))
    debit_adjustments: Decimal = Field(default=Decimal("0.00"))
    transaction_count: int = 0
    currency: str = Field(default="INR", min_length=3, max_length=3)

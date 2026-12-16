"""Strict Pydantic schema for AI extraction outputs (Section 7)."""

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class ExtractionIntent(StrEnum):
    """All supported ledger extraction intents."""

    RECORD_CREDIT = "record_credit"
    RECORD_CASH_SALE = "record_cash_sale"
    RECORD_PAYMENT = "record_payment"
    RECORD_SETTLEMENT = "record_settlement"
    CUSTOMER_BALANCE = "customer_balance"
    ALL_BALANCES = "all_balances"
    TRANSACTION_HISTORY = "transaction_history"
    DAILY_SUMMARY = "daily_summary"
    MONTHLY_SUMMARY = "monthly_summary"
    CREATE_CUSTOMER = "create_customer"
    SEARCH_CUSTOMER = "search_customer"
    CORRECT_TRANSACTION = "correct_transaction"
    REVERSE_TRANSACTION = "reverse_transaction"
    CLARIFICATION = "clarification"
    CANCEL_CONFIRMATION = "cancel_confirmation"
    UNSUPPORTED = "unsupported"


class ExtractedItem(BaseModel):
    """Item extracted from a spoken or typed sale message."""

    name: str = Field(..., min_length=1)
    quantity: Decimal | None = Field(default=None, gt=Decimal("0"))
    unit: str | None = None
    amount: Decimal | None = Field(default=None, gt=Decimal("0"))


class ExtractedBatchEntry(BaseModel):
    """Individual entry when a single message contains multiple customer transactions."""

    customer_name: str | None = None
    spoken_customer_name: str | None = None
    transaction_type: Literal["credit_sale", "cash_sale", "payment"]
    amount: Decimal | None = Field(default=None, gt=Decimal("0"))
    currency: str = "INR"
    items: list[ExtractedItem] = Field(default_factory=list)
    payment_scope: Literal["partial", "full"] | None = None


class TargetTransactionReference(BaseModel):
    """Reference criteria for locating an existing transaction during correction/reversal."""

    customer_name: str | None = None
    spoken_customer_name: str | None = None
    transaction_date: date | None = None
    item_name: str | None = None
    original_amount: Decimal | None = Field(default=None, gt=Decimal("0"))
    transaction_type: str | None = None


class LedgerExtractionOutput(BaseModel):
    """Validated structured output produced by the Gemini extraction layer.

    Never mutates the database directly; passes into validation and workflow gates.
    """

    intent: ExtractionIntent
    language: str = Field(default="mixed", min_length=1)
    customer_name: str | None = None
    normalized_customer_name: str | None = None
    transaction_type: str | None = None
    amount: Decimal | None = Field(default=None, gt=Decimal("0"))
    currency: str = Field(default="INR", min_length=3, max_length=3)
    items: list[ExtractedItem] = Field(default_factory=list)
    transaction_date: date | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    missing_fields: list[str] = Field(default_factory=list)
    ambiguity_reason: str | None = None
    requires_clarification: bool = False

    # Extended fields for batch, payment scope, settlements, corrections, summaries, and creation
    payment_scope: Literal["partial", "full"] | None = None
    batch_entries: list[ExtractedBatchEntry] = Field(default_factory=list)
    target_reference: TargetTransactionReference | None = None
    corrected_amount: Decimal | None = Field(default=None, gt=Decimal("0"))
    settled_amount: Decimal | None = Field(default=None, gt=Decimal("0"))
    waived_amount: Decimal | None = Field(default=None, ge=Decimal("0"))
    original_outstanding_amount: Decimal | None = Field(default=None, gt=Decimal("0"))
    phone_number: str | None = None
    summary_month: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    transcript: str | None = None
    clarification_question: str | None = None

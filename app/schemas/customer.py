"""Pydantic schemas for customer entities and balance summaries."""

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field


class CustomerBase(BaseModel):
    """Core customer identity attributes."""

    name: str = Field(..., min_length=1)
    phone_number: str | None = None
    preferred_language: str | None = None


class CustomerSummary(CustomerBase):
    """Customer summary including current outstanding udhaar balance."""

    id: UUID
    outstanding_balance: Decimal = Field(default=Decimal("0.00"))

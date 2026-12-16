"""Pydantic schemas for customer profiles and outstanding balance summaries."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CustomerBase(BaseModel):
    """Core customer identity attributes."""

    customer_name: str = Field(..., min_length=1, max_length=150)
    phone_number: str | None = Field(default=None, max_length=32)


class CustomerSummary(BaseModel):
    """Customer record including normalized match key and computed balance."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    shop_id: UUID
    customer_name: str
    normalized_name: str
    phone_number: str | None = None
    outstanding_balance: Decimal = Field(default=Decimal("0.00"))
    created_at: datetime | None = None
    updated_at: datetime | None = None

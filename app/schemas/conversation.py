"""Pydantic schemas for incoming messages and persisted confirmation state."""

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class MessageModality(StrEnum):
    """Input channel modality received from Telegram."""

    VOICE = "voice"
    TEXT = "text"
    COMMAND = "command"
    CALLBACK = "callback"


class ConfirmationStatus(StrEnum):
    """Lifecycle states for a persisted pending confirmation."""

    PENDING = "pending"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class IncomingMessage(BaseModel):
    """Transport-agnostic representation of an incoming shopkeeper message."""

    update_id: str | None = None
    message_id: str = Field(..., min_length=1)
    chat_id: str = Field(..., min_length=1)
    user_id: str = Field(..., min_length=1)
    username: str | None = None
    modality: MessageModality
    text: str | None = None
    audio_file_id: str | None = None
    audio_bytes: bytes | None = None
    audio_mime_type: str | None = None
    audio_duration_seconds: int | None = None
    audio_file_size_bytes: int | None = None
    callback_data: str | None = None
    received_at: datetime


class PendingConfirmationRecord(BaseModel):
    """Persisted pending confirmation record."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    shop_id: UUID
    telegram_chat_id: str
    proposed_action: str
    extracted_data: dict[str, Any]
    status: ConfirmationStatus
    expires_at: datetime
    created_at: datetime

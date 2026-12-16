"""Pydantic schemas for incoming messages and confirmation state tracking."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class MessageModality(StrEnum):
    """Input channel modality received from the messaging client."""

    VOICE = "voice"
    TEXT = "text"
    CALLBACK = "callback"


class ConfirmationStatus(StrEnum):
    """Lifecycle states for a pending transaction confirmation."""

    PENDING = "pending"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    EXPIRED = "expired"


class IncomingMessage(BaseModel):
    """Transport-agnostic representation of an incoming shopkeeper message."""

    message_id: str = Field(..., min_length=1)
    chat_id: str = Field(..., min_length=1)
    user_id: str = Field(..., min_length=1)
    modality: MessageModality
    text: str | None = None
    audio_file_id: str | None = None
    received_at: datetime

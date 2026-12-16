"""Typed state definitions for the modular LangGraph ledger workflow."""

from datetime import date
from typing import Any, Literal, TypedDict
from uuid import UUID

from app.schemas.conversation import IncomingMessage, PendingConfirmationRecord
from app.schemas.extraction import LedgerExtractionOutput


class LedgerWorkflowState(TypedDict, total=False):
    """State passed across LangGraph orchestration nodes.

    Separates unconfirmed `extraction` / `pending_confirmation` from committed
    database operations so AI outputs never mutate the ledger directly.
    """

    # Inputs & tenant context
    shop_id: UUID
    telegram_chat_id: str
    actor_id: str
    reference_date: date
    confirmation_ttl_seconds: int
    incoming_message: IncomingMessage

    # Routing & classification
    route: Literal[
        "extract",
        "command_query",
        "ledger_query",
        "clarification",
        "pending_confirmation",
        "confirmation_decision",
        "error",
    ]
    command_name: str
    command_arg: str | None
    confirmation_decision: Literal["confirm", "cancel"]
    target_confirmation_id: UUID | None

    # Extraction & validation
    extraction: LedgerExtractionOutput
    validated_action: str
    validated_payload: dict[str, Any]
    clarification_message: str

    # Confirmation & execution outputs
    pending_confirmation: PendingConfirmationRecord
    committed_transaction_ids: list[UUID]
    response_text: str
    response_language: str
    show_confirmation_keyboard: bool
    error_message: str

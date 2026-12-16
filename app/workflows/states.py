"""Typed state definitions for the modular LangGraph ledger workflow."""

from typing import TypedDict
from uuid import UUID

from app.ai.extraction_service import ExtractionResult
from app.schemas.conversation import ConfirmationStatus, IncomingMessage
from app.schemas.ledger import CustomerBalance
from app.schemas.transaction import TransactionDraft, TransactionRecord


class LedgerWorkflowState(TypedDict, total=False):
    """State passed across LangGraph orchestration nodes.

    Separates `extraction_result` / `pending_draft` from committed
    `committed_transaction` so AI outputs never mutate the ledger directly.
    """

    incoming_message: IncomingMessage
    extraction_result: ExtractionResult
    pending_draft_id: UUID
    pending_draft: TransactionDraft
    confirmation_status: ConfirmationStatus
    committed_transaction: TransactionRecord
    customer_balance: CustomerBalance
    response_text: str
    error_message: str

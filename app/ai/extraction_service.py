"""AI extraction service interface separating extraction from transaction execution."""

from enum import StrEnum
from typing import Protocol, runtime_checkable

from pydantic import BaseModel

from app.ai.audio_processor import AudioProcessorProtocol
from app.ai.gemini_client import GeminiClientProtocol
from app.schemas.ledger import LedgerQuery
from app.schemas.transaction import TransactionDraft


class DetectedIntent(StrEnum):
    """High-level intent inferred from a shopkeeper's voice or text message."""

    RECORD_TRANSACTION = "record_transaction"
    QUERY_LEDGER = "query_ledger"
    CONFIRMATION_RESPONSE = "confirmation_response"
    UNKNOWN = "unknown"


class ExtractionResult(BaseModel):
    """Read-only structured interpretation returned by AI extraction.

    This model never represents a committed database write.
    """

    intent: DetectedIntent
    transcript: str | None = None
    detected_language: str | None = None
    transaction_draft: TransactionDraft | None = None
    ledger_query: LedgerQuery | None = None
    needs_clarification: bool = False
    clarification_prompt: str | None = None


@runtime_checkable
class ExtractionServiceProtocol(Protocol):
    """Protocol for extracting structured ledger intents from voice or text."""

    async def extract_from_voice(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str,
    ) -> ExtractionResult:
        """Extract structured intent and draft payload from audio bytes."""
        ...

    async def extract_from_text(self, *, text: str) -> ExtractionResult:
        """Extract structured intent and draft payload from text input."""
        ...


class ExtractionService:
    """Placeholder extraction service coordinating audio prep and Gemini client."""

    def __init__(
        self,
        *,
        gemini_client: GeminiClientProtocol,
        audio_processor: AudioProcessorProtocol,
    ) -> None:
        self._gemini_client = gemini_client
        self._audio_processor = audio_processor

    async def extract_from_voice(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str,
    ) -> ExtractionResult:
        """Placeholder for multilingual voice extraction."""
        raise NotImplementedError("Voice extraction is not yet implemented.")

    async def extract_from_text(self, *, text: str) -> ExtractionResult:
        """Placeholder for multilingual text extraction."""
        raise NotImplementedError("Text extraction is not yet implemented.")

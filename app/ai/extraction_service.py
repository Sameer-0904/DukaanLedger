"""AI extraction service validating Gemini output into strict Pydantic models.

This layer is strictly read-only and never persists transactions or modifies
ledger balances.
"""

from datetime import date
from typing import Any, Protocol, runtime_checkable

from pydantic import ValidationError as PydanticValidationError

from app.ai.audio_processor import AudioProcessorProtocol
from app.ai.gemini_client import GeminiClientProtocol
from app.core.exceptions import GeminiIntegrationError
from app.core.logging import get_logger
from app.schemas.extraction import ExtractionIntent, LedgerExtractionOutput
from app.utils.language import normalize_customer_name

logger = get_logger(__name__)

_AMOUNT_REQUIRED_INTENTS = frozenset(
    {
        ExtractionIntent.RECORD_CREDIT,
        ExtractionIntent.RECORD_CASH_SALE,
        ExtractionIntent.RECORD_PAYMENT,
    }
)

_CUSTOMER_REQUIRED_INTENTS = frozenset(
    {
        ExtractionIntent.RECORD_CREDIT,
        ExtractionIntent.RECORD_PAYMENT,
        ExtractionIntent.RECORD_SETTLEMENT,
        ExtractionIntent.CUSTOMER_BALANCE,
        ExtractionIntent.TRANSACTION_HISTORY,
        ExtractionIntent.CREATE_CUSTOMER,
        ExtractionIntent.SEARCH_CUSTOMER,
    }
)


def _clean_tool_payload(raw_payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize blank strings emitted by LLM tool calls into None before validation."""
    cleaned: dict[str, Any] = {}
    for key, value in raw_payload.items():
        if isinstance(value, str) and not value.strip():
            cleaned[key] = None
        elif isinstance(value, dict):
            cleaned[key] = _clean_tool_payload(value)
        elif isinstance(value, list):
            cleaned[key] = [
                _clean_tool_payload(item) if isinstance(item, dict) else item for item in value
            ]
        else:
            cleaned[key] = value
    if cleaned.get("amount") == 0:
        cleaned["amount"] = None
    return cleaned


def _coerce_and_guard_extraction(raw_payload: dict[str, Any]) -> LedgerExtractionOutput:
    """Validate raw AI payload against LedgerExtractionOutput and apply safety guards."""
    try:
        parsed = LedgerExtractionOutput.model_validate(_clean_tool_payload(raw_payload))
    except PydanticValidationError as exc:
        logger.warning(
            "AI extraction output failed Pydantic validation",
            extra={"error_count": len(exc.errors())},
        )
        raise GeminiIntegrationError("Extracted output failed strict schema validation.") from exc

    updates: dict[str, Any] = {}
    if parsed.customer_name and not parsed.normalized_customer_name:
        updates["normalized_customer_name"] = normalize_customer_name(parsed.customer_name)

    missing = list(parsed.missing_fields)

    if (
        parsed.intent in _AMOUNT_REQUIRED_INTENTS
        and not parsed.batch_entries
        and parsed.amount is None
        and "amount" not in missing
    ):
        missing.append("amount")

    if (
        parsed.intent in _CUSTOMER_REQUIRED_INTENTS
        and not parsed.batch_entries
        and not parsed.customer_name
        and "customer_name" not in missing
    ):
        missing.append("customer_name")

    if (
        parsed.intent == ExtractionIntent.RECORD_SETTLEMENT
        and parsed.settled_amount is None
        and parsed.amount is None
        and "amount" not in missing
    ):
        missing.append("amount")

    if missing:
        updates["missing_fields"] = missing
        updates["requires_clarification"] = True
        if parsed.intent in _AMOUNT_REQUIRED_INTENTS | {ExtractionIntent.RECORD_SETTLEMENT}:
            updates["intent"] = ExtractionIntent.CLARIFICATION
            if not parsed.ambiguity_reason:
                updates["ambiguity_reason"] = f"Missing required field(s): {', '.join(missing)}"

    return parsed.model_copy(update=updates) if updates else parsed


@runtime_checkable
class ExtractionServiceProtocol(Protocol):
    """Protocol for extracting validated ledger intents from voice or text."""

    async def extract_from_voice(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str,
        duration_seconds: int | float | None = None,
        reference_date: date | None = None,
    ) -> LedgerExtractionOutput:
        """Process audio bytes and return validated `LedgerExtractionOutput`."""
        ...

    async def extract_from_text(
        self,
        *,
        text: str,
        reference_date: date | None = None,
    ) -> LedgerExtractionOutput:
        """Process text input and return validated `LedgerExtractionOutput`."""
        ...


class ExtractionService:
    """Extraction coordinator combining audio prep, Gemini client, and Pydantic validation."""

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
        duration_seconds: int | float | None = None,
        reference_date: date | None = None,
    ) -> LedgerExtractionOutput:
        """Extract structured ledger fields from a recorded voice message."""
        ref_date = reference_date or date.today()
        if getattr(self._gemini_client, "prefers_direct_audio", False):
            clean_mime = self._audio_processor.validate_raw_audio(
                raw_bytes=audio_bytes,
                source_mime_type=mime_type,
                duration_seconds=duration_seconds,
            )
            raw_payload = await self._gemini_client.extract_from_audio_bytes(  # type: ignore[attr-defined]
                audio_bytes=audio_bytes,
                mime_type=clean_mime,
                reference_date=ref_date,
            )
            return _coerce_and_guard_extraction(raw_payload)

        processed = await self._audio_processor.prepare_for_gemini(
            raw_bytes=audio_bytes,
            source_mime_type=mime_type,
            duration_seconds=duration_seconds,
        )
        raw_payload = await self._gemini_client.extract_from_pcm_audio(
            pcm_bytes=processed.data,
            mime_type=processed.mime_type,
            reference_date=ref_date,
        )
        return _coerce_and_guard_extraction(raw_payload)

    async def extract_from_text(
        self,
        *,
        text: str,
        reference_date: date | None = None,
    ) -> LedgerExtractionOutput:
        """Run Gemini structured extraction on text and validate schema."""
        ref_date = reference_date or date.today()
        raw_payload = await self._gemini_client.extract_from_text(
            text=text,
            reference_date=ref_date,
        )
        return _coerce_and_guard_extraction(raw_payload)

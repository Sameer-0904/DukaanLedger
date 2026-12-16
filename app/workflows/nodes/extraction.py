"""Classification and Gemini extraction workflow nodes."""

from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from app.ai.extraction_service import ExtractionServiceProtocol
from app.core.exceptions import AudioProcessingError, GeminiIntegrationError
from app.schemas.conversation import IncomingMessage, MessageModality
from app.schemas.extraction import ExtractionIntent, LedgerExtractionOutput
from app.services.confirmation_service import ConfirmationServiceProtocol
from app.workflows.states import LedgerWorkflowState

_CONFIRM_PHRASES = frozenset(
    {
        "haan",
        "ha",
        "han",
        "yes",
        "y",
        "ok",
        "okay",
        "confirm",
        "save",
        "kar do",
        "kardo",
        "theek hai",
    }
)
_CANCEL_PHRASES = frozenset(
    {"cancel", "nahi", "na", "no", "mat karo", "rehn do", "chhod do", "abort"}
)


@dataclass(slots=True)
class WorkflowDeps:
    """Injected services and clients used by LangGraph workflow nodes."""

    extraction_service: ExtractionServiceProtocol
    customer_service: Any
    ledger_service: Any
    report_service: Any
    confirmation_service: ConfirmationServiceProtocol
    transaction_service: Any
    transaction_repository: Any
    response_formatter: Any


async def classify_message_node(
    state: LedgerWorkflowState,
    deps: WorkflowDeps,
) -> dict[str, Any]:
    """Classify incoming update into callback, slash command, confirmation text, or AI extract."""
    message: IncomingMessage = state["incoming_message"]
    shop_id = state["shop_id"]
    chat_id = state["telegram_chat_id"]

    if message.modality == MessageModality.CALLBACK and message.callback_data:
        raw_cb = message.callback_data.strip()
        if raw_cb.startswith("confirm:"):
            conf_id = UUID(raw_cb.split(":", 1)[1])
            return {
                "route": "confirmation_decision",
                "confirmation_decision": "confirm",
                "target_confirmation_id": conf_id,
            }
        if raw_cb.startswith("cancel:"):
            conf_id = UUID(raw_cb.split(":", 1)[1])
            return {
                "route": "confirmation_decision",
                "confirmation_decision": "cancel",
                "target_confirmation_id": conf_id,
            }

    text = (message.text or "").strip()
    if text.startswith("/"):
        parts = text.split(maxsplit=1)
        cmd = parts[0].lower().split("@")[0]
        arg = parts[1].strip() if len(parts) > 1 else None
        if cmd == "/cancel":
            return {
                "route": "confirmation_decision",
                "confirmation_decision": "cancel",
                "target_confirmation_id": None,
            }
        return {
            "route": "command_query",
            "command_name": cmd,
            "command_arg": arg,
        }

    if message.modality == MessageModality.TEXT and text:
        normalized = text.lower().strip(" .,!?।")
        if normalized in _CONFIRM_PHRASES:
            return {
                "route": "confirmation_decision",
                "confirmation_decision": "confirm",
                "target_confirmation_id": None,
            }
        if normalized in _CANCEL_PHRASES:
            active = await deps.confirmation_service.list_active_pending(
                shop_id=shop_id,
                telegram_chat_id=chat_id,
            )
            if active:
                return {
                    "route": "confirmation_decision",
                    "confirmation_decision": "cancel",
                    "target_confirmation_id": None,
                }

    return {"route": "extract"}


async def gemini_extraction_node(
    state: LedgerWorkflowState,
    deps: WorkflowDeps,
) -> dict[str, Any]:
    """Run Gemini Live / text extraction and return validated extraction payload."""
    message = state["incoming_message"]
    ref_date = state.get("reference_date") or date.today()

    try:
        if message.modality == MessageModality.VOICE:
            if not message.audio_bytes:
                return {
                    "route": "clarification",
                    "clarification_message": (
                        "Voice message download nahi ho paya. Kripya dobara bhejein."
                    ),
                }
            extraction = await deps.extraction_service.extract_from_voice(
                audio_bytes=message.audio_bytes,
                mime_type=message.audio_mime_type or "audio/ogg",
                duration_seconds=message.audio_duration_seconds,
                reference_date=ref_date,
            )
        else:
            extraction = await deps.extraction_service.extract_from_text(
                text=message.text or "",
                reference_date=ref_date,
            )
    except AudioProcessingError as exc:
        return {
            "route": "clarification",
            "clarification_message": str(exc),
        }
    except GeminiIntegrationError as exc:
        return {
            "route": "error",
            "error_message": (
                "Maaf kijiye, voice/text samajhne mein samasya aayi. "
                "Kripya phir se bolein ya likhein."
            ),
            "clarification_message": str(exc),
        }

    return {
        "extraction": extraction,
        "response_language": extraction.language,
    }


def build_command_extraction(cmd: str, arg: str | None) -> LedgerExtractionOutput | None:
    """Convert slash commands like `/balance Ramesh` into deterministic extractions."""
    if cmd == "/balance":
        if arg:
            return LedgerExtractionOutput(
                intent=ExtractionIntent.CUSTOMER_BALANCE,
                customer_name=arg,
                confidence=1.0,
            )
        return LedgerExtractionOutput(intent=ExtractionIntent.ALL_BALANCES, confidence=1.0)
    if cmd == "/today":
        return LedgerExtractionOutput(intent=ExtractionIntent.DAILY_SUMMARY, confidence=1.0)
    if cmd == "/history" and arg:
        return LedgerExtractionOutput(
            intent=ExtractionIntent.TRANSACTION_HISTORY,
            customer_name=arg,
            confidence=1.0,
        )
    return None

"""Pending confirmation creation node persisting drafts before shopkeeper approval."""

from typing import Any

from app.workflows.nodes.extraction import WorkflowDeps
from app.workflows.states import LedgerWorkflowState


async def pending_confirmation_node(
    state: LedgerWorkflowState,
    deps: WorkflowDeps,
) -> dict[str, Any]:
    """Persist unconfirmed action in DB and format preview for explicit confirmation."""
    shop_id = state["shop_id"]
    chat_id = state["telegram_chat_id"]
    action = state["validated_action"]
    payload = state["validated_payload"]
    ttl_seconds = state.get("confirmation_ttl_seconds", 300)
    language = state.get("response_language")

    pending = await deps.confirmation_service.create_pending(
        shop_id=shop_id,
        telegram_chat_id=chat_id,
        proposed_action=action,
        extracted_data=payload,
        ttl_seconds=ttl_seconds,
    )
    preview = deps.response_formatter.format_confirmation_preview(
        proposed_action=action,
        extracted_data=payload,
        language=language,
    )
    return {
        "pending_confirmation": pending,
        "response_text": preview,
        "show_confirmation_keyboard": True,
    }

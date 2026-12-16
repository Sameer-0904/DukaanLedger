"""Clarification workflow node ensuring ambiguous inputs never write to the ledger."""

from typing import Any

from app.workflows.states import LedgerWorkflowState


async def clarification_node(state: LedgerWorkflowState) -> dict[str, Any]:
    """Return clarification message without creating pending confirmations or DB writes."""
    message = (
        state.get("clarification_message")
        or state.get("error_message")
        or ("Kripya apna sawal ya entry thoda aur spasht batayein.")
    )
    return {
        "response_text": message,
        "show_confirmation_keyboard": False,
    }

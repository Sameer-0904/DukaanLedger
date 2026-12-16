"""Structured extraction prompts for normalizing transcripts, text, and audio."""


def build_extraction_prompt(*, text: str, reference_date_iso: str) -> str:
    """Construct deterministic JSON extraction prompt for unary structured generation."""
    return (
        "Extract the structured ledger operation from the Indian shopkeeper utterance below.\n"
        f"Reference date (ISO 8601): {reference_date_iso}\n\n"
        f"{_COMMON_EXTRACTION_RULES}\n"
        f"Utterance: {text}"
    )


def build_audio_extraction_prompt(*, reference_date_iso: str) -> str:
    """Construct multimodal audio extraction prompt for pre-recorded voice messages."""
    return (
        "Listen carefully to this Indian shopkeeper voice message (Gujarati, Hindi, English, "
        "or code-mixed), transcribe what they said verbatim into `transcript`, and extract "
        "the structured ledger operation.\n"
        f"Reference date (ISO 8601): {reference_date_iso}\n\n"
        f"{_COMMON_EXTRACTION_RULES}"
    )


_COMMON_EXTRACTION_RULES = (
    "Rules:\n"
    "- Supported intents: record_credit, record_cash_sale, record_payment, record_settlement, "
    "customer_balance, all_balances, transaction_history, daily_summary, monthly_summary, "
    "create_customer, search_customer, correct_transaction, reverse_transaction, "
    "clarification, cancel_confirmation, unsupported.\n"
    "- Never invent missing amounts, quantities, units, customer names, or dates.\n"
    "- All financial amounts must be positive numeric values in INR (null if missing).\n"
    "- Never classify a balance/history question as a transaction write.\n"
    "- If multiple customers have separate entries in one utterance, populate `batch_entries` "
    "with `intent='record_credit'` or `'record_payment'` and each entry's `transaction_type`.\n"
    "- Preserve the spoken customer name in `customer_name` and put the honorific-stripped "
    "name in `normalized_customer_name`.\n"
    "- If a required amount is missing on a write operation, set `intent='clarification'`, "
    "`requires_clarification=true`, and include `'amount'` in `missing_fields`.\n"
    "- Use ISO 8601 dates (YYYY-MM-DD) for dates and YYYY-MM for `summary_month`."
)

"""Security helpers for webhook verification and secret handling."""

import hmac


def verify_telegram_secret_token(
    received_token: str | None,
    expected_token: str | None,
) -> bool:
    """Compare Telegram webhook secret header tokens in constant time.

    Returns ``False`` when either token is missing or empty.
    """
    if not received_token or not expected_token:
        return False
    return hmac.compare_digest(
        received_token.encode("utf-8"),
        expected_token.encode("utf-8"),
    )


def mask_secret(value: str | None, *, visible_chars: int = 4) -> str:
    """Mask sensitive tokens for safe diagnostic display."""
    if not value:
        return "<unset>"
    if visible_chars <= 0 or len(value) <= visible_chars:
        return "*" * len(value)
    return f"{'*' * (len(value) - visible_chars)}{value[-visible_chars:]}"

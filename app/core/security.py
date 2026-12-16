"""Security helpers for webhook verification, rate limiting, and secret handling."""

import hmac
import time
from collections import defaultdict, deque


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


def sanitize_error_message(message: str, secrets: list[str | None]) -> str:
    """Scrub any known secret substrings from an error string before logging."""
    sanitized = message
    for secret in secrets:
        if secret and len(secret) >= 4:
            sanitized = sanitized.replace(secret, "[REDACTED]")
    return sanitized


class InMemoryRateLimiter:
    """Sliding-window rate limiter keyed by Telegram chat ID."""

    def __init__(self, *, max_requests: int = 30, window_seconds: int = 60) -> None:
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._events: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str, *, now: float | None = None) -> bool:
        """Return True if the caller is within the configured rate window."""
        current = now if now is not None else time.monotonic()
        cutoff = current - self._window_seconds
        bucket = self._events[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self._max_requests:
            return False
        bucket.append(current)
        return True

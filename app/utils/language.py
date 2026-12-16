"""Language identification, normalization, and customer name matching helpers."""

import re
from enum import StrEnum

_HONORIFIC_TOKENS = frozenset(
    {
        "bhai",
        "ben",
        "ji",
        "kaka",
        "kaki",
        "mama",
        "mami",
        "dada",
        "dadi",
        "sahab",
        "saheb",
        "sir",
        "madam",
        "sheth",
    }
)
_ATTACHED_SUFFIXES = ("bhai", "ben", "ji")
_WHITESPACE_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)


class SupportedLanguage(StrEnum):
    """Primary languages supported by DukaanLedger."""

    GUJARATI = "gu"
    HINDI = "hi"
    ENGLISH = "en"
    MIXED = "mixed"


def normalize_language_code(code: str | None) -> SupportedLanguage:
    """Normalize raw or descriptive language labels to SupportedLanguage."""
    if not code:
        return SupportedLanguage.MIXED
    normalized = code.strip().lower()
    if normalized in {"gu", "gujarati"}:
        return SupportedLanguage.GUJARATI
    if normalized in {"hi", "hindi"}:
        return SupportedLanguage.HINDI
    if normalized in {"en", "english"}:
        return SupportedLanguage.ENGLISH
    if "gujarati" in normalized and "hindi" not in normalized and "english" not in normalized:
        return SupportedLanguage.GUJARATI
    if "hindi" in normalized and "gujarati" not in normalized and "english" not in normalized:
        return SupportedLanguage.HINDI
    if "english" in normalized and "gujarati" not in normalized and "hindi" not in normalized:
        return SupportedLanguage.ENGLISH
    return SupportedLanguage.MIXED


def normalize_customer_name(raw_name: str) -> str:
    """Normalize a spoken customer name for deterministic matching within a shop.

    Strips standalone honorifics (`bhai`, `ben`, `ji`, `kaka`, etc.) and common
    attached suffixes (`bhai`, `ben`, `ji`) when the remaining stem is at least
    3 characters long, while preserving multi-word names like `Kiran Patel`.
    """
    cleaned = _PUNCT_RE.sub(" ", raw_name.strip().lower())
    tokens = [tok for tok in _WHITESPACE_RE.split(cleaned) if tok]

    normalized_tokens: list[str] = []
    for token in tokens:
        if token in _HONORIFIC_TOKENS:
            continue
        for suffix in _ATTACHED_SUFFIXES:
            if token.endswith(suffix) and len(token) - len(suffix) >= 3:
                token = token[: -len(suffix)]
                break
        if token and token not in _HONORIFIC_TOKENS:
            normalized_tokens.append(token)

    return (
        " ".join(normalized_tokens)
        if normalized_tokens
        else _WHITESPACE_RE.sub(" ", cleaned).strip()
    )

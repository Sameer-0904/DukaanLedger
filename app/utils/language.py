"""Language identification and normalization helper placeholders."""

from enum import StrEnum


class SupportedLanguage(StrEnum):
    """Primary languages supported by DukaanLedger."""

    GUJARATI = "gu"
    HINDI = "hi"
    ENGLISH = "en"
    MIXED = "mixed"


def normalize_language_code(code: str | None) -> SupportedLanguage:
    """Placeholder mapper normalizing raw language codes to SupportedLanguage."""
    if not code:
        return SupportedLanguage.MIXED
    normalized = code.strip().lower()
    for member in SupportedLanguage:
        if normalized == member.value:
            return member
    return SupportedLanguage.MIXED

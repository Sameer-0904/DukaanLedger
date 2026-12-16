"""Multilingual date and month parsing helpers for Gujarati, Hindi, and English."""

import calendar
import re
from datetime import date, timedelta

_MONTH_MAP: dict[str, int] = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
    "दिसंबर": 12,
    "नवंबर": 11,
}

_ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DMY_NUMERIC_RE = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b")
_DAY_MONTH_RE = re.compile(r"\b(\d{1,2})\s+([a-zA-Z\u0900-\u097F]+)(?:\s+(\d{4}))?\b")
_MONTH_YEAR_RE = re.compile(r"\b([a-zA-Z\u0900-\u097F]+)(?:\s+(\d{4}))?\b")


def parse_relative_date(expression: str, *, reference_date: date | None = None) -> date:
    """Parse relative or explicit date phrases into a concrete ``datetime.date``."""
    ref = reference_date or date.today()
    lowered = expression.strip().lower()

    if any(tok in lowered for tok in ("today", "aaje", "aaj", "आज", "આજે", "આજ")):
        return ref
    if any(tok in lowered for tok in ("yesterday", "kal", "kaale", "कल", "ગઈકાલે")):
        return ref - timedelta(days=1)

    if iso_match := _ISO_DATE_RE.search(lowered):
        return date(int(iso_match.group(1)), int(iso_match.group(2)), int(iso_match.group(3)))

    if dmy_match := _DMY_NUMERIC_RE.search(lowered):
        return date(int(dmy_match.group(3)), int(dmy_match.group(2)), int(dmy_match.group(1)))

    if dm_match := _DAY_MONTH_RE.search(lowered):
        day = int(dm_match.group(1))
        month_name = dm_match.group(2).lower()
        year = int(dm_match.group(3)) if dm_match.group(3) else ref.year
        if month_name in _MONTH_MAP:
            return date(year, _MONTH_MAP[month_name], day)

    raise ValueError(f"Unable to parse date from expression: {expression!r}")


def parse_month_range(
    expression: str,
    *,
    reference_date: date | None = None,
) -> tuple[int, int, date, date]:
    """Parse a month query expression into ``(year, month, start_date, end_date)``."""
    ref = reference_date or date.today()
    lowered = expression.strip().lower()

    if any(
        phrase in lowered
        for phrase in (
            "last month",
            "previous month",
            "pichhle mahine",
            "pichle mahine",
            "ગયા મહિને",
        )
    ):
        year = ref.year if ref.month > 1 else ref.year - 1
        month = ref.month - 1 if ref.month > 1 else 12
    elif any(
        phrase in lowered
        for phrase in ("this month", "current month", "is mahine", "aa mahine", "આ મહિને")
    ):
        year = ref.year
        month = ref.month
    elif ym_match := re.search(r"\b(\d{4})-(\d{2})\b", lowered):
        year = int(ym_match.group(1))
        month = int(ym_match.group(2))
    else:
        parsed_year: int | None = None
        parsed_month: int | None = None
        for match in _MONTH_YEAR_RE.finditer(lowered):
            token = match.group(1).lower()
            if token in _MONTH_MAP:
                parsed_month = _MONTH_MAP[token]
                parsed_year = int(match.group(2)) if match.group(2) else ref.year
                break
        if parsed_month is None or parsed_year is None:
            raise ValueError(f"Unable to parse month from expression: {expression!r}")
        year, month = parsed_year, parsed_month

    last_day = calendar.monthrange(year, month)[1]
    return year, month, date(year, month, 1), date(year, month, last_day)

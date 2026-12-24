"""The fixed catalogue of named answer fields.

Every request sees the same list, whatever it asks for. The names come from the published output
contract; the descriptions are neutral and contain no case-specific hints. We disclose this list.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

FieldType = Literal["date", "integer", "text", "text_list"]


class FactField(BaseModel):
    model_config = ConfigDict(frozen=True)
    type: FieldType
    description: str


CATALOGUE: dict[str, FactField] = {
    "hearing": FactField(
        type="date", description="current hearing date from the highest-authority current source"
    ),
    "confirmed_hearing": FactField(
        type="date",
        description="hearing date confirmed by a court record; null when no court record confirms one",
    ),
    "filing_deadline": FactField(type="date", description="current filing date or deadline"),
    "proposed_date": FactField(
        type="date", description="date carried by an action that is proposed and awaits approval"
    ),
    "due_date": FactField(type="date", description="date by which a task is due"),
    "responsible": FactField(
        type="text", description="name of the person responsible for the matter or the task"
    ),
    "format": FactField(
        type="text",
        description="requested draft or output format, in the source's words without a leading article",
    ),
    "required_documents": FactField(
        type="text_list", description="types of document that are required, as short lower-case nouns"
    ),
    "notice_days": FactField(type="integer", description="ordinary notice period, in days"),
    "exception_days": FactField(
        type="integer", description="period in days that applies under an exception to the ordinary rule"
    ),
}

_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            "january jan",
            "february feb",
            "march mar",
            "april apr",
            "may",
            "june jun",
            "july jul",
            "august aug",
            "september sept sep",
            "october oct",
            "november nov",
            "december dec",
        ),
        start=1,
    )
    for name in names.split()
}
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_ISO = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
_DAY_FIRST = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH})\.?,?\s+(\d{{4}})\b", re.I)
_MONTH_FIRST = re.compile(rf"\b({_MONTH})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.I)
_NUMERIC = re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b")  # day first, as used in India


_DAY_MONTH = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH})\b", re.I)
_MONTH_DAY = re.compile(rf"\b({_MONTH})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", re.I)


def _iso(year: str, month: int, day: str) -> str | None:
    try:
        return date(int(year), month, int(day)).isoformat()
    except ValueError:
        return None


def dates_in(text: str) -> set[str]:
    """Every full calendar date written in the text, as ISO strings."""
    found: set[str | None] = {_iso(y, int(m), d) for y, m, d in _ISO.findall(text)}
    found |= {_iso(y, _MONTHS[m.lower()], d) for d, m, y in _DAY_FIRST.findall(text)}
    found |= {_iso(y, _MONTHS[m.lower()], d) for m, d, y in _MONTH_FIRST.findall(text)}
    found |= {_iso(y, int(m), d) for d, m, y in _NUMERIC.findall(text) if 1 <= int(m) <= 12}
    return {value for value in found if value}


def month_days_in(text: str) -> set[tuple[int, int]]:
    """Every day and month in the text, whether or not a year follows."""
    found = {(int(value[5:7]), int(value[8:])) for value in dates_in(text)}
    found |= {(_MONTHS[m.lower()], int(d)) for d, m in _DAY_MONTH.findall(text)}
    return found | {(_MONTHS[m.lower()], int(d)) for m, d in _MONTH_DAY.findall(text)}


def parse_date(text: str) -> str | None:
    found = dates_in(text)
    return found.pop() if len(found) == 1 else None


_COUNT = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty"
)
_WORDS = {word: number for number, word in enumerate(_COUNT.split(" "))}
_WORDS |= {"thirty": 30, "sixty": 60, "ninety": 90}


def numbers_in(text: str) -> set[int]:
    found = {int(raw.replace(",", "")) for raw in re.findall(r"\d[\d,]*", text) if raw.strip(",")}
    return found | {_WORDS[w] for w in re.findall(r"[a-z]+", text.lower()) if w in _WORDS}


def coerce(field: str, value: str | None, values: list[str] | None = None) -> Any:
    """Turn the model's strings into the field's type. Raises ValueError when they do not fit."""
    kind = CATALOGUE[field].type
    if kind == "text_list":
        items = values or ([part for part in re.split(r",|\band\b", value)] if value else [])
        cleaned = sorted({item.strip().lower() for item in items if item.strip()})
        return cleaned or None
    if value is None or value.strip().lower() in {"", "null", "none", "unknown"}:
        return None
    if kind == "date":
        parsed = parse_date(value)
        if parsed is None:
            raise ValueError(f"{field} must be one date written as YYYY-MM-DD")
        return parsed
    if kind == "integer":
        numbers = numbers_in(value)
        if len(numbers) != 1:
            raise ValueError(f"{field} must be one whole number")
        return numbers.pop()
    return value.strip().rstrip(".")


def unsupported_parts(value: Any, quote: str) -> list[str]:
    """Dates, numbers and list items in the value that the quote does not contain."""
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item).lower().rstrip("s") not in quote.lower()]
    if isinstance(value, bool):
        return []
    if isinstance(value, int):
        return [] if value in numbers_in(quote) else [str(value)]
    text = str(value)
    wanted = dates_in(text)
    if wanted:
        return sorted(wanted - dates_in(quote))
    return [str(n) for n in sorted(numbers_in(text) - numbers_in(quote))]

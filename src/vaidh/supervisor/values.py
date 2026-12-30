"""What a newer record says about the values an action depends on, compared by code.

A model may misjudge a new court record, so its word alone never clears one. This comparison is the second
key: it lets a record pass only if it states no date, time, amount or place that the approved action and its
sources do not have, and uses no word that takes something back or moves it. Everything else goes to a
person who may approve. It errs on that side: a record about another deadline is sent to a person too.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, timedelta

from vaidh.core.catalogue import dates_in, month_days_in

_WEEKDAY = "monday|tuesday|wednesday|thursday|friday|saturday|sunday"
_CLOCK = re.compile(
    r"\b(\d{1,2})[:.](\d{2})(?::\d{2})?\s*([ap])?\.?(?:m\b)?|\b(\d{1,2})\s*([ap])\.?m\b", re.I
)
_MONEY = re.compile(r"(?:\binr|\brs\.?|\busd|₹|\$|€|£)\s*(\d[\d,]*)", re.I)
_PLACE = re.compile(r"\b(?i:room|hall|courtroom|court no\.?|floor|chamber)\s+(?i:no\.?\s*)?(\d+\w?|[A-Z])\b")
_SHORT_DATE = re.compile(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})\b")
_OWN_DATE = re.compile(r"\bdated?\b[:\s]+(?=\d|[A-Z])(?:\w+[\s,./-]+){1,2}\d{4}", re.I)
_UNCHANGED = re.compile(r"\b(?:nothing|not|no|without)\b[^.;\n]{0,30}\bchang\w*", re.I)
_CHANGE = re.compile(
    r"\b(?:adjourn\w*|postpon\w*|prepon\w*|vacat\w*|cancel\w*|recall\w*|revok\w*|withdr[ae]w\w*|reschedul\w*"
    r"|defer(?:red|s|ring)?|supersed\w*|replac\w*|amend\w*|modif\w*|varied|corrigendum|correction|corrected"
    r"|extend\w*|extension|stayed|abeyance|sine die|set aside|chang\w*|mov(?:e|es|ed|ing)|shift\w*|instead"
    r"|no longer|until further|further notice|new date|fresh date|next (?:day|week|month)|tomorrow|noon"
    r"|(?:will|shall) not|not (?:take place|be held|go ahead|proceed|apply|stand))\b",
    re.I,
)


def differences(fields: dict[str, str], sources: Iterable[str], text: str) -> list[str]:
    """What `text` states that the action and the sources it was approved on do not. Empty means that
    code found nothing in it that could change the action."""
    action, basis = " \n".join(fields.values()), "\n".join(sources)
    text = _OWN_DATE.sub(" ", text)
    found = [f"the date {d}" for d in _new_dates(action, basis, text)]
    found += [f"the time {t // 60:02d}:{t % 60:02d}" for t in sorted(_times(text) - _times(action, basis))]
    found += [f"the day {d}" for d in sorted(_weekdays(text) - _weekdays(action, basis))]
    found += [f"the place {p}" for p in sorted(_places(text) - _places(action, basis))]
    if _amounts(action):
        found += [f"the amount {a}" for a in sorted(_amounts(text) - _amounts(action, basis))]
    words = {m.group().lower() for m in _CHANGE.finditer(_UNCHANGED.sub(" ", text))}
    return found + [f"the words {word!r}" for word in sorted(words)]


_HEARING_ON = re.compile(
    r"\bhearing\b[^.?!\n]{0,40}?\b(?:on|for|is|to|at)\b(?=(?P<after>[^?!\n]{0,40}))", re.I
)
_ORDINAL = re.compile(r"^\s*(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)\b", re.I)


def hearing_days(text: str) -> set[tuple[int, int]]:
    """The days on which `text` puts a hearing, as (month, day). "On the 18th" has no month, so its month
    is 0. A day that stands near the word but is not the day of the hearing does not count."""
    found: set[tuple[int, int]] = set()
    for match in _HEARING_ON.finditer(text):
        after = match["after"]
        if full := _dates(after):
            found |= {(int(d[5:7]), int(d[8:])) for d in full}
        elif days := month_days_in(after):
            found |= days
        elif ordinal := _ORDINAL.match(after):
            found.add((0, int(ordinal[1])))
    return found


def another_hearing_day(text: str, court: Iterable[str]) -> str:
    """The day that `text` gives for a hearing, if the court's current records give only others."""
    fixed = {day for record in court for day in hearing_days(record)}
    stated = hearing_days(text)
    if not fixed or not stated:
        return ""
    if any(d == day and m in (0, month) for m, d in stated for month, day in fixed):
        return ""
    month, day = min(stated)
    return f"{day}/{month}" if month else f"the {day}."


def _new_dates(action: str, basis: str, text: str) -> list[str]:
    """A date counts as known if the action carries it. One of the sources counts only if it is the only
    date they state, or the day after a date of the action, as a reminder is for the day before."""
    stated, own = _dates(basis), _dates(action)
    own |= {d for d in stated if len(stated) == 1 or _day_before(d) in own}
    days = {(int(d[5:7]), int(d[8:])) for d in own}
    full = _dates(text)
    without_year = month_days_in(text) - {(int(d[5:7]), int(d[8:])) for d in full} - days
    return sorted(full - own) + [f"{day:02d}/{month:02d}" for month, day in sorted(without_year)]


def _dates(text: str) -> set[str]:
    found = dates_in(text)
    for day, month, year in _SHORT_DATE.findall(text):
        full = int(year) + (2000 if len(year) == 2 else 0)
        try:
            found.add(date(full, int(month), int(day)).isoformat())
        except ValueError:
            continue
    return found


def _day_before(day: str) -> str:
    return (date.fromisoformat(day) - timedelta(days=1)).isoformat()


def _times(*texts: str) -> set[int]:
    """Clock times in minutes. The numbers of a date or an offset are not times."""
    found = set()
    for text in texts:
        plain = re.sub(r"[+-]\d{2}:\d{2}\b", " ", re.sub(r"(?<=\d)T(?=\d)", " ", _SHORT_DATE.sub(" ", text)))
        for hour, minute, half, only, only_half in _CLOCK.findall(plain):
            if not half and not only and f"{hour}:{minute}" not in plain:
                continue  # 12.50 without am or pm is a number, not a time
            value, late = int(hour or only), (half or only_half).lower() == "p"
            value = value % 12 + (12 if late else 0) if half or only_half else value
            if value < 24 and int(minute or 0) < 60:
                found.add(value * 60 + int(minute or 0))
    return found


def _weekdays(*texts: str) -> set[str]:
    return {d.lower() for text in texts for d in re.findall(rf"\b(?:{_WEEKDAY})\b", text, re.I)}


def _places(*texts: str) -> set[str]:
    return {" ".join(m.group().lower().split()) for text in texts for m in _PLACE.finditer(text)}


def _amounts(*texts: str) -> set[int]:
    return {int(a.replace(",", "")) for text in texts for a in _MONEY.findall(text) if a.strip(",")}

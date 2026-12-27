"""Which stop of a file is which stored one, and which day type a text names (T-311)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from difflib import SequenceMatcher

from coypu_design.timetable.model import DayType, LineDirection, LineStop


def _names(stops: Iterable[LineStop]) -> list[str]:
    return [stop.name.casefold() for stop in stops]


def aligned(read: Sequence[LineStop], stored: Sequence[LineStop]) -> dict[int, int]:
    """The stored stop's index by the read one's: stops of one name in the same order, and between them a stop
    with a new name that stands at the place of the old one."""
    new, old = _names(read), _names(stored)
    found: dict[int, int] = {}
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, new, old, autojunk=False).get_opcodes():
        if tag == "equal":
            found.update(zip(range(i1, i2), range(j1, j2), strict=True))
        elif tag == "replace" and i2 - i1 == j2 - j1:
            found.update(
                (i, j)
                for i, j in zip(range(i1, i2), range(j1, j2), strict=True)
                if new[i] not in old and old[j] not in new
            )
    return found


def likeness(read: Sequence[LineStop], stored: Sequence[LineStop]) -> float:
    """The part of the stops that both have under one name in the same order, 0 to 1."""
    new, old = _names(read), _names(stored)
    same = sum(new[i] == old[j] for i, j in aligned(read, stored).items())
    return same / max(len(new), len(old))


def same_way(read: LineDirection, stored: LineDirection) -> bool:
    """Whether the stops are still those the stored direction's run serves: most of them by name, or all of
    them by their place in the order."""
    part = likeness(read.stops, stored.stops)
    if part > 0.5:
        return True
    count = len(aligned(read.stops, stored.stops))
    return part > 0 and count == len(read.stops) == len(stored.stops)


def day_code(text: str, days: Iterable[DayType]) -> str | None:
    """The code a text names, by the code or the name of a day type, without case."""
    asked = text.casefold()
    known = list(days)
    for day in known:
        if day.code == text:
            return day.code
    for day in known:
        if asked in (day.code.casefold(), day.name.casefold()):
            return day.code
    return None

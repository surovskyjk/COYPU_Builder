"""The offsets of this computer's local time from UTC, by date (T-400).

The client shows UTC times as local ones, and its engine knows only the offset of today. So the app's hello
brings the offsets of every date: the client takes from them the one that holds at the time it shows.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Final

FIRST_YEAR: Final = 1990
LAST_YEAR: Final = 2070
# Shorter than any spell between two changes in the time zone database, so a search by these steps meets
# every change.
_STEP_S: Final = 6 * 86400


def system_offset_s(unix_s: int) -> int:
    """Not `time.localtime(...).tm_gmtoff`: on Windows that is wrong by 2^32 s from 2038-01-19 on."""
    offset = datetime.fromtimestamp(unix_s, UTC).astimezone().utcoffset()
    assert offset is not None
    return int(offset.total_seconds())


def local_offsets(offset_s: Callable[[int], int] = system_offset_s) -> tuple[tuple[int, int], ...]:
    """Each change of the local offset from the start of `FIRST_YEAR` to the end of `LAST_YEAR`, as
    `(unix second it holds from, minutes east of UTC)`, oldest first. The first entry is the start itself."""
    start = int(datetime(FIRST_YEAR, 1, 1, tzinfo=UTC).timestamp())
    end = int(datetime(LAST_YEAR + 1, 1, 1, tzinfo=UTC).timestamp())
    held = offset_s(start)
    changes = [(start, held // 60)]
    before = start
    while before < end:
        after = min(before + _STEP_S, end)
        found = offset_s(after)
        if found != held:
            low, high = before, after
            while high - low > 1:
                middle = (low + high) // 2
                if offset_s(middle) == held:
                    low = middle
                else:
                    high = middle
            changes.append((high, found // 60))
            held = found
        before = after
    return tuple(changes)

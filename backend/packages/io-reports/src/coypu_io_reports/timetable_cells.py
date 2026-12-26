"""What a cell of a timetable's file says (T-311): a time of the day, a duration or a number.

**A spreadsheet program changes what is typed** into a cell that shows times: `630` is six hundred and thirty
days there, and `7.05` seven days and a bit. A time of the day that no service day has is therefore read again
from the number that was typed. A duration of whole days is a plain number too.
"""

from __future__ import annotations

import re
from typing import Any, Final

from coypu_design.timetable import model
from coypu_io_reports.message_keys import MESSAGES
from coypu_io_reports.timetable_grid import DAY_S, Clock, Span, cell_text
from coypu_kernel.messages import MessageError, keyed

NOT_SERVED: Final = frozenset({"", "|", "-", "–", "—", "<", ">", "||"})
MAX_TEXT: Final = 40
LAST_HOUR: Final = model.MAX_TIME_S // 3600
_CLOCK = re.compile(r"(\d{1,2})[:.;,](\d{2})(?:[:.;,](\d{2}))?")
_PLAIN = re.compile(r"\d{3,4}")
_SPAN = re.compile(r"(?:(\d{1,2}):)?(\d{1,4}):(\d{2})")


def refusal(key: str, /, **args: Any) -> MessageError:
    return keyed(MESSAGES, f"timetable_file.{key}", **args)


def _typed(seconds: int) -> int | float | None:
    """The number a program made this many days of, None when no short number was typed."""
    days = seconds / DAY_S
    typed = round(days, 2)
    if abs(typed - days) * DAY_S > 1:
        return None
    return int(typed) if typed.is_integer() else typed


def shown(value: Any) -> str:
    """The cell as its reader sees it, for a message."""
    if isinstance(value, Clock | Span) and value.seconds > model.MAX_TIME_S:
        typed = _typed(value.seconds)
        if typed is not None:
            return str(typed)
    return cell_text(value)[:MAX_TEXT]


def _day_part(value: Any) -> bool:
    """Whether a number is a spreadsheet's time, a part of a day, and not one with two decimals."""
    return isinstance(value, float) and 0 < value < 1 and round(value * 100, 6) % 1 != 0


def clock_of(value: Any) -> int | None:
    """The seconds of a time cell, None where the trip does not stop; a `MessageError` for any other text.
    `6:30`, `6.30`, `6;30`, `6:30:15`, `0630` and `630` are times."""
    text = shown(value)
    if isinstance(value, Clock | Span):
        if value.seconds <= model.MAX_TIME_S:
            return value.seconds
        value = _typed(value.seconds)
        if value is None:
            raise refusal("bad_time", text=text)
        if isinstance(value, int) and value <= LAST_HOUR:
            return value * 3600
    if _day_part(value):
        return round(value * DAY_S)
    if isinstance(value, float) and not value.is_integer():
        value = f"{value:.2f}"
    written = cell_text(value)
    if written in NOT_SERVED:
        return None
    matched = _CLOCK.fullmatch(written)
    if matched is not None:
        hours, minutes, seconds = (int(part or 0) for part in matched.groups())
    elif _PLAIN.fullmatch(written):
        hours, minutes, seconds = int(written[:-2]), int(written[-2:]), 0
    else:
        raise refusal("bad_time", text=text)
    total = hours * 3600 + minutes * 60 + seconds
    if minutes > 59 or seconds > 59 or total > model.MAX_TIME_S:
        raise refusal("bad_time", text=text)
    return total


def span_of(value: Any, *, whole_s: int = 60) -> int:
    """The seconds of a duration: `1:15` is a minute and a quarter, `1.5` a minute and a half. A whole number
    is minutes, or counts `whole_s` seconds: a dwell of 30 is half a minute."""
    text = shown(value)
    if isinstance(value, Clock | Span):
        if value.seconds % DAY_S or not value.seconds:
            if value.seconds > model.MAX_TIME_S:
                raise refusal("bad_span", text=text)
            return value.seconds
        value = value.seconds // DAY_S
    if _day_part(value):
        return round(value * DAY_S)
    written = cell_text(value).replace(",", ".")
    if not written:
        return 0
    matched = _SPAN.fullmatch(written)
    if matched is not None:
        hours, minutes, seconds = (int(part or 0) for part in matched.groups())
        total = hours * 3600 + minutes * 60 + seconds
    else:
        try:
            total = round(float(written) * (whole_s if written.isdigit() else 60))
        except (ValueError, OverflowError):
            raise refusal("bad_span", text=text) from None
    if not 0 <= total <= model.MAX_TIME_S:
        raise refusal("bad_span", text=text)
    return total


def number_of(text: str) -> float | None:
    """A number with either decimal mark, None for an empty cell."""
    if not text:
        return None
    try:
        value = float(text.replace("\u00a0", "").replace(" ", "").replace(",", "."))
    except ValueError:
        value = float("nan")
    if not abs(value) <= model.MAX_STATION_M:
        raise refusal("bad_number", text=text[:MAX_TEXT])
    return value


def whole_of(text: str) -> int | None:
    """A trip's number: digits alone."""
    return int(text) if text.isascii() and text.isdigit() and len(text) < 10 else None

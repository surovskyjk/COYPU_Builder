"""The keyed sentences of coypu_kernel (ADR 0019, T-234): the sun's time and latitude refusals.

Each key is a stable dotted name and its template holds the English of the sentence; `{name}` fields are the
named arguments, with raw values (a template formats its own number).
"""

from __future__ import annotations

from typing import Final

MESSAGES: Final[dict[str, str]] = {
    "sun.naive_time": "the sun's time must name its zone (UTC), got the naive time '{time}'",
    "sun.latitude_range": "the latitude must be between -90 and 90 degrees, got {lat_deg:g}",
}

"""The displayed chainage of a design (ADR 0015 §5, D42; ADR 0023 §6): every chainage a readout or a drawing
shows goes through the design's chainage breaks. It moved here from the server (T-216 B), so that the
drawings package can use it too.
"""

from __future__ import annotations

from collections.abc import Sequence

from coypu_design.alignment.alignment_design import ChainageBreak


def displayed_station(breaks: Sequence[ChainageBreak], station: float) -> float:
    """The displayed chainage at `station`: the last break at or before it sets the offset (ADR 0015 §5).
    Without a break the displayed chainage is the absolute station."""
    value = station
    for item in sorted(breaks, key=lambda b: b.station):
        if item.station <= station:
            value = item.ahead + (station - item.station)
    return value

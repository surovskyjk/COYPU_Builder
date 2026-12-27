"""Departures as the repeated services of a service plan (T-311, T-295)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence


def repeated(departures: Sequence[int]) -> list[tuple[int, int | None, int]]:
    """The departures, in whole seconds, in groups of an even headway: the first one, the seconds between
    them, and how many. The first departure left takes the headway that gives the longest group, the shortest
    of these; so a line whose two branches leave in turn becomes two services."""
    left = Counter(departures)
    found: list[tuple[int, int | None, int]] = []
    for first in sorted(left):
        while left[first] > 0:
            step, count = _longest(left, first)
            for index in range(count):
                left[first + index * (step or 0)] -= 1
            found.append((first, step, count))
    return found


def _longest(left: Counter[int], first: int) -> tuple[int | None, int]:
    best: tuple[int | None, int] = (None, 1)
    last = max(time for time, count in left.items() if count > 0)
    for second in sorted(time for time, count in left.items() if count > 0 and time > first):
        step = second - first
        if first + best[1] * step > last:
            break  # no longer group fits before the last departure
        count = 2
        while left.get(first + count * step, 0) > 0:
            count += 1
        if count > best[1]:
            best = (step, count)
    return best

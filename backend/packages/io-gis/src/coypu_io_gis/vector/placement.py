"""The move of a drawing by picked points (T-283, contract 1): a shift, a turn and one scale.

A placement is `(a, b, e0, n0)`: a point (E, N) of the drawing, already in the project's coordinate system,
goes to (a·E − b·N + e0, b·E + a·N + n0). The scale is hypot(a, b), and the turn atan2(b, a) is
counter-clockwise. Heights are kept.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Final

import numpy as np

from coypu_io_gis.message_keys import MESSAGES
from coypu_kernel.messages import keyed

Placement = tuple[float, float, float, float]
Pair = tuple[float, float, float, float]
"""A point of the drawing as it lies now and the point it goes to: E, N, E, N."""

STAY: Final[Placement] = (1.0, 0.0, 0.0, 0.0)
MIN_SPAN_M: Final = 0.1


def placement_from(pairs: Sequence[Pair], keep_size: bool = False) -> Placement:
    """The move that takes each pair's first point to its second: a shift for one pair; a shift, a turn and a
    scale for two. With `keep_size` the scale is 1, and the middles of the two pairs meet."""
    if len(pairs) not in (1, 2) or not all(math.isfinite(value) for pair in pairs for value in pair):
        raise keyed(MESSAGES, "dxf_move.pairs")
    starts = [complex(pair[0], pair[1]) for pair in pairs]
    ends = [complex(pair[2], pair[3]) for pair in pairs]
    if len(pairs) == 1:
        shift = ends[0] - starts[0]
        return (1.0, 0.0, shift.real, shift.imag)
    before, after = starts[1] - starts[0], ends[1] - ends[0]
    if min(abs(before), abs(after)) < MIN_SPAN_M:
        raise keyed(MESSAGES, "dxf_move.too_close", limit=MIN_SPAN_M)
    factor = after / before
    if keep_size:
        factor /= abs(factor)
    shift = (ends[0] + ends[1]) / 2.0 - factor * ((starts[0] + starts[1]) / 2.0)
    return (factor.real, factor.imag, shift.real, shift.imag)


def compose(first: Placement, second: Placement) -> Placement:
    """`first` and then `second`, as one placement."""
    factor = complex(second[0], second[1]) * complex(first[0], first[1])
    shift = complex(second[0], second[1]) * complex(first[2], first[3]) + complex(second[2], second[3])
    return (factor.real, factor.imag, shift.real, shift.imag)


def scale_of(placement: Placement | None) -> float:
    return 1.0 if placement is None else math.hypot(placement[0], placement[1])


def placed(transform: Callable, placement: Placement | None) -> Callable:
    """`transform` followed by the placement."""
    if placement is None:
        return transform
    a, b, e0, n0 = placement

    def moved(points: np.ndarray) -> np.ndarray:
        projected = np.array(transform(points), dtype=np.float64)
        east, north = projected[:, 0].copy(), projected[:, 1].copy()
        projected[:, 0] = a * east - b * north + e0
        projected[:, 1] = b * east + a * north + n0
        return projected

    return moved

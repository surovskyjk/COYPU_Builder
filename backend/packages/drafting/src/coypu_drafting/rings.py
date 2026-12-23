"""A polygon with holes as one ring (T-294, F397), for a renderer that fills only simple rings.

`keyhole` runs along the outline to the point nearest a hole, crosses to the hole, runs round it the other way
and comes back over the same bridge. The bridge has no width, so the fill of the ring is the outline's less
the holes', and the renderer that also strokes draws the outline and each hole by itself.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np


def signed_area(ring: np.ndarray) -> float:
    """The area of a closed ring, positive when it runs counter-clockwise."""
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def keyhole(outline: np.ndarray, holes: Sequence[np.ndarray]) -> np.ndarray:
    """`outline` with every hole joined to it by a bridge at the nearest pair of their points; the outline
    itself without holes."""
    ring = np.asarray(outline, dtype=np.float64)
    for hole in holes:
        inner = np.asarray(hole, dtype=np.float64)
        if len(inner) < 3:
            continue
        if (signed_area(inner) > 0.0) == (signed_area(ring) > 0.0):
            inner = inner[::-1]
        away = np.hypot(*(ring[:, None, :] - inner[None, :, :]).transpose(2, 0, 1))
        start, first = np.unravel_index(int(np.argmin(away)), away.shape)
        round_hole = np.roll(inner, -int(first), axis=0)
        ring = np.vstack([ring[: start + 1], round_hole, round_hole[:1], ring[start:]])
    return ring

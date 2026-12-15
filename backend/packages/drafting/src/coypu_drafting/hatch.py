"""Hatch lines (ADR 0023 §3; contract A12).

`hatch_lines(polygon, hatch, scale)` gives the segments of a hatch inside a polygon, as parallel lines at
the hatch's angle and spacing. The lines' phase passes through the paper origin, so neighbouring hatches
line up. A polygon may have holes: it is a list of rings, filled by the even-odd rule.

Lines that fall exactly on an edge or through a vertex follow one half-open rule in the hatch frame (the
normal of the hatch direction): a vertex counts as lying on the lower side of a line when its projection is
not greater than the line's. So a line on a polygon's lower edge (its minimum in that frame) is inside, and a
line on its upper edge is outside. The rule depends only on the vertex coordinates, not on rounding of the
intersections. The composed sheet and the client's preview carry these lines. The writers (T-219) fill a
hatch their own way, by a clip to the polygon or a DXF HATCH entity, where a line exactly on an edge is the
renderer's.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Final

import numpy as np

from coypu_drafting.model import HatchPattern

QUARTER_TURNS: Final = {0.0: (1.0, 0.0), 90.0: (0.0, 1.0), 180.0: (-1.0, 0.0), 270.0: (0.0, -1.0)}


def _rings(polygon: object) -> list[np.ndarray]:
    array = np.asarray(polygon, dtype=np.float64)
    if array.ndim == 2:
        return [array]
    return [np.asarray(ring, dtype=np.float64) for ring in polygon]  # type: ignore[attr-defined]


def _direction(angle_deg: float) -> np.ndarray:
    """The unit direction of a hatch at `angle_deg`. A multiple of a quarter turn is exact, so a line on a
    horizontal or vertical edge is judged without rounding."""
    quarter = angle_deg % 360.0
    if quarter in QUARTER_TURNS:
        return np.array(QUARTER_TURNS[quarter], dtype=np.float64)
    radians = math.radians(angle_deg)
    return np.array([math.cos(radians), math.sin(radians)], dtype=np.float64)


def _family(rings: Sequence[np.ndarray], direction: np.ndarray, spacing: float) -> list[np.ndarray]:
    normal = np.array([-direction[1], direction[0]])
    projections = np.concatenate([ring @ normal for ring in rings])
    first = math.floor(projections.min() / spacing)
    last = math.ceil(projections.max() / spacing)
    segments: list[np.ndarray] = []
    for index in range(first, last + 1):
        offset = index * spacing
        crossings: list[float] = []
        for ring in rings:
            start = ring
            end = np.roll(ring, -1, axis=0)
            before = start @ normal - offset
            after = end @ normal - offset
            hit = (before > 0.0) != (after > 0.0)
            if not np.any(hit):
                continue
            fraction = before[hit] / (before[hit] - after[hit])
            points = start[hit] + fraction[:, None] * (end[hit] - start[hit])
            crossings.extend((points @ direction).tolist())
        crossings.sort()
        for low, high in zip(crossings[0::2], crossings[1::2], strict=False):
            if high > low:
                base = offset * normal
                segments.append(np.array([base + low * direction, base + high * direction]))
    return segments


def hatch_lines(polygon: object, hatch: HatchPattern, scale: float = 1.0) -> np.ndarray:
    """The hatch segments inside `polygon`, as an array of shape (m, 2, 2). The spacing is the pattern's times
    `scale`."""
    rings = [ring for ring in _rings(polygon) if ring.size]
    if not rings:
        return np.zeros((0, 2, 2), dtype=np.float64)
    spacing = hatch.spacing_mm * scale
    directions = [_direction(hatch.angle_deg)]
    if hatch.cross:
        directions.append(_direction(hatch.angle_deg + 90.0))
    segments: list[np.ndarray] = []
    for direction in directions:
        segments.extend(_family(rings, direction, spacing))
    if not segments:
        return np.zeros((0, 2, 2), dtype=np.float64)
    return np.stack(segments)

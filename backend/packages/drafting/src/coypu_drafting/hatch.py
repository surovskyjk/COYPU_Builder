"""Hatch lines (ADR 0023 §3; contract A12).

`hatch_lines(polygon, hatch, scale)` gives the segments of a hatch inside a polygon, as parallel lines of each
of the hatch's families at the family's angle and spacing, cut into the family's dashes (T-258). The lines'
phase passes through the family's offset from the paper origin, so neighbouring hatches line up. A polygon
may have holes: it is a list of rings, filled by the even-odd rule.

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
from typing import Any, Final

import numpy as np

from coypu_drafting.model import HatchFamily, HatchPattern

QUARTER_TURNS: Final = {0.0: (1.0, 0.0), 90.0: (0.0, 1.0), 180.0: (-1.0, 0.0), 270.0: (0.0, -1.0)}


def _rings(polygon: Any) -> list[np.ndarray]:
    """The rings of a polygon given as its points or as a list of rings, of any lengths."""
    if len(polygon) and np.ndim(polygon[0]) == 1:
        return [np.asarray(polygon, dtype=np.float64)]
    return [np.asarray(ring, dtype=np.float64) for ring in polygon]


def _direction(angle_deg: float) -> np.ndarray:
    """The unit direction of a hatch at `angle_deg`. A multiple of a quarter turn is exact, so a line on a
    horizontal or vertical edge is judged without rounding."""
    quarter = angle_deg % 360.0
    if quarter in QUARTER_TURNS:
        return np.array(QUARTER_TURNS[quarter], dtype=np.float64)
    radians = math.radians(angle_deg)
    return np.array([math.cos(radians), math.sin(radians)], dtype=np.float64)


def _dash_pieces(low: float, high: float, start: float, dashes: Sequence[float]) -> list[tuple[float, float]]:
    """The dashes of a pattern starting at `start` along a line, cut to [low, high]."""
    period = sum(abs(value) for value in dashes)
    pieces: list[tuple[float, float]] = []
    first = math.floor((low - start) / period)
    for repeat in range(first, first + max(1, math.ceil((high - low) / period)) + 2):
        at = start + repeat * period
        for value in dashes:
            length = abs(value)
            if value > 0.0:
                a, b = max(at, low), min(at + length, high)
                if b > a:
                    pieces.append((a, b))
            at += length
    return pieces


def _family(rings: Sequence[np.ndarray], family: HatchFamily, scale: float) -> list[np.ndarray]:
    direction = _direction(family.angle_deg)
    spacing = family.spacing_mm * scale
    normal = np.array([-direction[1], direction[0]])
    base = np.array(family.offset_mm, dtype=np.float64) * scale
    phase = float(base @ normal)
    along = float(base @ direction)
    dashes = tuple(value * scale for value in family.dashes)
    projections = np.concatenate([ring @ normal for ring in rings])
    first = math.floor((projections.min() - phase) / spacing)
    last = math.ceil((projections.max() - phase) / spacing)
    segments: list[np.ndarray] = []
    for index in range(first, last + 1):
        offset = phase + index * spacing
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
        line = offset * normal
        for low, high in zip(crossings[0::2], crossings[1::2], strict=False):
            if not high > low:
                continue
            spans = [(low, high)]
            if dashes:
                spans = _dash_pieces(low, high, along + index * family.shift_mm * scale, dashes)
            for a, b in spans:
                segments.append(np.array([line + a * direction, line + b * direction]))
    return segments


def hatch_lines(polygon: Any, hatch: HatchPattern, scale: float = 1.0) -> np.ndarray:
    """The hatch segments inside `polygon`, as an array of shape (m, 2, 2): each family of the pattern in
    turn (T-258), its spacing, offset, shift and dashes times `scale`."""
    rings = [ring for ring in _rings(polygon) if ring.size]
    if not rings:
        return np.zeros((0, 2, 2), dtype=np.float64)
    segments: list[np.ndarray] = []
    for family in hatch.families:
        segments.extend(_family(rings, family, scale))
    if not segments:
        return np.zeros((0, 2, 2), dtype=np.float64)
    return np.stack(segments)

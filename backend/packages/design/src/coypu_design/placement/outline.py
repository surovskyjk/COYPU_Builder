"""The outline of a `plate` (T-273): a rectangle, a circle, a triangle, a diamond or a polygon in the (y, z)
plane, with its corners rounded. All but the polygon are centred on the origin by their bounds."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Final

OUTLINES: Final = ("rectangle", "circle", "triangle", "diamond", "polygon")
CORNER_STEP: Final = math.radians(22.5)
"""The largest turn between two edges of a rounded corner: four edges for a right angle."""

Points = Sequence[tuple[float, float]]


NOT_NEGATIVE: Final = "zero or more"
NONE_FOR_A_CIRCLE: Final = "left out for a circle"
FITS_EVERY_EDGE: Final = "small enough for every edge"


class OutlineError(ValueError):
    """The corner radius does not fit the outline; the message is what it must be, one of the three above."""


def outline_points(
    kind: str, sizes: Mapping[str, float], polygon: Points, corner: float
) -> tuple[tuple[float, float], ...]:
    """The closed outline, counter-clockwise about +x except a polygon given the other way round. The triangle
    stands on its base with its point up."""
    if not (math.isfinite(corner) and corner >= 0.0):
        raise OutlineError(NOT_NEGATIVE)
    if kind == "circle":
        if corner > 0.0:
            raise OutlineError(NONE_FOR_A_CIRCLE)
        count = int(sizes["segments"])
        turns = [2.0 * math.pi * i / count for i in range(count)]
        return tuple((sizes["radius"] * math.cos(t), sizes["radius"] * math.sin(t)) for t in turns)
    if kind == "polygon":
        points = [(float(y), float(z)) for y, z in polygon]
    else:
        w, h = sizes["width"] / 2.0, sizes["height"] / 2.0
        points = {
            "rectangle": [(-w, -h), (w, -h), (w, h), (-w, h)],
            "triangle": [(-w, -h), (w, -h), (0.0, h)],
            "diamond": [(0.0, -h), (w, 0.0), (0.0, h), (-w, 0.0)],
        }[kind]
    return tuple(points) if corner == 0.0 else _rounded(points, corner)


def _rounded(points: Points, radius: float) -> tuple[tuple[float, float], ...]:
    """Each corner replaced by an arc of `radius` that touches its two edges, its ends and the points between
    them on the arc."""
    count = len(points)
    turns: list[float] = []
    cuts: list[float] = []
    for i, (y, z) in enumerate(points):
        before, after = points[i - 1], points[(i + 1) % count]
        a = (y - before[0], z - before[1])
        b = (after[0] - y, after[1] - z)
        turn = math.atan2(a[0] * b[1] - a[1] * b[0], a[0] * b[0] + a[1] * b[1])
        turns.append(turn)
        cuts.append(radius * math.tan(abs(turn) / 2.0))
    out: list[tuple[float, float]] = []
    for i, (y, z) in enumerate(points):
        after = points[(i + 1) % count]
        edge = math.dist((y, z), after)
        if cuts[i] + cuts[(i + 1) % count] > edge * (1.0 + 1e-12):
            raise OutlineError(FITS_EVERY_EDGE)
        before = points[i - 1]
        length = math.dist(before, (y, z))
        along = ((y - before[0]) / length, (z - before[1]) / length)
        start = (y - along[0] * cuts[i], z - along[1] * cuts[i])
        side = math.copysign(1.0, turns[i])
        centre = (start[0] - along[1] * side * radius, start[1] + along[0] * side * radius)
        steps = max(1, math.ceil(abs(turns[i]) / CORNER_STEP - 1e-9))
        arm = (start[0] - centre[0], start[1] - centre[1])
        for step in range(steps + 1):
            t = turns[i] * step / steps
            cos, sin = math.cos(t), math.sin(t)
            point = (centre[0] + arm[0] * cos - arm[1] * sin, centre[1] + arm[0] * sin + arm[1] * cos)
            if not out or math.dist(out[-1], point) > 1e-9:
                out.append(point)
    if math.dist(out[0], out[-1]) <= 1e-9:
        out.pop()
    return tuple(out)

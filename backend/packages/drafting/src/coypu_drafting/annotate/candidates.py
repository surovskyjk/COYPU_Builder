"""Candidate positions of a label (T-216 B, contract B8): offsets in paper millimetres from the request's
anchor, with the text's rotation and justification.

- `point_candidates(anchor, gap)`: eight positions around a point, in the order NE, NW, SE, SW, E, W, N, S,
  each `gap` clear of the anchor along x and y, with the text horizontal.
- `line_candidates(path, at, side, gap, step)`: parallel to the path's tangent at the arc length `at`, `gap`
  from the path. The rotation is normalised to (−90°, 90°], so text reads from the left or from below. The
  preferred side comes first, then the other; then the same two shifted along the path by ±1, ±2 and ±3
  steps.
- `across_candidates(normal, reach, gap)`: text read along a tick across the axis, beyond its end, on the
  left (the normal's side) first, then on the right.
- `leader_candidates(distance)`: the eight directions at `distance` from the anchor, tried by a request with a
  leader when none of its own candidates is free.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Final, Literal

import numpy as np

Side = Literal["left", "right"]


@dataclass(frozen=True)
class Candidate:
    """A label position: its offset from the request's anchor, its rotation and its justification.
    `leader_from`, when set, is where this position's leader starts, as an offset from the anchor (a run's
    label on the inner side of the axis starts its leader beyond the rails there, T-253). `leader` asks for a
    leader in this position alone, for a request that has none in its others (T-305)."""

    offset_mm: tuple[float, float]
    rotation_rad: float
    justify: str
    leader_from: tuple[float, float] | None = None
    leader: bool = False


DIRECTIONS: Final = (
    ("ne", (1.0, 1.0), "bl"),
    ("nw", (-1.0, 1.0), "br"),
    ("se", (1.0, -1.0), "tl"),
    ("sw", (-1.0, -1.0), "tr"),
    ("e", (1.0, 0.0), "ml"),
    ("w", (-1.0, 0.0), "mr"),
    ("n", (0.0, 1.0), "bc"),
    ("s", (0.0, -1.0), "tc"),
)
"""The eight directions of a point label, in the order tried, with the justification that keeps the text on
that side of its anchor."""
SHIFTS: Final = (1, -1, 2, -2, 3, -3)


def _candidate(offset: tuple[float, float], rotation: float, justify: str) -> Candidate:
    return Candidate(
        offset_mm=(float(offset[0]), float(offset[1])), rotation_rad=float(rotation), justify=justify
    )


def point_candidates(anchor: tuple[float, float], gap: float) -> tuple[Candidate, ...]:
    """The eight positions around `anchor` (NE, NW, SE, SW, E, W, N, S), `gap` clear of it along x and y. The
    offsets are relative to the anchor, which the request carries."""
    del anchor
    return tuple(_candidate((gap * dx, gap * dy), 0.0, justify) for _name, (dx, dy), justify in DIRECTIONS)


def leader_candidates(distance: float) -> tuple[Candidate, ...]:
    """The eight positions at `distance` from the anchor, along each direction (a diagonal at 45°)."""
    out = []
    for _name, (dx, dy), justify in DIRECTIONS:
        length = math.hypot(dx, dy)
        out.append(_candidate((distance * dx / length, distance * dy / length), 0.0, justify))
    return tuple(out)


def normalised(angle: float) -> float:
    """An angle in (−π/2, π/2], the same line read from the left or from below."""
    value = math.remainder(angle, math.pi)
    if value <= -math.pi / 2.0:
        value += math.pi
    return value


def reads_along(angle: float) -> bool:
    """Whether text turned by `normalised(angle)` runs in the direction `angle` (not against it)."""
    return math.cos(angle - normalised(angle)) > 0.0


def _point_at(path: np.ndarray, distance: float) -> tuple[np.ndarray, np.ndarray] | None:
    """The point at arc length `distance` along a polyline and the unit tangent there; None when the
    distance lies beyond its ends."""
    deltas = np.diff(path, axis=0)
    lengths = np.hypot(deltas[:, 0], deltas[:, 1])
    total = float(lengths.sum())
    if distance < -1e-12 or distance > total + 1e-12 or total <= 0.0:
        return None
    cumulative = np.concatenate([[0.0], np.cumsum(lengths)])
    index = int(np.searchsorted(cumulative, distance, side="right") - 1)
    index = min(max(index, 0), len(lengths) - 1)
    while lengths[index] == 0.0 and index + 1 < len(lengths):
        index += 1
    span = lengths[index]
    t = 0.0 if span == 0.0 else (distance - cumulative[index]) / span
    point = path[index] + t * deltas[index]
    tangent = deltas[index] / span if span > 0.0 else np.array([1.0, 0.0])
    return point, tangent


def line_candidates(
    path: Sequence[Sequence[float]] | np.ndarray, at: float, side: Side, gap: float, step: float
) -> tuple[Candidate, ...]:
    """The candidates of a label along a paper polyline (contract B8), as offsets from the point at arc
    length `at`, which is the request's anchor. `side` is the preferred side, left or right of the path's
    direction. A shifted position beyond the path's ends is left out."""
    points = np.asarray(path, dtype=np.float64)
    base = _point_at(points, at)
    if base is None:
        return ()
    origin = base[0]
    sides: tuple[Side, Side] = (side, "right" if side == "left" else "left")
    out: list[Candidate] = []
    for shift in (0, *SHIFTS):
        found = _point_at(points, at + shift * step)
        if found is None:
            continue
        point, tangent = found
        angle = math.atan2(tangent[1], tangent[0])
        rotation = normalised(angle)
        up = np.array([-math.sin(rotation), math.cos(rotation)])
        left = np.array([-tangent[1], tangent[0]])
        for chosen in sides:
            normal = left if chosen == "left" else -left
            justify = "bc" if float(up @ normal) > 0.0 else "tc"
            offset = point + gap * normal - origin
            out.append(_candidate((offset[0], offset[1]), rotation, justify))
    return tuple(out)


def across_candidates(
    normal: np.ndarray | Sequence[float], reach_mm: float, gap_mm: float
) -> tuple[Candidate, ...]:
    """A label read along the normal, beyond the tick: first on the left (the normal's side), then on the
    right, as offsets from the left end, `reach_mm` from the axis."""
    normal = np.asarray(normal, dtype=np.float64)
    out = []
    for sign in (1.0, -1.0):
        direction = sign * normal
        angle = math.atan2(direction[1], direction[0])
        justify = "ml" if reads_along(angle) else "mr"
        anchor = sign * (reach_mm + gap_mm) * normal - reach_mm * normal
        out.append(Candidate((float(anchor[0]), float(anchor[1])), normalised(angle), justify))
    return tuple(out)


def far_candidates(
    normal: np.ndarray | Sequence[float], reach_mm: float, far_mm: float
) -> tuple[Candidate, ...]:
    """The places of `across_candidates` moved out to `far_mm` beyond the tick, each with a leader from the
    tick's end on its side (T-305)."""
    normal = np.asarray(normal, dtype=np.float64)
    out = []
    for near, sign in zip(across_candidates(normal, reach_mm, far_mm), (1.0, -1.0), strict=True):
        end = (sign - 1.0) * reach_mm * normal
        out.append(replace(near, leader_from=(float(end[0]), float(end[1])), leader=True))
    return tuple(out)

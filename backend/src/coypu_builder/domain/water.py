"""Water bodies (ADR 0009, T-153): the level of a flat water area, the width of a watercourse, and the sample
placement of its ribbon. Pure: numpy only. The terrain is sampled in `io/mesh/water.py`, which also builds the
surfaces; this module decides where the samples go and what they mean.

A water area lies flat at the 10th percentile of the bare-ground heights along its shore, so a dam or a bank
does not lift it. A watercourse is a ribbon as wide as its width, offset to both sides of the line by half the
width along its normal and mitred at the joins. Both kinds of sample are bounded: a crafted ring or line gets
its spacing widened, and keeps its vertices up to the cap.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

import numpy as np

from coypu_builder.domain.buildings import parse_length_m

WATER_LIFT_M = 0.05  # the water surface and the ribbon sit this far above the bare ground under them
SHORE_PERCENTILE = 10.0  # the level is this percentile of the shore heights: a dam or a bank does not lift it
MIN_SHORE_SAMPLES = 3  # fewer draped shore samples than this, and the anchor gives the level
SHORE_STEP_M = 5.0
MAX_SHORE_SAMPLES = 20_000  # the samples of one ring, vertices included; a longer ring gets a wider spacing
RIBBON_STEP_M = 5.0
MAX_RIBBON_SAMPLES = 50_000  # the samples of one line, vertices included; a longer line gets a wider spacing
MITRE_LIMIT = 3.0  # a mitre reaches at most this many half-widths from the line
COINCIDENT_M = 1e-6  # an interior sample this close to the vertex that ends its edge is dropped
MIN_WIDTH_M = 0.5
MAX_WIDTH_M = 500.0
WIDTH_NAME = "width"
DEFAULT_WIDTH_M = 4.0  # the width of a subclass the table does not name, and of the "" subclass
DEFAULT_WIDTHS_M: Mapping[str, float] = {
    "river": 20.0,
    "canal": 12.0,
    "stream": 4.0,
    "ditch": 1.5,
    "drain": 1.5,
    "": DEFAULT_WIDTH_M,
}


class LevelRule(StrEnum):
    SHORE = "shore"
    ANCHOR = "anchor"
    NONE = "none"


class WidthRule(StrEnum):
    ATTRIBUTE = "attribute"
    DEFAULT = "default"


@dataclass(frozen=True)
class WaterLevel:
    level_m: float
    rule: LevelRule


@dataclass(frozen=True)
class WaterWidth:
    width_m: float
    rule: WidthRule


@dataclass(frozen=True, eq=False)
class RibbonLine:
    """The samples of one polyline, in order along it. The left edge of sample i is `centre[i] + offsets[i]`,
    its right edge `centre[i] - offsets[i]`."""

    centre: np.ndarray  # float64 (m, 2): E, N of each sample
    offsets: np.ndarray  # float64 (m, 2): from the centre to the left edge, mitred at a join

    @property
    def count(self) -> int:
        return len(self.centre)


def water_level(shore_heights_m: np.ndarray, anchor_height_m: float, *, none_m: float = 0.0) -> WaterLevel:
    """The level of an area: the SHORE_PERCENTILE of the finite shore heights when there are at least
    MIN_SHORE_SAMPLES of them, else the anchor's height when it is finite, else `none_m` (the project base
    height, as draped features use) with rule NONE."""
    shore = np.asarray(shore_heights_m, dtype=np.float64).ravel()
    shore = shore[np.isfinite(shore)]
    if shore.size >= MIN_SHORE_SAMPLES:
        return WaterLevel(float(np.percentile(shore, SHORE_PERCENTILE)), LevelRule.SHORE)
    if math.isfinite(anchor_height_m):
        return WaterLevel(float(anchor_height_m), LevelRule.ANCHOR)
    return WaterLevel(float(none_m), LevelRule.NONE)


def _attribute(attributes: Mapping[str, Any], name: str) -> Any | None:
    wanted = name.casefold()
    for key, value in attributes.items():
        if isinstance(key, str) and key.casefold() == wanted:
            return value
    return None


def water_width(attributes: Mapping[str, Any], subclass: str) -> WaterWidth:
    """The width of a watercourse. A `width` attribute that `parse_length_m` reads (any non-negative length;
    the parser's height range does not apply) is used, clamped to [MIN_WIDTH_M, MAX_WIDTH_M]; else the
    default of the subclass, which an unknown subclass takes as DEFAULT_WIDTH_M."""
    raw = _attribute(attributes, WIDTH_NAME)
    metres = parse_length_m(raw, min_m=0.0, max_m=math.inf) if raw is not None else None
    if metres is not None:
        return WaterWidth(min(max(metres, MIN_WIDTH_M), MAX_WIDTH_M), WidthRule.ATTRIBUTE)
    return WaterWidth(DEFAULT_WIDTHS_M.get(subclass, DEFAULT_WIDTH_M), WidthRule.DEFAULT)


def line_length(coords: np.ndarray) -> float:
    """The length (m) of an open polyline."""
    points = np.asarray(coords, dtype=np.float64)
    if len(points) < 2:
        return 0.0
    steps = np.diff(points, axis=0)
    return float(np.hypot(steps[:, 0], steps[:, 1]).sum())


def _interior(
    starts: np.ndarray, ends: np.ndarray, lengths: np.ndarray, step: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The points strictly inside each edge, at a spacing of at most `step` from its start: `(counts, edge
    of each point, the points)`. An edge of length L gets ceil(L / step) - 1 of them, so none falls on its
    end."""
    counts = np.maximum(np.ceil(lengths / step).astype(np.int64) - 1, 0)
    edge = np.repeat(np.arange(len(lengths), dtype=np.int64), counts)
    first = np.cumsum(counts) - counts
    k = np.arange(len(edge), dtype=np.int64) - first[edge] + 1
    t = (k * step) / lengths[edge]
    points = starts[edge] + t[:, None] * (ends[edge] - starts[edge])
    return counts, edge, points


def shore_points(
    ring: np.ndarray, *, step_m: float = SHORE_STEP_M, max_samples: int = MAX_SHORE_SAMPLES
) -> np.ndarray:
    """The shore samples of one open ring: every vertex, and points every `step_m` along each edge. A ring
    with more than `max_samples` vertices keeps the first `max_samples` of them; otherwise the spacing widens
    so that the vertices and the points together stay within `max_samples`."""
    points = np.asarray(ring, dtype=np.float64).reshape(-1, 2)
    if len(points) >= max_samples:
        return points[:max_samples].copy()
    starts = points
    ends = np.roll(points, -1, axis=0)
    lengths = np.hypot(ends[:, 0] - starts[:, 0], ends[:, 1] - starts[:, 1])
    perimeter = float(lengths.sum())
    spacing = max(step_m, perimeter / (max_samples - len(points)))
    _counts, _edge, inside = _interior(starts, ends, lengths, spacing)
    return np.vstack([points, inside])


def ribbon_line(
    coords: np.ndarray,
    half_width_m: float,
    *,
    step_m: float = RIBBON_STEP_M,
    max_samples: int = MAX_RIBBON_SAMPLES,
) -> RibbonLine | None:
    """The samples of one polyline with its offsets for `half_width_m`, or None when it has no length (fewer
    than two distinct vertices, or a non-finite coordinate).

    Consecutive repeated vertices are dropped. The line is resampled every `step_m` with its vertices kept;
    a line with more than `max_samples` vertices keeps the first `max_samples` of them, and a longer one gets
    a wider spacing so that its samples stay within `max_samples`. At a join the offset is mitred along the
    bisector of the two normals, its length clamped to MITRE_LIMIT half-widths: a reversal of 180 degrees
    gives the clamp, not an infinite vertex."""
    points = np.asarray(coords, dtype=np.float64).reshape(-1, 2)
    if len(points) == 0 or not np.all(np.isfinite(points)):
        return None
    if len(points) > 1:
        distinct = np.concatenate([[True], np.any(np.diff(points, axis=0) != 0.0, axis=1)])
        points = points[distinct]
    points = points[:max_samples]
    if len(points) < 2:
        return None
    starts, ends = points[:-1], points[1:]
    lengths = np.hypot(ends[:, 0] - starts[:, 0], ends[:, 1] - starts[:, 1])
    total = float(lengths.sum())
    if not math.isfinite(total) or total <= 0.0:
        return None
    room = max_samples - len(points)
    spacing = max(step_m, total / room) if room > 0 else math.inf
    counts, edge, inside = _interior(starts, ends, lengths, spacing)
    vertices = len(points)
    before = np.concatenate([[0], np.cumsum(counts)])
    vertex_at = np.arange(vertices, dtype=np.int64) + before[:vertices]
    inside_at = edge + np.arange(len(edge), dtype=np.int64) + 1
    centre = np.empty((vertices + len(inside), 2), dtype=np.float64)
    centre[vertex_at] = points
    centre[inside_at] = inside
    direction = (ends - starts) / lengths[:, None]
    normals = np.column_stack([-direction[:, 1], direction[:, 0]])
    offsets = np.empty_like(centre)
    offsets[inside_at] = half_width_m * normals[edge]
    offsets[vertex_at] = _vertex_offsets(normals, half_width_m)
    gap = np.hypot(centre[inside_at, 0] - ends[edge, 0], centre[inside_at, 1] - ends[edge, 1])
    keep = np.ones(len(centre), dtype=bool)
    keep[inside_at[gap < COINCIDENT_M]] = False
    return RibbonLine(centre[keep], offsets[keep])


def _vertex_offsets(normals: np.ndarray, half_width_m: float) -> np.ndarray:
    """The offset of each vertex of a polyline, from the left normals of its edges (one fewer than the
    vertices)."""
    vertices = len(normals) + 1
    offsets = np.empty((vertices, 2), dtype=np.float64)
    offsets[0] = half_width_m * normals[0]
    offsets[-1] = half_width_m * normals[-1]
    if vertices > 2:
        n_in, n_out = normals[:-1], normals[1:]
        summed = n_in + n_out
        size = np.hypot(summed[:, 0], summed[:, 1])
        reversed_join = size < 1e-12
        bisector = np.where(
            reversed_join[:, None], n_in, summed / np.where(reversed_join, 1.0, size)[:, None]
        )
        cosine = np.where(reversed_join, 0.0, np.sum(bisector * n_in, axis=1))
        scale = half_width_m / np.maximum(cosine, 1.0 / MITRE_LIMIT)
        offsets[1:-1] = scale[:, None] * bisector
    return offsets


def ribbon_triangles(count: int) -> np.ndarray:
    """The triangles of a ribbon of `count` samples, as int64 (2(count - 1), 3) indices. Sample j has its
    left edge at vertex 2j and its right edge at 2j + 1. Each triangle is clockwise seen from above, as the
    surfaces of `io/mesh` are."""
    j = np.arange(max(count - 1, 0), dtype=np.int64)
    left, right = 2 * j, 2 * j + 1
    next_left, next_right = left + 2, right + 2
    return np.vstack(
        [
            np.column_stack([left, next_left, right]),
            np.column_stack([right, next_left, next_right]),
        ]
    )


def ribbon_normals(centre: np.ndarray, centre_heights_m: np.ndarray) -> np.ndarray:
    """The unit normal of the ribbon at each sample: up, tilted against the slope of the ground along the
    line. The slope is taken from each sample and the one after it; the last sample uses the step before
    it."""
    points = np.asarray(centre, dtype=np.float64).reshape(-1, 2)
    heights = np.asarray(centre_heights_m, dtype=np.float64)
    count = len(points)
    if count < 2:
        return np.tile(np.array([0.0, 0.0, 1.0]), (count, 1))
    steps = np.diff(points, axis=0)
    lengths = np.hypot(steps[:, 0], steps[:, 1])
    safe = np.where(lengths > 0.0, lengths, 1.0)
    direction = np.where((lengths > 0.0)[:, None], steps / safe[:, None], 0.0)
    slope = np.where(lengths > 0.0, np.diff(heights) / safe, 0.0)
    pair = np.minimum(np.arange(count), count - 2)
    along = direction[pair]
    tilt = slope[pair]
    normals = np.column_stack([-tilt * along[:, 0], -tilt * along[:, 1], np.ones(count)])
    return normals / np.linalg.norm(normals, axis=1)[:, None]


def triangle_plan_area(triangles: np.ndarray) -> float:
    """The area (m^2) in plan of triangles given as (t, 3, 2)."""
    if len(triangles) == 0:
        return 0.0
    a, b, c = triangles[:, 0], triangles[:, 1], triangles[:, 2]
    cross = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    return float(0.5 * np.abs(cross).sum())

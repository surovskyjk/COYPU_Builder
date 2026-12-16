"""What the annotators share (T-216 B): the record an annotator returns, the paper direction of a model
vector, ticks across a track, the outline of a symbol and of a path, and the layer an annotation is drawn on.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_drafting.annotate.labels import LabelRequest
from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.model import DrawingIssue, Path, Symbol, Text
from coypu_drafting.transform import ViewTransform
from coypu_kernel.geometry.alignment import Alignment

ANNOTATION: Final = "annotation"
LABEL_ROLE: Final = "label"
LABEL_GAP_MM: Final = 1.0
"""The clearance between a label and what it names, in paper millimetres."""


@dataclass(frozen=True, eq=False)
class Annotation:
    """What an annotator gives a view: paper items, label requests, the segments labels may not cross (each a
    2 by 2 array), the shapes labels avoid (convex polygons or segments) and issues."""

    paper_items: tuple[Path | Text | Symbol, ...] = ()
    label_requests: tuple[LabelRequest, ...] = ()
    protected: tuple[np.ndarray, ...] = ()
    obstacles: tuple[np.ndarray, ...] = ()
    issues: tuple[DrawingIssue, ...] = ()


def joined(parts: list[Annotation]) -> Annotation:
    return Annotation(
        paper_items=tuple(item for part in parts for item in part.paper_items),
        label_requests=tuple(item for part in parts for item in part.label_requests),
        protected=tuple(item for part in parts for item in part.protected),
        obstacles=tuple(item for part in parts for item in part.obstacles),
        issues=tuple(item for part in parts for item in part.issues),
    )


def layer_or_annotation(style: DrawingStyle, name: str) -> str:
    """`name` when the style declares it, else `annotation` (a style written before T-216 B)."""
    return name if style.has_layer(name) else ANNOTATION


def paper_vector(transform: ViewTransform, vector: np.ndarray) -> np.ndarray:
    """A model direction on paper, as a unit vector: R(θ) turns it and the scale does not change it."""
    cos, sin = math.cos(transform.rotation), math.sin(transform.rotation)
    x, y = float(vector[0]), float(vector[1])
    turned = np.array([cos * x - sin * y, sin * x + cos * y])
    return turned / math.hypot(turned[0], turned[1])


def track_point(alignment: Alignment, station: float) -> tuple[np.ndarray, np.ndarray]:
    """The kernel's plan point of a station and its left normal (−sin h, cos h), in the model."""
    stations = np.array([station], dtype=np.float64)
    point = np.asarray(alignment.horizontal.point(stations), dtype=np.float64)[0]
    heading = float(np.asarray(alignment.horizontal.heading(stations))[0])
    return point, np.array([-math.sin(heading), math.cos(heading)])


def in_rect(point: np.ndarray | tuple[float, float], rect: tuple[float, float, float, float]) -> bool:
    x, y, width, height = rect
    return bool(x <= point[0] <= x + width and y <= point[1] <= y + height)


def rail_offset_mm(gauge_mm: float, scale_n: int) -> float:
    """Half the gauge on paper: how far the running rails lie from the axis."""
    return gauge_mm / 2000.0 * 1000.0 / scale_n


def outline_of_symbol(style: DrawingStyle, symbol: Symbol) -> np.ndarray | None:
    """The four corners of a symbol's box on paper (its paths and circles, scaled and turned); None when
    the style does not declare the symbol."""
    shape = style.symbols.get(symbol.name)
    if shape is None:
        return None
    xs: list[float] = []
    ys: list[float] = []
    for path in shape.paths:
        for x, y in path.points:
            xs.append(x)
            ys.append(y)
    for cx, cy, radius in shape.circles:
        xs.extend((cx - radius, cx + radius))
        ys.extend((cy - radius, cy + radius))
    if not xs:
        return None
    local = np.array(
        [[min(xs), min(ys)], [max(xs), min(ys)], [max(xs), max(ys)], [min(xs), max(ys)]], dtype=np.float64
    )
    cos, sin = math.cos(symbol.rotation_rad), math.sin(symbol.rotation_rad)
    rotation = np.array([[cos, -sin], [sin, cos]])
    return np.asarray(symbol.at, dtype=np.float64) + symbol.scale * (local @ rotation.T)


def symbol_radius(style: DrawingStyle, name: str) -> float:
    """The largest distance of a symbol's shape from its insertion point, in symbol millimetres."""
    shape = style.symbols.get(name)
    if shape is None:
        return 0.0
    radius = 0.0
    for path in shape.paths:
        for x, y in path.points:
            radius = max(radius, math.hypot(x, y))
    for cx, cy, r in shape.circles:
        radius = max(radius, math.hypot(cx, cy) + r)
    return radius


def box_of(points: np.ndarray) -> np.ndarray:
    """The axis-aligned box of paper points, as four corners."""
    low = points.min(axis=0)
    high = points.max(axis=0)
    return np.array([[low[0], low[1]], [high[0], low[1]], [high[0], high[1]], [low[0], high[1]]])


def clip_line(
    point: np.ndarray, direction: np.ndarray, rect: tuple[float, float, float, float]
) -> np.ndarray | None:
    """The part inside `rect` of the infinite line through `point` along `direction`, from its low end to its
    high end along the direction (Liang and Barsky); None when the line misses the rectangle."""
    x, y, width, height = rect
    low, high = -math.inf, math.inf
    for p, d, lo, hi in ((point[0], direction[0], x, x + width), (point[1], direction[1], y, y + height)):
        if abs(d) < 1e-15:
            if p < lo or p > hi:
                return None
            continue
        t0, t1 = (lo - p) / d, (hi - p) / d
        low, high = max(low, min(t0, t1)), min(high, max(t0, t1))
    if not low < high:
        return None
    return np.array([point + low * direction, point + high * direction], dtype=np.float64)

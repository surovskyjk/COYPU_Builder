"""Status conventions (ADR 0023 §5, D51; T-216 A, contract A6), applied by the composer to every view's model
items.

- `existing`: the style's colour, the layer's width times the status's `width_factor` on the ISO 128 series
  (T-258), never below the thinnest pen of the style;
- `new`: the layer's own pen;
- `modified`: the layer's own pen, with the status's marker;
- `to_be_removed`: the style's colour and line type (made for the pen's width), the layer's width times the
  factor, with its marker.

A marker is a paper symbol along the path after the transform: one every `marker_spacing_mm`, the first at
half the spacing, and one at the middle of a path shorter than the spacing. Its key is the path's key and its
index. A tick is turned across the path, a cross along it.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np

from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.model import Path, Pen, Symbol, snap_width
from coypu_drafting.transform import ViewTransform


def thinnest_width(style: DrawingStyle) -> float:
    return min(pen.width_mm for pen in style.pens.values())


def status_pen(style: DrawingStyle, base_pen: Pen, status: str) -> Pen | None:
    """The pen a path of `status` is drawn with, or None where its own pen stands (`new`, `modified`). The
    width is the base pen's (the path's own, else the layer's) times the factor."""
    convention = style.statuses.get(status)
    if convention is None or status in ("new", "modified"):
        return None
    width = snap_width(base_pen.width_mm * convention.width_factor)
    if status == "existing":
        width = max(width, thinnest_width(style))
    return Pen(
        name=f"status.{status}",
        width_mm=width,
        colour=convention.colour,
        linetype=None if convention.linetype is None else convention.linetype.at(width),
    )


def _along(points: np.ndarray, distances: Sequence[float]) -> list[tuple[np.ndarray, float]]:
    """The points at the given arc lengths along a polyline, each with the angle of the segment it falls
    on."""
    lengths = np.hypot(*np.diff(points, axis=0).T)
    cumulative = np.concatenate([[0.0], np.cumsum(lengths)])
    found: list[tuple[np.ndarray, float]] = []
    for distance in distances:
        index = int(np.searchsorted(cumulative, distance, side="right") - 1)
        index = min(max(index, 0), len(lengths) - 1)
        segment = points[index + 1] - points[index]
        span = lengths[index]
        t = 0.0 if span == 0.0 else (distance - cumulative[index]) / span
        at = points[index] + t * segment
        found.append((at, math.atan2(segment[1], segment[0])))
    return found


def marker_positions(points: np.ndarray, spacing_mm: float) -> list[float]:
    """The arc lengths of the markers along a paper path of length L: spacing/2, 3·spacing/2, ... below L; a
    path shorter than the spacing gets one marker at L/2."""
    total = float(np.hypot(*np.diff(points, axis=0).T).sum()) if len(points) > 1 else 0.0
    if spacing_mm <= 0.0 or total <= 0.0:
        return []
    if total < spacing_mm:
        return [total / 2.0]
    count = math.ceil(total / spacing_mm - 0.5)
    return [spacing_mm * (k + 0.5) for k in range(count) if spacing_mm * (k + 0.5) < total]


def markers(path: Path, transform: ViewTransform, style: DrawingStyle, status: str) -> tuple[Symbol, ...]:
    """The paper markers of a path with its status (none where the status has no marker)."""
    convention = style.statuses.get(status)
    if convention is None or convention.marker == "none" or convention.marker_spacing_mm <= 0.0:
        return ()
    paper = transform.to_paper(path.points)
    out: list[Symbol] = []
    for index, distance in enumerate(marker_positions(paper, convention.marker_spacing_mm)):
        ((at, heading),) = _along(paper, [distance])
        rotation = heading + math.pi / 2.0 if convention.marker == "tick" else heading
        key = None if path.key is None else f"{path.key}:{index}"
        out.append(
            Symbol(
                name=convention.marker,
                at=(float(at[0]), float(at[1])),
                scale=1.0,
                rotation_rad=float(rotation),
                layer=path.layer,
                key=key,
            )
        )
    return tuple(out)


def apply_status(
    path: Path, layer_pen: Pen, transform: ViewTransform, style: DrawingStyle
) -> tuple[Path, tuple[Symbol, ...]]:
    """A path with its status's pen, and the markers its status draws on paper (contract A6). A path with no
    status is returned as it is. The status pen replaces the path's own pen, which sets the base width."""
    if path.status is None:
        return path, ()
    base = path.pen if path.pen is not None else layer_pen
    pen = status_pen(style, base, path.status)
    styled = path if pen is None else _with_pen(path, pen)
    return styled, markers(path, transform, style, path.status)


def _with_pen(path: Path, pen: Pen) -> Path:
    return Path(
        points=path.points,
        closed=path.closed,
        layer=path.layer,
        pen=pen,
        fill=path.fill,
        status=path.status,
        key=path.key,
        stage=path.stage,
    )

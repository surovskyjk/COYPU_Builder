"""The pick of `drawing.pick` (T-216 B, contract B15): a paper position on a plan viewport, as an anchor.

The point maps to the model through the viewport's transform, the inverse of paper = c + (1000/N)·R(θ)·(model
− origin): display coordinates are the model turned by the viewport's θ, as a DXF viewport's twist (F156).
With `snap`, the first of these within `radius_mm` of paper, the nearest of its kind, is taken:
- `key_point`: the middle of a key-point tick (`key_point:<viewport>:` items, T-216 B contract B10);
- `vertex`: a vertex of a drawn model path;
- `line`: the nearest point on a drawn model path.
When a track axis lies within `TRACK_RADIUS_MM` of paper of the (snapped) point, the anchor is a
`TrackPoint` on the nearest track, projected by the kernel; otherwise it is a `WorldPoint`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Literal

import numpy as np

from coypu_drafting.model import Anchor, ComposedSheet, ComposedViewport, Path, TrackPoint, WorldPoint
from coypu_drafting.transform import ViewTransform
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import project_xy

TRACK_RADIUS_MM: Final = 20.0
KEY_POINT_PREFIX: Final = "key_point:"
Snap = Literal["key_point", "vertex", "line", "none"]


@dataclass(frozen=True)
class PickResult:
    """A pick: its anchor, the snap taken and the snapped paper point."""

    anchor: Anchor
    snapped: Snap
    paper: tuple[float, float]


def viewport_transform(viewport: ComposedViewport) -> ViewTransform:
    frame = viewport.frame
    return ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)


def _key_points(sheet: ComposedSheet, viewport_id: str) -> list[np.ndarray]:
    prefix = f"{KEY_POINT_PREFIX}{viewport_id}:"
    return [
        item.points.mean(axis=0)
        for item in sheet.paper_items
        if isinstance(item, Path) and item.key is not None and item.key.startswith(prefix)
    ]


def _nearest_on_segments(points: np.ndarray, target: np.ndarray) -> tuple[float, np.ndarray]:
    starts, ends = points[:-1], points[1:]
    delta = ends - starts
    lengths = (delta * delta).sum(axis=1)
    safe = np.where(lengths > 0.0, lengths, 1.0)
    t = np.clip(((target - starts) * delta).sum(axis=1) / safe, 0.0, 1.0)
    nearest = starts + t[:, None] * delta
    distances = np.hypot(*(nearest - target).T)
    index = int(np.argmin(distances))
    return float(distances[index]), nearest[index]


def _snap(
    sheet: ComposedSheet, viewport: ComposedViewport, click: np.ndarray, radius_mm: float
) -> tuple[Snap, np.ndarray]:
    best: tuple[float, np.ndarray] | None = None
    for point in _key_points(sheet, viewport.frame.viewport_id):
        distance = float(math.hypot(*(point - click)))
        if distance <= radius_mm and (best is None or distance < best[0]):
            best = (distance, point)
    if best is not None:
        return "key_point", best[1]
    transform = viewport_transform(viewport)
    paths = [transform.to_paper(item.points) for item in viewport.model_items if isinstance(item, Path)]
    for points in paths:
        distances = np.hypot(*(points - click).T)
        index = int(np.argmin(distances))
        if distances[index] <= radius_mm and (best is None or distances[index] < best[0]):
            best = (float(distances[index]), points[index])
    if best is not None:
        return "vertex", best[1]
    for points in paths:
        if len(points) < 2:
            continue
        distance, nearest = _nearest_on_segments(points, click)
        if distance <= radius_mm and (best is None or distance < best[0]):
            best = (distance, nearest)
    if best is not None:
        return "line", best[1]
    return "none", click


def _track_anchor(tracks: Mapping[str, Alignment], model: np.ndarray, scale_n: int) -> TrackPoint | None:
    best: tuple[float, str, float, float] | None = None
    for track_id in sorted(tracks):
        alignment = tracks[track_id]
        s, y = project_xy(alignment, model[None, :])
        foot = np.asarray(alignment.horizontal.point(s), dtype=np.float64)[0]
        paper_distance = float(math.hypot(*(foot - model))) * 1000.0 / scale_n
        if paper_distance <= TRACK_RADIUS_MM and (best is None or paper_distance < best[0]):
            best = (paper_distance, track_id, float(s[0]), float(y[0]))
    if best is None:
        return None
    return TrackPoint(track_id=best[1], s=best[2], y=best[3])


def pick(
    sheet: ComposedSheet,
    viewport_id: str,
    x_mm: float,
    y_mm: float,
    tracks: Mapping[str, Alignment],
    *,
    snap: bool = True,
    radius_mm: float = 2.0,
) -> PickResult:
    """The anchor at a paper point of a composed plan viewport (contract B15). `tracks` are the plan's track
    alignments by id. Raises `KeyError` for a viewport the sheet lacks."""
    viewport = next((item for item in sheet.viewports if item.frame.viewport_id == viewport_id), None)
    if viewport is None:
        raise KeyError(viewport_id)
    click = np.array([x_mm, y_mm], dtype=np.float64)
    taken: Snap = "none"
    paper = click
    if snap:
        taken, paper = _snap(sheet, viewport, click, radius_mm)
    transform = viewport_transform(viewport)
    model = np.asarray(transform.to_model(paper), dtype=np.float64).reshape(2)
    anchor: Anchor | None = _track_anchor(tracks, model, viewport.frame.scale_n)
    if anchor is None:
        anchor = WorldPoint(e=float(model[0]), n=float(model[1]))
    return PickResult(anchor=anchor, snapped=taken, paper=(float(paper[0]), float(paper[1])))

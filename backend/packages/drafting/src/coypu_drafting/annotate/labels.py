"""Label placement (ADR 0023 §6; contract A11). Rule based and deterministic.

A label has candidate positions in priority order. Requests are taken in `(priority, key)` order, and each
takes the first candidate whose box lies inside its viewport's frame and overlaps neither a placed box nor
an obstacle. An obstacle is a convex polygon: a box, or a two-point segment for a protected line. A request
with no free candidate is reported as unplaced. A hidden request is counted as hidden, and is never placed.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final

import numpy as np

from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.model import LabelOverride, Text, UnplacedLabel, ViewportFrame
from coypu_drafting.text import FontMetrics, text_box

OVERLAP_EPSILON: Final = 1e-9
INSIDE_EPSILON: Final = 1e-9
LABEL_LAYER: Final = "annotation"


@dataclass(frozen=True)
class Candidate:
    offset_mm: tuple[float, float]
    rotation_rad: float
    justify: str


@dataclass(frozen=True)
class LabelRequest:
    """A label to place: its key, its viewport, its text and role, its anchor in paper millimetres and its
    candidates.

    `hidden` is set by a label override (T-221 B); a hidden request is counted and never placed.
    """

    key: str
    viewport_id: str
    text: str
    role: str
    face: str
    anchor: tuple[float, float]
    candidates: tuple[Candidate, ...]
    priority: int = 0
    leader: bool = False
    hidden: bool = False


@dataclass(frozen=True)
class Placement:
    texts: tuple[Text, ...]
    leaders: tuple[tuple[tuple[float, float], tuple[float, float], str], ...]
    unplaced: tuple[UnplacedLabel, ...]
    hidden: tuple[str, ...]


def apply_overrides(
    requests: Sequence[LabelRequest], overrides: Mapping[str, LabelOverride]
) -> tuple[LabelRequest, ...]:
    """The requests with their viewport's label overrides: a hidden one is hidden, and an offset one tries its
    anchor plus the offset first."""
    adjusted: list[LabelRequest] = []
    for request in requests:
        override = overrides.get(request.key)
        if override is None:
            adjusted.append(request)
        elif override.hidden:
            adjusted.append(replace(request, hidden=True))
        elif override.offset_mm is not None:
            first = request.candidates[0].justify if request.candidates else "bl"
            rotation = override.rotation_rad if override.rotation_rad is not None else 0.0
            candidate = Candidate(offset_mm=override.offset_mm, rotation_rad=rotation, justify=first)
            adjusted.append(replace(request, candidates=(candidate, *request.candidates)))
        else:
            adjusted.append(request)
    return tuple(adjusted)


def _axes(polygon: np.ndarray) -> list[np.ndarray]:
    count = len(polygon)
    if count == 2:
        edge = polygon[1] - polygon[0]
        length = math.hypot(edge[0], edge[1])
        if length == 0.0:
            return []
        unit = edge / length
        return [np.array([-unit[1], unit[0]]), unit]
    axes: list[np.ndarray] = []
    for index in range(count):
        edge = polygon[(index + 1) % count] - polygon[index]
        length = math.hypot(edge[0], edge[1])
        if length > 0.0:
            axes.append(np.array([-edge[1], edge[0]]) / length)
    return axes


def overlaps(first: np.ndarray, second: np.ndarray, epsilon: float = OVERLAP_EPSILON) -> bool:
    """True when two convex polygons (or segments) share an area deeper than `epsilon`, by the separating axis
    test."""
    for axis in _axes(first) + _axes(second):
        projected_a = first @ axis
        projected_b = second @ axis
        depth = min(projected_a.max() - projected_b.min(), projected_b.max() - projected_a.min())
        if depth <= epsilon:
            return False
    return True


def inside(box: np.ndarray, rect: tuple[float, float, float, float], epsilon: float = INSIDE_EPSILON) -> bool:
    x, y, width, height = rect
    return bool(
        np.all(box[:, 0] >= x - epsilon)
        and np.all(box[:, 0] <= x + width + epsilon)
        and np.all(box[:, 1] >= y - epsilon)
        and np.all(box[:, 1] <= y + height + epsilon)
    )


def _candidate_text(request: LabelRequest, candidate: Candidate, height: float) -> Text:
    anchor = (request.anchor[0] + candidate.offset_mm[0], request.anchor[1] + candidate.offset_mm[1])
    return Text(
        text=request.text,
        anchor=anchor,
        height_mm=height,
        rotation_rad=candidate.rotation_rad,
        justify=candidate.justify,
        role=request.role,
        face=request.face,
        layer=LABEL_LAYER,
        key=request.key,
        label_anchor=request.anchor,
    )


def place_labels(
    requests: Sequence[LabelRequest],
    obstacles: Sequence[np.ndarray],
    frames: Mapping[str, ViewportFrame],
    metrics: FontMetrics,
    style: DrawingStyle,
) -> Placement:
    """Place the labels of a sheet (contract A11). `style` gives each role's cap height."""
    roles = style.text_roles
    placed: list[np.ndarray] = []
    texts: list[Text] = []
    leaders: list[tuple[tuple[float, float], tuple[float, float], str]] = []
    unplaced: list[UnplacedLabel] = []
    hidden: list[str] = []
    obstacle_polygons = [np.asarray(polygon, dtype=np.float64) for polygon in obstacles]
    for request in sorted(requests, key=lambda item: (item.priority, item.key)):
        if request.hidden:
            hidden.append(request.key)
            continue
        height = roles[request.role].height_mm
        rect = frames[request.viewport_id].rect
        chosen: tuple[Text, np.ndarray] | None = None
        for candidate in request.candidates:
            text = _candidate_text(request, candidate, height)
            box = np.array(text_box(text, metrics), dtype=np.float64)
            if not inside(box, rect):
                continue
            if any(overlaps(box, other) for other in placed):
                continue
            if any(overlaps(box, obstacle) for obstacle in obstacle_polygons):
                continue
            chosen = (text, box)
            break
        if chosen is None:
            unplaced.append(
                UnplacedLabel(key=request.key, viewport_id=request.viewport_id, text=request.text)
            )
            continue
        text, box = chosen
        placed.append(box)
        texts.append(text)
        if request.leader and text.anchor != request.anchor:
            centre = (float(box[:, 0].mean()), float(box[:, 1].mean()))
            leaders.append((request.anchor, centre, request.key))
    return Placement(
        texts=tuple(texts),
        leaders=tuple(leaders),
        unplaced=tuple(unplaced),
        hidden=tuple(hidden),
    )

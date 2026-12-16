"""Curve data on a plan (T-216 B, contract B10), from the bands' horizontal rows (T-175) over the range.

- An arc: `label.arc` (`{radius}`, `{length}`, the element's whole length) at the middle of its part in the
  range, along the axis and outside the curve first, then `SECOND_ROW_MM` farther out (priority 20).
- A transition: `label.transition` (`{a}`, `{length}`) the same way. A transition whose row has no A (a cubic
  parabola, a Bloss curve) is labelled `label.length` alone.
- Each element boundary in the range: a short tick across the axis at the kernel's point of the boundary, and
  `label.key_point` (`{kind}` from the style's `key_point.<kind>` texts, `{station}` the displayed chainage),
  read along the tick beyond its end outside the curve, else around either end, with a leader (priority
  30). The request's anchor is the tick's outer end, where a leader starts.

R and A are the rows' own numbers: a design's PI radius and sqrt(R L) of its transition, so the label reads
what the designer typed.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.alignment.alignment_design import ChainageBreak, Evaluation
from coypu_design.alignment.bands import HorizontalRow, compute_bands
from coypu_design.alignment.chainage import displayed_station
from coypu_drafting.annotate.candidates import (
    Candidate,
    across_candidates,
    line_candidates,
    point_candidates,
)
from coypu_drafting.annotate.common import (
    ANNOTATION,
    LABEL_GAP_MM,
    LABEL_ROLE,
    Annotation,
    in_rect,
    paper_vector,
    rail_offset_mm,
    track_point,
)
from coypu_drafting.annotate.labels import LabelRequest
from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.formats import style_label
from coypu_drafting.model import Path
from coypu_drafting.transform import ViewTransform
from coypu_kernel.geometry.alignment import Alignment

ELEMENT_PRIORITY: Final = 20
KEY_POINT_PRIORITY: Final = 30
SAMPLE_MM: Final = 2.0
"""The paper spacing of the axis an element's label is laid along."""
STEP_MM: Final = 8.0
"""How far an element's label shifts along the axis between candidates."""
TRANSITIONS: Final = ("clothoid", "cubic_parabola", "bloss")
SECOND_ROW_MM: Final = 4.0
"""After the positions next to the axis, an element's label tries the same ones this much farther out."""


@dataclass(frozen=True)
class KeyPoint:
    """An element boundary: its absolute station and its kind (`ts`, `sc`, ...)."""

    station: float
    kind: str
    turns: str = "straight"
    """The side the curved element next to the boundary turns to (`left`, `right` or `straight`)."""


def _class(kind: str) -> str:
    if kind == "line":
        return "t"
    if kind == "arc":
        return "c"
    return "s"


def horizontal_rows(
    alignment: Alignment, evaluation: Evaluation | None, s_from: float, s_to: float
) -> tuple[HorizontalRow, ...]:
    """The bands' horizontal rows that meet [s_from, s_to], clamped to the alignment."""
    low = max(s_from, float(alignment.horizontal.station_start))
    high = min(s_to, float(alignment.horizontal.station_end))
    if not low < high:
        return ()
    return compute_bands(alignment, evaluation, low, high).horizontal


def key_points(rows: Sequence[HorizontalRow], s_from: float, s_to: float) -> tuple[KeyPoint, ...]:
    """The element boundaries in [s_from, s_to]: where one row ends and the next begins."""
    out = []
    for before, after in zip(rows[:-1], rows[1:], strict=True):
        station = float(before.s1)
        if s_from <= station <= s_to:
            turns = after.direction if after.kind != "line" else before.direction
            out.append(KeyPoint(station, _class(before.kind) + _class(after.kind), turns))
    return tuple(out)


def _axis(alignment: Alignment, low: float, high: float, transform: ViewTransform) -> np.ndarray:
    paper_length = (high - low) * 1000.0 / transform.scale_n
    count = int(min(max(math.ceil(paper_length / SAMPLE_MM), 2), 400))
    stations = np.linspace(low, high, count + 1)
    return transform.to_paper(np.asarray(alignment.horizontal.point(stations), dtype=np.float64))


def _element_request(
    row: HorizontalRow,
    alignment: Alignment,
    s_from: float,
    s_to: float,
    transform: ViewTransform,
    style: DrawingStyle,
    viewport_id: str,
    gap: float,
) -> LabelRequest | None:
    low, high = max(row.s0, s_from), min(row.s1, s_to)
    if not low < high:
        return None
    length = row.s1 - row.s0
    formats = style.number_formats
    if row.kind == "arc" and row.radius is not None:
        text = style_label(style.labels, "label.arc", {"radius": row.radius, "length": length}, formats)
    elif row.kind in TRANSITIONS and row.a is not None:
        text = style_label(style.labels, "label.transition", {"a": row.a, "length": length}, formats)
    elif row.kind in TRANSITIONS:
        text = style_label(style.labels, "label.length", {"length": length}, formats)
    else:
        return None
    path = _axis(alignment, low, high, transform)
    lengths = np.hypot(*np.diff(path, axis=0).T)
    at = float(lengths.sum()) / 2.0
    side = "right" if row.direction == "left" else "left"
    candidates = line_candidates(path, at, side, gap, STEP_MM)
    candidates += line_candidates(path, at, side, gap + SECOND_ROW_MM, STEP_MM)
    if not candidates:
        return None
    middle = (low + high) / 2.0
    anchor = transform.to_paper(track_point(alignment, middle)[0])
    origin = _point_along(path, at)
    shift = origin - anchor
    moved = tuple(
        Candidate((c.offset_mm[0] + shift[0], c.offset_mm[1] + shift[1]), c.rotation_rad, c.justify)
        for c in candidates
    )
    return LabelRequest(
        key=f"element:{viewport_id}:{round(row.s0 * 1000.0)}",
        viewport_id=viewport_id,
        text=text,
        role=LABEL_ROLE,
        face=style.text_roles[LABEL_ROLE].face,
        anchor=(float(anchor[0]), float(anchor[1])),
        candidates=moved,
        priority=ELEMENT_PRIORITY,
    )


def _point_along(path: np.ndarray, distance: float) -> np.ndarray:
    lengths = np.hypot(*np.diff(path, axis=0).T)
    cumulative = np.concatenate([[0.0], np.cumsum(lengths)])
    index = int(min(max(np.searchsorted(cumulative, distance, side="right") - 1, 0), len(lengths) - 1))
    span = lengths[index]
    t = 0.0 if span == 0.0 else (distance - cumulative[index]) / span
    return path[index] + t * (path[index + 1] - path[index])


def curve_annotation(
    alignment: Alignment,
    evaluation: Evaluation | None,
    breaks: Sequence[ChainageBreak],
    s_from: float,
    s_to: float,
    transform: ViewTransform,
    style: DrawingStyle,
    viewport_id: str,
    gauge_mm: float = 1435.0,
) -> Annotation:
    """The curve data of a track over [s_from, s_to] on a plan viewport (contract B10)."""
    rows = horizontal_rows(alignment, evaluation, s_from, s_to)
    if not rows:
        return Annotation()
    rect = transform.frame.rect
    rails = rail_offset_mm(gauge_mm, transform.scale_n)
    gap = rails + LABEL_GAP_MM
    requests: list[LabelRequest] = []
    for row in rows:
        request = _element_request(row, alignment, s_from, s_to, transform, style, viewport_id, gap)
        if request is not None and in_rect(request.anchor, rect):
            requests.append(request)
    items: list[Path] = []
    protected: list[np.ndarray] = []
    formats = style.number_formats
    face = style.text_roles[LABEL_ROLE].face
    half = style.chainage.key_point_tick_mm / 2.0
    reach = max(half, rails)
    for point in key_points(rows, s_from, s_to):
        model_point, left = track_point(alignment, point.station)
        centre = transform.to_paper(model_point)
        normal = paper_vector(transform, left)
        tick = np.array([centre - half * normal, centre + half * normal])
        if not (in_rect(tick[0], rect) and in_rect(tick[1], rect)):
            continue
        key = f"key_point:{viewport_id}:{round(point.station * 1000.0)}"
        items.append(Path(points=tick, closed=False, layer=ANNOTATION, key=key))
        protected.append(tick)
        kind = style_label(style.labels, f"key_point.{point.kind}", {}, formats)
        values = {"kind": kind, "station": displayed_station(breaks, point.station)}
        text = style_label(style.labels, "label.key_point", values, formats)
        outward = -normal if point.turns == "left" else normal
        anchor = centre + reach * outward
        across = -2.0 * reach * outward
        candidates = across_candidates(outward, reach, LABEL_GAP_MM)
        candidates += point_candidates((float(anchor[0]), float(anchor[1])), LABEL_GAP_MM)
        candidates += tuple(
            Candidate((c.offset_mm[0] + across[0], c.offset_mm[1] + across[1]), c.rotation_rad, c.justify)
            for c in point_candidates((float(anchor[0]), float(anchor[1])), LABEL_GAP_MM)
        )
        requests.append(
            LabelRequest(
                key=key,
                viewport_id=viewport_id,
                text=text,
                role=LABEL_ROLE,
                face=face,
                anchor=(float(anchor[0]), float(anchor[1])),
                candidates=candidates,
                priority=KEY_POINT_PRIORITY,
                leader=True,
            )
        )
    return Annotation(paper_items=tuple(items), label_requests=tuple(requests), protected=tuple(protected))

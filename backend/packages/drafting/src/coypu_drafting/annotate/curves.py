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

**Runs of short elements** (T-253 contract 2). Consecutive key points closer than `group_threshold_mm` on
paper (along the axis) form a run, labelled by one group label instead of their own labels and those of the
elements between them: the key points' texts and the elements' texts in station order, joined by
`GROUP_SEPARATOR`. Its anchor is beyond the rails at the run's middle station, where its leader starts; it
reads along the axis there, one corner of its box at the perpendicular foot, in rows `GROUP_ROW_MM` apart,
outward first, then on the other side with its leader from beyond the rails there (priority `GROUP_PRIORITY`).
A run of more than `GROUP_MAX_VALUES` texts is cut into labels of about equal length, none of more than that
many, each anchored at the middle of its own part of the run (T-294): one line of thirteen is wider than the
sheet has room for. The last part is placed first. Each key point keeps its tick. The threshold comes from
the label's height: a key-point label reads across the axis, so along it it takes its box's thickness (the
cap height, the placement allowance and the face's descender) and the gap to its neighbour
(`label_room_mm`), and a run starts below `GROUP_ROOMS` such rooms.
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
    normalised,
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
from coypu_drafting.text import LABEL_ALLOWANCE_MM, FontMetrics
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
GROUP_PRIORITY: Final = 25
"""A run's label is placed after the element labels of the long elements beside it and before the key-point
labels: it has rows far from the axis, they do not."""
GROUP_ROOMS: Final = 2.0
"""A run starts where two key points are closer than two labels' room: each key point keeps room for its own
label beside its tick and for its neighbour's. One room left the 20 to 50 m elements of scenario 1's 1:5000
plans (4 to 10 mm on paper) crowded."""
GROUP_ROW_MM: Final = 4.0
"""The distance between the rows a run's label tries, outward from the rails."""
GROUP_ROWS: Final = 12
GROUP_SEPARATOR: Final = "; "
GROUP_MAX_VALUES: Final = 6
"""The most texts one group label holds."""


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


def element_text(row: HorizontalRow, style: DrawingStyle) -> str | None:
    """An element's label: `label.arc` for an arc, `label.transition` for a transition with an A, else
    `label.length`; None for a straight, which has none."""
    length = row.s1 - row.s0
    formats = style.number_formats
    if row.kind == "arc" and row.radius is not None:
        return style_label(style.labels, "label.arc", {"radius": row.radius, "length": length}, formats)
    if row.kind in TRANSITIONS and row.a is not None:
        return style_label(style.labels, "label.transition", {"a": row.a, "length": length}, formats)
    if row.kind in TRANSITIONS:
        return style_label(style.labels, "label.length", {"length": length}, formats)
    return None


def label_room_mm(style: DrawingStyle, metrics: FontMetrics) -> float:
    """The paper distance along the axis one key-point label takes: read across the axis, its box's thickness
    (the cap height, the placement allowance and the face's descender at that height) and the gap to its
    neighbour. 5.03 mm for the built-in styles' 2.5 mm labels."""
    role = style.text_roles[LABEL_ROLE]
    face = metrics.faces[role.face]
    depth = role.height_mm * (-face.descender) / face.cap_height
    return role.height_mm + LABEL_ALLOWANCE_MM + depth + LABEL_GAP_MM


def group_threshold_mm(style: DrawingStyle, metrics: FontMetrics) -> float:
    """The paper distance under which consecutive key points form a run (T-253 contract 2): `GROUP_ROOMS`
    times `label_room_mm`, 10.05 mm for the built-in styles, so 10.05 m at 1:1000 and 50.3 m at 1:5000."""
    return GROUP_ROOMS * label_room_mm(style, metrics)


def runs(points: Sequence[KeyPoint], threshold_m: float) -> list[list[KeyPoint]]:
    """The key points in runs: each one joins the run before it when it lies less than `threshold_m` along the
    alignment from that run's last point; a key point alone is a run of one."""
    out: list[list[KeyPoint]] = []
    for point in sorted(points, key=lambda item: item.station):
        if out and point.station - out[-1][-1].station < threshold_m:
            out[-1].append(point)
        else:
            out.append([point])
    return out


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
    text = element_text(row, style)
    if text is None:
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


def _key_point_text(point: KeyPoint, breaks: Sequence[ChainageBreak], style: DrawingStyle) -> str:
    formats = style.number_formats
    kind = style_label(style.labels, f"key_point.{point.kind}", {}, formats)
    values = {"kind": kind, "station": displayed_station(breaks, point.station)}
    return style_label(style.labels, "label.key_point", values, formats)


def _outward(point: KeyPoint, normal: np.ndarray) -> np.ndarray:
    return -normal if point.turns == "left" else normal


def _key_point_request(
    point: KeyPoint,
    centre: np.ndarray,
    normal: np.ndarray,
    reach: float,
    text: str,
    key: str,
    face: str,
    viewport_id: str,
) -> LabelRequest:
    outward = _outward(point, normal)
    anchor = centre + reach * outward
    across = -2.0 * reach * outward
    candidates = across_candidates(outward, reach, LABEL_GAP_MM)
    candidates += point_candidates((float(anchor[0]), float(anchor[1])), LABEL_GAP_MM)
    candidates += tuple(
        Candidate((c.offset_mm[0] + across[0], c.offset_mm[1] + across[1]), c.rotation_rad, c.justify)
        for c in point_candidates((float(anchor[0]), float(anchor[1])), LABEL_GAP_MM)
    )
    return LabelRequest(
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


def group_candidates(tangent: np.ndarray, outward: np.ndarray, reach: float) -> tuple[Candidate, ...]:
    """The positions of a run's label, whose anchor lies `reach` outward from the axis, beyond the rails: read
    along the axis (`tangent`, on paper), in `GROUP_ROWS` rows `GROUP_ROW_MM` apart from `LABEL_GAP_MM` beyond
    the rails, outward first, then on the other side, where the leader starts `reach` from the axis on that
    side. In each row the box starts at the perpendicular foot, then ends there, then is centred on it, so the
    leader runs straight out to a corner."""
    rotation = normalised(math.atan2(float(tangent[1]), float(tangent[0])))
    up = np.array([-math.sin(rotation), math.cos(rotation)])
    inner = -2.0 * reach * outward
    out: list[Candidate] = []
    for side, base, leader in (
        (outward, np.zeros(2), None),
        (-outward, inner, (float(inner[0]), float(inner[1]))),
    ):
        vertical = "b" if float(up @ side) > 0.0 else "t"
        for row in range(GROUP_ROWS):
            offset = base + (LABEL_GAP_MM + row * GROUP_ROW_MM) * side
            out.extend(
                Candidate((float(offset[0]), float(offset[1])), rotation, vertical + horizontal, leader)
                for horizontal in ("l", "r", "c")
            )
    return tuple(out)


def _group_requests(
    run: Sequence[KeyPoint],
    rows: Sequence[HorizontalRow],
    alignment: Alignment,
    breaks: Sequence[ChainageBreak],
    transform: ViewTransform,
    style: DrawingStyle,
    viewport_id: str,
    reach: float,
) -> list[LabelRequest]:
    """The labels of a run (contract 2): its key points' and its elements' texts in station order, in one
    label or, over `GROUP_MAX_VALUES` texts, in several. The last part is placed first: a label's first
    position reads on from its foot, so an earlier part placed before it would lie across its leader."""
    first, last = run[0].station, run[-1].station
    parts = [(p.station, 0, p.station, _key_point_text(p, breaks, style)) for p in run]
    for row in rows:
        if first <= row.s0 and row.s1 <= last:
            text = element_text(row, style)
            if text is not None:
                parts.append((row.s0, 1, row.s1, text))
    parts.sort(key=lambda part: part[:2])
    count = math.ceil(len(parts) / GROUP_MAX_VALUES)
    cuts = [round(index * len(parts) / count) for index in range(count + 1)]
    turning = next((p for p in run if p.turns != "straight"), run[0])
    return [
        _group_request(
            [text for _station, _order, _end, text in parts[low:high]],
            parts[low][0],
            parts[high - 1][2],
            turning,
            alignment,
            transform,
            style,
            viewport_id,
            reach,
            GROUP_PRIORITY + (len(parts) - high) / len(parts),
        )
        for low, high in zip(cuts[:-1], cuts[1:], strict=True)
    ]


def _group_request(
    texts: Sequence[str],
    first: float,
    last: float,
    turning: KeyPoint,
    alignment: Alignment,
    transform: ViewTransform,
    style: DrawingStyle,
    viewport_id: str,
    reach: float,
    priority: float,
) -> LabelRequest:
    """One label of `texts` for the stations `first` to `last` of a run, anchored at their middle, `reach`
    outward from the axis, beyond the rails, as a key point's label is. `turning` says which side is
    outward."""
    middle = (first + last) / 2.0
    model_point, left = track_point(alignment, middle)
    normal = paper_vector(transform, left)
    outward = _outward(turning, normal)
    anchor = transform.to_paper(model_point) + reach * outward
    tangent = np.array([normal[1], -normal[0]])
    return LabelRequest(
        key=f"key_point_group:{viewport_id}:{round(first * 1000.0)}",
        viewport_id=viewport_id,
        text=GROUP_SEPARATOR.join(texts),
        role=LABEL_ROLE,
        face=style.text_roles[LABEL_ROLE].face,
        anchor=(float(anchor[0]), float(anchor[1])),
        candidates=group_candidates(tangent, outward, reach),
        priority=priority,
        leader=True,
    )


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
    metrics: FontMetrics | None = None,
) -> Annotation:
    """The curve data of a track over [s_from, s_to] on a plan viewport (contract B10). With `metrics`, runs
    of key points closer than `group_threshold_mm` get one label each (T-253 contract 2)."""
    rows = horizontal_rows(alignment, evaluation, s_from, s_to)
    if not rows:
        return Annotation()
    rect = transform.frame.rect
    rails = rail_offset_mm(gauge_mm, transform.scale_n)
    gap = rails + LABEL_GAP_MM
    items: list[Path] = []
    protected: list[np.ndarray] = []
    face = style.text_roles[LABEL_ROLE].face
    half = style.chainage.key_point_tick_mm / 2.0
    reach = max(half, rails)
    shown: dict[float, tuple[np.ndarray, np.ndarray, str]] = {}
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
        shown[point.station] = (centre, normal, key)
    threshold_m = 0.0
    if metrics is not None:
        threshold_m = group_threshold_mm(style, metrics) * transform.scale_n / 1000.0
    found = runs([point for point in key_points(rows, s_from, s_to) if point.station in shown], threshold_m)
    spans = [(run[0].station, run[-1].station) for run in found if len(run) > 1]
    requests: list[LabelRequest] = []
    for row in rows:
        if any(first <= row.s0 and row.s1 <= last for first, last in spans):
            continue
        request = _element_request(row, alignment, s_from, s_to, transform, style, viewport_id, gap)
        if request is not None and in_rect(request.anchor, rect):
            requests.append(request)
    for run in found:
        if len(run) > 1:
            requests.extend(
                _group_requests(run, rows, alignment, breaks, transform, style, viewport_id, reach)
            )
            continue
        (point,) = run
        centre, normal, key = shown[point.station]
        text = _key_point_text(point, breaks, style)
        requests.append(_key_point_request(point, centre, normal, reach, text, key, face, viewport_id))
    return Annotation(paper_items=tuple(items), label_requests=tuple(requests), protected=tuple(protected))

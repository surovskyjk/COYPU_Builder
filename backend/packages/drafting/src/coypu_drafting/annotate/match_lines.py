"""Match lines (T-216 B, contract B13). A plan viewport with an `AlignmentRange` gets a match line at `s_from`
when another sheet of its set has a plan viewport on the same alignment whose range ends there, and at `s_to`
when one starts there, both within `MATCH_TOL_M` (from the set layout).

The line runs perpendicular to the axis at the kernel's point of the station, across the corridor band (T-263,
contract 6): `half_width_m` either side of the axis, the plan window's band (the corridor's widest section
over the range plus its margin, as the strips are fitted), and on one side on beyond the band for its label,
on `annotation.match_line` (or `annotation` in a style without it). The label goes on the side with more room
in the frame, and the line is cut to the frame. Its label is `label.match_line` (`{station}` the displayed
chainage, `{sheet}` the other sheet's code, else its number) along that part of the line, on the side inside
the range first (priority 5). The first matching sheet in set order is named. A range end with no neighbour
gets none.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Final

import numpy as np

from coypu_design.alignment.alignment_design import ChainageBreak
from coypu_design.alignment.chainage import displayed_station
from coypu_drafting.annotate.candidates import line_candidates
from coypu_drafting.annotate.common import (
    LABEL_GAP_MM,
    LABEL_ROLE,
    Annotation,
    clip_line,
    layer_or_annotation,
    paper_vector,
    track_point,
)
from coypu_drafting.annotate.labels import LabelRequest
from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.formats import style_label
from coypu_drafting.model import Path
from coypu_drafting.text import FontMetrics, text_width
from coypu_drafting.transform import ViewTransform
from coypu_drafting.view import SetLayout, SheetInfo
from coypu_kernel.geometry.alignment import Alignment

MATCH_TOL_M: Final = 1e-6
PRIORITY: Final = 5
LAYER: Final = "annotation.match_line"
STEP_MM: Final = 10.0


def neighbours(
    layout: SetLayout, sheet_id: str, alignment_id: str, s_from: float, s_to: float
) -> tuple[SheetInfo | None, SheetInfo | None]:
    """The sheets whose plan range on the alignment ends at `s_from` and starts at `s_to`: the first of each
    in set order, None when there is none."""
    before: SheetInfo | None = None
    after: SheetInfo | None = None
    for sheet in layout.sheets:
        if sheet.id == sheet_id:
            continue
        for viewport in sheet.viewports:
            if viewport.kind != "plan" or viewport.alignment_id != alignment_id or viewport.range is None:
                continue
            low, high = viewport.range
            if before is None and abs(high - s_from) <= MATCH_TOL_M:
                before = sheet
            if after is None and abs(low - s_to) <= MATCH_TOL_M:
                after = sheet
    return before, after


def _segment(
    centre: np.ndarray, normal: np.ndarray, low: float, high: float, rect: tuple[float, float, float, float]
) -> np.ndarray | None:
    """The part inside `rect` of the segment from `centre + low * normal` to `centre + high * normal`."""
    line = clip_line(centre, normal, rect)
    if line is None:
        return None
    start = max(low, float((line[0] - centre) @ normal))
    end = min(high, float((line[1] - centre) @ normal))
    if not start < end:
        return None
    return np.array([centre + start * normal, centre + end * normal], dtype=np.float64)


def _room(
    centre: np.ndarray, normal: np.ndarray, rect: tuple[float, float, float, float]
) -> tuple[float, float]:
    """How far the frame reaches from `centre` along `-normal` and along `normal`."""
    line = clip_line(centre, normal, rect)
    if line is None:
        return 0.0, 0.0
    return -float((line[0] - centre) @ normal), float((line[1] - centre) @ normal)


def match_line_annotation(
    alignment: Alignment,
    breaks: Sequence[ChainageBreak],
    alignment_id: str,
    s_from: float,
    s_to: float,
    layout: SetLayout,
    sheet_id: str,
    transform: ViewTransform,
    style: DrawingStyle,
    viewport_id: str,
    metrics: FontMetrics,
    half_width_m: float,
) -> Annotation:
    """The match lines of a plan viewport's range (contract B13), across a band `half_width_m` either side
    of the axis (T-263)."""
    before, after = neighbours(layout, sheet_id, alignment_id, s_from, s_to)
    layer = layer_or_annotation(style, LAYER)
    role = style.text_roles[LABEL_ROLE]
    face = role.face
    band_mm = half_width_m * 1000.0 / transform.frame.scale_n
    items: list[Path] = []
    requests: list[LabelRequest] = []
    protected: list[np.ndarray] = []
    for station, other, inward in ((s_from, before, 1.0), (s_to, after, -1.0)):
        if other is None:
            continue
        point, left = track_point(alignment, station)
        heading = np.array([left[1], -left[0]])
        centre = transform.to_paper(point)
        normal = paper_vector(transform, left)
        values = {"station": displayed_station(breaks, station), "sheet": other.label}
        text = style_label(style.labels, "label.match_line", values, style.number_formats)
        label_mm = text_width(metrics, text, role.height_mm, face) + 2.0 * LABEL_GAP_MM
        below, above = _room(centre, normal, transform.frame.rect)
        way = normal if above >= below else -normal
        line = _segment(centre, way, -band_mm, band_mm + label_mm, transform.frame.rect)
        if line is None:
            continue
        key = f"match_line:{viewport_id}:{round(station * 1000.0)}"
        items.append(Path(points=line, closed=False, layer=layer, key=key))
        protected.append(line)
        length = float(math.hypot(*(line[1] - line[0])))
        middle = float((centre + (band_mm + 0.5 * label_mm) * way - line[0]) @ way)
        at = min(max(middle, 0.0), length)
        along = paper_vector(transform, inward * heading)
        direction = line[1] - line[0]
        side = "left" if direction[0] * along[1] - direction[1] * along[0] > 0.0 else "right"
        candidates = line_candidates(line, at, side, LABEL_GAP_MM, STEP_MM)
        anchor = line[0] + at * (line[1] - line[0]) / length
        requests.append(
            LabelRequest(
                key=key,
                viewport_id=viewport_id,
                text=text,
                role=LABEL_ROLE,
                face=face,
                anchor=(float(anchor[0]), float(anchor[1])),
                candidates=candidates,
                priority=PRIORITY,
            )
        )
    return Annotation(paper_items=tuple(items), label_requests=tuple(requests), protected=tuple(protected))

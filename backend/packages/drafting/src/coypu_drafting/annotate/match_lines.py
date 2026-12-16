"""Match lines (T-216 B, contract B13). A plan viewport with an `AlignmentRange` gets a match line at `s_from`
when another sheet of its set has a plan viewport on the same alignment whose range ends there, and at `s_to`
when one starts there, both within `MATCH_TOL_M` (from the set layout).

The line runs perpendicular to the axis at the kernel's point of the station, across the whole frame, on
`annotation.match_line` (or `annotation` in a style without it). Its label is `label.match_line` (`{station}`
the displayed chainage, `{sheet}` the other sheet's number) along the line, on the side inside the range
first (priority 5). The first matching sheet in set order is named. A range end with no neighbour gets none.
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
from coypu_drafting.transform import ViewTransform
from coypu_drafting.view import SetLayout, SheetInfo
from coypu_kernel.geometry.alignment import Alignment

MATCH_TOL_M: Final = 1e-6
PRIORITY: Final = 5
LAYER: Final = "annotation.match_line"
STEP_MM: Final = 10.0
LABEL_INSET_MM: Final = 15.0
"""How far from the line's end, along the line, its label is first tried."""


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
) -> Annotation:
    """The match lines of a plan viewport's range (contract B13)."""
    before, after = neighbours(layout, sheet_id, alignment_id, s_from, s_to)
    layer = layer_or_annotation(style, LAYER)
    face = style.text_roles[LABEL_ROLE].face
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
        line = clip_line(centre, normal, transform.frame.rect)
        if line is None:
            continue
        key = f"match_line:{viewport_id}:{round(station * 1000.0)}"
        items.append(Path(points=line, closed=False, layer=layer, key=key))
        protected.append(line)
        values = {"station": displayed_station(breaks, station), "sheet": str(other.number)}
        text = style_label(style.labels, "label.match_line", values, style.number_formats)
        length = float(math.hypot(*(line[1] - line[0])))
        at = min(LABEL_INSET_MM, length / 2.0)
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

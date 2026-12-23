"""Chainage on a plan (T-216 B, contract B9; ADR 0023 §6, D42): every chainage a drawing shows goes through
the design's chainage breaks.

- Major ticks every `major_m` of the style (100 m by default) carry a label; minor ticks every `minor_m`
  (20 m) carry none. Their stations are those of `displayed_grid` whose displayed chainage is a multiple of
  the spacing, so a tick is where the shown kilometre is round, not the absolute station.
- A tick crosses the axis at the kernel's point of its absolute station, perpendicular to the axis, with its
  length in paper millimetres.
- A label (`label.chainage`, `{station}` the displayed chainage) reads along the tick, beyond its end: on the
  left of increasing station first, then on the right (priority 10). Beyond the end means past the tick and
  past the running rails, whichever reaches farther. Where neither side is free, the label stands `FAR_MM`
  beyond that end, left then right, with a leader from it (T-305).
- At a chainage break the tick carries `label.chainage_break` (`{back} = {ahead}`).

A tick whose ends do not both lie in the frame is not drawn, since paper items are not clipped. The ticks
are protected segments of the viewport, so no other label covers them.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

import numpy as np

from coypu_design.alignment.alignment_design import ChainageBreak
from coypu_design.alignment.chainage import displayed_station
from coypu_design.sections.sweep import MIN_SPACING_M, displayed_grid
from coypu_drafting.annotate.candidates import across_candidates, far_candidates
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

PRIORITY: Final = 10
FAR_MM: Final = 8.0
"""How far beyond the tick a label with a leader starts, on paper."""
MULTIPLE_TOL_M: Final = 1e-6
"""A displayed chainage within this of a multiple of the spacing is that multiple."""


def chainage_stations(
    s_from: float, s_to: float, spacing_m: float, breaks: Sequence[ChainageBreak] = ()
) -> np.ndarray:
    """The absolute stations in [s_from, s_to] whose displayed chainage is a multiple of `spacing_m`: the
    stations of `displayed_grid` less its range ends and break stations where those are not multiples."""
    if not (s_from < s_to and spacing_m >= MIN_SPACING_M):
        return np.empty(0)
    grid = displayed_grid(s_from, s_to, spacing_m, breaks)
    kept = []
    for station in grid:
        shown = displayed_station(breaks, float(station))
        if abs(shown - spacing_m * round(shown / spacing_m)) <= MULTIPLE_TOL_M:
            kept.append(float(station))
    return np.asarray(kept, dtype=np.float64)


def _tick(alignment: Alignment, station: float, transform: ViewTransform, length_mm: float):
    point, left = track_point(alignment, station)
    centre = transform.to_paper(point)
    normal = paper_vector(transform, left)
    half = length_mm / 2.0
    return centre, normal, np.array([centre - half * normal, centre + half * normal])


def chainage_annotation(
    alignment: Alignment,
    breaks: Sequence[ChainageBreak],
    s_from: float,
    s_to: float,
    transform: ViewTransform,
    style: DrawingStyle,
    viewport_id: str,
    gauge_mm: float = 1435.0,
) -> Annotation:
    """The chainage of a track over [s_from, s_to] on a plan viewport (contract B9)."""
    spec = style.chainage
    rect = transform.frame.rect
    low = max(s_from, float(alignment.horizontal.station_start))
    high = min(s_to, float(alignment.horizontal.station_end))
    if not low < high:
        return Annotation()
    break_stations = [item for item in sorted(breaks, key=lambda b: b.station) if low <= item.station <= high]
    at_break = [item.station for item in break_stations]

    def is_break(station: float) -> bool:
        return any(abs(station - other) <= MULTIPLE_TOL_M for other in at_break)

    majors = [s for s in chainage_stations(low, high, spec.major_m, breaks) if not is_break(s)]
    minors = [
        s
        for s in chainage_stations(low, high, spec.minor_m, breaks)
        if not is_break(s) and not any(abs(s - major) <= MULTIPLE_TOL_M for major in majors)
    ]
    rails = rail_offset_mm(gauge_mm, transform.scale_n)
    formats = style.number_formats
    face = style.text_roles[LABEL_ROLE].face
    items: list[Path] = []
    requests: list[LabelRequest] = []
    protected: list[np.ndarray] = []
    entries = [(s, "minor", None) for s in minors] + [(s, "major", None) for s in majors]
    entries += [(item.station, "break", item) for item in break_stations]
    for station, kind, crossing in sorted(entries, key=lambda entry: entry[0]):
        length = spec.minor_tick_mm if kind == "minor" else spec.major_tick_mm
        _centre, normal, tick = _tick(alignment, station, transform, length)
        if not (in_rect(tick[0], rect) and in_rect(tick[1], rect)):
            continue
        millimetres = round(station * 1000.0)
        key = f"chainage:{viewport_id}:{millimetres}"
        items.append(Path(points=tick, closed=False, layer=ANNOTATION, key=key))
        protected.append(tick)
        if kind == "minor":
            continue
        if crossing is None:
            text = style_label(
                style.labels, "label.chainage", {"station": displayed_station(breaks, station)}, formats
            )
        else:
            values = {"back": crossing.back, "ahead": crossing.ahead}
            text = style_label(style.labels, "label.chainage_break", values, formats)
        reach = max(length / 2.0, rails)
        anchor = _centre + reach * normal
        requests.append(
            LabelRequest(
                key=key,
                viewport_id=viewport_id,
                text=text,
                role=LABEL_ROLE,
                face=face,
                anchor=(float(anchor[0]), float(anchor[1])),
                candidates=(
                    *across_candidates(normal, reach, LABEL_GAP_MM),
                    *far_candidates(normal, reach, FAR_MM),
                ),
                priority=PRIORITY,
            )
        )
    return Annotation(paper_items=tuple(items), label_requests=tuple(requests), protected=tuple(protected))

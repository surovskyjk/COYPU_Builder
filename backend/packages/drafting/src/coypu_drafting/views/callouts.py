"""The callouts of details on their parents (ADR 0023 §4; T-218 B, contract B8): a sheet annotator.

For each viewport of the sheet, the details its set lists for it (`SetLayout.details_of`) are called out on
it, in paper millimetres through the parent's own transform, on `annotation.callout`:

- **a plan detail**: its model box (the target `WorldBox`'s four corners) mapped by the parent's transform and
  clipped to the parent's frame (unchanged when it lies inside), drawn as a polyline back to its first corner
  (an open path, so the labels inside the box are not kept out of it), keyed
  `callout:<parent viewport>:<detail sheet>:<detail viewport>`;
- **a section detail**: a cut line across its track at its station, `CUT_HALF_MM` each side of the axis,
  with an arrow at each end pointing towards increasing station (a section is seen that way), keyed as
  above, the arrows with `:arrow:0` and `:arrow:1`.

Each callout has the text `label.callout` (`{label}`), or `label.callout_sheet` (`{label}`, `{sheet}` the
detail's sheet number) when the detail is on another sheet, keyed `callout_label:<parent viewport>:<detail
viewport>`: beside the box's upper right corner, or beyond the cut line's left end, kept in the frame.

A parent must have the plan's frame (a plan, or a plan detail). Another parent gives
`drawing.callout_unavailable {label, kind}`; a callout that misses the parent's frame, or a section detail
whose track the sheet's variant lacks, gives `drawing.callout_outside {label}`.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Final

import numpy as np

from coypu_drafting.annotate.common import layer_or_annotation, paper_vector, track_point
from coypu_drafting.formats import style_label
from coypu_drafting.model import DrawingIssue, Fill, Path, Stations, Text, ViewportFrame, WorldBox
from coypu_drafting.text import text_box
from coypu_drafting.transform import ViewTransform
from coypu_drafting.view import DetailInfo, PaperItem, SheetContext, register_sheet_annotator

LAYER: Final = "annotation.callout"
CUT_HALF_MM: Final = 10.0
ARROW_MM: Final = 2.5
ARROW_HALF_MM: Final = 0.8
LABEL_GAP_MM: Final = 1.0
ROLE: Final = "label"
INSIDE_EPS: Final = 1e-9


def clip_to_rect(points: np.ndarray, rect: tuple[float, float, float, float]) -> np.ndarray:
    """A convex polygon clipped to an axis-aligned rectangle (Sutherland and Hodgman); unchanged when it lies
    inside."""
    x, y, width, height = rect
    low = np.array([x, y])
    high = np.array([x + width, y + height])
    if np.all(points >= low - INSIDE_EPS) and np.all(points <= high + INSIDE_EPS):
        return points
    ring = [tuple(map(float, p)) for p in points]
    for axis, bound, keep_above in (
        (0, x, True),
        (0, x + width, False),
        (1, y, True),
        (1, y + height, False),
    ):
        out: list[tuple[float, float]] = []
        for k, current in enumerate(ring):
            previous = ring[k - 1]
            inside_now = current[axis] >= bound if keep_above else current[axis] <= bound
            inside_before = previous[axis] >= bound if keep_above else previous[axis] <= bound
            if inside_now != inside_before:
                t = (bound - previous[axis]) / (current[axis] - previous[axis])
                out.append(
                    (
                        previous[0] + t * (current[0] - previous[0]),
                        previous[1] + t * (current[1] - previous[1]),
                    )
                )
            if inside_now:
                out.append(current)
        ring = out
        if not ring:
            break
    return np.array(ring, dtype=np.float64).reshape(-1, 2)


def _inside(box: np.ndarray, rect: tuple[float, float, float, float]) -> bool:
    x, y, width, height = rect
    return bool(
        box[:, 0].min() >= x - INSIDE_EPS
        and box[:, 0].max() <= x + width + INSIDE_EPS
        and box[:, 1].min() >= y - INSIDE_EPS
        and box[:, 1].max() <= y + height + INSIDE_EPS
    )


def _label(
    ctx: SheetContext,
    detail: DetailInfo,
    parent: str,
    candidates: Sequence[tuple[tuple[float, float], str]],
    rect: tuple[float, float, float, float],
) -> Text:
    style = ctx.style
    role = style.text_roles[ROLE if ROLE in style.text_roles else sorted(style.text_roles)[0]]
    if detail.sheet_id == ctx.sheet.id:
        text = style_label(style.labels, "label.callout", {"label": detail.label}, style.number_formats)
    else:
        text = style_label(
            style.labels,
            "label.callout_sheet",
            {"label": detail.label, "sheet": str(detail.sheet_number)},
            style.number_formats,
        )
    chosen = None
    for anchor, justify in candidates:
        item = Text(
            text=text,
            anchor=(float(anchor[0]), float(anchor[1])),
            height_mm=role.height_mm,
            rotation_rad=0.0,
            justify=justify,
            role=role.name,
            face=role.face,
            layer=layer_or_annotation(style, LAYER),
            key=f"callout_label:{parent}:{detail.viewport_id}",
        )
        chosen = chosen or item
        if _inside(np.array(text_box(item, ctx.metrics), dtype=np.float64), rect):
            return item
    assert chosen is not None
    return chosen


def _box_callout(
    ctx: SheetContext, detail: DetailInfo, frame: ViewportFrame, transform: ViewTransform
) -> list[PaperItem]:
    box = detail.target
    assert isinstance(box, WorldBox)
    corners = np.array(
        [[box.e0, box.n0], [box.e1, box.n0], [box.e1, box.n1], [box.e0, box.n1]], dtype=np.float64
    )
    paper = clip_to_rect(transform.to_paper(corners), frame.rect)
    if len(paper) < 3:
        return []
    key = f"callout:{frame.viewport_id}:{detail.sheet_id}:{detail.viewport_id}"
    ring = np.vstack([paper, paper[:1]])
    outline = Path(points=ring, closed=False, layer=layer_or_annotation(ctx.style, LAYER), key=key)
    top = paper[np.lexsort((paper[:, 0], paper[:, 1]))[-1]]
    right = paper[np.lexsort((paper[:, 1], paper[:, 0]))[-1]]
    gap = LABEL_GAP_MM
    candidates = (
        ((top[0] + gap, top[1] + gap), "bl"),
        ((top[0] - gap, top[1] + gap), "br"),
        ((right[0] + gap, right[1] - gap), "tl"),
        ((top[0] - gap, top[1] - gap), "tr"),
    )
    return [outline, _label(ctx, detail, frame.viewport_id, candidates, frame.rect)]


def _arrow(tip_base: np.ndarray, along: np.ndarray, across: np.ndarray) -> np.ndarray:
    return np.array(
        [
            tip_base + ARROW_MM * along,
            tip_base + ARROW_HALF_MM * across,
            tip_base - ARROW_HALF_MM * across,
        ],
        dtype=np.float64,
    )


def _cut_callout(
    ctx: SheetContext, detail: DetailInfo, frame: ViewportFrame, transform: ViewTransform
) -> list[PaperItem] | None:
    target = detail.target
    assert isinstance(target, Stations)
    tracks = {track.id: track for track in ctx.view.plan_tracks()}
    track = tracks.get(target.alignment_id)
    if track is None or not target.stations:
        return None
    station = float(target.stations[0])
    if not float(track.alignment.station_start) <= station <= float(track.alignment.station_end):
        return None
    point, normal = track_point(track.alignment, station)
    centre = transform.to_paper(point)
    across = paper_vector(transform, normal)
    along = np.array([across[1], -across[0]])
    if not (
        frame.rect[0] <= centre[0] <= frame.rect[0] + frame.rect[2]
        and frame.rect[1] <= centre[1] <= frame.rect[1] + frame.rect[3]
    ):
        return None
    ends = (centre + CUT_HALF_MM * across, centre - CUT_HALF_MM * across)
    layer = layer_or_annotation(ctx.style, LAYER)
    key = f"callout:{frame.viewport_id}:{detail.sheet_id}:{detail.viewport_id}"
    pen_colour = ctx.style.layer(layer).pen.colour
    items: list[PaperItem] = [Path(points=np.array(ends), closed=False, layer=layer, key=key)]
    for index, end in enumerate(ends):
        items.append(
            Path(
                points=_arrow(end, along, across),
                closed=True,
                layer=layer,
                fill=Fill("solid", pen_colour),
                key=f"{key}:arrow:{index}",
            )
        )
    beyond = ends[0] + LABEL_GAP_MM * across
    justify = "bc" if across[1] >= 0.0 else "tc"
    if abs(across[0]) > math.sqrt(0.5):
        justify = "ml" if across[0] > 0.0 else "mr"
    items.append(_label(ctx, detail, frame.viewport_id, ((beyond, justify),), frame.rect))
    return items


def callout_annotation(ctx: SheetContext) -> tuple[list[PaperItem], list[DrawingIssue]]:
    """The callouts of the details of every viewport of the sheet (module docstring)."""
    items: list[PaperItem] = []
    issues: list[DrawingIssue] = []
    frames = {frame.viewport_id: frame for frame in ctx.frames}
    for viewport in ctx.sheet.viewports:
        details = ctx.layout.details_of(ctx.sheet.id, viewport.id)
        if not details:
            continue
        frame = frames[viewport.id]
        if frame.space != "crs":
            for detail in details:
                issues.append(
                    DrawingIssue(
                        "drawing.callout_unavailable",
                        {"label": detail.label, "kind": viewport.kind},
                        viewport.id,
                    )
                )
            continue
        transform = ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)
        for detail in details:
            found: list[PaperItem] | None = None
            if isinstance(detail.target, WorldBox):
                found = _box_callout(ctx, detail, frame, transform) or None
            elif isinstance(detail.target, Stations):
                found = _cut_callout(ctx, detail, frame, transform)
            if found is None:
                issues.append(DrawingIssue("drawing.callout_outside", {"label": detail.label}, viewport.id))
                continue
            items.extend(found)
    return items, issues


register_sheet_annotator(callout_annotation)

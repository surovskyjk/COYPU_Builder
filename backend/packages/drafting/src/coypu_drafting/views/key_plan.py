"""The key plan (T-284, contract 3), registered for the kind `key_plan`: where the plan sheets of a set lie.

It draws the variant's tracks, north up, and on them the frame of every plan viewport of the set's sheets,
each named by its sheet's number. A frame is the viewport's rectangle in the model, placed by the plan view's
own frame resolver (its range, its orientation, its scale), so it is what that sheet shows. Frames that
coincide (the same strip drawn once per stage) are drawn once, with the numbers of all their sheets.

The scale is the largest of the preferred scales at which every frame fits the viewport less `MARGIN_MM`; it
is written in the lower left corner. A set without a plan viewport is fitted to its tracks. The tracks are cut
at the viewport's edge, which is drawn as a thin outline. The key plan is a figure of the sheet, not a view of
the model: it is drawn in paper millimetres, so it adds nothing to the model space of a DXF.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_drafting.annotate.common import LABEL_ROLE, layer_or_annotation
from coypu_drafting.formats import style_label
from coypu_drafting.model import DrawingIssue, Path, Symbol, Text, Viewport
from coypu_drafting.text import text_width
from coypu_drafting.transform import ViewTransform
from coypu_drafting.view import (
    ComposeContext,
    DrawingView,
    SetLayout,
    ViewContent,
    frame_resolver,
    register_view,
)

KIND: Final = "key_plan"
LAYER: Final = "key_plan"
TRACK_LAYER: Final = "track.axis"
NORTH_SYMBOL: Final = "north_arrow"
MARGIN_MM: Final = 6.0
"""The room between the frames and the viewport's edge, where their numbers stand."""
LABEL_GAP_MM: Final = 1.0
CORNER_MM: Final = 2.0
"""The scale's distance from the two edges of its corner."""
NORTH_MM: Final = 8.0
"""How far the north arrow stands from the viewport's top right corner."""
TRACK_STEP_MM: Final = 1.0
MAX_POINTS: Final = 4000
SAME_M: Final = 0.01

Rect = tuple[float, float, float, float]


@dataclass(frozen=True, eq=False)
class SheetFrame:
    """A plan sheet's frame: the numbers of the sheets it belongs to, and its corners in the model (E, N),
    counter-clockwise from the lower left corner of the sheet's viewport."""

    labels: tuple[str, ...]
    corners: np.ndarray


def sheet_frames(view: DrawingView, layout: SetLayout) -> tuple[SheetFrame, ...]:
    """The frame of every plan viewport of the set's sheets, in set order, the coinciding ones once."""
    resolver = frame_resolver("plan")
    found: list[SheetFrame] = []
    for info in layout.sheets:
        for viewport in info.plans:
            if resolver is None:
                continue
            frame, _issues = resolver(view, viewport)
            transform = ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)
            x, y, width, height = frame.rect
            corners = transform.to_model(
                [[x, y], [x + width, y], [x + width, y + height], [x, y + height]],
            )
            for index, other in enumerate(found):
                if np.max(np.abs(other.corners - corners)) <= SAME_M:
                    if info.label not in other.labels:
                        found[index] = SheetFrame((*other.labels, info.label), other.corners)
                    break
            else:
                found.append(SheetFrame((info.label,), corners))
    return tuple(found)


def fitting_scale(needed: float) -> int:
    """The largest preferred scale (1, 2 or 5 times a power of ten) of at least 1:`needed`."""
    power = 1
    while True:
        for step in (1, 2, 5):
            if step * power >= needed - 1e-9:
                return step * power
        power *= 10


@dataclass(frozen=True)
class KeyFit:
    """How the key plan lies in its viewport: 1:`scale_n`, north up, `centre` (E, N) amid `rect`."""

    rect: Rect
    scale_n: int
    centre: tuple[float, float]

    def to_paper(self, points: np.ndarray) -> np.ndarray:
        x, y, width, height = self.rect
        middle = np.array([x + width / 2.0, y + height / 2.0])
        offset = np.asarray(points, dtype=np.float64) - np.asarray(self.centre)
        return middle + offset * 1000.0 / self.scale_n


def _tracks(view: DrawingView) -> list[np.ndarray]:
    out = []
    for track in view.plan_tracks():
        start, end = float(track.alignment.station_start), float(track.alignment.station_end)
        count = int(min(max(math.ceil((end - start) / 5.0), 2), MAX_POINTS))
        out.append(
            np.asarray(track.alignment.horizontal.point(np.linspace(start, end, count + 1)), dtype=np.float64)
        )
    return out


def key_fit(rect: Rect, points: np.ndarray) -> KeyFit:
    """The fit of `points` (E, N) in `rect` less its margin."""
    low, high = points.min(axis=0), points.max(axis=0)
    room = (max(rect[2] - 2.0 * MARGIN_MM, 1.0), max(rect[3] - 2.0 * MARGIN_MM, 1.0))
    needed = max((high[0] - low[0]) * 1000.0 / room[0], (high[1] - low[1]) * 1000.0 / room[1], 1.0)
    return KeyFit(rect, fitting_scale(needed), (float(low[0] + high[0]) / 2.0, float(low[1] + high[1]) / 2.0))


def clipped(points: np.ndarray, rect: Rect) -> list[np.ndarray]:
    """The parts of a polyline inside `rect` (Liang and Barsky, segment by segment)."""
    x, y, width, height = rect
    parts: list[np.ndarray] = []
    current: list[np.ndarray] = []
    for a, b in zip(points[:-1], points[1:], strict=True):
        low, high = 0.0, 1.0
        delta = b - a
        for p, d, lo, hi in ((a[0], delta[0], x, x + width), (a[1], delta[1], y, y + height)):
            if abs(d) < 1e-15:
                if not lo <= p <= hi:
                    low, high = 1.0, 0.0
                continue
            t0, t1 = sorted(((lo - p) / d, (hi - p) / d))
            low, high = max(low, t0), min(high, t1)
        if low >= high:
            if len(current) > 1:
                parts.append(np.array(current))
            current = []
            continue
        if not current:
            current = [a + low * delta]
        current.append(a + high * delta)
        if high < 1.0:
            parts.append(np.array(current))
            current = []
    if len(current) > 1:
        parts.append(np.array(current))
    return parts


class KeyPlanComposer:
    def compose(self, view: DrawingView, viewport: Viewport, ctx: ComposeContext) -> ViewContent:
        style = ctx.style
        rect = viewport.rect
        frames = sheet_frames(view, ctx.layout)
        tracks = _tracks(view)
        shown = [frame.corners for frame in frames] or tracks
        if not shown:
            return ViewContent(issues=(DrawingIssue("drawing.key_plan_empty", {}, viewport.id),))
        issues = () if frames else (DrawingIssue("drawing.key_plan_no_plans", {}, viewport.id),)
        fit = key_fit(rect, np.vstack(shown))
        key = f"key_plan:{viewport.id}"
        x, y, width, height = rect
        layer = layer_or_annotation(style, LAYER)
        outline = np.array(
            [(x, y), (x + width, y), (x + width, y + height), (x, y + height)], dtype=np.float64
        )
        items: list[Path | Text | Symbol] = [
            Path(points=outline, closed=True, layer=layer, key=f"{key}:outline")
        ]
        for line in tracks:
            for part in clipped(fit.to_paper(line), rect):
                items.append(
                    Path(
                        points=part,
                        closed=False,
                        layer=layer_or_annotation(style, TRACK_LAYER),
                        key=f"{key}:track",
                    )
                )
        role = style.text_roles[LABEL_ROLE]
        for frame in frames:
            corners = fit.to_paper(frame.corners)
            text = ", ".join(frame.labels)
            items.append(Path(points=corners, closed=True, layer=layer, key=f"{key}:frame:{text}"))
            items.append(_frame_label(text, corners, role, layer, ctx, key))
        items.append(
            Text(
                text=style_label(style.labels, "label.scale", {"n": fit.scale_n}, style.number_formats),
                anchor=(x + CORNER_MM, y + CORNER_MM),
                height_mm=role.height_mm,
                rotation_rad=0.0,
                justify="bl",
                role=role.name,
                face=role.face,
                layer=layer,
                key=f"{key}:scale",
            )
        )
        if NORTH_SYMBOL in style.symbols:
            items.append(
                Symbol(
                    name=NORTH_SYMBOL,
                    at=(x + width - NORTH_MM, y + height - NORTH_MM),
                    rotation_rad=0.0,
                    scale=1.0,
                    layer=layer,
                    key=f"{key}:north",
                )
            )
        return ViewContent(paper_items=tuple(items), issues=issues)


def _frame_label(text: str, corners: np.ndarray, role, layer: str, ctx: ComposeContext, key: str) -> Text:
    """A frame's number, level, beyond the middle of the higher of the frame's two long edges."""
    edges = [(corners[index], corners[(index + 1) % 4]) for index in range(4)]
    edges.sort(key=lambda edge: (-round(float(np.hypot(*(edge[1] - edge[0]))), 6), -(edge[0] + edge[1])[1]))
    start, end = edges[0]
    middle = (start + end) / 2.0
    outward = middle - corners.mean(axis=0)
    outward = outward / max(float(np.hypot(*outward)), 1e-9)
    half_width = text_width(ctx.metrics, text, role.height_mm, role.face) / 2.0
    reach = abs(outward[0]) * half_width + abs(outward[1]) * role.height_mm / 2.0 + LABEL_GAP_MM
    at = middle + reach * outward
    return Text(
        text=text,
        anchor=(float(at[0]), float(at[1])),
        height_mm=role.height_mm,
        rotation_rad=0.0,
        justify="mc",
        role=role.name,
        face=role.face,
        layer=layer,
        key=f"{key}:number:{text}",
    )


register_view(KIND, KeyPlanComposer())

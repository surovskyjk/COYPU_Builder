"""The marks a drafter sets on a sheet (T-284, contract 4): revision clouds, detail callouts and notes, drawn
by a sheet annotator over the viewports, in paper millimetres.

- **A cloud** is a closed row of arcs bulging out of its rectangle, about `CLOUD_ARC_MM` wide each, in the
  style's `thick` pen, with the letter of its revision in a triangle at its text point: the mark's own text,
  or the sheet's latest revision when it has none. A letter that is no revision of the sheet, or a sheet with
  no revision to name, gives `drawing.mark_revision`.
- **A callout** is a rectangle, or a circle around it, on the callouts' layer, a leader and the name of what
  it shows: `mark.callout` (`{label} / {sheet}`: "1 / 12") for a target on another sheet, the label alone for
  one on the same sheet. The label is the mark's own text, else the target detail's, else the number of the
  target viewport. A target the set no longer holds gives `drawing.callout_target_missing`, and the callout
  stands with a question mark, so that the drawing shows the gap.
- **A note** is its text, one line for each of its lines, with a leader and an arrow head at its point.

A callout's or a note's text that would lie across a line of another mark is drawn beside its place instead,
at the nearest free of `SHIFTS_MM` in eight directions, with its leader (T-305). The mark keeps its own point,
so it returns when the other mark moves away; with no free place it is drawn where it was put.

The items of mark `m` are keyed `mark:<m>:<part>`, by which the client selects and moves it. The marks lie on
the paper and not in a viewport, so a viewport that is moved or rescaled leaves them where they are.

The labels avoid the marks (T-294): their texts and their filled or closed shapes as the sheet's other
obstacles, and their lines (`mark_lines`) where there is room. A label may lie inside a cloud, not across it.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import replace
from typing import Final

import numpy as np

from coypu_drafting.annotate.candidates import DIRECTIONS
from coypu_drafting.annotate.common import layer_or_annotation
from coypu_drafting.annotate.labels import Shape, segments_of, shapes_overlap
from coypu_drafting.formats import style_label
from coypu_drafting.model import DrawingIssue, Fill, Mark, Path, Text
from coypu_drafting.text import text_box, text_width
from coypu_drafting.view import PaperItem, SheetContext, register_sheet_annotator

LAYER: Final = "annotation"
CALLOUT_LAYER: Final = "annotation.callout"
ROLE: Final = "note"
FALLBACK_ROLE: Final = "label"
CLOUD_PEN: Final = "thick"
CLOUD_ARC_MM: Final = 8.0
CLOUD_BULGE: Final = 0.3
"""An arc's height over its chord."""
ARC_STEPS: Final = 8
CIRCLE_STEPS: Final = 72
TRIANGLE_MM: Final = 9.0
"""The side of a revision's triangle, for a letter; a longer text takes a larger one."""
ARROW_MM: Final = 2.5
ARROW_HALF_MM: Final = 0.5
LANDING_GAP_MM: Final = 1.0
LINE_FACTOR: Final = 1.6
SHIFTS_MM: Final = (4.0, 8.0, 12.0, 16.0)
UNKNOWN: Final = "?"
KEY_PREFIX: Final = "mark:"
OUTLINE_SUFFIXES: Final = (":outline", ":triangle")
LEADER_SUFFIXES: Final = (":leader",)


def _arc(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The points of the arc from `a` to `b` (without `b`) that bulges to the right of the way there."""
    chord = b - a
    length = float(np.hypot(*chord))
    height = CLOUD_BULGE * length
    radius = (length * length / 4.0 + height * height) / (2.0 * height)
    half = math.asin(min(length / (2.0 * radius), 1.0))
    along = chord / length
    right = np.array([along[1], -along[0]])
    centre = (a + b) / 2.0 - (radius - height) * right
    angles = np.linspace(-half, half, ARC_STEPS + 1)[:-1]
    return centre + radius * (np.sin(angles)[:, None] * along + np.cos(angles)[:, None] * right)


def cloud_points(rect: tuple[float, float, float, float]) -> np.ndarray:
    """The closed outline of a cloud around `rect`, counter-clockwise, its first point repeated."""
    x, y, width, height = rect
    corners = np.array([[x, y], [x + width, y], [x + width, y + height], [x, y + height]], dtype=np.float64)
    parts = []
    for index in range(4):
        start, end = corners[index], corners[(index + 1) % 4]
        count = max(1, round(float(np.hypot(*(end - start))) / CLOUD_ARC_MM))
        stops = start + np.linspace(0.0, 1.0, count + 1)[:, None] * (end - start)
        parts.extend(_arc(a, b) for a, b in zip(stops[:-1], stops[1:], strict=True))
    points = np.vstack(parts)
    return np.vstack([points, points[:1]])


def _arrow(tip: np.ndarray, towards: np.ndarray) -> np.ndarray | None:
    way = towards - tip
    length = float(np.hypot(*way))
    if length < ARROW_MM:
        return None
    along = way / length
    across = np.array([-along[1], along[0]])
    base = tip + ARROW_MM * along
    return np.array([tip, base + ARROW_HALF_MM * across, base - ARROW_HALF_MM * across])


class _Marks:
    """Draws the marks of one sheet."""

    def __init__(self, ctx: SheetContext) -> None:
        self.ctx = ctx
        style = ctx.style
        name = next((n for n in (ROLE, FALLBACK_ROLE) if n in style.text_roles), sorted(style.text_roles)[0])
        self.role = style.text_roles[name]
        self.layer = layer_or_annotation(style, LAYER)
        self.bold = "bold" if "bold" in ctx.metrics.faces else self.role.face
        self.items: list[PaperItem] = []
        self.issues: list[DrawingIssue] = []

    def width(self, text: str, face: str | None = None) -> float:
        return text_width(self.ctx.metrics, text, self.role.height_mm, face or self.role.face)

    def text(self, text: str, at: tuple[float, float], justify: str, key: str, face: str = "") -> None:
        if text.strip():
            self.items.append(
                Text(
                    text=text,
                    anchor=at,
                    height_mm=self.role.height_mm,
                    rotation_rad=0.0,
                    justify=justify,
                    role=self.role.name,
                    face=face or self.role.face,
                    layer=self.layer,
                    key=key,
                )
            )

    def line(self, points: Iterable[Iterable[float]], key: str) -> None:
        self.items.append(
            Path(points=np.array([list(p) for p in points]), closed=False, layer=self.layer, key=key)
        )

    def cloud(self, mark: Mark) -> None:
        assert mark.rect is not None
        style, key = self.ctx.style, f"mark:{mark.id}"
        revisions = self.ctx.sheet.revisions
        revision = mark.text.strip() or (revisions[-1].rev if revisions else "")
        if not revision or all(row.rev != revision for row in revisions):
            self.issues.append(DrawingIssue("drawing.mark_revision", {"revision": revision or UNKNOWN}))
        pen = style.pens.get(CLOUD_PEN)
        self.items.append(
            Path(
                points=cloud_points(mark.rect), closed=False, layer=self.layer, pen=pen, key=f"{key}:outline"
            )
        )
        shown = revision or UNKNOWN
        # The text is held by the triangle's width at two thirds of its height below the top.
        side = max(TRIANGLE_MM, 2.0 * self.width(shown, self.bold) + 2.0)
        half, tall = side / 2.0, side * math.sqrt(3.0) / 2.0
        x, y = mark.at
        low = y - tall / 3.0
        ring = np.array([[x - half, low], [x + half, low], [x, low + tall]])
        self.items.append(Path(points=ring, closed=True, layer=self.layer, pen=pen, key=f"{key}:triangle"))
        self.text(shown, (x, y), "mc", f"{key}:revision", self.bold)

    def _leader(self, towards: np.ndarray, left: float, right: float, level: float) -> np.ndarray:
        """The end of a text's landing nearer to `towards`."""
        near_left = abs(towards[0] - left) <= abs(towards[0] - right)
        return np.array([left if near_left else right, level])

    def _callout_text(self, mark: Mark) -> str:
        """The callout's text, with an issue for a target the set does not hold."""
        layout, own = self.ctx.layout, mark.text.strip()
        if mark.target_sheet is None:
            return own or UNKNOWN
        info = next((item for item in layout.sheets if item.id == mark.target_sheet), None)
        known = info is not None and (
            mark.target_viewport is None or any(v.id == mark.target_viewport for v in info.viewports)
        )
        if info is None or not known:
            self.issues.append(DrawingIssue("drawing.callout_target_missing", {"label": own or mark.id}))
            return f"{own} {UNKNOWN}".strip()
        label = own
        if not label and mark.target_viewport is not None:
            label = next(
                (
                    detail.label
                    for detail in layout.details
                    if detail.sheet_id == info.id and detail.viewport_id == mark.target_viewport
                ),
                mark.target_viewport.lstrip("v"),
            )
        if info.id == self.ctx.sheet.id:
            return label or info.label
        if not label:
            return info.label
        style = self.ctx.style
        return style_label(
            style.labels, "mark.callout", {"label": label, "sheet": info.label}, style.number_formats
        )

    def callout(self, mark: Mark) -> None:
        assert mark.rect is not None
        key = f"mark:{mark.id}"
        x, y, width, height = mark.rect
        centre = np.array([x + width / 2.0, y + height / 2.0])
        if mark.shape == "circle":
            radius = max(width, height) / 2.0
            angles = np.linspace(0.0, 2.0 * math.pi, CIRCLE_STEPS + 1)
            ring = centre + radius * np.column_stack([np.cos(angles), np.sin(angles)])
        else:
            ring = np.array([[x, y], [x + width, y], [x + width, y + height], [x, y + height], [x, y]])
        self.items.append(
            Path(
                points=ring,
                closed=False,
                layer=layer_or_annotation(self.ctx.style, CALLOUT_LAYER),
                key=f"{key}:outline",
            )
        )
        text = self._callout_text(mark)
        half = self.width(text, self.bold) / 2.0 + LANDING_GAP_MM
        left, right, level = mark.at[0] - half, mark.at[0] + half, mark.at[1] - LANDING_GAP_MM
        end = self._leader(centre, left, right, level)
        way = centre - end
        length = float(np.hypot(*way))
        reach = 0.0
        if length > 1e-9:
            if mark.shape == "circle":
                reach = length - max(width, height) / 2.0
            else:
                limits = [
                    size / 2.0 / abs(part)
                    for size, part in zip((width, height), way, strict=True)
                    if abs(part) > 1e-9
                ]
                reach = length * (1.0 - min(limits))
        other = right if end[0] == left else left
        points = [(other, level), tuple(end)]
        if reach > 0.0:
            points.append(tuple(end + reach * way / length))
        self.line(points, f"{key}:leader")
        self.text(text, (mark.at[0], mark.at[1]), "bc", f"{key}:text", self.bold)

    def note(self, mark: Mark) -> None:
        assert mark.point is not None
        key = f"mark:{mark.id}"
        lines = mark.text.splitlines() or [""]
        step = LINE_FACTOR * self.role.height_mm
        x, y = mark.at
        for index, line in enumerate(lines):
            self.text(line, (x, y - index * step), "ml", f"{key}:text")
        tip = np.array(mark.point, dtype=np.float64)
        width = max(self.width(line) for line in lines)
        end = self._leader(tip, x - LANDING_GAP_MM, x + width + LANDING_GAP_MM, y)
        self.line([tuple(end), tuple(tip)], f"{key}:leader")
        head = _arrow(tip, end)
        if head is not None:
            fill = Fill("solid", self.ctx.style.layer(self.layer).pen.colour)
            self.items.append(Path(points=head, closed=True, layer=self.layer, fill=fill, key=f"{key}:arrow"))


def mark_annotation(ctx: SheetContext) -> tuple[list[PaperItem], list[DrawingIssue]]:
    """The marks of the sheet in their order (module docstring)."""
    if not ctx.sheet.marks:
        return [], []
    as_put = [_drawn(ctx, mark) for mark in ctx.sheet.marks]
    outlines = [_segments(drawer.items, OUTLINE_SUFFIXES) for drawer in as_put]
    items: list[PaperItem] = []
    issues: list[DrawingIssue] = []
    for index, mark in enumerate(ctx.sheet.marks):
        others = [line for k, lines in enumerate(outlines) if k != index for line in lines]
        others += _segments(items, LEADER_SUFFIXES)
        drawer = as_put[index]
        if mark.kind != "cloud" and not _clear(ctx, drawer.items, others, items):
            moved = (_drawn(ctx, replace(mark, at=at)) for at in _places(ctx, mark))
            drawer = next((trial for trial in moved if _clear(ctx, trial.items, others, items)), drawer)
        items += drawer.items
        issues += drawer.issues
    return items, issues


def _drawn(ctx: SheetContext, mark: Mark) -> _Marks:
    drawer = _Marks(ctx)
    {"cloud": drawer.cloud, "callout": drawer.callout, "note": drawer.note}[mark.kind](mark)
    return drawer


def _places(ctx: SheetContext, mark: Mark) -> Iterator[tuple[float, float]]:
    """The places beside a mark's own, nearest first, that lie on the paper."""
    x, y = mark.at
    for distance in SHIFTS_MM:
        for _name, (dx, dy), _justify in DIRECTIONS:
            at = (x + distance * dx, y + distance * dy)
            if 0.0 <= at[0] <= ctx.template.paper.width_mm and 0.0 <= at[1] <= ctx.template.paper.height_mm:
                yield at


def _segments(items: Iterable[PaperItem], suffixes: tuple[str, ...]) -> list[Shape]:
    return [
        segment
        for item in items
        if isinstance(item, Path) and (item.key or "").endswith(suffixes)
        for segment in segments_of(item.points, item.closed)
    ]


def _boxes(ctx: SheetContext, items: Iterable[PaperItem]) -> list[Shape]:
    return [Shape(text_box(item, ctx.metrics)) for item in items if isinstance(item, Text)]


def _clear(
    ctx: SheetContext, own: Sequence[PaperItem], others: Sequence[Shape], drawn: Sequence[PaperItem]
) -> bool:
    """Whether a mark's texts cross no line of another mark, and its leader no text drawn before it."""
    boxes, leader = _boxes(ctx, own), _segments(own, LEADER_SUFFIXES)
    return not (
        any(shapes_overlap(box, line) for box in boxes for line in others)
        or any(shapes_overlap(box, line) for box in _boxes(ctx, drawn) for line in leader)
    )


def mark_lines(items: Iterable[PaperItem]) -> list[np.ndarray]:
    """The lines among `items` that belong to the sheet's marks: the clouds, the callouts' shapes and the
    leaders. A closed path of a mark, a triangle or an arrow head, is an obstacle already."""
    return [
        item.points
        for item in items
        if isinstance(item, Path) and not item.closed and (item.key or "").startswith(KEY_PREFIX)
    ]


register_sheet_annotator(mark_annotation)

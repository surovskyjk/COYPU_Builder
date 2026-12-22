"""The sheet furniture of ISO 5457 (T-258, contract 4): a sheet annotator over the template's `furniture`.

Paper millimetres, the origin at the sheet's bottom-left corner (the trimmed sheet's), y up. Each item is on
when the template's `furniture` block says so:
- `centring_marks`: a line `CENTRING_PEN_MM` wide at the middle of each side, from the trimmed edge to
  `CENTRING_INSIDE_MM` inside the frame;
- `grid_reference`: zones of `ZONE_MM`. Each half of a side, from its centring mark, holds the nearest whole
  number of zones of the paper's half length, the last ending at the frame. A tick `TICK_MM` long marks every
  boundary outside the frame, on all four sides. The zones are numbered 1, 2, … along the top and the bottom
  and lettered A, B, … (no I or O) along the sides, starting from the corner opposite the title block, each
  in the middle of its zone, halfway between the frame and the trimmed edge, in the `furniture` text role;
- `trimming_marks` with `untrimmed: true`: a solid right-angled triangle with legs of `TRIM_MM` in each
  corner of the trimmed sheet;
- `fold_marks`: for folding to A4 (210 × 297 mm) with the title block on top. Vertical folds lie at
  `W − 210·k` while more than the frame's left margin from the left edge; horizontal folds at `297·k` from
  the bottom while more than the top margin from the top. Each fold is a `FOLD_MM` mark at both edges. A
  sheet of A4 or smaller has none.
Every item is on the `sheet.furniture` layer (the `frame` layer for a style without it), keyed
`furniture:<item>:…`.
"""

from __future__ import annotations

from typing import Final

import numpy as np

from coypu_drafting.definitions import ZONE_MM, DrawingStyle, SheetTemplate
from coypu_drafting.model import DrawingIssue, Fill, Path, Pen, Text
from coypu_drafting.view import PaperItem, SheetContext, register_sheet_annotator

LAYER: Final = "sheet.furniture"
FALLBACK_LAYER: Final = "frame"
PEN: Final = "furniture"
ROLE: Final = "furniture"
FALLBACK_ROLE: Final = "field"
CENTRING_PEN_MM: Final = 0.7
CENTRING_INSIDE_MM: Final = 5.0
TICK_MM: Final = 5.0
TRIM_MM: Final = 10.0
FOLD_MM: Final = 5.0
FOLD_W_MM: Final = 210.0
FOLD_H_MM: Final = 297.0
LETTERS: Final = "ABCDEFGHJKLMNPQRSTUVWXYZ"
EPSILON: Final = 1e-9


def _layer(style: DrawingStyle) -> str:
    return LAYER if style.has_layer(LAYER) else FALLBACK_LAYER


def _pen(style: DrawingStyle) -> Pen | None:
    return style.pens.get(PEN)


def _line(a: tuple[float, float], b: tuple[float, float], layer: str, key: str, pen: Pen | None) -> Path:
    return Path(np.array([a, b], dtype=np.float64), closed=False, layer=layer, pen=pen, key=key)


def zone_bounds(length: float, low: float, high: float) -> tuple[float, ...]:
    """The zone boundaries along a side of `length` whose frame runs from `low` to `high`: the frame's ends
    and every `ZONE_MM` from the middle, each half holding the nearest whole number of zones."""
    centre = length / 2.0
    count = max(1, int(centre / ZONE_MM + 0.5))
    inner = [centre + sign * ZONE_MM * k for sign in (-1.0, 1.0) for k in range(1, count)]
    inner = [value for value in inner if low + EPSILON < value < high - EPSILON]
    return tuple(sorted({low, centre, high, *inner}))


def zone_letter(index: int) -> str:
    """The letter of zone `index` (from 0), A to Z without I and O, then AA, AB…"""
    if index < len(LETTERS):
        return LETTERS[index]
    return zone_letter(index // len(LETTERS) - 1) + LETTERS[index % len(LETTERS)]


def _title_corner(template: SheetTemplate) -> tuple[bool, bool]:
    """Whether the title block lies to the right and at the bottom of the sheet."""
    width, height = template.paper.width_mm, template.paper.height_mm
    if not template.cells:
        return True, True
    xs = [cell.x_mm + cell.w_mm / 2.0 for cell in template.cells]
    ys = [cell.y_mm + cell.h_mm / 2.0 for cell in template.cells]
    return sum(xs) / len(xs) >= width / 2.0, sum(ys) / len(ys) <= height / 2.0


def centring_marks(template: SheetTemplate, style: DrawingStyle) -> list[PaperItem]:
    width, height = template.paper.width_mm, template.paper.height_mm
    frame = template.frame
    left, bottom = frame.x_mm, frame.y_mm
    right, top = frame.x_mm + frame.w_mm, frame.y_mm + frame.h_mm
    base = _pen(style)
    pen = Pen(
        name="furniture.centring",
        width_mm=CENTRING_PEN_MM,
        colour=base.colour if base is not None else "#000000",
    )
    layer = _layer(style)
    mid_x, mid_y = width / 2.0, height / 2.0
    return [
        _line((mid_x, 0.0), (mid_x, bottom + CENTRING_INSIDE_MM), layer, "furniture:centring:bottom", pen),
        _line((mid_x, height), (mid_x, top - CENTRING_INSIDE_MM), layer, "furniture:centring:top", pen),
        _line((0.0, mid_y), (left + CENTRING_INSIDE_MM, mid_y), layer, "furniture:centring:left", pen),
        _line((width, mid_y), (right - CENTRING_INSIDE_MM, mid_y), layer, "furniture:centring:right", pen),
    ]


def grid_reference(template: SheetTemplate, style: DrawingStyle) -> list[PaperItem]:
    width, height = template.paper.width_mm, template.paper.height_mm
    frame = template.frame
    left, bottom = frame.x_mm, frame.y_mm
    right, top = frame.x_mm + frame.w_mm, frame.y_mm + frame.h_mm
    layer = _layer(style)
    pen = _pen(style)
    role = ROLE if ROLE in style.text_roles else FALLBACK_ROLE
    spec = style.text_roles[role]
    items: list[PaperItem] = []
    columns = zone_bounds(width, left, right)
    rows = zone_bounds(height, bottom, top)
    for k, x in enumerate(columns[1:-1], start=1):
        items.append(_line((x, top), (x, top + TICK_MM), layer, f"furniture:grid:top:{k}", pen))
        items.append(_line((x, bottom), (x, bottom - TICK_MM), layer, f"furniture:grid:bottom:{k}", pen))
    for k, y in enumerate(rows[1:-1], start=1):
        items.append(_line((left, y), (left - TICK_MM, y), layer, f"furniture:grid:left:{k}", pen))
        items.append(_line((right, y), (right + TICK_MM, y), layer, f"furniture:grid:right:{k}", pen))
    title_right, title_bottom = _title_corner(template)
    count_x = len(columns) - 1
    count_y = len(rows) - 1

    def text(value: str, at: tuple[float, float], key: str) -> Text:
        return Text(
            text=value,
            anchor=at,
            height_mm=spec.height_mm,
            rotation_rad=0.0,
            justify="mc",
            role=spec.name,
            face=spec.face,
            layer=layer,
            key=key,
        )

    for k in range(count_x):
        centre = (columns[k] + columns[k + 1]) / 2.0
        number = str(k + 1 if title_right else count_x - k)
        items.append(text(number, (centre, (top + height) / 2.0), f"furniture:grid:top:{number}"))
        items.append(text(number, (centre, bottom / 2.0), f"furniture:grid:bottom:{number}"))
    for k in range(count_y):
        centre = (rows[k] + rows[k + 1]) / 2.0
        letter = zone_letter(count_y - 1 - k if title_bottom else k)
        items.append(text(letter, (left / 2.0, centre), f"furniture:grid:left:{letter}"))
        items.append(text(letter, ((right + width) / 2.0, centre), f"furniture:grid:right:{letter}"))
    return items


def trimming_marks(template: SheetTemplate, style: DrawingStyle) -> list[PaperItem]:
    width, height = template.paper.width_mm, template.paper.height_mm
    layer = _layer(style)
    pen = _pen(style)
    colour = pen.colour if pen is not None else "#000000"
    corners = {
        "bottom_left": ((0.0, 0.0), (1.0, 1.0)),
        "bottom_right": ((width, 0.0), (-1.0, 1.0)),
        "top_right": ((width, height), (-1.0, -1.0)),
        "top_left": ((0.0, height), (1.0, -1.0)),
    }
    items: list[PaperItem] = []
    for name, ((x, y), (sx, sy)) in corners.items():
        points = np.array([[x, y], [x + sx * TRIM_MM, y], [x, y + sy * TRIM_MM]], dtype=np.float64)
        items.append(
            Path(
                points,
                closed=True,
                layer=layer,
                pen=pen,
                fill=Fill("solid", colour),
                key=f"furniture:trim:{name}",
            )
        )
    return items


def fold_positions(template: SheetTemplate) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """The vertical folds (x) and the horizontal folds (y) for folding the sheet to A4, the title block on
    top; none for a sheet of A4 or smaller."""
    width, height = template.paper.width_mm, template.paper.height_mm
    small, large = sorted((width, height))
    if small <= FOLD_W_MM + EPSILON and large <= FOLD_H_MM + EPSILON:
        return (), ()
    frame = template.frame
    margin_left = frame.x_mm
    margin_top = height - (frame.y_mm + frame.h_mm)
    title_right, title_bottom = _title_corner(template)
    xs: list[float] = []
    k = 1
    while width - FOLD_W_MM * k > margin_left + EPSILON:
        x = width - FOLD_W_MM * k
        xs.append(x if title_right else width - x)
        k += 1
    ys: list[float] = []
    k = 1
    while FOLD_H_MM * k < height - margin_top - EPSILON:
        y = FOLD_H_MM * k
        ys.append(y if title_bottom else height - y)
        k += 1
    return tuple(sorted(xs)), tuple(sorted(ys))


def fold_marks(template: SheetTemplate, style: DrawingStyle) -> list[PaperItem]:
    width, height = template.paper.width_mm, template.paper.height_mm
    layer = _layer(style)
    pen = _pen(style)
    xs, ys = fold_positions(template)
    items: list[PaperItem] = []
    for k, x in enumerate(xs, start=1):
        items.append(_line((x, 0.0), (x, FOLD_MM), layer, f"furniture:fold:x:{k}:bottom", pen))
        items.append(_line((x, height), (x, height - FOLD_MM), layer, f"furniture:fold:x:{k}:top", pen))
    for k, y in enumerate(ys, start=1):
        items.append(_line((0.0, y), (FOLD_MM, y), layer, f"furniture:fold:y:{k}:left", pen))
        items.append(_line((width, y), (width - FOLD_MM, y), layer, f"furniture:fold:y:{k}:right", pen))
    return items


def furniture_items(template: SheetTemplate, style: DrawingStyle) -> list[PaperItem]:
    """Every furniture item the template turns on."""
    items: list[PaperItem] = []
    if template.has("centring_marks"):
        items.extend(centring_marks(template, style))
    if template.has("grid_reference"):
        items.extend(grid_reference(template, style))
    if template.has("trimming_marks") and template.has("untrimmed"):
        items.extend(trimming_marks(template, style))
    if template.has("fold_marks"):
        items.extend(fold_marks(template, style))
    return items


def sheet_furniture(ctx: SheetContext) -> tuple[list[PaperItem], list[DrawingIssue]]:
    return furniture_items(ctx.template, ctx.style), []


register_sheet_annotator(sheet_furniture)

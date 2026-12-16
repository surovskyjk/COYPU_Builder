"""The north arrow and the scale bar (T-216 B, contract B12): a sheet annotator over the plan viewports, which
are the `plan` viewports and the `detail` viewports in the project CRS.

- North arrow: drawn in the template's `north_arrow` slot (centred in its square, scaled to fill it), rotated
  by the first plan viewport's θ, so it points at grid north on that viewport's paper. Every other plan
  viewport whose θ differs (beyond 1e-12 rad) gets its own arrow of `CORNER_ARROW_MM` in its top-right
  corner. A sheet whose template has no slot draws the first viewport's arrow in its corner too.
- Scale bar: for the first plan viewport's N, in the `scale_bar` slot. Its length L is the largest of
  {1, 2, 5}·10ᵏ m with L·1000/N within the slot's width. It is cut into five segments (four when L is
  2·10ᵏ), filled alternately from the first, with `label.scale_value` at 0, L/2 and L above it (the last
  through `label.scale_unit`) and `label.scale` (`1:{n}`) below it.

The composer runs it before the label placement, so its items are obstacles for the labels; they are
drawn after the labels.
"""

from __future__ import annotations

import math
from typing import Final

from coypu_drafting.annotate.common import ANNOTATION, LABEL_ROLE, symbol_radius
from coypu_drafting.definitions import DrawingStyle, SheetTemplate
from coypu_drafting.formats import format_trimmed, style_label
from coypu_drafting.model import DrawingIssue, Fill, Path, Symbol, Text, ViewportFrame
from coypu_drafting.titleblock import rectangle
from coypu_drafting.view import PaperItem, SheetContext

NORTH_SYMBOL: Final = "north_arrow"
CORNER_ARROW_MM: Final = 12.0
CORNER_INSET_MM: Final = 2.0
BAR_HEIGHT_MM: Final = 2.0
TEXT_GAP_MM: Final = 1.0
ROTATION_TOL: Final = 1e-12


def plan_frames(frames: tuple[ViewportFrame, ...]) -> tuple[ViewportFrame, ...]:
    """The plan viewports of a sheet in sheet order: `plan`, and `detail` in the project CRS."""
    return tuple(
        frame for frame in frames if frame.kind == "plan" or (frame.kind == "detail" and frame.space == "crs")
    )


def bar_length(width_mm: float, scale_n: int) -> float:
    """The largest L of {1, 2, 5}·10ᵏ metres whose paper length L·1000/N is at most `width_mm`."""
    limit = width_mm * scale_n / 1000.0
    exponent = math.floor(math.log10(limit))
    best = 0.0
    for k in (exponent - 1, exponent, exponent + 1):
        for mantissa in (1.0, 2.0, 5.0):
            value = mantissa * 10.0**k
            if value * 1000.0 / scale_n <= width_mm + 1e-9 and value > best:
                best = value
    return best


def _segments(length_m: float) -> int:
    mantissa = length_m / 10.0 ** math.floor(math.log10(length_m) + 1e-12)
    return 4 if abs(mantissa - 2.0) < 1e-9 else 5


def _arrow(
    style: DrawingStyle, centre: tuple[float, float], size_mm: float, rotation: float, key: str
) -> Symbol:
    radius = symbol_radius(style, NORTH_SYMBOL)
    scale = size_mm / (2.0 * radius) if radius > 0.0 else 1.0
    return Symbol(
        name=NORTH_SYMBOL, at=centre, scale=scale, rotation_rad=float(rotation), layer=ANNOTATION, key=key
    )


def north_arrows(
    template: SheetTemplate, style: DrawingStyle, frames: tuple[ViewportFrame, ...]
) -> list[Symbol]:
    plans = plan_frames(frames)
    if not plans or NORTH_SYMBOL not in style.symbols:
        return []
    first = plans[0]
    arrows: list[Symbol] = []
    corner: list[ViewportFrame] = []
    if template.north_arrow is not None:
        x, y, size = template.north_arrow
        arrows.append(
            _arrow(style, (x + size / 2.0, y + size / 2.0), size, first.rotation_rad, "north_arrow")
        )
    else:
        corner.append(first)
    corner += [frame for frame in plans[1:] if abs(frame.rotation_rad - first.rotation_rad) > ROTATION_TOL]
    for frame in corner:
        x, y, width, height = frame.rect
        half = CORNER_ARROW_MM / 2.0
        centre = (x + width - CORNER_INSET_MM - half, y + height - CORNER_INSET_MM - half)
        arrows.append(
            _arrow(style, centre, CORNER_ARROW_MM, frame.rotation_rad, f"north_arrow:{frame.viewport_id}")
        )
    return arrows


def scale_bar(
    template: SheetTemplate, style: DrawingStyle, frames: tuple[ViewportFrame, ...]
) -> list[PaperItem]:
    plans = plan_frames(frames)
    if not plans or template.scale_bar is None:
        return []
    x, y, width = template.scale_bar
    scale_n = plans[0].scale_n
    length_m = bar_length(width, scale_n)
    if not length_m > 0.0:
        return []
    paper_mm = length_m * 1000.0 / scale_n
    count = _segments(length_m)
    step = paper_mm / count
    colour = style.layer(ANNOTATION).pen.colour if style.has_layer(ANNOTATION) else "#000000"
    items: list[PaperItem] = []
    for index in range(count):
        fill = Fill("solid", colour) if index % 2 == 0 else None
        items.append(
            Path(
                rectangle(x + index * step, y, step, BAR_HEIGHT_MM),
                closed=True,
                layer=ANNOTATION,
                fill=fill,
                key=f"scale_bar:{index}",
            )
        )
    role = style.text_roles[LABEL_ROLE]
    formats = style.number_formats
    marks = ((0.0, "bl"), (length_m / 2.0, "bc"), (length_m, "br"))
    for index, (value, justify) in enumerate(marks):
        number = format_trimmed(value, formats)
        key = "label.scale_unit" if index == len(marks) - 1 else "label.scale_value"
        text = style_label(style.labels, key, {"value": number}, formats)
        at = x + value * 1000.0 / scale_n
        items.append(
            Text(
                text=text,
                anchor=(at, y + BAR_HEIGHT_MM + TEXT_GAP_MM),
                height_mm=role.height_mm,
                rotation_rad=0.0,
                justify=justify,
                role=LABEL_ROLE,
                face=role.face,
                layer=ANNOTATION,
                key=f"scale_bar:value:{index}",
            )
        )
    items.append(
        Text(
            text=style_label(style.labels, "label.scale", {"n": scale_n}, formats),
            anchor=(x, y - TEXT_GAP_MM),
            height_mm=role.height_mm,
            rotation_rad=0.0,
            justify="tl",
            role=LABEL_ROLE,
            face=role.face,
            layer=ANNOTATION,
            key="scale_bar:scale",
        )
    )
    return items


def sheet_marks(context: SheetContext) -> tuple[list[PaperItem], list[DrawingIssue]]:
    """The sheet annotator of contract B12."""
    items: list[PaperItem] = list(north_arrows(context.template, context.style, context.frames))
    items += scale_bar(context.template, context.style, context.frames)
    return items, []

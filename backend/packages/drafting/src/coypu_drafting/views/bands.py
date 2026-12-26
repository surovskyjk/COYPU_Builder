"""The band rows under a longitudinal profile (ADR 0023 §4; T-217, contract 6): paper items on the profile's
station axis, read from the rows `alignment.bands` sends (T-175, `coypu_design.alignment.bands`).

Each row spans the profile area's width; `x(s)` is the area's left edge plus (s − s0) · 1000 / Nh, the same
axis as the profile. Every chainage goes through the design's breaks (`displayed_station`).

- `stations`: the displayed chainage of every tick row (100 m and every element boundary), as vertical text.
- `horizontal`: the curvature diagram. A baseline at mid-height; a right curve steps up and a left curve down
  by `STEP_SHARE` of the row height; a transition is a linear ramp between the levels its ends have (the
  kernel element's curvature at each end). R and A are written inside an element wide enough for them.
- `cant`: the cant diagram from the baseline, scaled so the largest |D| in the range is `STEP_SHARE` of the
  row height; a Bloss ramp follows its own shape. D is written on each plateau wide enough for it.
- `gradient`: one cell per grade (‰ above, its length below) and per vertical curve (`R = …`), separated at
  their bounds. A grade of no length (between two curves that touch) has no cell.
- `ground`, `design`: the height at every tick row, as vertical text; `difference` is design minus ground,
  signed, and blank where there is no ground.

**Vertical text.** It reads upwards (turned by 90°), justified `ml`, so the middle of its cap height lies on
its station's x. A text closer to the previous one in its row than its height plus 0.5 mm, or longer than the
row leaves room for, is left out and reported in `unplaced` with the key `band:<row>:<station in mm>`. The
height is the text's box across its baseline, from the descender to the cap height, as the label placer
measures it (`text_box`), so two kept texts of a row never overlap. An R, A, D or gradient text that does not
fit inside its element is reported the same way, keyed by its element's start.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.alignment.alignment_design import ChainageBreak
from coypu_design.alignment.bands import Bands, CantRow, HorizontalRow
from coypu_design.alignment.chainage import displayed_station
from coypu_drafting.annotate.common import layer_or_annotation
from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.formats import style_label
from coypu_drafting.model import Path, Text, UnplacedLabel
from coypu_drafting.text import LABEL_ALLOWANCE_MM, FontMetrics, text_width
from coypu_kernel.geometry.alignment import Alignment

BAND_LAYER: Final = "profile.band"
TEXT_ROLE: Final = "label"
TEXT_PAD_MM: Final = 1.0
"""The clearance of a vertical text from its row's bottom and top edges."""
FIT_MARGIN_MM: Final = 0.5
"""The clearance on each side of a text written inside an element or a cell."""
CELL_GAP_MM: Final = 0.5
"""The gap between the boxes of a grade's two texts in its cell."""
STEP_SHARE: Final = 0.35
"""A curve's step, and the largest cant, as a share of the row height."""
CURVATURE_TOL: Final = 1e-12
STATION_TOL_M: Final = 1e-9
BLOSS_SAMPLES: Final = 16
TRANSITIONS: Final = ("clothoid", "cubic_parabola", "bloss")
CURVES: Final = ("parabola", "circle")

Rect = tuple[float, float, float, float]


@dataclass(frozen=True, eq=False)
class BandContext:
    """What every band row reads: the bands over the drawn range [lo, hi], the design's breaks, its kernel
    alignment, and the paper axis (`x0` is the paper x of the station `s0`, `mm_per_m` is 1000 / Nh)."""

    bands: Bands
    breaks: tuple[ChainageBreak, ...]
    alignment: Alignment
    lo: float
    hi: float
    s0: float
    x0: float
    mm_per_m: float
    style: DrawingStyle
    metrics: FontMetrics
    viewport_id: str

    def x(self, station: float) -> float:
        return self.x0 + (station - self.s0) * self.mm_per_m

    @property
    def height(self) -> float:
        return self.style.text_roles[TEXT_ROLE].height_mm

    @property
    def face(self) -> str:
        return self.style.text_roles[TEXT_ROLE].face

    @property
    def depth(self) -> float:
        """The text's descender depth below its baseline."""
        face = self.metrics.faces[self.face]
        return self.height * (-face.descender) / face.cap_height

    @property
    def spacing(self) -> float:
        """The least distance between two vertical texts of a row: the text's height from its descender to
        its cap height, plus 0.5 mm (contract 6)."""
        return self.depth + self.height + LABEL_ALLOWANCE_MM

    def label(self, key: str, values: dict[str, object]) -> str:
        return style_label(self.style.labels, key, values, self.style.number_formats)

    def width(self, text: str) -> float:
        return text_width(self.metrics, text, self.height, self.face)


@dataclass(frozen=True, eq=False)
class BandItems:
    """A row's paper items and the texts it left out."""

    paper_items: tuple[Path | Text, ...] = ()
    unplaced: tuple[UnplacedLabel, ...] = ()


def band_key(row: str, station: float) -> str:
    return f"band:{row}:{round(station * 1000.0)}"


def _text(
    ctx: BandContext, text: str, anchor: tuple[float, float], rotation: float, justify: str, key: str
) -> Text:
    return Text(
        text=text,
        anchor=(float(anchor[0]), float(anchor[1])),
        height_mm=ctx.height,
        rotation_rad=rotation,
        justify=justify,
        role=TEXT_ROLE,
        face=ctx.face,
        layer=layer_or_annotation(ctx.style, BAND_LAYER),
        key=key,
    )


def _line(ctx: BandContext, points: Sequence[Sequence[float]], key: str) -> Path:
    return Path(
        points=np.asarray(points, dtype=np.float64),
        closed=False,
        layer=layer_or_annotation(ctx.style, BAND_LAYER),
        key=key,
    )


def vertical_texts(
    row: str, entries: Sequence[tuple[float, str | None]], rect: Rect, ctx: BandContext
) -> BandItems:
    """Vertical texts at their stations' x, in station order, with the spacing rule of contract 6. An entry
    whose text is None is blank: it is neither drawn nor reported, and does not count as the previous one."""
    _x, y, _w, h = rect
    room = h - 2.0 * TEXT_PAD_MM
    texts: list[Text] = []
    unplaced: list[UnplacedLabel] = []
    previous: float | None = None
    for station, text in sorted(entries, key=lambda entry: entry[0]):
        if text is None:
            continue
        key = band_key(row, station)
        at = ctx.x(station)
        crowded = previous is not None and at - previous < ctx.spacing - STATION_TOL_M
        if crowded or ctx.width(text) > room:
            unplaced.append(UnplacedLabel(key=key, viewport_id=ctx.viewport_id, text=text))
            continue
        texts.append(_text(ctx, text, (at, y + TEXT_PAD_MM), math.pi / 2.0, "ml", key))
        previous = at
    return BandItems(paper_items=tuple(texts), unplaced=tuple(unplaced))


def _ticks(ctx: BandContext):
    return [
        tick for tick in ctx.bands.ticks if ctx.lo - STATION_TOL_M <= tick.station <= ctx.hi + STATION_TOL_M
    ]


def stations_row(rect: Rect, ctx: BandContext) -> BandItems:
    entries = [
        (tick.station, ctx.label("band.station", {"station": displayed_station(ctx.breaks, tick.station)}))
        for tick in _ticks(ctx)
    ]
    return vertical_texts("stations", entries, rect, ctx)


def design_row(rect: Rect, ctx: BandContext) -> BandItems:
    entries = [
        (tick.station, ctx.label("band.height", {"height": tick.design_height})) for tick in _ticks(ctx)
    ]
    return vertical_texts("design", entries, rect, ctx)


def ground_row(rect: Rect, ctx: BandContext) -> BandItems:
    entries = [
        (
            tick.station,
            None if tick.ground_height is None else ctx.label("band.height", {"height": tick.ground_height}),
        )
        for tick in _ticks(ctx)
    ]
    return vertical_texts("ground", entries, rect, ctx)


def difference(design_height: float, ground_height: float | None) -> float | None:
    """The difference row's value: design minus ground; None where there is no ground."""
    if ground_height is None:
        return None
    return design_height - ground_height


def difference_row(rect: Rect, ctx: BandContext) -> BandItems:
    entries: list[tuple[float, str | None]] = []
    for tick in _ticks(ctx):
        value = difference(tick.design_height, tick.ground_height)
        entries.append(
            (tick.station, None if value is None else ctx.label("band.difference", {"difference": value}))
        )
    return vertical_texts("difference", entries, rect, ctx)


def _clip(s0: float, s1: float, ctx: BandContext) -> tuple[float, float] | None:
    a, b = max(s0, ctx.lo), min(s1, ctx.hi)
    return (a, b) if b > a else None


def _between(value0: float, value1: float, s0: float, s1: float, s: float) -> float:
    if s1 == s0:
        return value0
    return value0 + (value1 - value0) * (s - s0) / (s1 - s0)


def _segment_at(alignment: Alignment, station: float):
    stations = np.asarray(alignment.horizontal.stations, dtype=np.float64)
    index = int(np.argmin(np.abs(stations[:-1] - station)))
    if abs(float(stations[index]) - station) > 1e-6:
        return None
    return alignment.horizontal.segments[index]


def _level(curvature: float, step: float) -> float:
    """A right curve (negative curvature) is up, a left curve down."""
    if abs(curvature) <= CURVATURE_TOL:
        return 0.0
    return -math.copysign(step, curvature)


def curvature_levels(row: HorizontalRow, ctx: BandContext, step: float) -> tuple[float, float]:
    """The diagram's level at a horizontal row's start and end, in millimetres above the baseline."""
    if row.kind == "line":
        return 0.0, 0.0
    if row.kind == "arc":
        level = step if row.direction == "right" else -step if row.direction == "left" else 0.0
        return level, level
    segment = _segment_at(ctx.alignment, row.s0)
    if segment is None:
        return 0.0, 0.0
    return _level(float(segment.curvature_start), step), _level(float(segment.curvature_end), step)


def _fits(ctx: BandContext, text: str, a: float, b: float) -> bool:
    return ctx.width(text) + 2.0 * FIT_MARGIN_MM <= ctx.x(b) - ctx.x(a)


def _far_side(level: float, ctx: BandContext) -> float:
    """The offset from the baseline of a text written on the side away from a level."""
    return -math.copysign(ctx.height / 2.0 + 0.75, level)


def horizontal_row(rect: Rect, ctx: BandContext) -> BandItems:
    _x, y, _w, h = rect
    middle = y + h / 2.0
    step = STEP_SHARE * h
    key = band_key("horizontal", ctx.lo)
    items: list[Path | Text] = [_line(ctx, [(ctx.x(ctx.lo), middle), (ctx.x(ctx.hi), middle)], f"{key}:base")]
    unplaced: list[UnplacedLabel] = []
    points: list[tuple[float, float]] = []
    for row in ctx.bands.horizontal:
        span = _clip(row.s0, row.s1, ctx)
        if span is None:
            continue
        a, b = span
        l0, l1 = curvature_levels(row, ctx, step)
        for s in (a, b):
            point = (ctx.x(s), middle + _between(l0, l1, row.s0, row.s1, s))
            if not points or points[-1] != point:
                points.append(point)
        text = None
        if row.kind == "arc" and row.radius is not None:
            text = ctx.label("band.radius", {"radius": row.radius})
        elif row.kind in TRANSITIONS and row.a is not None:
            text = ctx.label("band.clothoid", {"a": row.a})
        if text is None:
            continue
        text_key = band_key("horizontal", row.s0)
        if not _fits(ctx, text, a, b):
            unplaced.append(UnplacedLabel(key=text_key, viewport_id=ctx.viewport_id, text=text))
            continue
        level = (l0 + l1) / 2.0 if row.kind != "arc" else l0
        anchor = ((ctx.x(a) + ctx.x(b)) / 2.0, middle + _far_side(level if level else 1.0, ctx))
        items.append(_text(ctx, text, anchor, 0.0, "mc", text_key))
    if len(points) >= 2:
        items.insert(1, _line(ctx, points, f"{key}:diagram"))
    return BandItems(paper_items=tuple(items), unplaced=tuple(unplaced))


def _cant_at(row: CantRow, s: float) -> float:
    t = 0.0 if row.s1 == row.s0 else (s - row.s0) / (row.s1 - row.s0)
    shape = 3.0 * t * t - 2.0 * t**3 if row.shape == "bloss" else t
    return row.d0_mm + (row.d1_mm - row.d0_mm) * shape


def cant_row(rect: Rect, ctx: BandContext) -> BandItems:
    _x, y, _w, h = rect
    middle = y + h / 2.0
    key = band_key("cant", ctx.lo)
    items: list[Path | Text] = [_line(ctx, [(ctx.x(ctx.lo), middle), (ctx.x(ctx.hi), middle)], f"{key}:base")]
    unplaced: list[UnplacedLabel] = []
    parts: list[tuple[CantRow, float, float]] = []
    largest = 0.0
    for row in ctx.bands.cant:
        span = _clip(row.s0, row.s1, ctx)
        if span is None:
            continue
        parts.append((row, *span))
        largest = max(largest, abs(_cant_at(row, span[0])), abs(_cant_at(row, span[1])))
    scale = STEP_SHARE * h / largest if largest > 0.0 else 0.0
    points: list[tuple[float, float]] = []
    for row, a, b in parts:
        count = BLOSS_SAMPLES if row.shape == "bloss" and row.d0_mm != row.d1_mm else 1
        for s in np.linspace(a, b, count + 1):
            point = (ctx.x(float(s)), middle + scale * _cant_at(row, float(s)))
            if not points or points[-1] != point:
                points.append(point)
        if row.d0_mm == row.d1_mm and row.d0_mm != 0.0:
            text = ctx.label("band.cant", {"cant": row.d0_mm})
            text_key = band_key("cant", row.s0)
            if not _fits(ctx, text, a, b):
                unplaced.append(UnplacedLabel(key=text_key, viewport_id=ctx.viewport_id, text=text))
                continue
            anchor = ((ctx.x(a) + ctx.x(b)) / 2.0, middle + _far_side(row.d0_mm, ctx))
            items.append(_text(ctx, text, anchor, 0.0, "mc", text_key))
    if len(points) >= 2:
        items.insert(1, _line(ctx, points, f"{key}:diagram"))
    return BandItems(paper_items=tuple(items), unplaced=tuple(unplaced))


def gradient_row(rect: Rect, ctx: BandContext) -> BandItems:
    _x, y, _w, h = rect
    middle = y + h / 2.0
    items: list[Path | Text] = []
    unplaced: list[UnplacedLabel] = []
    bounds: list[float] = []
    gap, allowance = CELL_GAP_MM / 2.0, LABEL_ALLOWANCE_MM
    for row in ctx.bands.vertical:
        if row.s1 - row.s0 <= STATION_TOL_M:
            continue
        span = _clip(row.s0, row.s1, ctx)
        if span is None:
            continue
        a, b = span
        bounds.extend((a, b))
        key = band_key("gradient", row.s0)
        if row.kind == "grade" and row.grade_permille is not None:
            texts = [
                (ctx.label("band.grade", {"grade": row.grade_permille}), middle + gap + ctx.depth, "bc"),
                (ctx.label("band.grade_length", {"length": row.s1 - row.s0}), middle - gap - allowance, "tc"),
            ]
        elif row.kind in CURVES and row.radius is not None:
            texts = [(ctx.label("band.curve", {"radius": row.radius}), middle, "mc")]
        else:
            continue
        if not all(_fits(ctx, text, a, b) for text, _y, _j in texts):
            if row.derived:  # the many short pieces of a parallel track's own shape are no missing labels
                continue
            joined = " / ".join(text for text, _y, _j in texts)
            unplaced.append(UnplacedLabel(key=key, viewport_id=ctx.viewport_id, text=joined))
            continue
        centre = (ctx.x(a) + ctx.x(b)) / 2.0
        for index, (text, at, justify) in enumerate(texts):
            items.append(_text(ctx, text, (centre, at), 0.0, justify, f"{key}:{index}"))
    for station in sorted(set(bounds)):
        at = ctx.x(station)
        items.insert(0, _line(ctx, [(at, y), (at, y + h)], f"{band_key('gradient', station)}:bound"))
    return BandItems(paper_items=tuple(items), unplaced=tuple(unplaced))


ROWS: Final = {
    "stations": stations_row,
    "horizontal": horizontal_row,
    "cant": cant_row,
    "gradient": gradient_row,
    "ground": ground_row,
    "design": design_row,
    "difference": difference_row,
}


def band_items(row: str, rect: Rect, ctx: BandContext) -> BandItems:
    """The paper items of one band row in `rect` (the row under the profile area, in paper millimetres)."""
    return ROWS[row](rect, ctx)

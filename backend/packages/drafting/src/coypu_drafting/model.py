"""The drawing model (ADR 0023 §3; contracts A1 to A3): paper primitives, the sheet's records and the composed
sheet.

Paper items are in millimetres from the paper's bottom-left corner. Model items are in metres of their
viewport's view frame. Everything is frozen float64. A layer is named by its name in the primitives, and
`ComposedSheet.layers` gives the layers in drawing order.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Final, Literal

import numpy as np

from coypu_drafting.message_keys import MESSAGES
from coypu_kernel.messages import keyed

LAYER_NAME: Final = re.compile(r"[a-z0-9_.-]{1,64}")
COLOUR: Final = re.compile(r"#[0-9a-fA-F]{6}")
JUSTIFY: Final = ("bl", "bc", "br", "ml", "mc", "mr", "tl", "tc", "tr")
FACES: Final = ("regular", "bold")
VIEW_KINDS: Final = (
    "plan",
    "profile",
    "cross_section",
    "detail",
    "schematic",
    "wiring_scheme",  # T-282
    "legend",
    "notes",
    "table",  # T-284
    "key_plan",
)
TEXT_HEIGHTS_MM: Final = (1.8, 2.5, 3.5, 5.0, 7.0, 10.0, 14.0, 20.0)
"""The lettering heights of EN ISO 3098, smallest first (T-258): every composed text height is one of them."""
PEN_WIDTHS_MM: Final = (0.13, 0.18, 0.25, 0.35, 0.5, 0.7, 1.0, 1.4, 2.0)
"""The line widths of ISO 128, thinnest first (T-258): a style's pens are snapped to them on load."""
SERIES_EPS: Final = 1e-6

CapStyle = Literal["butt", "round", "square"]
JoinStyle = Literal["miter", "round", "bevel"]
Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class Linetype:
    """A dash pattern in paper millimetres: dashes are positive, gaps negative."""

    name: str
    dashes: tuple[float, ...]

    def __post_init__(self) -> None:
        if not self.dashes or any(abs(value) <= 0.0 for value in self.dashes):
            raise keyed(MESSAGES, "drafting.linetype_dashes", name=self.name)


@dataclass(frozen=True)
class Pen:
    """A pen: a width in millimetres, a colour and an optional line type."""

    name: str
    width_mm: float
    colour: str
    linetype: Linetype | None = None
    cap: CapStyle = "butt"
    join: JoinStyle = "miter"

    def __post_init__(self) -> None:
        if not 0.0 < self.width_mm <= 10.0:
            raise keyed(MESSAGES, "drafting.pen_width", name=self.name, width=self.width_mm)
        if COLOUR.fullmatch(self.colour) is None:
            raise keyed(MESSAGES, "drafting.pen_colour", name=self.name, colour=self.colour)


@dataclass(frozen=True)
class Layer:
    """A named layer with its pen. `protect`: labels may not cross it. `max_n`: drawn only at scales 1:N, N <=
    max_n. `legend`: a sheet's legend lists it (T-258); `label` is its name in the style's language (its
    `legend.layer.<name>` label, else its name), which the legend and the PDF's layers show. Neither of the
    two takes part in comparing layers, so two styles that differ in language only give equal layers."""

    name: str
    pen: Pen
    protect: bool = False
    plot: bool = True
    max_n: int | None = None
    legend: bool = field(default=True, compare=False)
    label: str = field(default="", compare=False)

    def __post_init__(self) -> None:
        if LAYER_NAME.fullmatch(self.name) is None:
            raise keyed(MESSAGES, "drafting.layer_name", name=self.name)


@dataclass(frozen=True)
class TextRole:
    """A text role: its cap height, the smallest height a fit may reach, and its face."""

    name: str
    height_mm: float
    min_height_mm: float
    face: str = "regular"

    def __post_init__(self) -> None:
        if not 0.0 < self.min_height_mm <= self.height_mm:
            raise keyed(MESSAGES, "drafting.text_role_height", name=self.name)
        if self.face not in FACES:
            raise keyed(MESSAGES, "drafting.text_role_face", name=self.name, face=self.face)


def snap_height(height_mm: float) -> float:
    """The EN ISO 3098 height at or below `height_mm`; the smallest one below the series."""
    found = TEXT_HEIGHTS_MM[0]
    for height in TEXT_HEIGHTS_MM:
        if height <= height_mm + SERIES_EPS:
            found = height
    return found


def snap_width(width_mm: float) -> float:
    """The ISO 128 width nearest `width_mm`, the wider one of two as near."""
    return min(PEN_WIDTHS_MM, key=lambda width: (round(abs(width - width_mm), 6), -width))


def preferred_scale(scale_n: int) -> bool:
    """Whether 1:N is in the EN ISO 5455 series: N is 1, 2 or 5 times a power of ten."""
    if scale_n < 1:
        return False
    value = scale_n
    while value % 10 == 0:
        value //= 10
    return value in (1, 2, 5)


@dataclass(frozen=True)
class HatchFamily:
    """One family of a hatch's parallel lines (T-258): at `angle_deg`, `spacing_mm` apart, through the point
    `offset_mm` of the paper, each line's dash pattern moved `shift_mm` along it from the line before, and
    drawn in `dashes` (positive dashes, negative gaps; empty is a continuous line), all in paper
    millimetres."""

    angle_deg: float
    spacing_mm: float
    offset_mm: tuple[float, float] = (0.0, 0.0)
    shift_mm: float = 0.0
    dashes: tuple[float, ...] = ()

    def __post_init__(self) -> None:
        if not self.spacing_mm > 0.0 or any(abs(value) <= 0.0 for value in self.dashes):
            raise keyed(MESSAGES, "drafting.hatch_spacing", name=f"{self.angle_deg:g}")


@dataclass(frozen=True)
class HatchPattern:
    """A hatch: lines at `angle_deg`, `spacing_mm` apart, crossed at a right angle when `cross`. `families`
    (T-258) holds every family of lines; a pattern made with none has the family of its angle and spacing,
    and with `cross` the family a right angle from it."""

    name: str
    angle_deg: float
    spacing_mm: float
    cross: bool
    pen: Pen
    families: tuple[HatchFamily, ...] = ()

    def __post_init__(self) -> None:
        if not self.spacing_mm > 0.0:
            raise keyed(MESSAGES, "drafting.hatch_spacing", name=self.name)
        if not self.families:
            found = [HatchFamily(self.angle_deg, self.spacing_mm)]
            if self.cross:
                found.append(HatchFamily(self.angle_deg + 90.0, self.spacing_mm))
            object.__setattr__(self, "families", tuple(found))


@dataclass(frozen=True)
class Fill:
    """A fill: solid in a colour, or a hatch pattern."""

    kind: Literal["solid", "hatch"]
    colour: str
    hatch: HatchPattern | None = None

    def __post_init__(self) -> None:
        if self.kind == "hatch" and self.hatch is None:
            raise keyed(MESSAGES, "drafting.fill_pattern_missing")
        if self.kind == "solid" and self.hatch is not None:
            raise keyed(MESSAGES, "drafting.fill_pattern_unexpected")


def _points(points: Any) -> np.ndarray:
    array = np.array(points, dtype=np.float64)
    if array.ndim != 2 or array.shape[1] != 2:
        raise keyed(MESSAGES, "drafting.path_points")
    array.setflags(write=False)
    return array


@dataclass(frozen=True, eq=False)
class Path:
    """A polyline or a closed polygon. `pen` None means the layer's pen. `status` and `stage` are the entity's
    (D51, D52); an entity with no stage passes `up_to` filters and fails `only` ones (contract A5). `holes`
    are the rings a closed polygon's fill leaves out, each drawn in the path's pen (T-294)."""

    points: np.ndarray
    closed: bool
    layer: str
    pen: Pen | None = None
    fill: Fill | None = None
    status: str | None = None
    key: str | None = None
    stage: str | None = None
    holes: tuple[np.ndarray, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "points", _points(self.points))
        if self.holes:
            object.__setattr__(self, "holes", tuple(_points(hole) for hole in self.holes))

    @property
    def rings(self) -> tuple[np.ndarray, ...]:
        """The path's points, then each of its holes."""
        return (self.points, *self.holes)


@dataclass(frozen=True)
class Text:
    """A string. `height_mm` is the cap height. `anchor` is the point that `justify` names. `label_anchor` is
    a placed label's request anchor, which a label override is measured from."""

    text: str
    anchor: tuple[float, float]
    height_mm: float
    rotation_rad: float
    justify: str
    role: str
    face: str
    layer: str
    key: str | None = None
    label_anchor: tuple[float, float] | None = None

    def __post_init__(self) -> None:
        if self.justify not in JUSTIFY:
            raise keyed(MESSAGES, "drafting.text_justify", justify=self.justify, allowed=JUSTIFY)
        if self.face not in FACES:
            raise keyed(MESSAGES, "drafting.text_face", face=self.face, allowed=FACES)
        if not self.height_mm > 0.0:
            raise keyed(MESSAGES, "drafting.text_height")


@dataclass(frozen=True)
class Symbol:
    """A symbol of the style's library, at paper millimetres."""

    name: str
    at: tuple[float, float]
    scale: float
    rotation_rad: float
    layer: str
    key: str | None = None


@dataclass(frozen=True, eq=False)
class Image:
    """An embedded raster such as the base map, with its paper frame (x0, y0, x1, y1)."""

    png: bytes
    frame: Box
    layer: str


@dataclass(frozen=True)
class SymbolPath:
    points: tuple[tuple[float, float], ...]
    closed: bool


@dataclass(frozen=True)
class SymbolShape:
    """A symbol of the style's library: paths and circles in symbol millimetres around the insertion point."""

    paths: tuple[SymbolPath, ...]
    circles: tuple[tuple[float, float, float], ...]


@dataclass(frozen=True)
class LegendEntries:
    """What a sheet's legend lists (T-258): the layers drawn, the hatches, the symbols and the statuses, each
    by name, in the style's order; and the layers of the thin parts filled solid (T-269)."""

    layers: tuple[str, ...] = ()
    hatches: tuple[str, ...] = ()
    symbols: tuple[str, ...] = ()
    statuses: tuple[str, ...] = ()
    solids: tuple[str, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.layers or self.hatches or self.symbols or self.statuses or self.solids)


@dataclass(frozen=True)
class ViewportFrame:
    """A viewport's frame on the paper: an axis-aligned rectangle (x, y, w, h) in millimetres.

    `model_origin` and `rotation_rad` give the model-to-paper transform (contract A4). `space` is `crs` for
    a plan (its model is the project's coordinates, so it is a DXF region at offset zero) and `local`
    otherwise.
    """

    viewport_id: str
    kind: str
    rect: tuple[float, float, float, float]
    scale_n: int
    vertical_n: int | None
    model_origin: tuple[float, float]
    rotation_rad: float
    space: Literal["crs", "local"] = "local"

    def __post_init__(self) -> None:
        if self.rect[2] <= 0.0 or self.rect[3] <= 0.0:
            raise keyed(MESSAGES, "drafting.viewport_frame", viewport_id=self.viewport_id)
        if self.scale_n < 1:
            raise keyed(MESSAGES, "drafting.scale_denominator")


@dataclass(frozen=True)
class RevisionRow:
    """A revision of a sheet. `date` is an ISO date (YYYY-MM-DD)."""

    rev: str
    date: str
    description: str
    by: str


@dataclass(frozen=True)
class SheetSet:
    """A sheet set of a variant: its name and its user fields."""

    id: str
    variant_id: str
    name: str
    fields: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class AlignmentRange:
    alignment_id: str
    s_from: float
    s_to: float


@dataclass(frozen=True)
class WorldBox:
    e0: float
    n0: float
    e1: float
    n1: float


@dataclass(frozen=True)
class Stations:
    alignment_id: str
    stations: tuple[float, ...]


@dataclass(frozen=True)
class NoTarget:
    pass


Target = AlignmentRange | WorldBox | Stations | NoTarget


@dataclass(frozen=True)
class Angle:
    degrees: float


Orientation = Literal["along_alignment", "north_up"] | Angle


@dataclass(frozen=True)
class StageFilter:
    stage_id: str
    mode: Literal["only", "up_to"]


@dataclass(frozen=True)
class TrackPoint:
    track_id: str
    s: float
    y: float
    h: float | None = None


@dataclass(frozen=True)
class WorldPoint:
    e: float
    n: float
    h: float | None = None


Anchor = TrackPoint | WorldPoint


@dataclass(frozen=True)
class Dimension:
    id: str
    kind: str
    points: tuple[Anchor, ...]
    offset_mm: float
    text: str | None = None


@dataclass(frozen=True)
class LabelOverride:
    offset_mm: tuple[float, float] | None = None
    rotation_rad: float | None = None
    hidden: bool = False


@dataclass(frozen=True)
class Viewport:
    """A viewport of a sheet (contract A2). Its frame is `rect` in paper millimetres."""

    id: str
    kind: str
    rect: tuple[float, float, float, float]
    scale_n: int
    vertical_n: int | None
    target: Target
    orientation: Orientation
    layers: tuple[str, ...] = ()
    statuses: tuple[str, ...] = ()
    stage: StageFilter | None = None
    dimensions: tuple[Dimension, ...] = ()
    label_overrides: Mapping[str, LabelOverride] = field(default_factory=dict)
    options: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.kind not in VIEW_KINDS:
            raise keyed(MESSAGES, "drafting.viewport_kind", kind=self.kind, allowed=VIEW_KINDS)


@dataclass(frozen=True)
class Mark:
    """A mark on the sheet itself, in paper millimetres (T-284, contract 4): a revision `cloud` around `rect`,
    a detail `callout` around it (its `shape` a `rect` or a `circle`), or a `note` whose leader points at
    `point`. `at` is where its text stands."""

    id: str
    kind: str
    at: tuple[float, float]
    rect: tuple[float, float, float, float] | None = None
    point: tuple[float, float] | None = None
    text: str = ""
    shape: str = "rect"
    target_sheet: str | None = None
    target_viewport: str | None = None


@dataclass(frozen=True)
class Sheet:
    """A sheet (contract A2): its number, title, definitions by hash, fields, revisions and viewports."""

    id: str
    sheet_set_id: str
    variant_id: str
    number: int
    title: str
    template: str
    style: str
    fields: Mapping[str, str]
    revisions: tuple[RevisionRow, ...]
    viewports: tuple[Viewport, ...]
    marks: tuple[Mark, ...] = ()


@dataclass(frozen=True, eq=False)
class ModelRegion:
    """Where a viewport's model space sits in the DXF: `crs` (offset zero) or `local` (placed in a row)."""

    sheet_id: str
    viewport_id: str
    kind: Literal["crs", "local"]
    offset: tuple[float, float]
    bounds: Box


@dataclass(frozen=True)
class UnplacedLabel:
    key: str | None
    viewport_id: str
    text: str


@dataclass(frozen=True)
class DrawingIssue:
    """A keyed issue (ADR 0019): `key` is the message key, `args` its named values."""

    key: str
    args: Mapping[str, Any] = field(default_factory=dict)
    viewport_id: str | None = None


@dataclass(frozen=True, eq=False)
class ComposedViewport:
    """A composed viewport: its frame, its culled model items (not clipped) and their bounds."""

    frame: ViewportFrame
    model_items: tuple[Path | Image, ...]
    model_bounds: Box | None


@dataclass(frozen=True, eq=False)
class ComposedSheet:
    """The composed sheet (contract A3). `digest` is the SHA-256 over every other member, floats rounded to
    1e-6."""

    sheet_id: str
    paper: tuple[float, float]
    layers: tuple[Layer, ...]
    pens: tuple[Pen, ...]
    linetypes: tuple[Linetype, ...]
    paper_items: tuple[Path | Text | Symbol | Image, ...]
    viewports: tuple[ComposedViewport, ...]
    unplaced: tuple[UnplacedLabel, ...]
    issues: tuple[DrawingIssue, ...]
    digest: str
    legend: LegendEntries = field(default_factory=LegendEntries)
    """What the sheet's own viewports draw, as its legend lists it (T-258); a set's cover gathers them."""
    symbols: Mapping[str, SymbolShape] = field(default_factory=dict)
    """The shapes of the symbols the sheet places, from its style (T-258), which every writer draws."""
    title: str = ""
    code: str = ""
    """The sheet's title and its drawing code (`sheet.code`), which name it in an export (T-258)."""

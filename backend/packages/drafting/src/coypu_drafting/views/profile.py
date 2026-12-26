"""The longitudinal profile view (ADR 0023 §4; T-217): registered for the kind `profile`.

**Layout of the frame** (contract 2). A header column `header_mm` wide at the left holds the band titles and
the height scale. The rest is the profile area on top and the band rows below it, each row the style's height
for it (`profile.bands`). When the rows leave less than `MIN_AREA_MM` for the profile, they are dropped and
`drawing.profile_bands_dropped` is given. The model region (the `ViewportFrame`) is the profile area alone;
the header and the bands are paper items.

**Model frame** (contract 3). `(s − s0, (H − H_datum) · Nh / Nv)` with `s0 = s_from`, and the transform maps
(0, 0) to the profile area's bottom-left corner; θ is 0. The automatic datum is the lowest design or ground
height drawn, less `DATUM_MARGIN_M`, rounded down to a whole metre (to 5 m when Nv ≥ 500). A range wider
than the area at Nh gives `drawing.viewport_overflow {fits_to}`; heights above the area's top give
`drawing.profile_overflow`. Both are still drawn.

**Model content** (contract 4), keyed `<layer>:<lineage>:<code>:<s_from in mm>:<s_to in mm>`, over the range
clamped to the alignment:
- `profile.design`: H(s) from the kernel's vertical alignment at its key stations, the vertical curves
  subdivided so the chord sag is at most `DESIGN_SAG_M` of true height;
- `profile.ground`: the ground under the centreline at every metre (`station_grid`), broken where there is no
  ground;
- `profile.tangent`: the VPI tangent polygon, extended along the first and last grades to the range ends;
- `profile.structure`: a bridge's deck soffit with its ends (vertical lines at s₀ and s₁ up to the design
  height), a tunnel's outline (its crown over the design line) in the dashed line type;
- `profile.cut` and `profile.fill`: the regions between the ground and the design height at the ground's
  samples, split at the crossings (linear between samples) and hatched with the style's `cut` and `fill`;
- `profile.grid`: vertical lines at displayed chainage multiples of `major_m`, horizontal lines every
  `height_step_m` (automatic: the smallest of 1, 2, 5, 10, 20, … m that keeps them `GRID_MIN_MM` apart).

**Annotation** (contract 5): `label.vpi` (or `label.vpi_plain` for a VPI with no curve) above the design line
with a vertical leader (priority 10), its T and f from the bands' curve row (`T = (s1 − s0) / 2`,
`f = T² / (2R)`); `label.grade` along each grade (priority 20); `label.structure` (priority 30); the height
scale and `label.datum` in the header; chainage ticks along the area's bottom edge by the plan's chainage
rule, labelled only when the `stations` band is not drawn. The ends that another profile of the set continues
carry `label.continued_from` and `label.continued_to` (contract 7). Dimensions resolve a `TrackPoint` as
(s, h or the design height) through `annotate.dimensions.profile_point`.

**Options** (`viewport.options`; a sheet row's options hold scalars): `datum_m` (a number; absent, null or
`auto` for the automatic datum), `bands` (a list or comma-separated text of rows, in order), `ground` and
`cut_fill` (bool), `grid` (a mapping `{major_m, height_step_m}`, or the scalar options `grid.major_m` and
`grid.height_step_m`; `auto` for the automatic step) and `header_mm`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

import numpy as np

from coypu_design.alignment.alignment_design import ChainageBreak
from coypu_design.alignment.bands import Bands, VerticalRow
from coypu_design.alignment.chainage import displayed_station
from coypu_design.earthworks import station_grid
from coypu_drafting.annotate.candidates import Candidate, line_candidates, point_candidates
from coypu_drafting.annotate.chainage import chainage_stations
from coypu_drafting.annotate.common import ANNOTATION, LABEL_GAP_MM, LABEL_ROLE, Annotation, joined
from coypu_drafting.annotate.dimensions import DimensionEngine, profile_point
from coypu_drafting.annotate.labels import LabelRequest
from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.formats import BAND_ROWS, STRUCTURE_KINDS, style_label
from coypu_drafting.model import (
    AlignmentRange,
    Anchor,
    DrawingIssue,
    Fill,
    Path,
    Pen,
    Symbol,
    Text,
    TrackPoint,
    UnplacedLabel,
    Viewport,
    ViewportFrame,
)
from coypu_drafting.text import fit_text, text_width
from coypu_drafting.transform import ViewTransform
from coypu_drafting.view import (
    HEIGHT_SYSTEM_FIELD,
    ComposeContext,
    DrawingView,
    PlanTrack,
    ProfileStructure,
    SetLayout,
    SheetInfo,
    ViewContent,
    register_styled_frame,
    register_view,
)
from coypu_drafting.views.bands import BAND_LAYER, BandContext, band_items
from coypu_kernel.geometry.vertical import VerticalAlignment

KIND: Final = "profile"
HEADER_MM: Final = 40.0
MIN_AREA_MM: Final = 10.0
"""The least height the band rows must leave for the profile area."""
DESIGN_SAG_M: Final = 0.001
"""The design line's chord sag bound in true height (contract 4)."""
GROUND_STEP_M: Final = 1.0
DATUM_MARGIN_M: Final = 2.0
DATUM_COARSE_NV: Final = 500
GRID_MAJOR_M: Final = 100.0
GRID_MIN_MM: Final = 10.0
"""The least paper distance between two horizontal grid lines with an automatic step."""
HEIGHT_STEPS: Final = (1.0, 2.0, 5.0)
FIT_SLACK_MM: Final = 1e-9
STATION_TOL_M: Final = 1e-9
CONTINUE_TOL_M: Final = 1e-6
VPI_PRIORITY: Final = 10
CHAINAGE_PRIORITY: Final = 10
GRADE_PRIORITY: Final = 20
STRUCTURE_PRIORITY: Final = 30
VPI_RISES_MM: Final = (2.0, 6.0, 10.0, 15.0, 20.0, 30.0, 40.0)
"""How far above its anchor a VPI label is tried, in order."""
GRADE_STEP_MM: Final = 8.0
SCALE_TICK_MM: Final = 2.0
HEADER_PAD_MM: Final = 2.0
NOTE_INSET_MM: Final = 2.0
TANGENT_DASHED: Final = "dashed"
VPI_SYMBOL: Final = "vpi"

Rect = tuple[float, float, float, float]


# --- options and layout ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class ProfileOptions:
    datum_m: float | None
    bands: tuple[str, ...]
    ground: bool
    cut_fill: bool
    major_m: float
    height_step_m: float | None
    header_mm: float


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _rows(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        names = [part.strip() for part in value.split(",")]
    elif isinstance(value, (list, tuple)):
        names = [str(part).strip() for part in value]
    else:
        return BAND_ROWS
    return tuple(dict.fromkeys(name for name in names if name in BAND_ROWS))


def profile_options(viewport: Viewport) -> ProfileOptions:
    """The profile's options, each with its default where the viewport does not give it (contract 1)."""
    options: Mapping[str, Any] = viewport.options
    grid = options.get("grid")
    grid = grid if isinstance(grid, Mapping) else {}
    major = _number(options.get("grid.major_m", grid.get("major_m")))
    step = _number(options.get("grid.height_step_m", grid.get("height_step_m")))
    header = _number(options.get("header_mm"))
    return ProfileOptions(
        datum_m=_number(options.get("datum_m")),
        bands=_rows(options["bands"]) if "bands" in options else BAND_ROWS,
        ground=bool(options.get("ground", True)),
        cut_fill=bool(options.get("cut_fill", True)),
        major_m=major if major is not None and major > 0.0 else GRID_MAJOR_M,
        height_step_m=step if step is not None and step > 0.0 else None,
        header_mm=header if header is not None and header >= 0.0 else HEADER_MM,
    )


@dataclass(frozen=True)
class ProfileLayout:
    """The parts of a profile's frame on paper: the header column (full height), the profile area and the
    band rows from the top, each row spanning the area's width."""

    header: Rect
    area: Rect
    rows: tuple[tuple[str, Rect], ...]


def profile_layout(
    viewport: Viewport, style: DrawingStyle, options: ProfileOptions
) -> tuple[ProfileLayout, tuple[DrawingIssue, ...]]:
    x, y, width, height = viewport.rect
    header = min(options.header_mm, width / 2.0)
    heights = [style.profile.band_heights_mm[row] for row in options.bands]
    needed = sum(heights)
    issues: list[DrawingIssue] = []
    names = options.bands
    if height - needed < MIN_AREA_MM:
        if names:
            issues.append(
                DrawingIssue(
                    "drawing.profile_bands_dropped", {"needed": needed, "available": height}, viewport.id
                )
            )
        names, heights, needed = (), [], 0.0
    area_x = x + header
    area_w = width - header
    rows: list[tuple[str, Rect]] = []
    top = y + needed
    for name, row_height in zip(names, heights, strict=True):
        top -= row_height
        rows.append((name, (area_x, top, area_w, row_height)))
    layout = ProfileLayout(
        header=(x, y, header, height), area=(area_x, y + needed, area_w, height - needed), rows=tuple(rows)
    )
    return layout, tuple(issues)


def _exaggeration(viewport: Viewport) -> float:
    vertical = viewport.vertical_n if viewport.vertical_n else viewport.scale_n
    return viewport.scale_n / vertical


def profile_frame(
    view: DrawingView, viewport: Viewport, style: DrawingStyle
) -> tuple[ViewportFrame, tuple[DrawingIssue, ...]]:
    """The frame of a profile viewport (contracts 2, 3 and 7): its rectangle is the profile area, and its
    transform maps the model's (0, 0) to the area's bottom-left corner."""
    del view
    options = profile_options(viewport)
    layout, found = profile_layout(viewport, style, options)
    issues = list(found)
    _ax, _ay, width, height = layout.area
    scale = viewport.scale_n / 1000.0
    target = viewport.target
    if isinstance(target, AlignmentRange) and target.s_to > target.s_from:
        if (target.s_to - target.s_from) / scale > width + FIT_SLACK_MM:
            fits = target.s_from + width * scale
            issues.append(
                DrawingIssue(
                    "drawing.viewport_overflow",
                    {"fits_to": math.floor(fits * 10.0 + 1e-9) / 10.0},
                    viewport.id,
                )
            )
    frame = ViewportFrame(
        viewport_id=viewport.id,
        kind=viewport.kind,
        rect=layout.area,
        scale_n=viewport.scale_n,
        vertical_n=viewport.vertical_n,
        model_origin=(width / 2.0 * scale, height / 2.0 * scale),
        rotation_rad=0.0,
        space="local",
    )
    return frame, tuple(issues)


# --- model geometry ---------------------------------------------------------------------------------------


def model_key(layer: str, lineage: str, code: str, s_from: float, s_to: float) -> str:
    """The key of a profile's model item: its layer, the design's lineage, a code and the range in mm."""
    return f"{layer}:{lineage}:{code}:{round(s_from * 1000.0)}:{round(s_to * 1000.0)}"


def auto_datum(lowest: float, vertical_n: int) -> float:
    """The automatic datum (contract 3): `DATUM_MARGIN_M` below the lowest height, rounded down to a whole
    metre, or to 5 m when Nv ≥ 500."""
    step = 5.0 if vertical_n >= DATUM_COARSE_NV else 1.0
    return math.floor((lowest - DATUM_MARGIN_M) / step) * step


def auto_height_step(vertical_n: int) -> float:
    """The smallest of 1, 2, 5, 10, 20, 50, … m whose lines lie at least `GRID_MIN_MM` apart at 1:Nv."""
    decade = 1.0
    while True:
        for base in HEIGHT_STEPS:
            step = base * decade
            if step * 1000.0 / vertical_n >= GRID_MIN_MM - FIT_SLACK_MM:
                return step
        decade *= 10.0


def _curve_rate(vertical: VerticalAlignment, station: float) -> float:
    """|H''| at a station: |g2 − g1| / L inside a vertical curve, 0 on a grade."""
    stations, half, grades = vertical.pvi_stations, vertical.curve_half_lengths(), vertical.grades
    for j in range(1, len(stations) - 1):
        if half[j] > 0.0 and stations[j] - half[j] <= station <= stations[j] + half[j]:
            return abs(float(grades[j] - grades[j - 1])) / (2.0 * float(half[j]))
    return 0.0


def design_stations(
    vertical: VerticalAlignment, lo: float, hi: float, sag_m: float = DESIGN_SAG_M
) -> np.ndarray:
    """The stations of the design line over [lo, hi]: the range ends and the key stations (PVIs, curve ends)
    between them, with each curve cut into chords whose sag on the parabola, c² |H''| / 8, is at most
    `sag_m`."""
    keys = sorted({lo, hi, *(float(s) for s in vertical.key_stations() if lo < s < hi)})
    out = [keys[0]]
    for a, b in zip(keys[:-1], keys[1:], strict=True):
        rate = _curve_rate(vertical, (a + b) / 2.0)
        count = 1 if rate <= 0.0 else max(1, math.ceil((b - a) / math.sqrt(8.0 * sag_m / rate)))
        out.extend(np.linspace(a, b, count + 1)[1:].tolist())
    return np.asarray(out, dtype=np.float64)


def tangent_heights(vertical: VerticalAlignment, stations: np.ndarray) -> np.ndarray:
    """The VPI polygon's height at stations: the grade lines through the VPIs, the first and last extended."""
    st, el, grades = vertical.pvi_stations, vertical.pvi_elevations, vertical.grades
    s = np.asarray(stations, dtype=np.float64)
    if len(st) < 2:
        return np.full(s.shape, float(el[0]))
    index = np.clip(np.searchsorted(st, s, side="right") - 1, 0, len(st) - 2)
    return el[index] + grades[index] * (s - st[index])


def _sign(value: float) -> int:
    return (value > 0.0) - (value < 0.0)


def cut_fill_regions(
    stations: np.ndarray, ground: np.ndarray, design: np.ndarray
) -> tuple[list[np.ndarray], list[np.ndarray]]:
    """The cut regions (ground above design) and fill regions (design above ground) between two lines
    sampled at the same stations, as rings of (station, height) in true metres. Both lines are linear between
    samples; a sign change is split at its exact crossing. A span with no ground on either end has no
    region."""
    cut: list[np.ndarray] = []
    fill: list[np.ndarray] = []
    run = 0
    top: list[tuple[float, float]] = []
    bottom: list[tuple[float, float]] = []

    def close() -> None:
        if run != 0 and len(top) >= 2:
            ring = np.array(top + bottom[::-1], dtype=np.float64)
            (cut if run > 0 else fill).append(ring)

    for i in range(len(stations) - 1):
        s0, s1 = float(stations[i]), float(stations[i + 1])
        g0, g1 = float(ground[i]), float(ground[i + 1])
        h0, h1 = float(design[i]), float(design[i + 1])
        if not (math.isfinite(g0) and math.isfinite(g1)):
            close()
            run, top, bottom = 0, [], []
            continue
        d0, d1 = g0 - h0, g1 - h1
        start, end = (s0, g0, h0), (s1, g1, h1)
        if d0 * d1 < 0.0:
            t = d0 / (d0 - d1)
            crossing = (s0 + t * (s1 - s0), g0 + t * (g1 - g0), h0 + t * (h1 - h0))
            pieces = [(_sign(d0), start, crossing), (_sign(d1), crossing, end)]
        else:
            pieces = [(_sign(d0) if d0 != 0.0 else _sign(d1), start, end)]
        for sign, a, b in pieces:
            if sign != run or not top:
                close()
                run, top, bottom = sign, [(a[0], a[1])], [(a[0], a[2])]
            top.append((b[0], b[1]))
            bottom.append((b[0], b[2]))
    close()
    return cut, fill


def true_area(ring_model: np.ndarray, exaggeration: float) -> float:
    """The area of a model ring in true square metres: its shoelace area with the exaggeration undone."""
    x, y = ring_model[:, 0], ring_model[:, 1]
    return abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))) / 2.0 / exaggeration


def _runs(stations: np.ndarray, heights: np.ndarray) -> list[tuple[np.ndarray, np.ndarray]]:
    """The runs of finite heights, each of at least two samples."""
    finite = np.isfinite(heights)
    out: list[tuple[np.ndarray, np.ndarray]] = []
    start: int | None = None
    for i, ok in enumerate([*finite.tolist(), False]):
        if ok and start is None:
            start = i
        elif not ok and start is not None:
            if i - start >= 2:
                out.append((stations[start:i], heights[start:i]))
            start = None
    return out


def _clip_line(line: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """A (station, height) polyline limited to [lo, hi], with its ends interpolated."""
    s, h = line[:, 0], line[:, 1]
    a, b = max(lo, float(s[0])), min(hi, float(s[-1]))
    if not b > a:
        return np.empty((0, 2))
    inner = (s > a) & (s < b)
    stations = np.concatenate([[a], s[inner], [b]])
    return np.column_stack([stations, np.interp(stations, s, h)])


def profile_neighbours(
    layout: SetLayout, sheet_id: str, alignment_id: str, s_from: float, s_to: float
) -> tuple[SheetInfo | None, SheetInfo | None]:
    """The sheets whose profile on the alignment ends at `s_from` and starts at `s_to` (contract 7): the first
    of each in set order, None when there is none."""
    before: SheetInfo | None = None
    after: SheetInfo | None = None
    for sheet in layout.sheets:
        if sheet.id == sheet_id:
            continue
        for viewport in sheet.viewports:
            if viewport.kind != KIND or viewport.alignment_id != alignment_id or viewport.range is None:
                continue
            low, high = viewport.range
            if before is None and abs(high - s_from) <= CONTINUE_TOL_M:
                before = sheet
            if after is None and abs(low - s_to) <= CONTINUE_TOL_M:
                after = sheet
    return before, after


# --- the composer -----------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class _Frame:
    """What a profile's parts share: the range, the datum, the scales and the mapping to model and paper."""

    viewport_id: str
    lineage: str
    s_from: float
    s_to: float
    lo: float
    hi: float
    datum: float
    exaggeration: float
    vertical_n: int
    transform: ViewTransform
    style: DrawingStyle
    breaks: tuple[ChainageBreak, ...]
    height_system: str = ""

    def model(self, stations: np.ndarray, heights: np.ndarray) -> np.ndarray:
        s = np.asarray(stations, dtype=np.float64)
        h = np.asarray(heights, dtype=np.float64)
        return np.column_stack([s - self.s_from, (h - self.datum) * self.exaggeration])

    def paper(self, station: float, height: float) -> np.ndarray:
        return self.transform.to_paper(self.model(np.array([station]), np.array([height]))[0])

    def key(self, layer: str, code: str) -> str:
        return model_key(layer, self.lineage, code, self.s_from, self.s_to)

    def label(self, key: str, values: Mapping[str, object]) -> str:
        return style_label(self.style.labels, key, values, self.style.number_formats)

    def shown(self, station: float) -> float:
        return displayed_station(self.breaks, station)


def _known(items: list[Path], style: DrawingStyle) -> tuple[list[Path], list[str]]:
    names = {layer.name for layer in style.layers}
    kept = [item for item in items if item.layer in names]
    missing = list(dict.fromkeys(item.layer for item in items if item.layer not in names))
    return kept, missing


def _hatch(style: DrawingStyle, name: str) -> Fill | None:
    pattern = style.hatches.get(name)
    return None if pattern is None else Fill("hatch", pattern.pen.colour, pattern)


def _dashed_pen(style: DrawingStyle, layer: str) -> Pen | None:
    if not style.has_layer(layer):
        return None
    pen = style.layer(layer).pen
    dashed = style.linetype_for(TANGENT_DASHED, pen.width_mm)
    if dashed is None:
        return None
    return Pen(name=f"{layer}.hidden", width_mm=pen.width_mm, colour=pen.colour, linetype=dashed)


def _paper_layer(style: DrawingStyle, name: str) -> str:
    return name if style.has_layer(name) else ANNOTATION


class ProfileComposer:
    """The composer of a profile viewport (T-217): its model content, its header and bands, and its labels."""

    def compose(self, view: DrawingView, viewport: Viewport, ctx: ComposeContext) -> ViewContent:
        target = viewport.target
        track = None
        if isinstance(target, AlignmentRange) and target.s_to > target.s_from:
            track = view.profile_track(target.alignment_id)
        if track is None or not isinstance(target, AlignmentRange):
            return ViewContent(issues=(DrawingIssue("drawing.profile_target", {}, viewport.id),))
        alignment = track.alignment
        lo = max(target.s_from, float(alignment.station_start))
        hi = min(target.s_to, float(alignment.station_end))
        if not hi > lo:
            return ViewContent(issues=(DrawingIssue("drawing.profile_target", {}, viewport.id),))
        style = ctx.style
        options = profile_options(viewport)
        layout, _issues = profile_layout(viewport, style, options)
        vertical = alignment.vertical
        design_s = design_stations(vertical, lo, hi)
        design_h = np.asarray(vertical.elevation(design_s), dtype=np.float64)
        ground_s = station_grid(lo, hi, GROUND_STEP_M)
        ground_h: np.ndarray | None = None
        if options.ground or options.cut_fill:
            sampled = view.profile_ground(target.alignment_id, ground_s)
            if sampled is not None:
                ground_h = np.asarray(sampled, dtype=np.float64)
        datum = options.datum_m
        if datum is None:
            lowest = float(design_h.min())
            if ground_h is not None and np.any(np.isfinite(ground_h)):
                lowest = min(lowest, float(np.nanmin(ground_h)))
            datum = auto_datum(lowest, viewport.vertical_n or viewport.scale_n)
        frame = _Frame(
            viewport_id=viewport.id,
            lineage=track.lineage,
            s_from=target.s_from,
            s_to=target.s_to,
            lo=lo,
            hi=hi,
            datum=datum,
            exaggeration=_exaggeration(viewport),
            vertical_n=viewport.vertical_n or viewport.scale_n,
            transform=ctx.transform,
            style=style,
            breaks=tuple(view.chainage_breaks(target.alignment_id)),
            height_system=view.project_fields().get(HEIGHT_SYSTEM_FIELD, ""),
        )
        issues: list[DrawingIssue] = []
        model = self._model(view, track, frame, options, layout, design_s, design_h, ground_s, ground_h)
        kept, missing = _known(model, style)
        issues.extend(DrawingIssue("drawing.layer_missing", {"layer": name}, viewport.id) for name in missing)
        top = layout.area[3] * viewport.scale_n / 1000.0
        highest = max(
            [float(design_h.max())]
            + ([float(np.nanmax(ground_h))] if ground_h is not None and np.any(np.isfinite(ground_h)) else [])
        )
        if (highest - datum) * frame.exaggeration > top + STATION_TOL_M:
            issues.append(
                DrawingIssue(
                    "drawing.profile_overflow",
                    {"height": highest, "top": datum + top / frame.exaggeration},
                    viewport.id,
                )
            )
        bands = view.profile_bands(target.alignment_id, lo, hi)
        paper, unplaced = self._frame_items(layout, frame, options, bands, ctx, track)
        parts = [
            self._vpis(bands, vertical, frame, ctx),
            self._grades(bands, vertical, frame, ctx),
            self._structures(view, track, frame),
            self._chainage(frame, layout, "stations" not in [name for name, _rect in layout.rows]),
            self._continuation(ctx, target, frame),
            self._dimensions(view, viewport, frame, ctx),
        ]
        annotation = joined(parts)
        issues.extend(annotation.issues)
        return ViewContent(
            model_items=tuple(kept),
            paper_items=(*paper, *annotation.paper_items),
            label_requests=annotation.label_requests,
            protected=annotation.protected,
            obstacles=annotation.obstacles,
            issues=tuple(issues),
            unplaced=tuple(unplaced),
        )

    # --- model -----------------------------------------------------------------------------------------

    def _model(
        self,
        view: DrawingView,
        track: PlanTrack,
        frame: _Frame,
        options: ProfileOptions,
        layout: ProfileLayout,
        design_s: np.ndarray,
        design_h: np.ndarray,
        ground_s: np.ndarray,
        ground_h: np.ndarray | None,
    ) -> list[Path]:
        style = frame.style
        vertical = track.alignment.vertical
        status = {"status": track.status, "stage": track.stage}
        items: list[Path] = []
        items.extend(self._grid(frame, options, layout))
        if ground_h is not None and options.cut_fill:
            design_at_ground = np.asarray(vertical.elevation(ground_s), dtype=np.float64)
            cut, fill = cut_fill_regions(ground_s, ground_h, design_at_ground)
            for layer, hatch, rings in (("profile.cut", "cut", cut), ("profile.fill", "fill", fill)):
                for ring in rings:
                    code = f"{round(float(ring[0, 0]) * 1000.0)}"
                    items.append(
                        Path(
                            points=frame.model(ring[:, 0], ring[:, 1]),
                            closed=True,
                            layer=layer,
                            fill=_hatch(style, hatch),
                            key=frame.key(layer, code),
                        )
                    )
        if ground_h is not None and options.ground:
            for stations, heights in _runs(ground_s, ground_h):
                code = f"{round(float(stations[0]) * 1000.0)}"
                items.append(
                    Path(
                        points=frame.model(stations, heights),
                        closed=False,
                        layer="profile.ground",
                        key=frame.key("profile.ground", code),
                    )
                )
        inner = [float(s) for s in vertical.pvi_stations if frame.lo < s < frame.hi]
        tangent_s = np.asarray([frame.lo, *inner, frame.hi], dtype=np.float64)
        items.append(
            Path(
                points=frame.model(tangent_s, tangent_heights(vertical, tangent_s)),
                closed=False,
                layer="profile.tangent",
                key=frame.key("profile.tangent", "polygon"),
                **status,
            )
        )
        items.extend(self._structure_items(view, track, frame))
        items.append(
            Path(
                points=frame.model(design_s, design_h),
                closed=False,
                layer="profile.design",
                key=frame.key("profile.design", "line"),
                **status,
            )
        )
        return items

    def _grid(self, frame: _Frame, options: ProfileOptions, layout: ProfileLayout) -> list[Path]:
        _ax, _ay, _aw, area_h = layout.area
        top = area_h * frame.transform.scale_n / 1000.0
        x0, x1 = frame.lo - frame.s_from, frame.hi - frame.s_from
        items: list[Path] = []
        for station in chainage_stations(frame.lo, frame.hi, options.major_m, frame.breaks):
            x = float(station) - frame.s_from
            items.append(
                Path(
                    points=np.array([[x, 0.0], [x, top]]),
                    closed=False,
                    layer="profile.grid",
                    key=frame.key("profile.grid", f"s{round(float(station) * 1000.0)}"),
                )
            )
        step = options.height_step_m or auto_height_step(frame.vertical_n)
        for k, height in enumerate(self.grid_heights(frame, step, top)):
            y = (height - frame.datum) * frame.exaggeration
            items.append(
                Path(
                    points=np.array([[x0, y], [x1, y]]),
                    closed=False,
                    layer="profile.grid",
                    key=frame.key("profile.grid", f"h{k}"),
                )
            )
        return items

    @staticmethod
    def grid_heights(frame: _Frame, step: float, top_model: float) -> list[float]:
        """The heights of the horizontal grid lines: the datum and every `step` above it in the area."""
        out = []
        k = 0
        while k * step * frame.exaggeration <= top_model + 1e-9:
            out.append(frame.datum + k * step)
            k += 1
        return out

    def _structure_items(self, view: DrawingView, track: PlanTrack, frame: _Frame) -> list[Path]:
        vertical = track.alignment.vertical
        items: list[Path] = []
        for structure in self._structures_in(view, track, frame):
            line = _clip_line(np.asarray(structure.line, dtype=np.float64), frame.lo, frame.hi)
            if len(line) < 2:
                continue
            status = {"status": structure.status, "stage": structure.stage}
            layer = "profile.structure"
            if structure.kind == "bridge":
                items.append(
                    Path(
                        points=frame.model(line[:, 0], line[:, 1]),
                        closed=False,
                        layer=layer,
                        key=frame.key(layer, f"{structure.id}:deck"),
                        **status,
                    )
                )
                source = np.asarray(structure.line, dtype=np.float64)
                for name, end in (("end0", structure.s0), ("end1", structure.s1)):
                    if not frame.lo - STATION_TOL_M <= end <= frame.hi + STATION_TOL_M:
                        continue
                    bottom = float(np.interp(end, source[:, 0], source[:, 1]))
                    deck = float(vertical.elevation(np.array([end]))[0])
                    items.append(
                        Path(
                            points=frame.model(np.array([end, end]), np.array([bottom, deck])),
                            closed=False,
                            layer=layer,
                            key=frame.key(layer, f"{structure.id}:{name}"),
                            **status,
                        )
                    )
            else:
                rail = np.asarray(vertical.elevation(line[:, 0]), dtype=np.float64)
                ring = np.vstack([line, np.column_stack([line[::-1, 0], rail[::-1]])])
                items.append(
                    Path(
                        points=frame.model(ring[:, 0], ring[:, 1]),
                        closed=True,
                        layer=layer,
                        pen=_dashed_pen(frame.style, layer),
                        key=frame.key(layer, f"{structure.id}:outline"),
                        **status,
                    )
                )
        return items

    @staticmethod
    def _structures_in(view: DrawingView, track: PlanTrack, frame: _Frame) -> list[ProfileStructure]:
        return [
            structure
            for structure in view.profile_structures(track.id)
            if structure.kind in STRUCTURE_KINDS and structure.s1 >= frame.lo and structure.s0 <= frame.hi
        ]

    # --- paper: header, bands, scale -------------------------------------------------------------------

    def _frame_items(
        self,
        layout: ProfileLayout,
        frame: _Frame,
        options: ProfileOptions,
        bands: Bands | None,
        ctx: ComposeContext,
        track: PlanTrack,
    ) -> tuple[list[Path | Text | Symbol], list[UnplacedLabel]]:
        style = frame.style
        layer = _paper_layer(style, BAND_LAYER)
        hx, hy, hw, hh = layout.header
        ax, ay, aw, ah = layout.area
        items: list[Path | Text | Symbol] = []
        unplaced: list[UnplacedLabel] = []
        role = style.text_roles[LABEL_ROLE]
        if hw > 0.0:
            items.append(
                Path(points=np.array([[ax, hy], [ax, hy + hh]]), closed=False, layer=layer, key="band:header")
            )
        origin = frame.transform.to_paper(np.zeros(2))
        context = None
        if bands is not None:
            context = BandContext(
                bands=bands,
                breaks=frame.breaks,
                alignment=track.alignment,
                lo=frame.lo,
                hi=frame.hi,
                s0=frame.s_from,
                x0=float(origin[0]),
                mm_per_m=1000.0 / frame.transform.scale_n,
                style=style,
                metrics=ctx.metrics,
                viewport_id=frame.viewport_id,
            )
        for name, rect in layout.rows:
            rx, ry, rw, rh = rect
            items.append(
                Path(
                    points=np.array([[hx, ry + rh], [rx + rw, ry + rh]]),
                    closed=False,
                    layer=layer,
                    key=f"band:{name}:top",
                )
            )
            if hw > 2.0 * HEADER_PAD_MM:
                fitted = fit_text(
                    frame.label(f"band.{name}.title", {}),
                    hw - 2.0 * HEADER_PAD_MM,
                    LABEL_ROLE,
                    style,
                    ctx.metrics,
                    max_height_mm=rh,
                )
                if fitted.text:
                    items.append(
                        Text(
                            text=fitted.text,
                            anchor=(hx + HEADER_PAD_MM, ry + rh / 2.0),
                            height_mm=fitted.height_mm,
                            rotation_rad=0.0,
                            justify="ml",
                            role=LABEL_ROLE,
                            face=role.face,
                            layer=layer,
                            key=f"band:{name}:title",
                        )
                    )
            if context is not None:
                found = band_items(name, rect, context)
                items.extend(found.paper_items)
                unplaced.extend(found.unplaced)
        step = options.height_step_m or auto_height_step(frame.vertical_n)
        top_model = ah * frame.transform.scale_n / 1000.0
        for k, height in enumerate(self.grid_heights(frame, step, top_model)):
            y = float(frame.paper(frame.lo, height)[1])
            items.append(
                Path(
                    points=np.array([[ax - SCALE_TICK_MM, y], [ax, y]]),
                    closed=False,
                    layer=layer,
                    key=f"height_scale:{frame.viewport_id}:{k}",
                )
            )
            text = frame.label("label.height", {"height": height})
            if (
                text_width(ctx.metrics, text, role.height_mm, role.face)
                <= hw - HEADER_PAD_MM - SCALE_TICK_MM - 1.0
            ):
                items.append(
                    Text(
                        text=text,
                        anchor=(ax - SCALE_TICK_MM - 1.0, y),
                        height_mm=role.height_mm,
                        rotation_rad=0.0,
                        justify="mr",
                        role=LABEL_ROLE,
                        face=role.face,
                        layer=layer,
                        key=f"height_scale:{frame.viewport_id}:{k}",
                    )
                )
        if hw > 2.0 * HEADER_PAD_MM:
            up = ay + HEADER_PAD_MM
            datum = frame.label("label.datum", {"datum": frame.datum})
            for key, text in (("datum", datum), ("height_system", frame.height_system)):
                if not text:
                    continue
                fitted = fit_text(text, hw / 2.0, LABEL_ROLE, style, ctx.metrics)
                items.append(
                    Text(
                        text=fitted.text,
                        anchor=(hx + HEADER_PAD_MM, up),
                        height_mm=fitted.height_mm,
                        rotation_rad=0.0,
                        justify="bl",
                        role=LABEL_ROLE,
                        face=role.face,
                        layer=layer,
                        key=f"{key}:{frame.viewport_id}",
                    )
                )
                up += 1.6 * fitted.height_mm
        return items, unplaced

    # --- annotation ------------------------------------------------------------------------------------

    def _vpis(self, bands: Bands | None, vertical: VerticalAlignment, frame: _Frame, ctx: ComposeContext):
        if bands is None:
            return Annotation()
        style = frame.style
        rect = frame.transform.frame.rect
        face = style.text_roles[LABEL_ROLE].face
        metrics = ctx.metrics.faces[face]
        height = style.text_roles[LABEL_ROLE].height_mm
        depth = height * (-metrics.descender) / metrics.cap_height
        symbols: list[Symbol] = []
        requests: list[LabelRequest] = []
        for vpi in bands.vpis:
            if vpi.derived:  # a parallel track's own shape, dense and of no use to a reader (T-309)
                continue
            if not frame.lo - STATION_TOL_M <= vpi.station <= frame.hi + STATION_TOL_M:
                continue
            curve = vpi_curve(bands.vertical, vpi.station)
            shown = frame.shown(vpi.station)
            if curve is None:
                text = frame.label("label.vpi_plain", {"station": shown, "height": vpi.height})
            else:
                tangent, ordinate = tangent_and_ordinate(curve)
                values = {
                    "station": shown,
                    "height": vpi.height,
                    "radius": curve.radius,
                    "tangent": tangent,
                    "ordinate": ordinate,
                }
                text = frame.label("label.vpi", values)
            marker = frame.paper(vpi.station, vpi.height)
            millimetres = round(vpi.station * 1000.0)
            if _inside(marker, rect):
                symbols.append(
                    Symbol(
                        name=VPI_SYMBOL,
                        at=(float(marker[0]), float(marker[1])),
                        scale=1.0,
                        rotation_rad=0.0,
                        layer=_paper_layer(style, "profile.tangent"),
                        key=f"vpi:{frame.viewport_id}:{millimetres}:marker",
                    )
                )
            on_line = float(vertical.elevation(np.array([vpi.station]))[0])
            anchor = frame.paper(vpi.station, max(on_line, vpi.height))
            candidates = tuple(Candidate((-depth, rise), math.pi / 2.0, "bl") for rise in VPI_RISES_MM)
            requests.append(
                LabelRequest(
                    key=f"vpi:{frame.viewport_id}:{millimetres}",
                    viewport_id=frame.viewport_id,
                    text=text,
                    role=LABEL_ROLE,
                    face=face,
                    anchor=(float(anchor[0]), float(anchor[1])),
                    candidates=candidates,
                    priority=VPI_PRIORITY,
                    leader=True,
                )
            )
        if VPI_SYMBOL not in style.symbols:
            symbols = []
        return Annotation(paper_items=tuple(symbols), label_requests=tuple(requests))

    def _grades(
        self, bands: Bands | None, vertical: VerticalAlignment, frame: _Frame, ctx: ComposeContext
    ) -> Annotation:
        if bands is None:
            return Annotation()
        face = frame.style.text_roles[LABEL_ROLE].face
        requests: list[LabelRequest] = []
        for row in bands.vertical:
            if row.kind != "grade" or row.grade_permille is None or row.s1 - row.s0 <= STATION_TOL_M:
                continue
            a, b = max(row.s0, frame.lo), min(row.s1, frame.hi)
            if not b > a:
                continue
            heights = np.asarray(vertical.elevation(np.array([a, b])), dtype=np.float64)
            path = np.vstack([frame.paper(a, float(heights[0])), frame.paper(b, float(heights[1]))])
            length = float(np.hypot(*(path[1] - path[0])))
            candidates = line_candidates(path, length / 2.0, "left", LABEL_GAP_MM, GRADE_STEP_MM)
            if not candidates:
                continue
            anchor = (path[0] + path[1]) / 2.0
            text = frame.label("label.grade", {"grade": row.grade_permille, "length": row.s1 - row.s0})
            height = frame.style.text_roles[LABEL_ROLE].height_mm
            if row.derived and length < text_width(ctx.metrics, text, height, face):
                continue
            requests.append(
                LabelRequest(
                    key=f"grade:{frame.viewport_id}:{round(row.s0 * 1000.0)}",
                    viewport_id=frame.viewport_id,
                    text=text,
                    role=LABEL_ROLE,
                    face=face,
                    anchor=(float(anchor[0]), float(anchor[1])),
                    candidates=candidates,
                    priority=GRADE_PRIORITY,
                )
            )
        return Annotation(label_requests=tuple(requests))

    def _structures(self, view: DrawingView, track: PlanTrack, frame: _Frame) -> Annotation:
        vertical = track.alignment.vertical
        face = frame.style.text_roles[LABEL_ROLE].face
        requests: list[LabelRequest] = []
        for structure in self._structures_in(view, track, frame):
            a, b = max(structure.s0, frame.lo), min(structure.s1, frame.hi)
            middle = (a + b) / 2.0
            line = np.asarray(structure.line, dtype=np.float64)
            top = max(
                float(vertical.elevation(np.array([middle]))[0]),
                float(np.interp(middle, line[:, 0], line[:, 1])),
            )
            anchor = frame.paper(middle, top)
            values = {
                "kind": frame.label(f"structure.{structure.kind}", {}),
                "name": structure.name,
                "from": frame.shown(structure.s0),
                "to": frame.shown(structure.s1),
            }
            point = (float(anchor[0]), float(anchor[1]))
            requests.append(
                LabelRequest(
                    key=f"structure:{frame.viewport_id}:{structure.id}",
                    viewport_id=frame.viewport_id,
                    text=frame.label("label.structure", values),
                    role=LABEL_ROLE,
                    face=face,
                    anchor=point,
                    candidates=point_candidates(point, LABEL_GAP_MM),
                    priority=STRUCTURE_PRIORITY,
                    leader=True,
                )
            )
        return Annotation(label_requests=tuple(requests))

    def _chainage(self, frame: _Frame, layout: ProfileLayout, labelled: bool) -> Annotation:
        """Ticks up from the area's bottom edge at the plan's chainage rule (T-216 B), with their labels only
        when no `stations` band carries the chainage."""
        spec = frame.style.chainage
        ax, ay, aw, _ah = layout.area
        at_break = [
            item
            for item in sorted(frame.breaks, key=lambda b: b.station)
            if frame.lo <= item.station <= frame.hi
        ]

        def is_break(station: float) -> bool:
            return any(abs(station - item.station) <= 1e-6 for item in at_break)

        majors = [float(s) for s in chainage_stations(frame.lo, frame.hi, spec.major_m, frame.breaks)]
        majors = [s for s in majors if not is_break(s)]
        minors = [
            float(s)
            for s in chainage_stations(frame.lo, frame.hi, spec.minor_m, frame.breaks)
            if not is_break(float(s)) and not any(abs(float(s) - m) <= 1e-6 for m in majors)
        ]
        entries = [(s, "minor", None) for s in minors] + [(s, "major", None) for s in majors]
        entries += [(item.station, "break", item) for item in at_break]
        face = frame.style.text_roles[LABEL_ROLE].face
        items: list[Path] = []
        protected: list[np.ndarray] = []
        requests: list[LabelRequest] = []
        for station, kind, crossing in sorted(entries, key=lambda entry: entry[0]):
            length = spec.minor_tick_mm if kind == "minor" else spec.major_tick_mm
            x = float(frame.paper(station, frame.datum)[0])
            if not ax - 1e-9 <= x <= ax + aw + 1e-9:
                continue
            tick = np.array([[x, ay], [x, ay + length]])
            key = f"chainage:{frame.viewport_id}:{round(station * 1000.0)}"
            items.append(Path(points=tick, closed=False, layer=ANNOTATION, key=key))
            protected.append(tick)
            if kind == "minor" or not labelled:
                continue
            if crossing is None:
                text = frame.label("label.chainage", {"station": frame.shown(station)})
            else:
                text = frame.label("label.chainage_break", {"back": crossing.back, "ahead": crossing.ahead})
            requests.append(
                LabelRequest(
                    key=key,
                    viewport_id=frame.viewport_id,
                    text=text,
                    role=LABEL_ROLE,
                    face=face,
                    anchor=(x, ay + length),
                    candidates=(
                        Candidate((0.0, LABEL_GAP_MM), math.pi / 2.0, "ml"),
                        Candidate((0.0, LABEL_GAP_MM), 0.0, "bc"),
                    ),
                    priority=CHAINAGE_PRIORITY,
                )
            )
        return Annotation(
            paper_items=tuple(items), label_requests=tuple(requests), protected=tuple(protected)
        )

    def _continuation(self, ctx: ComposeContext, target: AlignmentRange, frame: _Frame) -> Annotation:
        before, after = profile_neighbours(
            ctx.layout, ctx.sheet.id, target.alignment_id, target.s_from, target.s_to
        )
        ax, ay, aw, ah = frame.transform.frame.rect
        role = frame.style.text_roles[LABEL_ROLE]
        texts: list[Text] = []
        right = min(ax + aw, float(frame.paper(frame.hi, frame.datum)[0]))
        left = max(ax, float(frame.paper(frame.lo, frame.datum)[0]))
        for other, key, x, justify in (
            (before, "label.continued_from", left + NOTE_INSET_MM, "tl"),
            (after, "label.continued_to", right - NOTE_INSET_MM, "tr"),
        ):
            if other is None:
                continue
            texts.append(
                Text(
                    text=frame.label(key, {"sheet": str(other.number)}),
                    anchor=(x, ay + ah - NOTE_INSET_MM),
                    height_mm=role.height_mm,
                    rotation_rad=0.0,
                    justify=justify,
                    role=LABEL_ROLE,
                    face=role.face,
                    layer=ANNOTATION,
                    key=f"{key.removeprefix('label.')}:{frame.viewport_id}",
                )
            )
        return Annotation(paper_items=tuple(texts))

    def _dimensions(
        self, view: DrawingView, viewport: Viewport, frame: _Frame, ctx: ComposeContext
    ) -> Annotation:
        if not viewport.dimensions:
            return Annotation()

        def resolve(anchor: Anchor) -> np.ndarray | None:
            if not isinstance(anchor, TrackPoint):
                return None
            other = view.profile_track(anchor.track_id)
            if other is None:
                return None
            return profile_point(
                other.alignment, anchor.s, anchor.h, frame.s_from, frame.datum, frame.exaggeration
            )

        engine = DimensionEngine(
            frame.transform, frame.style, ctx.metrics, viewport.id, resolve, exaggeration=frame.exaggeration
        )
        return engine.annotate(viewport.dimensions)


def vpi_curve(rows: Sequence[VerticalRow], station: float) -> VerticalRow | None:
    """The bands' curve row of the VPI at `station` (a parabola or circle centred on it, with a radius)."""
    for row in rows:
        if row.kind in ("parabola", "circle") and row.radius is not None and row.radius > 0.0:
            if abs((row.s0 + row.s1) / 2.0 - station) <= 1e-6:
                return row
    return None


def tangent_and_ordinate(row: VerticalRow) -> tuple[float, float]:
    """A vertical curve's tangent length T = (s1 − s0) / 2 and its ordinate f = T² / (2R) (contract 5)."""
    assert row.radius is not None
    tangent = (row.s1 - row.s0) / 2.0
    return tangent, tangent * tangent / (2.0 * row.radius)


def _inside(point: np.ndarray, rect: Rect) -> bool:
    x, y, width, height = rect
    return bool(x - 1e-9 <= point[0] <= x + width + 1e-9 and y - 1e-9 <= point[1] <= y + height + 1e-9)


register_view(KIND, ProfileComposer())
register_styled_frame(KIND, profile_frame)

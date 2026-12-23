"""The plan view (ADR 0023 §4; T-216 A, contracts A1 to A4): registered for the kind `plan`.

**Frame.** The model frame is the project CRS (E, N) in metres. `north_up` is θ = 0, `Angle(d)` is θ = d, and
`along_alignment` is θ = −atan2(ΔN, ΔE) of the chord from P(s_from) to P(s_to), so the range runs left to
right. The model origin is the centre, in the rotated frame, of the centreline's bounding box. A range that
does not fit its frame gives `drawing.viewport_overflow {fits_to}`, the largest s_to that fits, found by
bisection to 0.1 m; the content is still drawn.

**Content** (style layer names, each item with its entity's status, stage and id): track axes and rails,
corridor lines by point code, junction rails and bearers, objects, structures, terrain contours, a base map
and context outlines. Model items are culled by the composer, not clipped.

**Annotation** (T-216 B, `coypu_drafting.annotate`): the target track's chainage, curve data and match
lines, the objects' labels and the viewport's dimensions. The north arrow and the scale bar come from a
sheet annotator.

**Options** (`viewport.options`): `contour_interval_m` (0 or absent: no contours), `base_map` (bool),
`context`
(a subset of `buildings`, `vegetation`, `water`) and `corridor_codes` (default: the style's
`plan.corridor_codes`).

**Sources beneath the design** (T-259): `base_map_sources` (imagery source ids) draws each source over the
box at print resolution, an overlay (the cadastral map) on `basemap.cadastre` and other imagery on `basemap`;
a source that cannot be drawn is left out with `drawing.basemap_unavailable`. `basemap_records` (base-map
source ids) draws each source's records: the parcels' boundaries on `basemap.parcels`, their numbers on
`basemap.parcel_numbers`, and a drawing's on a layer for each of its layers (`underlay`, T-283). The
attribution of every source shown is printed along the viewport's lower edge in the `attribution` text role,
each once.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, Final

import numpy as np

from coypu_design.analysis.contours import Box, contours, node_count
from coypu_design.corridor import plan_centreline
from coypu_drafting.annotate.chainage import chainage_annotation
from coypu_drafting.annotate.common import Annotation, joined
from coypu_drafting.annotate.curves import curve_annotation
from coypu_drafting.annotate.dimensions import DimensionEngine, plan_resolver
from coypu_drafting.annotate.match_lines import match_line_annotation
from coypu_drafting.annotate.objects import object_annotation
from coypu_drafting.annotate.sheet_marks import sheet_marks
from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.model import (
    AlignmentRange,
    Angle,
    DrawingIssue,
    Image,
    NoTarget,
    Path,
    Pen,
    Stations,
    Symbol,
    Text,
    TrackPoint,
    Viewport,
    ViewportFrame,
    WorldBox,
)
from coypu_drafting.transform import ViewTransform
from coypu_drafting.underlay import Underlay, underlay_of
from coypu_drafting.view import (
    ComposeContext,
    DrawingView,
    PlanStructure,
    PlanTerrain,
    ViewContent,
    register_frame,
    register_sheet_annotator,
    register_view,
)
from coypu_drafting.views import plan_layers as layers
from coypu_drafting.views.cables import beside, cable_annotation, cable_items
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import to_xyz

CONTOUR_NODE_LIMIT: Final = 1_000_000
"""Above this many grid nodes the contour step grows and `drawing.contours_coarsened` is given."""
CONTOUR_MIN_PAPER_MM: Final = 0.5
"""The finest contour grid, in paper millimetres (the step is never finer than this at the scale)."""
BASEMAP_PX_PER_MM: Final = 8.0
ATTRIBUTION_ROLE: Final = "attribution"
ATTRIBUTION_INSET_MM: Final = 1.0
RECORD_TEXT_ROLE: Final = "label"
BASEMAP_MAX_PX: Final = 4096
CONTEXT_KINDS: Final = ("buildings", "vegetation", "water")
FIT_TOLERANCE_M: Final = 0.1
FIT_SLACK_MM: Final = 1e-9
CHORD_M: Final = 0.002


def _alignment_of(view: DrawingView, alignment_id: str) -> Alignment | None:
    for track in view.plan_tracks():
        if track.id == alignment_id:
            return track.alignment
    return None


def _plan_point(alignment: Alignment, station: float) -> np.ndarray:
    return np.asarray(alignment.horizontal.point(np.array([station], dtype=np.float64)), dtype=np.float64)[0]


def _rotation(viewport: Viewport, alignment: Alignment | None, s_from: float, s_to: float) -> float:
    orientation = viewport.orientation
    if isinstance(orientation, Angle):
        return math.radians(orientation.degrees)
    if orientation == "along_alignment" and alignment is not None:
        start, end = _plan_point(alignment, s_from), _plan_point(alignment, s_to)
        return -math.atan2(end[1] - start[1], end[0] - start[0])
    return 0.0


def _range_extent(
    alignment: Alignment, s_from: float, s_to: float, theta: float
) -> tuple[np.ndarray, np.ndarray]:
    """The model origin of a range's frame and the extent (E, N) of its centreline in the rotated frame."""
    centreline = np.asarray(
        plan_centreline(alignment, s_from, s_to, max_chord_error_m=CHORD_M), dtype=np.float64
    )
    cos, sin = math.cos(theta), math.sin(theta)
    rotation = np.array([[cos, -sin], [sin, cos]], dtype=np.float64)
    rotated = centreline @ rotation.T
    low, high = rotated.min(axis=0), rotated.max(axis=0)
    origin = ((low + high) / 2.0) @ rotation
    return origin, high - low


def _fits(viewport: Viewport, alignment: Alignment, s_from: float, s_to: float) -> bool:
    theta = _rotation(viewport, alignment, s_from, s_to)
    _origin, extent = _range_extent(alignment, s_from, s_to, theta)
    scale = viewport.scale_n
    _x, _y, width, height = viewport.rect
    return (
        extent[0] * 1000.0 / scale <= width + FIT_SLACK_MM
        and extent[1] * 1000.0 / scale <= height + FIT_SLACK_MM
    )


def plan_frame(view: DrawingView, viewport: Viewport) -> tuple[ViewportFrame, tuple[DrawingIssue, ...]]:
    """The frame of a plan viewport (contract A2), with `drawing.viewport_overflow` when its range does not
    fit."""
    target = viewport.target
    issues: list[DrawingIssue] = []
    origin: np.ndarray = np.zeros(2)
    theta = _rotation(viewport, None, 0.0, 0.0)
    if isinstance(target, AlignmentRange):
        alignment = _alignment_of(view, target.alignment_id)
        if alignment is not None and target.s_to > target.s_from:
            s_to = target.s_to
            if not _fits(viewport, alignment, target.s_from, s_to):
                lo, hi = target.s_from, s_to
                while hi - lo > FIT_TOLERANCE_M:
                    middle = (lo + hi) / 2.0
                    if _fits(viewport, alignment, target.s_from, middle):
                        lo = middle
                    else:
                        hi = middle
                issues.append(
                    DrawingIssue("drawing.viewport_overflow", {"fits_to": round(lo, 1)}, viewport.id)
                )
            theta = _rotation(viewport, alignment, target.s_from, s_to)
            origin, _extent = _range_extent(alignment, target.s_from, s_to, theta)
        elif alignment is not None:
            theta = _rotation(viewport, alignment, target.s_from, target.s_from)
    elif isinstance(target, WorldBox):
        origin = np.array([(target.e0 + target.e1) / 2.0, (target.n0 + target.n1) / 2.0])
    elif isinstance(target, (Stations, NoTarget)):
        origin = np.zeros(2)
    frame = ViewportFrame(
        viewport_id=viewport.id,
        kind=viewport.kind,
        rect=viewport.rect,
        scale_n=viewport.scale_n,
        vertical_n=viewport.vertical_n,
        model_origin=(float(origin[0]), float(origin[1])),
        rotation_rad=float(theta),
        space="crs",
    )
    return frame, tuple(issues)


def _text_list(value: Any) -> tuple[str, ...]:
    """A list option: a sheet row's options hold scalars, so a list is written as comma-separated text (a list
    value is taken as it is)."""
    if isinstance(value, str):
        return tuple(part.strip() for part in value.split(",") if part.strip())
    if isinstance(value, (list, tuple)):
        return tuple(str(part) for part in value)
    return ()


def _option(viewport: Viewport, name: str, default: Any) -> Any:
    options: Mapping[str, Any] = viewport.options
    return options.get(name, default)


def _model_box(transform_points: np.ndarray) -> Box:
    return (
        float(transform_points[:, 0].min()),
        float(transform_points[:, 1].min()),
        float(transform_points[:, 0].max()),
        float(transform_points[:, 1].max()),
    )


class PlanComposer:
    """The composer of a plan viewport (contract A1 and A4): its content by layer, in model metres."""

    def compose(self, view: DrawingView, viewport: Viewport, ctx: ComposeContext) -> ViewContent:
        style = ctx.style
        frame = ctx.transform.frame
        issues: list[DrawingIssue] = []
        model: list[Path | Image] = []
        paper: list[Symbol | Text] = []
        target = viewport.target
        codes = _text_list(_option(viewport, "corridor_codes", style.plan_corridor_codes))

        for track in view.plan_tracks():
            cells = None
            if isinstance(target, AlignmentRange) and track.id == target.alignment_id:
                cells = layers.cells_between(target.s_from, target.s_to)
            model.extend(layers.track_items(track, cells))
        for corridor in view.plan_corridors():
            model.extend(layers.corridor_items(corridor, codes))
        for junction in view.plan_junctions():
            model.extend(layers.junction_items(junction))
        self._objects(view, ctx, viewport, frame, model, paper, issues)
        for structure in view.plan_structures():
            pen = _tunnel_pen(style) if structure.kind == "tunnel" else None
            model.extend(layers.structure_items(structure, pen))
            model.extend(structure_outline(structure, pen))
        for cable in beside(view.plan_cables(), viewport.scale_n):  # T-282
            model.extend(cable_items(cable))

        box = self._box(frame)
        interval = float(_option(viewport, "contour_interval_m", 0.0))
        if interval > 0.0:
            terrain = view.plan_terrain()
            if terrain is not None:
                model.extend(self._contours(terrain, box, interval, frame, issues, viewport))
        if bool(_option(viewport, "base_map", False)):
            basemap = self._basemap(view, frame, box, issues, viewport)
            if basemap is not None:
                model.append(basemap)
        attributions: list[str] = []
        for source_id in _text_list(_option(viewport, "base_map_sources", ())):
            image = self._source_image(view, source_id, frame, box, issues, viewport)
            if image is not None:
                model.append(image[0])
                attributions.append(image[1])
        underlay = underlay_of(viewport.options)
        if underlay.unreadable:
            issues.append(
                DrawingIssue("drawing.basemap_options", {"option": underlay.unreadable}, viewport.id)
            )
        for source_id in _text_list(_option(viewport, "basemap_records", ())):
            attribution = self._records(view, source_id, ctx, box, model, paper, underlay)
            if attribution is not None:
                attributions.append(attribution)
        paper.extend(_attribution(attributions, frame, style))
        for kind in _text_list(_option(viewport, "context", ())):
            if kind not in CONTEXT_KINDS:
                issues.append(DrawingIssue("drawing.context_unknown", {"kind": str(kind)}, viewport.id))
                continue
            for index, (name, points) in enumerate(view.plan_context((kind,), box)):
                model.append(
                    Path(points=points, closed=True, layer=f"context.{name}", key=f"context.{name}:{index}")
                )

        kept, missing = _known_layers(model, style)
        issues.extend(DrawingIssue("drawing.layer_missing", {"layer": name}, viewport.id) for name in missing)
        annotation = self._annotation(view, viewport, ctx)
        issues.extend(annotation.issues)
        return ViewContent(
            model_items=tuple(kept),
            paper_items=(*paper, *annotation.paper_items),
            label_requests=annotation.label_requests,
            protected=annotation.protected,
            obstacles=annotation.obstacles,
            issues=tuple(issues),
        )

    def _annotation(self, view: DrawingView, viewport: Viewport, ctx: ComposeContext) -> Annotation:
        """The annotation of the viewport (T-216 B): the chainage, curve data and match lines of its target
        track, its objects' labels and its dimensions."""
        transform = ctx.transform
        style = ctx.style
        tracks = {track.id: track for track in view.plan_tracks()}
        alignments = {track_id: tracks[track_id].alignment for track_id in sorted(tracks)}
        parts: list[Annotation] = []
        target = viewport.target
        if (
            isinstance(target, AlignmentRange)
            and target.alignment_id in tracks
            and target.s_to > target.s_from
        ):
            track = tracks[target.alignment_id]
            breaks = view.chainage_breaks(track.id)
            span = (target.s_from, target.s_to)
            parts.append(
                chainage_annotation(
                    track.alignment, breaks, *span, transform, style, viewport.id, track.gauge_mm
                )
            )
            parts.append(
                curve_annotation(
                    track.alignment,
                    track.evaluation,
                    breaks,
                    *span,
                    transform,
                    style,
                    viewport.id,
                    track.gauge_mm,
                    ctx.metrics,
                )
            )
            parts.append(
                match_line_annotation(
                    track.alignment,
                    breaks,
                    track.id,
                    *span,
                    ctx.layout,
                    ctx.sheet.id,
                    transform,
                    style,
                    viewport.id,
                    ctx.metrics,
                    layers.band_half_width(layers.corridor_extents(view, track.id), *span),
                )
            )
        parts.append(object_annotation(tuple(view.plan_objects()), transform, style, viewport.id))
        parts.append(
            cable_annotation(beside(view.plan_cables(), viewport.scale_n), transform, style, viewport.id)
        )
        if viewport.dimensions:
            named = sorted(
                {
                    anchor.track_id
                    for dimension in viewport.dimensions
                    for anchor in dimension.points
                    if isinstance(anchor, TrackPoint) and anchor.track_id in alignments
                }
            )
            engine = DimensionEngine(
                transform,
                style,
                ctx.metrics,
                viewport.id,
                plan_resolver(alignments),
                tracks=alignments,
                breaks={track_id: view.chainage_breaks(track_id) for track_id in named},
            )
            parts.append(engine.annotate(viewport.dimensions))
        return joined(parts)

    def _objects(
        self,
        view: DrawingView,
        ctx: ComposeContext,
        viewport: Viewport,
        frame: ViewportFrame,
        model: list[Path | Image],
        paper: list[Symbol | Text],
        issues: list[DrawingIssue],
    ) -> None:
        style = ctx.style
        transform = ctx.transform
        x, y, width, height = frame.rect

        def paper_point(position: tuple[float, float]) -> np.ndarray:
            return transform.to_paper(np.array(position, dtype=np.float64))

        for obj in view.plan_objects():
            items, symbols, missing = layers.object_items(
                obj, frame.rotation_rad, paper_point, lambda name: name in style.symbols
            )
            for name in missing:
                issues.append(DrawingIssue("drawing.plan_symbol_unknown", {"symbol": name}, viewport.id))
            model.extend(items)
            for symbol in symbols:
                ex, ey = symbol.at
                if x <= ex <= x + width and y <= ey <= y + height:
                    paper.append(symbol)

    def _box(self, frame: ViewportFrame) -> Box:
        x, y, width, height = frame.rect
        corners = np.array(
            [[x, y], [x + width, y], [x + width, y + height], [x, y + height]], dtype=np.float64
        )
        return _model_box(
            ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin).to_model(corners)
        )

    def _contours(
        self,
        terrain: PlanTerrain,
        box: Box,
        interval: float,
        frame: ViewportFrame,
        issues: list[DrawingIssue],
        viewport: Viewport,
    ) -> list[Path]:
        step = max(float(terrain.cell_m), CONTOUR_MIN_PAPER_MM * frame.scale_n / 1000.0)
        coarsened = False
        while node_count(box, step) > CONTOUR_NODE_LIMIT:
            step *= 2.0
            coarsened = True
        if coarsened:
            issues.append(DrawingIssue("drawing.contours_coarsened", {"step_m": round(step, 6)}, viewport.id))
        lines = contours(terrain.heights, box, interval, step)
        return layers.contour_paths(lines, interval)

    def _basemap(
        self,
        view: DrawingView,
        frame: ViewportFrame,
        box: Box,
        issues: list[DrawingIssue],
        viewport: Viewport,
    ) -> Image | None:
        _x, _y, width, height = frame.rect
        wanted_w = math.ceil(width * BASEMAP_PX_PER_MM)
        wanted_h = math.ceil(height * BASEMAP_PX_PER_MM)
        if max(wanted_w, wanted_h) > BASEMAP_MAX_PX:
            issues.append(DrawingIssue("drawing.basemap_capped", {"px": BASEMAP_MAX_PX}, viewport.id))
        px_w = min(wanted_w, BASEMAP_MAX_PX)
        px_h = min(wanted_h, BASEMAP_MAX_PX)
        png = view.plan_basemap(box, px_w, px_h)
        if png is None:
            issues.append(DrawingIssue("drawing.basemap_unavailable", {}, viewport.id))
            return None
        return Image(png=png, frame=box, layer="basemap")

    def _source_image(
        self,
        view: DrawingView,
        source_id: str,
        frame: ViewportFrame,
        box: Box,
        issues: list[DrawingIssue],
        viewport: Viewport,
    ) -> tuple[Image, str] | None:
        """One `base_map_sources` entry (T-259) as an image of the box and its attribution."""
        _x, _y, width, height = frame.rect
        px_w = min(math.ceil(width * BASEMAP_PX_PER_MM), BASEMAP_MAX_PX)
        px_h = min(math.ceil(height * BASEMAP_PX_PER_MM), BASEMAP_MAX_PX)
        drawn = view.plan_imagery(source_id, box, px_w, px_h)
        if drawn is None or drawn.png is None:
            issues.append(DrawingIssue("drawing.basemap_unavailable", {}, viewport.id))
            return None
        return Image(png=drawn.png, frame=box, layer=drawn.layer), drawn.attribution

    def _records(
        self,
        view: DrawingView,
        source_id: str,
        ctx: ComposeContext,
        box: Box,
        model: list[Path | Image],
        paper: list[Symbol | Text],
        underlay: Underlay,
    ) -> str | None:
        """One `basemap_records` entry (T-259): its lines as model paths, its texts as paper texts inside the
        frame, and its attribution. `underlay` says which layers of a drawing, in which colours and at which
        weight (T-283)."""
        chosen = underlay.layers.get(source_id)
        if chosen is None:
            records = view.plan_records(source_id, box)
        else:
            records = view.plan_records(source_id, box, chosen)
        if records is None:
            return None
        pens: dict[tuple[str, str], Pen | None] = {}
        for index, (layer, points) in enumerate(records.lines):
            colour = records.colours[index] if index < len(records.colours) else ""
            if (layer, colour) not in pens:
                pens[layer, colour] = underlay.pen(ctx.style, layer, colour)
            key = f"basemap:{source_id}:{index}"
            model.append(Path(points=points, closed=False, layer=layer, pen=pens[layer, colour], key=key))
        transform = ctx.transform
        frame = transform.frame
        x, y, width, height = frame.rect
        role = ctx.style.text_roles[RECORD_TEXT_ROLE]
        for index, text in enumerate(records.texts):
            at = transform.to_paper(np.array(text.anchor, dtype=np.float64))
            if not (x <= at[0] <= x + width and y <= at[1] <= y + height):
                continue
            paper.append(
                Text(
                    text=text.text,
                    anchor=(float(at[0]), float(at[1])),
                    height_mm=role.height_mm,
                    rotation_rad=math.radians(text.rotation_deg) + frame.rotation_rad,
                    justify="mc",
                    role=RECORD_TEXT_ROLE,
                    face=role.face,
                    layer=text.layer,
                    key=f"basemap:{source_id}:text:{index}",
                )
            )
        return records.attribution


def _attribution(attributions: list[str], frame: ViewportFrame, style: DrawingStyle) -> list[Text]:
    """The attribution of the sources shown, each once, along the viewport's lower edge (T-259)."""
    shown = [text for text in dict.fromkeys(attributions) if text]
    role = style.text_roles.get(ATTRIBUTION_ROLE)
    if not shown or role is None:
        return []
    x, y, width, _height = frame.rect
    return [
        Text(
            text="; ".join(shown),
            anchor=(x + width - ATTRIBUTION_INSET_MM, y + ATTRIBUTION_INSET_MM),
            height_mm=role.height_mm,
            rotation_rad=0.0,
            justify="br",
            role=ATTRIBUTION_ROLE,
            face=role.face,
            layer="annotation",
            key="basemap:attribution",
        )
    ]


OUTLINED_KINDS: Final = ("deck", "tunnel", "box")
"""The kinds whose two lines bound their footprint: a deck's edges, a tunnel's sides, a box's outer faces."""


def structure_outline(structure: PlanStructure, pen: Pen | None = None) -> list[Path]:
    """A structure's footprint in plan as one closed path on its layer (T-263, contract 2), which the
    style's `hatch_by` hatches by the layer's material (T-258): its own `outline`, else the ring between the
    two lines of a deck, a tunnel or a cut-and-cover box. A structure with neither (a pier's parts, a portal's
    walls and an underpass's box are closed hulls already) gives none."""
    if structure.outline is not None:
        ring = np.asarray(structure.outline, dtype=np.float64)
    elif structure.kind in OUTLINED_KINDS and len(structure.lines) >= 2:
        right, left = (np.asarray(line, dtype=np.float64) for line in structure.lines[:2])
        ring = np.vstack([right, left[::-1]])
    else:
        return []
    if len(ring) < 3:
        return []
    points = np.asarray(to_xyz(structure.track, ring[:, 0], ring[:, 1]), dtype=np.float64)[:, :2]
    layer = f"structure.{structure.kind}"
    return [
        Path(
            points=points,
            closed=True,
            layer=layer,
            pen=pen,
            status=structure.status,
            stage=structure.stage,
            key=f"{layer}:{structure.lineage}:{structure.id}.area",
        )
    ]


def _tunnel_pen(style: DrawingStyle) -> Pen | None:
    """A tunnel's edges in the style's hidden line type (`dashed`) at its layer's width and colour."""
    layer = style.layer("structure.tunnel")
    dashed = style.linetype_for("dashed", layer.pen.width_mm)
    if dashed is None:
        return None
    return Pen(
        name="structure.tunnel.hidden", width_mm=layer.pen.width_mm, colour=layer.pen.colour, linetype=dashed
    )


def _known_layers(items: list[Path | Image], style: DrawingStyle) -> tuple[list[Path | Image], list[str]]:
    names = {layer.name for layer in style.layers}
    kept: list[Path | Image] = []
    missing: list[str] = []
    for item in items:
        if item.layer in names:
            kept.append(item)
        elif item.layer not in missing:
            missing.append(item.layer)
    return kept, missing


register_view("plan", PlanComposer())
register_frame("plan", plan_frame)
register_sheet_annotator(sheet_marks)

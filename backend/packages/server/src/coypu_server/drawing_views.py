"""The drawings' reads and jobs (T-215 B, contracts 15 and 16): `sheet_set.list`, `sheet.get`,
`drawing.templates`, `drawing.font`, `drawing.compose` and `drawing.pick` (T-216 B, contract B15). A read
changes nothing: no history entry and no revision.

`drawing.compose` runs as a job (ADR 0013 §8): the composition runs on a worker thread under the request's job
token, and the answer is sent in paper millimetres as float32. Dashed pens are cut into their dashes, hatches
become `hatch_lines` and symbols become paths and texts, so the client draws only lines, polygons, texts and
images (contract 16). A composition over 2 million points is refused with `drawing.too_large`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

import msgspec
import numpy as np

from coypu_document import sheet_rows
from coypu_document.definitions import DefinitionRecord
from coypu_document.sheet_rows import SheetRecord
from coypu_drafting.annotate.pick import pick
from coypu_drafting.compose import compose_sheet
from coypu_drafting.definitions import BUILTIN_STYLES, BUILTIN_TEMPLATES, DrawingStyle, SheetTemplate
from coypu_drafting.hatch import hatch_lines
from coypu_drafting.legend import merged
from coypu_drafting.model import ComposedSheet, Image, LegendEntries, Path, Symbol, Text, TrackPoint
from coypu_drafting.rings import keyhole
from coypu_drafting.sets import BUILTIN_SETS
from coypu_drafting.text import FontMetrics, em_mm, text_origin
from coypu_drafting.transform import ViewTransform
from coypu_io_drawings.fonts import FONT_FAMILY, font_bytes, load_font_metrics
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import keyed
from coypu_protocol import messages_drawings as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import handlers
from coypu_server.drawing_cache import Composition, DrawingCache
from coypu_server.drawing_context import (
    STYLE_DEFINITION,
    TEMPLATE_DEFINITION,
    Prepared,
    SheetDefinitions,
    builtin_record,
    builtin_set_record,
    composition_key,
    composition_key_of,
    content_key,
    issue_message,
    parsed_of,
    plan_on_sheet,
    prepare,
    sections_on_sheet,
    set_layout,
    set_members,
    set_scoped,
    sheet_content,
    sheet_of_row,
    sheet_sets_of,
    sheets_of_set,
)
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import ProjectState, Session, current_job

HandlerResult = tuple[dict[str, Any], dict[str, np.ndarray]]
MAX_POINTS: int = 2_000_000
"""A composition over this many points is refused with `drawing.too_large` (contract 16)."""
CIRCLE_SEGMENTS: int = 48
"""The segments a symbol's circle is drawn with."""
CHECK_EVERY: int = 1000
"""Items between two checks of the cancel token."""
FACES: tuple[str, ...] = ("regular", "bold")


def _convert(params: dict[str, Any] | None, kind: type) -> Any:
    return handlers._convert(params, kind)


def _require_project(session: Session) -> ProjectState:
    return handlers._require_project(session)


def _refuse(code: ErrorCode, key: str, **args: Any) -> ProtocolError:
    return refusal(code, keyed(MESSAGES, key, **args))


def _token() -> CancelToken:
    job = current_job()
    return job.token if job is not None else CancelToken()


# --- the wire ------------------------------------------------------------------------------------


class _Wire:
    """The paper items of one composition as the wire carries them, with the point budget checked as they are
    added."""

    def __init__(self, cancel: CancelToken | None) -> None:
        self.cancel = cancel
        self.paths: list[wire.PathDTO] = []
        self.chunks: list[np.ndarray] = []
        self.points = 0
        self.steps = 0

    def tick(self) -> None:
        self.steps += 1
        if self.cancel is not None and self.steps % CHECK_EVERY == 0:
            self.cancel.check()

    def path(
        self,
        points: np.ndarray,
        *,
        layer: str,
        colour: str,
        width_mm: float,
        viewport: str | None,
        closed: bool,
        filled: bool,
        key: str | None,
    ) -> None:
        if len(points) < 2:
            return
        self.points += len(points)
        if self.points > MAX_POINTS:
            raise _refuse(ErrorCode.BAD_PARAMS, "drawing.too_large", points=self.points, limit=MAX_POINTS)
        self.chunks.append(np.asarray(points, dtype=np.float32))
        self.paths.append(
            wire.PathDTO(
                layer=layer,
                colour=colour,
                width_mm=width_mm,
                viewport=viewport,
                closed=closed,
                filled=filled,
                count=len(points),
                key=key,
            )
        )

    def blob(self) -> np.ndarray:
        if not self.chunks:
            return np.zeros((0, 2), dtype=np.float32)
        return np.concatenate(self.chunks)


def dash_runs(points: np.ndarray, closed: bool, dashes: Sequence[float]) -> list[np.ndarray]:
    """The on-runs of a polyline cut by a dash pattern: positive lengths are dashes, negative are gaps. A
    closed polyline takes its closing segment too. A pattern with no dash, or no length, gives no runs."""
    lengths = [abs(float(value)) for value in dashes]
    period = sum(lengths)
    on_flags = [float(value) > 0.0 for value in dashes]
    if not lengths or period <= 0.0:
        return []
    line = np.vstack([points, points[:1]]) if closed else points
    runs: list[np.ndarray] = []
    index, remaining = 0, lengths[0]
    current: list[np.ndarray] = [line[0]] if on_flags[0] else []
    for start, end in zip(line[:-1], line[1:], strict=True):
        segment = end - start
        length = float(np.hypot(*segment))
        position = 0.0
        while length - position > 0.0:
            step = min(remaining, length - position)
            position += step
            remaining -= step
            point = start + segment * (position / length)
            if on_flags[index]:
                current.append(point)
            if remaining <= 0.0:
                if on_flags[index] and len(current) >= 2:
                    runs.append(np.asarray(current, dtype=np.float64))
                current = []
                index = (index + 1) % len(lengths)
                remaining = lengths[index]
                if on_flags[index]:
                    current = [point]
                if len(runs) > MAX_POINTS // 2:
                    raise _refuse(
                        ErrorCode.BAD_PARAMS, "drawing.too_large", points=len(runs), limit=MAX_POINTS
                    )
    if on_flags[index] and len(current) >= 2:
        runs.append(np.asarray(current, dtype=np.float64))
    return runs


def _circle(centre: tuple[float, float], radius: float) -> np.ndarray:
    angles = np.linspace(0.0, 2.0 * math.pi, CIRCLE_SEGMENTS, endpoint=False)
    return np.column_stack([centre[0] + radius * np.cos(angles), centre[1] + radius * np.sin(angles)])


def _stroke(
    out: _Wire,
    points: np.ndarray,
    *,
    composed: ComposedSheet,
    path: Path,
    layer_pen: Any,
    viewport: str | None,
) -> None:
    pen = path.pen if path.pen is not None else layer_pen
    closed = path.closed
    lines = [points]
    if pen.linetype is not None:
        lines = dash_runs(points, closed, pen.linetype.dashes)
        closed = False
    for line in lines:
        out.tick()
        out.path(
            line,
            layer=path.layer,
            colour=pen.colour,
            width_mm=pen.width_mm,
            viewport=viewport,
            closed=closed,
            filled=False,
            key=path.key,
        )


def _path(
    out: _Wire, path: Path, composed: ComposedSheet, transform: ViewTransform | None, viewport: str | None
) -> None:
    layers = {layer.name: layer for layer in composed.layers}
    layer_pen = layers[path.layer].pen
    points, *holes = path.rings if transform is None else [transform.to_paper(ring) for ring in path.rings]
    fill = path.fill
    if fill is not None and fill.kind == "solid" and path.closed:
        out.path(
            keyhole(points, holes),
            layer=path.layer,
            colour=fill.colour,
            width_mm=0.0,
            viewport=viewport,
            closed=True,
            filled=True,
            key=path.key,
        )
    if fill is not None and fill.kind == "hatch" and path.closed and fill.hatch is not None:
        segments = hatch_lines([points, *holes], fill.hatch, 1.0)
        for segment in segments:
            out.tick()
            out.path(
                segment,
                layer=path.layer,
                colour=fill.hatch.pen.colour,
                width_mm=fill.hatch.pen.width_mm,
                viewport=viewport,
                closed=False,
                filled=False,
                key=path.key,
            )
    for ring in (points, *holes):
        _stroke(out, ring, composed=composed, path=path, layer_pen=layer_pen, viewport=viewport)


def _symbol(out: _Wire, symbol: Symbol, composed: ComposedSheet, style: DrawingStyle) -> None:
    shape = style.symbols[symbol.name]
    layers = {layer.name: layer for layer in composed.layers}
    pen = layers[symbol.layer].pen
    cos, sin = math.cos(symbol.rotation_rad), math.sin(symbol.rotation_rad)
    rotation = np.array([[cos, -sin], [sin, cos]], dtype=np.float64)
    origin = np.asarray(symbol.at, dtype=np.float64)

    def place(points: np.ndarray) -> np.ndarray:
        return origin + symbol.scale * (points @ rotation.T)

    for item in shape.paths:
        out.tick()
        points = place(np.asarray(item.points, dtype=np.float64))
        out.path(
            points,
            layer=symbol.layer,
            colour=pen.colour,
            width_mm=pen.width_mm,
            viewport=None,
            closed=item.closed,
            filled=False,
            key=symbol.key,
        )
    for centre_x, centre_y, radius in shape.circles:
        out.tick()
        out.path(
            place(_circle((centre_x, centre_y), radius)),
            layer=symbol.layer,
            colour=pen.colour,
            width_mm=pen.width_mm,
            viewport=None,
            closed=True,
            filled=False,
            key=symbol.key,
        )


def _text(item: Text, composed: ComposedSheet, metrics: FontMetrics) -> wire.TextDTO:
    layers = {layer.name: layer for layer in composed.layers}
    face = metrics.faces[item.face]
    return wire.TextDTO(
        text=item.text,
        origin=text_origin(item, metrics),
        em_mm=em_mm(face, item.height_mm),
        rotation=item.rotation_rad,
        face=item.face,
        colour=layers[item.layer].pen.colour,
        viewport=None,
        key=item.key,
        anchor=item.label_anchor,
    )


def _wire(
    composed: ComposedSheet,
    prepared: Prepared,
    style: DrawingStyle,
    metrics: FontMetrics,
    cancel: CancelToken | None,
) -> Composition:
    out = _Wire(cancel)
    images: list[wire.ImageDTO] = []
    blobs: dict[str, np.ndarray] = {}
    texts: list[wire.TextDTO] = []
    for item in composed.paper_items:
        out.tick()
        if isinstance(item, Path):
            _path(out, item, composed, None, None)
        elif isinstance(item, Symbol):
            _symbol(out, item, composed, style)
        elif isinstance(item, Text):
            texts.append(_text(item, composed, metrics))
        elif isinstance(item, Image):
            _image(item, None, images, blobs)
    for viewport in composed.viewports:
        transform = ViewTransform(
            viewport.frame, viewport.frame.scale_n, viewport.frame.rotation_rad, viewport.frame.model_origin
        )
        for model_item in viewport.model_items:
            out.tick()
            if isinstance(model_item, Path):
                _path(out, model_item, composed, transform, viewport.frame.viewport_id)
            elif isinstance(model_item, Image):
                _image(model_item, transform, images, blobs, viewport.frame.viewport_id)
    blobs["points"] = out.blob()
    layers = tuple(
        wire.LayerDTO(
            name=layer.name,
            pen=layer.pen.name,
            protect=layer.protect,
            plot=layer.plot,
            max_n=layer.max_n,
        )
        for layer in composed.layers
    )
    pens = tuple(
        wire.PenDTO(
            name=pen.name,
            width_mm=pen.width_mm,
            colour=pen.colour,
            linetype=None if pen.linetype is None else pen.linetype.name,
            cap=pen.cap,
            join=pen.join,
        )
        for pen in composed.pens
    )
    viewports = tuple(
        wire.ViewportInfoDTO(
            id=viewport.frame.viewport_id,
            kind=viewport.frame.kind,
            rect=viewport.frame.rect,
            scale_n=viewport.frame.scale_n,
            vertical_n=viewport.frame.vertical_n,
        )
        for viewport in composed.viewports
    )
    result = wire.DrawingComposeResult(
        sheet_id=prepared.sheet_id,
        digest=composed.digest,
        content_key=prepared.key[5],
        cached=False,
        paper=composed.paper,
        layers=layers,
        pens=pens,
        viewports=viewports,
        paths=tuple(out.paths),
        texts=tuple(texts),
        images=tuple(images),
        unplaced=tuple(
            wire.UnplacedDTO(key=item.key, viewport_id=item.viewport_id, text=item.text)
            for item in composed.unplaced
        ),
        issues=tuple(
            wire.DrawingIssueDTO(
                key=item.key,
                message=issue_message(item),
                args=_issue_args(item.args),
                viewport_id=item.viewport_id,
            )
            for item in composed.issues
        ),
    )
    tracks = {track.id: track.alignment for track in prepared.view.plan_tracks()}
    return Composition(msgspec.to_builtins(result), blobs, composed, tracks)


def _issue_args(args: Mapping[str, Any]) -> dict[str, str | int | float]:
    return {
        str(name): value if isinstance(value, (str, int, float)) else str(value)
        for name, value in args.items()
    }


def _image(
    item: Image,
    transform: ViewTransform | None,
    images: list[wire.ImageDTO],
    blobs: dict[str, np.ndarray],
    viewport: str | None = None,
) -> None:
    x0, y0, x1, y1 = item.frame
    corners = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], dtype=np.float64)
    if transform is not None:
        corners = transform.to_paper(corners)
    name = f"image_{len(images)}"
    flat = tuple(float(value) for value in corners.reshape(-1))
    images.append(wire.ImageDTO(viewport=viewport, quad=flat, blob=name))
    blobs[name] = np.frombuffer(item.png, dtype=np.uint8)


def compose_wire(prepared: Prepared, cancel: CancelToken | None) -> Composition:
    """The composition of a prepared sheet, as its answer and blobs. Runs on a worker thread."""
    definitions = prepared.definitions
    style = definitions.style(prepared.sheet.style)
    metrics = load_font_metrics()
    composed = compose_sheet(
        prepared.view, prepared.sheet, definitions, metrics, cancel=cancel, set_legend=prepared.set_legend
    )
    composed = replace(composed, issues=(*composed.issues, *prepared.missing))
    return _wire(composed, prepared, style, metrics, cancel)


def composition_of(
    prepared: Prepared, composed: ComposedSheet, cancel: CancelToken | None
) -> Composition | None:
    """The cache's entry for a sheet composed elsewhere (T-220, `drawing.export`): its wire answer and blobs
    as `drawing.compose` sends them; None for a sheet over the point budget, which the cache does not hold."""
    style = prepared.definitions.style(prepared.sheet.style)
    try:
        return _wire(composed, prepared, style, load_font_metrics(), cancel)
    except ProtocolError:
        return None


def _cached(composition: Composition) -> HandlerResult:
    return {**composition.result, "cached": True}, composition.blobs


# --- reads ---------------------------------------------------------------------------------------


def _template_name(definitions: SheetDefinitions, digest: str) -> str:
    try:
        return definitions.template(digest).name
    except KeyError:
        return ""


def handle_sheet_set_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, wire.SheetSetListParams)
    variant_id = project.active_variant_id() if req.variant is None else req.variant
    definitions = SheetDefinitions(project.definitions)
    sets = []
    content = content_key(project, variant_id)
    for set_row, set_record in sheet_sets_of(project, variant_id):
        layout = set_layout(project, set_row, set_record)
        summaries = []
        for row, record in sheets_of_set(project, set_row):
            key = composition_key(row, record, layout, sheet_content(project, row, record, content))
            summaries.append(
                wire.SheetSummaryDTO(
                    id=row.id,
                    number=record.number,
                    title=record.title,
                    position=record.position,
                    template=record.template,
                    template_name=_template_name(definitions, record.template),
                    viewports=len(record.viewports),
                    stale=not project.drawings.holds(key),
                )
            )
        sets.append(
            wire.SheetSetDTO(
                id=set_row.id,
                name=set_record.name,
                fields=dict(set_record.fields),
                sheets=tuple(summaries),
            )
        )
    return msgspec.to_builtins(wire.SheetSetListResult(sets=tuple(sets))), {}


def _sheet_dto(row: Any, record: SheetRecord) -> wire.SheetDTO:
    return wire.SheetDTO(
        id=row.id,
        variant_id=row.variant_id,
        sheet_set_id=record.sheet_set,
        position=record.position,
        number=record.number,
        title=record.title,
        template=record.template,
        style=record.style,
        fields=dict(record.fields),
        revisions=tuple(
            wire.RevisionDTO(rev=item.rev, date=item.date, description=item.description, by=item.by)
            for item in record.revisions
        ),
        viewports=tuple(
            msgspec.convert(sheet_rows.viewport_json(viewport), wire.ViewportDTO)
            for viewport in record.viewports
        ),
        next_viewport=record.next_viewport,
        marks=tuple(msgspec.convert(sheet_rows.mark_json(mark), wire.MarkDTO) for mark in record.marks),
    )


def handle_sheet_get(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, wire.SheetIdParams)
    found = sheet_of_row(project, req.sheet_id)
    if found is None:
        raise _refuse(ErrorCode.NOT_FOUND, "sheet.unknown_sheet", id=req.sheet_id)
    row, record = found
    return msgspec.to_builtins(_sheet_dto(row, record)), {}


def _with_language(shown: wire.TemplateDTO, builtin_name: str) -> wire.TemplateDTO:
    """`shown` with the language of the built-in style or set `builtin_name`: a Czech one is named `…_cs`."""
    return msgspec.structs.replace(shown, language="cs" if builtin_name.endswith("_cs") else "en")


def _template_dto(record: DefinitionRecord, builtin: bool) -> wire.TemplateDTO:
    """A definition as `drawing.templates` lists it: a sheet's paper and user fields, a style's layers."""
    if record.kind == TEMPLATE_DEFINITION:
        template = parsed_of(record)
        assert isinstance(template, SheetTemplate)
        fields = tuple(
            wire.UserFieldDTO(key=key, label=template.fields[key].label) for key in template.user_fields
        )
        paper = f"{template.paper.size} {_orientation(template)}"
        return wire.TemplateDTO(
            hash=record.sha256,
            kind=record.kind,
            name=template.name,
            builtin=builtin,
            paper=paper,
            user_fields=fields,
        )
    if record.kind == STYLE_DEFINITION:
        style = parsed_of(record)
        assert isinstance(style, DrawingStyle)
        layers = tuple(layer.name for layer in style.layers)
        return wire.TemplateDTO(
            hash=record.sha256, kind=record.kind, name=style.name, builtin=builtin, layers=layers
        )
    return wire.TemplateDTO(hash=record.sha256, kind=record.kind, name=record.name, builtin=builtin)


def _orientation(template: SheetTemplate) -> str:
    return "landscape" if template.paper.width_mm > template.paper.height_mm else "portrait"


def handle_drawing_templates(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    found: list[wire.TemplateDTO] = []
    builtin_digests: set[str] = set()
    for table, kind in ((BUILTIN_TEMPLATES, TEMPLATE_DEFINITION), (BUILTIN_STYLES, STYLE_DEFINITION)):
        for name in table:
            record = builtin_record(kind, name)
            if record is None:
                continue
            builtin_digests.add(record.sha256)
            shown = _template_dto(record, True)
            found.append(_with_language(shown, name) if kind == STYLE_DEFINITION else shown)
    for name in BUILTIN_SETS:  # T-254 (F272): the built-in drawing sets, as the templates and styles
        set_record = builtin_set_record(name)
        if set_record is None:
            continue
        builtin_digests.add(set_record.sha256)
        found.append(_with_language(_template_dto(set_record, True), name))
    for digest in sorted(project.definitions):
        if digest not in builtin_digests:
            found.append(_template_dto(project.definitions[digest], False))
    return msgspec.to_builtins(wire.DrawingTemplatesResult(templates=tuple(found))), {}


def handle_drawing_font(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    req = _convert(params, wire.DrawingFontParams)
    if req.face not in FACES:
        raise _refuse(ErrorCode.BAD_PARAMS, "drawing.face", face=req.face)
    data = np.frombuffer(font_bytes(req.face), dtype=np.uint8)
    return msgspec.to_builtins(wire.DrawingFontResult(family=FONT_FAMILY, face=req.face)), {"font": data}


async def prepared_sheet(session: Session, project: ProjectState, sheet_id: str) -> Prepared:
    """A sheet prepared on the event loop, with the terrain and the context its viewports read awaited."""
    terrain = context = None
    if plan_on_sheet(project, sheet_id):
        terrain = await handlers._ensure_terrain(session, project)
        context = await handlers._context_index(session, project, project.context_cache())
    elif sections_on_sheet(project, sheet_id):  # T-218 A: the sections' ground
        terrain = await handlers._ensure_terrain(session, project)
    return prepare(project, sheet_id, terrain=terrain, context=context)


async def _composition(session: Session, project: ProjectState, prepared: Prepared) -> Composition:
    """The cached composition of a prepared sheet, or a new one composed on a worker and stored."""
    cache: DrawingCache = project.drawings
    held = cache.lookup(prepared.key)
    if held is not None:
        return held
    token = _token().child(label=f"drawing.compose {prepared.sheet_id}")
    cache.begin(prepared.sheet_id, token)
    try:
        composition = await handlers._offload(session, compose_wire, prepared, token)
    finally:
        cache.end(prepared.sheet_id, token)
    cache.store(prepared.key, composition)
    return composition


async def set_legend_of(session: Session, project: ProjectState, sheet_id: str) -> LegendEntries | None:
    """The legend entries of the other sheets of a set-scoped sheet's set (T-258), from their cached
    compositions, composing (and caching) those not held; None for a sheet that is not set-scoped."""
    found = sheet_of_row(project, sheet_id)
    if found is None or not set_scoped(found[1]):
        return None
    entries: list[LegendEntries] = []
    for other in set_members(project, sheet_id):
        composition = await _composition(session, project, await prepared_sheet(session, project, other))
        if composition.sheet is not None:
            entries.append(composition.sheet.legend)
    style = SheetDefinitions(project.definitions).style(found[1].style)
    return merged(style, *entries)


async def handle_drawing_compose(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, wire.DrawingComposeParams)
    prepared = await prepared_sheet(session, project, req.sheet_id)
    cache: DrawingCache = project.drawings
    held = cache.lookup(prepared.key)
    if held is not None:
        return _cached(held)
    set_legend = await set_legend_of(session, project, req.sheet_id)
    if set_legend is not None:
        prepared = replace(prepared, set_legend=set_legend)
    composition = await _composition(session, project, prepared)
    return {**composition.result, "cached": False}, composition.blobs


def _anchor_dto(anchor: Any) -> wire.AnchorDTO:
    if isinstance(anchor, TrackPoint):
        return wire.AnchorDTO(kind="track", track_id=anchor.track_id, s=anchor.s, y=anchor.y, h=anchor.h)
    return wire.AnchorDTO(kind="world", e=anchor.e, n=anchor.n, h=anchor.h)


def handle_drawing_pick(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """`drawing.pick` (contract B15): the anchor at a paper position of a plan viewport, snapped to the
    sheet's cached composition. It reads the cache only: a sheet whose current composition is not cached
    (never composed, or composed before an edit) is refused, and the client composes it first."""
    project = _require_project(session)
    req = _convert(params, wire.DrawingPickParams)
    if not all(math.isfinite(value) for value in (req.x_mm, req.y_mm, req.radius_mm)) or req.radius_mm <= 0.0:
        raise _refuse(ErrorCode.BAD_PARAMS, "drawing.pick_point")
    found = sheet_of_row(project, req.sheet_id)
    if found is None:
        raise _refuse(ErrorCode.NOT_FOUND, "sheet.unknown_sheet", id=req.sheet_id)
    _row, record = found
    viewport = next((item for item in record.viewports if item.id == req.viewport_id), None)
    if viewport is None:
        raise _refuse(ErrorCode.NOT_FOUND, "drawing.pick_viewport", id=req.viewport_id)
    if viewport.kind != "plan":
        raise _refuse(ErrorCode.BAD_PARAMS, "drawing.pick_kind", kind=viewport.kind)
    cache: DrawingCache = project.drawings
    composition = cache.lookup(composition_key_of(project, req.sheet_id))
    if composition is None or composition.sheet is None:
        raise _refuse(ErrorCode.NOT_FOUND, "drawing.pick_not_composed", id=req.sheet_id)
    picked = pick(
        composition.sheet,
        req.viewport_id,
        req.x_mm,
        req.y_mm,
        composition.tracks,
        snap=req.snap,
        radius_mm=req.radius_mm,
    )
    result = wire.DrawingPickResult(
        anchor=_anchor_dto(picked.anchor), snapped=picked.snapped, paper=picked.paper
    )
    return msgspec.to_builtins(result), {}

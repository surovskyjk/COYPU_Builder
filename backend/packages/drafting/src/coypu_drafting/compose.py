"""The composer (ADR 0023 §10; contract A10): one sheet, in paper millimetres, with a digest.

The order is: the frame and the title block; each viewport in sheet order through its registered composer
(the legend last, as it reads the others), its model items culled, given their status pens and hatched by the
style's `hatch_by` (T-258); the sheet annotators (the legend of what the viewports show, the sheet furniture,
T-258); the label placement over all viewports. A kind with no composer draws its frame and gives
`drawing.view_unavailable`. Model items are culled, not clipped: each writer clips to the frame. Every
mapping is read in sorted order, so the result does not depend on insertion order.

The sheet's issues include the style's load warnings (a pen width snapped to the ISO 128 series) and a
`drawing.scale_not_preferred` for each viewport scale off EN ISO 5455's series (T-258). The composed sheet
carries the entries its legend lists (for a set-scoped legend, the set's too: `set_legend`), which a set's
cover gathers from the other sheets, and the shapes of the symbols it places, from its style, which every
writer draws.

The sheet annotators run before the placement so that what they draw (the north arrow, the scale bar) is an
obstacle for the labels; their items are drawn after the labels (T-216 B). The labels avoid (contract B8):
- the title block's cells and texts, every symbol and text of the viewports and annotators, and each
  viewport's dimensions (its `obstacles`);
- each viewport's protected paths: its model paths on `protect` layers mapped to paper, and its own
  `protected` segments;
- the frames of the other viewports;
- the lines of the sheet's marks, where there is room (T-294).
A placed label's leader is drawn on `annotation`, keyed `<label key>:leader`.
"""

from __future__ import annotations

import dataclasses
import hashlib
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from typing import Final

import numpy as np

from coypu_drafting import legend as _legend  # noqa: F401  (registers the legend view)
from coypu_drafting import notes as _notes  # noqa: F401  (registers the notes view, T-258)
from coypu_drafting import views as _views  # noqa: F401  (registers the plan view and its frame)
from coypu_drafting.annotate import marks as _marks
from coypu_drafting.annotate import sheet_furniture as _furniture  # noqa: F401  (registers it, T-258)
from coypu_drafting.annotate.common import outline_of_symbol
from coypu_drafting.annotate.labels import LABEL_LAYER, LabelRequest, apply_overrides, place_labels
from coypu_drafting.definitions import DrawingDefinitions, DrawingStyle, SheetTemplate
from coypu_drafting.filters import layer_selected, stage_selected, status_selected
from coypu_drafting.formats import format_date, project_name, render_label
from coypu_drafting.hatching import hatched
from coypu_drafting.legend import legend_entries, lists_set, merged
from coypu_drafting.message_keys import MESSAGES
from coypu_drafting.model import (
    Angle,
    ComposedSheet,
    ComposedViewport,
    DrawingIssue,
    Image,
    Layer,
    LegendEntries,
    Linetype,
    Path,
    Sheet,
    Symbol,
    SymbolShape,
    Text,
    UnplacedLabel,
    Viewport,
    ViewportFrame,
    WorldBox,
    preferred_scale,
)
from coypu_drafting.status import apply_status
from coypu_drafting.text import FontMetrics, missing_codepoints, text_box
from coypu_drafting.titleblock import FRAME_LAYER, rectangle, title_block_items
from coypu_drafting.transform import ViewTransform
from coypu_drafting.underlay import DRAWING_LAYER_PREFIX
from coypu_drafting.view import (
    ComposeContext,
    DrawingView,
    SetLayout,
    SheetContext,
    ViewContent,
    frame_resolver,
    sheet_annotators,
    styled_frame_resolver,
    view_composer,
)
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import keyed

CHECK_EVERY: Final = 1000
SCALE_KINDS: Final = ("plan", "profile", "cross_section", "detail")
FILLED_DERIVED: Final = ("sheet.date",)
"""The derived fields a sheet or its set may fill when the sheet does not give them (T-263)."""


def _check(cancel: CancelToken | None) -> None:
    if cancel is not None:
        cancel.check()


OWN_OUTLINE_KINDS: Final = frozenset({"table", "key_plan"})
"""The kinds that draw their own thin outline, so take no viewport frame round it (T-284)."""


def viewport_frame(viewport: Viewport) -> ViewportFrame:
    origin = (0.0, 0.0)
    rotation = 0.0
    if isinstance(viewport.target, WorldBox):
        origin = (
            (viewport.target.e0 + viewport.target.e1) / 2.0,
            (viewport.target.n0 + viewport.target.n1) / 2.0,
        )
    if isinstance(viewport.orientation, Angle):
        rotation = math.radians(viewport.orientation.degrees)
    crs = viewport.kind == "plan" or (viewport.kind == "detail" and isinstance(viewport.target, WorldBox))
    return ViewportFrame(
        viewport_id=viewport.id,
        kind=viewport.kind,
        rect=viewport.rect,
        scale_n=viewport.scale_n,
        vertical_n=viewport.vertical_n,
        model_origin=origin,
        rotation_rad=rotation,
        space="crs" if crs else "local",
    )


def _scale_text(sheet: Sheet, style: DrawingStyle) -> str:
    pairs = {
        (viewport.scale_n, viewport.vertical_n if viewport.kind == "profile" else None)
        for viewport in sheet.viewports
        if viewport.kind in SCALE_KINDS
    }
    if not pairs:
        return ""
    if len(pairs) > 1:
        return render_label("label.scale_mixed", style.labels["label.scale_mixed"], {}, style.number_formats)
    scale_n, vertical_n = next(iter(pairs))
    text = f"1:{scale_n}"
    if vertical_n is not None:
        text += f"/1:{vertical_n}"
    return text


def field_values(
    view: DrawingView, sheet: Sheet, layout: SetLayout, template: SheetTemplate, style: DrawingStyle
) -> dict[str, str]:
    """The values of the title-block fields: derived fields from the view, user fields from the sheet, then
    the set. A derived field of `FILLED_DERIVED` that comes out empty (the date of issue of a sheet with no
    revision row) takes the sheet's or the set's value of its key, an ISO date in the style's format."""
    project = view.project_fields()
    variant = view.variant_fields(sheet.variant_id)
    index = next((info.index for info in layout.sheets if info.id == sheet.id), 1)
    latest = sheet.revisions[-1] if sheet.revisions else None
    derived = {
        "project.name": project_name(str(project.get("project.name", "")), style.language),
        "set.name": layout.name,
        "sheet.number": str(sheet.number),
        "sheet.title": sheet.title,
        "sheet.scale": _scale_text(sheet, style),
        "sheet.index": str(index),
        "sheet.count": str(len(layout.sheets)),
        "sheet.of": f"{index}/{max(index, len(layout.sheets))}",
        "sheet.language": style.language,
        "sheet.revision": latest.rev if latest is not None else "",
        "sheet.date": format_date(latest.date, style.number_formats.date_format)
        if latest is not None
        else "",
        "variant.name": str(variant.get("variant.name", "")),
        "stage.name": str(variant.get("stage.name", "")),
    }
    values: dict[str, str] = {}
    for key, spec in template.fields.items():
        if spec.source == "derived":
            values[key] = derived[key]
            if not values[key] and key in FILLED_DERIVED:
                values[key] = format_date(filled_value(sheet, layout, key), style.number_formats.date_format)
        else:
            values[key] = filled_value(sheet, layout, key)
    return values


def filled_value(sheet: Sheet, layout: SetLayout, key: str) -> str:
    """A title-block value the user fills (T-263, contract 1): the sheet's own, else the set's when the
    sheet's is empty or missing."""
    own = sheet.fields.get(key, "")
    return own if own.strip() else layout.fields.get(key, "")


def _bounds_meet(points: np.ndarray, rect: tuple[float, float, float, float]) -> bool:
    x, y, width, height = rect
    return bool(
        points[:, 0].max() >= x
        and points[:, 0].min() <= x + width
        and points[:, 1].max() >= y
        and points[:, 1].min() <= y + height
    )


def _frame_of(
    view: DrawingView, viewport: Viewport, style: DrawingStyle
) -> tuple[ViewportFrame, tuple[DrawingIssue, ...]]:
    """The frame of a viewport: its kind's resolver when it has one (a plan oriented along its alignment; a
    profile, whose resolver reads the style), else the plain frame."""
    styled = styled_frame_resolver(viewport.kind)
    if styled is not None:
        return styled(view, viewport, style)
    resolver = frame_resolver(viewport.kind)
    if resolver is None:
        return viewport_frame(viewport), ()
    return resolver(view, viewport)


def with_drawing_layers(style: DrawingStyle, view: DrawingView) -> DrawingStyle:
    """The style with the layers of the view's attached drawings (T-283), drawn with the pen of `basemap` and
    just after it, so beneath the model; the style as it is without them."""
    names = getattr(view, "drawing_layers", tuple)()
    if not names or not style.has_layer("basemap"):
        return style
    base = style.layer("basemap")
    added = tuple(replace(base, name=name, label=label) for name, label in names if not style.has_layer(name))
    at = style.layers.index(base) + 1
    return replace(style, layers=(*style.layers[:at], *added, *style.layers[at:]))


def used_layers(
    style: DrawingStyle, viewports: Sequence[ComposedViewport], paper: Sequence[Path | Text | Symbol | Image]
) -> tuple[Layer, ...]:
    """The style's layers, with those of the attached drawings that the sheet draws on."""
    drawn = {item.layer for item in paper} | {item.layer for shown in viewports for item in shown.model_items}
    return tuple(
        layer
        for layer in style.layers
        if not layer.name.startswith(DRAWING_LAYER_PREFIX) or layer.name in drawn
    )


def _visible_model(
    content: ViewContent,
    viewport: Viewport,
    frame: ViewportFrame,
    style: DrawingStyle,
    cancel: CancelToken | None,
    stage_order: tuple[str, ...] = (),
) -> tuple[tuple[Path | Image, ...], tuple[float, float, float, float] | None]:
    transform = ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)
    kept: list[Path | Image] = []
    for count, item in enumerate(content.model_items):
        if count % CHECK_EVERY == 0:
            _check(cancel)
        if not isinstance(item, (Path, Image)):
            raise keyed(MESSAGES, "drafting.model_item_type", type_name=type(item).__name__)
        layer = style.layer(item.layer)
        if layer.max_n is not None and frame.scale_n > layer.max_n:
            continue
        chosen_as = "basemap" if item.layer.startswith(DRAWING_LAYER_PREFIX) else item.layer
        if not (layer_selected(item.layer, viewport.layers) or layer_selected(chosen_as, viewport.layers)):
            continue
        if isinstance(item, Path):
            if not status_selected(item.status, viewport.statuses):
                continue
            if not stage_selected(item.stage, viewport.stage, stage_order):
                continue
            if not _bounds_meet(transform.to_paper(item.points), frame.rect):
                continue
        else:
            corners = np.array(
                [[item.frame[0], item.frame[1]], [item.frame[2], item.frame[3]]], dtype=np.float64
            )
            if not _bounds_meet(transform.to_paper(corners), frame.rect):
                continue
        kept.append(item)
    order = {layer.name: index for index, layer in enumerate(style.layers)}
    kept.sort(key=lambda item: (order[item.layer], (item.key or "") if isinstance(item, Path) else ""))
    bounds = _model_bounds(kept)
    return tuple(kept), bounds


def _model_bounds(items: list[Path | Image]) -> tuple[float, float, float, float] | None:
    points: list[np.ndarray] = []
    for item in items:
        if isinstance(item, Path):
            points.append(item.points)
        else:
            points.append(np.array([[item.frame[0], item.frame[1]], [item.frame[2], item.frame[3]]]))
    if not points:
        return None
    stacked = np.concatenate(points)
    return (
        float(stacked[:, 0].min()),
        float(stacked[:, 1].min()),
        float(stacked[:, 0].max()),
        float(stacked[:, 1].max()),
    )


def _rounded(value: float) -> str:
    return format(round(value, 6) + 0.0, ".6f")


def _encode(value: object, out: list[bytes]) -> None:
    if value is None:
        out.append(b"N;")
    elif isinstance(value, bool):
        out.append(b"B1;" if value else b"B0;")
    elif isinstance(value, int):
        out.append(f"I{value};".encode())
    elif isinstance(value, float):
        out.append(f"F{_rounded(value)};".encode())
    elif isinstance(value, str):
        data = value.encode("utf-8")
        out.append(f"S{len(data)};".encode() + data)
    elif isinstance(value, bytes):
        out.append(f"Y{len(value)};".encode() + value)
    elif isinstance(value, np.ndarray):
        out.append(f"A{value.shape};".encode())
        for element in value.ravel():
            out.append(f"{_rounded(float(element))},".encode())
    elif dataclasses.is_dataclass(value) and not isinstance(value, type):
        out.append(f"D{type(value).__name__}(".encode())
        for item in dataclasses.fields(value):
            if item.name == "holes" and not value.holes:  # a path without holes keeps the digest it had
                continue
            out.append(f"{item.name}=".encode())
            _encode(getattr(value, item.name), out)
        out.append(b")")
    elif isinstance(value, Mapping):
        out.append(f"M{len(value)}(".encode())
        for key in sorted(value, key=lambda item: str(item)):
            _encode(str(key), out)
            _encode(value[key], out)
        out.append(b")")
    elif isinstance(value, (tuple, list)):
        out.append(f"T{len(value)}(".encode())
        for element in value:
            _encode(element, out)
        out.append(b")")
    else:
        raise keyed(MESSAGES, "drafting.digest_type", type_name=type(value).__name__)


def digest_of(sheet: ComposedSheet) -> str:
    """The SHA-256 of a composed sheet's members, except its digest: floats rounded to 1e-6."""
    out: list[bytes] = []
    for item in dataclasses.fields(sheet):
        if item.name != "digest":
            _encode(getattr(sheet, item.name), out)
    return hashlib.sha256(b"".join(out)).hexdigest()


def _styled(
    items: tuple[Path | Image, ...], frame: ViewportFrame, style: DrawingStyle
) -> tuple[tuple[Path | Image, ...], tuple[Symbol, ...]]:
    """The model items with their status pens (contract A6), and the markers of their statuses on paper, kept
    where they lie in the frame."""
    transform = ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)
    x, y, width, height = frame.rect
    styled: list[Path | Image] = []
    markers: list[Symbol] = []
    for item in items:
        if not isinstance(item, Path) or item.status is None:
            styled.append(item)
            continue
        path, found = apply_status(item, style.layer(item.layer).pen, transform, style)
        styled.append(path)
        for symbol in found:
            ex, ey = symbol.at
            if x <= ex <= x + width and y <= ey <= y + height:
                markers.append(symbol)
    return tuple(styled), tuple(markers)


def _label_requests(sheet: Sheet, contents: Mapping[str, ViewContent]) -> tuple[LabelRequest, ...]:
    requests: list[LabelRequest] = []
    for viewport in sheet.viewports:
        content = contents[viewport.id]
        requests.extend(apply_overrides(content.label_requests, viewport.label_overrides))
    return tuple(requests)


def _paper_obstacles(
    items: list[Path | Text | Symbol | Image], style: DrawingStyle, metrics: FontMetrics
) -> list[np.ndarray]:
    """The shapes labels avoid among paper items: texts, symbols, and closed or filled paths (title block
    cells, scale bar segments); the sheet frame and open paths are left to the protected paths."""
    shapes: list[np.ndarray] = []
    for item in items:
        if isinstance(item, Text):
            shapes.append(np.array(text_box(item, metrics), dtype=np.float64))
        elif isinstance(item, Symbol):
            outline = outline_of_symbol(style, item)
            if outline is not None:
                shapes.append(outline)
        elif isinstance(item, Path) and item.closed and item.layer != FRAME_LAYER and len(item.points) >= 3:
            low, high = item.points.min(axis=0), item.points.max(axis=0)
            shapes.append(
                np.array([[low[0], low[1]], [high[0], low[1]], [high[0], high[1]], [low[0], high[1]]])
            )
    return shapes


def _protected_paths(content: ViewContent, frame: ViewportFrame, style: DrawingStyle) -> list[np.ndarray]:
    """A viewport's protected polylines on paper: its model paths on `protect` layers, then the segments
    its annotation protects."""
    transform = ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)
    lines: list[np.ndarray] = []
    for item in content.model_items:
        if isinstance(item, Path) and style.layer(item.layer).protect:
            for ring in item.rings:
                points = transform.to_paper(ring)
                if item.closed and len(points) > 2:
                    points = np.vstack([points, points[:1]])
                lines.append(points)
    lines.extend(np.asarray(segment, dtype=np.float64) for segment in content.protected)
    return lines


def _leaders(leaders: tuple[tuple[tuple[float, float], tuple[float, float], str], ...]) -> list[Path]:
    return [
        Path(
            points=np.array([start, end], dtype=np.float64),
            closed=False,
            layer=LABEL_LAYER,
            key=f"{key}:leader",
        )
        for start, end, key in leaders
    ]


def scale_issues(sheet: Sheet) -> list[DrawingIssue]:
    """A `drawing.scale_not_preferred` for each scale of a scaled viewport off EN ISO 5455's series: a
    warning, never a refusal."""
    found: list[DrawingIssue] = []
    for viewport in sheet.viewports:
        if viewport.kind not in SCALE_KINDS:
            continue
        for scale in (viewport.scale_n, viewport.vertical_n if viewport.kind == "profile" else None):
            if scale is not None and not preferred_scale(scale):
                found.append(DrawingIssue("drawing.scale_not_preferred", {"scale": scale}, viewport.id))
    return found


def used_symbols(items: list[Path | Text | Symbol | Image], style: DrawingStyle) -> dict[str, SymbolShape]:
    """The shapes of the symbols among `items`, from the style; a name the style lacks is left to the
    writers' built-in library."""
    names = sorted({item.name for item in items if isinstance(item, Symbol)})
    return {name: style.symbols[name] for name in names if name in style.symbols}


def used_linetypes(
    style: DrawingStyle, *groups: Iterable[Path | Text | Symbol | Image]
) -> tuple[Linetype, ...]:
    """The style's line types and those the items' pens draw with (a line type scaled to its pen's width,
    T-258), each once, by name."""
    found: dict[str, Linetype] = dict(style.linetypes)
    for items in groups:
        for item in items:
            if isinstance(item, Path) and item.pen is not None and item.pen.linetype is not None:
                found.setdefault(item.pen.linetype.name, item.pen.linetype)
    return tuple(found[name] for name in sorted(found))


def _stage_order(view: DrawingView, sheet: Sheet) -> tuple[str, ...]:
    """The variant's stages, earliest first, when some viewport filters by stage; otherwise none is read."""
    if not any(viewport.stage is not None for viewport in sheet.viewports):
        return ()
    return tuple(view.stage_order())


def compose_sheet(
    view: DrawingView,
    sheet: Sheet,
    definitions: DrawingDefinitions,
    metrics: FontMetrics,
    *,
    cancel: CancelToken | None = None,
    set_legend: LegendEntries | None = None,
) -> ComposedSheet:
    """Compose one sheet (contract A10). The result carries its digest; equal inputs give an equal digest.
    `set_legend` holds the legend entries of the set's other sheets, which a set-scoped legend lists (T-258);
    None lists the sheet's own."""
    template = definitions.template(sheet.template)
    style = with_drawing_layers(definitions.style(sheet.style), view)
    layout = view.set_layout(sheet.sheet_set_id)
    values = field_values(view, sheet, layout, template, style)
    issues: list[DrawingIssue] = list(style.warnings)
    issues.extend(scale_issues(sheet))
    frame_items, frame_issues = title_block_items(
        template, style, metrics, values, sheet.revisions, set_name=layout.name
    )
    issues.extend(frame_issues)
    frames: dict[str, ViewportFrame] = {}
    for viewport in sheet.viewports:
        frame, frame_issues = _frame_of(view, viewport, style)
        frames[viewport.id] = frame
        issues.extend(frame_issues)
    stage_order = _stage_order(view, sheet)
    order = [viewport for viewport in sheet.viewports if viewport.kind != "legend"]
    order += [viewport for viewport in sheet.viewports if viewport.kind == "legend"]
    contents: dict[str, ViewContent] = {}
    earlier: list[tuple[str, ViewContent]] = []
    composed: list[tuple[Viewport, ViewContent]] = []
    for viewport in order:
        _check(cancel)
        frame = frames[viewport.id]
        composer = view_composer(viewport.kind)
        if composer is None:
            issues.append(DrawingIssue("drawing.view_unavailable", {"kind": viewport.kind}, viewport.id))
            content = ViewContent()
        else:
            transform = ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)
            context = ComposeContext(
                transform=transform,
                sheet=sheet,
                template=template,
                style=style,
                metrics=metrics,
                cancel=cancel,
                earlier=tuple(earlier),
                layout=layout,
                values=values,
            )
            content = composer.compose(view, viewport, context)
        model_items, model_bounds = _visible_model(content, viewport, frame, style, cancel, stage_order)
        model_items, markers = _styled(model_items, frame, style)
        model_items = hatched(model_items, style, frame.scale_n)
        settled = ViewContent(
            model_items=model_items,
            model_bounds=model_bounds,
            paper_items=(*content.paper_items, *markers),
            label_requests=content.label_requests,
            protected=content.protected,
            issues=content.issues,
            obstacles=content.obstacles,
            unplaced=content.unplaced,
        )
        contents[viewport.id] = settled
        earlier.append((viewport.id, settled))
        composed.append((viewport, settled))
        issues.extend(content.issues)
    viewport_paper: list[Path | Text | Symbol | Image] = []
    for viewport in sheet.viewports:
        x, y, width, height = viewport.rect
        if viewport.kind not in OWN_OUTLINE_KINDS:
            viewport_paper.append(Path(rectangle(x, y, width, height), closed=True, layer="frame"))
        viewport_paper.extend(contents[viewport.id].paper_items)
    entries = legend_entries(style, composed)
    if set_legend is not None and lists_set(sheet.viewports):
        entries = merged(style, entries, set_legend)
    annotator_items: list[Path | Text | Symbol | Image] = []
    for annotator in sheet_annotators():
        _check(cancel)
        annotation = SheetContext(
            view=view,
            sheet=sheet,
            template=template,
            style=style,
            metrics=metrics,
            frames=tuple(frames[viewport.id] for viewport in sheet.viewports),
            contents=tuple((viewport.id, contents[viewport.id]) for viewport in sheet.viewports),
            layout=layout,
            legend=entries,
            set_legend=set_legend,
        )
        items, found = annotator(annotation)
        annotator_items.extend(items)
        issues.extend(found)
    _check(cancel)
    requests = _label_requests(sheet, contents)
    obstacles = _paper_obstacles([*frame_items, *viewport_paper, *annotator_items], style, metrics)
    for viewport in sheet.viewports:
        obstacles.extend(np.asarray(shape, dtype=np.float64) for shape in contents[viewport.id].obstacles)
    protected = {
        viewport.id: _protected_paths(contents[viewport.id], frames[viewport.id], style)
        for viewport in sheet.viewports
    }
    blocked = {
        viewport.id: [rectangle(*other.rect) for other in sheet.viewports if other.id != viewport.id]
        for viewport in sheet.viewports
    }
    frame_map = {viewport_id: frames[viewport_id] for viewport_id in frames}
    placement = place_labels(
        requests,
        obstacles,
        frame_map,
        metrics,
        style,
        protected=protected,
        blocked=blocked,
        marks=_marks.mark_lines(annotator_items),
    )
    issues.extend(placement.issues)
    label_items: list[Path | Text | Symbol | Image] = [*placement.texts, *_leaders(placement.leaders)]
    unplaced: list[UnplacedLabel] = list(placement.unplaced)
    unplaced.extend(item for viewport in sheet.viewports for item in contents[viewport.id].unplaced)
    paper_items: list[Path | Text | Symbol | Image] = [
        *frame_items,
        *viewport_paper,
        *label_items,
        *annotator_items,
    ]
    codepoints = sorted(
        {
            code
            for item in paper_items
            if isinstance(item, Text)
            for code in missing_codepoints(metrics, item.text, item.face)
        }
    )
    issues.extend(DrawingIssue("drawing.glyph_missing", {"codepoint": code}) for code in codepoints)
    composed_viewports = tuple(
        ComposedViewport(
            frame=frames[viewport.id],
            model_items=contents[viewport.id].model_items,
            model_bounds=contents[viewport.id].model_bounds,
        )
        for viewport in sheet.viewports
    )
    unsigned = ComposedSheet(
        sheet_id=sheet.id,
        paper=(template.paper.width_mm, template.paper.height_mm),
        layers=used_layers(style, composed_viewports, paper_items),
        pens=tuple(style.pens[name] for name in sorted(style.pens)),
        linetypes=used_linetypes(style, paper_items, *(shown.model_items for shown in composed_viewports)),
        paper_items=tuple(paper_items),
        viewports=composed_viewports,
        unplaced=tuple(unplaced),
        issues=tuple(issues),
        digest="",
        legend=entries,
        symbols=used_symbols(paper_items, style),
        title=sheet.title,
        code=values.get("sheet.code") or sheet.fields.get("sheet.code", layout.fields.get("sheet.code", "")),
    )
    return replace(unsigned, digest=digest_of(unsigned))

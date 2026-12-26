"""The server's side of the drawings (T-215 B, ADR 0023 §1 and §2): the sheet rows as drafting types, the view
a composition reads, the definitions by hash, and the keys a composition is cached by (contract 17).

`prepare` reads the document on the event loop and returns everything a composition needs as values, so the
composition itself runs on a worker thread with no reference to the live project. The rows a composition reads
are copied into those values (the viewports, the set's sheets, the chainage breaks of the designs its
viewports name), so an edit made meanwhile cannot change a composition half way.
"""

from __future__ import annotations

import functools
import hashlib
import json
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any, Final

import numpy as np

from coypu_design.alignment.alignment_design import ChainageBreak, Infeasible
from coypu_design.alignment.bands import Bands, Heights, compute_bands
from coypu_design.earthworks import section_line
from coypu_design.placement.item import DrawingMember, Item
from coypu_design.structures.family import deck_extent, deck_of, lining_extent
from coypu_design.structures.layout import Layout
from coypu_design.structures.mesh import ABUTMENT_THICKNESS_M
from coypu_design.structures.schema import BRIDGE, TUNNEL, WALL
from coypu_design.structures.structure_plan import structure_plan_parts
from coypu_document import migrations, sheet_rows
from coypu_document import settings as project_settings
from coypu_document.definitions import DefinitionRecord, record_of
from coypu_document.design_tables import DesignRow
from coypu_document.recorder import DEFINITION, RowKey
from coypu_document.sheet_rows import SheetRecord, SheetSetRecord
from coypu_drafting import model
from coypu_drafting.definitions import (
    BUILTIN_STYLES,
    BUILTIN_TEMPLATES,
    DrawingDefinitionError,
    DrawingDefinitions,
    DrawingStyle,
    SheetTemplate,
    load_drawing_style,
    load_sheet_template,
)
from coypu_drafting.legend import lists_set
from coypu_drafting.message_keys import MESSAGES as DRAWING_MESSAGES
from coypu_drafting.sets import BUILTIN_SETS, DrawingSet, load_drawing_set
from coypu_drafting.view import (
    HEIGHT_SYSTEM_FIELD,
    DetailInfo,
    NetworkJunction,
    NetworkLink,
    NetworkNode,
    NetworkTrack,
    PlanCable,
    PlanCorridor,
    PlanImagery,
    PlanJunction,
    PlanObject,
    PlanRecords,
    PlanStructure,
    PlanTerrain,
    PlanTrack,
    ProfileStructure,
    SchematicNetwork,
    SchematicPlatform,
    SectionStructure,
    SectionTrack,
    SetLayout,
    SheetInfo,
    ViewportInfo,
)
from coypu_drafting.views.detail import detail_info, detail_options
from coypu_drafting.views.plan_layers import convex_hull
from coypu_drafting.wiring_layout import WiringNetwork
from coypu_io_drawings.catalogue import builtin_definitions, read_catalogue
from coypu_io_gis.imagery.basemap import basemap_png
from coypu_io_gis.imagery.mesh_tiles import ImageryTile
from coypu_kernel.messages import keyed, render
from coypu_model.context import GeometryType
from coypu_model.sources import SourceKind
from coypu_params.errors import DefinitionError
from coypu_params.loader import load
from coypu_protocol.spec import ErrorCode
from coypu_server import cable_drawings, plan_sources
from coypu_server.cable_scene import CableNetwork, network_of, routes_of
from coypu_server.context import ContextIndex
from coypu_server.design_cache import evaluation_of
from coypu_server.drawing_tables import (
    TableRows,
    index_scoped,
    lists_document,
    paper_name,
    quantities_identity,
    sheet_extras,
    table_records,
)
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.placement_cache import mesh_arrays
from coypu_server.placement_scene import Library, alignment_of, instance_matrices, objects_of, scene
from coypu_server.sections import known_ground
from coypu_server.session import ProjectState
from coypu_server.structure_views import Placed, layout_of, placed_on

SHEET_KIND: Final = sheet_rows.SHEET_KIND
SET_KIND: Final = sheet_rows.SHEET_SET_KIND
SHEET_KINDS: Final = sheet_rows.SHEET_KINDS
TEMPLATE_DEFINITION: Final = "sheet"
STYLE_DEFINITION: Final = "drawing_style"
SET_DEFINITION: Final = "drawing_set"
DEFINITION_VERSION: Final = "1"
MAX_SET_NAME: Final = 200
NOISE_WALL: Final = "noise_wall"
CODE_FIELD: Final = "sheet.code"
"""The user field that holds a sheet's code (`D-001`), unique in its variant (T-263)."""

CompositionKey = tuple[str, str, str, str, str, str]


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _refuse(code: ErrorCode, key: str, **args: Any) -> ProtocolError:
    return refusal(code, keyed(MESSAGES, key, **args))


# --- definitions ---------------------------------------------------------------------------------


@functools.lru_cache(maxsize=1)
def builtins() -> DrawingDefinitions:
    """The built-in templates and styles, parsed once per process (ADR 0023 §2)."""
    return builtin_definitions()


@functools.lru_cache(maxsize=256)
def _parsed(kind: str, digest: str, text: str) -> SheetTemplate | DrawingStyle:
    """A held definition, parsed once: its text is the one its digest names, so the parse is kept by
    digest."""
    source = f"{kind} {digest[:12]}"
    if kind == TEMPLATE_DEFINITION:
        return load_sheet_template(text, source=source)
    return load_drawing_style(text, source=source)


def parsed_of(record: DefinitionRecord) -> SheetTemplate | DrawingStyle:
    """A sheet template or a drawing style, parsed from its record (once per digest)."""
    return _parsed(record.kind, record.sha256, record.text)


class SheetDefinitions:
    """The sheet templates and drawing styles a composition reads, by SHA-256: the project's held ones, else
    the built-in ones. It is the `DrawingDefinitions` a composer reads (`template` and `style`)."""

    def __init__(self, held: Mapping[str, DefinitionRecord]) -> None:
        self._held = held

    def _get(self, kind: str, digest: str) -> SheetTemplate | DrawingStyle:
        record = self._held.get(digest)
        if record is not None and record.kind == kind:
            return _parsed(kind, digest, record.text)
        builtin = builtins()
        return builtin.template(digest) if kind == TEMPLATE_DEFINITION else builtin.style(digest)

    def template(self, digest: str) -> SheetTemplate:
        found = self._get(TEMPLATE_DEFINITION, digest)
        assert isinstance(found, SheetTemplate)
        return found

    def style(self, digest: str) -> DrawingStyle:
        found = self._get(STYLE_DEFINITION, digest)
        assert isinstance(found, DrawingStyle)
        return found

    def has(self, kind: str, digest: str) -> bool:
        record = self._held.get(digest)
        if record is not None and record.kind == kind:
            return True
        return digest in _builtin_digests(kind)


@functools.lru_cache(maxsize=2)
def _builtin_digests(kind: str) -> frozenset[str]:
    names = BUILTIN_TEMPLATES if kind == TEMPLATE_DEFINITION else BUILTIN_STYLES
    return frozenset(builtins().builtin[name] for name in names)


@functools.cache
def builtin_record(kind: str, name: str) -> DefinitionRecord | None:
    """The record of a built-in name (`a1_landscape`, `neutral`, ...) of `kind`, with its text; None when no
    built-in has that name."""
    table = BUILTIN_TEMPLATES if kind == TEMPLATE_DEFINITION else BUILTIN_STYLES
    filename = table.get(name)
    if filename is None:
        return None
    text = read_catalogue(filename)
    parsed = _parsed(kind, builtins().builtin[name], text)
    return record_of(kind, parsed.name, DEFINITION_VERSION, text)


def definition_of(text: str) -> DefinitionRecord:
    """The record of an imported definition of one of the three kinds, read by its `schema`. A refusal is the
    loader's keyed sentence with its line and column (ADR 0019)."""
    try:
        definition = load(text, source="the imported definition")
        kind = definition.schema.kind
        if kind == TEMPLATE_DEFINITION:
            parsed = load_sheet_template(text, source="the imported definition")
            return record_of(kind, parsed.name, DEFINITION_VERSION, text)
        if kind == STYLE_DEFINITION:
            parsed_style = load_drawing_style(text, source="the imported definition")
            return record_of(kind, parsed_style.name, DEFINITION_VERSION, text)
        if kind == SET_DEFINITION:
            return _set_definition(definition, text)
    except DrawingDefinitionError as exc:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            str(exc),
            key=exc.key,
            args={**exc.message_args, "line": exc.line, "column": exc.column},
        ) from exc
    except DefinitionError as exc:
        raise _refuse(
            ErrorCode.BAD_PARAMS,
            "drawing.definition",
            line=exc.line,
            column=exc.column,
            message=exc.message,
        ) from exc
    raise _refuse(
        ErrorCode.BAD_PARAMS, "drawing.definition_schema", schema=f"coypu/{kind}/{definition.schema.major}"
    )


def _set_definition(definition: Any, text: str) -> DefinitionRecord:
    """A `drawing_set/1` file, read whole by `coypu_drafting.sets.load_drawing_set` (T-220): a refusal is
    its keyed `drawing_set.*` sentence with its line and column."""
    if definition.schema.major != 1:
        raise _refuse(
            ErrorCode.BAD_PARAMS,
            "drawing.definition_schema",
            schema=f"coypu/{SET_DEFINITION}/{definition.schema.major}",
        )
    name = definition.data.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= MAX_SET_NAME:
        raise _refuse(ErrorCode.BAD_PARAMS, "drawing.set_name")
    load_drawing_set(text, source="the imported definition")
    return record_of(SET_DEFINITION, name.strip(), DEFINITION_VERSION, text)


@functools.lru_cache(maxsize=64)
def drawing_set_of(digest: str, text: str) -> DrawingSet:
    """A held `drawing_set/1`, parsed once per digest."""
    return load_drawing_set(text, source=f"{SET_DEFINITION} {digest[:12]}")


@functools.cache
def builtin_set_record(name: str) -> DefinitionRecord | None:
    """The record of a built-in drawing set by its name (`default`); None when no built-in has that name."""
    filename = BUILTIN_SETS.get(name)
    if filename is None:
        return None
    text = read_catalogue(filename)
    parsed = load_drawing_set(text, source=filename)
    return record_of(SET_DEFINITION, parsed.name, DEFINITION_VERSION, text)


def held_definition(project: ProjectState, digest: str, kind: str) -> DefinitionRecord | None:
    """The definition the project holds under `digest`, when it is of `kind`."""
    record = project.definitions.get(digest)
    return record if record is not None and record.kind == kind else None


def embed_keys(record: DefinitionRecord, project: ProjectState) -> set[RowKey]:
    """Embeds `record` in the project's definitions when its digest is new, and gives the row key it
    writes."""
    if record.sha256 in project.definitions:
        return set()
    project.definitions[record.sha256] = record
    return {(DEFINITION, record.sha256)}


# --- rows as drafting types ----------------------------------------------------------------------


def _target(target: sheet_rows.TargetRecord) -> model.Target:
    if isinstance(target, sheet_rows.RangeTarget):
        return model.AlignmentRange(target.alignment_id, target.s_from, target.s_to)
    if isinstance(target, sheet_rows.BoxTarget):
        return model.WorldBox(target.e0, target.n0, target.e1, target.n1)
    if isinstance(target, sheet_rows.StationsTarget):
        return model.Stations(target.alignment_id, target.stations)
    return model.NoTarget()


def _anchor(anchor: sheet_rows.AnchorRecord) -> model.Anchor:
    if isinstance(anchor, sheet_rows.TrackAnchor):
        return model.TrackPoint(anchor.track_id, anchor.s, anchor.y, anchor.h)
    return model.WorldPoint(anchor.e, anchor.n, anchor.h)


def viewport_model(viewport: sheet_rows.ViewportRecord) -> model.Viewport:
    orientation: Any = viewport.orientation
    if not isinstance(orientation, str):
        orientation = model.Angle(float(orientation))
    stage = None
    if viewport.stage is not None:
        stage = model.StageFilter(viewport.stage.stage_id, viewport.stage.mode)
    return model.Viewport(
        id=viewport.id,
        kind=viewport.kind,
        rect=viewport.rect,
        scale_n=viewport.scale_n,
        vertical_n=viewport.vertical_n,
        target=_target(viewport.target),
        orientation=orientation,
        layers=viewport.layers,
        statuses=viewport.statuses,
        stage=stage,
        dimensions=tuple(
            model.Dimension(
                id=item.id,
                kind=item.kind,
                points=tuple(_anchor(point) for point in item.points),
                offset_mm=item.offset_mm,
                text=item.text,
            )
            for item in viewport.dimensions
        ),
        label_overrides={
            key: model.LabelOverride(
                offset_mm=item.offset_mm, rotation_rad=item.rotation_rad, hidden=item.hidden
            )
            for key, item in viewport.label_overrides
        },
        options=dict(viewport.options),
    )


def sheet_model(row: DesignRow, record: SheetRecord) -> model.Sheet:
    return model.Sheet(
        id=row.id,
        sheet_set_id=record.sheet_set,
        variant_id=row.variant_id,
        number=record.number,
        title=record.title,
        template=record.template,
        style=record.style,
        fields=dict(record.fields),
        revisions=tuple(
            model.RevisionRow(item.rev, item.date, item.description, item.by) for item in record.revisions
        ),
        viewports=tuple(viewport_model(viewport) for viewport in record.viewports),
        marks=tuple(model.Mark(**vars(mark)) for mark in record.marks),
    )


def _info_target(target: sheet_rows.TargetRecord) -> tuple[str | None, tuple[float, float] | None]:
    if isinstance(target, sheet_rows.RangeTarget):
        return target.alignment_id, (target.s_from, target.s_to)
    if isinstance(target, sheet_rows.StationsTarget):
        return target.alignment_id, None
    return None, None


# --- the rows of a variant -----------------------------------------------------------------------


def sheet_sets_of(project: ProjectState, variant_id: str) -> list[tuple[DesignRow, SheetSetRecord]]:
    """The sheet sets of a variant, by id."""
    found = [
        (row, sheet_rows.sheet_set_of(row.data))
        for _row_id, row in sorted(project.design.items())
        if row.kind == SET_KIND and row.variant_id == variant_id
    ]
    return found


def sheets_of_set(project: ProjectState, set_row: DesignRow) -> list[tuple[DesignRow, SheetRecord]]:
    """The sheets of a set in their order: by position, then by id."""
    found = [
        (row, sheet_rows.sheet_of(row.data))
        for _row_id, row in sorted(project.design.items())
        if row.kind == SHEET_KIND and row.variant_id == set_row.variant_id
    ]
    members = [item for item in found if item[1].sheet_set == set_row.id]
    return sorted(members, key=lambda item: (item[1].position, item[0].id))


def set_layout(project: ProjectState, set_row: DesignRow, record: SheetSetRecord) -> SetLayout:
    """The set as a composition reads it (`DrawingView.set_layout`): its name, its fields, its sheets, and its
    detail viewports by parent (T-218 B)."""
    sheets = []
    details: list[DetailInfo] = []
    definitions = SheetDefinitions(project.definitions)
    for index, (row, sheet) in enumerate(sheets_of_set(project, set_row), start=1):
        viewports = []
        known = definitions.has(TEMPLATE_DEFINITION, sheet.template)
        paper = paper_name(definitions.template(sheet.template).paper) if known else ""
        for viewport in sheet.viewports:
            alignment_id, span = _info_target(viewport.target)
            viewports.append(ViewportInfo(viewport.id, viewport.kind, alignment_id, span))
            info = detail_info(row.id, sheet.number, viewport_model(viewport))
            if info is not None:
                details.append(info)
        sheets.append(
            SheetInfo(
                id=row.id,
                number=sheet.number,
                title=sheet.title,
                index=index,
                viewports=tuple(viewports),
                code=sheet.fields.get(CODE_FIELD, ""),
                plans=tuple(viewport_model(v) for v in sheet.viewports if v.kind == "plan"),
                **sheet_extras(sheet, paper),
            )
        )
    return SetLayout(
        sheet_set_id=set_row.id,
        name=record.name,
        fields=dict(record.fields),
        sheets=tuple(sheets),
        details=tuple(details),
    )


def _target_plain(target: model.Target) -> list[Any]:
    if isinstance(target, model.WorldBox):
        return ["box", target.e0, target.n0, target.e1, target.n1]
    if isinstance(target, model.Stations):
        return ["stations", target.alignment_id, list(target.stations)]
    if isinstance(target, model.AlignmentRange):
        return ["range", target.alignment_id, target.s_from, target.s_to]
    return ["none"]


def layout_digest(layout: SetLayout) -> str:
    """The digest of a set layout: every member a composition reads from it (contract 17), but for what only
    an index sheet reads of the other sheets, which is in that sheet's content key (`sheet_content`)."""
    plain = {
        "name": layout.name,
        "fields": dict(sorted(layout.fields.items())),
        "sheets": [
            {
                "id": info.id,
                "number": info.number,
                "code": info.code,
                "title": info.title,
                "index": info.index,
                "viewports": [[v.id, v.kind, v.alignment_id, v.range] for v in info.viewports],
            }
            for info in layout.sheets
        ],
        "details": [
            [
                item.parent_sheet_id,
                item.parent_viewport_id,
                item.sheet_id,
                item.sheet_number,
                item.viewport_id,
                item.label,
                item.base,
                _target_plain(item.target),
                item.scale_n,
            ]
            for item in layout.details
        ],
    }
    return digest_of(canonical(plain))


def _rows_digest(project: ProjectState, variant_id: str) -> str:
    """The digest of the variant's design rows other than sheet sets and sheets: each row's id and the digest
    of its data, with the columns a composition reads (status, stage, layer, WBS node, provenance,
    properties)."""
    rows = []
    for row in project.design.values():
        if row.variant_id != variant_id or row.kind in SHEET_KINDS:
            continue
        rows.append(
            [
                row.id,
                row.kind,
                digest_of(row.data),
                row.status,
                row.stage_id,
                row.layer,
                row.wbs_id,
                row.provenance,
                None if row.props is None else digest_of(row.props),
            ]
        )
    rows.sort(key=lambda item: item[0])
    return digest_of(canonical(rows))


def _imagery_identity(project: ProjectState) -> tuple:
    """The imagery the base map can draw from: the imagery cache's fingerprint and the keys of the tiles it
    holds (a tile composed later changes the base map, so it changes the key)."""
    cache = project.imagery_cache()
    return (cache.fingerprint, tuple(sorted(cache.tiles)))


def _corridor_builds(project: ProjectState, variant_id: str) -> tuple:
    """The corridor builds of a variant's designs (T-248, F195): each design's id with the document revision
    its build was made at, the build's request and its terrain revision. A plan draws a corridor's feature
    lines from its build, and `corridor.build` changes no row, so a new build must change the key."""
    builds = []
    for design_id, build in sorted(project.corridors.items()):
        row = project.design.get(design_id)
        if row is None or row.variant_id != variant_id:
            continue
        builds.append((design_id, build.corridor.revision, build.request, build.terrain_revision))
    return tuple(builds)


def content_key(project: ProjectState, variant_id: str) -> str:
    """The content key of a variant (contract 17): its rows, its names, the terrain and context revisions,
    and its corridor builds. The rows' digest is memoised per history position; the rest is read now."""
    rows = project.drawings.rows_digest(
        (project.history_cursor, project.cursor_revision),
        variant_id,
        lambda: _rows_digest(project, variant_id),
    )
    names = {record.id: record.name for record in project.variants}
    return digest_of(
        canonical(
            {
                "variant": variant_id,
                "variant_name": names.get(variant_id, ""),
                "project": project.name,
                "heights": _height_system(project),
                "rows": rows,
                "terrain": project.terrain_cache().revision,  # current before `imagery_cache` reads it
                "context": repr(project.context.fingerprint),
                "imagery": repr(_imagery_identity(project)),
                "corridors": repr(_corridor_builds(project, variant_id)),
                "sources": repr(plan_sources.sources_identity(project)),  # T-259: the sources a plan draws
            }
        )
    )


def composition_key(row: DesignRow, record: SheetRecord, layout: SetLayout, content: str) -> CompositionKey:
    """The key a composition of `row` is cached by (contract 17)."""
    return (row.id, digest_of(row.data), record.template, record.style, layout_digest(layout), content)


def set_scoped(record: SheetRecord) -> bool:
    """Whether a sheet's legend lists its whole set (T-258, `coypu_drafting.legend.set_scoped`): a legend
    viewport with the option `scope: set`, as a drawing set's cover has."""
    return lists_set(record.viewports)


def sheet_content(project: ProjectState, row: DesignRow, record: SheetRecord, content: str) -> str:
    """The content key of a sheet: the variant's, and for a set-scoped legend (T-258) or an index of the set
    (T-284) the other sheets of its set too, whose content that legend or index lists. A table of quantities
    adds the held result it lists."""
    quantities = quantities_identity(project, row.variant_id, record)
    if quantities:
        content = digest_of(canonical({"content": content, "quantities": quantities}))
    if not (set_scoped(record) or index_scoped(record)):
        return content
    set_row = project.design.get(record.sheet_set)
    if set_row is None:
        return content
    others = [
        (other.id, digest_of(other.data))
        for other, _record in sheets_of_set(project, set_row)
        if other.id != row.id
    ]
    return digest_of(canonical({"content": content, "others": others}))


def set_members(project: ProjectState, sheet_id: str) -> tuple[str, ...]:
    """The other sheets of a set-scoped sheet's set whose legends it lists: each one not set-scoped itself, in
    set order; none for a sheet that is not set-scoped."""
    found = sheet_of_row(project, sheet_id)
    if found is None or not set_scoped(found[1]):
        return ()
    set_row = project.design.get(found[1].sheet_set)
    if set_row is None:
        return ()
    return tuple(
        row.id
        for row, record in sheets_of_set(project, set_row)
        if row.id != sheet_id and not set_scoped(record)
    )


# --- the view a composition reads ----------------------------------------------------------------


def _height_system(project: ProjectState) -> str | None:
    epsg = None if project.crs is None else project.crs.epsg
    return project_settings.height_system(project.settings, epsg)


class SnapshotView:
    """What a composition reads (`coypu_drafting.view.DrawingView`), as values taken on the event loop. The
    plan members are the tracks, corridors and junctions of the variant (T-216 A), with the objects,
    structures, terrain, context and base map read from the session. The profile members (T-217) read the
    same tracks: a track's kernel alignment, the bands over a range (`coypu_design.alignment.bands`, the rows
    `alignment.bands` sends), the ground under its centreline from `ground`, and the bridge and tunnel spans
    on it (`profiles`)."""

    def __init__(
        self,
        project_name: str,
        variant_name: str,
        layout: SetLayout,
        breaks: Mapping[str, tuple[ChainageBreak, ...]],
        *,
        tracks: tuple[PlanTrack, ...] = (),
        corridors: tuple[PlanCorridor, ...] = (),
        junctions: tuple[PlanJunction, ...] = (),
        stages: tuple[str, ...] = (),
        objects: tuple[PlanObject, ...] = (),
        structures: tuple[PlanStructure, ...] = (),
        terrain: PlanTerrain | None = None,
        context: ContextIndex | None = None,
        imagery: Mapping[tuple[int, int, int], ImageryTile] | None = None,
        sections: Mapping[str, SectionTrack] | None = None,
        ground: Heights | None = None,
        profiles: Mapping[str, tuple[ProfileStructure, ...]] | None = None,
        networks: Mapping[str, SchematicNetwork | None] | None = None,
        platforms: tuple[SchematicPlatform, ...] = (),
        stage_names: Mapping[str, str] | None = None,
        drawn_sources: plan_sources.PlanSources | None = None,
        tables: TableRows | None = None,
        cables: CableNetwork | None = None,
        height_system: str | None = None,
    ) -> None:
        self._project_name = project_name
        self._height_system = height_system or ""
        self._variant_name = variant_name
        self._layout = layout
        self._breaks = dict(breaks)
        self._tracks = tracks
        self._corridors = corridors
        self._junctions = junctions
        self._stages = stages
        self._objects = objects
        self._structures = structures
        self._terrain = terrain
        self._context = context
        self._imagery = dict(imagery or {})
        self._sections = dict(sections or {})
        self._ground = ground
        self._profiles = dict(profiles or {})
        self._networks = dict(networks or {})
        self._platforms = platforms
        self._stage_names = dict(stage_names or {})
        self._drawn_sources = drawn_sources or plan_sources.PlanSources({}, {})
        self._tables = dict(tables or {})
        self._cables = cables  # T-282
        self._by_id = {track.id: track for track in tracks}
        self._crs_bounds: tuple[float, float, float, float] | None = None

    def project_fields(self) -> Mapping[str, str]:
        fields = {"project.name": self._project_name}
        if self._height_system:
            fields[HEIGHT_SYSTEM_FIELD] = self._height_system
        return fields

    def variant_fields(self, variant_id: str) -> Mapping[str, str]:
        return {"variant.name": self._variant_name}

    def set_layout(self, sheet_set_id: str) -> SetLayout:
        return self._layout

    def chainage_breaks(self, alignment_id: str) -> tuple[ChainageBreak, ...]:
        return self._breaks.get(alignment_id, ())

    def stage_order(self) -> tuple[str, ...]:
        return self._stages

    def plan_tracks(self) -> tuple[PlanTrack, ...]:
        return self._tracks

    def plan_corridors(self) -> tuple[PlanCorridor, ...]:
        return self._corridors

    def plan_junctions(self) -> tuple[PlanJunction, ...]:
        return self._junctions

    def plan_objects(self) -> tuple[PlanObject, ...]:
        return self._objects

    def plan_structures(self) -> tuple[PlanStructure, ...]:
        return self._structures

    def plan_terrain(self) -> PlanTerrain | None:
        return self._terrain

    def plan_cables(self) -> tuple[PlanCable, ...]:
        return () if self._cables is None else cable_drawings.plan_cables(self._cables)

    def wiring(self) -> WiringNetwork | None:
        return None if self._cables is None else cable_drawings.wiring_of(self._cables)

    def plan_context(self, kinds: tuple[str, ...], box: tuple[float, float, float, float]) -> tuple:
        return context_rings(self._context, kinds, box)

    def plan_basemap(
        self, box: tuple[float, float, float, float], width_px: int, height_px: int
    ) -> bytes | None:
        return basemap_png(self._imagery, box, width_px, height_px)

    def plan_imagery(
        self, source_id: str, box: tuple[float, float, float, float], width_px: int, height_px: int
    ) -> PlanImagery | None:
        return self._drawn_sources.imagery(source_id, box, width_px, height_px)

    def plan_records(
        self,
        source_id: str,
        box: tuple[float, float, float, float],
        layers: Collection[str] | None = None,
    ) -> PlanRecords | None:
        return self._drawn_sources.records(source_id, box, layers)

    def drawing_layers(self) -> tuple[tuple[str, str], ...]:
        return self._drawn_sources.drawing_layers()

    def section_track(self, alignment_id: str) -> SectionTrack | None:
        return self._sections.get(alignment_id)

    def profile_track(self, alignment_id: str) -> PlanTrack | None:
        return self._by_id.get(alignment_id)

    def profile_bands(self, alignment_id: str, s_from: float, s_to: float) -> Bands | None:
        track = self._by_id.get(alignment_id)
        if track is None:
            return None
        try:
            return compute_bands(track.alignment, track.evaluation, s_from, s_to, self._ground)
        except ValueError:
            return None

    def profile_ground(self, alignment_id: str, stations: np.ndarray) -> np.ndarray | None:
        track = self._by_id.get(alignment_id)
        if track is None or self._ground is None:
            return None
        e, n, _across_e, _across_n, _rail = section_line(
            track.alignment, np.asarray(stations, dtype=np.float64)
        )
        return np.asarray(self._ground(e, n)[0], dtype=np.float64)

    def profile_structures(self, alignment_id: str) -> tuple[ProfileStructure, ...]:
        return self._profiles.get(alignment_id, ())

    # T-218 B: the network and platform members.
    def schematic_network(self, mode: str) -> SchematicNetwork | None:
        return self._networks.get(mode)

    def schematic_platforms(self) -> tuple[SchematicPlatform, ...]:
        return self._platforms

    # T-220: the set members.
    def crs_bounds(self) -> tuple[float, float, float, float] | None:
        if self._crs_bounds is None:
            self._crs_bounds = tracks_bounds(self._tracks)
        return self._crs_bounds

    def stage_names(self) -> Mapping[str, str]:
        return self._stage_names

    # T-284: the records of a table viewport (`drawing_tables`).
    def table_records(self, source: str, level: str) -> tuple[Mapping[str, Any], ...]:
        return self._tables.get((source, level), ())


BOUNDS_STEP_M: Final = 10.0
"""The station step of the track samples whose box is a view's CRS bounds."""


def tracks_bounds(tracks: tuple[PlanTrack, ...]) -> tuple[float, float, float, float] | None:
    """The box (E0, N0, E1, N1) of the tracks' centrelines, sampled every `BOUNDS_STEP_M` and at both ends;
    None without a track."""
    boxes = []
    for track in tracks:
        start, end = track.alignment.station_start, track.alignment.station_end
        count = max(2, int(np.ceil((end - start) / BOUNDS_STEP_M)) + 1)
        points = np.asarray(
            track.alignment.horizontal.point(np.linspace(start, end, count)), dtype=np.float64
        )
        boxes.append((*points.min(axis=0), *points.max(axis=0)))
    if not boxes:
        return None
    array = np.asarray(boxes, dtype=np.float64)
    return (
        float(array[:, 0].min()),
        float(array[:, 1].min()),
        float(array[:, 2].max()),
        float(array[:, 3].max()),
    )


def stage_names_of(project: ProjectState) -> dict[str, str]:
    return {stage.id: stage.name for stage in project.stages}


PLAN_CONTEXT_KINDS: Final = ("buildings", "vegetation", "water")
FALLBACK_TERRAIN_CELL_M: Final = 2.0
"""The contour grid's cell when no terrain source declares its resolution (T-133), in metres."""


def _item_of_hash(library: Library, item_hash: str) -> Item | None:
    record = library.record(item_hash)
    if record is None:
        return None
    definition = library.parsed(record)
    return definition if isinstance(definition, Item) else None


def plan_objects_of(project: ProjectState, variant_id: str) -> tuple[PlanObject, ...]:
    """The objects of a variant, posed by the placement scene: each one's plan position (the placement's
    origin), its heading (the pose's rotation about the vertical), its item's drawing member, and the convex
    hull of its instances' meshes in plan. An object with no pose (its track is missing) is left out."""
    rows = objects_of(project, variant_id)
    if not rows:
        return ()
    posed = scene(project, rows)
    library = Library(project)
    row_by_id = {row.id: (row, record) for row, record in rows}
    out: list[PlanObject] = []
    for index, row_id in enumerate(posed.ids):
        row, record = row_by_id[row_id]
        flat = posed.flats[index]
        world = posed.worlds[index]
        clouds: list[np.ndarray] = []
        for instance, matrix in zip(flat.instances, instance_matrices(flat, world), strict=True):
            item = _item_of_hash(library, instance.item_hash)
            if item is None:
                continue
            positions = mesh_arrays(item, instance.parameters).positions.astype(np.float64)
            homogeneous = np.hstack([positions, np.ones((len(positions), 1))])
            clouds.append((homogeneous @ matrix.T)[:, :2])
        points = np.vstack(clouds) if clouds else np.empty((0, 2))
        hull = convex_hull(points) if len(points) >= 3 else points
        drawing = flat.root.drawing if flat.root.drawing is not None else DrawingMember()
        out.append(
            PlanObject(
                id=row.id,
                lineage=row.lineage,
                status=row.status,
                stage=row.stage_id,
                position=(float(world[0, 3]), float(world[1, 3])),
                heading=float(np.arctan2(world[1, 0], world[0, 0])),
                drawing=drawing,
                outline=hull,
                name=record.name,
                item=flat.root.name,
                parameters={**flat.root.defaults(), **record.parameter_map()},
            )
        )
    return tuple(out)


def _rect_su(station: float, half_s: float, half_y: float, y: float = 0.0) -> np.ndarray:
    """A rectangle about (station, y) in the track's (s, y): half_s along the track, half_y across it, as the
    convex hull of its corners (the composer draws hulls of (s, y) point sets)."""
    corners = [
        (station + sa * half_s, sb * half_y if y == 0.0 else y + sb * half_y)
        for sa, sb in ((-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0))
    ]
    return np.array(corners, dtype=np.float64)


def _structure_parts(item: Placed, layout: Layout) -> list[PlanStructure]:
    """A shown structure's plan geometry in its track's (s, y): the deck edges, the tunnel edges and the wall
    line as polylines, and the piers and abutments as point sets whose hulls are drawn; a retaining wall and
    a noise wall also carry their footprint as `outline` (T-263). Culverts have no plan member."""
    family = item.entry.family
    base = {
        "id": item.row.id,
        "lineage": item.row.lineage,
        "status": item.row.status,
        "stage": item.row.stage_id,
        "track": item.alignment,
    }
    out: list[PlanStructure] = []
    if family.kind == BRIDGE:
        right, left = deck_extent(deck_of(family, item.params))
        soffit = np.array([s for s, _h in layout.soffit], dtype=np.float64)
        if len(soffit) >= 2:
            lines = tuple(np.column_stack([soffit, np.full(len(soffit), y)]) for y in (right, left))
            out.append(PlanStructure(kind="deck", lines=lines, parts=(), **base))
        parts: list[np.ndarray] = []
        for pier in layout.piers:
            if np.isfinite(pier.bottom_h):
                parts.append(_rect_su(pier.station, 0.5 * family.pier_width_m, 0.5 * family.pier_length_m))
        width, middle = left - right, 0.5 * (left + right)
        for face, sign in zip(layout.abutment_faces, (-1.0, 1.0), strict=False):
            if np.isfinite(face.bottom_h):
                centre = face.station + sign * 0.5 * ABUTMENT_THICKNESS_M
                parts.append(_rect_su(centre, 0.5 * ABUTMENT_THICKNESS_M, 0.5 * width, middle))
        if parts:
            out.append(PlanStructure(kind="pier", lines=(), parts=tuple(parts), **base))
    elif family.kind == TUNNEL and family.profile:
        crown = np.array([s for s, _h in layout.crown], dtype=np.float64)
        if len(crown) >= 2:
            across = lining_extent(family, item.params)  # T-269: the outer face of a lining's thickness
            lines = tuple(np.column_stack([crown, np.full(len(crown), y)]) for y in across)
            out.append(PlanStructure(kind="tunnel", lines=lines, parts=(), **base))
    elif family.kind == WALL and family.form == "retaining":
        rows = layout.wall
        if len(rows) >= 2:
            line = np.array([[row.station, row.offset] for row in rows], dtype=np.float64)
            outline = wall_outline(line, item.params)
            out.append(PlanStructure(kind="wall", lines=(line,), parts=(), outline=outline, **base))
    # T-257: a noise wall, a tunnel's portals, a cut-and-cover box and an underpass
    for kind, lines, parts in structure_plan_parts(family, item.params, item.alignment, layout):
        outline = wall_outline(lines[0], item.params) if kind == NOISE_WALL and lines else None
        out.append(PlanStructure(kind=kind, lines=lines, parts=parts, outline=outline, **base))
    return out


def wall_outline(face: np.ndarray, params: Mapping[str, float]) -> np.ndarray:
    """A wall's footprint in (s, y) (T-263): its face line and the same line `thickness_m` away on its
    `side` (left positive), as the wall's mesh is built, closed back along the face."""
    side = 1.0 if float(params.get("side", 1.0)) > 0 else -1.0
    back = np.asarray(face, dtype=np.float64) + np.array([0.0, side * float(params.get("thickness_m", 0.0))])
    return np.vstack([np.asarray(face, dtype=np.float64), back[::-1]])


def plan_structures_of(
    project: ProjectState, variant_id: str, heights: Any | None
) -> tuple[PlanStructure, ...]:
    """The shown structures of a variant, from their layouts: a bridge's deck edges (`deck`) and its piers and
    abutment faces (`pier`, as hulls of their plan rectangles), a tunnel's edges (`tunnel`), a wall's line
    and footprint (`wall`), and T-257's noise walls, portals and boxes. A culvert has no plan member yet and
    is left out."""
    out: list[PlanStructure] = []
    designs = sorted(
        (
            row
            for row in project.design.values()
            if row.kind == migrations.ALIGNMENT_DESIGN_KIND and row.variant_id == variant_id
        ),
        key=lambda row: row.id,
    )
    for design in designs:
        for item in placed_on(project, design.id, heights):
            layout = layout_of(item, heights)
            if layout is not None:
                out.extend(_structure_parts(item, layout))
    return tuple(out)


def profile_structures_of(
    project: ProjectState, alignment_ids: frozenset[str], heights: Heights | None
) -> dict[str, tuple[ProfileStructure, ...]]:
    """The bridge and tunnel spans on the designs a sheet's profile viewports name (T-217): a bridge's deck
    soffit and a tunnel's crown as (station, height), from their layouts."""
    found: dict[str, tuple[ProfileStructure, ...]] = {}
    for alignment_id in sorted(alignment_ids):
        spans: list[ProfileStructure] = []
        for item in placed_on(project, alignment_id, heights):
            kind = item.entry.family.kind
            if kind not in (BRIDGE, TUNNEL):
                continue
            layout = layout_of(item, heights)
            line = None if layout is None else (layout.soffit if kind == BRIDGE else layout.crown)
            if not line or len(line) < 2:
                continue
            spans.append(
                ProfileStructure(
                    id=item.row.id,
                    lineage=item.row.lineage,
                    status=item.row.status,
                    stage=item.row.stage_id,
                    kind=kind,
                    name=item.record.name,
                    s0=float(item.record.s_from),
                    s1=float(item.record.s_to),
                    line=np.asarray(line, dtype=np.float64),
                )
            )
        found[alignment_id] = tuple(spans)
    return found


def plan_terrain_of(project: ProjectState, terrain: Any) -> PlanTerrain | None:
    """The terrain of the plan's contours: the stack's heights and the finest declared source resolution (the
    fallback `FALLBACK_TERRAIN_CELL_M` where no source declares one). None when the project has no terrain."""
    stack = getattr(terrain, "stack", None)
    if stack is None:
        return None
    declared = [entry.resolution_m for entry in project.sources.values() if entry.resolution_m]
    cell = min(declared) if declared else FALLBACK_TERRAIN_CELL_M
    return PlanTerrain(heights=stack.heights, cell_m=float(cell))


def context_rings(
    index: ContextIndex | None, kinds: tuple[str, ...], box: tuple[float, float, float, float]
) -> tuple[tuple[str, np.ndarray], ...]:
    """The polygon rings (exterior and holes) of the context features of `kinds` whose extent meets `box`,
    from the tile index of the project's context (T-150). Lines and points are not drawn as outlines."""
    if index is None:
        return ()
    out: list[tuple[str, np.ndarray]] = []
    for (kind, _tx, _ty), tile in index.tiles.items():
        if kind not in kinds:
            continue
        for item in tile.items(SourceKind(kind)):
            feature = item.feature
            if feature.geometry != GeometryType.POLYGON or len(feature.coords) == 0:
                continue
            low, high = feature.coords.min(axis=0), feature.coords.max(axis=0)
            if high[0] < box[0] or low[0] > box[2] or high[1] < box[1] or low[1] > box[3]:
                continue
            starts = [int(s) for s in feature.parts] + [len(feature.coords)]
            for first, last in zip(starts[:-1], starts[1:], strict=True):
                ring = feature.coords[first:last]
                if len(ring) >= 3:
                    out.append((kind, ring))
    return tuple(out)


def plan_members(
    project: ProjectState, variant_id: str
) -> tuple[tuple[PlanTrack, ...], tuple[PlanCorridor, ...], tuple[PlanJunction, ...]]:
    """The tracks of a variant with their kernel alignments, the corridors built on them, and the variant's
    own solved junctions (T-216 A, T-250). A design that cannot be evaluated is left out; a junction that does
    not solve is too."""
    from coypu_design.junctions.solve import JunctionInfeasible
    from coypu_server import junction_core

    tracks: list[PlanTrack] = []
    corridors: list[PlanCorridor] = []
    for _row_id, row in sorted(project.design.items()):
        if row.kind != migrations.ALIGNMENT_DESIGN_KIND or row.variant_id != variant_id:
            continue
        entry = project.design_entry(row.id)
        if entry is None:
            continue
        try:
            evaluation = evaluation_of(project.evaluations, row.id, entry.design)
        except Infeasible:
            continue
        tracks.append(
            PlanTrack(
                id=row.id,
                lineage=entry.lineage,
                status=entry.status,
                stage=row.stage_id,
                alignment=evaluation.alignment,
                gauge_mm=float(entry.design.gauge_mm),
                evaluation=evaluation,
                name=entry.design.name,
            )
        )
        build = project.corridors.get(row.id)
        if build is not None:
            corridors.append(
                PlanCorridor(
                    id=row.id,
                    lineage=entry.lineage,
                    status=entry.status,
                    stage=row.stage_id,
                    sections=tuple(build.corridor.sections),
                )
            )
    junctions: list[PlanJunction] = []
    for junction_id, (row, record) in sorted(junction_core.rows(project, variant_id).items()):
        try:
            solved = junction_core.solve_record(project, junction_id, record)
        except (JunctionInfeasible, ProtocolError):
            continue
        junctions.append(
            PlanJunction(
                id=junction_id,
                lineage=row.lineage,
                status=row.status,
                stage=row.stage_id,
                main=solved.main,
                components=solved.solution.components,
            )
        )
    return tuple(tracks), tuple(corridors), tuple(junctions)


def _breaks_of(project: ProjectState, alignment_ids: frozenset[str]) -> dict[str, tuple[ChainageBreak, ...]]:
    found: dict[str, tuple[ChainageBreak, ...]] = {}
    for alignment_id in sorted(alignment_ids):
        entry = project.design_entry(alignment_id)
        held = project.alignments.get(alignment_id)
        if entry is not None:
            found[alignment_id] = tuple(entry.design.chainage_breaks)
        elif held is not None:  # an import shows the station equations of its file (T-309)
            found[alignment_id] = held.chainage_breaks
    return found


TARGET_MISSING: Final = "drawing.target_missing"


def issue_message(issue: model.DrawingIssue) -> str:
    """The English of a drawing issue (ADR 0019 §2, T-254): its key's template in the drawing keys' table,
    filled with its raw arguments. Every key an issue carries has a row there; a missing one is an error."""
    return render(DRAWING_MESSAGES, issue.key, issue.args)


SECTION_VIEW: Final = "cross_section"
DETAIL_VIEW: Final = "detail"
SCHEMATIC_VIEW: Final = "schematic"
DEFAULT_SCHEMATIC_MODE: Final = "heavy_rail"
PLATFORM_SLOT: Final = "platform@"


@dataclass(frozen=True, eq=False)
class Prepared:
    """A composition's inputs as values: the sheet, its set's view, its definitions and the keys it is
    cached by."""

    sheet_id: str
    key: CompositionKey
    sheet: model.Sheet
    view: SnapshotView
    definitions: SheetDefinitions
    variant_id: str
    missing: tuple[model.DrawingIssue, ...] = ()
    set_legend: model.LegendEntries | None = None
    """The legend entries of the other sheets of the set, for a set-scoped legend (T-258)."""


GROUND_KINDS: Final = ("plan", "profile")
"""The viewport kinds whose content reads the terrain: a plan (and its context) and a profile (T-217)."""


def _base_of(viewport: sheet_rows.ViewportRecord) -> str:
    """The kind whose composer draws a viewport: its own, or a detail's base (T-218 B)."""
    if viewport.kind != DETAIL_VIEW:
        return viewport.kind
    return detail_options(viewport_model(viewport)).base


def plan_on_sheet(project: ProjectState, sheet_id: str) -> bool:
    """Whether a sheet has a viewport whose content reads the terrain, a plan (a plan detail included) or a
    profile (the handler awaits the terrain and the context before `prepare` then)."""
    found = sheet_of_row(project, sheet_id)
    return found is not None and any(_base_of(viewport) in GROUND_KINDS for viewport in found[1].viewports)


def _profile_designs(record: SheetRecord) -> frozenset[str]:
    return frozenset(
        design
        for viewport in record.viewports
        if viewport.kind == "profile" and (design := target_design(viewport.target)) is not None
    )


# --- the cross-section members (T-218 A) ---


def sections_on_sheet(project: ProjectState, sheet_id: str) -> bool:
    """Whether a sheet has a cross-section viewport (a section detail included), whose sections read the
    terrain (the handler awaits it before `prepare` then)."""
    found = sheet_of_row(project, sheet_id)
    return found is not None and any(_base_of(viewport) == SECTION_VIEW for viewport in found[1].viewports)


def _section_structures(
    project: ProjectState, design_id: str, variant_id: str, heights: Any | None = None
) -> tuple[SectionStructure, ...]:
    """The shown structures on a design: each one's kind (its family's, `model` for an imported model), name,
    range and cleared range, and the outline of one the sections draw (T-257)."""
    from coypu_design.structures.earthworks import cleared_range
    from coypu_server.structure_scene import is_shown, placed, structures_of

    out: list[SectionStructure] = []
    for row, record in structures_of(project, design_id, variant_id):
        if not is_shown(record):
            continue
        both = placed(project, record)
        kind, cleared, outline, deck_top = "model", None, None, None
        if both is not None:
            entry, params = both
            kind = str(entry.family.kind)
            cleared = cleared_range(entry.family, params, record.s_from, record.s_to)
            outline = _section_outline(project, row, record, heights)
            deck_top = _deck_top(project, record, entry.family, params)
        out.append(
            SectionStructure(
                id=row.id,
                kind=kind,
                name=record.name,
                station_from=float(record.s_from),
                station_to=float(record.s_to),
                cleared=cleared,
                outline=outline,
                deck_top=deck_top,
            )
        )
    return tuple(out)


def _section_cables(project: ProjectState, design_id: str, variant_id: str, heights: Any | None):
    """What a section of the design draws of the cables (T-282); None when no route is on it or near it."""
    if not routes_of(project, variant_id):
        return None
    network = network_of(project, heights, variant_id, also=(design_id,))
    return cable_drawings.section_of(network, design_id)


def _deck_top(project: ProjectState, record: Any, family: Any, params: dict[str, float]):
    """A bridge's deck top by station, where it removes the earthworks (T-269, `deck_top_at`); None for
    another structure."""
    from functools import partial

    from coypu_design.structures.outline import deck_top_at

    alignment = alignment_of(project, record.alignment_id)
    if family.kind != "bridge" or alignment is None:
        return None
    return partial(deck_top_at, family, dict(params), alignment, record.s_from, record.s_to)


def _section_outline(project: ProjectState, row: Any, record: Any, heights: Any | None):
    """The outline a cross-section draws of a structure (T-257, `coypu_design.structures.outline`), laid out
    now, on the event loop; None for a structure the sections do not draw or that is not laid out."""
    from functools import partial

    from coypu_design.structures.outline import draws_in_section, section_outline
    from coypu_server.structure_views import placed_one

    item = placed_one(project, row, record, heights)
    if item is None or not draws_in_section(item.entry.family, item.params):
        return None
    layout = layout_of(item, heights)
    if layout is None:
        return None
    return partial(section_outline, item.entry.family, dict(item.params), layout)


def section_tracks_of(
    project: ProjectState, variant_id: str, record: SheetRecord, heights: Any | None
) -> dict[str, SectionTrack]:
    """The corridors the sheet's cross-section viewports name, by design id (T-218 A): each design's corridor
    design on the ground `heights` (the bare ground of the terrain stack), its structures, and the sections of
    its sweep when the sweep is current (`sections.current`); a cold or stale sweep gives none, and the
    composer evaluates its stations. A design with no sections, or whose regions cannot be swept, is left
    out."""
    ids = sorted(
        {
            viewport.target.alignment_id
            for viewport in record.viewports
            if _base_of(viewport) == SECTION_VIEW
            and isinstance(viewport.target, (sheet_rows.RangeTarget, sheet_rows.StationsTarget))
        }
    )
    found: dict[str, SectionTrack] = {}
    for design_id in ids:
        track = section_track_of(project, variant_id, design_id, heights)
        if track is not None:
            found[design_id] = track
    return found


def section_track_of(
    project: ProjectState, variant_id: str, design_id: str, heights: Any | None
) -> SectionTrack | None:
    """One design's section track (see `section_tracks_of`); None when the variant does not hold it, it has
    no sections, or its regions cannot be swept."""
    from coypu_server import sections as corridor_sections

    entry = project.design_entry(design_id)
    if entry is None or entry.row.variant_id != variant_id or not entry.section_regions:
        return None
    try:
        design = corridor_sections.corridor_design(project, entry, heights)
    except (ProtocolError, Infeasible):
        return None
    build = corridor_sections.current(project, design_id, variant_id)
    return SectionTrack(
        id=design_id,
        lineage=entry.lineage,
        status=entry.status,
        stage=entry.row.stage_id,
        design=design,
        structures=_section_structures(project, design_id, variant_id, heights),
        cables=_section_cables(project, design_id, variant_id, heights),
        cached=() if build is None else tuple(build.corridor.sections),
    )


# --- the network and platform members (T-218 B) ---


def _schematic_modes(record: SheetRecord) -> tuple[str, ...]:
    modes = {
        str(viewport.options.get("mode") or DEFAULT_SCHEMATIC_MODE)
        for viewport in record.viewports
        if viewport.kind == SCHEMATIC_VIEW
    }
    return tuple(sorted(modes))


def _network_values(project: ProjectState, mode: str, variant_id: str) -> SchematicNetwork | None:
    """The derived network of `variant_id` in `mode` (`network.get`'s, from its cache, which is keyed by the
    variant) as values; None for a mode the network refuses."""
    from coypu_server import junction_core
    from coypu_server.junction_views import network_of

    try:
        derived = network_of(project, mode, variant_id)
    except ProtocolError:
        return None
    tracks = []
    for design_id in sorted(derived.alignments):
        entry = project.design_entry(design_id)
        tracks.append(
            NetworkTrack(
                id=design_id,
                lineage=design_id if entry is None else entry.lineage,
                name="" if entry is None else entry.design.name,
                alignment=derived.alignments[design_id],
                breaks=() if entry is None else tuple(entry.design.chainage_breaks),
            )
        )
    nodes = []
    named: set[str] = set()
    for node in derived.network.nodes:
        junction = None if node.junction is None else node.junction.properties.get("junction")
        if junction is not None:
            named.add(str(junction))
        nodes.append(
            NetworkNode(
                id=node.id,
                kind="" if node.junction is None else str(node.junction.kind),
                position=(float(node.position[0]), float(node.position[1])),
                junction=None if junction is None else str(junction),
            )
        )
    links = tuple(
        NetworkLink(link.id, link.alignment_id, link.start_node, link.end_node, link.s_start, link.s_end)
        for link in derived.network.links
    )
    junctions = tuple(
        NetworkJunction(junction_id, record.placement.main, float(record.placement.station))
        for junction_id, (_row, record) in sorted(junction_core.rows(project, variant_id).items())
        if junction_id in named
    )
    return SchematicNetwork(mode, tuple(tracks), tuple(nodes), links, junctions)


def schematic_networks_of(
    project: ProjectState, variant_id: str, record: SheetRecord
) -> dict[str, SchematicNetwork | None]:
    """The networks the sheet's schematic viewports name, by mode, each derived on the designs and junctions
    of the sheet's own variant (T-250, F220)."""
    return {mode: _network_values(project, mode, variant_id) for mode in _schematic_modes(record)}


def schematic_platforms_of(project: ProjectState, variant_id: str) -> tuple[SchematicPlatform, ...]:
    """The platforms of a variant (T-197): the objects of a platform rule's `platform@` slots, anchored on a
    track, with the station range their section covers and their side (the side of their anchor's offset). A
    platform is named by its object, else by its generator."""
    from coypu_design.systems import platform as platforms
    from coypu_model.anchor import LrsAnchor
    from coypu_server.placement_scene import generators_of

    generators = {row.id: record.name for row, record in generators_of(project, variant_id)}
    found = []
    for row, record in objects_of(project, variant_id):
        placement = record.placement
        if record.slot is None or not record.slot.startswith(PLATFORM_SLOT):
            continue
        length = record.parameter_map().get("length")
        if not isinstance(placement, LrsAnchor) or length is None:
            continue
        s_from, s_to = platforms.extent(placement, float(length))
        name = record.name or generators.get(record.generator or "", "")
        found.append(
            SchematicPlatform(
                id=row.id,
                name=name,
                track=placement.alignment_id,
                s_from=float(s_from),
                s_to=float(s_to),
                side="left" if placement.y > 0.0 else "right",
            )
        )
    return tuple(found)


def _sheet_and_layout(project: ProjectState, sheet_id: str) -> tuple[DesignRow, SheetRecord, SetLayout]:
    found = sheet_of_row(project, sheet_id)
    if found is None:
        raise _refuse(ErrorCode.NOT_FOUND, "sheet.unknown_sheet", id=sheet_id)
    row, record = found
    set_row = project.design.get(record.sheet_set)
    if set_row is None or set_row.kind != SET_KIND or set_row.variant_id != row.variant_id:
        raise _refuse(ErrorCode.NOT_FOUND, "sheet.unknown_set", id=record.sheet_set)
    set_record = sheet_rows.sheet_set_of(set_row.data)
    return row, record, set_layout(project, set_row, set_record)


def composition_key_of(project: ProjectState, sheet_id: str) -> CompositionKey:
    """The key a sheet's composition is cached by now, read without preparing its content (`drawing.pick`
    reads the cache with it)."""
    row, record, layout = _sheet_and_layout(project, sheet_id)
    return composition_key(
        row, record, layout, sheet_content(project, row, record, content_key(project, row.variant_id))
    )


def prepare(
    project: ProjectState,
    sheet_id: str,
    *,
    terrain: Any | None = None,
    context: ContextIndex | None = None,
) -> Prepared:
    """Reads a sheet and everything it is composed from, on the event loop (ADR 0003). `terrain` is the
    terrain cache and `context` the context tile index, both awaited by the handler for a sheet with a plan
    viewport; the plan's objects, structures, terrain, context outlines and base map are read here from the
    session's values."""
    row, record, layout = _sheet_and_layout(project, sheet_id)
    content = sheet_content(project, row, record, content_key(project, row.variant_id))
    definitions = SheetDefinitions(project.definitions)
    for kind, digest in ((TEMPLATE_DEFINITION, record.template), (STYLE_DEFINITION, record.style)):
        if not definitions.has(kind, digest):
            raise _refuse(ErrorCode.NOT_FOUND, "drawing.definition_unknown", ref=digest)
    tracks, corridors, junctions = plan_members(project, row.variant_id)
    stages = tuple(stage.id for stage in sorted(project.stages, key=lambda item: item.order))
    stack = getattr(terrain, "stack", None)
    ground = None if stack is None else (lambda e, n: stack.heights_and_source(e, n, bare_ground=True))
    known = known_ground(project, stack)  # T-317: what the structures and the sections stand on
    imagery = project.imagery_cache().tiles
    named = sheet_rows.alignment_ids(record)
    if lists_document(record):  # a table of the variant's objects shows the stations of every track
        named = named | frozenset(track.id for track in tracks)
    cables = network_of(project, known, row.variant_id) if routes_of(project, row.variant_id) else None
    named = sheet_rows.alignment_ids(record) | (frozenset() if cables is None else cables.named_tracks())
    view = SnapshotView(
        project.name,
        _variant_name(project, row.variant_id),
        layout,
        _breaks_of(project, named),
        tracks=tracks,
        corridors=corridors,
        junctions=junctions,
        stages=stages,
        objects=plan_objects_of(project, row.variant_id),
        structures=plan_structures_of(project, row.variant_id, known),
        terrain=plan_terrain_of(project, terrain),
        context=context,
        imagery=dict(imagery),
        sections=section_tracks_of(project, row.variant_id, record, known),
        ground=ground,
        profiles=profile_structures_of(project, _profile_designs(record), known),
        networks=schematic_networks_of(project, row.variant_id, record),
        platforms=schematic_platforms_of(project, row.variant_id)
        if any(viewport.kind == SCHEMATIC_VIEW for viewport in record.viewports)
        else (),
        stage_names=stage_names_of(project),
        drawn_sources=plan_sources.PlanSources(
            *plan_sources.held_sources(project, [viewport.options for viewport in record.viewports])
        ),
        tables=table_records(project, row.variant_id, record),
        cables=cables,
        height_system=_height_system(project),
    )
    key = composition_key(row, record, layout, content)
    return Prepared(
        sheet_id=row.id,
        key=key,
        sheet=sheet_model(row, record),
        view=view,
        definitions=definitions,
        variant_id=row.variant_id,
        missing=missing_targets(project, row.variant_id, record),
    )


def set_view(
    project: ProjectState, variant_id: str, alignment_id: str, *, terrain: Any | None = None
) -> SnapshotView:
    """What a set's plan reads (T-220, `coypu_drafting.sets.plan_set`), on the event loop: the variant's
    tracks, corridors, junctions, objects and platforms, the stages, the chainage breaks of `alignment_id`,
    and its section track on the bare ground of `terrain` (the handler awaits it)."""
    tracks, corridors, junctions = plan_members(project, variant_id)
    stages = tuple(stage.id for stage in sorted(project.stages, key=lambda item: item.order))
    stack = getattr(terrain, "stack", None)
    ground = None if stack is None else (lambda e, n: stack.heights_and_source(e, n, bare_ground=True))
    known = known_ground(project, stack)  # T-317: what the structures and the sections stand on
    section = section_track_of(project, variant_id, alignment_id, known)
    return SnapshotView(
        project.name,
        _variant_name(project, variant_id),
        SetLayout(sheet_set_id="", name="", fields={}, sheets=()),
        _breaks_of(project, frozenset({alignment_id})),
        tracks=tracks,
        corridors=corridors,
        junctions=junctions,
        stages=stages,
        objects=plan_objects_of(project, variant_id),
        sections={} if section is None else {alignment_id: section},
        ground=ground,
        platforms=schematic_platforms_of(project, variant_id),
        stage_names=stage_names_of(project),
    )


def _design_held(project: ProjectState, variant_id: str, design_id: str) -> bool:
    entry = project.design_entry(design_id)
    return entry is not None and entry.row.variant_id == variant_id


def missing_targets(
    project: ProjectState, variant_id: str, record: SheetRecord
) -> tuple[model.DrawingIssue, ...]:
    """One `drawing.target_missing` for each design a viewport names (its target's alignment, an anchor's
    track) that the variant no longer holds. The row keeps the id; the composition runs (contract 14)."""
    issues = []
    for viewport in record.viewports:
        target = target_design(viewport.target)
        names = [] if target is None else [target]
        names += [
            anchor.track_id
            for dimension in viewport.dimensions
            for anchor in dimension.points
            if isinstance(anchor, sheet_rows.TrackAnchor)
        ]
        for design_id in dict.fromkeys(names):
            if not _design_held(project, variant_id, design_id):
                issues.append(
                    model.DrawingIssue(
                        TARGET_MISSING,
                        {"id": design_id, "viewport": viewport.id},
                        viewport.id,
                    )
                )
    return tuple(issues)


def target_design(target: sheet_rows.TargetRecord) -> str | None:
    if isinstance(target, (sheet_rows.RangeTarget, sheet_rows.StationsTarget)):
        return target.alignment_id
    return None


def _variant_name(project: ProjectState, variant_id: str) -> str:
    for variant in project.variants:
        if variant.id == variant_id:
            return variant.name
    return ""


def sheet_of_row(project: ProjectState, sheet_id: str) -> tuple[DesignRow, SheetRecord] | None:
    """The sheet with this id and its record; None when no sheet has the id."""
    row = project.design.get(sheet_id)
    if row is None or row.kind != SHEET_KIND:
        return None
    return row, sheet_rows.sheet_of(row.data)


def sheet_set_row(project: ProjectState, set_id: str, variant_id: str) -> DesignRow | None:
    row = project.design.get(set_id)
    if row is None or row.kind != SET_KIND or row.variant_id != variant_id:
        return None
    return row

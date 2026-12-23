"""The `sheet_set` and `sheet` design rows (T-215 B, ADR 0023 §2, contract 14).

A sheet set and a sheet are design rows of a variant: `entity` rows with a variant, a lineage and the status
`new`. Their `data` is canonical JSON (sorted keys, no NaN), so the same record always gives the same bytes
and an undo restores a row byte for byte. This module stores and checks that JSON shape. It never imports
`coypu_drafting`: the server converts a row to the drafting types (ADR 0012's table).

A sheet names its set (`sheet_set`, the set's id in the same variant), its position (0 for the first sheet of
the set), its number and title, the SHA-256 of its `sheet/1` template and of its `drawing_style/1` style (both
embedded in the `definition` table), its title-block field values, its revision rows and its viewports. A
viewport names its target and orientation, and the designs it refers to by id: an alignment's `track_id`, a
target's `alignment_id`. A variant copy remaps those ids to the copy's designs (`design_tables.copy_id`), as a
structure does (T-195).

The definition kinds a sheet names (`sheet`, `drawing_style` and `drawing_set`) are `DEFINITION_KINDS`; the
document holds them with the other definitions (`coypub.DOCUMENT_DEFINITION_KINDS`).
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any, Final

from coypu_document import design_tables
from coypu_document.design_tables import DesignRow, DesignTable
from coypu_document.message_keys import MESSAGES
from coypu_kernel.messages import MessageError, keyed

SHEET_SET_KIND: Final = "sheet_set"
SHEET_KIND: Final = "sheet"
SHEET_KINDS: Final = frozenset({SHEET_SET_KIND, SHEET_KIND})
DEFINITION_KINDS: Final = frozenset({"sheet", "drawing_style", "drawing_set"})
"""The `definition` kinds the sheets name: a `sheet/1` template, a `drawing_style/1` style and a
`drawing_set/1`
(T-220 loads the last one)."""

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
STATUSES: Final = ("existing", "new", "modified", "to_be_removed")
STAGE_MODES: Final = ("only", "up_to")
DIMENSION_KINDS: Final = (
    "linear_horizontal",
    "linear_vertical",
    "linear_aligned",
    "radius",
    "angle",
    "offset",
    "station",
)
ORIENTATIONS: Final = ("along_alignment", "north_up")
MAX_NAME_CHARS: Final = 200
MAX_TITLE_CHARS: Final = 200
MAX_FIELDS: Final = 64
MAX_FIELD_CHARS: Final = 500
MAX_REVISIONS: Final = 256
MAX_VIEWPORTS: Final = 256
MAX_DIMENSIONS: Final = 256
MAX_LABEL_OVERRIDES: Final = 1024
MARK_KINDS: Final = ("cloud", "callout", "note")
MARK_SHAPES: Final = ("rect", "circle")
MAX_MARKS: Final = 256
MAX_MARK_CHARS: Final = 500
MAX_MARK_MM: Final = 10_000.0
MAX_LAYER_PATTERNS: Final = 64
MAX_STATIONS: Final = 10000
MAX_NUMBER: Final = 1_000_000
MAX_SCALE_N: Final = 1_000_000
ROW_LIMIT_CHARS: Final = 1_000_000
"""A sheet row's JSON, at most this long (a viewport of a few hundred dimensions is far below it)."""


class SheetRowError(ValueError):
    """A sheet row's data is not a sheet record. `message` is the keyed sentence (ADR 0019)."""

    def __init__(self, error: MessageError) -> None:
        super().__init__(str(error))
        self.error = error
        self.key = error.key
        self.message_args = dict(error.message_args)


def _refuse(what: str) -> SheetRowError:
    return SheetRowError(keyed(MESSAGES, "sheet.row_shape", what=what))


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


# --- records -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SheetSetRecord:
    """A sheet set: its name and its user fields (the title block's set fields)."""

    name: str
    fields: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class RevisionRecord:
    """A revision row of a sheet. `date` is an ISO date (YYYY-MM-DD)."""

    rev: str
    date: str
    description: str
    by: str


@dataclass(frozen=True)
class RangeTarget:
    alignment_id: str
    s_from: float
    s_to: float


@dataclass(frozen=True)
class BoxTarget:
    e0: float
    n0: float
    e1: float
    n1: float


@dataclass(frozen=True)
class StationsTarget:
    alignment_id: str
    stations: tuple[float, ...]


@dataclass(frozen=True)
class NoTarget:
    pass


TargetRecord = RangeTarget | BoxTarget | StationsTarget | NoTarget
Orientation = str | float
"""`along_alignment`, `north_up`, or an angle in degrees."""


@dataclass(frozen=True)
class StageRecord:
    stage_id: str
    mode: str


@dataclass(frozen=True)
class TrackAnchor:
    track_id: str
    s: float
    y: float
    h: float | None = None


@dataclass(frozen=True)
class WorldAnchor:
    e: float
    n: float
    h: float | None = None


AnchorRecord = TrackAnchor | WorldAnchor


@dataclass(frozen=True)
class DimensionRecord:
    id: str
    kind: str
    points: tuple[AnchorRecord, ...]
    offset_mm: float
    text: str | None = None


@dataclass(frozen=True)
class LabelOverrideRecord:
    offset_mm: tuple[float, float] | None = None
    rotation_rad: float | None = None
    hidden: bool = False


@dataclass(frozen=True)
class ViewportRecord:
    """A viewport of a sheet (contract 2). `rect` is (x, y, w, h) in paper millimetres."""

    id: str
    kind: str
    rect: tuple[float, float, float, float]
    scale_n: int
    vertical_n: int | None
    target: TargetRecord
    orientation: Orientation
    layers: tuple[str, ...] = ()
    statuses: tuple[str, ...] = ()
    stage: StageRecord | None = None
    dimensions: tuple[DimensionRecord, ...] = ()
    label_overrides: tuple[tuple[str, LabelOverrideRecord], ...] = ()
    options: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class MarkRecord:
    """A mark drawn on the sheet itself, in paper millimetres (T-284, contract 4): a revision `cloud`, a
    detail `callout` or a `note`. `rect` (x, y, width, height) is what a cloud or a callout encloses, `point`
    what a note's leader points at, and `at` where the text stands. `text` is the cloud's revision, the
    callout's name or the note. A callout names a sheet (`target_sheet`) and a viewport of it."""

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
class SheetRecord:
    """A sheet (contract 14). `position` is the sheet's place in its set, from 0. `next_viewport` is the
    number the next viewport takes, so an id is never reused within the sheet. `marks` are written only when
    there are some, so the text of a sheet without them is as it was before T-284."""

    sheet_set: str
    position: int
    number: int
    title: str
    template: str
    style: str
    fields: dict[str, str] = field(default_factory=dict)
    revisions: tuple[RevisionRecord, ...] = ()
    viewports: tuple[ViewportRecord, ...] = ()
    next_viewport: int = 1
    marks: tuple[MarkRecord, ...] = ()

    def viewport(self, viewport_id: str) -> ViewportRecord | None:
        for viewport in self.viewports:
            if viewport.id == viewport_id:
                return viewport
        return None


# --- JSON <-> records ----------------------------------------------------------------------------


def _object(value: Any, what: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise _refuse(f"{what} is not a record")
    return value


def _list(value: Any, what: str, limit: int) -> list[Any]:
    if not isinstance(value, list):
        raise _refuse(f"{what} is not a list")
    if len(value) > limit:
        raise _refuse(f"{what} holds more than {limit} items")
    return value


def _text(value: Any, what: str, limit: int | None = None) -> str:
    if not isinstance(value, str):
        raise _refuse(f"{what} is not text")
    if limit is not None and len(value) > limit:
        raise _refuse(f"{what} is longer than {limit} characters")
    return value


def _number(value: Any, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise _refuse(f"{what} is not a finite number")
    return float(value)


def _optional_number(value: Any, what: str) -> float | None:
    return None if value is None else _number(value, what)


def _integer(value: Any, what: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _refuse(f"{what} is not an integer")
    if not low <= value <= high:
        raise _refuse(f"{what} is outside {low} to {high}")
    return value


def _flag(value: Any, what: str) -> bool:
    if not isinstance(value, bool):
        raise _refuse(f"{what} is not true or false")
    return value


def _choice(value: Any, what: str, allowed: tuple[str, ...]) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise _refuse(f"{what} is not one of {', '.join(allowed)}")
    return value


def _strings(value: Any, what: str, limit: int) -> tuple[str, ...]:
    return tuple(_text(item, what, MAX_LAYER_PATTERNS) for item in _list(value, what, limit))


def _fields(value: Any, what: str) -> dict[str, str]:
    raw = _object(value, what)
    if len(raw) > MAX_FIELDS:
        raise _refuse(f"{what} holds more than {MAX_FIELDS} fields")
    return {_text(key, what, 64): _text(item, what, MAX_FIELD_CHARS) for key, item in sorted(raw.items())}


def sheet_set_text(record: SheetSetRecord) -> str:
    return canonical({"name": record.name, "fields": dict(sorted(record.fields.items()))})


def sheet_set_of(text: str) -> SheetSetRecord:
    value = _loads(text)
    raw = _object(value, "the sheet set")
    return SheetSetRecord(
        name=_text(raw.get("name"), "the name", MAX_NAME_CHARS),
        fields=_fields(raw.get("fields", {}), "the fields"),
    )


def _target_json(target: TargetRecord) -> dict[str, Any]:
    if isinstance(target, RangeTarget):
        return {
            "kind": "alignment_range",
            "alignment_id": target.alignment_id,
            "s_from": target.s_from,
            "s_to": target.s_to,
        }
    if isinstance(target, BoxTarget):
        return {"kind": "world_box", "e0": target.e0, "n0": target.n0, "e1": target.e1, "n1": target.n1}
    if isinstance(target, StationsTarget):
        return {"kind": "stations", "alignment_id": target.alignment_id, "stations": list(target.stations)}
    return {"kind": "none"}


def _target_of(raw: Any) -> TargetRecord:
    value = _object(raw, "the target")
    kind = _text(value.get("kind"), "the target's kind")
    if kind == "alignment_range":
        return RangeTarget(
            _text(value.get("alignment_id"), "the target's alignment"),
            _number(value.get("s_from"), "the target's s_from"),
            _number(value.get("s_to"), "the target's s_to"),
        )
    if kind == "world_box":
        return BoxTarget(
            _number(value.get("e0"), "e0"),
            _number(value.get("n0"), "n0"),
            _number(value.get("e1"), "e1"),
            _number(value.get("n1"), "n1"),
        )
    if kind == "stations":
        stations = _list(value.get("stations"), "the stations", MAX_STATIONS)
        return StationsTarget(
            _text(value.get("alignment_id"), "the target's alignment"),
            tuple(_number(item, "a station") for item in stations),
        )
    if kind == "none":
        return NoTarget()
    raise _refuse(f"the target's kind '{kind}' is not known")


def _anchor_json(anchor: AnchorRecord) -> dict[str, Any]:
    if isinstance(anchor, TrackAnchor):
        return {"kind": "track", "track_id": anchor.track_id, "s": anchor.s, "y": anchor.y, "h": anchor.h}
    return {"kind": "world", "e": anchor.e, "n": anchor.n, "h": anchor.h}


def _anchor_of(raw: Any) -> AnchorRecord:
    value = _object(raw, "an anchor")
    kind = _text(value.get("kind"), "an anchor's kind")
    if kind == "track":
        return TrackAnchor(
            _text(value.get("track_id"), "the anchor's track"),
            _number(value.get("s"), "s"),
            _number(value.get("y"), "y"),
            _optional_number(value.get("h"), "h"),
        )
    if kind == "world":
        return WorldAnchor(
            _number(value.get("e"), "e"), _number(value.get("n"), "n"), _optional_number(value.get("h"), "h")
        )
    raise _refuse(f"the anchor's kind '{kind}' is not known")


def _dimension_json(dimension: DimensionRecord) -> dict[str, Any]:
    return {
        "id": dimension.id,
        "kind": dimension.kind,
        "points": [_anchor_json(point) for point in dimension.points],
        "offset_mm": dimension.offset_mm,
        "text": dimension.text,
    }


def _dimension_of(raw: Any) -> DimensionRecord:
    value = _object(raw, "a dimension")
    points = _list(value.get("points"), "the dimension's points", 16)
    if not points:
        raise _refuse("a dimension has no points")
    return DimensionRecord(
        id=_text(value.get("id"), "the dimension's id", 64),
        kind=_choice(value.get("kind"), "the dimension's kind", DIMENSION_KINDS),
        points=tuple(_anchor_of(point) for point in points),
        offset_mm=_number(value.get("offset_mm"), "offset_mm"),
        text=None if value.get("text") is None else _text(value.get("text"), "the dimension's text", 200),
    )


def _override_json(override: LabelOverrideRecord) -> dict[str, Any]:
    offset = None if override.offset_mm is None else list(override.offset_mm)
    return {"offset_mm": offset, "rotation_rad": override.rotation_rad, "hidden": override.hidden}


def _override_of(raw: Any) -> LabelOverrideRecord:
    value = _object(raw, "a label override")
    offset = value.get("offset_mm")
    if offset is not None:
        pair = _list(offset, "the offset", 2)
        if len(pair) != 2:
            raise _refuse("the offset is not two numbers")
        offset = (_number(pair[0], "the offset"), _number(pair[1], "the offset"))
    return LabelOverrideRecord(
        offset_mm=offset,
        rotation_rad=_optional_number(value.get("rotation_rad"), "the rotation"),
        hidden=_flag(value.get("hidden", False), "hidden"),
    )


def viewport_json(viewport: ViewportRecord) -> dict[str, Any]:
    """A viewport as the JSON object a sheet row holds."""

    orientation = (
        viewport.orientation if isinstance(viewport.orientation, str) else float(viewport.orientation)
    )
    return {
        "id": viewport.id,
        "kind": viewport.kind,
        "rect": list(viewport.rect),
        "scale_n": viewport.scale_n,
        "vertical_n": viewport.vertical_n,
        "target": _target_json(viewport.target),
        "orientation": orientation,
        "layers": list(viewport.layers),
        "statuses": list(viewport.statuses),
        "stage": None
        if viewport.stage is None
        else {"stage_id": viewport.stage.stage_id, "mode": viewport.stage.mode},
        "dimensions": [_dimension_json(dimension) for dimension in viewport.dimensions],
        "label_overrides": {key: _override_json(item) for key, item in viewport.label_overrides},
        "options": dict(viewport.options),
    }


def viewport_of(raw: Any) -> ViewportRecord:
    """A viewport from its JSON object, checked: a refusal is a `SheetRowError`."""

    value = _object(raw, "a viewport")
    rect = _list(value.get("rect"), "the rect", 4)
    if len(rect) != 4:
        raise _refuse("the rect is not four numbers")
    x, y, width, height = (_number(item, "the rect") for item in rect)
    if width <= 0.0 or height <= 0.0:
        raise _refuse("the rect has no area")
    scale_n = _integer(value.get("scale_n"), "scale_n", 1, MAX_SCALE_N)
    vertical = value.get("vertical_n")
    orientation_raw = value.get("orientation")
    if isinstance(orientation_raw, str):
        orientation: Orientation = _choice(orientation_raw, "the orientation", ORIENTATIONS)
    else:
        orientation = _number(orientation_raw, "the orientation")
    stage_raw = value.get("stage")
    stage = None
    if stage_raw is not None:
        stage_value = _object(stage_raw, "the stage")
        stage = StageRecord(
            _text(stage_value.get("stage_id"), "the stage"),
            _choice(stage_value.get("mode"), "the stage's mode", STAGE_MODES),
        )
    overrides_raw = _object(value.get("label_overrides", {}), "the label overrides")
    if len(overrides_raw) > MAX_LABEL_OVERRIDES:
        raise _refuse(f"the label overrides hold more than {MAX_LABEL_OVERRIDES} items")
    options = _object(value.get("options", {}), "the options")
    return ViewportRecord(
        id=_text(value.get("id"), "the viewport's id", 32),
        kind=_choice(value.get("kind"), "the viewport's kind", VIEW_KINDS),
        rect=(x, y, width, height),
        scale_n=scale_n,
        vertical_n=None if vertical is None else _integer(vertical, "vertical_n", 1, MAX_SCALE_N),
        target=_target_of(value.get("target")),
        orientation=orientation,
        layers=_strings(value.get("layers", []), "the layers", MAX_LAYER_PATTERNS),
        statuses=tuple(
            _choice(item, "a status", STATUSES)
            for item in _list(value.get("statuses", []), "the statuses", len(STATUSES))
        ),
        stage=stage,
        dimensions=tuple(
            _dimension_of(item)
            for item in _list(value.get("dimensions", []), "the dimensions", MAX_DIMENSIONS)
        ),
        label_overrides=tuple(
            (_text(key, "a label key", 64), _override_of(item)) for key, item in sorted(overrides_raw.items())
        ),
        options={_text(key, "an option", 64): _option(item) for key, item in sorted(options.items())},
    )


def _option(value: Any) -> Any:
    if value is None or isinstance(value, bool | str):
        return value
    if isinstance(value, int | float) and math.isfinite(value):
        return value
    raise _refuse("an option is not a number, text, true or false")


def mark_json(mark: MarkRecord) -> dict[str, Any]:
    return {
        "id": mark.id,
        "kind": mark.kind,
        "at": list(mark.at),
        "rect": None if mark.rect is None else list(mark.rect),
        "point": None if mark.point is None else list(mark.point),
        "text": mark.text,
        "shape": mark.shape,
        "target_sheet": mark.target_sheet,
        "target_viewport": mark.target_viewport,
    }


def _millimetres(value: Any, what: str, count: int) -> tuple[float, ...]:
    found = tuple(_number(item, what) for item in _list(value, what, count))
    if len(found) != count or any(abs(item) > MAX_MARK_MM for item in found):
        raise _refuse(what)
    return found


def marks_of(value: Any) -> tuple[MarkRecord, ...]:
    """The marks of a sheet from their JSON, checked: known kinds and shapes, one id each, and the geometry
    each kind needs."""
    out: list[MarkRecord] = []
    for item in _list(value, "the marks", MAX_MARKS):
        raw = _object(item, "a mark")
        kind = _choice(raw.get("kind"), "a mark's kind", MARK_KINDS)
        rect = raw.get("rect")
        point = raw.get("point")
        if kind == "note":
            rect = None
            point = _millimetres(point, "a note's point", 2)
        else:
            point = None
            rect = _millimetres(rect, "a mark's rectangle", 4)
            if rect[2] <= 0.0 or rect[3] <= 0.0:
                raise _refuse("a mark's rectangle")
        targets = [raw.get(key) for key in ("target_sheet", "target_viewport")]
        sheet, viewport = (None if name is None else _text(name, "a mark's target", 64) for name in targets)
        out.append(
            MarkRecord(
                id=_text(raw.get("id"), "a mark's id", 64),
                kind=kind,
                at=_millimetres(raw.get("at"), "a mark's text point", 2),
                rect=rect,
                point=point,
                text=_text(raw.get("text", ""), "a mark's text", MAX_MARK_CHARS),
                shape=_choice(raw.get("shape", MARK_SHAPES[0]), "a mark's shape", MARK_SHAPES),
                target_sheet=sheet if kind == "callout" else None,
                target_viewport=viewport if kind == "callout" else None,
            )
        )
    ids = [mark.id for mark in out]
    if len(set(ids)) != len(ids) or "" in ids:
        raise _refuse("two marks of the sheet have one id")
    return tuple(out)


def sheet_text(record: SheetRecord) -> str:
    raw = {
        "sheet_set": record.sheet_set,
        "position": record.position,
        "number": record.number,
        "title": record.title,
        "template": record.template,
        "style": record.style,
        "fields": dict(sorted(record.fields.items())),
        "revisions": [
            {"rev": row.rev, "date": row.date, "description": row.description, "by": row.by}
            for row in record.revisions
        ],
        "viewports": [viewport_json(viewport) for viewport in record.viewports],
        "next_viewport": record.next_viewport,
    }
    if record.marks:
        raw["marks"] = [mark_json(mark) for mark in record.marks]
    return canonical(raw)


def sheet_of(text: str) -> SheetRecord:
    value = _loads(text)
    raw = _object(value, "the sheet")
    revisions = tuple(
        RevisionRecord(
            _text(_object(row, "a revision").get("rev"), "a revision", 16),
            _text(row.get("date"), "a revision's date", 10),
            _text(row.get("description"), "a revision's description", 200),
            _text(row.get("by"), "a revision's author", 80),
        )
        for row in _list(raw.get("revisions", []), "the revisions", MAX_REVISIONS)
    )
    viewports = tuple(
        viewport_of(item) for item in _list(raw.get("viewports", []), "the viewports", MAX_VIEWPORTS)
    )
    ids = [viewport.id for viewport in viewports]
    if len(set(ids)) != len(ids):
        raise _refuse("two viewports of the sheet have one id")
    return SheetRecord(
        sheet_set=_text(raw.get("sheet_set"), "the sheet set", 64),
        position=_integer(raw.get("position"), "the position", 0, MAX_NUMBER),
        number=_integer(raw.get("number"), "the number", 1, MAX_NUMBER),
        title=_text(raw.get("title"), "the title", MAX_TITLE_CHARS),
        template=_text(raw.get("template"), "the template", 64),
        style=_text(raw.get("style"), "the style", 64),
        fields=_fields(raw.get("fields", {}), "the fields"),
        revisions=revisions,
        viewports=viewports,
        next_viewport=_integer(raw.get("next_viewport"), "next_viewport", 1, MAX_VIEWPORTS * 16),
        marks=marks_of(raw.get("marks", [])),
    )


def _loads(text: str) -> Any:
    if len(text) > ROW_LIMIT_CHARS:
        raise _refuse("the row is longer than its limit")
    try:
        return json.loads(text)
    except ValueError as exc:
        raise _refuse("the row is not JSON") from exc


# --- references ----------------------------------------------------------------------------------


def alignment_ids(record: SheetRecord) -> frozenset[str]:
    """The designs a sheet's viewports name: the alignment of each target and the track of each anchor."""
    found: set[str] = set()
    for viewport in record.viewports:
        target = viewport.target
        if isinstance(target, RangeTarget | StationsTarget):
            found.add(target.alignment_id)
        for dimension in viewport.dimensions:
            for point in dimension.points:
                if isinstance(point, TrackAnchor):
                    found.add(point.track_id)
    return frozenset(found)


def named_hashes(record: SheetRecord) -> frozenset[str]:
    """The definitions a sheet names in the `definition` table: its template and its style."""
    return frozenset({record.template, record.style})


def remap_record(record: SheetRecord, remap: Callable[[str], str]) -> SheetRecord:
    """The sheet with every design id it names passed through `remap`."""
    viewports = tuple(_remap_viewport(viewport, remap) for viewport in record.viewports)
    return replace(record, viewports=viewports)


def _remap_viewport(viewport: ViewportRecord, remap: Callable[[str], str]) -> ViewportRecord:
    target = viewport.target
    if isinstance(target, RangeTarget | StationsTarget):
        target = replace(target, alignment_id=remap(target.alignment_id))
    dimensions = tuple(
        replace(
            dimension,
            points=tuple(
                replace(point, track_id=remap(point.track_id)) if isinstance(point, TrackAnchor) else point
                for point in dimension.points
            ),
        )
        for dimension in viewport.dimensions
    )
    return replace(viewport, target=target, dimensions=dimensions)


def copy_sheet_set_row(row: DesignRow, new_id: str, variant_id: str) -> DesignRow:
    """The copy of a sheet set in another variant: the same data, with the copy's id and variant."""
    return replace(row, id=new_id, variant_id=variant_id)


def copy_sheet_row(row: DesignRow, new_id: str, variant_id: str) -> DesignRow:
    """The copy of a sheet in another variant: its set is the copy of that set, and each design its viewports
    name is the copy of that design, as the same variant copy makes them (`design_tables.copy_id`)."""
    record = sheet_of(row.data)
    marks = tuple(  # a callout of a copied sheet names the copy of its target (T-284)
        mark
        if mark.target_sheet is None
        else replace(mark, target_sheet=design_tables.copy_id(variant_id, mark.target_sheet))
        for mark in record.marks
    )
    moved = remap_record(
        replace(record, sheet_set=design_tables.copy_id(variant_id, record.sheet_set), marks=marks),
        lambda identity: design_tables.copy_id(variant_id, identity),
    )
    return replace(row, id=new_id, variant_id=variant_id, data=sheet_text(moved))


SHEET_SET_TABLE: Final = DesignTable(
    name="sheet_set",
    kinds=frozenset({SHEET_SET_KIND}),
    copy_row=copy_sheet_set_row,
    rows_of_variant=design_tables.entity_rows_of_kinds(frozenset({SHEET_SET_KIND})),
)
SHEET_TABLE: Final = DesignTable(
    name="sheet",
    kinds=frozenset({SHEET_KIND}),
    copy_row=copy_sheet_row,
    rows_of_variant=design_tables.entity_rows_of_kinds(frozenset({SHEET_KIND})),
)

for _table in (SHEET_SET_TABLE, SHEET_TABLE):
    if all(table.name != _table.name for table in design_tables.registered()):
        design_tables.register(_table)

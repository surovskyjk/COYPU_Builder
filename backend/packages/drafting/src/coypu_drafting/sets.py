"""Drawing sets (ADR 0023 §2; T-220, contracts 1 and 2): the `drawing_set/1` loader and `plan_set`.

**The file** (`schema: coypu/drawing_set/1`) names the set, its style (a built-in name or a hash), its
numbering `{prefix, start, digits}` and its `sheets`: a list of series, each with a `kind`, a `template` (a
built-in name or a hash), a `title` and the members of its kind (`SERIES_MEMBERS`). A title is a template over
`{set}`, `{from}`, `{to}`, `{stage}`, `{label}` and `{n}`. Every refusal is a `DrawingDefinitionError` with
its file, line and column and a `drawing_set.*` key.

**The plan** (`plan_set`) lays the series out over an alignment's station range, pure and deterministic. A
`SetPlan` holds the sheets in order, each with its number, title, template, style and viewports:
- plan strips cover `[s_from − extend_m, s_to + extend_m]` clamped to the alignment, abutting. Each strip is
  the longest range, found by bisection to `STRIP_TOLERANCE_M`, whose centreline and corridor band (the
  widest daylight extent of the alignment's corridor over the strip, plus `CORRIDOR_MARGIN_M`) lie in the
  drawing area at the scale, in the plan view's own frame (`plan_frame`, oriented along the alignment), with
  `overlap_m` of the frame left free at each end (`strip_fits`). With `per_stage` the strips are repeated
  once per stage of the variant, each viewport filtered `up_to` its stage;
- profile ranges abut over `[s_from, s_to]`, each as long as the profile area at the horizontal scale;
- cross-section stations are those the cross-section view takes for the range at `spacing_m` with `include`.
  One cell size (from the largest section) is written on every sheet of the series, and each sheet holds what
  its grid holds;
- a detail is made for each cluster of the selected objects (platforms or junctions) whose centre lies in
  the range; objects closer than `CLUSTER_M` form a cluster. The box is the cluster's bounds plus `margin_m`.
  A box larger than the drawing area at the series' scale takes the next preferred scale at which it fits
  (`drawing.detail_rescaled`, T-263); only when none does is it cut around its centre to the drawing area,
  with `drawing.detail_too_large`. Details are labelled A, B, C…
  in station order, and each names the plan strip that holds its centre as its parent (`PlannedSheet.parents`;
  the caller writes the parent's ids once the sheets have them);
- a cover (a legend over the drawing area, scoped to the whole set: T-258) and a schematic are one sheet
  each;
- an index (T-284) is one sheet: the list of the set's sheets on the left, the project data over the key plan
  on the right (`index_viewports`). It takes its own template, or where the list is too long for it the first
  one of the set that holds it (`index_layout`). All three parts read the set as it is, so the sheet keeps
  itself up to date. `with_index` adds one to a definition that has none, after its cover.

A series of any kind may give `notes` (T-258): a text of at most `MAX_NOTE_CHARS` characters over the title's
fields, which each of its sheets holds in a notes viewport in its template's `slots.notes`; a template with no
such slot gives `drawing.notes_no_slot` once per series, and its sheets have no notes.

`{n}` is the sheet's number as the numbering writes it (`D-001`); `{from}` and `{to}` are displayed chainages
in the style's format. The numbers run on from `first` when the caller gives it (another set of the project
already uses the prefix, T-263), else from the numbering's `start`.
"""

from __future__ import annotations

import hashlib
import math
import string
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Final, Protocol

import numpy as np

from coypu_design.alignment.chainage import displayed_station
from coypu_drafting.definitions import DrawingDefinitionError, DrawingStyle, SheetTemplate
from coypu_drafting.formats import BAND_ROWS, STATUSES, format_chainage, style_label
from coypu_drafting.message_keys import MESSAGES
from coypu_drafting.model import (
    AlignmentRange,
    Angle,
    DrawingIssue,
    NoTarget,
    StageFilter,
    Stations,
    Viewport,
    ViewportFrame,
    WorldBox,
)
from coypu_drafting.notes import MAX_NOTE_CHARS
from coypu_drafting.text import FontMetrics
from coypu_drafting.transform import ViewTransform
from coypu_drafting.view import DrawingView, PlanTrack
from coypu_drafting.views.cross_section import (
    FIT_EPS,
    HEIGHT_MARGIN_M,
    ROUND_MM,
    TITLE_MM,
    axis_height_of,
    cell_heights,
    default_side,
    sections_at,
    table_row_mm,
    viewport_stations,
)
from coypu_drafting.views.cross_section import _ceil_to as ceil_to
from coypu_drafting.views.cross_section import _flag as section_flag
from coypu_drafting.views.cross_section import _pair as section_pair
from coypu_drafting.views.plan import CHORD_M
from coypu_drafting.views.plan import _range_extent as plan_range_extent
from coypu_drafting.views.plan import _rotation as plan_rotation
from coypu_drafting.views.plan_layers import (
    CORRIDOR_MARGIN_M,  # noqa: F401  (the strips' margin, read by its tests)
    band_half_width,
    corridor_extents,
    junction_items,
)
from coypu_drafting.views.profile import profile_layout, profile_options
from coypu_drafting.views.table import BLOCK_GAP_MM, rows_per_block
from coypu_kernel.lrs import project_xy
from coypu_kernel.messages import keyed
from coypu_params.errors import DefinitionError
from coypu_params.loader import Definition, load, locate
from coypu_params.schema import LazySchema, Schema

SET_KIND: Final = "drawing_set"
MAJOR: Final = 1
BUILTIN_SETS: Final[Mapping[str, str]] = {
    "default": "drawing_set_default.yaml",
    "default_cs": "drawing_set_default_cs.yaml",
}
"""The built-in set definitions by name, each a file of the drafting catalogue."""
SERIES_KINDS: Final = ("cover", "index", "plan", "profile", "cross_sections", "detail", "schematic")
TITLE_FIELDS: Final = ("set", "from", "to", "stage", "label", "n")
COMMON_MEMBERS: Final = ("kind", "template", "title")
OPTIONAL_COMMON: Final = ("notes",)
"""The members every kind may give (T-258)."""
SERIES_MEMBERS: Final[Mapping[str, tuple[tuple[str, ...], tuple[str, ...]]]] = {
    "cover": ((), ()),
    "index": ((), ()),
    "plan": (
        ("scale",),
        ("overlap_m", "extend_m", "orientation", "layers", "statuses", "options", "per_stage"),
    ),
    "profile": (("scale", "vertical_scale"), ("bands", "options")),
    "cross_sections": (("scale", "spacing_m"), ("include", "options")),
    "detail": (("scale", "at"), ("base", "margin_m")),
    "schematic": ((), ("options",)),
}
"""Each kind's required and optional members, besides `kind`, `template` and `title`."""
ORIENTATIONS: Final = ("along_alignment", "north_up")
INCLUDE_KINDS: Final = ("structure_ends", "region_changes")
DETAIL_AT: Final = ("platforms", "junctions")
DETAIL_BASES: Final = ("plan",)
MAX_SCALE_N: Final = 1_000_000
MAX_SHEETS: Final = 500
"""A plan of more sheets is refused with `drawing.set_too_large`."""
MAX_TITLE: Final = 200
STRIP_TOLERANCE_M: Final = 1.0
BAND_STEP_M: Final = 5.0
CLUSTER_M: Final = 50.0
PLATFORM_STEP_M: Final = 1.0
DETAIL_TITLE_MM: Final = 8.0
"""The top of a detail's drawing area left for its title (`label.detail_title` sits above the frame)."""
DEFAULT_MARGIN_M: Final = 10.0
INDEX_GAP_MM: Final = 6.0
"""The space between the parts of an index sheet, and round them, clear of the centring marks."""
INDEX_LIST_SHARES: Final = (0.5, 0.66)
INDEX_BLOCK_MM: Final = 120.0
"""The width a block of the list of sheets is reckoned with."""
INDEX_DATA_SHARE: Final = 0.38
"""The list's shares of the drawing area's width, the wider one for a list in two blocks, and the project
data's of its height."""
INSIDE_MM: Final = 1e-9

_NAME: Final = {"type": "string", "minLength": 1, "maxLength": 200}
SET_SCHEMA_1: Final[Mapping[str, Any]] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "coypu/drawing_set/1: a drawing set",
    "type": "object",
    "required": ["schema", "name", "style", "numbering", "sheets"],
    "additionalProperties": False,
    "properties": {
        "schema": {"const": "coypu/drawing_set/1"},
        "name": _NAME,
        "style": {"type": "string", "minLength": 1, "maxLength": 64},
        "numbering": {
            "type": "object",
            "required": ["prefix", "start", "digits"],
            "additionalProperties": False,
            "properties": {
                "prefix": {"type": "string", "maxLength": 16},
                "start": {"type": "integer", "minimum": 1, "maximum": 999_999},
                "digits": {"type": "integer", "minimum": 1, "maximum": 9},
            },
        },
        "sheets": {
            "type": "array",
            "minItems": 1,
            "maxItems": 64,
            "items": {
                "type": "object",
                "required": ["kind"],
                "properties": {
                    "kind": {"type": "string"},
                    "template": {"type": "string", "minLength": 1, "maxLength": 64},
                    "title": {"type": "string", "minLength": 1, "maxLength": MAX_TITLE},
                },
            },
        },
    },
}


def _registry() -> Schema:
    schema = Schema()
    schema.register(SET_KIND, MAJOR, SET_SCHEMA_1)
    return schema


_REGISTRY: Final = LazySchema(_registry)


# --- the definition -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Numbering:
    """How the sheets are numbered: from `start`, written `prefix` and `digits` digits wide (`D-001`)."""

    prefix: str
    start: int
    digits: int

    def code(self, number: int) -> str:
        return f"{self.prefix}{number:0{self.digits}d}"


@dataclass(frozen=True)
class Series:
    """One series of a set: its kind, template reference and title, and the members of its kind with their
    defaults where the file does not give them."""

    kind: str
    template: str
    title: str
    scale_n: int = 1
    vertical_n: int | None = None
    overlap_m: float = 0.0
    extend_m: float = 0.0
    orientation: str | float = "along_alignment"
    layers: tuple[str, ...] = ()
    statuses: tuple[str, ...] = ()
    options: Mapping[str, Any] = field(default_factory=dict)
    per_stage: bool = False
    bands: tuple[str, ...] = BAND_ROWS
    spacing_m: float = 0.0
    include: tuple[str, ...] = ()
    at: str = "platforms"
    base: str = "plan"
    margin_m: float = DEFAULT_MARGIN_M
    notes: str = ""
    """The notes each sheet of the series holds (T-258), a template over the title's fields."""


@dataclass(frozen=True)
class DrawingSet:
    """A parsed `drawing_set/1` (contract 1): its name, style reference, numbering and series in order, with
    its source and the SHA-256 of its text."""

    name: str
    style: str
    numbering: Numbering
    series: tuple[Series, ...]
    source: str
    digest: str


def _fail(
    definition: Definition, path: tuple[str | int, ...], key: str, **args: Any
) -> DrawingDefinitionError:
    line, column = locate(definition.document, path)
    return DrawingDefinitionError(definition.source, line, column, key, args)


def _checked(definition: Definition) -> dict[str, Any]:
    if definition.schema.kind != SET_KIND:
        line, column = locate(definition.document, ("schema",))
        raise DrawingDefinitionError(
            definition.source,
            line,
            column,
            "drawing_set.schema",
            {"detail": f"a file declares {definition.schema}, not coypu/{SET_KIND}/{MAJOR}"},
        )
    try:
        return _REGISTRY.validate(definition)
    except DefinitionError as error:
        raise DrawingDefinitionError(
            definition.source, error.line, error.column, "drawing_set.schema", {"detail": error.message}
        ) from error


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


class _Members:
    """The checks of one series' members, each refusal at the member's position."""

    def __init__(self, definition: Definition, index: int, kind: str, raw: Mapping[str, Any]) -> None:
        self.definition = definition
        self.index = index
        self.kind = kind
        self.raw = raw

    def fail(self, member: str, detail: str) -> DrawingDefinitionError:
        return _fail(
            self.definition,
            ("sheets", self.index, member),
            "drawing_set.member_value",
            kind=self.kind,
            member=member,
            detail=detail,
        )

    def scale(self, member: str) -> int:
        value = self.raw[member]
        if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= MAX_SCALE_N:
            raise self.fail(member, f"a scale is the N of 1:N, a whole number from 1 to {MAX_SCALE_N}")
        return value

    def length(self, member: str, default: float, *, positive: bool = False) -> float:
        if member not in self.raw:
            return default
        value = self.raw[member]
        if not _is_number(value) or value < 0.0 or (positive and value <= 0.0):
            limit = "above 0" if positive else "0 or more"
            raise self.fail(member, f"a length in metres, {limit}")
        return float(value)

    def choice(self, member: str, allowed: tuple[str, ...], default: str) -> str:
        value = self.raw.get(member, default)
        if value not in allowed:
            raise self.fail(member, f"one of {', '.join(allowed)}")
        return str(value)

    def texts(
        self, member: str, allowed: tuple[str, ...] | None, default: tuple[str, ...]
    ) -> tuple[str, ...]:
        if member not in self.raw:
            return default
        value = self.raw[member]
        if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
            raise self.fail(member, "a list of names")
        if allowed is not None:
            for item in value:
                if item not in allowed:
                    raise self.fail(member, f"{item} is not one of {', '.join(allowed)}")
        return tuple(dict.fromkeys(value))

    def options(self) -> dict[str, Any]:
        value = self.raw.get("options", {})
        if not isinstance(value, Mapping):
            raise self.fail("options", "a mapping of names to numbers, texts, true or false")
        for name, item in value.items():
            if not (isinstance(name, str) and name) or not (
                item is None or isinstance(item, (bool, str)) or _is_number(item)
            ):
                raise self.fail("options", "a mapping of names to numbers, texts, true or false")
        return dict(value)

    def orientation(self) -> str | float:
        value = self.raw.get("orientation", "along_alignment")
        if isinstance(value, str) and value in ORIENTATIONS:
            return value
        if _is_number(value):
            return float(value)
        raise self.fail("orientation", f"one of {', '.join(ORIENTATIONS)}, or an angle in degrees")

    def flag(self, member: str) -> bool:
        value = self.raw.get(member, False)
        if not isinstance(value, bool):
            raise self.fail(member, "true or false")
        return value


def _title(definition: Definition, index: int, kind: str, text: str, member: str = "title") -> str:
    try:
        parsed = list(string.Formatter().parse(text))
    except ValueError as error:
        raise _fail(
            definition, ("sheets", index, member), "drawing_set.title_field", field=str(error), kind=kind
        ) from None
    for _literal, name, spec, conversion in parsed:
        if name is None:
            continue
        if name not in TITLE_FIELDS or spec or conversion:
            raise _fail(
                definition, ("sheets", index, member), "drawing_set.title_field", field=name, kind=kind
            )
    return text


def _notes(definition: Definition, index: int, kind: str, raw: Mapping[str, Any]) -> str:
    value = raw.get("notes", "")
    if not isinstance(value, str) or len(value) > MAX_NOTE_CHARS:
        raise _fail(
            definition,
            ("sheets", index, "notes"),
            "drawing_set.member_value",
            kind=kind,
            member="notes",
            detail=f"a text of at most {MAX_NOTE_CHARS} characters",
        )
    return _title(definition, index, kind, value, "notes")


def _series(definition: Definition, index: int, raw: Mapping[str, Any]) -> Series:
    kind = raw["kind"]
    if kind not in SERIES_KINDS:
        raise _fail(
            definition,
            ("sheets", index, "kind"),
            "drawing_set.kind",
            kind=kind,
            allowed=", ".join(SERIES_KINDS),
        )
    required, optional = SERIES_MEMBERS[kind]
    for member in (*COMMON_MEMBERS, *required):
        if member not in raw:
            raise _fail(definition, ("sheets", index), "drawing_set.member_missing", kind=kind, member=member)
    for member in raw:
        if (
            member not in COMMON_MEMBERS
            and member not in OPTIONAL_COMMON
            and member not in required
            and member not in optional
        ):
            raise _fail(
                definition, ("sheets", index, member), "drawing_set.member_unknown", kind=kind, member=member
            )
    members = _Members(definition, index, kind, raw)
    common = {
        "kind": kind,
        "template": raw["template"],
        "title": _title(definition, index, kind, raw["title"]),
        "notes": _notes(definition, index, kind, raw),
    }
    if kind == "plan":
        return Series(
            **common,
            scale_n=members.scale("scale"),
            overlap_m=members.length("overlap_m", 0.0),
            extend_m=members.length("extend_m", 0.0),
            orientation=members.orientation(),
            layers=members.texts("layers", None, ()),
            statuses=members.texts("statuses", STATUSES, ()),
            options=members.options(),
            per_stage=members.flag("per_stage"),
        )
    if kind == "profile":
        return Series(
            **common,
            scale_n=members.scale("scale"),
            vertical_n=members.scale("vertical_scale"),
            bands=members.texts("bands", BAND_ROWS, BAND_ROWS),
            options=members.options(),
        )
    if kind == "cross_sections":
        return Series(
            **common,
            scale_n=members.scale("scale"),
            spacing_m=members.length("spacing_m", 0.0, positive=True),
            include=members.texts("include", INCLUDE_KINDS, ()),
            options=members.options(),
        )
    if kind == "detail":
        return Series(
            **common,
            scale_n=members.scale("scale"),
            at=members.choice("at", DETAIL_AT, "platforms"),
            base=members.choice("base", DETAIL_BASES, "plan"),
            margin_m=members.length("margin_m", DEFAULT_MARGIN_M),
        )
    if kind == "schematic":
        return Series(**common, options=members.options())
    return Series(**common)


def load_drawing_set(text: str, *, source: str) -> DrawingSet:
    """Read a `drawing_set/1` from `text` (contract 1). Every refusal is a `DrawingDefinitionError` at its
    line and column, with a `drawing_set.*` key (or a `DefinitionError` of the language's caps)."""
    definition = load(text, source=source)
    data = _checked(definition)
    numbering = data["numbering"]
    series = tuple(_series(definition, index, raw) for index, raw in enumerate(data["sheets"]))
    return DrawingSet(
        name=data["name"].strip() or data["name"],
        style=data["style"],
        numbering=Numbering(numbering["prefix"], int(numbering["start"]), int(numbering["digits"])),
        series=series,
        source=source,
        digest=hashlib.sha256(text.encode("utf-8")).hexdigest(),
    )


# --- the plan -------------------------------------------------------------------------------------------


class SetDefinitions(Protocol):
    """How a plan resolves a template or a style reference (a built-in name or a hash): to its SHA-256 and
    its parsed definition. A reference it cannot resolve raises a keyed `MessageError`."""

    def template(self, ref: str) -> tuple[str, SheetTemplate]: ...

    def style(self, ref: str) -> tuple[str, DrawingStyle]: ...


class BuiltinSetDefinitions:
    """`SetDefinitions` over a `DrawingDefinitions` (the built-in catalogue, or one a test fills): a name of
    its `builtin` map, else a digest it holds."""

    def __init__(self, definitions: Any) -> None:
        self._definitions = definitions

    def _digest(self, ref: str) -> str:
        return self._definitions.builtin.get(ref, ref)

    def template(self, ref: str) -> tuple[str, SheetTemplate]:
        digest = self._digest(ref)
        try:
            return digest, self._definitions.template(digest)
        except KeyError:
            raise keyed(MESSAGES, "drawing_set.reference_unknown", ref=ref) from None

    def style(self, ref: str) -> tuple[str, DrawingStyle]:
        digest = self._digest(ref)
        try:
            return digest, self._definitions.style(digest)
        except KeyError:
            raise keyed(MESSAGES, "drawing_set.reference_unknown", ref=ref) from None


@dataclass(frozen=True)
class PlannedSheet:
    """A sheet of a plan (T-215 contract 2): its number and the number as the numbering writes it (`code`,
    `D-001`), its title, template and style (by SHA-256) and viewports. `kind` and `series` name the series
    it belongs to (its index in the definition). `parents` holds each detail viewport's parent: `(viewport
    id, index of the parent sheet in the plan, parent viewport id)`."""

    number: int
    code: str
    title: str
    template: str
    style: str
    viewports: tuple[Viewport, ...]
    kind: str
    series: int
    parents: tuple[tuple[str, int, str], ...] = ()


@dataclass(frozen=True)
class SetPlan:
    """The sheets of a set in order, its name and style (by SHA-256), and the issues the plan met."""

    name: str
    style: str
    sheets: tuple[PlannedSheet, ...]
    issues: tuple[DrawingIssue, ...] = ()


@dataclass(frozen=True)
class _Draft:
    series: int
    kind: str
    template: str
    fields: Mapping[str, str]
    viewports: tuple[Viewport, ...]
    parents: tuple[tuple[str, int, str], ...] = ()


def _rect(template: SheetTemplate) -> tuple[float, float, float, float]:
    area = template.drawing_area
    return (area.x_mm, area.y_mm, area.w_mm, area.h_mm)


def with_index(definition: DrawingSet, style: DrawingStyle) -> DrawingSet:
    """`definition` with an index sheet after its leading covers (T-284, contract 3), on its first series'
    template and titled in the style's language; unchanged when it has an index already."""
    if any(series.kind == "index" for series in definition.series):
        return definition
    at = next(
        (index for index, series in enumerate(definition.series) if series.kind != "cover"),
        len(definition.series),
    )
    title = style_label(style.labels, "table.title.sheets", {}, style.number_formats)
    index = Series(kind="index", template=definition.series[0].template, title=_escaped(title))
    return replace(definition, series=(*definition.series[:at], index, *definition.series[at:]))


def _escaped(title: str) -> str:
    return title.replace("{", "{{").replace("}", "}}")


def index_layout(
    definition: DrawingSet, series: Series, definitions: SetDefinitions, style: DrawingStyle, sheets: int
) -> tuple[str, tuple[Viewport, ...]]:
    """The template (by SHA-256) and the viewports of an index of `sheets` sheets: the index's own template
    where the list fits it, else the first template of the set that holds the whole list, else the largest."""
    best: tuple[int, str, tuple[Viewport, ...]] | None = None
    for ref in dict.fromkeys((series.template, *(other.template for other in definition.series))):
        digest, template = definitions.template(ref)
        rect = _rect(template)
        rows = rows_per_block(rect[3] - 2.0 * INDEX_GAP_MM, style)
        for share in INDEX_LIST_SHARES:
            width = share * (rect[2] - 2.0 * INDEX_GAP_MM)
            room = rows * max(1, int((width + BLOCK_GAP_MM) / (INDEX_BLOCK_MM + BLOCK_GAP_MM)))
            if best is None or room > best[0]:
                best = (room, digest, index_viewports(rect, share))
            if room >= sheets:
                return best[1], best[2]
    assert best is not None
    return best[1], best[2]


def index_viewports(
    rect: tuple[float, float, float, float], share: float = INDEX_LIST_SHARES[0]
) -> tuple[Viewport, ...]:
    """The viewports of an index sheet over its drawing area: the list of sheets on `share` of its width, the
    project data, the key plan."""
    x, y = rect[0] + INDEX_GAP_MM, rect[1] + INDEX_GAP_MM
    width, height = rect[2] - 2.0 * INDEX_GAP_MM, rect[3] - 2.0 * INDEX_GAP_MM
    listed = share * width
    right, room = x + listed + INDEX_GAP_MM, width - listed - INDEX_GAP_MM
    data = INDEX_DATA_SHARE * height
    parts = (
        ("table", (x, y, listed, height), {"source": "sheets"}),
        ("table", (right, y + height - data, room, data), {"source": "project_data"}),
        ("key_plan", (right, y, room, height - data - INDEX_GAP_MM), {}),
    )
    return tuple(
        Viewport(
            id=f"v{number}",
            kind=kind,
            rect=part,
            scale_n=1,
            vertical_n=None,
            target=NoTarget(),
            orientation=Angle(0.0),
            options=options,
        )
        for number, (kind, part, options) in enumerate(parts, start=1)
    )


def _track(view: DrawingView, alignment_id: str) -> PlanTrack:
    for track in view.plan_tracks():
        if track.id == alignment_id:
            return track
    raise keyed(MESSAGES, "drawing_set.alignment_unknown", id=alignment_id)


def _plan_viewport(
    alignment_id: str,
    s_a: float,
    s_b: float,
    rect: tuple[float, float, float, float],
    series: Series,
    stage: StageFilter | None = None,
) -> Viewport:
    orientation: Any = series.orientation
    if not isinstance(orientation, str):
        orientation = Angle(float(orientation))
    return Viewport(
        id="v1",
        kind="plan",
        rect=rect,
        scale_n=series.scale_n,
        vertical_n=None,
        target=AlignmentRange(alignment_id, s_a, s_b),
        orientation=orientation,
        layers=series.layers,
        statuses=series.statuses,
        stage=stage,
        options=dict(series.options),
    )


def band_points(alignment: Any, s_a: float, s_b: float, half_width: float) -> np.ndarray:
    """The centreline over [s_a, s_b] as the plan draws it, and the band's edges `half_width` either side at
    every `BAND_STEP_M` and at both ends."""
    from coypu_design.corridor import plan_centreline

    centreline = np.asarray(plan_centreline(alignment, s_a, s_b, max_chord_error_m=CHORD_M), dtype=np.float64)
    count = max(2, int(math.ceil((s_b - s_a) / BAND_STEP_M)) + 1)
    stations = np.linspace(s_a, s_b, count)
    points = np.asarray(alignment.horizontal.point(stations), dtype=np.float64)
    heading = np.asarray(alignment.horizontal.heading(stations), dtype=np.float64)
    normal = np.column_stack([-np.sin(heading), np.cos(heading)])
    return np.vstack([centreline, points + half_width * normal, points - half_width * normal])


def strip_fits(
    viewport: Viewport,
    alignment: Any,
    half_width: float,
    overlap_m: float,
) -> bool:
    """Whether a plan strip's centreline and corridor band lie in its frame, with `overlap_m` of the frame
    free at each end along the strip. The frame is the plan view's own (`plan_frame`): its rotation from the
    strip's chord and its origin at the centre of the centreline's box, computed here by the same functions
    without the plan's search for the overflow station."""
    target = viewport.target
    assert isinstance(target, AlignmentRange)
    theta = plan_rotation(viewport, alignment, target.s_from, target.s_to)
    origin, _extent = plan_range_extent(alignment, target.s_from, target.s_to, theta)
    frame = ViewportFrame(
        viewport_id=viewport.id,
        kind=viewport.kind,
        rect=viewport.rect,
        scale_n=viewport.scale_n,
        vertical_n=None,
        model_origin=(float(origin[0]), float(origin[1])),
        rotation_rad=float(theta),
        space="crs",
    )
    transform = ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)
    paper = transform.to_paper(band_points(alignment, target.s_from, target.s_to, half_width))
    x, y, width, height = frame.rect
    inset = overlap_m * 1000.0 / frame.scale_n
    return bool(
        paper[:, 0].min() >= x + inset - INSIDE_MM
        and paper[:, 0].max() <= x + width - inset + INSIDE_MM
        and paper[:, 1].min() >= y - INSIDE_MM
        and paper[:, 1].max() <= y + height + INSIDE_MM
    )


def plan_strips(
    view: DrawingView,
    track: PlanTrack,
    lo: float,
    hi: float,
    rect: tuple[float, float, float, float],
    series: Series,
) -> tuple[list[tuple[float, float]], list[DrawingIssue]]:
    """The abutting strips over [lo, hi]: each the longest that fits (`strip_fits`), found by bisection to
    `STRIP_TOLERANCE_M` and then lengthened by whole metres while it still fits."""
    extents = corridor_extents(view, track.id)
    alignment = track.alignment
    issues: list[DrawingIssue] = []

    def fits(s_a: float, s_b: float) -> bool:
        viewport = _plan_viewport(track.id, s_a, s_b, rect, series)
        return strip_fits(viewport, alignment, band_half_width(extents, s_a, s_b), series.overlap_m)

    strips: list[tuple[float, float]] = []
    start = lo
    reach = 2.0 * rect[2] * series.scale_n / 1000.0
    while hi - start > 1e-9:
        if len(strips) >= MAX_SHEETS:
            raise keyed(MESSAGES, "drawing.set_too_large", limit=MAX_SHEETS)
        if fits(start, hi):
            strips.append((start, hi))
            break
        first = min(start + STRIP_TOLERANCE_M, hi)
        if not fits(start, first):
            issues.append(
                DrawingIssue("drawing.strip_too_small", {"station": start, "scale": series.scale_n}, None)
            )
            end = min(start + max(STRIP_TOLERANCE_M, rect[2] * series.scale_n / 1000.0), hi)
            strips.append((start, end))
            start = end
            continue
        low, high = first, min(start + reach, hi)
        while fits(start, high) and high < hi:
            low, high = high, min(start + 2.0 * (high - start), hi)
        while high - low > STRIP_TOLERANCE_M:
            middle = (low + high) / 2.0
            if fits(start, middle):
                low = middle
            else:
                high = middle
        while low + STRIP_TOLERANCE_M < hi and fits(start, low + STRIP_TOLERANCE_M):
            low += STRIP_TOLERANCE_M
        strips.append((start, low))
        start = low
    return strips, issues


def profile_ranges(
    lo: float, hi: float, template: SheetTemplate, style: DrawingStyle, series: Series, alignment_id: str
) -> list[tuple[float, float]]:
    """Abutting ranges over [lo, hi], each as long as the profile area at the horizontal scale."""
    probe = _profile_viewport(alignment_id, lo, hi, _rect(template), series)
    layout, _issues = profile_layout(probe, style, profile_options(probe))
    length = layout.area[2] * series.scale_n / 1000.0
    ranges: list[tuple[float, float]] = []
    start = lo
    while hi - start > 1e-9:
        if len(ranges) >= MAX_SHEETS:
            raise keyed(MESSAGES, "drawing.set_too_large", limit=MAX_SHEETS)
        end = min(start + length, hi)
        ranges.append((start, end))
        start = end
    return ranges


def _profile_viewport(
    alignment_id: str, s_a: float, s_b: float, rect: tuple[float, float, float, float], series: Series
) -> Viewport:
    return Viewport(
        id="v1",
        kind="profile",
        rect=rect,
        scale_n=series.scale_n,
        vertical_n=series.vertical_n,
        target=AlignmentRange(alignment_id, s_a, s_b),
        orientation=Angle(0.0),
        options={**dict(series.options), "bands": ",".join(series.bands)},
    )


def _pair_text(first: float, second: float) -> str:
    return f"{first!r},{second!r}"


def section_series(
    view: DrawingView,
    track: PlanTrack,
    lo: float,
    hi: float,
    template: SheetTemplate,
    style: DrawingStyle,
    metrics: FontMetrics,
    series: Series,
) -> tuple[list[tuple[tuple[float, ...], dict[str, Any]]], list[DrawingIssue]]:
    """The cross-section sheets: each sheet's stations and the viewport options that fix the series' one cell
    size (`cell_mm`) and window (`side_m`)."""
    section_track = view.section_track(track.id)
    if section_track is None:
        return [], [DrawingIssue("drawing.sections_unavailable", {"name": track.name or track.id}, None)]
    probe = Viewport(
        id="v1",
        kind="cross_section",
        rect=_rect(template),
        scale_n=series.scale_n,
        vertical_n=None,
        target=AlignmentRange(track.id, lo, hi),
        orientation=Angle(0.0),
        options={"spacing_m": series.spacing_m, "include": ",".join(series.include)},
    )
    stations, found = viewport_stations(probe, section_track, view.chainage_breaks(track.id))
    issues = [replace_viewport(issue) for issue in found]
    placed = []
    for station, section in zip(stations, sections_at(section_track, stations), strict=True):
        if section is None:
            issues.append(DrawingIssue("drawing.section_missing", {"station": station}, None))
        else:
            placed.append((station, section))
    if not placed:
        return [], issues
    sections = [section for _station, section in placed]
    options = dict(series.options)
    side = section_pair(options.get("side_m")) or default_side(sections)
    scale = 1000.0 / series.scale_n
    cell = section_pair(options.get("cell_mm"))
    if cell is None:
        point_table = section_flag(options.get("point_table", True), True)
        row_mm = (
            table_row_mm(sections, side, style, metrics, axis_height_of(section_track))
            if point_table
            else 0.0
        )
        span = 0.0
        for section in sections:
            heights = cell_heights(section, side)
            if heights.size:
                span = max(span, float(heights.max() - heights.min()))
        width_mm = (side[0] + side[1]) * scale
        section_mm = (span + HEIGHT_MARGIN_M) * scale
        cell = (ceil_to(width_mm, ROUND_MM), ceil_to(section_mm + 2.0 * row_mm + TITLE_MM, ROUND_MM))
    _x, _y, width, height = _rect(template)
    columns = math.floor(width / cell[0] + FIT_EPS)
    rows = math.floor(height / cell[1] + FIT_EPS)
    capacity = max(1, columns * rows)
    chosen = {**options, "cell_mm": _pair_text(*cell), "side_m": _pair_text(*side)}
    kept = [station for station, _section in placed]
    sheets = [(tuple(kept[at : at + capacity]), chosen) for at in range(0, len(kept), capacity)]
    if len(sheets) > MAX_SHEETS:
        raise keyed(MESSAGES, "drawing.set_too_large", limit=MAX_SHEETS)
    return sheets, issues


def replace_viewport(issue: DrawingIssue) -> DrawingIssue:
    """An issue of a probe viewport, with no viewport: the set's issues name no viewport."""
    return DrawingIssue(issue.key, dict(issue.args), None)


@dataclass(frozen=True)
class _Cluster:
    points: np.ndarray
    station: float


def _bounds(points: np.ndarray) -> tuple[float, float, float, float]:
    return (
        float(points[:, 0].min()),
        float(points[:, 1].min()),
        float(points[:, 0].max()),
        float(points[:, 1].max()),
    )


def _gap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    dx = max(0.0, max(a[0], b[0]) - min(a[2], b[2]))
    dy = max(0.0, max(a[1], b[1]) - min(a[3], b[3]))
    return math.hypot(dx, dy)


def _platform_points(view: DrawingView) -> list[np.ndarray]:
    tracks = {track.id: track.alignment for track in view.plan_tracks()}
    objects = {item.id: item for item in view.plan_objects()}
    found: list[np.ndarray] = []
    for platform in view.schematic_platforms():
        parts: list[np.ndarray] = []
        alignment = tracks.get(platform.track)
        if alignment is not None:
            lo = max(min(platform.s_from, platform.s_to), alignment.station_start)
            hi = min(max(platform.s_from, platform.s_to), alignment.station_end)
            if hi >= lo:
                count = max(2, int(math.ceil((hi - lo) / PLATFORM_STEP_M)) + 1)
                parts.append(np.asarray(alignment.horizontal.point(np.linspace(lo, hi, count))))
        item = objects.get(platform.id)
        if item is not None:
            parts.append(np.asarray([item.position], dtype=np.float64))
            if len(item.outline):
                parts.append(np.asarray(item.outline, dtype=np.float64).reshape(-1, 2))
        if parts:
            found.append(np.vstack(parts))
    return found


def _junction_points(view: DrawingView) -> list[np.ndarray]:
    found: list[np.ndarray] = []
    for junction in view.plan_junctions():
        paths = junction_items(junction)
        if paths:
            found.append(np.vstack([path.points for path in paths]))
    return found


def detail_clusters(
    view: DrawingView, track: PlanTrack, at: str, lo: float, hi: float
) -> list[tuple[np.ndarray, float]]:
    """The clusters of the selected objects whose centre's station on the track lies in [lo, hi]: each one's
    points and its centre's station, in station order. Objects whose bounds come closer than `CLUSTER_M`
    join one cluster."""
    objects = _platform_points(view) if at == "platforms" else _junction_points(view)
    chosen: list[tuple[np.ndarray, tuple[float, float, float, float]]] = []
    for points in objects:
        box = _bounds(points)
        centre = np.array([[(box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0]])
        station = float(project_xy(track.alignment, centre)[0][0])
        if lo - 1e-9 <= station <= hi + 1e-9:
            chosen.append((points, box))
    parent = list(range(len(chosen)))

    def root(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for first in range(len(chosen)):
        for second in range(first + 1, len(chosen)):
            if _gap(chosen[first][1], chosen[second][1]) < CLUSTER_M:
                parent[root(second)] = root(first)
    groups: dict[int, list[np.ndarray]] = {}
    for index, (points, _box) in enumerate(chosen):
        groups.setdefault(root(index), []).append(points)
    clusters: list[tuple[np.ndarray, float]] = []
    for members in groups.values():
        points = np.vstack(members)
        box = _bounds(points)
        centre = np.array([[(box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0]])
        clusters.append((points, float(project_xy(track.alignment, centre)[0][0])))
    clusters.sort(key=lambda item: (item[1], _bounds(item[0])))
    return clusters


def detail_label(index: int) -> str:
    """A, B, …, Z, AA, AB, …: the label of the detail at `index` (from 0)."""
    label = ""
    index += 1
    while index > 0:
        index, rest = divmod(index - 1, 26)
        label = chr(ord("A") + rest) + label
    return label


def next_preferred_scale(scale_n: int) -> int:
    """The next smaller scale of EN ISO 5455's series after 1:`scale_n`: the next larger N that is 1, 2 or 5
    times a power of ten."""
    power = 1
    while power * 10 <= scale_n:
        power *= 10
    for step in (1, 2, 5, 10):
        if step * power > scale_n:
            return step * power
    return 10 * power


def detail_fits(
    points: np.ndarray, margin_m: float, rect: tuple[float, float, float, float], scale_n: int
) -> bool:
    """Whether a cluster's bounds plus `margin_m` fit the drawing area at 1:`scale_n`."""
    e0, n0, e1, n1 = _bounds(points)
    return bool(
        e1 - e0 + 2.0 * margin_m <= rect[2] * scale_n / 1000.0 + 1e-9
        and n1 - n0 + 2.0 * margin_m <= rect[3] * scale_n / 1000.0 + 1e-9
    )


def detail_scale(
    points: np.ndarray, margin_m: float, rect: tuple[float, float, float, float], scale_n: int
) -> int:
    """The scale a detail is drawn at (T-263, contract 7): the series' own when the cluster fits, else the
    next preferred scale at which it fits; the series' own when none up to `MAX_SCALE_N` does, and it is
    cut."""
    chosen = scale_n
    while not detail_fits(points, margin_m, rect, chosen):
        chosen = next_preferred_scale(chosen)
        if chosen > MAX_SCALE_N:
            return scale_n
    return chosen


def detail_box(
    points: np.ndarray, margin_m: float, rect: tuple[float, float, float, float], scale_n: int
) -> tuple[WorldBox, bool]:
    """The box of a cluster: its bounds plus `margin_m`, cut to the drawing area around its centre when it is
    larger (the flag)."""
    e0, n0, e1, n1 = _bounds(points)
    e0, n0, e1, n1 = e0 - margin_m, n0 - margin_m, e1 + margin_m, n1 + margin_m
    width_m = rect[2] * scale_n / 1000.0
    height_m = rect[3] * scale_n / 1000.0
    cut = False
    if e1 - e0 > width_m:
        middle = (e0 + e1) / 2.0
        e0, e1 = middle - width_m / 2.0, middle + width_m / 2.0
        cut = True
    if n1 - n0 > height_m:
        middle = (n0 + n1) / 2.0
        n0, n1 = middle - height_m / 2.0, middle + height_m / 2.0
        cut = True
    return WorldBox(e0, n0, e1, n1), cut


def _chainage(view: DrawingView, alignment_id: str, station: float, style: DrawingStyle) -> str:
    breaks = view.chainage_breaks(alignment_id)
    return format_chainage(displayed_station(breaks, station), style.number_formats)


def _clean_title(text: str, fallback: str) -> str:
    cleaned = "".join(" " if ord(char) < 32 or ord(char) == 127 else char for char in text).strip()
    return (cleaned or fallback)[:MAX_TITLE].strip() or fallback[:MAX_TITLE]


def plan_set(
    view: DrawingView,
    definition: DrawingSet,
    alignment_id: str,
    s_from: float,
    s_to: float,
    definitions: SetDefinitions,
    metrics: FontMetrics,
    *,
    name: str | None = None,
    first: int | None = None,
    kept: Sequence[int] = (),
) -> SetPlan:
    """The sheets of `definition` over `[s_from, s_to]` of an alignment (contract 2). Pure and deterministic.
    `name` replaces the definition's name as the set's name (`{set}`). `first` is the number of the first
    sheet, which the caller gives after the highest number another set used with the same prefix (T-263,
    contract 3); None is the numbering's `start`. `kept` are the numbers a regenerated set's sheets keep, in
    order: the first `len(kept)` sheets take them, and the sheets after them number on from `first`.

    Raises a keyed `MessageError` for an alignment the view does not hold, an empty range, a reference it
    cannot resolve, and a plan of more than `MAX_SHEETS` sheets (`drawing.set_too_large`)."""
    track = _track(view, alignment_id)
    start, end = track.alignment.station_start, track.alignment.station_end
    lo = max(min(s_from, s_to), start)
    hi = min(max(s_from, s_to), end)
    if not (math.isfinite(lo) and math.isfinite(hi) and hi > lo):
        raise keyed(MESSAGES, "drawing_set.range_empty", s_from=s_from, s_to=s_to, start=start, end=end)
    style_digest, style = definitions.style(definition.style)
    set_name = definition.name if name is None else name
    drafts: list[_Draft] = []
    issues: list[DrawingIssue] = []
    strips_of: dict[int, list[tuple[int, float, float]]] = {}

    def chainage(station: float) -> str:
        return _chainage(view, alignment_id, station, style)

    def fields(a: float, b: float, **extra: str) -> dict[str, str]:
        return {"set": set_name, "from": chainage(a), "to": chainage(b), "stage": "", "label": "", **extra}

    def add(draft: _Draft) -> int:
        drafts.append(draft)
        if len(drafts) > MAX_SHEETS:
            raise keyed(MESSAGES, "drawing.set_too_large", limit=MAX_SHEETS)
        return len(drafts) - 1

    details: list[tuple[int, Series]] = []
    for index, series in enumerate(definition.series):
        template_digest, template = definitions.template(series.template)
        rect = _rect(template)
        if series.kind == "cover":
            viewport = Viewport(
                id="v1",
                kind="legend",
                rect=rect,
                scale_n=1,
                vertical_n=None,
                target=NoTarget(),
                orientation=Angle(0.0),
                options={"scope": "set"},
            )
            add(_Draft(index, series.kind, template_digest, fields(lo, hi), (viewport,)))
        elif series.kind == "index":
            add(_Draft(index, series.kind, template_digest, fields(lo, hi), ()))
        elif series.kind == "plan":
            plan_lo = max(lo - series.extend_m, start)
            plan_hi = min(hi + series.extend_m, end)
            strips, found = plan_strips(view, track, plan_lo, plan_hi, rect, series)
            issues.extend(found)
            stages: list[tuple[StageFilter | None, str]] = [(None, "")]
            if series.per_stage:
                names = view.stage_names()
                stages = [
                    (StageFilter(stage, "up_to"), names.get(stage, stage)) for stage in view.stage_order()
                ]
            for stage, stage_name in stages:
                placed: list[tuple[int, float, float]] = []
                for s_a, s_b in strips:
                    viewport = _plan_viewport(alignment_id, s_a, s_b, rect, series, stage)
                    sheet = add(
                        _Draft(
                            index,
                            series.kind,
                            template_digest,
                            fields(s_a, s_b, stage=stage_name),
                            (viewport,),
                        )
                    )
                    placed.append((sheet, s_a, s_b))
                if placed and (stage is None or index not in strips_of):
                    strips_of.setdefault(index, placed)
        elif series.kind == "profile":
            for s_a, s_b in profile_ranges(lo, hi, template, style, series, alignment_id):
                viewport = _profile_viewport(alignment_id, s_a, s_b, rect, series)
                add(_Draft(index, series.kind, template_digest, fields(s_a, s_b), (viewport,)))
        elif series.kind == "cross_sections":
            sheets, found = section_series(view, track, lo, hi, template, style, metrics, series)
            issues.extend(found)
            for stations, options in sheets:
                viewport = Viewport(
                    id="v1",
                    kind="cross_section",
                    rect=rect,
                    scale_n=series.scale_n,
                    vertical_n=None,
                    target=Stations(alignment_id, stations),
                    orientation=Angle(0.0),
                    options=options,
                )
                add(
                    _Draft(
                        index, series.kind, template_digest, fields(stations[0], stations[-1]), (viewport,)
                    )
                )
        elif series.kind == "detail":
            details.append((index, series))
        elif series.kind == "schematic":
            viewport = Viewport(
                id="v1",
                kind="schematic",
                rect=rect,
                scale_n=1,
                vertical_n=None,
                target=NoTarget(),
                orientation=Angle(0.0),
                options={"reference": alignment_id, **dict(series.options)},
            )
            add(_Draft(index, series.kind, template_digest, fields(lo, hi), (viewport,)))
    if details:
        drafts, found = _with_details(
            view, track, lo, hi, definition, definitions, details, drafts, strips_of, fields
        )
        issues.extend(found)
    sheets: list[PlannedSheet] = []
    unslotted: set[int] = set()
    for position, draft in enumerate(drafts):
        if position < len(kept):
            number = kept[position]
        else:
            number = (definition.numbering.start if first is None else first) + position - len(kept)
        code = definition.numbering.code(number)
        values = {**draft.fields, "n": code}
        series = definition.series[draft.series]
        title = series.title.format(**values)
        template, viewports = draft.template, draft.viewports
        if draft.kind == "index":  # laid out here, where the number of sheets is known
            template, viewports = index_layout(definition, series, definitions, style, len(drafts))
        if series.notes:
            slot = definitions.template(series.template)[1].notes_slot
            if slot is None:
                if draft.series not in unslotted:
                    unslotted.add(draft.series)
                    issues.append(DrawingIssue("drawing.notes_no_slot", {"template": series.template}, None))
            else:
                viewports = (
                    *viewports,
                    notes_viewport(len(viewports) + 1, slot, series.notes.format(**values)),
                )
        sheets.append(
            PlannedSheet(
                number=number,
                code=code,
                title=_clean_title(title, set_name),
                template=template,
                style=style_digest,
                viewports=viewports,
                kind=draft.kind,
                series=draft.series,
                parents=draft.parents,
            )
        )
    return SetPlan(name=set_name, style=style_digest, sheets=tuple(sheets), issues=tuple(issues))


def notes_viewport(number: int, slot: Any, text: str) -> Viewport:
    """The notes viewport `v<number>` of a series' notes in a template's `slots.notes` (T-258)."""
    return Viewport(
        id=f"v{number}",
        kind="notes",
        rect=(slot.x_mm, slot.y_mm, slot.w_mm, slot.h_mm),
        scale_n=1,
        vertical_n=None,
        target=NoTarget(),
        orientation=Angle(0.0),
        options={"text": text},
    )


def _with_details(
    view: DrawingView,
    track: PlanTrack,
    lo: float,
    hi: float,
    definition: DrawingSet,
    definitions: SetDefinitions,
    details: Sequence[tuple[int, Series]],
    drafts: list[_Draft],
    strips_of: Mapping[int, list[tuple[int, float, float]]],
    fields: Any,
) -> tuple[list[_Draft], list[DrawingIssue]]:
    """The drafts with each detail series inserted at its place in the definition's order. A detail's parent
    is the strip holding its centre, of the first plan series that is not per stage (else the first plan
    series); the parent's sheet index is the one it has once the details are inserted."""
    issues: list[DrawingIssue] = []
    parent_series = [
        index
        for index, series in enumerate(definition.series)
        if series.kind == "plan" and not series.per_stage
    ]
    parent_series += [index for index in strips_of if index not in parent_series]
    strips = next((strips_of[index] for index in parent_series if index in strips_of), [])
    made: dict[int, list[tuple[_Draft, tuple[int, str] | None]]] = {}
    label_index = 0
    for index, series in details:
        template_digest, template = definitions.template(series.template)
        x, y, width, height = _rect(template)
        rect = (x, y, width, max(height - DETAIL_TITLE_MM, 1.0))
        made[index] = []
        for points, station in detail_clusters(view, track, series.at, lo, hi):
            label = detail_label(label_index)
            label_index += 1
            scale_n = detail_scale(points, series.margin_m, rect, series.scale_n)
            if scale_n != series.scale_n:
                issues.append(
                    DrawingIssue(
                        "drawing.detail_rescaled",
                        {"label": label, "wanted": series.scale_n, "scale": scale_n},
                        None,
                    )
                )
            box, cut = detail_box(points, series.margin_m, rect, scale_n)
            if cut:
                issues.append(
                    DrawingIssue(
                        "drawing.detail_too_large",
                        {"label": label, "scale": scale_n},
                        None,
                    )
                )
            viewport = Viewport(
                id="v1",
                kind="detail",
                rect=rect,
                scale_n=scale_n,
                vertical_n=None,
                target=box,
                orientation="north_up",
                options={"base": series.base, "label": label},
            )
            parent = next(
                ((sheet, "v1") for sheet, s_a, s_b in strips if s_a - 1e-9 <= station <= s_b + 1e-9), None
            )
            made[index].append(
                (
                    _Draft(
                        index,
                        series.kind,
                        template_digest,
                        fields(station, station, label=label),
                        (viewport,),
                    ),
                    parent,
                )
            )
    ordered: list[_Draft] = []
    moved: dict[int, int] = {}
    pending: list[tuple[int, tuple[int, str] | None]] = []
    by_series: dict[int, list[tuple[int, _Draft]]] = {}
    for old, draft in enumerate(drafts):
        by_series.setdefault(draft.series, []).append((old, draft))
    for index, _series in enumerate(definition.series):
        for old, draft in by_series.get(index, []):
            moved[old] = len(ordered)
            ordered.append(draft)
        for draft, parent in made.get(index, []):
            pending.append((len(ordered), parent))
            ordered.append(draft)
    for at, parent in pending:
        if parent is None:
            continue
        sheet, viewport_id = parent
        ordered[at] = _Draft(
            ordered[at].series,
            ordered[at].kind,
            ordered[at].template,
            ordered[at].fields,
            ordered[at].viewports,
            (("v1", moved[sheet], viewport_id),),
        )
    if len(ordered) > MAX_SHEETS:
        raise keyed(MESSAGES, "drawing.set_too_large", limit=MAX_SHEETS)
    return ordered, issues

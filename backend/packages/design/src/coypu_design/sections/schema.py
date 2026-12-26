"""The `section/1` definition (T-179, ADR 0016): load a section file into a checked `Section`, and resolve its
parameters into numbers.

A section file is read through `coypu_params`: its restricted loader and caps, then the JSON Schema of
`section_1.schema.json`, then the checks no JSON Schema can express. Each refusal is a `DefinitionError` with
the line of the node it names:

- an expression that does not parse, names a parameter that does not exist, or has a unit error;
- a cycle between parameters, named in its order;
- a value of the wrong dimension: an offset that is not a length, a slope that is not a ratio;
- a component that attaches to a code no earlier component on its side holds, two components with one id, a
  target with an attach other than `axis`, a link to a point that does not exist;
- a daylight that starts from a code no component holds.

`design` is pure: this module never reads a file. The caller hands it the schema's JSON text and the section's
YAML text (the server reads both with `importlib.resources`, a test with its own reader). The format is
up in `docs/data-contracts/sections.md`.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from collections.abc import Callable, Container, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields, is_dataclass, replace
from typing import Any, Final

import numpy as np

from coypu_design.message_keys import MESSAGES
from coypu_design.sections.rows import Rows, Value, evaluate_rows
from coypu_design.sources import Source, read_sources, unknown_key, unknown_message
from coypu_design.track.types import TYPE_PARAMETERS, TYPE_VALUES, type_name, type_options
from coypu_kernel.messages import MessageError, keyed, render
from coypu_params import (
    DefinitionError,
    Expr,
    ExpressionError,
    ParamsError,
    Quantity,
    Schema,
    compile_expr,
    load,
)
from coypu_params.loader import locate
from coypu_params.units import AREA, DIMENSIONLESS, LENGTH, MASS, VOLUME, Dimension

SCHEMA_KIND: Final = "section"
SCHEMA_MAJOR: Final = 1
SCHEMA_FILE: Final = "section_1.schema.json"
"""The JSON Schema beside this module, which the caller reads and hands to `SectionLoader`."""

AXIS: Final = "axis"
ATTACH: Final = "attach"
EITHER: Final = "either"
"""The side of an other track that may lie on either (T-317)."""
SIDES: Final = ("left", "right", "both")
PLANES: Final = ("track", "level")
DEFAULT_SAMPLE_SPACING_M: Final = 0.5
MAX_SAMPLES_PER_SIDE: Final = 10_000
MESSAGE_LIMIT: Final = 200


class SectionError(ValueError):
    """A section, an assignment or a set of overrides that cannot be used; the message is the sentence a user
    reads."""


class SectionMessageError(SectionError):
    """A `SectionError` with a key (ADR 0019): `key` names the sentence, `message_args` are its raw values."""

    def __init__(self, key: str, **args: Any) -> None:
        super().__init__(render(MESSAGES, key, args))
        self.key = key
        self.message_args = args


LOAD_ERRORS: Final = (ParamsError, SectionError)
"""What loading a section file raises when it refuses the file, so a caller outside `design` (the server's
catalogue) can list the file with its sentence without importing `coypu_params` itself."""
QUANTITY_DIMENSIONS: Final = frozenset({LENGTH, AREA, VOLUME, MASS, DIMENSIONLESS})
"""The dimensions a section's quantity may have: a length, an area, a volume, a mass or a count (ADR 0027 §3).
A count is dimensionless, so `length / 0.6 m` is a count."""
LENGTH_NAME: Final = "length"
SLEEPER_VOLUME: Final = "sleeper_volume"
LARGEST_SLEEPER_M3: Final = 1.0
"""A section's volume of one sleeper (m³), which its ballast bed gives up (`quantities.sleeper_space`)."""
"""The region's length, in scope in every quantity expression (ADR 0027 §3)."""
CANT_SIDE: Final = "cant_side"
CURVE_SIDE: Final = "curve_side"
CANT_M: Final = "cant_m"
CURVE_RADIUS: Final = "curve_radius"
OTHER_CURVE_SIDE: Final = "other_curve_side"
OTHER_CURVE_RADIUS: Final = "other_curve_radius"
OTHER_NAMES: Final = (OTHER_CURVE_SIDE, OTHER_CURVE_RADIUS)
STATION_NAMES: Final = (CANT_SIDE, CURVE_SIDE, CANT_M, CURVE_RADIUS, *OTHER_NAMES)
"""The station variables (T-262): read-only names every expression of a section reads at the evaluated
station. `cant_side` is +1 where the left rail is higher, -1 where the right one is, 0 with no cant;
`curve_side` +1 in a left-hand curve or its transition, -1 in a right-hand one, 0 on a straight; `cant_m`
the applied cant in metres, signed as `cant_side`; `curve_radius` the radius at the station in metres (T-320),
0 where `curve_side` is. `other_curve_side` and `other_curve_radius` are the same two of the section's
`other_track`, where the section line passes it, seen along the section's own track; where there is none, they
are the own track's. At load, and wherever no station is given, all are 0, as on a straight with no cant. In a
section whose other track lies on `either` side the sides are turned with it: they are what they would be with
the other track on the left, the side the section is written for (T-320)."""


class SectionDefinitionError(DefinitionError):
    """A section file refused for a reason with a key (ADR 0019): `key` names the sentence and `message_args`
    are its raw named values; the message is the English of that key, with the position in front."""

    def __init__(self, source: str, line: int, column: int, error: MessageError) -> None:
        super().__init__(source, line, column, error.message)
        self.key = error.key
        self.message_args = dict(error.message_args)


@dataclass(frozen=True)
class OffsetTargetDef:
    """A point's horizontal target (T-260): its dx becomes the distance out to the line `to` names, found on
    the `side` of the axis (1 left, -1 right), clamped to `[min, max]`. Only the component's instance on that
    side follows it."""

    to: str
    side: int
    min: Expr | None = None
    max: Expr | None = None


@dataclass(frozen=True)
class LevelTargetDef:
    """A point's level target (T-260): its dy becomes the level of `to` (an alignment's profile, or a 3D line)
    where the section line meets it, minus the attach point's level."""

    to: str


@dataclass(frozen=True)
class ExtendDef:
    """The link a point's own line ends on (T-303): link `link` of an earlier component, on the same side.
    The link counts as endless, or, with `within`, the point stops at its nearer end (T-317)."""

    component: str
    link: int
    within: bool = False


@dataclass(frozen=True)
class MoveDef:
    """The point another one moves out with (T-317): point `point` of component `component`, on the same side,
    which ends on a link (`extend_to`)."""

    component: str
    point: int


@dataclass(frozen=True)
class MeetDef:
    """The point another one lies on (T-317): point `point` of an earlier component that is on one side."""

    component: str
    point: int


@dataclass(frozen=True)
class FallDef:
    """The level a point's line runs down to (T-320): that of point `point` of a component that is on one side
    only. Where the point before lies no higher, the point lies on it. The next point of the component lies
    level with it, or on it where the line has already gone further out: at its own offset from the axis, or
    the share `back` of the way from there to the point the line starts at. The points after those keep their
    distance from the next one."""

    component: str
    point: int
    back: Expr | None = None


@dataclass(frozen=True)
class TiltDef:
    """The share of the track plane's roll that the line from the component's previous point to this one takes
    (T-320): `rising` on the side where the plane rises outward, `falling` where it falls. 0 keeps the line as
    it lies without cant, 1 turns it with the plane. The points after it follow it, and turn with the
    plane."""

    rising: Expr
    falling: Expr


@dataclass(frozen=True)
class PointDef:
    """A point of a component: its offsets from the component's attach point, measured outward from the axis
    (`dx`) and up (`dy`), and the targets that may replace them (T-260). With `extend_to`, the offsets give
    the direction from the component's previous point (the attach point for its first one), and the point lies
    where that line meets the link's (T-303). With `moves_with`, the offsets hold on a track without cant, and
    where the cant carries the named point outward the point moves by as much (T-317). With `meets`, the point
    lies on the named one, and the offsets hold where the two tracks lie level: so the formations of two
    tracks share one ridge at any difference of their levels (T-317). With `tilt`, the line up to the point
    turns with the track plane by a share only, and with `falls_to` it ends at the level of another point
    (T-320)."""

    code: str | None
    dx: Expr
    dy: Expr
    target_offset: OffsetTargetDef | None = None
    target_level: LevelTargetDef | None = None
    extend_to: ExtendDef | None = None
    moves_with: MoveDef | None = None
    meets: MeetDef | None = None
    tilt: TiltDef | None = None
    falls_to: FallDef | None = None


@dataclass(frozen=True)
class LinkDef:
    """A link between two points of one component; an end of -1 is the component's attach point. A link with
    `when` is laid only where that number is not 0 (T-317)."""

    start: int
    end: int
    code: str
    when: Expr | None = None


@dataclass(frozen=True)
class ComponentDef:
    """A component of the section. With `ends_at` (T-320) it is laid only where its line lies above the lines
    of the named components: from its first point, or from where it comes out above them, outward to where it
    first meets one of them. Its points beyond an end lie on that end, those of a line that is nowhere above
    them on its last point, and a link left without a length is not laid. Every line is taken as it runs
    before any of them is cut, so two beds may each end on the other. The points of all of them run
    outward."""

    id: str
    side: str
    attach: str
    plane: str
    target: str | None
    points: tuple[PointDef, ...]
    links: tuple[LinkDef, ...]
    ends_at: tuple[str, ...] = ()

    @property
    def sides(self) -> tuple[int, ...]:
        """The instances of the component: +1 left, -1 right; `both` is mirrored."""
        return {"left": (1,), "right": (-1,), "both": (1, -1)}[self.side]


@dataclass(frozen=True)
class DitchDef:
    width: Expr
    depth: Expr
    slope_in: Expr
    slope_out: Expr


@dataclass(frozen=True)
class AreaDef:
    """A closed polygon of the section's coded points (ADR 0027 §3): `code` names the layer (`layer.<code>`),
    `points` are the point codes in order. A code named k times takes the k points of that code, in the order
    the components hold them (each component's left instance before its right one)."""

    code: str
    points: tuple[str, ...]
    title: str = ""  # what the layer is called and what it is made of (T-322), for a list of the solids
    material: str = ""


@dataclass(frozen=True)
class QuantityDef:
    """A per-region quantity, `name` with its expression; the expression sees `length` and the parameters."""

    name: str
    expr: Expr


@dataclass(frozen=True)
class CutDef:
    """A cut rule: its slope, an optional ditch at its foot, and optional benches cut into the slope every
    `bench_every` of height (T-257)."""

    slope: Expr
    ditch: DitchDef | None = None
    bench_every: Expr | None = None
    bench_width: Expr | None = None
    bench_slope: Expr | None = None


@dataclass(frozen=True)
class FillZoneDef:
    """A zone of the fill (T-322), from the top down: the part of the fill that lies within `depth` below the
    top of the fill (the bottom of the sub-ballast, else the formation), less the zones before it
    (`sections.fills`). The last one has no depth: it is the rest.
    `material` names what it is made of."""

    code: str
    depth: Expr | None = None
    title: str = ""
    material: str = ""


@dataclass(frozen=True)
class FillDef:
    """A fill rule: its slope, optional berms every `berm_every` of height, an optional ditch beyond its
    toe (T-257), and an optional break (T-262): `break_height` below the daylight's start the slope turns to
    `lower_slope`. A rule has berms or a break, never both. The shared rule may cut the fill into `zones`."""

    slope: Expr
    berm_every: Expr | None = None
    berm_width: Expr | None = None
    toe_ditch: DitchDef | None = None
    break_height: Expr | None = None
    lower_slope: Expr | None = None
    zones: tuple[FillZoneDef, ...] = ()


@dataclass(frozen=True)
class SideDef:
    """A side's own rules (`daylight.left`, `daylight.right`, T-257): each one it leaves out is the shared
    rule."""

    cut: CutDef | None = None
    fill: FillDef | None = None


@dataclass(frozen=True)
class DaylightDef:
    start_code: str
    max_reach_m: float
    sample_spacing_m: float
    cut: CutDef
    fill: FillDef
    topsoil_depth: Expr | None
    left: SideDef | None = None
    right: SideDef | None = None


@dataclass(frozen=True)
class OtherTrackDef:
    """A double-track section's other track (T-261): the target role it is bound to, the side it lies on, and
    the parameter that holds the spacing. The side `either` (T-317) is the one the bound track lies on at each
    station.

    The section's one-sided components are written with the other track on the left; `side: right` mirrors
    them, each `left` component placed on the right and each `right` one on the left (`both` stays). At each
    station the spacing parameter takes the bound track's real offset, `|offset|` where the section line meets
    it, so a component written with it follows the real spacing; the value the file or a region gives it is
    then only checked against the real one (`earthworks.double_track`). Where the section line misses the
    track the spacing is 0 and its components follow the alignment itself: the outer half of either track,
    back to back, is the section of one track (T-317)."""

    target: str
    side: str
    spacing: str

    @property
    def sign(self) -> int:
        """+1 when the other track lies on the left, -1 on the right; +1 for `either`, whose components are
        written for the left."""
        return -1 if self.side == "right" else 1


@dataclass(frozen=True, eq=False)
class Section:
    """A loaded, checked section. `sha256` is the SHA-256 of its text, the key the project keeps it under (ADR
    0014's `definition` table)."""

    name: str
    title: str
    mode: str
    note: str
    parameters: tuple[tuple[str, Expr], ...]
    order: tuple[str, ...]
    components: tuple[ComponentDef, ...]
    daylight: DaylightDef | None
    text: str = field(repr=False)
    sha256: str
    source: str
    areas: tuple[AreaDef, ...] = ()
    quantities: tuple[QuantityDef, ...] = ()
    other_track: OtherTrackDef | None = None
    station_names: frozenset[str] = frozenset()
    """The station variables its expressions read (T-262), directly or through a parameter: a section that
    reads none is resolved once per region, as before."""
    sources: Mapping[str, Source] = field(default_factory=dict)
    """Where its parameters' values come from (T-266, ADR 0030), by parameter name."""
    ease: tuple[tuple[str, Expr], ...] = ()
    """The parameters whose steps along the track are spread over a length, with it (T-320)."""

    def sides(self, component: ComponentDef, mirror: int) -> tuple[int, ...]:
        """The instances of a component as the sweep places them: its own sides, or, with `mirror` -1, the
        other ones, where the section's other track lies on the right (T-261)."""
        return component.sides if mirror > 0 else tuple(-side for side in component.sides)

    @property
    def roles(self) -> frozenset[str]:
        """The target roles the section names; each must be bound when the section is assigned."""
        return frozenset(c.target for c in self.components if c.target is not None)

    @property
    def point_targets(self) -> frozenset[str]:
        """The names the points' targets give (T-260): a region may bind each to a line or an alignment, and
        one it does not bind is read as an id."""
        names: set[str] = set()
        for component in self.components:
            for point in component.points:
                if point.target_offset is not None:
                    names.add(point.target_offset.to)
                if point.target_level is not None:
                    names.add(point.target_level.to)
        return frozenset(names)

    @property
    def level_targets(self) -> frozenset[str]:
        """The point target names a level is read from (T-260): an alignment with a profile, or a 3D line."""
        return frozenset(
            point.target_level.to
            for component in self.components
            for point in component.points
            if point.target_level is not None
        )

    def component(self, component_id: str) -> ComponentDef | None:
        for component in self.components:
            if component.id == component_id:
                return component
        return None


@dataclass(frozen=True)
class DitchValues:
    width: float
    depth: float
    slope_in: float
    slope_out: float


@dataclass(frozen=True)
class CutValues:
    """A cut rule in numbers: `slope` and `bench_slope` are gradients (rise over run), lengths are metres. A
    bench falls outward, toward the foot of the slope above it, by `bench_slope × bench_width`."""

    slope: float
    ditch: DitchValues | None = None
    bench_every_m: float | None = None
    bench_width: float = 0.0
    bench_slope: float = 0.0


@dataclass(frozen=True)
class FillZoneValues:
    code: str
    depth: float | None  # metres below the top of the fill; None for the last zone


@dataclass(frozen=True)
class FillValues:
    """A fill rule in numbers: `slope` and `lower_slope` are gradients, lengths are metres. `break_height_m`
    is None for a fill of one slope."""

    slope: float
    berm_every_m: float | None = None
    berm_width: float = 0.0
    toe_ditch: DitchValues | None = None
    break_height_m: float | None = None
    lower_slope: float | None = None
    zones: tuple[FillZoneValues, ...] = ()


@dataclass(frozen=True)
class SideValues:
    """The rules one side uses: its own where the section gives them, else the shared ones."""

    cut: CutValues
    fill: FillValues


@dataclass(frozen=True)
class DaylightValues:
    """A daylight rule in numbers: slopes are gradients (rise over run), lengths are metres. `left` and
    `right` are the sides' rules where the section gives a side a block of its own; `side` gives either."""

    start_code: str
    max_reach_m: float
    sample_spacing_m: float
    cut: CutValues
    fill: FillValues
    topsoil_depth: float
    left: SideValues | None = None
    right: SideValues | None = None

    def side(self, side: int) -> SideValues:
        """The rules of side `side` (1 left, -1 right)."""
        own = self.left if side > 0 else self.right
        return own if own is not None else SideValues(self.cut, self.fill)


@dataclass(frozen=True)
class ComponentValues:
    """A component's point offsets in metres, as the file writes them (outward and up), and the bounds of each
    point's horizontal target in metres (T-260): -inf and inf where it has none."""

    dx: tuple[float, ...]
    dy: tuple[float, ...]
    dx_min: tuple[float, ...] = ()
    dx_max: tuple[float, ...] = ()
    hidden: tuple[int, ...] = ()  # T-317: the links whose `when` is 0
    when: tuple[tuple[int, np.ndarray], ...] = ()  # T-320: the links whose `when` differs between the rows
    tilt: tuple[tuple[float, float], ...] = ()  # T-320: per point with a `tilt`, its rising and falling share
    back: tuple[float, ...] = ()  # T-320: per point with `falls_to`, its share `back`


@dataclass(frozen=True)
class SectionValues:
    """A section's parameters resolved to SI numbers, and its geometry in numbers. Resolved for many stations
    at once (`RowResolver`), a number that differs between them is an array with one for each; `split_rows`
    divides the stations so that the links they lay are the same, and `split_daylight` so that their daylight
    is."""

    parameters: Mapping[str, float]
    components: tuple[ComponentValues, ...]
    daylight: DaylightValues | None


def rows_of(values: SectionValues, rows: np.ndarray) -> SectionValues:
    """`values` at `rows` only: each array becomes the array at them."""
    return _mapped(values, lambda array: array[rows])


def split_rows(values: SectionValues) -> list[tuple[np.ndarray | None, SectionValues]]:
    """`values` divided into sets of rows that share the links they lay: the rows of each set (None for all of
    them), and its values. The daylight's numbers may still differ in a set (`split_daylight`)."""
    found = [when == 0.0 for c in values.components for _j, when in c.when]
    if not found:
        return [(None, values)]
    sets = []
    for rows in _alike(found):
        kept = rows_of(values, rows)
        components = tuple(
            replace(c, hidden=tuple(sorted([*c.hidden, *(j for j, w in c.when if w[0] == 0.0)])), when=())
            for c in kept.components
        )
        sets.append((rows, replace(kept, components=components)))
    return sets


def split_daylight(
    values: DaylightValues, rows: np.ndarray
) -> list[tuple[np.ndarray | None, DaylightValues]]:
    """The places in `rows`, rows of `values`, that share a daylight rule (None for all of them), each with
    the rule in plain numbers."""
    found: list[np.ndarray] = []
    _mapped(values, lambda array: found.append(array[rows]) or array)
    if not found:
        return [(None, values)]
    return [(at, _mapped(values, lambda a, row=rows[at[0]]: float(a[row]))) for at in _alike(found)]


def _alike(columns: Sequence[np.ndarray]) -> list[np.ndarray]:
    """The rows that hold the same numbers in every column, set by set."""
    table = np.column_stack(columns).astype(np.float64)
    _, inverse = np.unique(table, axis=0, return_inverse=True)
    return [np.nonzero(inverse.reshape(-1) == k)[0] for k in range(int(inverse.max(initial=-1)) + 1)]


def _mapped(value: Any, change: Callable[[np.ndarray], Any]) -> Any:
    """`value` (nested dataclasses, tuples and mappings of numbers) with `change` made to every array."""
    if isinstance(value, np.ndarray):
        return change(value)
    if isinstance(value, tuple):
        return tuple(_mapped(item, change) for item in value)
    if isinstance(value, Mapping):
        return {name: _mapped(item, change) for name, item in value.items()}
    if is_dataclass(value):
        return replace(value, **{f.name: _mapped(getattr(value, f.name), change) for f in fields(value)})
    return value


def _cut(text: str) -> str:
    return text if len(text) <= MESSAGE_LIMIT else text[:MESSAGE_LIMIT] + "…"


def dimension_name(dimension: Dimension) -> str:
    """What a refusal calls a value of this dimension."""
    if dimension == LENGTH:
        return "a length"
    if dimension == DIMENSIONLESS:
        return "a ratio"
    return f"of dimension {dimension}"


class SectionLoader:
    """Loads `section/1` files against the JSON Schema it was given."""

    def __init__(self, schema_text: str) -> None:
        self._schema = Schema()
        self._schema.register(SCHEMA_KIND, SCHEMA_MAJOR, json.loads(schema_text))

    def load(self, text: str, *, source: str) -> Section:
        """The checked section, or `DefinitionError` naming the line of the first problem."""
        definition = load(text, source=source)
        if definition.schema.kind != SCHEMA_KIND:
            raise DefinitionError(
                source, 1, 1, f"{definition.schema} is not a section: a section declares coypu/section/1"
            )
        data = self._schema.validate(definition)
        return _Compiler(definition.document, source, data, text).section()


class _Compiler:
    def __init__(self, document: Any, source: str, data: dict[str, Any], text: str) -> None:
        self.document = document
        self.source = source
        self.data = data
        self.text = text
        self.station_names: set[str] = set()

    def fail(self, path: Sequence[str | int], message: str) -> DefinitionError:
        line, column = locate(self.document, path)
        return DefinitionError(self.source, line, column, _cut(message))

    def keyed_fail(self, path: Sequence[str | int], key: str, **args: Any) -> SectionDefinitionError:
        line, column = locate(self.document, path)
        return SectionDefinitionError(self.source, line, column, keyed(MESSAGES, key, **args))

    def expr(self, text: str, path: Sequence[str | int]) -> Expr:
        try:
            compiled = compile_expr(text)
        except ExpressionError as error:
            raise self.fail(path, f"{_where(path)}: {error.message}") from None
        self.station_names.update(compiled.names & frozenset(STATION_NAMES))
        return compiled

    def section(self) -> Section:
        data = self.data
        raw_parameters = data.get("parameters", {})
        for name in raw_parameters:
            if name in STATION_NAMES:
                raise self.keyed_fail(("parameters", name), "section.station_name", name=name)
        parameters = tuple(
            (name, self.expr(text, ("parameters", name))) for name, text in raw_parameters.items()
        )
        order = self.order(parameters)
        values = self.values(parameters, order)
        for name in TYPE_PARAMETERS:
            if name in raw_parameters and not _names_a_type(name, values[name]):
                raise self.keyed_fail(
                    ("parameters", name),
                    "section.track_type",
                    name=name,
                    options=", ".join(type_options(name)),
                )
        if not _is_a_sleeper(values):
            raise self.keyed_fail(("parameters", SLEEPER_VOLUME), "section.sleeper_volume")
        components = self.components(data["components"], values)
        daylight = self.daylight(data.get("daylight"), components, values)
        areas = self.areas(data.get("areas", []), components)
        quantities = self.quantities(data.get("quantities", {}), values)
        other_track = self.other_track(data.get("other_track"), components, values)
        ease = self.ease(data.get("ease", {}), values, other_track)
        sources = self.sources(data.get("sources"), raw_parameters)
        return Section(
            name=data["name"],
            title=data.get("title", data["name"]),
            mode=data["mode"],
            note=data.get("note", ""),
            parameters=parameters,
            order=order,
            components=components,
            daylight=daylight,
            text=self.text,
            sha256=hashlib.sha256(self.text.encode("utf-8")).hexdigest(),
            source=self.source,
            areas=areas,
            quantities=quantities,
            other_track=other_track,
            station_names=frozenset(self.station_names),
            sources=sources,
            ease=ease,
        )

    def ease(
        self, raw: dict[str, str], scope: Mapping[str, Quantity], other_track: OtherTrackDef | None
    ) -> tuple[tuple[str, Expr], ...]:
        """The parameters whose steps along the track are spread over a length (T-320)."""
        found = []
        for name, text in raw.items():
            path = ("ease", name)
            if name not in self.data.get("parameters", {}):
                raise self.keyed_fail(path, "section.ease_unknown", name=name)
            if name in TYPE_PARAMETERS or (other_track is not None and name == other_track.spacing):
                raise self.keyed_fail(path, "section.ease_stepless", name=name)
            expr = self.expr(text, path)
            try:
                value = expr.evaluate(scope)
            except ExpressionError as error:
                raise self.fail(path, f"{_where(path)}: {error.message}") from None
            if value.dimension != LENGTH or value.value < 0.0:
                raise self.keyed_fail(path, "section.ease_length", name=name)
            found.append((name, expr))
        return tuple(found)

    def sources(self, raw: dict[str, Any] | None, parameters: Mapping[str, Any]) -> dict[str, Source]:
        """The `sources:` map (T-266): each key names a parameter, else it is refused at its line."""
        name = unknown_key(raw, lambda key: key in parameters)
        if name is not None:
            line, column = locate(self.document, ("sources", name), at_key=True)
            raise SectionDefinitionError(self.source, line, column, unknown_message(name))
        return read_sources(raw)

    def other_track(
        self, raw: dict[str, Any] | None, components: tuple[ComponentDef, ...], scope: Mapping[str, Quantity]
    ) -> OtherTrackDef | None:
        """The other track of a double-track section (T-261): its target must be a role a component follows,
        and its spacing a length parameter of the section."""
        if raw is None:
            return None
        target, spacing = raw["target"], raw["spacing"]
        if all(component.target != target for component in components):
            raise self.fail(
                ("other_track", "target"),
                f"no component follows the target '{target}' that other_track names",
            )
        value = None if spacing in STATION_NAMES else scope.get(spacing)
        if value is None:
            raise self.fail(
                ("other_track", "spacing"), f"other_track's spacing '{spacing}' is not a parameter"
            )
        if value.dimension != LENGTH:
            raise self.fail(
                ("other_track", "spacing"),
                f"other_track's spacing '{spacing}' is {dimension_name(value.dimension)}, not a length",
            )
        return OtherTrackDef(target, raw["side"], spacing)

    def areas(self, raw: list[dict[str, Any]], components: tuple[ComponentDef, ...]) -> tuple[AreaDef, ...]:
        """The areas, each a polygon of at least three point codes, every code held by the section as often as
        the polygon names it (ADR 0027 §3). Refused with `section.area_points`."""
        held: Counter[str] = Counter(
            point.code
            for component in components
            for _side in component.sides
            for point in component.points
            if point.code is not None
        )
        result: list[AreaDef] = []
        for i, item in enumerate(raw):
            path: tuple[str | int, ...] = ("areas", i)
            points: tuple[str, ...] = tuple(item["points"])
            if len(points) < 3:
                raise self.keyed_fail(
                    (*path, "points"), "section.area_points", area=item["code"], count=len(points), code=""
                )
            used: Counter[str] = Counter()
            for code in points:
                used[code] += 1
                if used[code] > held[code]:
                    raise self.keyed_fail(
                        (*path, "points"),
                        "section.area_points",
                        area=item["code"],
                        count=len(points),
                        code=code,
                    )
            result.append(AreaDef(item["code"], points, item.get("title", ""), item.get("material", "")))
        return tuple(result)

    def quantities(self, raw: dict[str, str], scope: Mapping[str, Quantity]) -> tuple[QuantityDef, ...]:
        """The quantities, each an expression of a length, an area, a volume, a mass or a count. Checked at
        load with the parameters and a region's length of one metre; refused with `section.quantity_unit`."""
        trial = {**scope, LENGTH_NAME: Quantity(1.0, LENGTH)}
        result: list[QuantityDef] = []
        for name, text in raw.items():
            path: tuple[str | int, ...] = ("quantities", name)
            expr = self.expr(text, path)
            try:
                value = expr.evaluate(trial)
            except ExpressionError as error:
                raise self.fail(path, f"{_where(path)}: {error.message}") from None
            if value.dimension not in QUANTITY_DIMENSIONS:
                raise self.keyed_fail(
                    path, "section.quantity_unit", name=name, dimension=str(value.dimension)
                )
            result.append(QuantityDef(name, expr))
        return tuple(result)

    def order(self, parameters: tuple[tuple[str, Expr], ...]) -> tuple[str, ...]:
        """The parameters in an order where each comes after the ones it names. Refuses an unknown name and a
        cycle, naming the cycle in its order."""
        names = {name for name, _ in parameters}
        uses = {name: sorted(_parameter_names(expr, names)) for name, expr in parameters}
        for name, used in uses.items():
            for other in used:
                if other not in names:
                    raise self.fail(
                        ("parameters", name), f"parameter '{name}' names '{other}', which is not a parameter"
                    )
        return _topological(uses, lambda cycle: self.fail(("parameters", cycle[0]), _cycle_sentence(cycle)))

    def values(self, parameters: tuple[tuple[str, Expr], ...], order: tuple[str, ...]) -> dict[str, Quantity]:
        exprs = dict(parameters)
        scope: dict[str, Quantity] = station_scope()
        for name in order:
            try:
                scope[name] = exprs[name].evaluate(scope)
            except ExpressionError as error:
                raise self.fail(("parameters", name), f"parameter '{name}': {error.message}") from None
        return scope

    def quantity(
        self, expr: Expr, scope: Mapping[str, Quantity], path: Sequence[str | int], dimension: Dimension
    ) -> Quantity:
        try:
            value = expr.evaluate(scope)
        except ExpressionError as error:
            raise self.fail(path, f"{_where(path)}: {error.message}") from None
        if value.dimension != dimension:
            raise self.fail(
                path,
                f"{_where(path)} is {dimension_name(value.dimension)}, not {dimension_name(dimension)} "
                "(a unit error)",
            )
        return value

    def components(
        self, raw: list[dict[str, Any]], scope: Mapping[str, Quantity]
    ) -> tuple[ComponentDef, ...]:
        seen_ids: set[str] = set()
        codes_by_side: dict[int, set[str]] = {1: set(), -1: set()}
        result: list[ComponentDef] = []
        for i, item in enumerate(raw):
            path: tuple[str | int, ...] = ("components", i)
            if item["id"] in seen_ids:
                raise self.fail((*path, "id"), f"two components are called '{item['id']}'")
            seen_ids.add(item["id"])
            attach = item.get("attach", AXIS)
            target = item.get("target")
            if target is not None and attach != AXIS:
                raise self.fail(
                    (*path, "attach"),
                    f"component '{item['id']}' follows a target, so it attaches to the target's axis: "
                    "write attach: axis",
                )
            points = []
            for j, point in enumerate(item["points"]):
                dx = self.expr(point["dx"], (*path, "points", j, "dx"))
                dy = self.expr(point["dy"], (*path, "points", j, "dy"))
                self.quantity(dx, scope, (*path, "points", j, "dx"), LENGTH)
                self.quantity(dy, scope, (*path, "points", j, "dy"), LENGTH)
                where: tuple[str | int, ...] = (*path, "points", j)
                points.append(
                    PointDef(
                        point.get("code"),
                        dx,
                        dy,
                        self.offset_target(point.get("target_offset"), item, scope, where),
                        None if "target_level" not in point else LevelTargetDef(point["target_level"]["to"]),
                        self.extension(point, item, result, where),
                        self.movement(point, item, raw, where),
                        self.meeting(point, item, result, where),
                        self.tilting(point, item, scope, where),
                        self.falling(j, item, raw, scope, where),
                    )
                )
            links = []
            for j, link in enumerate(item.get("links", [])):
                ends = []
                for key in ("from", "to"):
                    end = link[key]
                    index = -1 if end == ATTACH else int(end)
                    if index >= len(points):
                        raise self.fail(
                            (*path, "links", j, key),
                            f"link {j} of '{item['id']}' names point {index}, but the component has "
                            f"{len(points)} point(s)",
                        )
                    ends.append(index)
                if ends[0] == ends[1]:
                    raise self.fail(
                        (*path, "links", j), f"link {j} of '{item['id']}' joins a point to itself"
                    )
                when = None
                if "when" in link:
                    when_path = (*path, "links", j, "when")
                    when = self.expr(link["when"], when_path)
                    self.quantity(when, scope, when_path, DIMENSIONLESS)
                links.append(LinkDef(ends[0], ends[1], link["code"], when))
            component = ComponentDef(
                id=item["id"],
                side=item["side"],
                attach=attach,
                plane=item["plane"],
                target=target,
                points=tuple(points),
                links=tuple(links),
                ends_at=self.endings(item, raw, path),
            )
            if attach != AXIS:
                for side in component.sides:
                    if attach not in codes_by_side[side]:
                        where = "left" if side > 0 else "right"
                        raise self.fail(
                            (*path, "attach"),
                            f"component '{item['id']}' attaches to '{attach}', which no earlier component "
                            f"holds on the {where}",
                        )
            for side in component.sides:
                codes_by_side[side].update(p.code for p in points if p.code is not None)
            result.append(component)
        return tuple(result)

    def tilting(
        self, point: dict[str, Any], component: dict[str, Any], scope: Mapping[str, Quantity], path: Any
    ) -> TiltDef | None:
        """The share of the roll a point's line takes (T-320): on the track plane only, and not of a point
        that another rule places; one that ends on a link (`extend_to`) runs there along its line."""
        raw = point.get("tilt")
        if raw is None:
            return None
        base = (*path, "tilt")
        placed = ("target_offset", "target_level", "moves_with", "meets")
        if component["plane"] != "track" or any(key in point for key in placed):
            raise self.keyed_fail(base, "section.tilt_place", component=component["id"])
        shares = [self.expr(raw[key], (*base, key)) for key in ("rising", "falling")]
        for key, share in zip(("rising", "falling"), shares, strict=True):
            self.quantity(share, scope, (*base, key), DIMENSIONLESS)
        return TiltDef(*shares)

    def falling(
        self,
        j: int,
        component: dict[str, Any],
        raw: Sequence[dict[str, Any]],
        scope: Mapping[str, Quantity],
        path: Any,
    ) -> FallDef | None:
        """The level a point's line runs down to (T-320): of a point between two others, in a component that
        hangs from an axis, and neither it nor the next one placed by another rule."""
        points = component["points"]
        named = points[j].get("falls_to")
        if named is None:
            return None
        base = (*path, "falls_to")
        held = next((item for item in raw if item["id"] == named["component"]), None)
        placed = ("target_offset", "target_level", "extend_to", "moves_with", "meets", "falls_to")
        around = [
            *points[j + 1 : j + 2],
            {key: value for key, value in points[j].items() if key != "falls_to"},
        ]
        if (
            not 0 < j < len(points) - 1
            or component.get("attach", AXIS) != AXIS
            or any(key in point for key in placed for point in around)
        ):
            raise self.keyed_fail(base, "section.falls_to_place", component=component["id"])
        if (
            held is None
            or held is component
            or held["side"] == "both"
            or named["point"] >= len(held["points"])
        ):
            raise self.keyed_fail(
                base,
                "section.falls_to_unknown",
                component=component["id"],
                name=named["component"],
                point=named["point"],
            )
        back = named.get("back")
        share = None if back is None else self.expr(back, (*base, "back"))
        if share is not None:
            self.quantity(share, scope, (*base, "back"), DIMENSIONLESS)
        return FallDef(named["component"], named["point"], share)

    def endings(
        self, component: dict[str, Any], raw: Sequence[dict[str, Any]], path: tuple[str | int, ...]
    ) -> tuple[str, ...]:
        """The components whose lines end this one (T-320), earlier or later in the file."""
        names = tuple(component.get("ends_at", ()))
        known = {item["id"] for item in raw} - {component["id"]}
        for j, name in enumerate(names):
            if name not in known:
                raise self.keyed_fail(
                    (*path, "ends_at", j), "section.ends_at_unknown", component=component["id"], name=name
                )
        return names

    def extension(
        self,
        point: dict[str, Any],
        component: dict[str, Any],
        earlier: Sequence[ComponentDef],
        path: tuple[str | int, ...],
    ) -> ExtendDef | None:
        """The link a point's line ends on (T-303): one between two points of an earlier component that is on
        every side this one is. A point follows a link or a target, not both."""
        raw = point.get("extend_to")
        if raw is None:
            return None
        base = (*path, "extend_to")
        name, link = raw["component"], raw["link"]
        if "target_offset" in point or "target_level" in point:
            raise self.fail(base, f"a point of '{component['id']}' has a target and extend_to: write one")
        held = next((item for item in earlier if item.id == name), None)
        if held is None:
            raise self.fail(
                (*base, "component"),
                f"a point of '{component['id']}' ends on '{name}', which is no earlier component",
            )
        if held.side not in ("both", component["side"]):
            raise self.fail(
                (*base, "component"),
                f"a point of '{component['id']}' ends on '{name}', which is only on the {held.side}",
            )
        if link >= len(held.links) or min(held.links[link].start, held.links[link].end) < 0:
            raise self.fail(
                (*base, "link"),
                f"a point of '{component['id']}' ends on link {link} of '{name}', which has no such link "
                "between two of its points",
            )
        return ExtendDef(name, link, bool(raw.get("within", False)))

    def meeting(
        self,
        point: dict[str, Any],
        component: dict[str, Any],
        earlier: Sequence[ComponentDef],
        path: tuple[str | int, ...],
    ) -> MeetDef | None:
        """The point a point lies on (T-317): one of an earlier component that is on one side only."""
        raw = point.get("meets")
        if raw is None:
            return None
        base = (*path, "meets")
        name, index = raw["component"], raw["point"]
        if any(key in point for key in ("target_offset", "target_level", "extend_to", "moves_with")):
            raise self.fail(
                base, f"a point of '{component['id']}' meets a point and follows another: write one"
            )
        held = next((item for item in earlier if item.id == name), None)
        if held is None or held.side == "both" or index >= len(held.points):
            raise self.fail(
                base,
                f"a point of '{component['id']}' meets point {index} of '{name}', which is no point of an "
                "earlier component on one side",
            )
        return MeetDef(name, index)

    def movement(
        self,
        point: dict[str, Any],
        component: dict[str, Any],
        components: Sequence[dict[str, Any]],
        path: tuple[str | int, ...],
    ) -> MoveDef | None:
        """The point a point moves out with (T-317): one that ends on a link, of a component that hangs from
        an axis and is on every side this one is. A component between the two may not hang from the moved
        point, which has its place only after the named one."""
        raw = point.get("moves_with")
        if raw is None:
            return None
        base = (*path, "moves_with")
        name, index = raw["component"], raw["point"]
        if any(key in point for key in ("target_offset", "target_level", "extend_to")):
            raise self.fail(
                base, f"a point of '{component['id']}' has a target or extend_to and moves_with: write one"
            )
        order = [item["id"] for item in components]
        if name == component["id"] or name not in order:
            raise self.fail(
                (*base, "component"),
                f"a point of '{component['id']}' moves with '{name}', which is no other component",
            )
        held = components[order.index(name)]
        if held["side"] not in ("both", component["side"]):
            raise self.fail(
                (*base, "component"),
                f"a point of '{component['id']}' moves with '{name}', which is only on the {held['side']}",
            )
        if index >= len(held["points"]) or "extend_to" not in held["points"][index]:
            raise self.fail(
                (*base, "point"),
                f"a point of '{component['id']}' moves with point {index} of '{name}', which has no such "
                "point that ends on a link (extend_to)",
            )
        if held.get("attach", AXIS) != AXIS:
            raise self.fail(
                (*base, "component"),
                f"a point of '{component['id']}' moves with '{name}', which hangs from '{held['attach']}', "
                "not from an axis",
            )
        between = components[order.index(component["id"]) + 1 : order.index(name)]
        code = point.get("code")
        for item in between:
            if code is not None and item.get("attach", AXIS) == code:
                raise self.fail(
                    base,
                    f"component '{item['id']}' hangs from '{code}' before '{name}' has given it its place: "
                    f"write '{item['id']}' after '{name}'",
                )
        return MoveDef(name, index)

    def offset_target(
        self,
        raw: dict[str, Any] | None,
        component: dict[str, Any],
        scope: Mapping[str, Quantity],
        path: tuple[str | int, ...],
    ) -> OffsetTargetDef | None:
        """A point's horizontal target (T-260), its side one the component has, its bounds lengths with the
        minimum not above the maximum."""
        if raw is None:
            return None
        base = (*path, "target_offset")
        side = 1 if raw["side"] == "left" else -1
        if component["side"] != "both" and component["side"] != raw["side"]:
            raise self.keyed_fail(
                (*base, "side"),
                "section.target_side",
                component=component["id"],
                side=raw["side"],
                held=component["side"],
            )
        bounds: dict[str, Expr | None] = {"min": None, "max": None}
        values: dict[str, float] = {}
        for key in bounds:
            if key in raw:
                expr = self.expr(raw[key], (*base, key))
                values[key] = self.quantity(expr, scope, (*base, key), LENGTH).value
                bounds[key] = expr
        if "min" in values and "max" in values and values["min"] > values["max"]:
            raise self.keyed_fail(
                (*base, "min"),
                "section.target_bounds",
                component=component["id"],
                low=values["min"],
                high=values["max"],
            )
        return OffsetTargetDef(raw["to"], side, bounds["min"], bounds["max"])

    def daylight(
        self, raw: dict[str, Any] | None, components: tuple[ComponentDef, ...], scope: Mapping[str, Quantity]
    ) -> DaylightDef | None:
        if raw is None:
            return None
        start = raw["from"]
        codes = {p.code for c in components for p in c.points if p.code is not None}
        if start not in codes:
            raise self.fail(
                ("daylight", "from"), f"the daylight starts from '{start}', which no component holds"
            )
        spacing = float(raw.get("sample_spacing_m", DEFAULT_SAMPLE_SPACING_M))
        reach = float(raw["max_reach_m"])
        if reach / spacing > MAX_SAMPLES_PER_SIDE:
            raise self.fail(
                ("daylight", "max_reach_m"),
                f"more than {MAX_SAMPLES_PER_SIDE} samples a side: raise sample_spacing_m or lower "
                "max_reach_m",
            )

        def positive(path: tuple[str | int, ...], dimension: Dimension, *, zero: bool = False) -> Expr:
            node: Any = raw
            for key in path[1:]:
                node = node[key]
            expr = self.expr(node, path)
            value = self.quantity(expr, scope, path, dimension).value
            if not (value > 0.0 or (zero and value == 0.0)):
                rule = "at least 0" if zero else "above 0"
                raise self.fail(path, f"{_where(path)} must be {rule}")
            return expr

        def ditch_of(base: tuple[str | int, ...]) -> DitchDef:
            return DitchDef(
                width=positive((*base, "width"), LENGTH, zero=True),
                depth=positive((*base, "depth"), LENGTH),
                slope_in=positive((*base, "slope_in"), DIMENSIONLESS),
                slope_out=positive((*base, "slope_out"), DIMENSIONLESS),
            )

        def step(path: tuple[str | int, ...]) -> Expr | float:
            """A height step (`bench_every_m`, `berm_every_m`): a number of metres, or a length expression."""
            node: Any = raw
            for key in path[1:]:
                node = node[key]
            return float(node) if not isinstance(node, str) else positive(path, LENGTH)

        def cut_of(base: tuple[str | int, ...]) -> CutDef:
            node: Any = raw
            for key in base[1:]:
                node = node[key]
            return CutDef(
                slope=positive((*base, "slope"), DIMENSIONLESS),
                ditch=ditch_of((*base, "ditch")) if "ditch" in node else None,
                bench_every=step((*base, "bench_every_m")) if "bench_every_m" in node else None,
                bench_width=positive((*base, "bench_width"), LENGTH, zero=True)
                if "bench_width" in node
                else None,
                bench_slope=positive((*base, "bench_slope"), DIMENSIONLESS, zero=True)
                if "bench_slope" in node
                else None,
            )

        def zones_of(raw_zones: list[dict[str, Any]], base: tuple[str | int, ...]) -> tuple[FillZoneDef, ...]:
            if len(base) != 2:
                raise self.keyed_fail(base, "section.fill_zones_side", side=str(base[1]))
            zones: list[FillZoneDef] = []
            above = 0.0
            for i, item in enumerate(raw_zones):
                path = (*base, "zones", i)
                code, last = item["code"], i == len(raw_zones) - 1
                if any(zone.code == code for zone in zones):
                    raise self.keyed_fail((*path, "code"), "section.fill_zone_twice", code=code)
                if last == ("depth" in item):
                    raise self.keyed_fail(path, "section.fill_zone_depth", code=code)
                depth = None if last else positive((*path, "depth"), LENGTH)
                if depth is not None:
                    value = depth.evaluate(scope).value
                    if not value > above:
                        raise self.keyed_fail((*path, "depth"), "section.fill_zone_order", code=code)
                    above = value
                zones.append(FillZoneDef(code, depth, item.get("title", ""), item.get("material", "")))
            return tuple(zones)

        def fill_of(base: tuple[str | int, ...]) -> FillDef:
            node: Any = raw
            for key in base[1:]:
                node = node[key]
            side = "shared" if len(base) == 2 else str(base[1])
            has_break = [key in node for key in ("break_height", "lower_slope")]
            if any(has_break) and not all(has_break):
                present = "break_height" if has_break[0] else "lower_slope"
                raise self.keyed_fail((*base, present), "section.fill_break_pair", side=side)
            if all(has_break) and "berm_every_m" in node:
                raise self.keyed_fail((*base, "break_height"), "section.fill_break_berms", side=side)
            return FillDef(
                slope=positive((*base, "slope"), DIMENSIONLESS),
                berm_every=step((*base, "berm_every_m")) if "berm_every_m" in node else None,
                berm_width=positive((*base, "berm_width"), LENGTH, zero=True)
                if "berm_width" in node
                else None,
                toe_ditch=ditch_of((*base, "toe_ditch")) if "toe_ditch" in node else None,
                break_height=positive((*base, "break_height"), LENGTH) if all(has_break) else None,
                lower_slope=positive((*base, "lower_slope"), DIMENSIONLESS) if all(has_break) else None,
                zones=zones_of(node["zones"], base) if "zones" in node else (),
            )

        def side_of(name: str) -> SideDef | None:
            block = raw.get(name)
            if block is None:
                return None
            return SideDef(
                cut=cut_of(("daylight", name, "cut")) if "cut" in block else None,
                fill=fill_of(("daylight", name, "fill")) if "fill" in block else None,
            )

        topsoil = None
        if "topsoil_depth" in raw:
            topsoil = positive(("daylight", "topsoil_depth"), LENGTH, zero=True)
        return DaylightDef(
            start_code=start,
            max_reach_m=reach,
            sample_spacing_m=spacing,
            cut=cut_of(("daylight", "cut")),
            fill=fill_of(("daylight", "fill")),
            topsoil_depth=topsoil,
            left=side_of("left"),
            right=side_of("right"),
        )


def _where(path: Sequence[str | int]) -> str:
    return "/".join(str(segment) for segment in path)


def _parameter_names(expr: Expr, parameters: Container[str]) -> frozenset[str]:
    """The names an expression reads besides the station variables and the track's type names: the parameters
    it depends on. A type name that is one of the section's `parameters` is that parameter."""
    return frozenset(
        name
        for name in expr.names
        if name not in STATION_NAMES and (name in parameters or name not in TYPE_VALUES)
    )


def _names_a_type(name: str, value: Quantity) -> bool:
    """Whether `value` is one of the names the track's type parameter `name` takes (T-279)."""
    return value.dimension == DIMENSIONLESS and type_name(name, value.value) is not None


def _is_a_sleeper(values: Mapping[str, Quantity | Rows]) -> bool:
    """Whether the volume a section gives its sleeper, if any, is one a sleeper can have (T-322): above 0,
    and at most `LARGEST_SLEEPER_M3`, so that a slip such as `30 m3` does not empty the bed."""
    given = values.get(SLEEPER_VOLUME)
    if given is None:
        return True
    least, most = np.min(given.value), np.max(given.value)
    return bool(given.dimension == VOLUME and 0.0 < least and most <= LARGEST_SLEEPER_M3)


def station_scope(
    cant_side: float = 0.0,
    curve_side: float = 0.0,
    cant_m: float = 0.0,
    curve_radius: float = 0.0,
    other_curve_side: float | None = None,
    other_curve_radius: float | None = None,
) -> dict[str, Quantity]:
    """The names every expression reads besides the parameters: the station variables as quantities (T-262,
    `STATION_NAMES`), the sides plain numbers, the cant and the radii lengths, and the track's type names
    (T-279, `TYPE_VALUES`), which a parameter of the same name replaces. An other track that is not given
    bends as the own one."""
    other_side = curve_side if other_curve_side is None else other_curve_side
    other_radius = curve_radius if other_curve_radius is None else other_curve_radius
    return {
        **{name: Quantity(value, DIMENSIONLESS) for name, value in TYPE_VALUES.items()},
        CANT_SIDE: Quantity(float(cant_side), DIMENSIONLESS),
        CURVE_SIDE: Quantity(float(curve_side), DIMENSIONLESS),
        CANT_M: Quantity(float(cant_m), LENGTH),
        CURVE_RADIUS: Quantity(float(curve_radius), LENGTH),
        OTHER_CURVE_SIDE: Quantity(float(other_side), DIMENSIONLESS),
        OTHER_CURVE_RADIUS: Quantity(float(other_radius), LENGTH),
    }


def _cycle_sentence(cycle: Sequence[str]) -> str:
    return "the parameters form a cycle: " + " -> ".join([*cycle, cycle[0]])


def _topological(uses: Mapping[str, Sequence[str]], fail) -> tuple[str, ...]:
    """Depth-first order of `uses` (name -> the names it uses), in the order of the names; `fail(cycle)`
    builds the exception for a cycle."""
    state: dict[str, int] = {}
    order: list[str] = []
    for root in uses:
        if state.get(root) == 2:
            continue
        stack: list[tuple[str, int]] = [(root, 0)]
        path: list[str] = [root]
        state[root] = 1
        while stack:
            name, index = stack[-1]
            used = uses[name]
            if index < len(used):
                stack[-1] = (name, index + 1)
                other = used[index]
                if state.get(other) == 1:
                    raise fail(path[path.index(other) :])
                if state.get(other) != 2:
                    state[other] = 1
                    stack.append((other, 0))
                    path.append(other)
                continue
            state[name] = 2
            order.append(name)
            stack.pop()
            path.pop()
    return tuple(order)


# --- resolving the numbers --------------------------------------------------------------------------------


StationValues = tuple[float, ...]
"""The station variables at one station (T-262), in the order of `STATION_NAMES`; one left out is 0."""


def station_names_of(section: Section, overrides: Mapping[str, str] | None = None) -> frozenset[str]:
    """The station variables a section reads with a region's `overrides` (T-262): its own, and those the
    overrides' texts name. A text that does not parse names none here; `resolve` refuses it."""
    names = set(section.station_names)
    for text in (overrides or {}).values():
        try:
            names.update(compile_expr(text).names & frozenset(STATION_NAMES))
        except ExpressionError:
            continue
    return frozenset(names)


def resolve(
    section: Section,
    overrides: Mapping[str, str] | None = None,
    station: StationValues | None = None,
    given: Mapping[str, Quantity] | None = None,
) -> SectionValues:
    """The section's numbers, with `overrides` (parameter name -> expression text) in place of its own
    expressions, the values `given` in place of either (T-320), and the station variables at `station` (all 0
    when it is None). Raises `SectionError` with its sentence for an unknown parameter, a cycle, a unit error,
    an override of another dimension, or a value the section refuses. `RowResolver` answers the same for many
    stations at once."""
    return _numbers(section, _scope_of(section, overrides, station, given))


@dataclass(frozen=True, eq=False)
class RowResolver:
    """A region's section, its overrides applied, ready to be resolved at many stations at once (T-320). Its
    numbers are, row by row and to the bit, those `resolve` gives at each station."""

    section: Section
    exprs: Mapping[str, Expr]
    order: tuple[str, ...]

    @staticmethod
    def of(section: Section, overrides: Mapping[str, str] | None = None) -> RowResolver:
        exprs = {**dict(section.parameters), **{n: compile_expr(t) for n, t in (overrides or {}).items()}}
        uses = {name: sorted(_parameter_names(expr, exprs)) for name, expr in exprs.items()}
        order = _topological(uses, lambda path: SectionError(_cycle_sentence(path)))
        return RowResolver(section, exprs, order)

    def scope(
        self, given: Mapping[str, Value], names: Iterable[str] | None = None
    ) -> dict[str, Quantity | Rows]:
        """The parameters' values, or those behind `names`: `given` holds the station variables that are not
        0, and the values that take the place of a parameter's expression."""
        scope: dict[str, Quantity | Rows] = {**station_scope(), **given}
        for other, own in zip(OTHER_NAMES, (CURVE_SIDE, CURVE_RADIUS), strict=True):
            if own in given and other not in given:
                scope[other] = given[own]
        for name in self.order if names is None else self.behind(names):
            if name in given:
                continue
            try:
                scope[name] = evaluate_rows(self.exprs[name], scope)
            except ExpressionError as error:
                raise SectionError(f"parameter '{name}' of '{self.section.name}': {error.message}") from None
        return scope

    def values(self, given: Mapping[str, Value]) -> SectionValues:
        """`resolve` at every station of `given`'s rows: a number that differs between them is an array."""
        scope = self.scope(given)
        if not _is_a_sleeper(scope):
            raise SectionError(MESSAGES["section.sleeper_volume"])
        return _numbers(self.section, scope)

    def behind(self, names: Iterable[str]) -> list[str]:
        """The parameters `names` and all they read, in the order they are resolved."""
        wanted: set[str] = set()
        todo = list(names)
        while todo:
            name = todo.pop()
            if name not in wanted:
                wanted.add(name)
                todo.extend(_parameter_names(self.exprs[name], self.exprs))
        return [name for name in self.order if name in wanted]


def parameter_dimensions(section: Section) -> dict[str, Dimension]:
    """The dimension of each parameter, as the file's own expressions give it."""
    scope = _scope_of(section, None)
    return {name: scope[name].dimension for name in section.order}


def quantities_of(
    section: Section,
    overrides: Mapping[str, str] | None,
    length_m: float,
    lengths: Mapping[str, float] | None = None,
) -> dict[str, Quantity]:
    """The section's quantities for a region of `length_m` metres, with the region's `overrides` in place of
    its parameters' expressions: each name to its value, with its dimension (ADR 0027 §3). `lengths` gives
    a quantity a length of its own, by name: less a junction's range (T-297). Empty when the section
    declares none. A value that has no number raises a keyed `MessageError`
    (`section.quantity_value`)."""
    if not section.quantities:
        return {}
    scope: dict[str, Quantity] = dict(_scope_of(section, overrides))
    result: dict[str, Quantity] = {}
    for item in section.quantities:
        scope[LENGTH_NAME] = Quantity((lengths or {}).get(item.name, length_m), LENGTH)
        try:
            result[item.name] = item.expr.evaluate(scope)
        except ExpressionError as error:
            raise keyed(
                MESSAGES, "section.quantity_value", name=item.name, section=section.name, reason=error.message
            ) from None
    return result


def _scope_of(
    section: Section,
    overrides: Mapping[str, str] | None,
    station: StationValues | None = None,
    given: Mapping[str, Quantity] | None = None,
) -> dict[str, Quantity]:
    """The section's parameters as quantities, with the overrides and the values `given` applied, and the
    station variables (see `resolve`)."""
    if given:
        resolver = RowResolver.of(section, overrides)
        names = dict(zip(STATION_NAMES, station or (), strict=False))
        return resolver.scope({**{n: station_scope(**{n: v})[n] for n, v in names.items()}, **given})
    exprs = dict(section.parameters)
    seed = station_scope(*station) if station is not None else station_scope()
    defaults = _scope(section, exprs, section.order, seed=seed)
    for name, text in (overrides or {}).items():
        if name not in exprs:
            raise SectionError(f"'{section.name}' has no parameter '{name}' to override")
        try:
            exprs[name] = compile_expr(text)
        except ExpressionError as error:
            raise SectionError(f"the override of '{name}': {error.message}") from None
    if overrides:
        uses = {name: sorted(_parameter_names(expr, exprs)) for name, expr in exprs.items()}
        for name, used in uses.items():
            unknown = [other for other in used if other not in exprs]
            if unknown:
                raise SectionError(f"the override of '{name}' names '{unknown[0]}', which is not a parameter")

        def cycle(path: Sequence[str]) -> SectionError:
            return SectionError(_cycle_sentence(path))

        order = _topological(uses, cycle)
        return _scope(section, exprs, order, {name: defaults[name] for name in overrides}, seed)
    return defaults


def _scope(
    section: Section,
    exprs: Mapping[str, Expr],
    order: Sequence[str],
    replaced: Mapping[str, Quantity] | None = None,
    seed: Mapping[str, Quantity] | None = None,
) -> dict[str, Quantity]:
    """The parameters' values in `order`, after the station variables of `seed`. An override (`replaced`
    holds the value it replaces) must keep its parameter's dimension; it is checked before any parameter that
    uses it."""
    scope: dict[str, Quantity] = dict(seed) if seed is not None else station_scope()
    for name in order:
        try:
            scope[name] = exprs[name].evaluate(scope)
        except ExpressionError as error:
            raise SectionError(f"parameter '{name}' of '{section.name}': {error.message}") from None
        if replaced and name in replaced and scope[name].dimension != replaced[name].dimension:
            raise SectionError(
                f"the override of '{name}' is {dimension_name(scope[name].dimension)}, but the parameter "
                f"is {dimension_name(replaced[name].dimension)} (a unit error)"
            )
        if replaced and name in replaced and name in TYPE_PARAMETERS and not _names_a_type(name, scope[name]):
            options = ", ".join(type_options(name))
            raise SectionError(render(MESSAGES, "section.track_type", {"name": name, "options": options}))
    if not _is_a_sleeper(scope):
        raise SectionError(MESSAGES["section.sleeper_volume"])
    return scope


def _value(
    section: Section, expr: Expr, scope: Mapping[str, Quantity | Rows], what: str, dimension: Dimension
) -> float:
    """The number of `expr`, or, in a scope that holds `Rows` (`RowResolver`), an array of them."""
    try:
        value = evaluate_rows(expr, scope)
    except ExpressionError as error:
        raise SectionError(f"{what} of '{section.name}': {error.message}") from None
    if value.dimension != dimension:
        raise SectionError(
            f"{what} of '{section.name}' is {dimension_name(value.dimension)}, not "
            f"{dimension_name(dimension)} (a unit error)"
        )
    return value.value


SHARE_PARAMETERS: Final = ("bed_split",)
"""The parameters that say how far one shape has become another: a number from 0 to 1 (T-320)."""


def _check_shares(section: Section, scope: Mapping[str, Quantity | Rows]) -> None:
    for name in SHARE_PARAMETERS:
        held = np.asarray(scope[name].value if name in section.order else 0.0)
        beyond = held[(held < 0.0) | (held > 1.0)]
        if len(beyond):
            raise SectionMessageError(
                "section.share_range", name=name, section=section.name, value=float(beyond[0])
            )


def _numbers(section: Section, scope: Mapping[str, Quantity | Rows]) -> SectionValues:
    _check_shares(section, scope)
    components = []
    for component in section.components:
        dx = tuple(
            _value(section, p.dx, scope, f"dx of point {j} of '{component.id}'", LENGTH)
            for j, p in enumerate(component.points)
        )
        dy = tuple(
            _value(section, p.dy, scope, f"dy of point {j} of '{component.id}'", LENGTH)
            for j, p in enumerate(component.points)
        )
        laid = {
            j: _value(section, link.when, scope, f"when of link {j} of '{component.id}'", DIMENSIONLESS)
            for j, link in enumerate(component.links)
            if link.when is not None
        }
        hidden = tuple(j for j, when in laid.items() if not np.ndim(when) and when == 0.0)
        varying = tuple((j, when) for j, when in laid.items() if np.ndim(when))
        tilt = tuple(
            tuple(
                _value(section, share, scope, f"tilt of point {j} of '{component.id}'", DIMENSIONLESS)
                for share in (p.tilt.rising, p.tilt.falling)
            )
            for j, p in enumerate(component.points)
            if p.tilt is not None
        )
        back = tuple(
            0.0
            if p.falls_to.back is None
            else _value(section, p.falls_to.back, scope, f"back of '{component.id}'", DIMENSIONLESS)
            for j, p in enumerate(component.points)
            if p.falls_to is not None
        )
        if not any(p.target_offset is not None for p in component.points):
            components.append(ComponentValues(dx, dy, hidden=hidden, when=varying, tilt=tilt, back=back))
            continue
        bounds: list[tuple[float, float]] = []
        for j, p in enumerate(component.points):
            target = p.target_offset
            low, high = -math.inf, math.inf
            if target is not None and target.min is not None:
                low = _value(
                    section, target.min, scope, f"the target minimum of point {j} of '{component.id}'", LENGTH
                )
            if target is not None and target.max is not None:
                high = _value(
                    section, target.max, scope, f"the target maximum of point {j} of '{component.id}'", LENGTH
                )
            if np.any(np.greater(low, high)):
                low, high = np.broadcast_arrays(low, high)
                worst = int(np.argmax(low - high))
                low, high = float(low.flat[worst]), float(high.flat[worst])
                raise SectionError(
                    render(
                        MESSAGES,
                        "section.target_bounds",
                        {"component": component.id, "low": low, "high": high},
                    )
                )
            bounds.append((low, high))
        low_bounds, high_bounds = zip(*bounds, strict=True)
        components.append(ComponentValues(dx, dy, low_bounds, high_bounds, hidden, varying, tilt, back))
    daylight = None
    rule = section.daylight
    if rule is not None:

        def positive(expr: Expr, what: str, dimension: Dimension, *, zero: bool = False) -> float:
            value = _value(section, expr, scope, what, dimension)
            if not np.all(np.greater_equal(value, 0.0) if zero else np.greater(value, 0.0)):
                raise SectionError(
                    f"{what} of '{section.name}' must be {'at least 0' if zero else 'above 0'}"
                )
            return value

        def ditch_of(ditch: DitchDef | None, what: str) -> DitchValues | None:
            if ditch is None:
                return None
            return DitchValues(
                width=positive(ditch.width, f"the {what} width", LENGTH, zero=True),
                depth=positive(ditch.depth, f"the {what} depth", LENGTH),
                slope_in=positive(ditch.slope_in, f"the {what}'s inner slope", DIMENSIONLESS),
                slope_out=positive(ditch.slope_out, f"the {what}'s outer slope", DIMENSIONLESS),
            )

        def step(value: Expr | float | None, what: str) -> float | None:
            if value is None or isinstance(value, float):
                return value
            return positive(value, what, LENGTH)

        def cut_of(cut: CutDef) -> CutValues:
            return CutValues(
                slope=positive(cut.slope, "the cut slope", DIMENSIONLESS),
                ditch=ditch_of(cut.ditch, "ditch"),
                bench_every_m=step(cut.bench_every, "the bench height"),
                bench_width=0.0
                if cut.bench_width is None
                else positive(cut.bench_width, "the bench width", LENGTH, zero=True),
                bench_slope=0.0
                if cut.bench_slope is None
                else positive(cut.bench_slope, "the bench slope", DIMENSIONLESS, zero=True),
            )

        def zones_of(zones: tuple[FillZoneDef, ...]) -> tuple[FillZoneValues, ...]:
            found: list[FillZoneValues] = []
            above = 0.0
            for zone in zones:
                depth = None
                if zone.depth is not None:
                    depth = positive(zone.depth, f"the depth of the fill's zone '{zone.code}'", LENGTH)
                    if not np.all(np.greater(depth, above)):
                        raise SectionError(render(MESSAGES, "section.fill_zone_order", {"code": zone.code}))
                    above = depth
                found.append(FillZoneValues(zone.code, depth))
            return tuple(found)

        def fill_of(fill: FillDef) -> FillValues:
            return FillValues(
                slope=positive(fill.slope, "the fill slope", DIMENSIONLESS),
                berm_every_m=step(fill.berm_every, "the berm height"),
                berm_width=0.0
                if fill.berm_width is None
                else positive(fill.berm_width, "the berm width", LENGTH, zero=True),
                toe_ditch=ditch_of(fill.toe_ditch, "toe ditch"),
                break_height_m=None
                if fill.break_height is None
                else positive(fill.break_height, "the fill's break height", LENGTH),
                lower_slope=None
                if fill.lower_slope is None
                else positive(fill.lower_slope, "the fill's lower slope", DIMENSIONLESS),
                zones=zones_of(fill.zones),
            )

        shared_cut, shared_fill = cut_of(rule.cut), fill_of(rule.fill)

        def side_of(side: SideDef | None) -> SideValues | None:
            if side is None:
                return None
            return SideValues(
                cut=shared_cut if side.cut is None else cut_of(side.cut),
                fill=shared_fill if side.fill is None else fill_of(side.fill),
            )

        daylight = DaylightValues(
            start_code=rule.start_code,
            max_reach_m=rule.max_reach_m,
            sample_spacing_m=rule.sample_spacing_m,
            cut=shared_cut,
            fill=shared_fill,
            topsoil_depth=0.0
            if rule.topsoil_depth is None
            else positive(rule.topsoil_depth, "the topsoil depth", LENGTH, zero=True),
            left=side_of(rule.left),
            right=side_of(rule.right),
        )
    return SectionValues(
        parameters={name: scope[name].value for name in section.order},
        components=tuple(components),
        daylight=daylight,
    )


def check_transition(previous: Section, section: Section) -> None:
    """Refuses a transition between two sections whose components do not correspond: a component that only
    one of them holds, or one whose side, plane, target, attach, points or links differ (ADR 0018 §5). The
    sentence names the component; the user inserts an explicit region instead."""
    before = {c.id: c for c in previous.components}
    after = {c.id: c for c in section.components}
    for name in [*before, *after]:
        if name not in before or name not in after:
            holder, other = (section, previous) if name in after else (previous, section)
            raise SectionError(
                f"component '{name}' exists in '{holder.name}' but not in '{other.name}', so the two cannot "
                "blend over a transition: insert a region of its own instead"
            )
        a, b = before[name], after[name]
        shape_a = (
            a.side,
            a.plane,
            a.target,
            a.attach,
            len(a.points),
            [(k.start, k.end, k.code) for k in a.links],
            _point_targets(a),
            a.ends_at,
        )
        shape_b = (
            b.side,
            b.plane,
            b.target,
            b.attach,
            len(b.points),
            [(k.start, k.end, k.code) for k in b.links],
            _point_targets(b),
            b.ends_at,
        )
        if shape_a != shape_b:
            raise SectionError(
                f"component '{name}' is built differently in '{previous.name}' and '{section.name}', so they "
                "cannot blend over a transition: insert a region of its own instead"
            )
    if (previous.daylight is None) != (section.daylight is None):
        raise SectionError(
            f"only one of '{previous.name}' and '{section.name}' has a daylight, so they cannot blend over a "
            "transition: insert a region of its own instead"
        )
    if previous.daylight is not None and section.daylight is not None:
        a_rule, b_rule = previous.daylight, section.daylight
        if a_rule.start_code != b_rule.start_code or _daylight_shape(a_rule) != _daylight_shape(b_rule):
            raise SectionError(
                f"the daylights of '{previous.name}' and '{section.name}' are built differently, so the two "
                "cannot blend over a transition: insert a region of its own instead"
            )


def _cut_shape(cut: CutDef | None) -> tuple:
    if cut is None:
        return ()
    return (True, cut.ditch is None, cut.bench_every is None)


def _fill_shape(fill: FillDef | None) -> tuple:
    if fill is None:
        return ()
    zones = tuple(zone.code for zone in fill.zones)
    return (True, fill.berm_every is None, fill.toe_ditch is None, fill.break_height is None, zones)


def _daylight_shape(rule: DaylightDef) -> tuple:
    """What two daylights must share to blend: which ditches, benches and berms they have, on which sides."""
    sides = tuple(
        None if side is None else (_cut_shape(side.cut), _fill_shape(side.fill))
        for side in (rule.left, rule.right)
    )
    return (_cut_shape(rule.cut), _fill_shape(rule.fill), sides)


def _point_targets(component: ComponentDef) -> list[tuple]:
    """What a component's points follow (T-260), for the transition check: the name and side of each point's
    horizontal target, the name of its level target, the link its line ends on (T-303), the point it moves
    out with (T-317), whether it takes a share of the roll and the point it falls to the level of
    (T-320)."""
    return [
        (
            None if p.target_offset is None else (p.target_offset.to, p.target_offset.side),
            None if p.target_level is None else p.target_level.to,
            p.extend_to,
            p.moves_with,
            p.meets,
            p.tilt is None,
            None if p.falls_to is None else (p.falls_to.component, p.falls_to.point),
        )
        for p in component.points
    ]


def blend(previous: SectionValues, values: SectionValues, t: float) -> SectionValues:
    """The numbers a fraction `t` of the way from `previous` to `values`: each varies linearly (ADR 0018
    §5). A parameter only one of them holds keeps its own value. They must correspond (`check_transition`).
    `t` may be an array between 0 and 1, one for each row of the values (T-320)."""
    if np.all(np.less_equal(t, 0.0)):
        return previous
    if np.all(np.greater_equal(t, 1.0)):
        return values

    def mix(a: float, b: float) -> float:
        if not np.ndim(a) and not np.ndim(b) and a == b:
            return a
        return (1.0 - t) * a + t * b

    parameters = dict(values.parameters)
    for name, value in previous.parameters.items():
        if name in parameters:
            parameters[name] = mix(value, parameters[name])
        else:
            parameters[name] = value

    def bound(a: float, b: float) -> float:
        if not np.ndim(a) and not np.ndim(b):
            return mix(a, b)
        with np.errstate(invalid="ignore"):
            return np.where(np.equal(a, b), a, mix(a, b))

    components = tuple(
        ComponentValues(
            tuple(mix(a, b) for a, b in zip(ca.dx, cb.dx, strict=True)),
            tuple(mix(a, b) for a, b in zip(ca.dy, cb.dy, strict=True)),
            tuple(bound(a, b) for a, b in zip(ca.dx_min, cb.dx_min, strict=True)),
            tuple(bound(a, b) for a, b in zip(ca.dx_max, cb.dx_max, strict=True)),
            cb.hidden,
            cb.when,
            tuple((mix(a[0], b[0]), mix(a[1], b[1])) for a, b in zip(ca.tilt, cb.tilt, strict=True)),
            tuple(mix(a, b) for a, b in zip(ca.back, cb.back, strict=True)),
        )
        for ca, cb in zip(previous.components, values.components, strict=True)
    )
    daylight = values.daylight
    if previous.daylight is not None and values.daylight is not None:
        a, b = previous.daylight, values.daylight

        def ditch(x: DitchValues | None, y: DitchValues | None) -> DitchValues | None:
            if x is None or y is None:
                return None
            return DitchValues(
                mix(x.width, y.width),
                mix(x.depth, y.depth),
                mix(x.slope_in, y.slope_in),
                mix(x.slope_out, y.slope_out),
            )

        def step(x: float | None, y: float | None) -> float | None:
            return None if x is None or y is None else mix(x, y)

        def cut(x: CutValues, y: CutValues) -> CutValues:
            return CutValues(
                slope=mix(x.slope, y.slope),
                ditch=ditch(x.ditch, y.ditch),
                bench_every_m=step(x.bench_every_m, y.bench_every_m),
                bench_width=mix(x.bench_width, y.bench_width),
                bench_slope=mix(x.bench_slope, y.bench_slope),
            )

        def fill(x: FillValues, y: FillValues) -> FillValues:
            return FillValues(
                slope=mix(x.slope, y.slope),
                berm_every_m=step(x.berm_every_m, y.berm_every_m),
                berm_width=mix(x.berm_width, y.berm_width),
                toe_ditch=ditch(x.toe_ditch, y.toe_ditch),
                break_height_m=step(x.break_height_m, y.break_height_m),
                lower_slope=step(x.lower_slope, y.lower_slope),
                zones=tuple(
                    FillZoneValues(b.code, step(a.depth, b.depth))
                    for a, b in zip(x.zones, y.zones, strict=True)
                ),
            )

        def side(x: SideValues | None, y: SideValues | None) -> SideValues | None:
            if x is None or y is None:
                return y
            return SideValues(cut(x.cut, y.cut), fill(x.fill, y.fill))

        daylight = DaylightValues(
            start_code=b.start_code,
            max_reach_m=max(a.max_reach_m, b.max_reach_m),
            sample_spacing_m=min(a.sample_spacing_m, b.sample_spacing_m),
            cut=cut(a.cut, b.cut),
            fill=fill(a.fill, b.fill),
            topsoil_depth=mix(a.topsoil_depth, b.topsoil_depth),
            left=side(a.left, b.left),
            right=side(a.right, b.right),
        )
    return SectionValues(parameters=parameters, components=components, daylight=daylight)

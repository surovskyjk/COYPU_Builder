"""A section at a station (T-179): its points and links, its daylight, the ground line and the cut and fill.

**The cross-section plane** at station `s` is the vertical plane across the alignment, as in Phase 1
(`docs/data-contracts/earthworks.md`): its points are `(offset, height)`, the offset measured level along
`(-sin θ, cos θ)` from the alignment point, positive to the left of travel, and the height absolute.

**Cant** comes from `lrs.frames`, the one place it is applied (CLAUDE.md, ADR 0006). The frame gives the track
plane's centre (its height depends on the rotation pivot) and its roll. A `track` component's offsets rotate
by the roll about its attach point; on the axis that is the track plane's centre. A `level` component's points
are not rotated, and its axis is the profile point `(0, elevation)`. The pitch tilts the track plane along the
alignment, out of the cross-section plane, so it does not enter the section.

**Targets.** A component with `target: <role>` is placed on the axis of the alignment its region binds to that
role: where the section line crosses that alignment, at that alignment's own frame (its level, roll and
pivot). The crossing is solved on the target's own stations, never read at the reference's station number.

**Earthworks** follow Phase 1's rules, generalised: the ground is sampled at the round offsets of
`sample_spacing_m` out to `max_reach_m`, plus every break of the datum and of the daylight rules, and taken as
linear between samples. The datum is the upper envelope of the `subgrade` links between the daylight start
points, or of the `formation` links in a section with no `subgrade`, and each side's daylight rule beyond
them. So a layer between the subgrade and the formation (a sub-ballast) is a layer alone, never fill as well,
and the cut reaches the bottom of it (T-297). Each side is classed cut or fill by the ground at its start
point, walked outward to its daylight, and the areas are integrated from daylight to daylight, split at every
crossing. The cut leaves out the stripped topsoil, which is the topsoil area's: it is the area below the
ground lowered by `topsoil_depth`. The fill runs to the original ground. A side that finds no ground within
the reach is open: flag 2, and its areas run to the reach. The fill down to the ground without its topsoil is
kept beside it, and the zones of a fill rule that has them (`sections.fills`, T-322).

**Double track (T-261).** A section that names its `other_track` mirrors its one-sided components when the
other track lies on the right (`Section.sides`; with the side `either`, by the side the bound track lies on at
each station, T-317), and at each station its spacing parameter takes the bound
track's real offset, `|offset|` where the section line meets that track, rounded to 1e-6 m: the template is
resolved again for each distinct value, so a parallel track's sections share one. Each section records the
spacing the region declares and the real offset (`CrossSection.other_track`), which the double-track check
compares.

**The other track missing (T-317).** Where the section line misses the other track (a passing loop, a second
track that ends), the alignment runs alone: the spacing is 0 and the other track's components follow the
alignment itself, so the outer halves of the two tracks stand back to back as one track's section
(`_alone`). Every point keeps its code and key, so the areas and the surfaces run through. The section keeps
flag 16. It lies to the side the track has where it is there (`CorridorDesign.other_sides`).

**The path beside a canted bed (T-317).** The cant carries the outer toe of the ballast outward along the
formation. A point with `moves_with` moves by as much (`_shift`), so the formation's edge, the layers under
it and a cable trough keep the path beside the track as wide as on a straight. The daylight and its ditch
start at the moved edge. Where the toe moves inward the point keeps its own offset.

**Structures** (T-195) change the earthworks over their station ranges (`Clearance`, made by
`coypu_design.structures.earthworks`). Strictly inside a `clear` range (a bridge between its abutments, a
tunnel between its portals) a section has no earthworks: no daylight, no areas, flag 32 (`FLAG_STRUCTURE`).
Over a `wall` range the wall's side has a vertical face at its daylight start point in place of its slope: its
daylight is that point at the ground's height, coded `wall`, and the areas stop there.

Pure: numpy and the kernel only. The ground comes in as a callable (`TerrainStack.heights_and_source` in the
server).
"""

from __future__ import annotations

import math
from collections import OrderedDict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from functools import cached_property, partial
from itertools import product
from threading import Lock
from typing import Final, Protocol

import numpy as np

from coypu_design.alignment.alignment_design import ChainageBreak
from coypu_design.earthworks import FLAG_NO_GROUND, FLAG_OPEN_SIDE, FLAG_PARTIAL, FLAG_STRUCTURE, bends_at
from coypu_design.sections.fills import FillZone, Pieces, ZoneAreas, below_crest, zone_areas
from coypu_design.sections.profiles import Profiles, ProfileTable, Ramps, normalised, ramps_of, tables_of
from coypu_design.sections.rows import Rows, Value
from coypu_design.sections.schema import (
    AXIS,
    CANT_M,
    CANT_SIDE,
    CURVE_RADIUS,
    CURVE_SIDE,
    EITHER,
    OTHER_CURVE_RADIUS,
    OTHER_CURVE_SIDE,
    OTHER_NAMES,
    ComponentDef,
    ComponentValues,
    CutValues,
    DaylightValues,
    DitchValues,
    FillValues,
    RowResolver,
    Section,
    SectionError,
    SectionMessageError,
    SectionValues,
    SideValues,
    blend,
    check_transition,
    parameter_dimensions,
    resolve,
    split_daylight,
    split_rows,
    station_names_of,
)
from coypu_kernel.cancel import CancelToken
from coypu_kernel.geometry._common import CURVATURE_EPS
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.cant import RotationPivot
from coypu_kernel.lrs import banking, frames, project_xy
from coypu_params import Dimension, Expr
from coypu_params.units import DIMENSIONLESS, LENGTH

FLAG_TARGET_MISSING: Final = 16
"""A target the section line does not cross at this station: its components are left out, but those of a
double-track section's other track, which then make the other half of the one track (T-317)."""
FLAG_POINT_TARGET_MISSING: Final = 64
"""A point's target line (T-260) the section line does not meet at this station, or a level target with no
level there: the point keeps its own offsets."""
STACK: Final = "stack"
"""The daylight surface of a region that names none: the whole terrain stack's bare ground (T-260)."""
CLEAR: Final = "clear"
WALL: Final = "wall"
WALL_CODE: Final = "wall"
"""The code of a wall's vertical face: a daylight link with a surface of its own (not part of `top`)."""

DATUM_CODES: Final = frozenset({"formation"})
"""The link codes of the formation, the surface the track's layers stand on."""
SUBGRADE_CODES: Final = frozenset({"subgrade"})
"""The link codes the cut and fill are measured to, between the daylight start points, in a section that has
them. Any other section's are measured to its `DATUM_CODES`."""
DITCH_CODE: Final = "ditch"
SLOPE_CODE: Final = "slope"
BERM_CODE: Final = "berm"
DAYLIGHT_CODES: Final = (DITCH_CODE, SLOPE_CODE, BERM_CODE)
"""The codes the daylight gives its own links. The `top` surface takes them as well as the `top` links."""
TOP_CODE: Final = "top"
DAYLIGHT_CODE: Final = "daylight"
STATION_TOL_M: Final = 1e-6
_CHUNK_POINTS: Final = 200_000
_TARGET_ITERATIONS: Final = 30
_TARGET_TOL_M: Final = 1e-9
_EDGE_TOL_M: Final = 1e-9  # a datum link that ends this close to a start point reaches it
_SAMPLE_TOL: Final = 1e-9  # in units of the sample spacing: an offset this close to a break is that break

Heights = Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]
Progress = Callable[[int, int], None]
Check = Callable[[], None]


class TargetLine(Protocol):
    """A line a point aims at (T-260, `coypu_design.sections.targets`): per section line (its centre and its
    left unit normal), the signed offset of the crossing nearest the axis on `side` and its level, NaN where
    there is none."""

    def crossing(
        self, centre: np.ndarray, across: np.ndarray, side: int
    ) -> tuple[np.ndarray, np.ndarray]: ...


@dataclass(frozen=True)
class SectionRegion:
    """A section assigned over `[station_from, station_to]` of an alignment (contract 2). `bindings` maps each
    target role to an alignment id, and each point target name to a line (T-260); `parameter_overrides` maps a
    parameter to an expression that replaces its own, and `parameter_profiles` to its values along the track
    (T-320, `sections.profiles`), a parameter being in one of the two at most. A `transition_m` above 0
    blends the region before into this one over its first `transition_m`. `daylight_surface` names the surface
    the daylight runs to (T-260): `stack`, or a key of `CorridorDesign.surfaces`."""

    station_from: float
    station_to: float
    section: Section
    bindings: tuple[tuple[str, str], ...] = ()
    parameter_overrides: tuple[tuple[str, str], ...] = ()
    transition_m: float = 0.0
    daylight_surface: str = STACK
    parameter_profiles: Profiles = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "station_from", float(self.station_from))
        object.__setattr__(self, "station_to", float(self.station_to))
        object.__setattr__(self, "transition_m", float(self.transition_m))
        for name in ("bindings", "parameter_overrides"):
            value = getattr(self, name)
            pairs = value.items() if isinstance(value, Mapping) else value
            object.__setattr__(self, name, tuple(sorted((str(k), str(v)) for k, v in pairs)))
        object.__setattr__(self, "parameter_profiles", normalised(self.parameter_profiles))

    @property
    def content_key(self) -> tuple:
        """What the region's sections depend on, besides the station: equal keys give equal sections. Of the
        values along the track it holds the names only: the values at a station are in the section's frame
        (`frame_fingerprint`), so an edited table rebuilds only the stations whose values it changes."""
        key = (
            self.section.sha256,
            self.bindings,
            self.parameter_overrides,
            self.transition_m,
            self.daylight_surface,
        )
        return (*key, tuple(name for name, _ in self.parameter_profiles)) if self.parameter_profiles else key

    def line_key(self, name: str) -> str:
        """The line a point target name aims at (T-260): the region's binding of the name, else the name."""
        return dict(self.bindings).get(name, name)

    def binding(self, role: str) -> str | None:
        return dict(self.bindings).get(role)


@dataclass(frozen=True)
class Clearance:
    """What a structure does to the sweep over `[station_from, station_to]` (T-195, contract 3): `clear`
    removes the earthworks strictly inside the range; `wall` gives the side `side` (1 left, -1 right) a
    vertical face over the closed range."""

    station_from: float
    station_to: float
    effect: str
    side: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "station_from", float(self.station_from))
        object.__setattr__(self, "station_to", float(self.station_to))
        if self.effect not in (CLEAR, WALL):
            raise SectionError(f"a clearance is '{CLEAR}' or '{WALL}', not '{self.effect}'")
        if self.effect == WALL and self.side not in (1, -1):
            raise SectionError("a wall stands on side 1 (left) or -1 (right)")

    def holds(self, station: float) -> bool:
        if self.effect == CLEAR:
            return self.station_from + STATION_TOL_M < station < self.station_to - STATION_TOL_M
        return self.station_from - STATION_TOL_M <= station <= self.station_to + STATION_TOL_M


def structure_state(clearances: Sequence[Clearance], station: float) -> tuple:
    """What the structures do to the section at `station`: `()` for nothing, `("clear",)` inside a cleared
    range, else each walled side as `("wall", side)`. A span rebuild reuses a section only in the same
    state."""
    if any(c.effect == CLEAR and c.holds(station) for c in clearances):
        return (CLEAR,)
    sides = sorted({c.side for c in clearances if c.effect == WALL and c.holds(station)})
    return tuple((WALL, side) for side in sides)


@dataclass(frozen=True, eq=False)
class CorridorDesign:
    """Everything a section needs besides the station: the alignment, its regions, the alignments the targets
    are bound to (by id), the ground, the chainage breaks that place the sweep's round stations, and what the
    structures on the alignment do to its earthworks (T-195). `lines` holds the lines the points aim at, by
    key (T-260, `SectionRegion.line_key`), and `surfaces` the heights of each daylight surface but the stack;
    a key that neither holds is a target or a surface with no data."""

    alignment: Alignment
    regions: tuple[SectionRegion, ...]
    targets: Mapping[str, Alignment] = field(default_factory=dict)
    heights: Heights | None = None
    chainage_breaks: tuple[ChainageBreak, ...] = ()
    pivot: RotationPivot | None = None
    structures: tuple[Clearance, ...] = ()
    lines: Mapping[str, TargetLine] = field(default_factory=dict)
    surfaces: Mapping[str, Heights] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "regions", tuple(self.regions))
        object.__setattr__(self, "chainage_breaks", tuple(self.chainage_breaks))
        object.__setattr__(self, "structures", tuple(self.structures))

    @cached_property
    def kept(self) -> _Kept:
        """What the regions and the tracks alone give, shared with the other designs of the same ones."""
        return _kept(self)

    @property
    def prepared(self) -> tuple[_Prepared, ...]:
        return self.kept.prepared

    @property
    def other_sides(self) -> Mapping[str, tuple[np.ndarray, np.ndarray]]:
        """Per alignment that is the other track of a section with the side `either`: stations, and on which
        side it lies there (+1 left, -1 right). A section that misses the track takes the nearest (T-317)."""
        return self.kept.other_sides

    @property
    def ramps(self) -> tuple[Mapping[str, Ramps], ...]:
        """Per region, the ramps of each parameter its section eases (T-320)."""
        return self.kept.ramps


@dataclass(frozen=True, eq=False)
class _Kept:
    """What the evaluation of a design needs from its regions and tracks whatever the station (T-320). A
    section view, a track mesh and a build each make a design of their own, and to find the ramps reads the
    whole region: the next design with the same regions and tracks takes these."""

    design: CorridorDesign  # without its ground, structures, lines and surfaces
    twin: _Kept | None = None  # of a design with the same ramps: they are looked for once, by either's reader

    def ready(self, check: Check) -> None:
        """Works the rest out now, looking for a cancel with `check` on the way: a build does this first, so
        that it can be cancelled from its first moment."""
        check()
        _ = self.prepared, self.other_sides
        check()
        if "ramps" not in vars(self):
            held = None if self.twin is None else vars(self.twin).get("ramps")
            vars(self)["ramps"] = self._ramps(check) if held is None else held
        check()

    def _ramps(self, check: Check) -> tuple[Mapping[str, Ramps], ...]:
        return tuple(_region_ramps(self.design, index, check) for index in range(len(self.design.regions)))

    def near(self, station: float) -> _Kept:
        """The same for one station, with the ramps that reach it alone: a section asked for right after an
        edit does not wait for those of the whole track."""
        if "ramps" in vars(self) or not any(prepared.eased for prepared in self.prepared):
            return self
        found = _Kept(self.design)
        regions = range(len(self.design.regions))
        vars(found).update(
            prepared=self.prepared,
            other_sides=self.other_sides,
            ramps=tuple(_region_ramps(self.design, index, no_check, station) for index in regions),
        )
        return found

    @cached_property
    def prepared(self) -> tuple[_Prepared, ...]:
        return prepare(self.design)

    @cached_property
    def other_sides(self) -> Mapping[str, tuple[np.ndarray, np.ndarray]]:
        design, found = self.design, {}
        for region in design.regions:
            track = region.section.other_track
            bound = None if track is None else region.binding(track.target)
            if track is not None and track.side == EITHER and bound in design.targets and bound not in found:
                found[bound] = _sides_of(design.alignment, design.targets[bound])
        return found

    @cached_property
    def ramps(self) -> tuple[Mapping[str, Ramps], ...]:
        return self._ramps(no_check) if self.twin is None else self.twin.ramps


_KEPT: OrderedDict[tuple, _Kept] = OrderedDict()
_KEPT_LOCK = Lock()
DESIGNS_KEPT: Final = 16


def kept_with(design: CorridorDesign, other: CorridorDesign) -> _Kept:
    """The `_Kept` of `design`, whose ramps are those of `other`."""
    return _kept(design, other.kept)


def _kept(design: CorridorDesign, twin: _Kept | None = None) -> _Kept:
    """The `_Kept` of the design's regions and tracks. The key names its sections and alignments by their
    objects; the entry holds them, so none can be another one at the same address."""
    regions = tuple(
        (id(r.section), *(getattr(r, f.name) for f in fields(r) if f.name != "section"))
        for r in design.regions
    )
    targets = tuple((name, id(line)) for name, line in sorted(design.targets.items()))
    key = (id(design.alignment), design.pivot, regions, targets)
    with _KEPT_LOCK:
        found = _KEPT.get(key)
        if found is None:
            plain = replace(design, heights=None, structures=(), lines={}, surfaces={})
            found = _KEPT[key] = _Kept(plain, twin)
            vars(plain)["kept"] = found
            while len(_KEPT) > DESIGNS_KEPT:
                _KEPT.popitem(last=False)
        _KEPT.move_to_end(key)
        return found


@dataclass(frozen=True)
class _Prepared:
    region: SectionRegion
    values: SectionValues
    previous: SectionValues | None
    resolver: RowResolver
    reads_station: bool = False  # T-262: its section or its overrides read the station variables
    stands_alone: bool = False  # T-317: its section resolves with a spacing of 0, so one track is laid of it
    tables: tuple[ProfileTable, ...] = ()  # T-320: its parameters' values along the track
    eased: tuple[tuple[str, float], ...] = ()  # T-320: the parameters its section eases, and their lengths

    dimensions: Mapping[str, Dimension] = field(default_factory=dict)  # of the parameters `along`

    reads_other: bool = False  # T-320: it reads the curve of its other track

    @property
    def along(self) -> tuple[str, ...]:
        """The parameters that take their value at each station from a table or from their ramps."""
        return (*(table.name for table in self.tables), *(name for name, _ in self.eased))


@dataclass(frozen=True, eq=False)
class CrossSection:
    """One cross-section (contract 3). Points are `(offset, height)` with their codes, and their keys say what
    component instance and point each is, so the sweep can join the same point across sections. The daylight
    points, and the daylight links (`ditch`, `slope`, `berm`), come after the components'."""

    station: float
    region: int
    transition: float
    centre: tuple[float, float]
    across: tuple[float, float]
    roll: float
    offset: np.ndarray
    height: np.ndarray
    code: tuple[str, ...]
    key: tuple[str, ...]
    plane: tuple[str, ...]
    links: np.ndarray
    link_code: tuple[str, ...]
    link_key: tuple[str, ...]
    daylight_offset: np.ndarray
    daylight_height: np.ndarray
    daylight_kind: tuple[str, str]
    ground_offset: np.ndarray
    ground_height: np.ndarray
    ground_h: float
    cut_area: float
    fill_area: float
    topsoil_area: float
    flags: int
    targets: tuple[tuple[str, float, float, float], ...]
    parameters: Mapping[str, float]
    context: tuple
    frame: np.ndarray  # the frames it was built on: `frame_fingerprint`
    structure: tuple = ()  # what the structures did to it: `structure_state`
    # T-261: a double-track section's other track: its role, the side it is declared on (+1 left, -1 right),
    # the spacing the region declares and the real offset where the section line meets it (NaN for none)
    other_track: tuple[str, int, float, float] | None = None
    # T-262: the names of the point targets (the section's own, `target_offset.to` and `target_level.to`)
    # missing at this station, sorted; empty where flag 64 is not set
    missing_targets: tuple[str, ...] = ()
    # T-297: the depth of the topsoil strip the cut leaves out (0 where the section has no earthworks)
    topsoil_depth: float = 0.0
    # T-309: the first moments ∫ y dA [m³] of the cut, the fill and the topsoil about the axis, y left
    # positive: along a curve, earth on its inside sweeps a shorter way than the axis (`volumes`)
    moments: tuple[float, float, float] = (0.0, 0.0, 0.0)
    bends: tuple[float, float] = (0.0, 0.0)  # the axis's curvature just before and just after the station
    # T-322: the fill's area and first moment from the ground without its topsoil, and its zones' of both
    stripped_fill: tuple[float, float] = (0.0, 0.0)
    fill_zones: tuple[FillZone, ...] = ()

    def point(self, key: str) -> tuple[float, float]:
        index = self.key.index(key)
        return float(self.offset[index]), float(self.height[index])


# --- checking and preparing -------------------------------------------------------------------------------


def check_regions(design: CorridorDesign) -> None:
    """Refuses regions that cannot be swept, with the sentence the user reads: regions out of order or
    overlapping, outside the alignment, a transition with no region right before it or longer than its region,
    two sections that cannot blend, a role that is not bound or bound to an alignment not given, and an
    override the section refuses."""
    _ = design.prepared


def prepare(design: CorridorDesign) -> tuple[_Prepared, ...]:
    alignment = design.alignment
    start, end = alignment.station_start, alignment.station_end
    prepared: list[_Prepared] = []
    previous: SectionRegion | None = None
    for index, region in enumerate(design.regions):
        label = f"region {index + 1} ('{region.section.name}')"
        lo, hi = region.station_from, region.station_to
        if not (math.isfinite(lo) and math.isfinite(hi) and lo < hi):
            raise SectionError(f"{label} must start before it ends")
        if lo < start - STATION_TOL_M or hi > end + STATION_TOL_M:
            raise SectionError(f"{label} must lie on the alignment, from {start:g} to {end:g}")
        if previous is not None and lo < previous.station_to - STATION_TOL_M:
            raise SectionError(f"{label} overlaps the region before it: regions run in station order")
        if not (math.isfinite(region.transition_m) and region.transition_m >= 0.0):
            raise SectionError(f"the transition of {label} must be a length of at least 0")
        if region.transition_m > hi - lo + STATION_TOL_M:
            raise SectionError(f"the transition of {label} is longer than the region")
        for role in sorted(region.section.roles):
            bound = region.binding(role)
            if bound is None:
                raise SectionError(f"{label} needs the target '{role}' bound to an alignment")
            if bound not in design.targets:
                raise SectionError(f"{label} binds '{role}' to '{bound}', which is not an alignment here")
        overrides = dict(region.parameter_overrides)
        values = resolve(region.section, overrides)
        tables = tables_of(region.section, overrides, region.parameter_profiles, index + 1)
        resolver = RowResolver.of(region.section, overrides)
        _check_tables(index + 1, region, tables, resolver)
        given = {table.name for table in tables}
        ease = [(name, expr) for name, expr in region.section.ease if name not in given]
        plain = resolver.scope({}) if ease else {}
        eased = tuple((name, ease_length(plain, name, expr)) for name, expr in ease)
        before = None
        if region.transition_m > 0.0:
            if previous is None or abs(previous.station_to - lo) > STATION_TOL_M:
                raise SectionError(f"the transition of {label} needs a region that ends where it starts")
            check_transition(previous.section, region.section)
            if previous.bindings != region.bindings:
                raise SectionError(
                    f"the transition of {label} needs the same target bindings as the region before it"
                )
            before = prepared[-1].values
        read = station_names_of(region.section, overrides)
        prepared.append(
            _Prepared(
                region,
                values,
                before,
                resolver,
                bool(read),
                _stands_alone(region),
                tables,
                eased,
                parameter_dimensions(region.section) if tables or eased else {},
                bool(read & set(OTHER_NAMES)),
            )
        )
        previous = region
    return tuple(prepared)


def ease_length(plain: Mapping[str, Value], name: str, expr: Expr) -> float:
    """The length the steps of the parameter `name` are spread over, one number for a region: `plain` is the
    region's scope with no station."""
    value = expr.evaluate(plain)
    if value.dimension != LENGTH or value.value < 0.0:
        raise SectionMessageError("section.ease_length", name=name)
    return value.value


def _check_tables(
    number: int, region: SectionRegion, tables: Sequence[ProfileTable], resolver: RowResolver
) -> None:
    """Refuses values along the track the section refuses, at the points of the tables and the region's ends:
    a slope of 0, say, as an override of it would be. The sentence names the first point where it does."""
    if not tables:
        return
    stations = np.unique(
        np.concatenate([[region.station_from, region.station_to], *(table.stations for table in tables)])
    )

    def refusal(held: Sequence[ProfileTable], at: np.ndarray) -> SectionError | None:
        try:
            resolver.values({table.name: Rows(table.at(at), table.dimension) for table in held})
        except SectionError as error:
            return error
        return None

    if refusal(tables, stations) is None:
        return
    for held in (*((table,) for table in tables), tables):
        for station in stations:
            error = refusal(held, np.array([station]))
            if error is not None:
                raise SectionMessageError(
                    "section.profile_refused",
                    region=number,
                    name="', '".join(table.name for table in held),
                    station=float(station),
                    reason=str(error),
                )


def _stands_alone(region: SectionRegion) -> bool:
    """Whether a double-track region's section can be laid for one track, at a spacing of 0 (T-317). One that
    divides by its spacing cannot: it leaves the missing track's components out."""
    track = region.section.other_track
    if track is None:
        return False
    try:
        resolve(region.section, {**dict(region.parameter_overrides), track.spacing: "0 m"})
    except SectionError:
        return False
    return True


def region_at(design: CorridorDesign, station: float) -> int:
    """The index of the region holding `station`; where one region ends and the next starts, the next. -1 when
    no region holds it."""
    found = -1
    for index, region in enumerate(design.regions):
        if region.station_from - STATION_TOL_M <= station <= region.station_to + STATION_TOL_M:
            found = index
    return found


def transition_at(region: SectionRegion, station: float) -> float:
    """The fraction of the way from the region before into this one: 1 outside the transition."""
    if region.transition_m <= 0.0:
        return 1.0
    return float(min(1.0, max(0.0, (station - region.station_from) / region.transition_m)))


def parameters_at(design: CorridorDesign, station: float) -> dict[str, float]:
    """The section's parameters at `station`, as a sweep's section holds them there: blended in a transition
    (ADR 0018 §5), with the values along the track (T-320), in SI units."""
    index = region_at(design, station)
    if index < 0:
        raise SectionError(f"no section is assigned at station {station:g}")
    fr = _frames(design, np.array([float(station)]), role_targets(design))
    t = np.array([transition_at(design.regions[index], station)])
    held = next(iter(_sets(design, fr, index, np.array([0]), t)))
    return dict(_at_row(held.values.parameters, _varying(held.values.parameters), 0))


SPACING_STEPS_PER_M: Final = 1e6
"""A double-track section's real spacing is rounded to a micrometre before it is resolved (T-261)."""


def _spacing_target(prepared: _Prepared) -> str | None:
    """The bound alignment of a region whose section names its other track (T-261)."""
    track = prepared.region.section.other_track
    return None if track is None else prepared.region.binding(track.target)


def _declared(prepared: _Prepared) -> float | None:
    track = prepared.region.section.other_track
    return None if track is None else float(prepared.values.parameters[track.spacing])


CANT_ROUND_M: Final = 1e-6
"""The applied cant `cant_m` is rounded to this before a section that reads it is resolved (T-262)."""


def _station_given(
    station: np.ndarray, turned: np.ndarray, other: np.ndarray | None = None
) -> dict[str, Value]:
    """The station variables of some rows as a section reads them: `turned` is -1 where the section is placed
    mirrored for a track on `either` side, and turns the sides with it (`schema.STATION_NAMES`). `other` is
    the side and the radius of the other track's curve, NaN where the section line misses it."""
    own = station[:, [1, 3]]
    beside = own if other is None else np.where(np.isfinite(other), other, own)
    cant_m = np.rint(station[:, 2] / CANT_ROUND_M) * CANT_ROUND_M
    return {
        CANT_SIDE: Rows(turned * station[:, 0] + 0.0, DIMENSIONLESS),
        CURVE_SIDE: Rows(turned * station[:, 1] + 0.0, DIMENSIONLESS),
        CANT_M: Rows(turned * cant_m + 0.0, LENGTH),
        CURVE_RADIUS: Rows(station[:, 3], LENGTH),
        OTHER_CURVE_SIDE: Rows(turned * beside[:, 0] + 0.0, DIMENSIONLESS),
        OTHER_CURVE_RADIUS: Rows(beside[:, 1], LENGTH),
    }


def _given(
    prepared: _Prepared,
    station: np.ndarray | None,
    offset: np.ndarray | None,
    mirror: np.ndarray,
    alone: bool,
    other: np.ndarray | None = None,
) -> dict[str, Value]:
    """What takes the place of a region's own expressions at some rows: the station variables, where it reads
    them, those of its `other` track's curve among them, and the spacing its other track really has
    (`offset`), 0 for a section laid for one track. Where the section line misses the track and the section
    cannot stand alone, the spacing is the declared one."""
    given: dict[str, Value] = {}
    track = prepared.region.section.other_track
    if prepared.reads_station and station is not None:
        turns = track is not None and track.side == EITHER
        given |= _station_given(station, mirror if turns else np.ones(len(station)), other)
    if track is not None and (alone or offset is not None):
        real = np.zeros(len(mirror)) if alone else np.rint(np.abs(offset) * SPACING_STEPS_PER_M)
        declared = prepared.values.parameters[track.spacing]
        given[track.spacing] = Rows(np.where(np.isfinite(real), real / SPACING_STEPS_PER_M, declared), LENGTH)
    return given


@dataclass(frozen=True, eq=False)
class _Set:
    """Rows of one region whose sections share everything but their numbers. `static` marks numbers that are
    the region's own, the same wherever the set lies."""

    rows: np.ndarray
    kind: int  # 0 at a transition's start, 1 inside it, 2 outside one
    mirror: int
    alone: bool
    values: SectionValues
    static: bool


def _sets(design: CorridorDesign, fr: _Frames, index: int, rows: np.ndarray, t: np.ndarray) -> Iterable[_Set]:
    """The rows `rows` of region `index`, at the transition fractions `t`, in sets with their numbers."""
    prepared = design.prepared[index]
    bound = _spacing_target(prepared)
    offset = None if bound is None else fr.targets[bound][rows, 0]
    mirror = _mirror_at(prepared.region.section, offset, None if bound is None else fr.sides.get(bound), rows)
    alone = np.zeros(len(rows), dtype=bool)
    if offset is not None and prepared.stands_alone:
        alone = ~np.isfinite(offset)
    kind = np.full(len(rows), 2)
    if prepared.previous is not None:
        kind = np.where(t >= 1.0, 2, np.where(t <= 0.0, 0, 1))
    keys = np.column_stack([kind, mirror, alone])
    for key in np.unique(keys, axis=0).tolist():
        at = np.nonzero((keys == key).all(axis=1))[0]
        held = (rows[at], int(key[0]), int(key[1]), bool(key[2]))
        values = None if held[1] == 0 else _numbers_at(design, fr, index, held[0], held[2], held[3])
        if held[1] < 2:
            before = _numbers_at(design, fr, index - 1, held[0], held[2], held[3])
            values = before if values is None else blend(before, values, t[at])
        static = values is prepared.values or values is prepared.previous
        for part, part_values in split_rows(values):
            yield _Set(held[0] if part is None else held[0][part], *held[1:], part_values, static)


def _numbers_at(
    design: CorridorDesign, fr: _Frames, index: int, rows: np.ndarray, mirror: int, alone: bool
) -> SectionValues:
    """The numbers of region `index`'s section at `rows`, outside any transition: its own values where nothing
    in it depends on the station."""
    prepared = design.prepared[index]
    bound = _spacing_target(prepared)
    given = _given(
        prepared,
        None if fr.station is None else fr.station[rows],
        None if bound is None else fr.targets[bound][rows, 0],
        np.full(len(rows), mirror),
        alone,
        fr.bends[bound][rows] if bound in fr.bends else None,
    )
    for name in prepared.along:
        given[name] = Rows(fr.along[(index, name)][rows], prepared.dimensions[name])
    return prepared.resolver.values(given) if given else prepared.values


def _varying(parameters: Mapping[str, float | np.ndarray]) -> tuple[tuple[str, np.ndarray], ...]:
    return tuple((name, value) for name, value in parameters.items() if isinstance(value, np.ndarray))


def _at_row(
    parameters: Mapping[str, float], varying: tuple[tuple[str, np.ndarray], ...], row: int
) -> Mapping[str, float]:
    """The parameters of one row; the ones that hold for every row are shared as they are."""
    if not varying:
        return parameters
    return {**parameters, **{name: float(values[row]) for name, values in varying}}


# --- the parameters along the track -----------------------------------------------------------------------

EASE_SAMPLE_M: Final = 1.0
"""How far apart the steps of an eased parameter are looked for (T-320), besides the key stations."""
CROSSING_NODE_M: Final = 10.0
CROSSING_CHUNK: Final = 256
"""How far apart the other track's stations are worked out for that search; between them they run linearly,
which holds them within a few millimetres."""


def region_reach(design: CorridorDesign, index: int) -> tuple[float, float]:
    """The stations whose sections read region `index`: its own, and the next one's transition."""
    lo, hi = design.regions[index].station_from, design.regions[index].station_to
    if index + 1 < len(design.regions) and design.prepared[index + 1].previous is not None:
        following = design.regions[index + 1]
        hi = max(hi, following.station_from + following.transition_m)
    return lo, hi


def _region_ramps(
    design: CorridorDesign, index: int, check: Check, around: float | None = None
) -> Mapping[str, Ramps]:
    """The ramps of region `index`, or those of them that can reach the station `around`, to the bit."""
    prepared = design.prepared[index]
    if not prepared.eased:
        return {}
    alignment = design.alignment
    lo, hi = region_reach(design, index)
    if around is not None and not lo - STATION_TOL_M <= around <= hi + STATION_TOL_M:
        return {}
    reach = 2.0 * max(length for _name, length in prepared.eased) + 2.0 * EASE_SAMPLE_M
    window = (-math.inf, math.inf) if around is None else (around - reach, around + reach)
    keys = np.concatenate(
        [alignment.horizontal.stations, [alignment.horizontal.station_end], alignment.cant.key_stations()]
    )
    beside = _beside_region(design, prepared, lo, hi, keys, window, check)
    found = {}
    for length_m in sorted({length for _name, length in prepared.eased}):
        a = max(lo - length_m, alignment.station_start)
        b = min(hi + length_m, alignment.station_end)
        grid = np.arange(a, b, EASE_SAMPLE_M)
        samples = np.unique(np.concatenate([grid, [a, b], keys[(keys > a) & (keys < b)]]))
        samples = samples[(samples >= window[0]) & (samples <= window[1])]
        names = [name for name, length in prepared.eased if length == length_m]
        sampled = dict(zip(names, _own_values(design, index, samples, names, beside), strict=True))

        def own(s: np.ndarray, name: str, samples=samples, sampled=sampled) -> np.ndarray:
            check()
            return sampled[name] if s is samples else _own_values(design, index, s, (name,), beside)[0]

        found |= {name: ramps_of(partial(own, name=name), samples, length_m) for name in names}
    return found


def _crossings(alignment: Alignment, target: Alignment, stations: np.ndarray, check: Check) -> np.ndarray:
    """The target's own station beside each of `stations`, a few hundred at a time."""
    found = [np.empty(0)]
    for lo in range(0, len(stations), CROSSING_CHUNK):
        check()
        found.append(target_crossing(alignment, target, stations[lo : lo + CROSSING_CHUNK])[0])
    return np.concatenate(found)


def _beside_region(
    design: CorridorDesign,
    prepared: _Prepared,
    lo: float,
    hi: float,
    keys: np.ndarray,
    window: tuple[float, float],
    check: Check,
) -> Callable[[np.ndarray], np.ndarray] | None:
    """The other track's own station beside the stations of a region and just outside it, or beside those of
    `window`, from nodes along it; None where the region does not read that track."""
    bound = _spacing_target(prepared) if prepared.reads_other else None
    if bound is None:
        return None
    alignment, target = design.alignment, design.targets[bound]
    reach = max(length for _name, length in prepared.eased) + CROSSING_NODE_M
    a, b = max(lo - reach, alignment.station_start), min(hi + reach, alignment.station_end)
    nodes = np.unique(
        np.concatenate([np.arange(a, b, CROSSING_NODE_M), [a, b], keys[(keys > a) & (keys < b)]])
    )
    nodes = nodes[(nodes >= window[0] - CROSSING_NODE_M) & (nodes <= window[1] + CROSSING_NODE_M)]
    held = _crossings(alignment, target, nodes, check)

    def beside(stations: np.ndarray) -> np.ndarray:
        after = np.clip(np.searchsorted(nodes, stations), 1, len(nodes) - 1)
        found = np.interp(stations, nodes, held)
        broken = ~(np.isfinite(held[after]) & np.isfinite(held[after - 1]))
        nowhere = np.isnan(held[after]) & np.isnan(held[after - 1])
        found[nowhere] = np.nan
        ends = np.nonzero(broken & ~nowhere)[0]
        if len(ends):  # between a node that meets the track and one that does not
            found[ends] = target_crossing(alignment, target, stations[ends])[0]
        return found

    return beside


def _own_values(
    design: CorridorDesign,
    index: int,
    stations: np.ndarray,
    names: Sequence[str],
    beside: Callable[[np.ndarray], np.ndarray] | None = None,
    met: np.ndarray | None = None,
) -> list[np.ndarray]:
    """The values of a region's parameters `names` at `stations` before any of them is eased. `beside` gives
    the other track's stations there, where they are not to be worked out; `met` is that track's row of
    `_Frames.targets` for these stations, where they are known."""
    prepared = design.prepared[index]
    station = station_variables(design.alignment, stations) if prepared.reads_station else None
    offset = side = other = None
    bound = _spacing_target(prepared)
    if bound is not None and prepared.reads_other:
        at = None if beside is None else beside(stations)
        other = _bend_beside(design, bound, stations, at if met is None else met[:, 4])
    if bound is not None:
        _at, sides = design.other_sides.get(bound, (None, np.array([1.0])))
        spacing = prepared.region.section.other_track.spacing
        if len(np.unique(sides)) > 1 or spacing in prepared.resolver.behind(names):
            crossed = design.targets[bound]
            offset = target_crossing(design.alignment, crossed, stations)[1] if met is None else met[:, 0]
        if bound in design.other_sides:
            side = _side_beside(design, bound, stations)
    lies = np.full(len(stations), np.nan) if offset is None else offset
    mirror = _mirror_at(prepared.region.section, lies, side, np.arange(len(stations)))
    given = _given(prepared, station, offset, mirror, False, other)
    given |= {table.name: Rows(table.at(stations), table.dimension) for table in prepared.tables}
    scope = prepared.resolver.scope(given, names)
    return [
        np.broadcast_to(np.asarray(scope[name].value, dtype=np.float64), stations.shape) for name in names
    ]


def _along_values(
    design: CorridorDesign, stations: np.ndarray, targets: Mapping[str, np.ndarray]
) -> dict[tuple[int, str], np.ndarray]:
    """Per region and parameter that takes its value along the track (T-320): that value at each station whose
    section reads the region, NaN elsewhere. `targets` are those of the stations' `_Frames`."""
    found: dict[tuple[int, str], np.ndarray] = {}
    for index, prepared in enumerate(design.prepared):
        if not prepared.along:
            continue
        lo, hi = region_reach(design, index)
        held = np.nonzero((stations >= lo - STATION_TOL_M) & (stations <= hi + STATION_TOL_M))[0]
        at = stations[held]
        columns = [(table.name, table.at(at)) for table in prepared.tables]
        if prepared.eased and len(at):
            names = [name for name, _ in prepared.eased]
            # the crossings of all the stations are this region's only where it holds them all: another set
            # of stations may take one more step to them
            met = targets.get(_spacing_target(prepared) or "") if len(at) == len(stations) else None
            own = _own_values(design, index, at, names, met=met)
            columns += [(n, design.ramps[index][n].over(at, v)) for n, v in zip(names, own, strict=True)]
        for name, values in columns:
            found[(index, name)] = np.full(len(stations), np.nan)
            found[(index, name)][held] = values
        for name, _ in prepared.eased:
            found.setdefault((index, name), np.full(len(stations), np.nan))
    return found


def station_variables(alignment: Alignment, stations: np.ndarray) -> np.ndarray:
    """The station variables at `stations` (T-262), (n, 4): `cant_side`, `curve_side`, `cant_m` and
    `curve_radius`. The cant's side is the sign of the track plane's roll (`lrs.banking`): a positive roll
    lifts the left rail."""
    curvature, cant_mm, _side, roll = banking(alignment, np.asarray(stations, dtype=np.float64))
    return _station_columns(roll, cant_mm, curvature)


def _station_columns(roll: np.ndarray, cant_mm: np.ndarray, curvature: np.ndarray) -> np.ndarray:
    cant_side = np.where(np.asarray(cant_mm) > 0.0, np.sign(roll), 0.0) + 0.0
    curve_side, radius = _bend_columns(curvature).T
    return np.column_stack([cant_side, curve_side, cant_side * np.asarray(cant_mm) / 1000.0, radius])


def _bend_columns(curvature: np.ndarray) -> np.ndarray:
    """(n, 2) the side and the radius of a curve, both 0 on a straight."""
    straight = np.abs(curvature) < CURVATURE_EPS
    curve_side = np.where(straight, 0.0, np.sign(curvature)) + 0.0
    radius = np.divide(1.0, np.abs(curvature), out=np.zeros(len(straight)), where=~straight)
    return np.column_stack([curve_side, radius])


def _bend_beside(
    design: CorridorDesign, bound: str, stations: np.ndarray, at: np.ndarray | None = None
) -> np.ndarray:
    """(n, 2) the side and the radius of the track `bound` where the section line at each station passes it,
    seen along the design's own track, NaN where it misses it. `at` are the track's own stations there."""
    target = design.targets[bound]
    if at is None:
        at, _offset = target_crossing(design.alignment, target, stations)
    out = np.full((len(stations), 2), np.nan)
    met = np.isfinite(at)
    if met.any():
        heading = design.alignment.horizontal.heading(stations[met])
        ahead = np.where(np.cos(target.horizontal.heading(at[met]) - heading) < 0.0, -1.0, 1.0)
        out[met] = _bend_columns(ahead * target.horizontal.curvature(at[met]))
    return out


# --- the template of one section --------------------------------------------------------------------------

_Aim = tuple[int, str | None, str | None, float, float]
"""A point that aims at lines (T-260): its index, its offset line key, its level line key, its dx bounds."""


@dataclass(frozen=True)
class _Instance:
    """One side of one component, in numbers: its attach (the axis, or a point of an earlier instance), its
    frame (None for the alignment's, else the id of the alignment its target role is bound to), its plane and
    its signed offsets."""

    component: str
    side: int
    frame: str | None
    attach: int | None  # an index into the template's points, or None for the axis
    plane: str
    local: np.ndarray  # (k, 2) offsets: side * dx, dy; (m, k, 2) where they differ between the rows (T-320)
    codes: tuple[str, ...]
    keys: tuple[str, ...]
    first: int  # the index of its first point in the template
    links: tuple[tuple[int, int, str, str], ...]  # template point indices (-1: its attach), code, key
    # the points that aim at lines (T-260): (point, offset line key, level line key, dx minimum, dx maximum)
    aims: tuple[_Aim, ...] = ()
    # T-262: per aim, the section's names of its offset and level targets
    aim_names: tuple[tuple[str | None, str | None], ...] = ()
    # T-303: the points that end on a link: (point, the template's points at the link's ends, and whether the
    # point stops at the nearer end)
    ends: tuple[tuple[int, int, int, bool], ...] = ()
    # T-317: the points that move out with another: (point, that one's component, its index there)
    moves: tuple[tuple[int, str, int], ...] = ()
    # T-317: the points that lie on an earlier one: (point, the template's point it lies on)
    meets: tuple[tuple[int, int], ...] = ()
    hidden: tuple[int, ...] = ()  # T-317: the links that are not laid (`ComponentValues.hidden`)
    # T-320: the points whose line takes a share of the roll: (point, share rising outward, share falling)
    tilt: tuple[tuple[int, float, float], ...] = ()
    # T-320: the points whose line falls to a level: (point, the template's point that gives it, its `back`)
    falls: tuple[tuple[int, int, float], ...] = ()
    ends_at: tuple[int, ...] = ()  # T-320: the instances whose lines end this one's


@dataclass(frozen=True)
class _Template:
    instances: tuple[_Instance, ...]
    daylight: DaylightValues | None
    parameters: Mapping[str, float]
    point_count: int
    owner: tuple[int, ...]  # the instance each point belongs to
    roles: tuple[tuple[str, str], ...]  # (role, alignment id) of the region's bindings
    context: tuple
    varying: tuple[tuple[str, np.ndarray], ...] = ()  # T-320: the parameters with a number for each row
    other: tuple[str, int, float, str] | None = None  # T-261: role, side, declared spacing, bound alignment
    surface: str = STACK  # the daylight surface (T-260)


def _template(
    region: SectionRegion,
    values: SectionValues,
    context: tuple,
    declared: float | None = None,
    mirror: int = 1,
) -> _Template:
    """The template of a region's section in numbers. `mirror` is -1 where the section is placed mirrored, its
    other track on the right (T-261)."""
    section = region.section
    bindings = dict(region.bindings)
    instances: list[_Instance] = []
    count = 0
    owner_frames: list[str | None] = []
    other = None
    if section.other_track is not None:
        track = section.other_track
        spacing = values.parameters[track.spacing] if declared is None else declared
        other = (track.target, mirror, float(spacing), bindings[track.target])
    for component, numbers in zip(section.components, values.components, strict=True):
        for side in section.sides(component, mirror):
            attach: int | None = None
            frame = None if component.target is None else bindings[component.target]
            if component.attach != AXIS:
                attach, frame = _find_attach(instances, owner_frames, component.attach, side)
            mark = "L" if side > 0 else "R"
            dx, dy = np.broadcast_arrays(_columns(numbers.dx), _columns(numbers.dy))
            local = np.stack([side * dx, dy], axis=-1)
            codes = tuple(p.code or "" for p in component.points)
            keys = tuple(f"{component.id}.{mark}.{j}" for j in range(len(component.points)))
            links = tuple(
                (
                    -1 if link.start < 0 else count + link.start,
                    -1 if link.end < 0 else count + link.end,
                    link.code,
                    f"{component.id}.{mark}.{j}",
                )
                for j, link in enumerate(component.links)
            )
            instances.append(
                _Instance(
                    component.id,
                    side,
                    frame,
                    attach,
                    component.plane,
                    local,
                    codes,
                    keys,
                    count,
                    links,
                    *_aims(region, component, numbers, side, mirror),
                    ends=_ends(instances, component, side),
                    moves=_moves(section, component),
                    meets=_meets(instances, component),
                    hidden=numbers.hidden,
                    tilt=_tilts(component, numbers),
                    falls=_falls(component, numbers),
                )
            )
            owner_frames.extend([frame] * len(component.points))
            count += len(component.points)
    instances = _bound(section, instances)
    return _Template(
        instances=tuple(instances),
        daylight=values.daylight,
        parameters=values.parameters,
        point_count=count,
        owner=tuple(i for i, instance in enumerate(instances) for _ in range(len(instance.codes))),
        roles=tuple((role, bindings[role]) for role in sorted(section.roles)),
        context=context,
        varying=_varying(values.parameters),
        other=other,
        surface=region.daylight_surface,
    )


def _bound(section: Section, instances: list[_Instance]) -> list[_Instance]:
    """The instances with what they name in any component, an earlier or a later one (T-320)."""
    by_id = {component.id: component for component in section.components}
    done = []
    for item in instances:
        component = by_id[item.component]
        if component.ends_at:
            named = tuple(i for i, other in enumerate(instances) if other.component in component.ends_at)
            item = replace(item, ends_at=named)
        falls = tuple(
            (j, next(o.first for o in instances if o.component == fall.component) + fall.point, back)
            for j, _point, back in item.falls
            if (fall := component.points[j].falls_to) is not None
        )
        done.append(replace(item, falls=falls) if falls else item)
    return done


def _tilts(component: ComponentDef, numbers: ComponentValues) -> tuple[tuple[int, float, float], ...]:
    held = [j for j, point in enumerate(component.points) if point.tilt is not None]
    return tuple((j, *shares) for j, shares in zip(held, numbers.tilt, strict=True))


def _falls(component: ComponentDef, numbers: ComponentValues) -> tuple[tuple[int, int, float], ...]:
    """The points with `falls_to`, still without the template's point each names (`_bound`)."""
    held = [j for j, point in enumerate(component.points) if point.falls_to is not None]
    return tuple((j, -1, back) for j, back in zip(held, numbers.back, strict=True))


def _columns(numbers: Sequence[float | np.ndarray]) -> np.ndarray:
    """(k,) numbers, or (m, k) where one of them differs between the rows."""
    if any(np.ndim(number) for number in numbers):
        return np.stack(np.broadcast_arrays(*numbers), axis=-1)
    return np.asarray(numbers)


def _aims(
    region: SectionRegion, component: ComponentDef, numbers: ComponentValues, side: int, mirror: int
) -> tuple[tuple[_Aim, ...], tuple[tuple[str | None, str | None], ...]]:
    """The points of one instance that aim at lines (T-260): a horizontal target on this instance's side, a
    level target on either; and the section's names of each one's targets (T-262)."""
    aims = []
    names: list[tuple[str | None, str | None]] = []
    for j, point in enumerate(component.points):
        offset = (
            point.target_offset
            if point.target_offset is not None and mirror * point.target_offset.side == side
            else None
        )
        level = point.target_level
        if offset is None and level is None:
            continue
        low = numbers.dx_min[j] if numbers.dx_min else -math.inf
        high = numbers.dx_max[j] if numbers.dx_max else math.inf
        names.append((None if offset is None else offset.to, None if level is None else level.to))
        aims.append(
            (
                j,
                None if offset is None else region.line_key(offset.to),
                None if level is None else region.line_key(level.to),
                low,
                high,
            )
        )
    return tuple(aims), tuple(names)


def _mirrors(section: Section) -> tuple[int, ...]:
    """How a section may be placed: -1 mirrored, its other track on the right (T-261), so that a point's
    horizontal target side turns with its component; else +1. Both when its other track may lie on either
    side (T-317)."""
    track = section.other_track
    if track is None:
        return (1,)
    return (1, -1) if track.side == EITHER else (track.sign,)


COINCIDENT_M = 1e-3
"""Two tracks closer than this lie in one place, so neither is beside the other."""


_SIDE_SAMPLES: Final = 65


def _sides_of(alignment: Alignment, target: Alignment) -> tuple[np.ndarray, np.ndarray]:
    """The stations of `alignment` beside points along `target`, in order, and the side it lies on at each."""
    first, last = target.horizontal.stations[0], target.horizontal.station_end
    at, offset = project_xy(alignment, target.horizontal.point(np.linspace(first, last, _SIDE_SAMPLES)))
    beside = (
        (at > alignment.station_start + STATION_TOL_M)
        & (at < alignment.station_end - STATION_TOL_M)
        & (np.abs(offset) > COINCIDENT_M)
    )
    order = np.argsort(at[beside], kind="stable")
    return at[beside][order], np.sign(offset[beside][order])


def _side_beside(design: CorridorDesign, bound: str, stations: np.ndarray) -> np.ndarray:
    """The side of the other track `bound` nearest to each station, +1 where it lies beside nowhere."""
    at, side = design.other_sides[bound]
    if not len(at):
        return np.ones(len(stations))
    after = np.clip(np.searchsorted(at, stations), 0, len(at) - 1)
    before = np.maximum(after - 1, 0)
    return np.where(np.abs(at[before] - stations) <= np.abs(at[after] - stations), side[before], side[after])


def _mirror_at(
    section: Section, offset: np.ndarray | None, sides: np.ndarray | None, rows: np.ndarray
) -> np.ndarray:
    """How the section is placed at each of `rows` (see `_mirrors`): with the side `either`, by the side its
    bound track lies on (`offset` at those rows), and where the section line misses it by the side it has
    beyond (`sides`, by row). A track that coincides with this one lies on no side: its offset is rounding
    error, whose sign changed from section to section, and a body lofted between them turned inside out."""
    mirrors = _mirrors(section)
    if len(mirrors) == 1 or offset is None or sides is None:
        return np.full(len(rows), mirrors[0])
    beyond = np.where(sides[rows] < 0.0, -1, 1)
    with np.errstate(invalid="ignore"):
        return np.where(np.isfinite(offset), np.where(offset < -COINCIDENT_M, -1, 1), beyond)


def _alone(
    targets: Mapping[str, np.ndarray], main: np.ndarray, bound: str, rows: np.ndarray
) -> Mapping[str, np.ndarray]:
    """`targets` with the frame of `bound` replaced by the alignment's own at `rows`, where the section line
    misses that track (the module docstring, T-317)."""
    frame = targets[bound].copy()
    frame[rows, :4] = main[rows]
    return {**targets, bound: frame}


def line_keys(design: CorridorDesign) -> tuple[tuple[str, int], ...]:
    """Every (line key, side) the points of the design's regions aim at (T-260), sorted."""
    keys: set[tuple[str, int]] = set()
    for region in design.regions:
        for mirror, component in product(_mirrors(region.section), region.section.components):
            for side in region.section.sides(component, mirror):
                for point in component.points:
                    offset = point.target_offset
                    if offset is not None and mirror * offset.side == side:
                        keys.add((region.line_key(offset.to), side))
                    if point.target_level is not None:
                        keys.add((region.line_key(point.target_level.to), side))
    return tuple(sorted(keys))


def role_targets(design: CorridorDesign) -> list[str]:
    """The alignment ids the regions bind their roles to, sorted: the frames the sections need."""
    return sorted(
        {
            alignment_id
            for p in design.prepared
            for role, alignment_id in p.region.bindings
            if role in p.region.section.roles
        }
    )


def _ends(
    instances: Sequence[_Instance], component: ComponentDef, side: int
) -> tuple[tuple[int, int, int, bool], ...]:
    """The points of one instance that end on a link of an earlier one on the same side (T-303)."""
    found = []
    for j, point in enumerate(component.points):
        if point.extend_to is not None:
            name, link = point.extend_to.component, point.extend_to.link
            held = next(item for item in instances if item.component == name and item.side == side)
            found.append((j, *held.links[link][:2], point.extend_to.within))
    return tuple(found)


def _meets(instances: Sequence[_Instance], component: ComponentDef) -> tuple[tuple[int, int], ...]:
    """The points of a component that lie on a point of an earlier, one-sided one (T-317)."""
    found = []
    for j, point in enumerate(component.points):
        if point.meets is not None:
            held = next(item for item in instances if item.component == point.meets.component)
            found.append((j, held.first + point.meets.point))
    return tuple(found)


def _moves(section: Section, component: ComponentDef) -> tuple[tuple[int, str, int], ...]:
    """The points of a component that move out with a point of another one (T-317)."""
    return tuple(
        (j, point.moves_with.component, point.moves_with.point)
        for j, point in enumerate(component.points)
        if point.moves_with is not None
    )


def _find_attach(
    instances: Sequence[_Instance], owner_frames: Sequence[str | None], code: str, side: int
) -> tuple[int, str | None]:
    for instance in reversed(instances):
        if instance.side != side:
            continue
        if code in instance.codes:
            index = instance.first + instance.codes.index(code)
            return index, owner_frames[index]
    raise SectionError(f"no earlier component holds '{code}'")  # the loader refuses this first


# --- frames of the alignment and its targets --------------------------------------------------------------


@dataclass(frozen=True)
class _Frames:
    """Per station: the section line, and each frame as (offset, track-plane centre height, profile
    elevation, roll); a target's station on its own alignment, NaN where the line does not cross it."""

    centre: np.ndarray  # (n, 2)
    across: np.ndarray  # (n, 2)
    main: np.ndarray  # (n, 4)
    targets: Mapping[
        str, np.ndarray
    ]  # alignment id -> (n, 5): offset, centre height, elevation, roll, station
    lines: Mapping[tuple[str, int], np.ndarray] = field(
        default_factory=dict
    )  # (key, side) -> (n, 2) offset, level
    station: np.ndarray | None = None  # T-262: (n, 4) the station variables, where a region reads them
    # T-317: other track -> (n,) the side it has beyond a station that misses it, 0 where it is there
    sides: Mapping[str, np.ndarray] = field(default_factory=dict)
    # T-320: (region, parameter) -> (n,) its value along the track, NaN where no section reads the region
    along: Mapping[tuple[int, str], np.ndarray] = field(default_factory=dict)
    # T-320: other track -> (n, 2) the side and radius of its own curve, where a section reads them
    bends: Mapping[str, np.ndarray] = field(default_factory=dict)


def _frames(design: CorridorDesign, stations: np.ndarray, target_ids: Iterable[str]) -> _Frames:
    alignment = design.alignment
    fr = frames(alignment, stations, design.pivot)
    centre = fr.origin[:, :2].copy()
    across = np.column_stack([-np.sin(fr.heading), np.cos(fr.heading)])
    main = np.column_stack([np.zeros(len(stations)), fr.origin[:, 2], fr.elevation, fr.roll])
    targets: dict[str, np.ndarray] = {}
    for alignment_id in target_ids:
        target = design.targets[alignment_id]
        t, offset = target_crossing(alignment, target, stations)
        out = np.full((len(stations), 5), np.nan)
        ok = np.isfinite(t)
        if ok.any():
            tf = frames(target, t[ok])
            out[ok, 0] = offset[ok]
            out[ok, 1] = tf.origin[:, 2]
            out[ok, 2] = tf.elevation
            out[ok, 3] = tf.roll
            out[ok, 4] = t[ok]
        targets[alignment_id] = out
    lines: dict[tuple[str, int], np.ndarray] = {}
    for key, side in line_keys(design):
        line = design.lines.get(key)
        if line is None:
            lines[(key, side)] = np.full((len(stations), 2), np.nan)
            continue
        offset, level = line.crossing(centre, across, side)
        lines[(key, side)] = np.column_stack([offset, level])
    station = None
    if any(p.reads_station for p in design.prepared):
        station = _station_columns(fr.roll, fr.cant_mm, fr.curvature)
    sides = {
        bound: np.where(np.isfinite(targets[bound][:, 0]), 0.0, _side_beside(design, bound, stations))
        for bound in design.other_sides
        if bound in targets
    }
    read = {bound for p in design.prepared if p.reads_other and (bound := _spacing_target(p)) in targets}
    bends = {bound: _bend_beside(design, bound, stations, targets[bound][:, 4]) for bound in sorted(read)}
    along = _along_values(design, stations, targets)
    return _Frames(centre, across, main, targets, lines, station, sides, along, bends)


def target_crossing(
    alignment: Alignment, target: Alignment, stations: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Where the section line of `alignment` at each station crosses `target`: the station on the target and
    the signed offset along the section line (left positive). NaN where the line does not cross the target
    within its stations.

    The crossing solves `(P_target(t) - C(s)) · T(s) = 0` by Newton's method on the target's own stations,
    seeded by the target point nearest to `C(s)`."""
    s = np.asarray(stations, dtype=np.float64)
    h, th = alignment.horizontal, target.horizontal
    c = h.point(s)
    heading = h.heading(s)
    tangent = np.column_stack([np.cos(heading), np.sin(heading)])
    normal = np.column_stack([-np.sin(heading), np.cos(heading)])
    lo, hi = th.stations[0], th.station_end
    t, _ = project_xy(target, c)
    for _ in range(_TARGET_ITERATIONS):
        p = th.point(t)
        g = th.heading(t)
        f = ((p - c) * tangent).sum(axis=1)
        df = np.cos(g) * tangent[:, 0] + np.sin(g) * tangent[:, 1]
        df = np.where(np.abs(df) < 1e-6, 1e-6, df)
        step = f / df
        t = np.clip(t - step, lo, hi)
        if np.all(np.abs(step) < _TARGET_TOL_M):
            break
    p = th.point(t)
    miss = np.abs(((p - c) * tangent).sum(axis=1)) > 1e-6
    offset = ((p - c) * normal).sum(axis=1)
    t = np.where(miss, np.nan, t)
    return t, np.where(miss, np.nan, offset)


# --- placing the points ----------------------------------------------------------------------------------


def _place(
    template: _Template,
    main: np.ndarray,
    targets: Mapping[str, np.ndarray],
    rows: np.ndarray,
    lines: Mapping[tuple[str, int], np.ndarray] | None = None,
    missing_names: dict[str, np.ndarray] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The points of the sections at `rows` of a chunk, (m, k, 2) with NaN for a missing instance, which
    instances are missing at each row, (m, instances): a target the section line misses, or an instance
    attached to one, and which rows have a point whose target line is missing there (m,). A track-plane
    instance is rotated by its frame's roll about its anchor; a level one is not. A point that aims at a line
    is then moved onto it (`_aim`), one that ends on a link onto that link (`_end`), and one that meets a
    point onto that point; one that moves out with a point follows it (`_shift`). Last, a line that falls to
    a level ends there (`_fall`), and each instance with `ends_at` is cut to where it lies above the ones it
    names (`_cut_lines`, T-320). `missing_names`, when
    given, receives the rows where each target name is missing (T-262)."""
    m = len(rows)
    positions = np.full((m, template.point_count, 2), np.nan)
    live = np.zeros((m, len(template.instances)), dtype=bool)
    aim_missing = np.zeros(m, dtype=bool)
    rolls: list[np.ndarray] = []
    led = {(name, item.side, j) for item in template.instances for _own, name, j in item.moves}
    shifts: dict[tuple[str, int, int], np.ndarray] = {}
    for index, instance in enumerate(template.instances):
        if instance.attach is None:
            frame = main[rows] if instance.frame is None else targets[instance.frame][rows]
            ok = np.isfinite(frame[:, 0])
            roll = frame[:, 3]
            ax = frame[:, 0]
            ah = frame[:, 1] if instance.plane == "track" else frame[:, 2]
        else:
            owner = template.owner[instance.attach]
            ok = live[:, owner]
            roll = rolls[owner]
            ax = positions[:, instance.attach, 0]
            ah = positions[:, instance.attach, 1]
        live[:, index] = ok
        rolls.append(roll)
        lx, ly = instance.local[..., 0], instance.local[..., 1]
        if instance.plane == "track":
            c, s = np.cos(roll)[:, None], np.sin(roll)[:, None]
            px = ax[:, None] + (lx * c - ly * s)
            py = ah[:, None] + (lx * s + ly * c)
        else:
            px = ax[:, None] + lx
            py = ah[:, None] + ly
        if instance.tilt:
            _tilt(instance, ax, ah, roll, px, py)
        if instance.aims:
            missing = _aim(instance, ax, ah, roll, px, py, lines or {}, rows, missing_names, ok)
            aim_missing |= ok & missing
        for j, a, b, within in instance.ends:
            base = (ax, ah) if j == 0 else (px[:, j - 1], py[:, j - 1])
            _end(j, base, positions[:, a], positions[:, b], px, py, within)
            leader = (instance.component, instance.side, j)
            if leader in led:
                shifts[leader] = _shift(instance, j, frame, (positions[:, a], positions[:, b]), px, py)
        for j, k in instance.meets:
            px[:, j], py[:, j] = positions[:, k, 0], positions[:, k, 1]
        for j, name, k in instance.moves:
            move = shifts.get((name, instance.side, k))
            if move is not None:  # else the leader comes later, and moves the point once it has its place
                px[:, j] += move[:, 0]
                py[:, j] += move[:, 1]
        stop = instance.first + len(instance.codes)
        positions[:, instance.first : stop, 0] = np.where(ok[:, None], px, np.nan)
        positions[:, instance.first : stop, 1] = np.where(ok[:, None], py, np.nan)
        for earlier in template.instances[:index] if shifts else ():
            for j, name, k in earlier.moves:
                if name == instance.component and earlier.side == instance.side:
                    positions[:, earlier.first + j] += shifts[(name, instance.side, k)]
    _fall(template, positions, main, targets, rows)
    _cut_lines(template, positions)
    return positions, ~live, aim_missing


def _tilt(
    instance: _Instance, ax: np.ndarray, ah: np.ndarray, roll: np.ndarray, px: np.ndarray, py: np.ndarray
) -> None:
    """Turns the line up to each point with a `tilt` by its share of the roll, and carries the points after it
    along (T-320), in place in `px` and `py` (m, k)."""
    for j, rising, falling in instance.tilt:
        turned = roll * np.where(instance.side * roll > 0.0, rising, falling)
        c, s = np.cos(turned), np.sin(turned)
        step = instance.local[..., j, :] - (0.0 if j == 0 else instance.local[..., j - 1, :])
        base = (ax, ah) if j == 0 else (px[:, j - 1], py[:, j - 1])
        move_x = base[0] + (step[..., 0] * c - step[..., 1] * s) - px[:, j]
        move_y = base[1] + (step[..., 0] * s + step[..., 1] * c) - py[:, j]
        px[:, j:] += move_x[:, None]
        py[:, j:] += move_y[:, None]


def _fall(
    template: _Template,
    positions: np.ndarray,
    main: np.ndarray,
    targets: Mapping[str, np.ndarray],
    rows: np.ndarray,
) -> None:
    """Ends the line up to each point with `falls_to` at the level of the point it names, lays the next point
    level with it, or on it where it is already further out, and carries the points after that along (T-320),
    in place. The next point's offset lies the share `back` of the way from its own, from the axis, to that of
    the point the line starts at. The levels are those of before any such point is moved."""
    falling = [instance for instance in template.instances if instance.falls]
    if not falling:
        return
    before = positions[:, :, 1].copy()
    for instance in falling:
        axis = (main[rows] if instance.frame is None else targets[instance.frame][rows])[:, 0]
        for j, k, back in instance.falls:
            at, following = (
                instance.first + j,
                slice(instance.first + j + 2, instance.first + len(instance.codes)),
            )
            base, line = positions[:, at - 1].copy(), positions[:, at] - positions[:, at - 1]
            drop = np.where(np.isfinite(before[:, k]), np.maximum(base[:, 1] - before[:, k], 0.0), 0.0)
            with np.errstate(divide="ignore", invalid="ignore"):
                share = np.where((drop > 0.0) & (line[:, 1] < 0.0), drop / -line[:, 1], 0.0)
            x = base[:, 0] + share * line[:, 0]
            h = np.where(share > 0.0, base[:, 1] - drop, base[:, 1])
            positions[:, at] = np.column_stack([x, h])
            own = axis + instance.local[..., j + 1, 0]
            own = own + back * (base[:, 0] - own)
            x = np.maximum(own, x) if instance.side > 0 else np.minimum(own, x)
            moved = np.column_stack([x, h]) - positions[:, at + 1]
            positions[:, at + 1] = np.column_stack([x, h])
            positions[:, following] += moved[:, None]


_ABOVE_TOL_M: Final = 1e-9  # a stretch of a line shorter than this does not lie above another


def _cut_lines(template: _Template, positions: np.ndarray) -> None:
    """Cuts every instance with `ends_at` to the first stretch of its line that lies above all the lines it
    names (T-320), in place: a point beyond an end of the stretch is moved onto that end. The lines are those
    of before any cut. A line that is nowhere above them is a point where it ends, and one goes no further out
    than they reach."""
    cut = [instance for instance in template.instances if instance.ends_at]
    if not cut:
        return
    whole = positions.copy()
    for instance in cut:
        own = slice(instance.first, instance.first + len(instance.codes))
        out = float(instance.side)
        x, h = out * whole[:, own, 0], whole[:, own, 1]
        lines = []
        for index in instance.ends_at:
            other = template.instances[index]
            held = slice(other.first, other.first + len(other.codes))
            lines.append((out * whole[:, held, 0], whole[:, held, 1]))
        start, stop = _stretch_above(x, h, lines)
        inner, outer = _on_line(x, h, start[:, None])[:, 0], _on_line(x, h, stop[:, None])[:, 0]
        before, beyond = x < start[:, None], x > stop[:, None]
        positions[:, own, 0] = out * np.where(before, start[:, None], np.where(beyond, stop[:, None], x))
        positions[:, own, 1] = np.where(before, inner[:, None], np.where(beyond, outer[:, None], h))


def _on_line(x: np.ndarray, h: np.ndarray, at: np.ndarray) -> np.ndarray:
    """The height of each row's line through (x, h), (m, k), at the offsets `at` (m, q); the highest where it
    holds an offset more than once, NaN where it does not reach."""
    best = np.full(at.shape, -np.inf)
    for j in range(x.shape[1] - 1):
        x0, x1, h0, h1 = (v[:, None] for v in (x[:, j], x[:, j + 1], h[:, j], h[:, j + 1]))
        reached = (at >= np.minimum(x0, x1)) & (at <= np.maximum(x0, x1))
        if not reached.any():
            continue
        with np.errstate(divide="ignore", invalid="ignore"):
            t = np.where(x1 == x0, 0.0, (at - x0) / (x1 - x0))
            value = np.where(t == 1.0, h1, h0 + t * (h1 - h0))
        value = np.where(x1 == x0, np.maximum(h0, h1), value)
        best = np.where(reached & (value > best), value, best)
    return np.where(np.isfinite(best), best, np.nan)


def _stretch_above(
    x: np.ndarray, h: np.ndarray, lines: Sequence[tuple[np.ndarray, np.ndarray]]
) -> tuple[np.ndarray, np.ndarray]:
    """Where each row's line (x, h) first lies above all of `lines`, as (from, to) in its own offsets, which
    run outward. Between two neighbouring breaks every line is straight, so each keeps a line above it up to
    one crossing."""
    first, last = x[:, 0], x[:, -1]
    reach = np.nanmax(
        np.column_stack([first, *(np.where(np.isfinite(lx), lx, -np.inf).max(axis=1) for lx, _ in lines)]),
        axis=1,
    )
    last = np.minimum(last, np.maximum(reach, first))
    breaks = np.concatenate([x, *(lx for lx, _ in lines)], axis=1)
    breaks = np.where(np.isfinite(breaks), breaks, first[:, None])
    breaks = np.sort(np.clip(breaks, first[:, None], last[:, None]), axis=1)
    a, b = breaks[:, :-1], breaks[:, 1:]
    # a piece without a length in any row says nothing: most breaks are shared or lie beyond the line
    wide = (b > a).any(axis=0)
    if wide.any():
        a, b = a[:, wide], b[:, wide]
    lo, hi = a.copy(), b.copy()
    # each piece is read at two points inside it, so a line that starts or ends at a break counts in full
    third, own = (b - a) / 3.0, []
    for at in (a + third, b - third):
        own.append(_on_line(x, h, at))
    for lx, lh in lines:
        near = own[0] - _on_line(lx, lh, a + third)
        far = own[1] - _on_line(lx, lh, b - third)
        d0, d1 = 2.0 * near - far, 2.0 * far - near  # at the piece's ends
        with np.errstate(divide="ignore", invalid="ignore"):
            root = a + (b - a) * d0 / (d0 - d1)
        under0, under1 = d0 < 0.0, d1 < 0.0
        lo = np.where(under0 & ~under1, np.maximum(lo, root), lo)
        hi = np.where(~under0 & under1, np.minimum(hi, root), hi)
        hi = np.where(under0 & under1, -np.inf, hi)
    above = hi - lo > _ABOVE_TOL_M
    found = above.any(axis=1)
    rows = np.arange(len(x))
    begin = np.argmax(above, axis=1)
    start = np.where(found, lo[rows, begin], last)
    stop = np.where(found, hi[rows, begin], last)
    for k in range(a.shape[1]):  # the pieces after it that carry the stretch on
        joined = found & (k > begin) & above[:, k] & (lo[:, k] - stop <= _ABOVE_TOL_M)
        stop = np.where(joined, hi[:, k], stop)
    return start, stop


def _shift(
    instance: _Instance,
    j: int,
    frame: np.ndarray,
    link: tuple[np.ndarray, np.ndarray],
    px: np.ndarray,
    py: np.ndarray,
) -> np.ndarray:
    """How far the cant carries point `j` of `instance` outward along the link it ends on (T-317), (m, 2):
    from its place with the bed level at the profile's height to the one it has. Zero where it moves inward,
    so what moves with it is never nearer to the track than its own offset says."""
    ax, ah = frame[:, 0], frame[:, 2]
    level_x = ax[:, None] + instance.local[..., 0]
    level_y = ah[:, None] + instance.local[..., 1]
    base = (ax, ah) if j == 0 else (level_x[:, j - 1], level_y[:, j - 1])
    _end(j, base, *link, level_x, level_y)
    moved = np.column_stack([px[:, j] - level_x[:, j], py[:, j] - level_y[:, j]])
    out = (instance.side * moved[:, 0] > 0.0) & (frame[:, 3] != 0.0)
    return np.where(out[:, None], moved, 0.0)


def _end(
    j: int,
    base: tuple[np.ndarray, np.ndarray],
    a: np.ndarray,
    b: np.ndarray,
    px: np.ndarray,
    py: np.ndarray,
    within: bool = False,
) -> None:
    """Moves point `j` along its line from `base` to where it meets the line through `a` and `b`, in place in
    `px` and `py` (T-303). The link counts as endless, so a slope steeper than the link always ends on it.
    Where the two lines do not meet ahead of `base`, or the link is missing, the point keeps its place.
    `within` holds the point between `a` and `b`: past an end it is that end (T-317)."""
    dx, dy = px[:, j] - base[0], py[:, j] - base[1]
    ex, ey = b[:, 0] - a[:, 0], b[:, 1] - a[:, 1]
    cross = dx * ey - dy * ex
    with np.errstate(divide="ignore", invalid="ignore"):
        t = ((a[:, 0] - base[0]) * ey - (a[:, 1] - base[1]) * ex) / cross
        met = np.isfinite(t) & (t > 0.0)
        px[:, j] = np.where(met, base[0] + t * dx, px[:, j])
        py[:, j] = np.where(met, base[1] + t * dy, py[:, j])
    if within:
        size = ex * ex + ey * ey
        along = (px[:, j] - a[:, 0]) * ex + (py[:, j] - a[:, 1]) * ey
        u = np.clip(np.divide(along, size, out=np.zeros_like(size), where=size > 0.0), 0.0, 1.0)
        px[:, j], py[:, j] = a[:, 0] + u * ex, a[:, 1] + u * ey


def _aim(
    instance: _Instance,
    ax: np.ndarray,
    ah: np.ndarray,
    roll: np.ndarray,
    px: np.ndarray,
    py: np.ndarray,
    lines: Mapping[tuple[str, int], np.ndarray],
    rows: np.ndarray,
    missing_names: dict[str, np.ndarray] | None = None,
    live: np.ndarray | None = None,
) -> np.ndarray:
    """Moves the points of `instance` that aim at lines onto them, in place in `px` and `py` (m, k), and
    answers the rows where a target has no crossing or no level (T-260, contract 2). Each target name missing
    at a live row is marked in `missing_names` when it is given (T-262).

    A horizontal target sets the point's offset to the crossing's, its outward distance from the attach
    point clamped to the point's bounds; a level target sets its height to the crossing's level. On a track
    plane the point's own offsets are solved for: both when it has both targets, else the one its target
    fixes, the other kept, so the point stays on the rolled plane. Where a target is missing the point keeps
    its own position."""
    missing = np.zeros(len(rows), dtype=bool)
    side = instance.side
    c, s = np.cos(roll), np.sin(roll)
    names = instance.aim_names or ((None, None),) * len(instance.aims)
    for (j, offset_key, level_key, low, high), (offset_name, level_name) in zip(
        instance.aims, names, strict=True
    ):
        want_x = np.full(len(rows), np.nan)
        want_y = np.full(len(rows), np.nan)
        if offset_key is not None:
            crossing = lines.get((offset_key, side))
            found = crossing[rows, 0] if crossing is not None else np.full(len(rows), np.nan)
            distance = np.clip(side * (found - ax), low, high)
            want_x = ax + side * distance
            missing |= ~np.isfinite(want_x)
            _mark(missing_names, offset_name, ~np.isfinite(want_x), live)
        if level_key is not None:
            crossing = lines.get((level_key, side))
            want_y = crossing[rows, 1] if crossing is not None else np.full(len(rows), np.nan)
            missing |= ~np.isfinite(want_y)
            _mark(missing_names, level_name, ~np.isfinite(want_y), live)
        has_x, has_y = np.isfinite(want_x), np.isfinite(want_y)
        lx0, ly0 = instance.local[..., j, 0], instance.local[..., j, 1]
        if instance.plane == "track":
            dxp = np.where(has_x, want_x, 0.0) - ax
            dyp = np.where(has_y, want_y, 0.0) - ah
            both_lx, both_ly = c * dxp + s * dyp, -s * dxp + c * dyp
            x_lx = (dxp + ly0 * s) / c
            y_ly = (dyp - lx0 * s) / c
            lx = np.where(has_x & has_y, both_lx, np.where(has_x, x_lx, lx0))
            ly = np.where(has_x & has_y, both_ly, np.where(has_y, y_ly, ly0))
            px[:, j] = np.where(has_x | has_y, ax + (lx * c - ly * s), px[:, j])
            py[:, j] = np.where(has_x | has_y, ah + (lx * s + ly * c), py[:, j])
        else:
            px[:, j] = np.where(has_x, want_x, px[:, j])
            py[:, j] = np.where(has_y, want_y, py[:, j])
    return missing


def _mark(
    missing_names: dict[str, np.ndarray] | None, name: str | None, rows: np.ndarray, live: np.ndarray | None
) -> None:
    """Marks the rows where the target `name` is missing (T-262); nothing without a map or a name."""
    if missing_names is None or name is None:
        return
    found = rows if live is None else rows & live
    held = missing_names.get(name)
    missing_names[name] = found if held is None else held | found


# --- ground and earthworks -------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class _Profile:
    """A daylight rule outward from its start point: a piecewise linear r -> dh through its breaks, from
    (0, 0), continued past the last break at `slope_after`. `codes` names the link of each piece, the one from
    each break to the next and the last one past the last break."""

    rs: np.ndarray
    hs: np.ndarray
    slopes: np.ndarray
    codes: tuple[str, ...]

    def __call__(self, r: np.ndarray) -> np.ndarray:
        i = np.clip(np.searchsorted(self.rs, r, side="right") - 1, 0, len(self.rs) - 1)
        return self.hs[i] + (r - self.rs[i]) * self.slopes[i]


def _segment_profile(
    breaks: Sequence[tuple[float, float]], slope_after: float, codes: Sequence[str]
) -> _Profile:
    rs = np.array([b[0] for b in breaks], dtype=np.float64)
    hs = np.array([b[1] for b in breaks], dtype=np.float64)
    slopes = np.empty(len(rs))
    if len(rs) > 1:
        slopes[:-1] = np.diff(hs) / np.diff(rs)
    slopes[-1] = slope_after
    assert len(codes) == len(rs)
    return _Profile(rs, hs, slopes, tuple(codes))


def _cut_profile(cut: CutValues, reach: float) -> _Profile:
    """The cut rule: the ditch, if any, then the cut slope up, with a bench after every `bench_every_m` of
    rise, out to twice the reach (T-257). A bench is coded `berm`, as a fill's berm is."""
    breaks = [(0.0, 0.0)]
    codes: list[str] = []
    if cut.ditch is not None:
        d = cut.ditch
        a = d.depth / d.slope_in
        b = a + d.width
        breaks.append((a, -d.depth))
        if d.width > 0.0:
            breaks.append((b, -d.depth))
        breaks.append((b + d.depth / d.slope_out, 0.0))
        codes = [DITCH_CODE] * (len(breaks) - 1)
    if cut.bench_every_m is not None and cut.bench_width > 0.0:
        rise = cut.bench_every_m / cut.slope
        r, h = breaks[-1]
        while r <= 2.0 * reach:
            r, h = r + rise, h + cut.bench_every_m
            breaks.append((r, h))
            codes.append(SLOPE_CODE)
            r, h = r + cut.bench_width, h - cut.bench_slope * cut.bench_width
            breaks.append((r, h))
            codes.append(BERM_CODE)
    return _segment_profile(breaks, cut.slope, [*codes, SLOPE_CODE])


def _fill_profile(fill: FillValues, reach: float) -> _Profile:
    """The fill rule: the fill slope down, with a berm after every `berm_every_m` of height, out to twice the
    reach. A fill with a break (T-262) runs at its slope down to `break_height_m` and at `lower_slope` below;
    both pieces are coded `slope`."""
    if fill.break_height_m is not None and fill.lower_slope is not None:
        run = fill.break_height_m / fill.slope
        return _segment_profile(
            [(0.0, 0.0), (run, -fill.break_height_m)], -fill.lower_slope, [SLOPE_CODE, SLOPE_CODE]
        )
    if fill.berm_every_m is None or fill.berm_width <= 0.0:
        return _segment_profile([(0.0, 0.0)], -fill.slope, [SLOPE_CODE])
    run = fill.berm_every_m / fill.slope
    breaks = [(0.0, 0.0)]
    codes: list[str] = []
    r = h = 0.0
    while r <= 2.0 * reach:
        r, h = r + run, h - fill.berm_every_m
        breaks.append((r, h))
        codes.append(SLOPE_CODE)
        r = r + fill.berm_width
        breaks.append((r, h))
        codes.append(BERM_CODE)
    return _segment_profile(breaks, -fill.slope, [*codes, SLOPE_CODE])


def _base_offsets(rule: DaylightValues) -> np.ndarray:
    """Phase 1's offsets (`earthworks.section_offsets`): every multiple of the spacing short of the reach, and
    the reach, mirrored."""
    limit, spacing = rule.max_reach_m, rule.sample_spacing_m
    grid = np.arange(0.0, limit, spacing)
    grid = grid[limit - grid > _SAMPLE_TOL * spacing]
    positive = np.concatenate([grid, [limit]])
    return np.concatenate([-positive[:0:-1], positive])


@dataclass(frozen=True, eq=False)
class _Side:
    """One side's daylight rule: its two profiles, the runs of their breaks, and its fill's toe ditch."""

    cut: _Profile
    fill: _Profile
    breaks: np.ndarray
    toe_ditch: DitchValues | None

    @staticmethod
    def of(values: SideValues, reach: float) -> _Side:
        cut, fill = _cut_profile(values.cut, reach), _fill_profile(values.fill, reach)
        return _Side(cut, fill, np.concatenate([cut.rs, fill.rs]), values.fill.toe_ditch)


@dataclass(frozen=True, eq=False)
class _Rule:
    """A daylight rule with each side's profiles and its sample grid, built once per rule."""

    values: DaylightValues
    left: _Side
    right: _Side
    base: np.ndarray

    def side(self, side: int) -> _Side:
        return self.left if side > 0 else self.right

    @staticmethod
    def of(values: DaylightValues) -> _Rule:
        reach = values.max_reach_m
        left = _Side.of(values.side(1), reach)
        right = left if values.side(-1) == values.side(1) else _Side.of(values.side(-1), reach)
        return _Rule(values, left, right, _base_offsets(values))


def _linear_parts(width: np.ndarray, da: np.ndarray, db: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(cut, fill) of pieces on which ground minus datum runs linearly from `da` to `db`, split at the zero
    crossing: Phase 1's `_linear_parts`, on arrays."""
    cut = np.zeros_like(width)
    fill = np.zeros_like(width)
    above = (da >= 0.0) & (db >= 0.0)
    below = ~above & (da <= 0.0) & (db <= 0.0)
    mixed = ~(above | below)
    cut[above] = (da[above] + db[above]) * width[above] / 2.0
    fill[below] = -(da[below] + db[below]) * width[below] / 2.0
    if mixed.any():
        a, b, w = da[mixed], db[mixed], width[mixed]
        f = a / (a - b)
        up = a > 0.0
        cut[mixed] = np.where(up, a * f * w / 2.0, b * (1.0 - f) * w / 2.0)
        fill[mixed] = np.where(up, -b * (1.0 - f) * w / 2.0, -a * f * w / 2.0)
    return cut, fill


def _parts_of(
    width: np.ndarray, da: np.ndarray, db: np.ndarray, strip: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(cut, fill, stripped fill) of pieces as `_linear_parts` gives them, the cut from the ground lowered by
    the topsoil `strip`: the topsoil taken off a cut is not dug a second time. The stripped fill reaches down
    to that lowered ground too (T-322)."""
    cut, fill = _linear_parts(width, da, db)
    if strip > 0.0:
        cut, stripped = _linear_parts(width, da - strip, db - strip)
        return cut, fill, stripped
    return cut, fill, fill


def _span_moment(
    start: np.ndarray, direction: int, width: np.ndarray, a: np.ndarray, b: np.ndarray
) -> np.ndarray:
    """∫ y·d dy over pieces that leave the offset `start` in `direction` (+1 left), d linear from a to b."""
    return width * (start * (a + b) / 2.0 + direction * width * (a + 2.0 * b) / 6.0)


def _moments_of(
    start: np.ndarray, direction: int, width: np.ndarray, da: np.ndarray, db: np.ndarray, strip: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The first moments (cut, fill, stripped fill) about the axis, ∫ y dA with y left positive, of the pieces
    `_parts_of` gives the areas of. A volume along a curve needs them (`volumes`)."""

    def parts(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        mixed = a * b < 0.0
        first = np.where(mixed, np.divide(a, a - b, out=np.ones_like(a), where=mixed), 1.0) * width
        near = _span_moment(start, direction, first, a, np.where(mixed, 0.0, b))
        far = _span_moment(start + direction * first, direction, width - first, np.zeros_like(a), b)
        near_up = np.where(mixed, a > 0.0, a + b > 0.0)
        return np.where(near_up, near, far), -np.where(near_up, far, near)

    cut, fill = parts(da, db)
    if strip > 0.0:
        cut, stripped = parts(da - strip, db - strip)
        return cut, fill, stripped
    return cut, fill, fill


def _sorted_rows(values: np.ndarray, *carried: np.ndarray) -> tuple[np.ndarray, ...]:
    """Each row sorted ascending with NaN last, and the arrays in `carried` in the same order."""
    order = np.argsort(values, axis=1, kind="stable")
    return tuple(np.take_along_axis(a, order, axis=1) for a in (values, *carried))


def _envelope(
    x0: np.ndarray, h0: np.ndarray, x1: np.ndarray, h1: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """The upper envelope of the datum links of each row, (m, d) each, as (x, h) breaks: every link end and
    every crossing of two links, each at the highest link there; the envelope is linear between its breaks.
    Rows are (m, c), sorted, without repeats, NaN-padded."""
    m, d = x0.shape
    i, j = np.triu_indices(d, k=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        sa = (h1[:, i] - h0[:, i]) / (x1[:, i] - x0[:, i])
        sb = (h1[:, j] - h0[:, j]) / (x1[:, j] - x0[:, j])
        cross = (h0[:, j] - h0[:, i] + sa * x0[:, i] - sb * x0[:, j]) / (sa - sb)
    lo = np.maximum(np.minimum(x0[:, i], x1[:, i]), np.minimum(x0[:, j], x1[:, j]))
    hi = np.minimum(np.maximum(x0[:, i], x1[:, i]), np.maximum(x0[:, j], x1[:, j]))
    valid = (
        (lo < hi) & (x1[:, i] != x0[:, i]) & (x1[:, j] != x0[:, j]) & (sa != sb) & (lo < cross) & (cross < hi)
    )
    xs = np.concatenate([x0, x1, np.where(valid, cross, np.nan)], axis=1)
    (xs,) = _sorted_rows(xs)
    repeat = np.zeros_like(xs, dtype=bool)
    repeat[:, 1:] = xs[:, 1:] == xs[:, :-1]
    xs = np.where(repeat, np.nan, xs)
    (xs,) = _sorted_rows(xs)
    at = xs[:, :, None]
    a0, b0, a1, b1 = x0[:, None, :], h0[:, None, :], x1[:, None, :], h1[:, None, :]
    with np.errstate(divide="ignore", invalid="ignore"):
        along = b0 + (at - a0) * (b1 - b0) / (a1 - a0)
    h = np.where(at == a0, np.where(a1 == a0, np.maximum(b0, b1), b0), np.where(at == a1, b1, along))
    inside = (at >= np.minimum(a0, a1)) & (at <= np.maximum(a0, a1))
    heights = np.where(inside, h, -np.inf).max(axis=2, initial=-np.inf)
    return xs, np.where(np.isfinite(xs), heights, np.nan)


@dataclass(frozen=True, eq=False)
class _Layouts:
    """The earthworks input of the sections of one group, NaN-padded rows: the sampled offsets, the datum from
    the right daylight start to the left one, the start points, and the index among the offsets of each start
    and of the axis. `ok` is False for a section without a daylight start point."""

    x: np.ndarray  # (m, n)
    count: np.ndarray
    left: np.ndarray
    right: np.ndarray
    centre: np.ndarray
    datum_x: np.ndarray  # (m, d), its ends at the start points, at the datum's own height there
    datum_h: np.ndarray
    line_x: np.ndarray  # its links' whole line, past the start points too: the fill's zones count from it
    line_h: np.ndarray
    datum_count: np.ndarray
    xl: np.ndarray
    hl: np.ndarray
    xr: np.ndarray
    hr: np.ndarray
    ok: np.ndarray


def _nearest(x: np.ndarray, to: np.ndarray) -> np.ndarray:
    return np.argmin(np.where(np.isfinite(x), np.abs(x - to[:, None]), np.inf), axis=1)


def _height_at(
    x0: np.ndarray, h0: np.ndarray, x1: np.ndarray, h1: np.ndarray, at: np.ndarray, otherwise: np.ndarray
) -> np.ndarray:
    """The highest datum link of each row at the offset `at` (m,), its ends included; `otherwise` where no
    link reaches it. The links are (m, d) each, as in `_envelope`."""
    a = at[:, None]
    lo, hi = np.minimum(x0, x1) - _EDGE_TOL_M, np.maximum(x0, x1) + _EDGE_TOL_M
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.clip((a - x0) / (x1 - x0), 0.0, 1.0)
    h = np.where((a >= lo) & (a <= hi), h0 + t * (h1 - h0), np.nan)
    found = np.where(np.isfinite(h), h, -np.inf).max(axis=1, initial=-np.inf)
    return np.where(np.isfinite(found), found, otherwise)


def _layouts(
    rule: _Rule, points: np.ndarray, starts: np.ndarray, datum: np.ndarray, below: bool = False
) -> _Layouts:
    """The earthworks input of a group of sections sharing one skeleton: `points` (m, k, 2) are their output
    points, `starts` the indices of the daylight start points and `datum` (d, 2) the ends of the datum links.
    `below` marks a datum of subgrade links, which passes under the start points: it ends at its own height
    there, where a formation ends at the start points themselves.

    The offsets are Phase 1's base offsets with every datum break and every daylight rule break from either
    start added exactly; a base offset within 1e-9 spacings of a break is that break, and breaks within that
    of each other are one."""
    m = points.shape[0]
    rows = np.arange(m)
    sx = points[:, starts, 0] if len(starts) else np.full((m, 0), np.nan)
    finite = np.isfinite(sx)
    ok = finite.any(axis=1)
    li = (
        starts[np.argmax(np.where(finite, sx, -np.inf), axis=1)]
        if len(starts)
        else np.zeros(m, dtype=np.int64)
    )
    ri = (
        starts[np.argmin(np.where(finite, sx, np.inf), axis=1)]
        if len(starts)
        else np.zeros(m, dtype=np.int64)
    )
    xl, hl = points[rows, li, 0], points[rows, li, 1]
    xr, hr = points[rows, ri, 0], points[rows, ri, 1]
    end_r, end_l = hr, hl
    if len(datum):
        ends = (
            points[:, datum[:, 0], 0],
            points[:, datum[:, 0], 1],
            points[:, datum[:, 1], 0],
            points[:, datum[:, 1], 1],
        )
        if below:
            end_r, end_l = _height_at(*ends, xr, hr), _height_at(*ends, xl, hl)
        line = ex, eh = _envelope(*ends)
        inside = (ex > xr[:, None]) & (ex < xl[:, None])
        ex, eh = np.where(inside, ex, np.nan), np.where(inside, eh, np.nan)
    else:
        ex = eh = np.full((m, 0), np.nan)
        line = None
    dx, dh = _sorted_rows(
        np.concatenate([xr[:, None], ex, xl[:, None]], axis=1),
        np.concatenate([end_r[:, None], eh, end_l[:, None]], axis=1),
    )
    datum_count = np.isfinite(dx).sum(axis=1)
    width = int(datum_count.max(initial=0))
    dx, dh = dx[:, :width], dh[:, :width]
    values = rule.values
    breaks = np.concatenate([dx, xl[:, None] + rule.left.breaks, xr[:, None] - rule.right.breaks], axis=1)
    breaks = np.where(np.abs(breaks) <= values.max_reach_m, breaks, np.nan)
    (breaks,) = _sorted_rows(breaks)
    tol = _SAMPLE_TOL * values.sample_spacing_m
    first = np.ones_like(breaks, dtype=bool)
    first[:, 1:] = ~(breaks[:, 1:] - breaks[:, :-1] <= tol)
    breaks = np.where(first, breaks, np.nan)
    base = np.broadcast_to(rule.base, (m, len(rule.base)))
    merged, is_break = _sorted_rows(
        np.concatenate([base, breaks], axis=1),
        np.concatenate([np.zeros(base.shape, dtype=bool), np.isfinite(breaks)], axis=1),
    )
    w = merged.shape[1]
    index = np.arange(w)
    before = np.maximum.accumulate(np.where(is_break, index, -1), axis=1)
    after = np.minimum.accumulate(np.where(is_break, index, w)[:, ::-1], axis=1)[:, ::-1]
    near_before = np.where(before >= 0, np.take_along_axis(merged, np.clip(before, 0, w - 1), axis=1), np.nan)
    near_after = np.where(after < w, np.take_along_axis(merged, np.clip(after, 0, w - 1), axis=1), np.nan)
    near = np.fmin(np.abs(merged - near_before), np.abs(merged - near_after))
    drop = ~is_break & (near <= tol)
    (x,) = _sorted_rows(np.where(drop, np.nan, merged))
    count = np.isfinite(x).sum(axis=1)
    x = x[:, : int(count.max(initial=0))]
    return _Layouts(
        x=x,
        count=count,
        left=_nearest(x, xl),
        right=_nearest(x, xr),
        centre=_nearest(x, np.zeros(m)),
        datum_x=dx,
        datum_h=dh,
        line_x=dx if line is None else line[0],
        line_h=dh if line is None else line[1],
        datum_count=datum_count,
        xl=xl,
        hl=hl,
        xr=xr,
        hr=hr,
        ok=ok,
    )


@dataclass
class _EarthResult:
    cut: float = 0.0
    fill: float = 0.0
    topsoil: float = 0.0
    moments: tuple[float, float, float] = (0.0, 0.0, 0.0)  # of the cut, the fill and the topsoil
    flags: int = 0
    daylight_offset: list[float] = field(default_factory=lambda: [math.nan, math.nan])
    daylight_height: list[float] = field(default_factory=lambda: [math.nan, math.nan])
    kind: list[str] = field(default_factory=lambda: ["none", "none"])
    paths: list[list[tuple[float, float]]] = field(default_factory=lambda: [[], []])
    codes: list[list[str]] = field(default_factory=lambda: [[], []])
    stripped_fill: tuple[float, float] = (0.0, 0.0)  # T-322: its area and its moment
    zones: tuple[ZoneAreas, ...] = ()


def _gather(values: np.ndarray, index: np.ndarray, valid: np.ndarray) -> np.ndarray:
    out = np.take_along_axis(values, np.clip(index, 0, values.shape[1] - 1), axis=1)
    return np.where(valid, out, np.nan)


@dataclass(frozen=True)
class _ToeDitch:
    """A fill's toe ditch (T-257): its points after the toe, out to where its outer face meets the ground,
    the cut and fill between it and the ground, and the width it takes."""

    points: tuple[tuple[float, float], ...]
    cut: float
    fill: float
    width: float
    moments: tuple[float, float]  # of the cut and the fill, about the axis
    stripped: tuple[float, float]  # the stripped fill and its moment (T-322)
    pieces: tuple[np.ndarray, ...]  # start, width, ditch at both ends, ground less ditch, strip filled


def _toe_ditch(
    ditch: DitchValues, toe: tuple[float, float], side: int, xs: np.ndarray, gs: np.ndarray, strip: float
) -> _ToeDitch:
    """The ditch dug beyond a fill's toe `toe` on side `side`: its inner face falls `depth` at `slope_in`
    from the toe, its bottom runs `width`, and its outer face rises at `slope_out` until it meets the ground,
    the samples `xs`, `gs` beyond the toe taken as linear between them and level past the last. Its cut is
    the area between the ground less its topsoil `strip` and the ditch, split at every crossing as the
    sections' areas are."""
    x_toe, h_toe = toe
    u_ground = np.concatenate([[0.0], np.abs(np.asarray(xs, dtype=np.float64) - x_toe)])
    h_ground = np.concatenate([[h_toe], np.asarray(gs, dtype=np.float64)])
    order = np.argsort(u_ground, kind="stable")
    u_ground, h_ground = u_ground[order], h_ground[order]
    a = ditch.depth / ditch.slope_in
    b = a + ditch.width
    bottom = h_toe - ditch.depth

    def ditch_h(u: np.ndarray) -> np.ndarray:
        u = np.asarray(u, dtype=np.float64)
        return np.where(
            u <= a, h_toe - ditch.slope_in * u, np.where(u <= b, bottom, bottom + ditch.slope_out * (u - b))
        )

    def ground_h(u: np.ndarray) -> np.ndarray:
        return np.interp(u, u_ground, h_ground)

    end = math.nan
    knots = np.unique(np.concatenate([[b], u_ground[u_ground > b]]))
    for u0, u1 in zip(knots[:-1], knots[1:], strict=False):
        d0 = float(ditch_h(u0) - ground_h(u0))
        d1 = float(ditch_h(u1) - ground_h(u1))
        if d0 < 0.0 <= d1:
            end = u0 + (u1 - u0) * (-d0) / (d1 - d0)
            break
    if math.isnan(end):  # past the last sample the ground is level at its height
        last = float(knots[-1])
        rise = float(ground_h(last) - ditch_h(last))
        end = last + max(rise, 0.0) / ditch.slope_out
    pieces = np.unique(np.concatenate([[0.0, a, b, end], u_ground[(u_ground > 0.0) & (u_ground < end)]]))
    width = np.diff(pieces)
    da = ground_h(pieces[:-1]) - ditch_h(pieces[:-1])
    db = ground_h(pieces[1:]) - ditch_h(pieces[1:])
    cut, fill, bare = _parts_of(width, da, db, strip)
    starts = x_toe + side * pieces[:-1]
    cut_moment, fill_moment, bare_moment = _moments_of(starts, side, width, da, db, strip)
    filled = below_crest(np.append(da, db[-1:])[None, :], np.array([len(da)]), strip)[0]
    stripped = (float((bare * filled).sum()), float((bare_moment * filled).sum()))
    held = (starts, width, ditch_h(pieces[:-1]), ditch_h(pieces[1:]), da, db, filled)
    corners = [a, b] if b > a else [a]
    points = [(x_toe + side * u, float(ditch_h(u))) for u in corners if u < end]
    points.append((x_toe + side * end, float(ditch_h(end))))
    moments = (float(cut_moment.sum()), float(fill_moment.sum()))
    return _ToeDitch(tuple(points), float(cut.sum()), float(fill.sum()), float(end), moments, stripped, held)


def _add_moments(
    moments: np.ndarray,
    rows: np.ndarray,
    start: np.ndarray,
    direction: int,
    width: np.ndarray,
    da: np.ndarray,
    db: np.ndarray,
    strip: float,
    filled: np.ndarray,
) -> None:
    """The moments of a row's pieces added to its cut, fill, stripped width and stripped fill, the last where
    the strip is `filled`."""
    cut, fill, bare = _moments_of(start, direction, width, da, db, strip)
    for column, weights in enumerate((cut, fill, width * (start + direction * width / 2.0), bare * filled)):
        moments[:, column] += np.bincount(rows, weights=weights, minlength=len(moments))


def _earthworks(
    rule: _Rule,
    lay: _Layouts,
    g: np.ndarray,
    walled: np.ndarray | None = None,
) -> list[_EarthResult]:
    """Phase 1's daylight walk and areas (`earthworks.section_areas`), on a general datum and daylight, for
    every section of a group at once. `g` holds the ground at the offsets, NaN where there is none. `walled`
    (m, 2), left then right, marks the sides a wall closes at their start point (T-195): no slope, no area
    beyond the start, and the daylight at the start point on the ground. The depths of the fill's zones count
    from the datum's line, where the fill begins (T-322)."""
    m = len(lay.count)
    strip = float(rule.values.topsoil_depth)
    results = [_EarthResult() for _ in range(m)]
    x = lay.x
    lengths = lay.count
    template = np.full(x.shape, np.nan)
    for r in range(m):
        inner = slice(int(lay.right[r]), int(lay.left[r]) + 1)
        n = int(lay.datum_count[r])
        template[r, inner] = np.interp(x[r, inner], lay.datum_x[r, :n], lay.datum_h[r, :n])
    rows = np.arange(m)
    grounded = np.isfinite(g[rows, lay.centre])
    for r in np.nonzero(~grounded)[0]:
        results[r].flags = FLAG_NO_GROUND
    cut_total = np.zeros(m)
    fill_total = np.zeros(m)
    width_total = np.zeros(m)
    stripped_total = np.zeros(m)
    pieces: list[Pieces] = []
    moments = np.zeros((m, 4))  # of the cut, the fill, the stripped width and the stripped fill, on the axis
    flags = np.zeros(m, dtype=np.int64)
    for slot, side in ((0, 1), (1, -1)):
        side_rule = rule.side(side)
        wall = np.zeros(m, dtype=bool) if walled is None else np.asarray(walled[:, slot], dtype=bool)
        edge = lay.left if side > 0 else lay.right
        xe = lay.xl if side > 0 else lay.xr
        he = lay.hl if side > 0 else lay.hr
        count = lengths - edge if side > 0 else edge + 1
        steps = np.arange(int(count.max()))
        index = edge[:, None] + side * steps[None, :]
        valid = steps[None, :] < count[:, None]
        xs = _gather(x, index, valid)
        gs = _gather(g, index, valid)
        g_edge = g[rows, edge]
        live = grounded & np.isfinite(g_edge)
        flags[grounded & ~np.isfinite(g_edge)] |= FLAG_PARTIAL
        cut = g_edge >= he
        sign = np.where(cut, 1.0, -1.0)
        run = np.abs(xs - xe[:, None])
        safe = np.where(valid, run, 0.0)
        side_template = he[:, None] + np.where(cut[:, None], side_rule.cut(safe), side_rule.fill(safe))
        side_template = np.where(valid, side_template, np.nan)
        d = gs - side_template
        s = sign[:, None] * d
        hit = np.isfinite(s) & (s <= 0.0)
        hit[:, 0] = False
        found = hit.any(axis=1)
        last = np.where(found, np.argmax(hit, axis=1), count - 1)
        flags[live & ~found & ~wall] |= FLAG_OPEN_SIDE
        piece = steps[None, :-1] < last[:, None]
        finite_pair = np.isfinite(gs[:, :-1]) & np.isfinite(gs[:, 1:])
        flags[live & ~wall & np.any(piece & ~finite_pair, axis=1)] |= FLAG_PARTIAL
        width = np.abs(xs[:, 1:] - xs[:, :-1])
        da = d[:, :-1].copy()
        db = d[:, 1:].copy()
        end_x = xs[rows, last]
        end_h = side_template[rows, last]
        inside = live & ~wall & found & (s[rows, np.maximum(last, 1)] < 0.0) & (last >= 1)
        for r in np.nonzero(inside)[0]:
            k = int(last[r]) - 1
            f = float(d[r, k] / (d[r, k] - d[r, k + 1])) if math.isfinite(d[r, k]) else 1.0
            width[r, k] *= f
            db[r, k] = 0.0
            end_x[r] = xs[r, k] + f * (xs[r, k + 1] - xs[r, k])
            end_h[r] = side_template[r, k] + f * (side_template[r, k + 1] - side_template[r, k])
        use = piece & finite_pair & (live & ~wall)[:, None]
        rr, kk = np.nonzero(use)
        c, fl, bare = _parts_of(width[rr, kk], da[rr, kk], db[rr, kk], strip)
        filled = ~cut[rr] | below_crest(d, last, strip)[rr, kk]
        stripped_total += np.bincount(rr, weights=bare * filled, minlength=m)
        cut_total += np.bincount(rr, weights=c, minlength=m)
        fill_total += np.bincount(rr, weights=fl, minlength=m)
        width_total += np.bincount(rr, weights=width[rr, kk], minlength=m)
        _add_moments(moments, rr, xs[rr, kk], side, width[rr, kk], da[rr, kk], db[rr, kk], strip, filled)
        if rule.values.fill.zones:
            ends = side_template[:, 1:].copy()
            ends[inside, last[inside] - 1] = end_h[inside]
            held = (xs[rr, kk], side, width[rr, kk], side_template[rr, kk], ends[rr, kk])
            pieces.append(Pieces(rr, *held, da[rr, kk], db[rr, kk], filled))
        for r in np.nonzero(live)[0]:
            result = results[r]
            if wall[r]:
                face = (float(xe[r]), float(g_edge[r]))
                result.daylight_offset[slot], result.daylight_height[slot] = face
                result.kind[slot] = WALL
                result.paths[slot] = [(float(xe[r]), float(he[r])), face]
                result.codes[slot] = [WALL_CODE]
                continue
            result.daylight_offset[slot] = float(end_x[r])
            result.daylight_height[slot] = float(end_h[r])
            result.kind[slot] = "cut" if cut[r] else "fill"
            profile = side_rule.cut if cut[r] else side_rule.fill
            reach = abs(float(end_x[r]) - float(xe[r]))
            bends = (profile.rs > 0.0) & (profile.rs < reach)
            path = [
                (float(xe[r]), float(he[r])),
                *(
                    (float(xe[r]) + side * float(rb), float(he[r]) + float(hb))
                    for rb, hb in zip(profile.rs[bends], profile.hs[bends], strict=True)
                ),
                (float(end_x[r]), float(end_h[r])),
            ]
            codes = list(profile.codes[: len(path) - 1])
            if not cut[r] and found[r] and side_rule.toe_ditch is not None:
                keep = np.isfinite(gs[r]) & (np.abs(xs[r] - xe[r]) > reach)
                ditch = _toe_ditch(side_rule.toe_ditch, path[-1], side, xs[r][keep], gs[r][keep], strip)
                path.extend(ditch.points)
                codes.extend([DITCH_CODE] * len(ditch.points))
                cut_total[r] += ditch.cut
                fill_total[r] += ditch.fill
                width_total[r] += ditch.width
                strip_moment = ditch.width * (float(end_x[r]) + side * ditch.width / 2.0)
                stripped_total[r] += ditch.stripped[0]
                moments[r] += (*ditch.moments, strip_moment, ditch.stripped[1])
                if rule.values.fill.zones:
                    start, *rest = ditch.pieces
                    pieces.append(Pieces(np.full(len(start), r), start, side, *rest))
                result.daylight_offset[slot], result.daylight_height[slot] = ditch.points[-1]
            result.paths[slot] = path
            result.codes[slot] = codes
    span = lay.left - lay.right
    if span.max(initial=0) > 0:
        steps = np.arange(int(span.max()))
        index = lay.right[:, None] + steps[None, :]
        valid = steps[None, :] < span[:, None]
        xa, xb = _gather(x, index, valid), _gather(x, index + 1, valid)
        ga, gb = _gather(g, index, valid), _gather(g, index + 1, valid)
        ta, tb = _gather(template, index, valid), _gather(template, index + 1, valid)
        finite_pair = np.isfinite(ga) & np.isfinite(gb)
        flags[grounded & np.any(valid & ~finite_pair, axis=1)] |= FLAG_PARTIAL
        use = valid & finite_pair & grounded[:, None]
        rr, kk = np.nonzero(use)
        width = (xb - xa)[rr, kk]
        c, fl, bare = _parts_of(width, (ga - ta)[rr, kk], (gb - tb)[rr, kk], strip)
        stripped_total += np.bincount(rr, weights=bare, minlength=m)
        cut_total += np.bincount(rr, weights=c, minlength=m)
        fill_total += np.bincount(rr, weights=fl, minlength=m)
        width_total += np.bincount(rr, weights=width, minlength=m)
        da, db = (ga - ta)[rr, kk], (gb - tb)[rr, kk]
        filled = np.ones(len(rr), dtype=bool)
        _add_moments(moments, rr, xa[rr, kk], 1, width, da, db, strip, filled)
        if rule.values.fill.zones:
            pieces.append(Pieces(rr, xa[rr, kk], 1, width, ta[rr, kk], tb[rr, kk], da, db, filled))
    zones = None
    if rule.values.fill.zones:
        totals = np.column_stack([fill_total, moments[:, 1], stripped_total, moments[:, 3]])
        depths = [zone.depth for zone in rule.values.fill.zones if zone.depth is not None]
        zones = zone_areas(m, pieces, (lay.line_x, lay.line_h), depths, strip, totals)
    for r in np.nonzero(grounded)[0]:
        result = results[r]
        result.cut = float(cut_total[r])
        result.fill = float(fill_total[r])
        result.topsoil = rule.values.topsoil_depth * float(width_total[r])
        cut_moment, fill_moment, width_moment, stripped_moment = moments[r].tolist()
        result.stripped_fill = (float(stripped_total[r]), stripped_moment)
        result.zones = () if zones is None else zones[r]
        result.moments = (cut_moment, fill_moment, rule.values.topsoil_depth * width_moment)
        result.flags = int(flags[r])
    return results


# --- the sections ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Work:
    """The stations to evaluate, each with its region and its transition fraction."""

    stations: np.ndarray
    regions: np.ndarray
    transitions: np.ndarray


@dataclass(frozen=True, eq=False)
class _Skeleton:
    """What every section of one template with the same missing instances shares: the order of its points,
    their codes, keys and planes, its links, the axis points its links need, the daylight start points and the
    datum links."""

    order: np.ndarray  # template point indices, in output order
    codes: tuple[str, ...]
    keys: tuple[str, ...]
    planes: tuple[str, ...]
    axes: tuple[tuple[str | None, str], ...]  # (frame, plane) of each axis point, after the points
    links: np.ndarray  # (k, 2) output indices
    link_codes: tuple[str, ...]
    link_keys: tuple[str, ...]
    starts: np.ndarray  # output indices of the daylight start points
    datum: np.ndarray  # (d, 2) output indices of the ends of the datum links
    below: bool  # whether the datum is the subgrade's
    # the names of a section with its daylight, by the sides' kinds, points and codes: few differ (T-320)
    named: dict[tuple, _Named] = field(default_factory=dict)


@dataclass(frozen=True)
class _Named:
    """The names of a skeleton's points and links with those of one daylight behind them, which every section
    of the same build shares."""

    codes: tuple[str, ...]
    keys: tuple[str, ...]
    planes: tuple[str, ...]
    links: np.ndarray
    link_codes: tuple[str, ...]
    link_keys: tuple[str, ...]

    @staticmethod
    def of(skeleton: _Skeleton, count: int, sides: tuple[tuple[str, int, tuple[str, ...]], ...]) -> _Named:
        """`sides` are the left and the right side's kind, number of path points and link codes, the points
        after the `count` of the skeleton."""
        codes, keys, link_codes, link_keys = [], [], [], []
        links: list[tuple[int, int]] = []
        for mark, (kind, size, names) in zip("LR", sides, strict=True):
            first = count + len(codes)
            codes += [""] * (size - 1) + [DAYLIGHT_CODE] if size else []
            keys += [f"{DAYLIGHT_CODE}.{mark}.{j}" for j in range(size)]
            if size:
                links += [(first + j, first + j + 1) for j in range(len(names))]
                link_codes += names
                link_keys += [f"{DAYLIGHT_CODE}.{mark}.{kind}.{j}" for j in range(len(names))]
        ends = np.asarray(links, dtype=np.int32).reshape(-1, 2)
        return _Named(
            skeleton.codes + tuple(codes),
            skeleton.keys + tuple(keys),
            skeleton.planes + ("level",) * len(codes),
            np.concatenate([skeleton.links, ends]),
            skeleton.link_codes + tuple(link_codes),
            skeleton.link_keys + tuple(link_keys),
        )


def _skeleton(
    template: _Template, missing: frozenset[int], closed: frozenset[tuple[int, int]] = frozenset()
) -> _Skeleton:
    """The skeleton of the sections that miss the instances `missing` and lay no link of `closed`, by
    (instance, link)."""
    order: list[int] = []
    codes: list[str] = []
    keys: list[str] = []
    planes: list[str] = []
    remap: dict[int, int] = {}
    for index, instance in enumerate(template.instances):
        if index in missing:
            continue
        for j in range(len(instance.codes)):
            remap[instance.first + j] = len(order)
            order.append(instance.first + j)
            codes.append(instance.codes[j])
            keys.append(instance.keys[j])
            planes.append(instance.plane)
    axes: list[tuple[str | None, str]] = []
    links: list[tuple[int, int]] = []
    link_codes: list[str] = []
    link_keys: list[str] = []
    for index, instance in enumerate(template.instances):
        if index in missing:
            continue
        for number, (a, b, code, key) in enumerate(instance.links):
            if number in instance.hidden or (index, number) in closed:
                continue
            ends = []
            for end in (a, b):
                if end >= 0:
                    ends.append(remap.get(end, -1))
                elif instance.attach is not None:
                    ends.append(remap.get(instance.attach, -1))
                else:
                    axis = (instance.frame, instance.plane)
                    if axis not in axes:
                        axes.append(axis)
                    ends.append(len(order) + axes.index(axis))
            if min(ends) < 0:
                continue
            links.append((ends[0], ends[1]))
            link_codes.append(code)
            link_keys.append(key)
    start_code = None if template.daylight is None else template.daylight.start_code
    starts = [i for i, code in enumerate(codes) if code == start_code]
    for frame, plane in axes:
        codes.append(AXIS)
        keys.append(f"{AXIS}.{frame or 'alignment'}.{plane}")
        planes.append(plane)
    link_array = np.asarray(links, dtype=np.int32).reshape(-1, 2)
    datum = _datum_links(link_codes)
    return _Skeleton(
        order=np.asarray(order, dtype=np.int64),
        codes=tuple(codes),
        keys=tuple(keys),
        planes=tuple(planes),
        axes=tuple(axes),
        links=link_array,
        link_codes=tuple(link_codes),
        link_keys=tuple(link_keys),
        starts=np.asarray(starts, dtype=np.int64),
        datum=link_array[datum].astype(np.int64),
        below=any(link_codes[k] in SUBGRADE_CODES for k in datum),
    )


@dataclass(eq=False)
class _Group:
    """The sections of a chunk that share a template and its missing instances."""

    template: _Template
    skeleton: _Skeleton
    rows: np.ndarray  # chunk rows
    at: np.ndarray  # the rows of the template's numbers, where they differ between rows
    points: np.ndarray  # (m, k, 2) output points
    missing: bool
    states: tuple[tuple, ...] = ()  # `structure_state` of each row
    aim_missing: np.ndarray | None = None  # (m,) rows with a point whose target line is missing (T-260)
    missing_names: dict[str, np.ndarray] | None = None  # T-262: target name -> (m,) rows it is missing at
    rule: _Rule | None = None
    layouts: _Layouts | None = None
    ground: np.ndarray | None = None
    results: list[_EarthResult] | None = None


def evaluate_sections(
    design: CorridorDesign,
    work: Work,
    *,
    token: CancelToken | None = None,
    progress: Progress | None = None,
    chunk: int = 512,
) -> list[CrossSection]:
    """The cross-section at every station of `work`. The stations of a chunk that share a section's build (the
    points, the links laid and the daylight) are one group, however their numbers differ (T-320,
    `RowResolver`). The token is checked before each step of a group, and `progress(done, total)` is called
    after each chunk."""
    check = no_check if token is None else token.check
    total = len(work.stations)
    out: list[CrossSection] = []
    built = _Built()
    target_ids = role_targets(design)
    for lo in range(0, total, chunk):
        check()
        hi = min(total, lo + chunk)
        stations = work.stations[lo:hi]
        fr = _frames(design, stations, target_ids)
        check()
        prints = frame_fingerprint(fr, target_ids)
        bends = bends_at(design.alignment.horizontal, stations)
        part = Work(stations, work.regions[lo:hi], work.transitions[lo:hi])
        groups = _groups(design, fr, part, built, check)
        _ground(design, fr, groups, check)
        rows_out: list[CrossSection | None] = [None] * (hi - lo)
        for group in groups:
            for i, k in enumerate(group.rows.tolist()):
                if i % 64 == 0:
                    check()
                where = _Row(
                    float(stations[k]), int(work.regions[lo + k]), float(work.transitions[lo + k]), k
                )
                rows_out[k] = _assemble(where, fr, group, i, prints[k], bends[k])
        out.extend(rows_out)  # type: ignore[arg-type]
        if progress is not None:
            progress(hi, total)
    return out


@dataclass
class _Built:
    """What the chunks of a sweep share."""

    templates: dict[tuple[int, int, int], _Template] = field(default_factory=dict)
    skeletons: dict[tuple, _Skeleton] = field(default_factory=dict)
    rules: dict[DaylightValues, _Rule] = field(default_factory=dict)


def _groups(design: CorridorDesign, fr: _Frames, work: Work, built: _Built, check: Check) -> list[_Group]:
    """The sections of `work`, placed, in groups of one build each."""
    groups: list[_Group] = []
    for index in np.unique(work.regions).tolist():
        members = np.nonzero(work.regions == index)[0]
        for held in _sets(design, fr, index, members, work.transitions[members]):
            check()
            key = (index, held.kind, held.mirror)
            template = built.templates.get(key) if held.static else None
            if template is None:
                p = design.prepared[index]
                template = _template(
                    p.region, held.values, content_at(design, index, held.kind), _declared(p), held.mirror
                )
                if held.static:
                    built.templates[key] = template
            groups.extend(
                _grouped(design, fr, work.stations, index, held, template, built.skeletons, built.rules)
            )
    return groups


@dataclass(frozen=True, eq=False)
class PlacedSections:
    """The components' points of some sections of one build, without daylight or ground (T-320): `points`
    (m, k, 2) are the offsets and heights of the points `code` names in the sections `rows`. `missing` says
    that components are left out, as `FLAG_TARGET_MISSING` does."""

    rows: np.ndarray
    code: tuple[str, ...]
    points: np.ndarray
    missing: bool


def place_sections(
    design: CorridorDesign, work: Work
) -> tuple[np.ndarray, np.ndarray, tuple[PlacedSections, ...]]:
    """Where the section lines of `work` lie, (n, 2) centres and left unit normals, and the points of its
    sections, equal to those of `evaluate_sections`."""
    fr = _frames(design, work.stations, role_targets(design))
    groups = _groups(design, fr, work, _Built(), no_check)
    return (
        fr.centre,
        fr.across,
        tuple(PlacedSections(g.rows, g.skeleton.codes, g.points, g.missing) for g in groups),
    )


def content_at(design: CorridorDesign, index: int, kind: int) -> tuple:
    """What a section of region `index` depends on besides the station: the region's content, and in its
    transition the content of the region it blends from. A sweep reuses a section only with the same one."""
    key = design.regions[index].content_key
    return key if kind == 2 else (key, design.regions[index - 1].content_key)


def transition_kind(t: float) -> int:
    """0 at a transition's start, 1 inside it, 2 outside one: `transition_at` is 1 there."""
    return 2 if t >= 1.0 else 0 if t <= 0.0 else 1


CLOSED_LINK_M: Final = 1e-6
"""A link of a component with `ends_at` this short has no length left: it is not laid (T-320)."""


def _closing_links(template: _Template) -> list[tuple[tuple[int, int], int, int]]:
    """The links that may lose their length: ((instance, link), the template's points at its ends)."""
    return [
        ((index, number), a, b)
        for index, instance in enumerate(template.instances)
        if instance.ends_at
        for number, (a, b, _code, _key) in enumerate(instance.links)
        if min(a, b) >= 0
    ]


def _length(positions: np.ndarray, a: int, b: int) -> np.ndarray:
    return np.hypot(*(positions[:, a] - positions[:, b]).T)


def _grouped(
    design: CorridorDesign,
    fr: _Frames,
    stations: np.ndarray,
    index: int,
    held: _Set,
    template: _Template,
    skeletons: dict[tuple, _Skeleton],
    rules: dict[DaylightValues, _Rule],
) -> Iterable[_Group]:
    """The rows of one set, placed at once, in groups that miss the same instances and share a daylight
    rule."""
    placed: Mapping[str, np.ndarray] = fr.targets
    if held.alone:
        bound = _spacing_target(design.prepared[index])
        assert bound is not None
        placed = _alone(fr.targets, fr.main, bound, held.rows)
    names: dict[str, np.ndarray] = {}
    positions, missing, aim_missing = _place(template, fr.main, placed, held.rows, fr.lines, names)
    links = _closing_links(template)
    closed = np.column_stack([missing, *(_length(positions, a, b) <= CLOSED_LINK_M for _, a, b in links)])
    patterns, inverse = np.unique(closed, axis=0, return_inverse=True)
    count = missing.shape[1]
    hidden = tuple(instance.hidden for instance in template.instances)
    for number, pattern in enumerate(patterns):
        sel = np.nonzero(inverse.reshape(-1) == number)[0]
        key = (index, held.mirror, hidden, pattern.tobytes())
        skeleton = skeletons.get(key)
        if skeleton is None:
            skeleton = skeletons[key] = _skeleton(
                template,
                frozenset(np.nonzero(pattern[:count])[0].tolist()),
                frozenset(links[k][0] for k in np.nonzero(pattern[count:])[0].tolist()),
            )
        rows = held.rows[sel]
        points = positions[sel][:, skeleton.order]
        if skeleton.axes:
            axis = np.stack(
                [_axis_points(f, plane, fr.main, placed, rows) for f, plane in skeleton.axes], axis=1
            )
            points = np.concatenate([points, axis], axis=1)
        group = _Group(
            template,
            skeleton,
            rows,
            sel,
            points,
            held.alone or bool(pattern[:count].any()),
            tuple(structure_state(design.structures, float(stations[k])) for k in rows),
            aim_missing[sel],
            {name: rows_missing[sel] for name, rows_missing in names.items()},
        )
        if template.daylight is None:
            yield group
            continue
        for part, daylight in split_daylight(template.daylight, sel):
            each = group if part is None else _part_of(group, part, daylight)
            each.rule = rules.get(daylight)
            if each.rule is None:
                each.rule = rules[daylight] = _Rule.of(daylight)
            each.layouts = _layouts(each.rule, each.points, skeleton.starts, skeleton.datum, skeleton.below)
            yield each


def _part_of(group: _Group, part: np.ndarray, daylight: DaylightValues) -> _Group:
    """The sections `part` of a group that is placed, with their own daylight rule."""
    return replace(
        group,
        template=replace(group.template, daylight=daylight),
        rows=group.rows[part],
        at=group.at[part],
        points=group.points[part],
        states=tuple(group.states[k] for k in part.tolist()),
        aim_missing=group.aim_missing[part],
        missing_names={name: rows[part] for name, rows in group.missing_names.items()},
    )


@dataclass(frozen=True)
class _Row:
    station: float
    region: int
    transition: float
    row: int


def frame_fingerprint(fr: _Frames, target_ids: Sequence[str]) -> np.ndarray:
    """What a section depends on besides its region, per station: the section line, the alignment's frame and
    each target's crossing and frame. Two sections with equal fingerprints and equal region content are equal,
    so a span rebuild reuses a section only where its fingerprint has not changed. The points' target lines'
    crossings come after them (T-260), and last the parameters' values along the track (T-320), so a design
    without them keeps its fingerprints. The radius is held as 1000 / R, which changes by as little as the
    alignment does."""
    parts = [fr.centre, fr.across, fr.main, *(fr.targets[i] for i in target_ids)]
    parts.extend(fr.lines[key] for key in sorted(fr.lines))
    if fr.station is not None:  # T-262: last, and only for a design whose sections read them
        parts.append(_with_inverse_radius(fr.station))
    parts.extend(_with_inverse_radius(fr.bends[bound]) for bound in sorted(fr.bends))
    parts.extend(fr.sides[bound][:, None] for bound in sorted(fr.sides))
    parts.extend(fr.along[key][:, None] for key in sorted(fr.along))
    return np.concatenate(parts, axis=1)


def _with_inverse_radius(columns: np.ndarray) -> np.ndarray:
    """`columns` with 1000 / R in place of the radius, their last."""
    radius = columns[:, -1:]
    inverse = np.divide(1000.0, radius, out=np.where(np.isfinite(radius), 0.0, np.nan), where=radius > 0.0)
    return np.concatenate([columns[:, :-1], inverse], axis=1)


def frames_at(design: CorridorDesign, stations: np.ndarray) -> np.ndarray:
    """`frame_fingerprint` at `stations`, without evaluating any section."""
    target_ids = role_targets(design)
    return frame_fingerprint(_frames(design, np.asarray(stations, dtype=np.float64), target_ids), target_ids)


def _axis_points(
    frame_id: str | None, plane: str, main: np.ndarray, targets: Mapping[str, np.ndarray], rows: np.ndarray
) -> np.ndarray:
    frame = main[rows] if frame_id is None else targets[frame_id][rows]
    return np.column_stack([frame[:, 0], frame[:, 1] if plane == "track" else frame[:, 2]])


def no_check() -> None:
    pass


def _ground(design: CorridorDesign, fr: _Frames, groups: Sequence[_Group], check: Check) -> None:
    """The ground at the sampled offsets of every group with a daylight, one call to the heights of each
    daylight surface per chunk of points, then each group's earthworks in one vectorised pass. A surface the
    design does not hold has no data: its groups' sides find no ground (T-260)."""
    pending = [g for g in groups if g.layouts is not None]
    if not pending:
        return
    by_surface: dict[str, list[_Group]] = {}
    for group in pending:
        by_surface.setdefault(group.template.surface, []).append(group)
    for surface, members in by_surface.items():
        heights = design.heights if surface == STACK else design.surfaces.get(surface)
        _ground_of(heights, fr, members, check)


def _ground_of(heights_of: Heights | None, fr: _Frames, pending: Sequence[_Group], check: Check) -> None:
    es: list[np.ndarray] = []
    ns: list[np.ndarray] = []
    masks: list[np.ndarray] = []
    for group in pending:
        lay = group.layouts
        finite = np.isfinite(lay.x) & lay.ok[:, None]
        centre = fr.centre[group.rows]
        across = fr.across[group.rows]
        es.append((centre[:, 0:1] + lay.x * across[:, 0:1])[finite])
        ns.append((centre[:, 1:2] + lay.x * across[:, 1:2])[finite])
        masks.append(finite)
    e = np.concatenate(es)
    n = np.concatenate(ns)
    heights = np.full(len(e), np.nan)
    if heights_of is not None:
        for lo in range(0, len(e), _CHUNK_POINTS):
            check()
            h, _source = heights_of(e[lo : lo + _CHUNK_POINTS], n[lo : lo + _CHUNK_POINTS])
            heights[lo : lo + _CHUNK_POINTS] = np.asarray(h, dtype=np.float64)
    at = 0
    for group, finite in zip(pending, masks, strict=True):
        check()
        g = np.full(finite.shape, np.nan)
        size = int(finite.sum())
        g[finite] = heights[at : at + size]
        at += size
        group.ground = g
        ok = group.layouts.ok
        group.results = [None] * len(ok)  # type: ignore[list-item]
        if ok.any():
            index = np.nonzero(ok)[0]
            sub = _Layouts(**{name: value[index] for name, value in vars(group.layouts).items()})
            walled = np.array(
                [[(WALL, 1) in group.states[i], (WALL, -1) in group.states[i]] for i in index.tolist()],
                dtype=bool,
            ).reshape(-1, 2)
            for i, result in zip(index.tolist(), _earthworks(group.rule, sub, g[index], walled), strict=True):
                group.results[i] = result


def _assemble(
    where: _Row, fr: _Frames, group: _Group, i: int, frame: np.ndarray, bends: np.ndarray
) -> CrossSection:
    row = where.row
    skeleton = group.skeleton
    template = group.template
    offset = group.points[i, :, 0]
    height = group.points[i, :, 1]
    codes, keys, planes = skeleton.codes, skeleton.keys, skeleton.planes
    links, link_codes, link_keys = skeleton.links, skeleton.link_codes, skeleton.link_keys
    flags = FLAG_TARGET_MISSING if group.missing else 0
    missing_targets: tuple[str, ...] = ()
    if group.aim_missing is not None and bool(group.aim_missing[i]):
        flags |= FLAG_POINT_TARGET_MISSING
        missing_targets = tuple(sorted(n for n, rows in (group.missing_names or {}).items() if bool(rows[i])))
    rule = template.daylight
    daylight: tuple[Sequence[float], Sequence[float]] = ((math.nan, math.nan), (math.nan, math.nan))
    kinds = ("none", "none")
    ground_offset = ground_height = _EMPTY
    ground_h = math.nan
    cut = fill = topsoil = strip = 0.0
    moments = (0.0, 0.0, 0.0)
    stripped = (0.0, 0.0)
    zones: tuple[FillZone, ...] = ()
    if rule is not None and rule.fill.zones:
        zones = tuple(FillZone(z.code, 0.0, 0.0, 0.0, 0.0) for z in rule.fill.zones)
    state = group.states[i] if group.states else ()
    cleared = state == (CLEAR,)
    if cleared:
        flags |= FLAG_STRUCTURE
        result = group.results[i] if rule is not None and group.results is not None else None
        if result is not None:
            lay = group.layouts
            size = int(lay.count[i])
            ground_offset, ground_height = lay.x[i, :size], group.ground[i, :size]
            ground_h = float(group.ground[i, lay.centre[i]])
            flags |= result.flags & FLAG_NO_GROUND
    elif rule is not None:
        result = group.results[i] if group.results is not None else None
        if result is None:
            flags |= FLAG_PARTIAL
        else:
            lay = group.layouts
            size = int(lay.count[i])
            ground_offset, ground_height = lay.x[i, :size], group.ground[i, :size]
            ground_h = float(group.ground[i, lay.centre[i]])
            cut, fill, topsoil = result.cut, result.fill, result.topsoil
            strip = float(rule.topsoil_depth)
            moments = result.moments
            stripped = result.stripped_fill
            if result.zones:
                zones = tuple(FillZone(z.code, *areas) for z, areas in zip(zones, result.zones, strict=True))
            flags |= result.flags
            daylight = (result.daylight_offset, result.daylight_height)
            kinds = (result.kind[0], result.kind[1])
            path = [*result.paths[0], *result.paths[1]]
            if path:
                sides = tuple((kinds[k], len(result.paths[k]), tuple(result.codes[k])) for k in (0, 1))
                named = skeleton.named.get(sides)
                if named is None:
                    named = skeleton.named[sides] = _Named.of(skeleton, len(offset), sides)
                codes, keys, planes = named.codes, named.keys, named.planes
                links, link_codes, link_keys = named.links, named.link_codes, named.link_keys
                extra = np.array(path)
                offset = np.concatenate([offset, extra[:, 0]])
                height = np.concatenate([height, extra[:, 1]])
    targets = tuple(
        (
            role,
            float(fr.targets[alignment_id][row, 4]),
            float(fr.targets[alignment_id][row, 0]),
            float(fr.targets[alignment_id][row, 1]),
        )
        for role, alignment_id in template.roles
    )
    return CrossSection(
        station=where.station,
        region=where.region,
        transition=where.transition,
        centre=(float(fr.centre[row, 0]), float(fr.centre[row, 1])),
        across=(float(fr.across[row, 0]), float(fr.across[row, 1])),
        roll=float(fr.main[row, 3]),
        offset=offset,
        height=height,
        code=codes,
        key=keys,
        plane=planes,
        links=links,
        link_code=link_codes,
        link_key=link_keys,
        daylight_offset=np.array(daylight[0], dtype=np.float64),
        daylight_height=np.array(daylight[1], dtype=np.float64),
        daylight_kind=kinds,
        ground_offset=ground_offset,
        ground_height=ground_height,
        ground_h=ground_h,
        cut_area=cut,
        fill_area=fill,
        topsoil_area=topsoil,
        topsoil_depth=strip,
        flags=flags,
        targets=targets,
        parameters=_at_row(template.parameters, template.varying, int(group.at[i])),
        context=(template.context, where.transition),
        frame=frame,
        structure=state,
        other_track=_other_of(template, fr, row),
        missing_targets=missing_targets,
        moments=moments,
        bends=(float(bends[0]), float(bends[1])),
        stripped_fill=stripped,
        fill_zones=zones,
    )


def _other_of(template: _Template, fr: _Frames, row: int) -> tuple[str, int, float, float] | None:
    if template.other is None:
        return None
    role, sign, declared, bound = template.other
    return (role, sign, declared, float(fr.targets[bound][row, 0]))


_EMPTY = np.empty(0)


def _daylight_path(section: CrossSection, mark: str) -> list[int]:
    """The point indices of one side's daylight path, from its start point (index 0) to its daylight point."""
    prefix = f"{DAYLIGHT_CODE}.{mark}."
    found = [(int(key[len(prefix) :]), k) for k, key in enumerate(section.key) if key.startswith(prefix)]
    return [k for _, k in sorted(found)]


def _datum_links(link_codes: Sequence[str]) -> list[int]:
    """The links the cut and fill are measured to: the subgrade's, or the formation's where there is none."""
    below = [k for k, code in enumerate(link_codes) if code in SUBGRADE_CODES]
    return below or [k for k, code in enumerate(link_codes) if code in DATUM_CODES]


def earthwork_datum(section: CrossSection) -> tuple[np.ndarray, np.ndarray]:
    """The top of the finished earthworks of `section`, what a structure stands on: the upper envelope of its
    formation links between its daylight start points (`_envelope`, the engine's own), and each side's
    daylight path beyond them. Returned as `(offset, height)` from the right daylight to the left one, so a
    vertical face (a wall's) keeps its two points in order. Empty where the section has no daylight, as in a
    clear range. The cut and fill are measured to `earthwork_surface`, which is this one in a section with no
    subgrade.
    """
    return _surface(section, [j for j, code in enumerate(section.link_code) if code in DATUM_CODES], False)


def earthwork_surface(section: CrossSection) -> tuple[np.ndarray, np.ndarray]:
    """The surface the cut and fill of `section` are measured to (the module docstring), as `earthwork_datum`
    gives the finished one: its subgrade where it has one, with a vertical face at each start point."""
    ids = _datum_links(section.link_code)
    return _surface(section, ids, any(section.link_code[j] in SUBGRADE_CODES for j in ids))


def surface_at(sx: np.ndarray, sy: np.ndarray, extra: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The surface `(sx, sy)` with the offsets `extra` that lie between its ends added on it. A vertical face
    keeps its two points, so the area between two such lines is exact."""
    inside = extra[(extra > sx[0]) & (extra < sx[-1]) & ~np.isin(extra, sx)]
    new = np.unique(inside)
    x = np.concatenate([sx, new])
    order = np.argsort(x, kind="stable")
    return x[order], np.concatenate([sy, np.interp(new, sx, sy)])[order]


def _surface(section: CrossSection, ids: list[int], below: bool) -> tuple[np.ndarray, np.ndarray]:
    left = _daylight_path(section, "L")
    right = _daylight_path(section, "R")
    if not left and not right:
        return _EMPTY, _EMPTY
    offset = np.asarray(section.offset, dtype=np.float64)
    height = np.asarray(section.height, dtype=np.float64)
    lo = float(offset[right[0]]) if right else -math.inf
    hi = float(offset[left[0]]) if left else math.inf
    inner_x = inner_h = _EMPTY
    foot: dict[int, float] = {}
    if ids:
        links = np.asarray(section.links, dtype=np.int64).reshape(-1, 2)[ids]
        ends = (
            offset[links[:, 0]][None, :],
            height[links[:, 0]][None, :],
            offset[links[:, 1]][None, :],
            height[links[:, 1]][None, :],
        )
        ex, eh = _envelope(*ends)
        if below:
            for path in (right, left):
                if path:
                    at, h = offset[path[0]], height[path[0]]
                    foot[path[0]] = float(_height_at(*ends, np.array([at]), np.array([h]))[0])
        keep = np.isfinite(ex[0]) & (ex[0] > lo) & (ex[0] < hi)
        inner_x, inner_h = ex[0][keep], eh[0][keep]
    points = [(offset[k], height[k]) for k in reversed(right)]
    if right and foot.get(right[0], height[right[0]]) != height[right[0]]:
        points.append((offset[right[0]], foot[right[0]]))
    points += list(zip(inner_x.tolist(), inner_h.tolist(), strict=True))
    if left and foot.get(left[0], height[left[0]]) != height[left[0]]:
        points.append((offset[left[0]], foot[left[0]]))
    points += [(offset[k], height[k]) for k in left]
    return np.array([x for x, _ in points], dtype=np.float64), np.array(
        [h for _, h in points], dtype=np.float64
    )


def section_at(design: CorridorDesign, station: float, region: int | None = None) -> CrossSection:
    """The cross-section at `station` (contract 3). Where one region ends and the next starts, the next one's,
    unless `region` names one. Raises `SectionError` where no region is assigned."""
    s = float(station)
    index = region_at(design, s) if region is None else int(region)
    if index < 0 or index >= len(design.regions):
        raise SectionError(f"no section is assigned at station {s:g}")
    t = transition_at(design.regions[index], s)
    work = Work(np.array([s]), np.array([index]), np.array([t]))
    near = replace(design)
    vars(near)["kept"] = design.kept.near(s)
    return evaluate_sections(near, work)[0]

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
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from itertools import product
from typing import Final, Protocol

import numpy as np

from coypu_design.alignment.alignment_design import ChainageBreak
from coypu_design.earthworks import FLAG_NO_GROUND, FLAG_OPEN_SIDE, FLAG_PARTIAL, FLAG_STRUCTURE, bends_at
from coypu_design.sections.fills import FillZone, Pieces, ZoneAreas, below_crest, zone_areas
from coypu_design.sections.schema import (
    AXIS,
    EITHER,
    ComponentDef,
    ComponentValues,
    CutValues,
    DaylightValues,
    DitchValues,
    FillValues,
    Section,
    SectionError,
    SectionValues,
    SideValues,
    StationValues,
    blend,
    check_transition,
    resolve,
    station_names_of,
)
from coypu_kernel.cancel import CancelToken
from coypu_kernel.geometry._common import CURVATURE_EPS
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.cant import RotationPivot
from coypu_kernel.lrs import frames, project_xy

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
    parameter to an expression that replaces its own. A `transition_m` above 0 blends the region before into
    this one over its first `transition_m`. `daylight_surface` names the surface the daylight runs to (T-260):
    `stack`, or a key of `CorridorDesign.surfaces`."""

    station_from: float
    station_to: float
    section: Section
    bindings: tuple[tuple[str, str], ...] = ()
    parameter_overrides: tuple[tuple[str, str], ...] = ()
    transition_m: float = 0.0
    daylight_surface: str = STACK

    def __post_init__(self) -> None:
        object.__setattr__(self, "station_from", float(self.station_from))
        object.__setattr__(self, "station_to", float(self.station_to))
        object.__setattr__(self, "transition_m", float(self.transition_m))
        for name in ("bindings", "parameter_overrides"):
            value = getattr(self, name)
            pairs = value.items() if isinstance(value, Mapping) else value
            object.__setattr__(self, name, tuple(sorted((str(k), str(v)) for k, v in pairs)))

    @property
    def content_key(self) -> tuple:
        """What the region's sections depend on, besides the station: equal keys give equal sections."""
        return (
            self.section.sha256,
            self.bindings,
            self.parameter_overrides,
            self.transition_m,
            self.daylight_surface,
        )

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
    def prepared(self) -> tuple[_Prepared, ...]:
        return prepare(self)

    @cached_property
    def other_sides(self) -> Mapping[str, tuple[np.ndarray, np.ndarray]]:
        """Per alignment that is the other track of a section with the side `either`: stations, and on which
        side it lies there (+1 left, -1 right). A section that misses the track takes the nearest (T-317)."""
        found: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        for region in self.regions:
            track = region.section.other_track
            bound = None if track is None else region.binding(track.target)
            if track is not None and track.side == EITHER and bound in self.targets and bound not in found:
                found[bound] = _sides_of(self.alignment, self.targets[bound])
        return found


@dataclass(frozen=True)
class _Prepared:
    region: SectionRegion
    values: SectionValues
    previous: SectionValues | None
    before: SectionRegion | None = None  # the region a transition blends from
    reads_station: bool = False  # T-262: its sections, or those it blends from, read the station variables
    stands_alone: bool = False  # T-317: its section resolves with a spacing of 0, so one track is laid of it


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
    prepare(design)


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
        values = resolve(region.section, dict(region.parameter_overrides))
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
        blended_from = previous if before is not None else None
        reads = bool(station_names_of(region.section, dict(region.parameter_overrides))) or (
            blended_from is not None
            and bool(station_names_of(blended_from.section, dict(blended_from.parameter_overrides)))
        )
        prepared.append(_Prepared(region, values, before, blended_from, reads, _stands_alone(region)))
        previous = region
    return tuple(prepared)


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
    """The section's parameters at `station`, blended in a transition (ADR 0018 §5), in SI units."""
    index = region_at(design, station)
    if index < 0:
        raise SectionError(f"no section is assigned at station {station:g}")
    return dict(_values(design.prepared[index], transition_at(design.regions[index], station)).parameters)


def _values(prepared: _Prepared, t: float) -> SectionValues:
    if prepared.previous is None or t >= 1.0:
        return prepared.values
    return blend(prepared.previous, prepared.values, t)


SPACING_ROUND_M: Final = 1e-6
"""A double-track section's real spacing is rounded to this before its template is resolved (T-261)."""


def _spacing_targets(prepared: Sequence[_Prepared]) -> dict[int, str]:
    """The bound alignment of each region whose section names its other track (T-261)."""
    found: dict[int, str] = {}
    for index, p in enumerate(prepared):
        track = p.region.section.other_track
        if track is not None:
            bound = p.region.binding(track.target)
            if bound is not None:
                found[index] = bound
    return found


def _real_spacing(fr: _Frames, bound: str | None, row: int) -> float | None:
    """The bound track's real spacing at a row, `|offset|` rounded to `SPACING_ROUND_M`; None for a region
    with no other track, or where the section line misses it."""
    if bound is None:
        return None
    offset = float(fr.targets[bound][row, 0])
    if not math.isfinite(offset):
        return None
    return round(abs(offset) / SPACING_ROUND_M) * SPACING_ROUND_M


def _declared(prepared: _Prepared) -> float | None:
    track = prepared.region.section.other_track
    return None if track is None else float(prepared.values.parameters[track.spacing])


def _spaced(
    prepared: _Prepared, t: float, real: float | None, station: StationValues | None = None
) -> SectionValues:
    """The region's values at a transition fraction, with the spacing parameter set to `real` when given, and
    the station variables at `station` when the section reads them (T-262): the region before, in a
    transition, is then resolved at the same station."""
    if real is None and station is None:
        return _values(prepared, t)
    region = prepared.region
    overrides = dict(region.parameter_overrides)
    if real is not None:
        track = region.section.other_track
        assert track is not None
        overrides[track.spacing] = f"{real:.9f} m"
    values = resolve(region.section, overrides, station)
    if prepared.previous is None or t >= 1.0:
        return values
    previous = prepared.previous
    before = prepared.before
    if before is not None:
        overrides_before = dict(before.parameter_overrides)
        reads = station is not None and bool(station_names_of(before.section, overrides_before))
        other = before.section.other_track
        if real is not None and other is not None:
            overrides_before[other.spacing] = f"{real:.9f} m"
        if reads or (real is not None and other is not None):
            previous = resolve(before.section, overrides_before, station if reads else None)
    return blend(previous, values, t)


STATION_ROUND_M: Final = 1e-6
"""The applied cant `cant_m` is rounded to this before a section that reads it is resolved (T-262)."""


def _reads_station(prepared: _Prepared) -> bool:
    """Whether a region's sections depend on the station variables (T-262): its section or its overrides read
    one, or, in a transition, those it blends from do."""
    return prepared.reads_station


def _station_key(fr: _Frames, prepared: Sequence[_Prepared], region: int, row: int) -> StationValues | None:
    """The station variables at a row for a region whose sections depend on them (T-262), else None: the
    template of a section that reads none is the region's own, as before."""
    if fr.station is None or not _reads_station(prepared[region]):
        return None
    cant_side, curve_side, cant_m = (float(v) for v in fr.station[row])
    return (cant_side, curve_side, round(cant_m / STATION_ROUND_M) * STATION_ROUND_M + 0.0)


def station_variables(
    alignment: Alignment, stations: np.ndarray, pivot: RotationPivot | None = None
) -> np.ndarray:
    """The station variables at `stations` (T-262), (n, 3): `cant_side`, `curve_side` and `cant_m`. The cant's
    side is the sign of the track plane's roll (`lrs.frames`): a positive roll lifts the left rail."""
    fr = frames(alignment, np.asarray(stations, dtype=np.float64), pivot)
    return _station_columns(fr.roll, fr.cant_mm, fr.curvature)


def _station_columns(roll: np.ndarray, cant_mm: np.ndarray, curvature: np.ndarray) -> np.ndarray:
    cant_side = np.where(np.asarray(cant_mm) > 0.0, np.sign(roll), 0.0) + 0.0
    curve_side = np.where(np.abs(curvature) < CURVATURE_EPS, 0.0, np.sign(curvature)) + 0.0
    return np.column_stack([cant_side, curve_side, cant_side * np.asarray(cant_mm) / 1000.0])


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
    local: np.ndarray  # (k, 2) offsets: side * dx, dy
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


@dataclass(frozen=True)
class _Template:
    instances: tuple[_Instance, ...]
    daylight: DaylightValues | None
    parameters: Mapping[str, float]
    point_count: int
    owner: tuple[int, ...]  # the instance each point belongs to
    roles: tuple[tuple[str, str], ...]  # (role, alignment id) of the region's bindings
    context: tuple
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
            local = np.column_stack([side * np.asarray(numbers.dx), np.asarray(numbers.dy)])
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
                )
            )
            owner_frames.extend([frame] * len(component.points))
            count += len(component.points)
    return _Template(
        instances=tuple(instances),
        daylight=values.daylight,
        parameters=values.parameters,
        point_count=count,
        owner=tuple(i for i, instance in enumerate(instances) for _ in range(len(instance.local))),
        roles=tuple((role, bindings[role]) for role in sorted(section.roles)),
        context=context,
        other=other,
        surface=region.daylight_surface,
    )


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


def _mirror_at(section: Section, fr: _Frames, bound: str | None, row: int) -> int:
    """How the section is placed at a row (see `_mirrors`): with the side `either`, by the side its bound
    track lies on, and where the section line misses it by the side it has beyond (`other_sides`). A track
    that coincides with this one lies on no side: its offset is rounding error, whose sign changed from
    section to section, and a body lofted between them turned inside out."""
    mirrors = _mirrors(section)
    if len(mirrors) == 1 or bound is None:
        return mirrors[0]
    offset = float(fr.targets[bound][row, 0])
    if not math.isfinite(offset):
        return -1 if fr.sides[bound][row] < 0.0 else 1
    return -1 if offset < -COINCIDENT_M else 1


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
    station: np.ndarray | None = None  # T-262: (n, 3) the station variables, where a region reads them
    # T-317: other track -> (n,) the side it has beyond a station that misses it, 0 where it is there
    sides: Mapping[str, np.ndarray] = field(default_factory=dict)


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
    if any(_reads_station(p) for p in design.prepared):
        station = _station_columns(fr.roll, fr.cant_mm, fr.curvature)
    sides = {
        bound: np.where(np.isfinite(targets[bound][:, 0]), 0.0, _side_beside(design, bound, stations))
        for bound in design.other_sides
        if bound in targets
    }
    return _Frames(centre, across, main, targets, lines, station, sides)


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
    point onto that point; one that moves out with a point follows it (`_shift`). `missing_names`, when given,
    receives the rows where each target name is missing (T-262)."""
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
        lx, ly = instance.local[:, 0], instance.local[:, 1]
        if instance.plane == "track":
            c, s = np.cos(roll)[:, None], np.sin(roll)[:, None]
            px = ax[:, None] + (lx * c - ly * s)
            py = ah[:, None] + (lx * s + ly * c)
        else:
            px = ax[:, None] + lx
            py = ah[:, None] + ly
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
        stop = instance.first + len(instance.local)
        positions[:, instance.first : stop, 0] = np.where(ok[:, None], px, np.nan)
        positions[:, instance.first : stop, 1] = np.where(ok[:, None], py, np.nan)
        for earlier in template.instances[:index] if shifts else ():
            for j, name, k in earlier.moves:
                if name == instance.component and earlier.side == instance.side:
                    positions[:, earlier.first + j] += shifts[(name, instance.side, k)]
    return positions, ~live, aim_missing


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
    level_x = ax[:, None] + instance.local[:, 0]
    level_y = ah[:, None] + instance.local[:, 1]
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
        lx0, ly0 = instance.local[j]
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


def _skeleton(template: _Template, missing: frozenset[int]) -> _Skeleton:
    order: list[int] = []
    codes: list[str] = []
    keys: list[str] = []
    planes: list[str] = []
    remap: dict[int, int] = {}
    for index, instance in enumerate(template.instances):
        if index in missing:
            continue
        for j in range(len(instance.local)):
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
            if number in instance.hidden:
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
    """The cross-section at every station of `work`. The token is checked before each group of stations
    that share a template, since a second track with a changing spacing makes many small groups, and
    `progress(done, total)` is called after each chunk."""
    check = _nothing if token is None else token.check
    prepared = design.prepared
    total = len(work.stations)
    out: list[CrossSection] = []
    TemplateKey = tuple[int, float, float | None, StationValues | None, int, bool]
    templates: dict[TemplateKey, _Template] = {}
    spacings = _spacing_targets(prepared)
    skeletons: dict[tuple[int, bytes], _Skeleton] = {}
    rules: dict[DaylightValues, _Rule] = {}
    target_ids = role_targets(design)
    for lo in range(0, total, chunk):
        check()
        hi = min(total, lo + chunk)
        stations = work.stations[lo:hi]
        fr = _frames(design, stations, target_ids)
        prints = frame_fingerprint(fr, target_ids)
        bends = bends_at(design.alignment.horizontal, stations)
        by_template: dict[TemplateKey, list[int]] = {}
        for k in range(hi - lo):
            region = int(work.regions[lo + k])
            bound = spacings.get(region)
            real = _real_spacing(fr, bound, k)
            alone = bound is not None and real is None and prepared[region].stands_alone
            real = 0.0 if alone else real
            mirror = _mirror_at(prepared[region].region.section, fr, bound, k)
            station = _station_key(fr, prepared, region, k)
            key = (region, float(work.transitions[lo + k]), real, station, mirror, alone)
            by_template.setdefault(key, []).append(k)
        groups: list[_Group] = []
        for key, members in by_template.items():
            check()
            rows = np.asarray(members, dtype=np.int64)
            alone = key[5]
            placed = _alone(fr.targets, fr.main, spacings[key[0]], rows) if alone else fr.targets
            template = templates.get(key)
            if template is None:
                p = prepared[key[0]]
                context = (p.region.content_key, key[1]) + (() if key[2] is None else (key[2],))
                if key[3] is not None:
                    context = (*context, key[3])
                if len(_mirrors(p.region.section)) > 1:
                    context = (*context, key[4])
                template = templates[key] = _template(
                    p.region, _spaced(p, key[1], key[2], key[3]), context, _declared(p), key[4]
                )
            names: dict[str, np.ndarray] = {}
            positions, missing, aim_missing = _place(template, fr.main, placed, rows, fr.lines, names)
            patterns, inverse = np.unique(missing, axis=0, return_inverse=True)
            for p_index, pattern in enumerate(patterns):
                sel = np.nonzero(inverse.reshape(-1) == p_index)[0]
                skey = (id(template), pattern.tobytes())
                skeleton = skeletons.get(skey)
                if skeleton is None:
                    skeleton = skeletons[skey] = _skeleton(
                        template, frozenset(np.nonzero(pattern)[0].tolist())
                    )
                group_rows = rows[sel]
                points = positions[sel][:, skeleton.order]
                if skeleton.axes:
                    axis = np.stack(
                        [_axis_points(f, plane, fr.main, placed, group_rows) for f, plane in skeleton.axes],
                        axis=1,
                    )
                    points = np.concatenate([points, axis], axis=1)
                states = tuple(structure_state(design.structures, float(stations[k])) for k in group_rows)
                group = _Group(
                    template,
                    skeleton,
                    group_rows,
                    points,
                    alone or bool(pattern.any()),
                    states,
                    aim_missing[sel],
                    {name: rows_missing[sel] for name, rows_missing in names.items()},
                )
                if template.daylight is not None:
                    group.rule = rules.get(template.daylight)
                    if group.rule is None:
                        group.rule = rules[template.daylight] = _Rule.of(template.daylight)
                    group.layouts = _layouts(
                        group.rule, points, skeleton.starts, skeleton.datum, skeleton.below
                    )
                groups.append(group)
        _ground(design, fr, groups, check)
        rows_out: list[CrossSection | None] = [None] * (hi - lo)
        for group in groups:
            check()
            for i, k in enumerate(group.rows.tolist()):
                where = _Row(
                    float(stations[k]), int(work.regions[lo + k]), float(work.transitions[lo + k]), k
                )
                rows_out[k] = _assemble(where, fr, group, i, prints[k], bends[k])
        out.extend(rows_out)  # type: ignore[arg-type]
        if progress is not None:
            progress(hi, total)
    return out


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
    crossings come last (T-260), so a design without them keeps its fingerprints."""
    parts = [fr.centre, fr.across, fr.main, *(fr.targets[i] for i in target_ids)]
    parts.extend(fr.lines[key] for key in sorted(fr.lines))
    if fr.station is not None:  # T-262: last, and only for a design whose sections read them
        parts.append(fr.station)
    parts.extend(fr.sides[bound][:, None] for bound in sorted(fr.sides))
    return np.concatenate(parts, axis=1)


def frames_at(design: CorridorDesign, stations: np.ndarray) -> np.ndarray:
    """`frame_fingerprint` at `stations`, without evaluating any section."""
    target_ids = role_targets(design)
    return frame_fingerprint(_frames(design, np.asarray(stations, dtype=np.float64), target_ids), target_ids)


def _axis_points(
    frame_id: str | None, plane: str, main: np.ndarray, targets: Mapping[str, np.ndarray], rows: np.ndarray
) -> np.ndarray:
    frame = main[rows] if frame_id is None else targets[frame_id][rows]
    return np.column_stack([frame[:, 0], frame[:, 1] if plane == "track" else frame[:, 2]])


def _nothing() -> None:
    pass


def _ground(design: CorridorDesign, fr: _Frames, groups: Sequence[_Group], check: Callable[[], None]) -> None:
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


def _ground_of(
    heights_of: Heights | None, fr: _Frames, pending: Sequence[_Group], check: Callable[[], None]
) -> None:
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
    daylight_offset = np.full(2, np.nan)
    daylight_height = np.full(2, np.nan)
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
            daylight_offset[:] = result.daylight_offset
            daylight_height[:] = result.daylight_height
            kinds = (result.kind[0], result.kind[1])
            extra_x: list[float] = []
            extra_h: list[float] = []
            extra_codes: list[str] = []
            extra_keys: list[str] = []
            extra_links: list[tuple[int, int]] = []
            extra_link_codes: list[str] = []
            extra_link_keys: list[str] = []
            base = len(offset)
            for slot, mark in ((0, "L"), (1, "R")):
                path = result.paths[slot]
                if not path:
                    continue
                first = base + len(extra_x)
                for j, (x, h) in enumerate(path):
                    extra_x.append(x)
                    extra_h.append(h)
                    extra_codes.append(DAYLIGHT_CODE if j == len(path) - 1 else "")
                    extra_keys.append(f"{DAYLIGHT_CODE}.{mark}.{j}")
                for j, name in enumerate(result.codes[slot]):
                    extra_links.append((first + j, first + j + 1))
                    extra_link_codes.append(name)
                    extra_link_keys.append(f"{DAYLIGHT_CODE}.{mark}.{kinds[slot]}.{j}")
            if extra_x:
                offset = np.concatenate([offset, extra_x])
                height = np.concatenate([height, extra_h])
                codes = codes + tuple(extra_codes)
                keys = keys + tuple(extra_keys)
                planes = planes + ("level",) * len(extra_x)
                links = np.concatenate([links, np.asarray(extra_links, dtype=np.int32).reshape(-1, 2)])
                link_codes = link_codes + tuple(extra_link_codes)
                link_keys = link_keys + tuple(extra_link_keys)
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
        daylight_offset=daylight_offset,
        daylight_height=daylight_height,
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
        parameters=template.parameters,
        context=template.context,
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
    return evaluate_sections(design, work)[0]

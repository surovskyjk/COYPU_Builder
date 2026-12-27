"""The junction solver (ADR 0020 §2–§7): a family, a placement and the evaluated tracks give the generated
legs, the topology nodes and the components.

`solve` is pure and deterministic: it reads the tracks it is given by id, so their order does not matter, and
every refusal is a `JunctionInfeasible(key, args)`.

Geometry, per kind (ADR 0020 §2). The placement's hand is seen in the direction of travel into the diverging
leg, and the direction says whether that travel runs towards increasing (+1) or decreasing (−1) stations.

- **Turnout.** The leg leaves the main track tangentially at `station`, runs straight for a − t, turns through
  α on an arc of R, and runs straight to b past the centre, which lies a past the start.
- **Symmetrical turnout.** Two legs, one to each side, each turning α/2 on an arc of R; t is R·tan(α/4).
- **Curved turnout.** On a main-track arc of curvature κ_m the leg's curvature is κ_t + κ_m along its length
  (κ_t the straight family's), so it is a chain of three arcs (or fewer).
- **Crossover.** Two turnouts of the turnout family, on two parallel straight tracks, joined by one connecting
  leg: arc R, straight, arc R. Its centres are d / tan α apart along the main track, d the measured spacing.
- **Scissors.** Two crossovers over the same extent, the second from the second track back to the main one.
  The connecting legs cross halfway between the tracks at 2α: a `crossing` node.
- **Diamond.** The intersection of the two tracks nearest to `station`, solved to 1e-9 m; its angle must suit
  the family.
- **A street crossing** (T-265). A diamond family that names street modes (`streets`) also crosses a design of
  such a mode, given as the second track with its carriageway's width along it (`streets` of `solve`): the
  street is crossed on the level, so the junction has rails, bearers and an extent on the main track only over
  the carriageway, half its width over the sine of the angle either side of the crossing, an extent of `b_m`
  either side on the street, no crossing point, no nose and no node (a street is in no rail network).
- **Slips.** A diamond of two straight tracks plus slip routes, each an arc of `slip_radius_m` tangent to both
  tracks in an obtuse sector. A single slip has the route that leaves the main track in the placement's
  direction; a double slip has both. Hand does not apply to diamonds and slips.

Legs are `AlignmentDesign`s with station_start 0, every PI locked, and a profile of two VPIs from the height
of the track at their start to the height of the track (or of the main track) at their end. A leg is named in
`on` and `routes` by its key: its role, with `_2` for a second leg of the same role (`leg_keys`).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any, Final

import numpy as np

from coypu_design.alignment.alignment_design import (
    KNOWN_LOCKS,
    PI,
    VPI,
    AlignmentDesign,
    EditSpan,
    _build_horizontal,
    _moved,
)
from coypu_design.junctions import components as comp
from coypu_design.junctions._path import Path, root
from coypu_design.junctions.components import Bearer, JunctionComponents, Zone
from coypu_design.junctions.family import (
    CROSSING_KINDS,
    CROSSOVER_KINDS,
    DOUBLE_SLIP,
    SCISSORS,
    SINGLE_SLIP,
    SLIP_KINDS,
    SYMMETRICAL_TURNOUT,
    TURNOUT,
    TURNOUT_KINDS,
    JunctionFamily,
    KeyedError,
)
from coypu_kernel.geometry._common import CURVATURE_EPS
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import curvature_side
from coypu_model.network import JunctionKind

LEFT: Final = "left"
RIGHT: Final = "right"
DIVERGING: Final = "diverging"
CONNECTING: Final = "connecting"
CONNECTING_2: Final = "connecting_2"
SLIP_ROUTE: Final = "slip_route"
BEFORE: Final = "before"
AFTER: Final = "after"
STATION_EPS_M: Final = 1e-9
"""Element boundaries closer than this to an extent's ends do not count as inside it."""
StreetWidths = tuple[tuple[float, float, float], ...]
"""A street's carriageway widths along it (T-265): `(station_from, station_to, width_m)`, in station order."""
Streets = Mapping[str, StreetWidths]
CURVATURE_TOL: Final = 1e-12
HEADING_TOL_RAD: Final = 1e-12
PARALLEL_TOL_M: Final = 1e-3
"""Two tracks of a crossover are parallel when their spacing varies by at most this over the extent."""
_SEARCH_STEP_M: Final = 0.5
_SEARCH_START_M: Final = 50.0


class JunctionInfeasible(KeyedError):
    """A junction that cannot be placed. `key` is a stable message key, `message_args` its values."""


@dataclass(frozen=True)
class JunctionPlacement:
    kind: str
    main: str
    station: float
    hand: str = LEFT
    direction: int = 1
    second: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "station", float(self.station))


@dataclass(frozen=True)
class GeneratedLeg:
    role: str
    design: AlignmentDesign
    start: tuple[str | None, float]
    end: tuple[str | None, float]


@dataclass(frozen=True)
class JunctionNode:
    role: str
    kind: JunctionKind
    position: tuple[float, float, float]
    on: tuple[tuple[str, float], ...]
    routes: tuple[tuple[tuple[str, str], tuple[str, str]], ...]


@dataclass(frozen=True)
class JunctionSolution:
    legs: tuple[GeneratedLeg, ...]
    nodes: tuple[JunctionNode, ...]
    components: JunctionComponents
    extent: tuple[tuple[str, float, float], ...]
    warnings: tuple[tuple[str, tuple], ...]
    family_hash: str


def leg_keys(legs) -> tuple[str, ...]:
    """Each leg's key: its role, with `_2`, `_3`… for a later leg of the same role."""
    seen: dict[str, int] = {}
    keys = []
    for leg in legs:
        role = leg.role if isinstance(leg, GeneratedLeg) else str(leg)
        seen[role] = seen.get(role, 0) + 1
        keys.append(role if seen[role] == 1 else f"{role}_{seen[role]}")
    return tuple(keys)


def remap(placement: JunctionPlacement, edit_span: EditSpan) -> JunctionPlacement:
    """The placement with its station mapped through an edit of its main track (ADR 0015 §6): unchanged before
    the span, proportional inside it, shifted by Δ beyond it. An edit of another track changes nothing."""
    if edit_span.alignment_id != placement.main:
        return placement
    a, b = edit_span.before
    s = placement.station
    if s <= a:
        return placement
    if s <= b and b > a:
        return replace(placement, station=_moved(s, a, b, edit_span.delta))
    return replace(placement, station=s + edit_span.delta)


# --- tracks ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class JoinedTrack:
    """A track made of a leg and the design that continues from its end, in one station basis (T-206). Its
    extent is measured as one path: its lines and arcs may change inside it, at the join or on either design,
    and a transition may not."""

    alignment: Alignment


@dataclass(frozen=True)
class _Track:
    id: str
    alignment: Alignment
    design: AlignmentDesign | None
    joined: bool = False


def _track(tracks, track_id: str | None) -> _Track:
    if track_id is None or track_id not in tracks:
        raise JunctionInfeasible("junction.track_missing", (track_id,))
    value: Any = tracks[track_id]
    if isinstance(value, JoinedTrack):
        return _Track(track_id, value.alignment, None, joined=True)
    if isinstance(value, Alignment):
        return _Track(track_id, value, None)
    if isinstance(value, tuple):
        return _Track(track_id, value[0], value[1] if len(value) > 1 else None)
    if hasattr(value, "alignment"):
        return _Track(track_id, value.alignment, getattr(value, "design", None))
    raise JunctionInfeasible("junction.track_missing", (track_id,))


@dataclass(frozen=True)
class _Element:
    """One track's single line or arc over [lo, hi], as a path along increasing stations from lo."""

    track: _Track
    path: Path
    lo: float
    hi: float
    scale: float
    curvature: float

    def station(self, ell) -> np.ndarray:
        return self.lo + np.asarray(ell, dtype=np.float64) / self.scale

    def ell(self, s) -> np.ndarray:
        return (np.asarray(s, dtype=np.float64) - self.lo) * self.scale

    def to_lrs(self, xy) -> tuple[np.ndarray, np.ndarray]:
        ell, y = self.path.project(xy)
        return self.lo + ell / self.scale, y

    def tangent(self, s: float) -> np.ndarray:
        heading = float(self.track.alignment.horizontal.heading(s)[0])
        return np.array([math.cos(heading), math.sin(heading)])

    @property
    def is_line(self) -> bool:
        return self.curvature == 0.0


def _segment_curvature(segment) -> float:
    return float(segment.curvature) if segment.kind == "arc" else 0.0


def _same(a, b) -> bool:
    if a.kind != b.kind or abs(_segment_curvature(a) - _segment_curvature(b)) > CURVATURE_TOL:
        return False
    if a.kind not in ("line", "arc"):
        return False
    jump = abs(math.remainder(b.heading_start - a.heading_end, 2.0 * math.pi))
    return jump <= HEADING_TOL_RAD and float(np.hypot(*(b.start - a.end))) <= 1e-9


def _element(track: _Track, lo: float, hi: float) -> _Element:
    """The track's element over [lo, hi]; refused when it leaves the track, or when a transition or a second
    element lies inside (`junction.main_not_uniform`, with the stations where it changes)."""
    h = track.alignment.horizontal
    start, end = float(h.stations[0]), h.station_end
    if lo < start - STATION_EPS_M or hi > end + STATION_EPS_M:
        raise JunctionInfeasible("junction.outside_track", (track.id, lo, hi))
    bounds = h.stations
    inside = [
        i
        for i in range(len(h.segments))
        if bounds[i] < hi - STATION_EPS_M and bounds[i + 1] > lo + STATION_EPS_M
    ]
    if not inside:
        inside = [int(h.segment_index(lo)[0])]
    first = h.segments[inside[0]]
    if first.kind not in ("line", "arc"):
        raise JunctionInfeasible(
            "junction.main_not_uniform", (track.id, (float(bounds[inside[0]]), float(bounds[inside[0] + 1])))
        )
    changes = [
        float(bounds[j])
        for i, j in zip(inside[:-1], inside[1:], strict=True)
        if not _same(h.segments[i], h.segments[j])
    ]
    transitions = [
        float(bound)
        for i in inside
        if h.segments[i].kind not in ("line", "arc")
        for bound in bounds[i : i + 2]
    ]
    if transitions or (changes and not track.joined):
        raise JunctionInfeasible(
            "junction.main_not_uniform", (track.id, tuple(sorted(set(changes + transitions))))
        )
    scale = float(h.station_scale[inside[0]])
    point = h.point(lo)[0]
    heading = float(h.heading(lo)[0])
    curvature = _segment_curvature(first)
    if changes:
        pieces = [
            (
                (min(hi, float(bounds[i + 1])) - max(lo, float(bounds[i]))) * float(h.station_scale[i]),
                _segment_curvature(h.segments[i]),
            )
            for i in inside
        ]
        path = Path(float(point[0]), float(point[1]), heading, pieces)
        return _Element(track, path, lo, hi, scale, curvature)
    length = max((hi - lo) * scale, 1e-6)
    path = Path(float(point[0]), float(point[1]), heading, [(length, curvature)])
    return _Element(track, path, lo, hi, scale, curvature)


def _scale_at(track: _Track, s: float) -> float:
    h = track.alignment.horizontal
    return float(h.station_scale[int(h.segment_index(s)[0])])


def _elevation(track: _Track, s: float) -> float:
    return float(track.alignment.vertical.elevation(s)[0])


def _sign(hand: str) -> int:
    if hand == LEFT:
        return 1
    if hand == RIGHT:
        return -1
    raise JunctionInfeasible("junction.bad_hand", (hand,))


def _sides(direction: int) -> tuple[str, str]:
    """(toe side, far side) of a node whose turnout extends towards `direction` along the track's stations."""
    return (BEFORE, AFTER) if direction > 0 else (AFTER, BEFORE)


def _unit(heading: float) -> np.ndarray:
    return np.array([math.cos(heading), math.sin(heading)])


def _cross(a: np.ndarray, b: np.ndarray) -> float:
    return float(a[0] * b[1] - a[1] * b[0])


# --- legs ------------------------------------------------------------------------------------------------


def _leg_design(
    key: str,
    family: JunctionFamily,
    path: Path,
    main: _Track,
    h_start: float,
    h_end: float,
) -> AlignmentDesign:
    pis = tuple(PI(e, n, r, locks=KNOWN_LOCKS) for e, n, r in path.vertices())
    cant = main.alignment.cant
    design = AlignmentDesign(
        id=key,
        name=f"{family.name} {key}",
        mode=family.mode,
        station_start=0.0,
        pis=pis,
        vpis=(VPI(0.0, h_start), VPI(path.length, h_end)),
        pivot=cant.pivot,
        gauge_mm=family.gauge_m * 1000.0,
        base_mm=cant.superelevation_base_mm,
    )
    # The last VPI sits at the end the design's own horizontal evaluates to: the closed-form length can
    # differ from it by rounding, and a VPI past the end makes the design infeasible (T-187).
    built = _build_horizontal(design).horizontal
    if built is None:
        return design
    return replace(design, vpis=(VPI(0.0, h_start), VPI(built.station_end, h_end)))


# --- turnouts --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _TurnoutSpec:
    """One turnout of a junction for its components: the track element and the leg it joins."""

    element: _Element
    track_key: str
    s_start: float
    direction: int  # the turnout extends along the element's stations this way
    sigma: int  # the side the leg leaves to, seen in the turnout's direction
    leg: Path
    leg_key: str
    u_start: float
    leg_direction: int  # +1 when the turnout extends along increasing leg arc length
    leg_reach: float  # leg arc length from the turnout start to the end of the turnout
    track_reach: float  # element arc length from the turnout start to the end of the turnout


@dataclass
class _Parts:
    rails: list[comp.RailRequest]
    zones: list[Zone]
    crossings: list[tuple[float, float]]
    noses: list[tuple[float, float]]


def _lrs_point(to_lrs, xy) -> tuple[float, float]:
    owner = getattr(to_lrs, "__self__", None)
    if isinstance(owner, _Element):
        ell, y = owner.path.project1(float(xy[0]), float(xy[1]))
        return owner.lo + ell / owner.scale, y
    s, y = to_lrs(np.atleast_2d(xy))
    return float(s[0]), float(y[0])


def _add(parts: _Parts, line: comp.RailRequest) -> int:
    parts.rails.append(line)
    return len(parts.rails) - 1


def _turnout_parts(family: JunctionFamily, spec: _TurnoutSpec, to_lrs, parts: _Parts) -> None:
    """The rails, the crossing point and the nose of one turnout, and its zone."""
    rail = family.rail
    assert rail is not None and family.switch_length_m is not None
    g = family.gauge_m
    e, d, sig = spec.element, spec.direction, spec.sigma
    ld, u0 = spec.leg_direction, spec.u_start
    ell0 = float(e.ell(spec.s_start))
    ell_end = ell0 + d * spec.track_reach
    u_end = u0 + ld * spec.leg_reach
    track_inner, track_outer = d * sig * g / 2.0, -d * sig * g / 2.0
    leg_inner, leg_outer = -ld * sig * g / 2.0, ld * sig * g / 2.0

    u_c = comp.crossing(spec.leg, leg_inner, e.path, track_inner, u0, u_end)
    point = spec.leg.gauge(u_c, leg_inner)[0]
    ell_c = e.path.project1(float(point[0]), float(point[1]))[0]
    blade = min(family.switch_length_m, abs(u_c - u0), abs(ell_c - ell0))
    first: list[int] = []
    path_e = e.path

    def track_line(role: str, offset: float, a: float, b: float) -> None:
        first.append(_add(parts, comp.RailRequest(role, spec.track_key, path_e, offset, a, b)))

    def leg_line(role: str, offset: float, a: float, b: float) -> None:
        first.append(_add(parts, comp.RailRequest(role, spec.leg_key, spec.leg, offset, a, b)))

    track_line("stock", track_outer, ell0, ell_end)
    track_line("switch_blade", track_inner, ell0, ell0 + d * blade)
    track_line("closure", track_inner, ell0 + d * blade, ell_c)
    track_line("crossing_nose", track_inner, ell_c, ell_end)
    leg_line("stock", leg_outer, u0, u_end)
    leg_line("switch_blade", leg_inner, u0, u0 + ld * blade)
    leg_line("closure", leg_inner, u0 + ld * blade, u_c)
    leg_line("crossing_nose", leg_inner, u_c, u_end)

    forward_leg = ld * comp.tangent(spec.leg, u_c)
    forward_track = d * comp.tangent(path_e, ell_c)
    nose = comp.nose_point(point, forward_leg, forward_track, rail)
    if rail.flangeway_m is not None and rail.check_length_m is not None:
        fw, half = rail.flangeway_m, rail.check_length_m / 2.0
        wing = rail.nose_offset_m + half
        leg_line("wing", -ld * sig * (g / 2.0 - fw), u_c, u_c + ld * wing)
        track_line("wing", d * sig * (g / 2.0 - fw), ell_c, ell_c + d * wing)
        ell_n = path_e.project1(float(nose[0]), float(nose[1]))[0]
        u_n = spec.leg.project1(float(nose[0]), float(nose[1]))[0]
        track_line("check", -d * sig * (g / 2.0 - fw), ell_n - d * half, ell_n + d * half)
        leg_line("check", ld * sig * (g / 2.0 - fw), u_n - ld * half, u_n + ld * half)
    parts.crossings.append(_lrs_point(to_lrs, point))
    parts.noses.append(_lrs_point(to_lrs, nose))
    ends = [_lrs_point(to_lrs, path_e.point1(x))[0] for x in (ell0, ell_end)]
    parts.zones.append(Zone(min(ends), max(ends), tuple(first)))


def _leg_through(
    parts: _Parts, key: str, leg: Path, g: float, u0: float, u1: float, to_lrs, zone: list[int]
) -> None:
    if u1 - u0 <= 1e-9:
        return
    for offset in (-g / 2.0, g / 2.0):
        zone.append(_add(parts, comp.RailRequest("through", key, leg, offset, u0, u1)))


def _track_through(parts: _Parts, specs: list[_TurnoutSpec], g: float) -> None:
    """The plain rails of each track of a crossover where none of its turnouts lies: with them, a track's
    rails cover the junction's whole extent."""
    elements = {spec.track_key: spec.element for spec in specs}
    for key, e in elements.items():
        starts = [(float(e.ell(x.s_start)), x.direction * x.track_reach) for x in specs if x.track_key == key]
        covered = sorted((min(u, u + reach), max(u, u + reach)) for u, reach in starts)
        at = 0.0
        for lo, hi in [*covered, (e.path.length, e.path.length)]:
            if lo - at > 1e-6:
                for offset in (-g / 2.0, g / 2.0):
                    _add(parts, comp.RailRequest("through", key, e.path, offset, at, lo))
            at = max(at, hi)


def _finish_components(
    family: JunctionFamily, parts: _Parts, to_lrs, zones: list[Zone] | None = None
) -> JunctionComponents:
    assert family.bearer is not None and family.rail is not None
    rails = comp.build_rails(parts.rails, to_lrs)
    bearers: list[Bearer] = comp.bearers(
        zones if zones is not None else parts.zones, rails, family.bearer, family.rail
    )
    return JunctionComponents(tuple(rails), tuple(bearers), tuple(parts.crossings), tuple(parts.noses))


def _turnout_params(family: JunctionFamily) -> tuple[float, float, float, float, float]:
    assert family.radius_m is not None and family.a_m is not None and family.b_m is not None
    return family.radius_m, family.arc_turn, family.a_m, family.b_m, family.t


def _solve_turnout(family: JunctionFamily, placement: JunctionPlacement, tracks) -> JunctionSolution:
    main = _track(tracks, placement.main)
    sigma = _sign(placement.hand)
    d = placement.direction
    radius, turn, a, b, t = _turnout_params(family)
    s = placement.station
    scale = _scale_at(main, s)
    lo, hi = sorted((s, s + d * (a + b) / scale))
    element = _element(main, lo, hi)
    k_main = d * element.curvature
    if element.curvature != 0.0:
        rm = 1.0 / abs(element.curvature)
        if family.curved is None:
            raise JunctionInfeasible("junction.curved_not_allowed", (main.id, rm))
        if rm < family.curved.min_main_radius_m:
            raise JunctionInfeasible("junction.main_radius_too_small", (rm, family.curved.min_main_radius_m))
    h = main.alignment.horizontal
    p0 = h.point(s)[0]
    h0 = float(h.heading(s)[0]) + (math.pi if d < 0 else 0.0)
    sides = (sigma, -sigma) if family.kind == SYMMETRICAL_TURNOUT else (sigma,)
    paths: list[Path] = []
    for side in sides:
        k_leg = side / radius + k_main
        if element.curvature != 0.0 and abs(k_leg) >= CURVATURE_EPS:
            assert family.curved is not None
            if 1.0 / abs(k_leg) < family.curved.min_leg_radius_m:
                raise JunctionInfeasible(
                    "junction.leg_radius_too_small", (1.0 / abs(k_leg), family.curved.min_leg_radius_m)
                )
        pieces = [(a - t, k_main), (radius * turn, k_leg), (b - t, k_main)]
        paths.append(Path(float(p0[0]), float(p0[1]), h0, pieces))

    keys = leg_keys([DIVERGING] * len(paths))
    h_start = _elevation(main, s)
    legs = []
    for key, path in zip(keys, paths, strict=True):
        end_s = float(element.to_lrs(path.end_point)[0][0])
        design = _leg_design(
            key, family, path, main, h_start, _elevation(main, float(np.clip(end_s, lo, hi)))
        )
        legs.append(GeneratedLeg(DIVERGING, design, (main.id, s), (None, design.vpis[-1].station)))

    toe, far = _sides(d)
    if family.kind == SYMMETRICAL_TURNOUT:
        routes = tuple(((main.id, toe), (key, AFTER)) for key in keys)
    else:
        routes = (((main.id, toe), (main.id, far)), ((main.id, toe), (keys[0], AFTER)))
    node = JunctionNode(
        "turnout",
        JunctionKind.TURNOUT,
        (float(p0[0]), float(p0[1]), h_start),
        ((main.id, s), *((key, 0.0) for key in keys)),
        routes,
    )

    parts = _Parts([], [], [], [])
    to_lrs = element.to_lrs
    if family.kind == SYMMETRICAL_TURNOUT:
        _symmetrical_parts(family, paths, keys, element, s, d, sigma, to_lrs, parts)
    else:
        spec = _TurnoutSpec(element, main.id, s, d, sigma, paths[0], keys[0], 0.0, 1, paths[0].length, a + b)
        _turnout_parts(family, spec, to_lrs, parts)
    extent = ((main.id, lo, hi),)
    warnings = _warnings(main, paths, keys, element, extent, {main.id: main})
    return JunctionSolution(
        tuple(legs), (node,), _finish_components(family, parts, to_lrs), extent, warnings, family.source_hash
    )


def _symmetrical_parts(family, paths, keys, element: _Element, s, d, sigma, to_lrs, parts: _Parts) -> None:
    rail = family.rail
    assert rail is not None and family.switch_length_m is not None
    g = family.gauge_m
    first, second = paths
    inner_first, inner_second = -sigma * g / 2.0, sigma * g / 2.0
    u_c = comp.crossing(first, inner_first, second, inner_second, 0.0, first.length)
    point = first.gauge(u_c, inner_first)[0]
    v_c = float(second.project(point)[0][0])
    blade = min(family.switch_length_m, u_c, v_c)
    indices: list[int] = []
    for key, path, inner, outer, c in (
        (keys[0], first, inner_first, -inner_first, u_c),
        (keys[1], second, inner_second, -inner_second, v_c),
    ):
        for role, offset, a, b in (
            ("stock", outer, 0.0, path.length),
            ("switch_blade", inner, 0.0, blade),
            ("closure", inner, blade, c),
            ("crossing_nose", inner, c, path.length),
        ):
            indices.append(_add(parts, comp.RailRequest(role, key, path, offset, a, b)))
    nose = comp.nose_point(point, comp.tangent(first, u_c), comp.tangent(second, v_c), rail)
    parts.crossings.append(_lrs_point(to_lrs, point))
    parts.noses.append(_lrs_point(to_lrs, nose))
    parts.zones.append(Zone(element.lo, element.hi, tuple(indices)))


# --- crossovers ------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _CrossLeg:
    path: Path
    start: np.ndarray
    end: np.ndarray
    centre_from: np.ndarray
    centre_to: np.ndarray
    lam: float
    spacing: float
    reach_from: float
    reach_to: float
    end_direction: int  # the travel direction along the target track's stations
    target_line: _Line


@dataclass(frozen=True)
class _Line:
    """A track's straight through station `s` at `anchor`, with unit direction `u` (increasing stations)."""

    track: _Track
    s: float
    anchor: np.ndarray
    u: np.ndarray
    scale: float

    def station(self, xy: np.ndarray) -> float:
        return self.s + float(np.dot(np.asarray(xy) - self.anchor, self.u)) / self.scale


def _line_element(track: _Track, s: float) -> _Line:
    """The track's line at s; refused when it is not a straight there."""
    h = track.alignment.horizontal
    index = int(h.segment_index(s)[0])
    segment = h.segments[index]
    if segment.kind != "line":
        raise JunctionInfeasible("junction.curved_not_allowed", (track.id, _radius_of(segment)))
    return _Line(track, s, h.point(s)[0], _unit(float(h.heading(s)[0])), float(h.station_scale[index]))


def _radius_of(segment) -> float:
    curvature = _segment_curvature(segment)
    return 1.0 / abs(curvature) if curvature != 0.0 else math.inf


_FINE_M = 2.0


def _seed(h, q: np.ndarray) -> np.ndarray:
    """For each point, the station of the nearest of a set of samples around the true foot.

    A segment can hold the foot only if its chord distance less its sagitta bound L²·|κ|max/8 does not exceed
    the smallest chord distance plus bound over all segments. Lines are sampled at their chord foot, which is
    exact; curved candidates every _FINE_M metres."""
    segments = h.segments
    vertices = np.array(
        [(g.start_x, g.start_y) for g in segments] + [tuple(segments[-1].end)], dtype=np.float64
    )
    a, ab = vertices[:-1], np.diff(vertices, axis=0)
    ll = (ab * ab).sum(axis=1)
    t = np.clip(
        ((q[:, None, :] - a[None, :, :]) * ab[None, :, :]).sum(axis=2) / np.where(ll > 0.0, ll, 1.0), 0.0, 1.0
    )
    d = np.hypot(*np.moveaxis(q[:, None, :] - (a[None, :, :] + t[:, :, None] * ab[None, :, :]), 2, 0))
    bound = np.array(
        [g.length**2 * max(abs(g.curvature_start), abs(g.curvature_end)) / 8.0 for g in segments]
    )
    candidate = (d - bound[None, :]) <= (d + bound[None, :]).min(axis=1)[:, None] + 1e-9
    stations = h.stations
    used = np.flatnonzero(candidate.any(axis=0))
    parts = [(stations[:-1] + t * np.diff(stations)[None, :])[:, used]]
    owners = [candidate[:, used]]
    for j in used[bound[used] > 0.0].tolist():
        grid = np.linspace(
            stations[j], stations[j + 1], max(2, math.ceil((stations[j + 1] - stations[j]) / _FINE_M) + 1)
        )
        parts.append(np.broadcast_to(grid, (len(q), len(grid))))
        owners.append(np.broadcast_to(candidate[:, j : j + 1], (len(q), len(grid))))
    samples = np.concatenate(parts, axis=1)
    allowed = np.concatenate(owners, axis=1)
    pts = h.point(samples.ravel()).reshape(samples.shape + (2,))
    d2 = np.where(allowed, ((pts - q[:, None, :]) ** 2).sum(axis=2), np.inf)
    return samples[np.arange(len(q)), np.argmin(d2, axis=1)]


def _feet(track: _Track, xy) -> tuple[np.ndarray, np.ndarray]:
    """Plan projection (s, y) of points onto the track: seeded by `_seed`, refined by Newton on
    (P(s) - Q)·T(s) as in `lrs.project_xy`, without sampling the whole track."""
    h = track.alignment.horizontal
    q = np.atleast_2d(np.asarray(xy, dtype=np.float64))
    lo, hi = float(h.stations[0]), float(h.station_end)
    s = _seed(h, q)
    for _ in range(12):
        p, th, k = h.point(s), h.heading(s), h.curvature(s)
        t = np.column_stack([np.cos(th), np.sin(th)])
        n = np.column_stack([-np.sin(th), np.cos(th)])
        diff = p - q
        fp = 1.0 + k * (diff * n).sum(axis=1)
        step = (diff * t).sum(axis=1) / np.where(np.abs(fp) < 1e-9, 1e-9, fp)
        s = np.clip(s - step, lo, hi)
        if float(np.abs(step).max()) < 1e-10:
            break
    th = h.heading(s)
    y = ((q - h.point(s)) * np.column_stack([-np.sin(th), np.cos(th)])).sum(axis=1)
    return s, y


def _foot(track: _Track, xy: np.ndarray) -> float:
    return float(_feet(track, xy)[0][0])


def _cross_leg(
    turnout: JunctionFamily,
    source: _Track,
    s: float,
    direction: int,
    sigma: int,
    target: _Track,
    target_line: _Line | None = None,
) -> _CrossLeg:
    """The connecting leg from `source` at station s, travelling along `direction`, towards `target` on side
    sigma: arc R, straight, arc R, its end a past the second centre."""
    radius, alpha, a, b, t = _turnout_params(turnout)
    h = source.alignment.horizontal
    p0 = h.point(s)[0]
    heading = float(h.heading(s)[0]) + (math.pi if direction < 0 else 0.0)
    u, n = _unit(heading), _unit(heading + math.pi / 2.0)
    centre = p0 + a * u
    line = target_line if target_line is not None else _line_element(target, _foot(target, centre))
    anchor, u2 = line.anchor, line.u
    if sigma * float(np.dot(anchor - p0, n)) <= 0.0:
        raise JunctionInfeasible("junction.second_on_other_side", (target.id,))
    spacing = abs(_cross(u2, centre - anchor))
    if spacing / math.sin(alpha) < 2.0 * b:
        raise JunctionInfeasible("junction.tracks_too_close", (spacing, turnout.min_crossover_spacing_m))
    w = math.cos(alpha) * u + sigma * math.sin(alpha) * n
    lam = _cross(anchor - centre, u2) / _cross(w, u2)
    centre_to = centre + lam * w
    end_direction = 1 if float(np.dot(u2, u)) > 0.0 else -1
    u2t = end_direction * u2
    alpha_2 = math.atan2(abs(_cross(w, u2t)), float(np.dot(w, u2t)))
    t2 = radius * math.tan(alpha_2 / 2.0)
    pieces = [
        (a - t, 0.0),
        (radius * alpha, sigma / radius),
        (lam - t - t2, 0.0),
        (radius * alpha_2, -sigma / radius),
        (a - t2, 0.0),
    ]
    path = Path(float(p0[0]), float(p0[1]), heading, pieces)
    end = centre_to + a * u2t
    reach_from = (a - t) + radius * alpha + (b - t)
    reach_to = (a - t2) + radius * alpha_2 + (b - t2)
    return _CrossLeg(
        path, p0, end, centre, centre_to, lam, spacing, reach_from, reach_to, end_direction, line
    )


def _parallel_check(main: _Track, second: _Element, stations: tuple[float, float]) -> None:
    """Refused when the spacing of the two tracks, measured at the main track's extent ends, varies by more
    than PARALLEL_TOL_M."""
    points = main.alignment.horizontal.point(np.array(stations))
    _, offsets = second.to_lrs(points)
    variation = float(np.abs(offsets).max() - np.abs(offsets).min())
    if variation > PARALLEL_TOL_M:
        raise JunctionInfeasible("junction.tracks_not_parallel", (main.id, second.track.id, variation))


def _solve_crossover(
    family: JunctionFamily, placement: JunctionPlacement, tracks, turnout: JunctionFamily | None
) -> JunctionSolution:
    if turnout is None:
        raise JunctionInfeasible("junction.turnout_family_missing", (family.turnout,))
    if turnout.kind != TURNOUT or turnout.name != family.turnout:
        raise JunctionInfeasible("junction.turnout_family_mismatch", (family.turnout, turnout.name))
    if placement.second is None:
        raise JunctionInfeasible("junction.track_missing", (None,))
    main = _track(tracks, placement.main)
    second = _track(tracks, placement.second)
    sigma = _sign(placement.hand)
    d = placement.direction
    s = placement.station
    radius, alpha, a, b, t = _turnout_params(turnout)
    g = turnout.gauge_m

    main_line = _line_element(main, s)
    leg1 = _cross_leg(turnout, main, s, d, sigma, second)
    s_end_main = main_line.station(leg1.end)
    main_lo, main_hi = sorted((s, float(s_end_main)))
    element = _element(main, main_lo, main_hi)
    if not element.is_line:
        raise JunctionInfeasible("junction.curved_not_allowed", (main.id, 1.0 / abs(element.curvature)))
    s2_end = leg1.target_line.station(leg1.end)
    s2_start = leg1.target_line.station(leg1.start)
    sec_lo, sec_hi = sorted((s2_start, s2_end))
    second_element = _element(second, sec_lo, sec_hi)
    if not second_element.is_line:
        raise JunctionInfeasible(
            "junction.curved_not_allowed", (second.id, 1.0 / abs(second_element.curvature))
        )
    _parallel_check(main, second_element, (main_lo, main_hi))
    s2_end = float(second_element.to_lrs(leg1.end)[0][0])
    d2 = leg1.end_direction

    legs_paths: list[tuple[str, Path, _Track, float, _Track, float]] = [
        (CONNECTING, leg1.path, main, s, second, s2_end)
    ]
    leg2 = None
    if family.kind == SCISSORS:
        s_q = float(second_element.to_lrs(leg1.start)[0][0])
        leg2 = _cross_leg(turnout, second, s_q, d2, -sigma, main, main_line)
        s_back = float(element.to_lrs(leg2.end)[0][0])
        legs_paths.append((CONNECTING_2, leg2.path, second, s_q, main, s_back))

    legs = []
    for role, path, src, s_from, dst, s_to in legs_paths:
        design = _leg_design(role, turnout, path, main, _elevation(src, s_from), _elevation(dst, s_to))
        legs.append(GeneratedLeg(role, design, (src.id, s_from), (dst.id, s_to)))

    toe1, far1 = _sides(d)
    toe2, far2 = _sides(-d2)
    length_1 = legs[0].design.vpis[-1].station
    nodes = [
        _turnout_node("turnout", main, s, toe1, far1, CONNECTING, AFTER, 0.0),
        _turnout_node("turnout_2", second, s2_end, toe2, far2, CONNECTING, BEFORE, length_1),
    ]
    to_lrs = element.to_lrs
    parts = _Parts([], [], [], [])
    specs = [
        _TurnoutSpec(element, main.id, s, d, sigma, leg1.path, CONNECTING, 0.0, 1, leg1.reach_from, a + b),
        _TurnoutSpec(
            second_element,
            second.id,
            s2_end,
            -d2,
            sigma,
            leg1.path,
            CONNECTING,
            leg1.path.length,
            -1,
            leg1.reach_to,
            a + b,
        ),
    ]
    if leg2 is not None:
        s_q = legs[1].start[1]
        s_back = legs[1].end[1]
        toe3, far3 = _sides(d2)
        toe4, far4 = _sides(-d)
        length_2 = legs[1].design.vpis[-1].station
        nodes.append(_turnout_node("turnout_3", second, s_q, toe3, far3, CONNECTING_2, AFTER, 0.0))
        nodes.append(_turnout_node("turnout_4", main, s_back, toe4, far4, CONNECTING_2, BEFORE, length_2))
        specs.append(
            _TurnoutSpec(
                second_element,
                second.id,
                s_q,
                d2,
                -sigma,
                leg2.path,
                CONNECTING_2,
                0.0,
                1,
                leg2.reach_from,
                a + b,
            )
        )
        specs.append(
            _TurnoutSpec(
                element,
                main.id,
                s_back,
                -d,
                -sigma,
                leg2.path,
                CONNECTING_2,
                leg2.path.length,
                -1,
                leg2.reach_to,
                a + b,
            )
        )
    for spec in specs:
        _turnout_parts(turnout, spec, to_lrs, parts)
    middle: list[int] = []
    _leg_through(
        parts, CONNECTING, leg1.path, g, leg1.reach_from, leg1.path.length - leg1.reach_to, to_lrs, middle
    )
    if leg2 is not None:
        _leg_through(
            parts,
            CONNECTING_2,
            leg2.path,
            g,
            leg2.reach_from,
            leg2.path.length - leg2.reach_to,
            to_lrs,
            middle,
        )
        crossing_node = _scissors_crossing(turnout, leg1, leg2, main, element, parts, middle)
        nodes.append(crossing_node)
    _track_through(parts, specs, g)
    zones = [Zone(main_lo, main_hi, tuple(range(len(parts.rails))))]
    components = _finish_components(turnout, parts, to_lrs, zones)
    extent = ((main.id, main_lo, main_hi), (second.id, sec_lo, sec_hi))
    paths = [leg.path for leg in (leg1, leg2) if leg is not None]
    warnings = _warnings(
        main, paths, leg_keys([lg.role for lg in legs]), element, extent, {main.id: main, second.id: second}
    )
    return JunctionSolution(tuple(legs), tuple(nodes), components, extent, warnings, family.source_hash)


def _turnout_node(
    role: str, track: _Track, s: float, toe: str, far: str, leg: str, leg_side: str, leg_station: float
) -> JunctionNode:
    p = track.alignment.horizontal.point(s)[0]
    on: tuple[tuple[str, float], ...] = ((track.id, s), (leg, leg_station))
    return JunctionNode(
        role,
        JunctionKind.TURNOUT,
        (float(p[0]), float(p[1]), _elevation(track, s)),
        on,
        (((track.id, toe), (track.id, far)), ((track.id, toe), (leg, leg_side))),
    )


def _scissors_crossing(
    turnout: JunctionFamily,
    leg1: _CrossLeg,
    leg2: _CrossLeg,
    main: _Track,
    element: _Element,
    parts: _Parts,
    middle: list[int],
) -> JunctionNode:
    """The crossing of the two connecting legs, and its gauge-face crossing points and noses."""
    w1 = leg1.centre_to - leg1.centre_from
    w2 = leg2.centre_to - leg2.centre_from
    lam = _cross(leg2.centre_from - leg1.centre_from, w2) / _cross(w1, w2)
    x = leg1.centre_from + lam * w1
    u1 = float(leg1.path.project(x)[0][0])
    u2 = float(leg2.path.project(x)[0][0])
    _crossing_parts(turnout, leg1.path, u1, leg2.path, u2, x, element.to_lrs, parts)
    s_main = float(element.to_lrs(x)[0][0])
    return JunctionNode(
        "crossing",
        JunctionKind.CROSSING,
        (float(x[0]), float(x[1]), _elevation(main, s_main)),
        ((CONNECTING, u1), (CONNECTING_2, u2)),
        (((CONNECTING, BEFORE), (CONNECTING, AFTER)), ((CONNECTING_2, BEFORE), (CONNECTING_2, AFTER))),
    )


def _crossing_parts(
    family: JunctionFamily,
    path_a: Path,
    u_a: float,
    path_b: Path,
    u_b: float,
    centre: np.ndarray,
    to_lrs,
    parts: _Parts,
) -> None:
    """The four points where the gauge faces of two crossing paths meet, near their centre-line crossing at
    arc lengths u_a and u_b, and a nose at each acute one."""
    rail = family.rail
    assert rail is not None
    g = family.gauge_m
    t_a, t_b = comp.tangent(path_a, u_a), comp.tangent(path_b, u_b)
    sine = abs(_cross(t_a, t_b))
    reach = g / max(sine, 1e-6) + 1.0
    same = 1.0 if float(np.dot(t_a, t_b)) >= 0.0 else -1.0
    acute = t_a + same * t_b
    acute = acute / float(np.hypot(*acute))
    obtuse = t_a - same * t_b
    obtuse = obtuse / float(np.hypot(*obtuse))
    for off_a in (-g / 2.0, g / 2.0):
        for off_b in (-g / 2.0, g / 2.0):
            u = comp.crossing(path_a, off_a, path_b, off_b, u_a - reach, u_a + reach)
            point = path_a.gauge(u, off_a)[0]
            parts.crossings.append(_lrs_point(to_lrs, point))
            away = point - centre
            if abs(float(np.dot(away, acute))) > abs(float(np.dot(away, obtuse))):
                direction = acute if float(np.dot(away, acute)) > 0.0 else -acute
                parts.noses.append(_lrs_point(to_lrs, point + rail.nose_offset_m * direction))


# --- diamonds and slips ----------------------------------------------------------------------------------


def _intersection(main: _Track, second: _Track, station: float) -> tuple[float, float]:
    """(main station, second station) of the coarse crossing nearest to `station`."""
    h = main.alignment.horizontal
    h2 = second.alignment.horizontal
    start, end = float(h.stations[0]), h.station_end
    width = _SEARCH_START_M
    while True:
        lo, hi = max(start, station - width), min(end, station + width)
        count = max(2, math.ceil((hi - lo) / _SEARCH_STEP_M) + 1)
        grid = np.linspace(lo, hi, count)
        s2, y2 = _feet(second, h.point(grid))
        inside = (s2 > h2.stations[0] + STATION_EPS_M) & (s2 < h2.station_end - STATION_EPS_M)
        step = (hi - lo) / (count - 1)
        change = (np.sign(y2[:-1]) != np.sign(y2[1:])) & inside[:-1] & inside[1:]
        change &= np.abs(y2[:-1]) + np.abs(y2[1:]) <= 1.5 * step
        hits = np.flatnonzero(change)
        if hits.size:
            mids = 0.5 * (grid[hits] + grid[hits + 1])
            k = int(hits[np.argmin(np.abs(mids - station))])
            return float(grid[k]), float(grid[k + 1])
        if lo <= start and hi >= end:
            raise JunctionInfeasible("junction.no_intersection", (main.id, second.id, station))
        width *= 4.0


def street_width_at(spans: StreetWidths, station: float) -> float:
    """The carriageway width (m) at `station` of a street, from its spans `(from, to, width)`: the span that
    holds the station, else the last one that starts before it."""
    found = spans[0][2]
    for lo, hi, width in spans:
        if lo - STATION_EPS_M <= station <= hi + STATION_EPS_M:
            return float(width)
        if lo <= station:
            found = width
    return float(found)


def _solve_crossing(
    family: JunctionFamily, placement: JunctionPlacement, tracks, streets: Streets | None = None
) -> JunctionSolution:
    if placement.second is None:
        raise JunctionInfeasible("junction.track_missing", (None,))
    main = _track(tracks, placement.main)
    second = _track(tracks, placement.second)
    assert family.angle is not None and family.b_m is not None
    h = main.alignment.horizontal
    g0, g1 = _intersection(main, second, placement.station)
    s_guess = _foot(second, h.point(0.5 * (g0 + g1)))
    half = family.b_m
    scale2 = _scale_at(second, s_guess)
    probe = _element(second, *_clip(second, s_guess - half / scale2, s_guess + half / scale2))

    def offset(s: float) -> float:
        p = h.point(s)[0]
        return probe.path.project1(float(p[0]), float(p[1]))[1]

    s_m = _refined(offset, g0, g1, main)
    x = h.point(s_m)[0]
    s_s = float(probe.to_lrs(x)[0][0])
    t_main, t_second = _unit(float(h.heading(s_m)[0])), probe.tangent(s_s)
    angle = math.atan2(abs(_cross(t_main, t_second)), abs(float(np.dot(t_main, t_second))))
    if not family.angle.accepts(angle):
        ratio = 1.0 / math.tan(angle) if angle > 0.0 else math.inf
        raise JunctionInfeasible("junction.angle_mismatch", (math.degrees(angle), ratio))
    street = None if streets is None else streets.get(second.id)
    if street:
        return _street_crossing(family, main, second, s_m, s_s, angle, street)
    slip_t = 0.0
    if family.kind in SLIP_KINDS:
        assert family.slip_radius_m is not None
        slip_t = family.slip_radius_m * math.tan(angle / 2.0)
        half = max(family.b_m, slip_t)
    scale1 = _scale_at(main, s_m)
    e1 = _element(main, s_m - half / scale1, s_m + half / scale1)
    e2 = _element(second, s_s - half / scale2, s_s + half / scale2)
    if family.kind in SLIP_KINDS:
        for e in (e1, e2):
            if not e.is_line:
                raise JunctionInfeasible("junction.curved_not_allowed", (e.track.id, 1.0 / abs(e.curvature)))

    h_node = _elevation(main, s_m)
    routes: list[tuple[tuple[str, str], tuple[str, str]]] = [
        ((main.id, BEFORE), (main.id, AFTER)),
        ((second.id, BEFORE), (second.id, AFTER)),
    ]
    legs: list[GeneratedLeg] = []
    slip_paths: list[Path] = []
    if family.kind in SLIP_KINDS:
        assert family.slip_radius_m is not None
        same = 1 if float(np.dot(t_main, t_second)) > 0.0 else -1
        route_a = (-t_main, same * t_second, (main.id, BEFORE), (second.id, AFTER if same > 0 else BEFORE))
        route_b = (-same * t_second, t_main, (second.id, BEFORE if same > 0 else AFTER), (main.id, AFTER))
        chosen = [route_a, route_b]
        if family.kind == SINGLE_SLIP:
            chosen = [route_a] if placement.direction > 0 else [route_b]
        keys = leg_keys([SLIP_ROUTE] * len(chosen))
        for key, (ray_from, ray_to, end_from, end_to) in zip(keys, chosen, strict=True):
            path = _slip_path(family.slip_radius_m, x, ray_from, ray_to, slip_t)
            track_from = main if end_from[0] == main.id else second
            track_to = main if end_to[0] == main.id else second
            e_from = e1 if track_from is main else e2
            e_to = e1 if track_to is main else e2
            s_from = float(e_from.to_lrs(path.starts[0])[0][0])
            s_to = float(e_to.to_lrs(path.end_point)[0][0])
            design = _leg_design(
                key, family, path, main, _elevation(track_from, s_from), _elevation(track_to, s_to)
            )
            legs.append(GeneratedLeg(SLIP_ROUTE, design, (track_from.id, s_from), (track_to.id, s_to)))
            routes.append((end_from, end_to))
            slip_paths.append(path)

    kind = JunctionKind.SLIP if family.kind in SLIP_KINDS else JunctionKind.CROSSING
    node = JunctionNode(
        "slip" if family.kind in SLIP_KINDS else "crossing",
        kind,
        (float(x[0]), float(x[1]), h_node),
        ((main.id, s_m), (second.id, s_s)),
        tuple(routes),
    )
    parts = _Parts([], [], [], [])
    to_lrs = e1.to_lrs
    g = family.gauge_m
    indices: list[int] = []
    for e in (e1, e2):
        for offset in (-g / 2.0, g / 2.0):
            indices.append(
                _add(parts, comp.RailRequest("through", e.track.id, e.path, offset, 0.0, e.path.length))
            )
    for key, path in zip(leg_keys([SLIP_ROUTE] * len(slip_paths)), slip_paths, strict=True):
        for offset in (-g / 2.0, g / 2.0):
            indices.append(_add(parts, comp.RailRequest("closure", key, path, offset, 0.0, path.length)))
    _crossing_parts(family, e1.path, float(e1.ell(s_m)), e2.path, float(e2.ell(s_s)), x, to_lrs, parts)
    zones = [Zone(e1.lo, e1.hi, tuple(indices))]
    extent = ((main.id, e1.lo, e1.hi), (second.id, e2.lo, e2.hi))
    warnings = _warnings(
        main,
        slip_paths,
        leg_keys([SLIP_ROUTE] * len(slip_paths)),
        e1,
        extent,
        {main.id: main, second.id: second},
    )
    return JunctionSolution(
        tuple(legs),
        (node,),
        _finish_components(family, parts, to_lrs, zones),
        extent,
        warnings,
        family.source_hash,
    )


def _street_crossing(
    family: JunctionFamily,
    main: _Track,
    street: _Track,
    s_m: float,
    s_s: float,
    angle: float,
    widths: StreetWidths,
) -> JunctionSolution:
    """A diamond family's crossing of a street on the level (module docstring): the main track's rails and
    bearers over the street's carriageway, no crossing point and no node."""
    assert family.b_m is not None
    width = street_width_at(widths, s_s)
    reach = 0.5 * width / math.sin(angle)
    scale1 = _scale_at(main, s_m)
    scale2 = _scale_at(street, s_s)
    e1 = _element(main, s_m - reach / scale1, s_m + reach / scale1)
    e2 = _element(street, *_clip(street, s_s - family.b_m / scale2, s_s + family.b_m / scale2))
    parts = _Parts([], [], [], [])
    g = family.gauge_m
    indices = [
        _add(parts, comp.RailRequest("through", main.id, e1.path, offset, 0.0, e1.path.length))
        for offset in (-g / 2.0, g / 2.0)
    ]
    zones = [Zone(e1.lo, e1.hi, tuple(indices))]
    extent = ((main.id, e1.lo, e1.hi), (street.id, e2.lo, e2.hi))
    warnings = _warnings(main, [], (), e1, extent, {main.id: main, street.id: street})
    return JunctionSolution(
        (),
        (),
        _finish_components(family, parts, e1.to_lrs, zones),
        extent,
        warnings,
        family.source_hash,
    )


def _refined(offset, g0: float, g1: float, main: _Track) -> float:
    """The root of `offset` near the coarse bracket [g0, g1], widened by a step either side, since the coarse
    search and the refinement may disagree on the sign of a grid point that lies on the crossing."""
    h = main.alignment.horizontal
    step = g1 - g0
    grid = [max(float(h.stations[0]), g0 - step), g0, g1, min(h.station_end, g1 + step)]
    values = [offset(s) for s in grid]
    for s, v in zip(grid, values, strict=True):
        if v == 0.0:
            return s
    for k in (1, 0, 2):
        if (values[k] > 0.0) != (values[k + 1] > 0.0):
            return root(offset, grid[k], grid[k + 1])
    raise JunctionInfeasible("junction.no_intersection", (main.id, g0, g1))


def _clip(track: _Track, lo: float, hi: float) -> tuple[float, float]:
    h = track.alignment.horizontal
    return max(lo, float(h.stations[0])), min(hi, h.station_end)


def _slip_path(
    radius: float, centre: np.ndarray, ray_from: np.ndarray, ray_to: np.ndarray, tangent: float
) -> Path:
    """The arc of `radius` tangent to both rays from `centre`, from the ray it leaves to the ray it joins."""
    start = centre + tangent * ray_from
    travel = -ray_from
    turn = math.atan2(_cross(travel, ray_to), float(np.dot(travel, ray_to)))
    heading = math.atan2(float(travel[1]), float(travel[0]))
    return Path(
        float(start[0]), float(start[1]), heading, [(radius * abs(turn), math.copysign(1.0 / radius, turn))]
    )


# --- warnings --------------------------------------------------------------------------------------------


def _warnings(
    main: _Track,
    paths: list[Path],
    keys: tuple[str, ...],
    element: _Element,
    extent: tuple[tuple[str, float, float], ...],
    by_id: dict[str, _Track],
) -> tuple[tuple[str, tuple], ...]:
    out: list[tuple[str, tuple]] = []
    alignment = main.alignment
    for key, path in zip(keys, paths, strict=True):
        arcs = [i for i, k in enumerate(path.curvatures) if k != 0.0]
        if not arcs:
            continue
        mids = np.array([path.u0[i] + path.lengths[i] / 2.0 for i in arcs])
        xy, heading = path.point(mids)
        s, _ = element.to_lrs(xy)
        s = np.clip(s, alignment.station_start, alignment.station_end)
        cant = alignment.cant.cant(s)
        if not np.any(cant > 0.0):
            continue
        side = curvature_side(alignment, s)
        main_heading = alignment.horizontal.heading(s)
        along = np.sign(np.cos(heading - main_heading))
        kappa = path.curvatures[arcs] * along
        against = (cant > 0.0) & (side * kappa < 0.0)
        if np.any(against):
            out.append(("junction.reverse_cant", (key, float(cant[against].max()))))
    for track_id, lo, hi in extent:
        vertical = by_id[track_id].alignment.vertical
        halves = vertical.curve_half_lengths()
        for station, half in zip(vertical.pvi_stations.tolist(), halves.tolist(), strict=True):
            if half > 0.0 and station - half < hi and station + half > lo:
                out.append(("junction.vertical_curve_in_extent", (track_id, float(station))))
    return tuple(out)


# --- entry -----------------------------------------------------------------------------------------------


def solve(
    family: JunctionFamily,
    placement: JunctionPlacement,
    tracks,
    *,
    turnout_family: JunctionFamily | None = None,
    streets: Streets | None = None,
) -> JunctionSolution:
    """Solve a junction of `family` at `placement` on `tracks` (track id to its evaluated `Alignment`, or to
    an (alignment, design) pair, or to an evaluation with `.alignment` and `.design`). `streets` gives, by
    track id, the carriageway widths of a second track that is a street (T-265). Raises `JunctionInfeasible`
    when it cannot be placed."""
    if placement.kind != family.kind:
        raise JunctionInfeasible("junction.kind_mismatch", (placement.kind, family.kind))
    if placement.direction not in (1, -1):
        raise JunctionInfeasible("junction.bad_direction", (placement.direction,))
    _sign(placement.hand)
    if not math.isfinite(placement.station):
        raise JunctionInfeasible("junction.bad_station", (placement.station,))
    if family.kind in TURNOUT_KINDS:
        return _solve_turnout(family, placement, tracks)
    if family.kind in CROSSOVER_KINDS:
        return _solve_crossover(family, placement, tracks, turnout_family)
    if family.kind in CROSSING_KINDS:
        return _solve_crossing(family, placement, tracks, streets)
    raise JunctionInfeasible("junction.kind_mismatch", (placement.kind, family.kind))


__all__ = [
    "AFTER",
    "StreetWidths",
    "Streets",
    "street_width_at",
    "JoinedTrack",
    "BEFORE",
    "CONNECTING",
    "CONNECTING_2",
    "DIVERGING",
    "DOUBLE_SLIP",
    "LEFT",
    "RIGHT",
    "SLIP_ROUTE",
    "GeneratedLeg",
    "JunctionInfeasible",
    "JunctionNode",
    "JunctionPlacement",
    "JunctionSolution",
    "leg_keys",
    "remap",
    "solve",
]

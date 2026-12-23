"""Whole level crossings by rule (T-280): the deck over every track, the ramps, the posts, lights and
barriers of each approach, the road's signs and markings, the cabinet and the whistle boards.

A crossing rule or its generator that names a `protection` runs here; one that names none runs as T-197's
(`crossings.run`): a deck and two bare arms.

**The tracks.** Every track of the spec is solved against the road (`crossings.intersection`) and they are
one crossing: `first` and `last` are the outer tracks in the road's stations. θ is a track's heading less
the road's, so a point `y` left of the track lies at `x = -y·cot θ` along it on the road's axis: the deck
items take that as `skew`, and the change of the deck's length across the track, where the road's two widths
differ, as `taper`.

**Clearances** are measured square to the outer track's centreline. The posts and pivots stand the rule
pack's `crossing.barrier_distance_m` and `BODY_M` away, so no part of what stands on them is nearer than the
limit. On straight lines a point at the lateral `y` of the road stands at the road station
`s ± d/|sin θ| + y·cot θ`; `clear_station` solves the same on curves. An approach takes the furthest station
its laterals ask for, so no point of a barrier, a post or a light on it comes nearer.

**An approach** is `before` (the traffic runs with the road's stations) or `after` (against them). Traffic
keeps right, so its posts stand on the road's right before the crossing and on its left after it, an item's
+x along the travel and its face, -x, towards the road user. Where the road is wider than `mirror_over`, the
cross and the light stand on the other side too. A half barrier reaches from its post to the middle of the
road; full barriers close the other half from the other side on the same line.

**Moving parts.** An `arm` stands at its pivot, `arm_height` over the road, and turns about its own x axis:
`closed` 1 is level, 0 is `OPEN_ANGLE` up. The client turns the same mesh in playback.

Slot keys are `<role>@<first design>+<road>`, then `:<design>` for what stands on each track and
`:before` or `:after`, with `:left` for the mirrored set. A place off its design is `rule.station_range`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

import numpy as np

from coypu_design.systems import crossings, layout
from coypu_design.systems.engine import Context, NotPlaced, ObjectSpec, RuleRun, check_tracks, slot
from coypu_design.systems.layout import RuleError
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames, project_xy
from coypu_model.anchor import LrsAnchor

DEFAULTS: Final[Mapping[str, float]] = {
    "post_clearance": 1.0,
    "mirror_over": 7.0,
    "light_setback": 1.0,
    "arm_height": 1.0,
    "stop_line_gap": 1.0,
    "ramp_length": 1.5,
    "sign_clearance": 1.0,
    "warning_distance": 150.0,
    "board_far_distance": 150.0,
    "board_middle_distance": 100.0,
    "board_near_distance": 50.0,
    "no_overtaking_length": 30.0,
    "cabinet_offset": 6.0,
    "cabinet_along": 3.0,
    "whistle_distance": 200.0,
    "whistle_offset": 3.0,
    "warning_time": 30.0,
    "arm_delay": 8.0,
    "arm_time": 10.0,
    "open_delay": 3.0,
    "clear_time": 12.0,
    "eye_distance": 5.0,
    "eye_height": 1.0,
    "target_height": 1.5,
    "closed": 0.0,
}
"""What an optional parameter is when neither the rule nor its generator gives it: round example values."""
BODY_M: Final = 0.6
"""The furthest that a cross, a light, a machine or a raised arm reaches from its post towards the track."""
OPEN_ANGLE: Final = math.radians(85.0)
"""An open arm's angle over the road."""
ARM_GAP_M: Final = 0.1
"""An arm ends this far before the middle of the road."""
PANEL_HALF_M: Final = 1.6
"""A deck reaches this far from its track's centre, and its edge beam `BEAM_M` further."""
BEAM_M: Final = 0.2
MIN_INFILL_M: Final = 0.05
ROAD_LIFT_M: Final = 0.045
"""The ramps end this high over the road's profile: the client's carriageway lies 0.05 m over it."""
SEGMENT_M: Final = 10.0
"""The no-overtaking line is laid in pieces of at most this length, so it follows the road."""
WHOLE_DESIGN: Final = 1e-6
SOLVE_STEPS: Final = 60
SOLVE_M: Final = 1e-10
SIDES: Final = (("before", -1.0, 0.0), ("after", 1.0, math.pi))
"""The approaches: the name, the sign of the road stations on it, and the turn of what faces its traffic."""


@dataclass(frozen=True)
class Crossed:
    """A track at the crossing: its station and the road's there, and the angle θ from the road to it."""

    design: str
    rail: Alignment
    s_rail: float
    s_road: float
    sine: float
    cosine: float

    @property
    def cot(self) -> float:
        return self.cosine / self.sine


def crossed(rail: Alignment, road: Alignment, design: str, s_rail: float) -> Crossed:
    """The track `design` at its station `s_rail`, where it meets the road."""
    s_road = crossings.offset(rail, road, s_rail)[0]
    angle = float(rail.horizontal.heading(np.array([s_rail]))[0]) - float(
        road.horizontal.heading(np.array([s_road]))[0]
    )
    return Crossed(design, rail, s_rail, s_road, math.sin(angle), math.cos(angle))


def tracks_of(context: Context) -> tuple[Crossed, ...]:
    """The spec's tracks at the crossing, in the order of the road's stations. A track the road does not
    cross in its range, or runs along, refuses the rule with `rule.no_intersection`."""
    check_tracks(context, single_per_design=True)
    spec = context.inputs.spec
    if spec.road is None:
        raise RuleError(layout.INPUTS, "a crossing needs the road design")
    road_mode = context.inputs.modes.get(spec.road)
    if road_mode not in layout.ROAD_MODES:
        raise RuleError(
            layout.MODE, f"the road design '{spec.road}' is {road_mode}, not a road", design=spec.road
        )
    road = context.alignment(spec.road)
    found: list[Crossed] = []
    for track in spec.tracks:
        rail = context.alignment(track.design)
        reason = f"the road '{spec.road}' does not cross the rail '{track.design}' within its range"
        try:
            at = crossed(
                rail, road, track.design, crossings.intersection(rail, road, track.s_from, track.s_to)
            )
        except RuleError:
            at = None
        if at is None or abs(at.sine) < crossings.MIN_SINE:
            raise RuleError(layout.NO_INTERSECTION, reason, rail=track.design, road=spec.road)
        found.append(at)
    return tuple(sorted(found, key=lambda item: (item.s_road, item.design)))


def road_point(road: Alignment, s: float, y: float) -> np.ndarray:
    """The plan point `y` left of the road's axis at `s`, square to it."""
    at = np.array([s])
    heading = float(road.horizontal.heading(at)[0])
    return road.horizontal.point(at)[0, :2] + y * np.array([-math.sin(heading), math.cos(heading)])


def clear_station(
    road: Alignment, track: Crossed, sign: float, laterals: Sequence[float], distance: float
) -> float:
    """The road station on the side `sign` of the track nearest to it at which no point at `laterals` is
    closer than `distance` to the track's centreline, measured square to the track."""
    stations = [_clear(road, track, sign, y, distance) for y in laterals]
    return max(stations) if sign > 0.0 else min(stations)


def _clear(road: Alignment, track: Crossed, sign: float, y: float, distance: float) -> float:
    s = track.s_road + sign * distance / abs(track.sine) + y * track.cot
    outward = -sign * math.copysign(1.0, track.sine)
    for _ in range(SOLVE_STEPS):
        if not road.station_start <= s <= road.station_end:
            return s  # off the road: the place is reported there
        _s, offset = project_xy(track.rail, road_point(road, s, y))
        step = sign * (distance - outward * float(offset[0])) / abs(track.sine)
        s += step
        if abs(step) <= SOLVE_M:
            break
    return s


@dataclass
class _Run:
    """The slots as they are placed: a place off its design, or whose role the rule leaves out, is skipped,
    the first with its reason."""

    context: Context
    owner: str
    slots: dict[str, ObjectSpec] = field(default_factory=dict)
    not_placed: list[NotPlaced] = field(default_factory=list)

    def value(self, name: str) -> float:
        return float(self.context.parameters.get(name, DEFAULTS[name]))

    def places(self, role: str) -> bool:
        return role in self.context.rule.places

    def add(
        self,
        role: str,
        parts: Sequence[object],
        design: str,
        station: float,
        y: float,
        turn: float,
        values: Mapping[str, float] | None = None,
        z: float = 0.0,
    ) -> None:
        if not self.places(role):
            return
        key = slot(role, self.owner, *parts)
        line = self.context.alignment(design)
        if not line.station_start <= station <= line.station_end:
            self.not_placed.append(
                NotPlaced(
                    key,
                    layout.STATION_RANGE,
                    f"the {role} of the crossing falls off '{design}' at station {station:.3f} m",
                    {"station": station, "design": design},
                )
            )
            return
        self.slots[key] = ObjectSpec(
            role,
            self.context.rule.places[role],
            LrsAnchor(design, station, y, z, turn),
            self.context.passed(role, values or {}),
        )


@dataclass(frozen=True)
class Deck:
    """The deck in the road's stations: its ends and the road's width at each, linear between them, and how
    far it reaches from each track's centre."""

    start: float
    end: float
    width_start: float
    width_end: float
    half: float

    def width(self, s: float) -> float:
        share = (s - self.start) / (self.end - self.start)
        return self.width_start + (self.width_end - self.width_start) * min(max(share, 0.0), 1.0)

    def length(self, track: Crossed) -> float:
        """The deck's length along the track, at the track's centre."""
        return self.width(track.s_road) / abs(track.sine)

    def taper(self, track: Crossed) -> float:
        """The change of that length per metre to the left of the track."""
        rate = (self.width_end - self.width_start) / (self.end - self.start)
        return -rate / (track.sine * abs(track.sine))


def deck_of(tracks: Sequence[Crossed], before: float, after: float) -> Deck:
    first, last = tracks[0], tracks[-1]
    half = PANEL_HALF_M
    for one, other in zip(tracks, tracks[1:], strict=False):
        half = min(half, 0.5 * abs(_beside(one, other)) - BEAM_M)
    if half <= BEAM_M:
        raise RuleError(
            layout.INPUTS, "two tracks of the crossing are too close to lay a deck", design=last.design
        )
    reach = half + BEAM_M
    return Deck(
        first.s_road - reach / abs(first.sine), last.s_road + reach / abs(last.sine), before, after, half
    )


def _beside(track: Crossed, other: Crossed) -> float:
    """How far left of `track` the other track's crossing lies, square to `track`."""
    point = other.rail.horizontal.point(np.array([other.s_rail]))[:, :2]
    return float(project_xy(track.rail, point)[1][0])


def _height(line: Alignment, s: float) -> float:
    return float(frames(line, np.array([s])).origin[0, 2])


def protection_of(context: Context) -> tuple[str, str]:
    """The run's protection and deck type: the spec's, else the rule's; ("", "") for T-197's form."""
    spec, rule = context.inputs.spec, context.rule
    for name, value, known in (
        ("protection", spec.protection, layout.PROTECTIONS),
        ("deck_type", spec.deck_type, layout.DECK_TYPES),
    ):
        if value and value not in known:
            raise RuleError(layout.PARAMETER, f"'{value}' is not a {name}: one of {known}", parameter=name)
    protection = spec.protection or rule.protection
    if not protection:
        return "", ""
    return protection, spec.deck_type or rule.deck_type or layout.DECK_TYPES[0]


def run(context: Context) -> RuleRun:
    protection, deck_type = protection_of(context)
    if not protection:
        return crossings.run(context)
    for role in layout.needs(layout.CROSSING, protection, deck_type)[0]:
        if role not in context.rule.places:
            raise RuleError(layout.ROLE, f"the rule '{context.rule.name}' places no '{role}'", role=role)
    tracks = tracks_of(context)
    spec = context.inputs.spec
    assert spec.road is not None
    out = _Run(context, f"{spec.tracks[0].design}+{spec.road}")
    before = float(context.parameters["road_width"])
    after = float(context.parameters.get("road_width_after", before))
    for name, width in (("road_width", before), ("road_width_after", after)):
        if width <= 0.0:
            raise RuleError(layout.PARAMETER, f"{name} must be positive", parameter=name)
    deck = deck_of(tracks, before, after)
    _place_deck(out, tracks, deck, deck_type)
    for (name, sign, turn), width in zip(SIDES, (before, after), strict=True):
        track = tracks[0] if sign < 0.0 else tracks[-1]
        _ramp(out, spec.road, track, deck, name, sign, turn, width)
        _approach(out, spec.road, track, protection, name, sign, turn, width, len(tracks))
    _beside_the_tracks(out, tracks, deck)
    return RuleRun(out.slots, out.not_placed)


def _place_deck(out: _Run, tracks: Sequence[Crossed], deck: Deck, deck_type: str) -> None:
    for index, track in enumerate(tracks):
        values = {
            "length": deck.length(track),
            "skew": -track.cot,
            "taper": deck.taper(track),
            "half_width": deck.half,
            "beam": BEAM_M,
        }
        out.add(f"deck_{deck_type}", (track.design,), track.design, track.s_rail, 0.0, 0.0, values)
        if index + 1 == len(tracks):
            continue
        across = _beside(track, tracks[index + 1])
        side = math.copysign(1.0, across)
        y_from, y_to = side * (deck.half + BEAM_M), across - side * (deck.half + BEAM_M)
        if (y_to - y_from) * side >= MIN_INFILL_M:
            filled = {**values, "y_from": min(y_from, y_to), "y_to": max(y_from, y_to)}
            out.add("infill", (track.design,), track.design, track.s_rail, 0.0, 0.0, filled)


def _ramp(
    out: _Run, road_id: str, track: Crossed, deck: Deck, name: str, sign: float, turn: float, width: float
) -> None:
    """The paved ramp from the road up to the deck's edge beam: it starts square across the road, level with
    the carriageway, and ends along the beam. `skew` is its edge's shift per metre to the item's left."""
    road = out.context.alignment(road_id)
    edge = deck.start if sign < 0.0 else deck.end
    length = out.value("ramp_length") + 0.5 * width * abs(track.cot)
    station = edge + sign * length
    if not road.station_start <= station <= road.station_end:
        out.add("ramp", (name,), road_id, station, 0.0, turn)
        return
    rise = _height(track.rail, track.s_rail) - _height(road, station) - ROAD_LIFT_M
    gradient = -sign * float(road.vertical.gradient(np.array([station]))[0])
    values = {
        "length": length,
        "width": width,
        "skew": track.cot,
        "tilt": math.atan2(rise, length) - math.atan(gradient),
    }
    out.add("ramp", (name,), road_id, station, 0.0, turn, values, z=ROAD_LIFT_M)


def _approach(
    out: _Run,
    road_id: str,
    track: Crossed,
    protection: str,
    name: str,
    sign: float,
    turn: float,
    width: float,
    count: int,
) -> None:
    road = out.context.alignment(road_id)
    limits = out.context.limits
    clearance = max(limits[layout.BARRIER_DISTANCE], limits.get(layout.EQUIPMENT_DISTANCE, 0.0)) + BODY_M
    post = 0.5 * width + out.value("post_clearance")
    right = sign * post
    mirrored = width > out.value("mirror_over")
    roles = layout.PROTECTION_ROLES[protection]
    if protection == layout.GATES_PEDESTRIAN:
        half = 0.5 * width
        station = clear_station(road, track, sign, (half, -half), clearance)
        out.add("gate", (name,), road_id, station, sign * half, turn, {"width": width})
        stop = station
    elif "barrier_arm" in roles:
        full = protection == layout.LIGHTS_FULL_BARRIERS
        reach = (right, -right) if full or mirrored else (right, 0.0)
        station = clear_station(road, track, sign, reach, clearance)
        height = out.value("arm_height")
        arm = {
            "length": post - ARM_GAP_M,
            "closed": min(max(out.value("closed"), 0.0), 1.0),
            "open_angle": OPEN_ANGLE,
        }
        ends = (((), right, turn), (("left",), -right, turn + math.pi))
        for tail, y, heading in ends if full else ends[:1]:
            heading = math.remainder(heading, 2.0 * math.pi)
            out.add("barrier_machine", (name, *tail), road_id, station, y, heading, {"height": height})
            out.add("barrier_arm", (name, *tail), road_id, station, y, heading, arm, z=height)
        stop = station + sign * out.value("light_setback")
    else:
        stop = clear_station(road, track, sign, (right, -right) if mirrored else (right,), clearance)
    cross = "cross_multi" if count > 1 and out.places("cross_multi") else "cross"
    for tail, y in ((), right), (("left",), -right):
        if tail and not mirrored:
            continue
        if "cross" in roles or protection == layout.GATES_PEDESTRIAN:
            out.add(cross, (name, *tail), road_id, stop, y, turn)
        if "light" in roles:
            out.add("light", (name, *tail), road_id, stop, y, turn)
    _markings(out, road_id, stop + sign * out.value("stop_line_gap"), name, sign, turn, width)
    _signs(out, road_id, track, protection, name, sign, turn, width)


def _markings(
    out: _Run, road_id: str, line: float, name: str, sign: float, turn: float, width: float
) -> None:
    out.add("stop_line", (name,), road_id, line, sign * 0.25 * width, turn, {"length": 0.5 * width})
    total = out.value("no_overtaking_length")
    if total <= 0.0:
        return
    pieces = max(1, math.ceil(total / SEGMENT_M - WHOLE_DESIGN))
    piece = total / pieces
    for index in range(pieces):
        station = line + sign * (index + 0.5) * piece
        out.add("no_overtaking", (name, index), road_id, station, 0.0, turn, {"length": piece})


def _signs(
    out: _Run,
    road_id: str,
    track: Crossed,
    protection: str,
    name: str,
    sign: float,
    turn: float,
    width: float,
) -> None:
    """The warning sign and the distance boards, each at its distance along the road from the outer track."""
    barriers = "barrier_arm" in layout.PROTECTION_ROLES[protection]
    warning = "warning_sign_gated" if barriers and out.places("warning_sign_gated") else "warning_sign"
    y = sign * (0.5 * width + out.value("sign_clearance"))
    for role, distance in (
        (warning, "warning_distance"),
        ("board_far", "board_far_distance"),
        ("board_middle", "board_middle_distance"),
        ("board_near", "board_near_distance"),
    ):
        out.add(role, (name,), road_id, track.s_road + sign * out.value(distance), y, turn)


def _beside_the_tracks(out: _Run, tracks: Sequence[Crossed], deck: Deck) -> None:
    """The cabinet on the spec's side, looking along the first design's stations, beside the outermost track
    there; and each track's whistle boards, on the right of the running direction, or on the left when
    another track lies too near on the right."""
    spec = out.context.inputs.spec
    named = next(track for track in tracks if track.design == spec.tracks[0].design)
    side = float(spec.side)
    outer = max(tracks, key=lambda track: side * (0.0 if track is named else _beside(named, track)))
    along = named.cosine * outer.cosine + named.sine * outer.sine  # the cosine between the two headings
    y = math.copysign(out.value("cabinet_offset"), side * along)
    past = 0.5 * (deck.length(outer) + deck.taper(outer) * y) + out.value("cabinet_along")
    turn = 0.0 if y > 0.0 else math.pi
    out.add("cabinet", (), outer.design, outer.s_rail - outer.cot * y + past, y, turn)
    distance, offset = out.value("whistle_distance"), out.value("whistle_offset")
    for track in tracks:
        half = 0.5 * deck.length(track)
        up, down = track.s_rail - half - distance, track.s_rail + half + distance
        aside = [_beside(track, other) for other in tracks if other is not track]
        taken = {side: any(0.0 < side * y < 2.0 * offset for y in aside) for side in (-1.0, 1.0)}
        for name, s, side, turn in (("up", up, -1.0, 0.0), ("down", down, 1.0, math.pi)):
            if taken[side] and not taken[-side]:
                side = -side
            out.add("whistle", (track.design, name), track.design, s, side * offset, turn)

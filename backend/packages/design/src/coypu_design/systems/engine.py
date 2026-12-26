"""The rule engine (ADR 0022 §5): `run_rule(rule, inputs) -> RuleRun`, pure.

A run reads the designs it is given (their frames through `lrs`), the active rule pack's limits for the rule's
mode and speed band, the rule's parameters and the user's inputs: the tracks with their station ranges, the
side, and for a crossing the road design. It returns one `ObjectSpec` per slot key, and the places it could
not fill with a keyed reason.

Slot keys are stable and semantic, `<role>@<design>:<k>` and the like, never positional across kinds: an edit
that adds one mast renumbers only the masts after it, and a wire's key never collides with a mast's.

A limit the pack lacks refuses the rule with `rule.limit_missing {name}`: the run never takes a default.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any, Final

from coypu_design.checks.objects import Projector
from coypu_design.rules.pack import Widening
from coypu_design.systems import layout
from coypu_design.systems.layout import Layout, RuleError
from coypu_design.systems.speeds import SpeedSection
from coypu_kernel.geometry.alignment import Alignment
from coypu_model.anchor import Placement

LEFT: Final = 1
RIGHT: Final = -1


@dataclass(frozen=True)
class TrackRange:
    """A track the rule runs along: a design and a station range on it (absolute metres)."""

    design: str
    s_from: float
    s_to: float


@dataclass(frozen=True)
class OffsetRange:
    """A support offset over a station range of a design (T-261): a catenary mast, or a portal's masts, stand
    `offset` from the track centre there instead of the rule's `mast_offset`."""

    design: str
    s_from: float
    s_to: float
    offset: float


@dataclass(frozen=True)
class RuleSpec:
    """A rule generator's spec: the layout rule it runs (its SHA-256) and the user's inputs. T-261 adds the
    support offsets per station range, and the option that moves a support off the objects it stands in."""

    rule: str
    tracks: tuple[TrackRange, ...] = ()
    side: int = LEFT
    road: str | None = None
    offsets: tuple[OffsetRange, ...] = ()
    avoid: bool = False
    roles: tuple[str, ...] = ()
    """The roles the run places (T-264), such as only a posts rule's `kilometre`; empty: every role."""
    places: tuple[tuple[str, str], ...] = ()
    """What a role places instead of the rule's own definition (T-264), by role, sorted: an item's or an
    assembly's name or SHA-256. A role its kind may place but the rule leaves out is added."""
    clearance: float | None = None
    """How far a support keeps from an object with `avoid` (T-264); None: `wires.AVOID_MARGIN_M`."""
    protection: str = ""
    deck_type: str = ""
    """A whole level crossing's protection and deck type instead of the rule's own (T-280); empty: its own."""
    station_name: str = ""
    """The name a signs rule writes on the boards of its platforms (T-287); empty: each platform's own."""

    def designs(self) -> tuple[str, ...]:
        """Every design the rule reads, in the order it names them."""
        found = [track.design for track in self.tracks]
        if self.road is not None:
            found.append(self.road)
        return tuple(dict.fromkeys(found))


@dataclass(frozen=True)
class ObjectSpec:
    """One object a rule places: its role, the definition the role names in the rule, its placement and its
    parameters (SI, sorted by name)."""

    role: str
    ref: str
    placement: Placement
    parameters: tuple[tuple[str, float | str], ...] = ()
    text: str = ""
    """The text the object shows, such as a post's station (T-261); empty for most."""


@dataclass(frozen=True)
class Obstacle:
    """An object a support must not stand in (T-261): a station range of a design and the band across it, `y`
    left positive, that it occupies."""

    design: str
    s_from: float
    s_to: float
    y_from: float
    y_to: float
    name: str = ""


@dataclass(frozen=True)
class PlatformRange:
    """A platform a rule placed (T-286): its design, side and stations, its edge's distance from the track
    centre and its height above the rail top, both in the track plane, and its width."""

    design: str
    side: int
    s_from: float
    s_to: float
    edge: float
    height: float
    width: float


@dataclass(frozen=True)
class RoleShape:
    """What a role places, as a rule that keeps distances needs it (T-286): the definition's `follows`, its
    reach along its x and y axes, and `stand` (x from, x to, y from, y to), the reach of its lower part, which
    is what two items beside each other share the floor with. T-304: `beside` (x, y and z from and to) is its
    reach above the top of rail, a support's up to the height of the free space; None when it has none."""

    follows: str
    x_from: float
    x_to: float
    y_from: float
    y_to: float
    stand: tuple[float, float, float, float]
    beside: tuple[float, float, float, float, float, float] | None = None


@dataclass(frozen=True)
class PlatformSpan:
    """A platform a signs rule names (T-287): its station range on a design, its edge and its back across the
    track (`y`, left positive), its top above the rail, and its name (empty when nobody gave it one)."""

    design: str
    s_from: float
    s_to: float
    y_edge: float
    y_back: float
    z: float
    name: str = ""


@dataclass(frozen=True)
class Beside:
    """What the active pack asks of an object beside a track (T-304), in metres, each None or empty when it
    asks nothing: the free space's half widths, its height and the height one may step over; the gauge outline
    `(y, z)` with its margin and its widening; and the safe strip along a platform's edge. `stations` holds
    the station ranges of each track, `tracks` the tracks of the mode an object must clear, and `platforms`
    the platforms a support stands behind and any other object stands behind or beyond (T-317)."""

    half_width: float | None = None
    station_half_width: float | None = None
    height: float | None = None
    low_height: float = 0.0
    outline: tuple[tuple[float, float], ...] | None = None
    margin: float = 0.0
    widening: Widening | None = None
    strip: float | None = None
    stations: Mapping[str, tuple[tuple[float, float], ...]] = field(default_factory=dict)
    tracks: Mapping[str, Alignment] = field(default_factory=dict)
    platforms: tuple[PlatformSpan, ...] = ()


@dataclass(frozen=True)
class NotPlaced:
    """A place the rule could not fill: its slot key and a keyed reason (ADR 0019)."""

    slot: str
    key: str
    message: str
    args: Mapping[str, str | int | float] = field(default_factory=dict)


@dataclass(frozen=True)
class RuleRun:
    """The slots a run fills, the places it could not fill, and the supports it moved off an object (T-261),
    each a keyed report like a place not filled."""

    slots: dict[str, ObjectSpec]
    not_placed: list[NotPlaced] = field(default_factory=list)
    moved: list[NotPlaced] = field(default_factory=list)


@dataclass(frozen=True)
class RuleInputs:
    """What a run reads. `alignments` and `modes` hold each design the spec names; `limits` the active pack's
    value of each limit the rule reads, for its mode and speed band (None or absent: the pack lacks it);
    `parameters` the generator's overrides of the rule's parameters (SI); `network` the derived network of
    T-187, which the signals read. T-261: `role_parameters` names the parameters each role's definition takes,
    so a run passes a definition only those it declares; `obstacles` are the objects a support avoids when the
    spec asks it to. T-286: `platforms` and the `shapes` of the roles, which the furniture of a platform
    reads. T-287, for a signs rule: `role_texts` names each role's text parameters with their longest length,
    `speeds` holds each design's speed profile and `spans` the platforms on them. T-292: `standing` is what
    stands on `platforms` already, which their furniture keeps clear of. T-304: `beside` is what an object
    beside a track keeps clear of, None when the pack gives no such limit, and `reaches` the default `reach`
    of each role's definition that has one, a cantilever's length."""

    spec: RuleSpec
    alignments: Mapping[str, Alignment]
    modes: Mapping[str, str]
    limits: Mapping[str, float | None]
    parameters: Mapping[str, float] = field(default_factory=dict)
    network: Any = None
    role_parameters: Mapping[str, frozenset[str]] = field(default_factory=dict)
    obstacles: tuple[Obstacle, ...] = ()
    platforms: tuple[PlatformRange, ...] = ()
    shapes: Mapping[str, RoleShape] = field(default_factory=dict)
    role_texts: Mapping[str, Mapping[str, int]] = field(default_factory=dict)
    speeds: Mapping[str, tuple[SpeedSection, ...]] = field(default_factory=dict)
    spans: tuple[PlatformSpan, ...] = ()
    standing: tuple[Obstacle, ...] = ()
    beside: Beside | None = None
    reaches: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class Context:
    """A run's resolved values: the rule, its inputs, the limits it reads and its parameters, in SI."""

    rule: Layout
    inputs: RuleInputs
    limits: Mapping[str, float]
    parameters: Mapping[str, float]
    axes: dict[str, Projector] = field(default_factory=dict)
    """The projectors of the tracks the run has asked for."""

    def alignment(self, design: str) -> Alignment:
        found = self.inputs.alignments.get(design)
        if found is None:
            raise RuleError(layout.TRACK_MISSING, f"the design '{design}' is missing", design=design)
        return found

    def projector(self, design: str) -> Projector:
        found = self.axes.get(design)
        if found is None:
            beside = self.inputs.beside
            near = beside.tracks.get(design) if beside is not None else None
            found = self.axes[design] = Projector(self.alignment(design) if near is None else near)
        return found

    def passed(self, role: str, values: Mapping[str, float]) -> tuple[tuple[str, float], ...]:
        """The values of `values` that the role's definition takes, by name, sorted (T-261)."""
        takes = self.inputs.role_parameters.get(role, frozenset())
        return tuple(sorted((name, float(value)) for name, value in values.items() if name in takes))


def slot(role: str, owner: str, *parts: object) -> str:
    """A slot key: `<role>@<owner>`, then `:<part>` for each part."""
    return f"{role}@{owner}" + "".join(f":{part}" for part in parts)


def limits_of(
    rule: Layout, given: Mapping[str, float | None], parameters: Mapping[str, float] | None = None
) -> dict[str, float]:
    """The limits the rule reads, each one the pack must define: `rule.limit_missing {name}` otherwise. A
    limit that a parameter with a value takes the place of (`KindSpec.covers`, T-261) is not read. A whole
    level crossing (T-280) stands clear by a default when the pack defines no `BARRIER_DISTANCE`, and also
    reads `EQUIPMENT_DISTANCE` when the pack defines it."""
    found: dict[str, float] = {}
    covers = layout.KIND_SPECS[rule.kind].covers if rule.kind in layout.KIND_SPECS else {}
    for name in rule.limits:
        if parameters is not None and covers.get(name) in parameters:
            continue
        value = given.get(name)
        if value is None and rule.protection and name == layout.BARRIER_DISTANCE:
            value = layout.DEFAULT_BARRIER_DISTANCE_M
        if value is None or not math.isfinite(value):
            raise RuleError(
                layout.LIMIT_MISSING,
                f"the active rule pack of '{rule.mode}' does not define '{name}', which the rule "
                f"'{rule.name}' reads",
                name=name,
                mode=rule.mode,
            )
        found[name] = float(value)
    equipment = given.get(layout.EQUIPMENT_DISTANCE)
    if equipment is not None and math.isfinite(equipment):
        found[layout.EQUIPMENT_DISTANCE] = float(equipment)
    return found


def check_tracks(context: Context, *, single_per_design: bool = False) -> None:
    """Each track range lies on its design, from its start to its end, on a design of the rule's mode."""
    spec = context.inputs.spec
    if spec.side not in (LEFT, RIGHT):
        raise RuleError(layout.INPUTS, f"side is 1 (left) or -1 (right), got {spec.side}", side=spec.side)
    if not spec.tracks:
        raise RuleError(layout.INPUTS, "the rule needs at least one track range")
    seen: set[str] = set()
    for track in spec.tracks:
        alignment = context.alignment(track.design)
        mode = context.inputs.modes.get(track.design)
        if mode != context.rule.mode:
            raise RuleError(
                layout.MODE,
                f"the design '{track.design}' is {mode}, and the rule '{context.rule.name}' serves "
                f"{context.rule.mode}",
                design=track.design,
                mode=str(mode),
            )
        start, end = alignment.station_start, alignment.station_end
        values = (track.s_from, track.s_to)
        if not all(math.isfinite(value) for value in values) or not (
            start <= track.s_from < track.s_to <= end
        ):
            raise RuleError(
                layout.STATION_RANGE,
                f"the range on '{track.design}' must run from {start:.3f} to {end:.3f} m, s_from before s_to",
                design=track.design,
                start=start,
                end=end,
            )
        if single_per_design and track.design in seen:
            raise RuleError(
                layout.INPUTS, f"one range per design: '{track.design}' is named twice", design=track.design
            )
        seen.add(track.design)


Runner = Callable[[Context], RuleRun]


def _runners() -> dict[str, Runner]:
    from coypu_design.systems import (
        catenary,
        furniture,
        level_crossing,
        platform,
        posts,
        signals,
        signs,
        trolleybus,
    )

    return {
        layout.CATENARY: catenary.run,
        layout.PLATFORM: platform.run,
        layout.TROLLEYBUS: trolleybus.run,
        layout.SIGNALS: signals.run,
        layout.CROSSING: level_crossing.run,
        layout.POSTS: posts.run,
        layout.PLATFORM_FURNITURE: furniture.run,
        layout.SIGNS: signs.run,
    }


def run_rule(rule: Layout, inputs: RuleInputs) -> RuleRun:
    """Run a layout rule on its inputs. Pure: the same rule and inputs give the same slots. Every refusal is a
    `RuleError` with its key."""
    from coypu_design.systems.free_space import beside_tracks

    runners = _runners()
    if rule.kind not in runners:
        raise RuleError(layout.UNKNOWN_KIND, f"'{rule.kind}' is not a rule kind", kind=rule.kind)
    if not rule.available:
        raise RuleError(
            layout.NOT_AVAILABLE, f"the rule kind '{rule.kind}' is not available yet", kind=rule.kind
        )
    rule = with_places(rule, inputs.spec.places)
    values = rule.values(inputs.parameters)
    context = Context(rule, inputs, limits_of(rule, inputs.limits, values), values)
    run = beside_tracks(context, runners[rule.kind](context))
    return only_roles(run, rule, inputs.spec.roles)


def with_places(rule: Layout, places: tuple[tuple[str, str], ...]) -> Layout:
    """The rule with a spec's places over its own (T-264). A role its kind does not place is refused with
    `rule.role`."""
    if not places:
        return rule
    spec = layout.KIND_SPECS[rule.kind]
    for role, ref in places:
        if role not in spec.roles and role not in spec.optional_roles:
            raise RuleError(
                layout.ROLE,
                f"a {rule.kind} rule places {list(spec.roles + spec.optional_roles)}, not '{role}'",
                role=role,
            )
        if not ref:
            raise RuleError(layout.ROLE, f"the place of '{role}' names no definition", role=role)
    return replace(rule, places={**rule.places, **dict(places)})


def only_roles(run: RuleRun, rule: Layout, roles: tuple[str, ...]) -> RuleRun:
    """The run's slots of `roles` only (T-264); every slot when `roles` is empty. A role the rule does not
    place is refused with `rule.role`."""
    if not roles:
        return run
    for role in roles:
        if role not in rule.places:
            raise RuleError(
                layout.ROLE, f"the rule '{rule.name}' places {sorted(rule.places)}, not '{role}'", role=role
            )
    kept = {key: item for key, item in run.slots.items() if item.role in roles}
    return RuleRun(kept, run.not_placed, run.moved)

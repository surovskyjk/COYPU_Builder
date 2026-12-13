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
from dataclasses import dataclass, field
from typing import Any, Final

from coypu_design.systems import layout
from coypu_design.systems.layout import Layout, RuleError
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
class RuleSpec:
    """A rule generator's spec: the layout rule it runs (its SHA-256) and the user's inputs."""

    rule: str
    tracks: tuple[TrackRange, ...] = ()
    side: int = LEFT
    road: str | None = None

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
    parameters: tuple[tuple[str, float], ...] = ()


@dataclass(frozen=True)
class NotPlaced:
    """A place the rule could not fill: its slot key and a keyed reason (ADR 0019)."""

    slot: str
    key: str
    message: str
    args: Mapping[str, str | int | float] = field(default_factory=dict)


@dataclass(frozen=True)
class RuleRun:
    slots: dict[str, ObjectSpec]
    not_placed: list[NotPlaced] = field(default_factory=list)


@dataclass(frozen=True)
class RuleInputs:
    """What a run reads. `alignments` and `modes` hold each design the spec names; `limits` the active pack's
    value of each limit the rule reads, for its mode and speed band (None or absent: the pack lacks it);
    `parameters` the generator's overrides of the rule's parameters (SI); `network` the derived network of
    T-187, which the signals read."""

    spec: RuleSpec
    alignments: Mapping[str, Alignment]
    modes: Mapping[str, str]
    limits: Mapping[str, float | None]
    parameters: Mapping[str, float] = field(default_factory=dict)
    network: Any = None


@dataclass(frozen=True)
class Context:
    """A run's resolved values: the rule, its inputs, the limits it reads and its parameters, in SI."""

    rule: Layout
    inputs: RuleInputs
    limits: Mapping[str, float]
    parameters: Mapping[str, float]

    def alignment(self, design: str) -> Alignment:
        found = self.inputs.alignments.get(design)
        if found is None:
            raise RuleError(layout.TRACK_MISSING, f"the design '{design}' is missing", design=design)
        return found


def slot(role: str, owner: str, *parts: object) -> str:
    """A slot key: `<role>@<owner>`, then `:<part>` for each part."""
    return f"{role}@{owner}" + "".join(f":{part}" for part in parts)


def limits_of(rule: Layout, given: Mapping[str, float | None]) -> dict[str, float]:
    """The limits the rule reads, each one the pack must define: `rule.limit_missing {name}` otherwise."""
    found: dict[str, float] = {}
    for name in rule.limits:
        value = given.get(name)
        if value is None or not math.isfinite(value):
            raise RuleError(
                layout.LIMIT_MISSING,
                f"the active rule pack of '{rule.mode}' does not define '{name}', which the rule "
                f"'{rule.name}' reads",
                name=name,
                mode=rule.mode,
            )
        found[name] = float(value)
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
    from coypu_design.systems import catenary, crossings, platform, signals, trolleybus

    return {
        layout.CATENARY: catenary.run,
        layout.PLATFORM: platform.run,
        layout.TROLLEYBUS: trolleybus.run,
        layout.SIGNALS: signals.run,
        layout.CROSSING: crossings.run,
    }


def run_rule(rule: Layout, inputs: RuleInputs) -> RuleRun:
    """Run a layout rule on its inputs. Pure: the same rule and inputs give the same slots. Every refusal is a
    `RuleError` with its key."""
    runners = _runners()
    if rule.kind not in runners:
        raise RuleError(layout.UNKNOWN_KIND, f"'{rule.kind}' is not a rule kind", kind=rule.kind)
    if not rule.available:
        raise RuleError(
            layout.NOT_AVAILABLE, f"the rule kind '{rule.kind}' is not available yet", kind=rule.kind
        )
    context = Context(rule, inputs, limits_of(rule, inputs.limits), rule.values(inputs.parameters))
    return runners[rule.kind](context)

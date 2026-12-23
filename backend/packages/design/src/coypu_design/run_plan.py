"""Service plans (T-295): the spec of a `run_plan`, several trains that run at once, and its checks.

A plan is a name, a headway and its services. A service is one run of the project shifted in time: its first
train departs `departure_s` after the plan's start, and with `trains` above 1 another one follows every
`repeat_s` seconds. No kinematics are computed here: a train stands where its run stands at the plan's time
less its departure.

A service keeps, beside its run's id, what identifies the run (`PlanRun`): the alignment, the trainset, the
direction, the tier and the stopping pattern. A computed run is derived data with an id of its inputs, so a
plan finds the run of the same identity again after a new compute, and after a reopen.
"""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass
from typing import Any, Final

from coypu_design.message_keys import MESSAGES
from coypu_kernel.messages import MessageError, keyed

KIND: Final = "run_plan"
MAX_NAME_CHARS: Final = 80
MAX_SERVICES: Final = 60
MAX_TRAINS: Final = 300
"""The trains of a whole plan, the repeats counted."""
MAX_DEPARTURE_S: Final = 86_400.0
MIN_REPEAT_S: Final = 1.0
DEFAULT_HEADWAY_S: Final = 120.0
MAX_HEADWAY_S: Final = 3_600.0
PALETTE: Final = ("#1f77b4", "#d1495b", "#2a9d5c", "#8e5bb5", "#c77d0a", "#148f9e", "#a0526b", "#5c6b7a")
"""The colours of the services that name none, in turn."""
_COLOUR = re.compile(r"#[0-9a-f]{6}")


@dataclass(frozen=True)
class PlanRun:
    """The run of a service: its id when the plan was stored, and what finds it again. `on_design` says
    whether its alignment is a design of the plan's variant rather than an imported alignment."""

    run_id: str
    alignment_id: str
    trainset_id: str
    direction: int  # +1 with the stations, -1 against them
    tier: str | None = None
    pattern: str | None = None
    on_design: bool = False

    def same_run(self, other: PlanRun) -> bool:
        """Whether `other` is this run computed again: a run with no tier is known by its id only."""
        return self.tier is not None and self.identity() == other.identity()

    def identity(self) -> tuple[Any, ...]:
        return (self.alignment_id, self.trainset_id, self.direction, self.tier, self.pattern)


@dataclass(frozen=True)
class PlanService:
    run: PlanRun
    departure_s: float = 0.0
    repeat_s: float | None = None
    trains: int = 1
    colour: str = PALETTE[0]
    name: str = ""

    def departures(self) -> tuple[float, ...]:
        step = self.repeat_s or 0.0
        return tuple(self.departure_s + index * step for index in range(self.trains))


@dataclass(frozen=True)
class RunPlan:
    name: str
    services: tuple[PlanService, ...]
    headway_s: float = DEFAULT_HEADWAY_S


def _refuse(key: str, **args: Any) -> MessageError:
    return keyed(MESSAGES, key, **args)


def _record(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _refuse("run_plan.not_record", name=name)
    return value


def _number(raw: dict[str, Any], name: str, default: float, low: float, high: float) -> float:
    value = raw.get(name, default)
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise _refuse("run_plan.not_number", name=name)
    if not low <= value <= high:
        raise _refuse("run_plan.out_of_range", name=name, value=float(value), low=low, high=high)
    return float(value)


def _line(raw: dict[str, Any], name: str) -> str:
    value = raw.get(name, "")
    text = value.strip() if isinstance(value, str) else None
    if text is None or len(text) > MAX_NAME_CHARS or not text.isprintable():
        raise _refuse("run_plan.bad_line", name=name, limit=MAX_NAME_CHARS)
    return text


def _run(value: Any) -> PlanRun:
    raw = _record(value, "run")
    ids = {name: raw.get(name) for name in ("run_id", "alignment_id", "trainset_id")}
    optional = {name: raw.get(name) for name in ("tier", "pattern")}
    if not all(isinstance(text, str) and text for text in ids.values()):
        raise _refuse("run_plan.not_record", name="run")
    if not all(text is None or isinstance(text, str) for text in optional.values()):
        raise _refuse("run_plan.not_record", name="run")
    if raw.get("direction") not in (1, -1) or not isinstance(raw.get("on_design", False), bool):
        raise _refuse("run_plan.not_record", name="run")
    return PlanRun(**ids, direction=raw["direction"], **optional, on_design=raw.get("on_design", False))


def _service(value: Any, index: int) -> PlanService:
    raw = _record(value, "service")
    trains = raw.get("trains", 1)
    if isinstance(trains, bool) or not isinstance(trains, int) or not 1 <= trains <= MAX_TRAINS:
        raise _refuse("run_plan.bad_trains", limit=MAX_TRAINS)
    repeat = raw.get("repeat_s")
    if repeat is not None:
        repeat = _number(raw, "repeat_s", 0.0, MIN_REPEAT_S, MAX_DEPARTURE_S)
    elif trains > 1:
        raise _refuse("run_plan.no_repeat")
    colour = raw.get("colour")
    colour = PALETTE[index % len(PALETTE)] if colour is None else str(colour).lower()
    if not _COLOUR.fullmatch(colour):
        raise _refuse("run_plan.bad_colour")
    return PlanService(
        run=_run(raw.get("run")),
        departure_s=_number(raw, "departure_s", 0.0, 0.0, MAX_DEPARTURE_S),
        repeat_s=repeat,
        trains=trains,
        colour=colour,
        name=_line(raw, "name"),
    )


def plan_of(value: Any) -> RunPlan:
    """The checked plan of a record; refused with a keyed `MessageError`."""
    raw = _record(value, "plan")
    name = _line(raw, "name")
    if not name:
        raise _refuse("run_plan.no_name")
    services = raw.get("services")
    if not isinstance(services, list | tuple) or not 1 <= len(services) <= MAX_SERVICES:
        raise _refuse("run_plan.bad_services", limit=MAX_SERVICES)
    checked = tuple(_service(service, index) for index, service in enumerate(services))
    if sum(service.trains for service in checked) > MAX_TRAINS:
        raise _refuse("run_plan.bad_trains", limit=MAX_TRAINS)
    headway = _number(raw, "headway_s", DEFAULT_HEADWAY_S, 0.0, MAX_HEADWAY_S)
    return RunPlan(name=name, services=checked, headway_s=headway)


def plan_data(plan: RunPlan) -> dict[str, Any]:
    """The plan as plain data, which `plan_of` reads back."""
    return asdict(plan)

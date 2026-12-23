"""The service plans' wire messages (T-295): `run_plan.set` and `run_plan.remove`, which change a plan,
`run_plan.list`, which reads the active variant's plans, and `run_plan.tracks`, the tracks a plan's services
share a time-distance diagram on. `RUN_PLAN_METHODS` joins the method table through
`messages.FEATURE_METHODS`. This module imports `spec.py` only.

A service is a run shifted in time: its train stands where `run.get`'s table puts it at the plan's time less
the departure, so a plan carries no table of its own.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import ErrorCode, MethodSpec, Stability

_WRITE_ERRORS = (
    ErrorCode.NO_SESSION,
    ErrorCode.NO_PROJECT,
    ErrorCode.BAD_PARAMS,
    ErrorCode.NOT_FOUND,
    ErrorCode.INTERNAL,
)
_READ_ERRORS = (ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT)


class PlanServiceDTO(msgspec.Struct, frozen=True):
    """A service: the run `run_id` (of `run.list`, computed or imported), whose first train departs
    `departure_s` after the plan's start, and `trains` of them in all, one every `repeat_s` seconds."""

    run_id: str
    departure_s: float = 0.0  # 0 to 86400
    repeat_s: float | None = None  # needed with more than one train
    trains: int = 1
    colour: str | None = None  # "#rrggbb"; null takes the next colour of the built-in palette
    name: str = ""


class RunPlanDTO(msgspec.Struct, frozen=True):
    name: str
    services: tuple[PlanServiceDTO, ...]  # 1 to 60, with at most 300 trains in all
    headway_s: float = 120.0  # followers closer than this are marked in the diagram, 0 to 3600


class RunPlanSetParams(msgspec.Struct, frozen=True):
    plan: RunPlanDTO
    id: str | None = None  # null makes a new plan


class RunPlanIdParams(msgspec.Struct, frozen=True):
    id: str


class RunPlanRevisionResult(msgspec.Struct, frozen=True):
    id: str
    revision: int  # the revision the command made


class PlanRunDTO(msgspec.Struct, frozen=True):
    """What identifies a service's run, and the run that has it now: `run_id` is null while the project holds
    none, for example a computed run after a reopen, until it is computed again."""

    run_id: str | None
    alignment_id: str
    trainset_id: str
    direction: int
    tier: str | None = None
    pattern: str | None = None
    duration_s: float | None = None
    stale: bool = False


class RunPlanEntryDTO(msgspec.Struct, frozen=True):
    id: str
    plan: RunPlanDTO
    runs: tuple[PlanRunDTO, ...]  # parallel to the plan's services


class RunPlanListResult(msgspec.Struct, frozen=True):
    revision: int
    plans: tuple[RunPlanEntryDTO, ...]  # by name, then id


class PlanTrackDTO(msgspec.Struct, frozen=True):
    """A track of a diagram. `stations` of the track lie beside `root_stations` of the diagram's own
    alignment; between two of them the client interpolates."""

    alignment_id: str
    name: str
    stations: tuple[float, ...]
    root_stations: tuple[float, ...]


class PlanDiagramDTO(msgspec.Struct, frozen=True):
    """One diagram: the alignment `root_id`, whose stations are its distance, and every parallel track derived
    from it, itself first. Where two of the tracks cover a station, trains can meet."""

    root_id: str
    name: str
    tracks: tuple[PlanTrackDTO, ...]


class RunPlanTracksResult(msgspec.Struct, frozen=True):
    revision: int
    diagrams: tuple[PlanDiagramDTO, ...]  # in the order of the plan's services


RUN_PLAN_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="run_plan.set",
        summary=(
            "Store a service plan, several trains that run at once, in the active variant: a new one, or in "
            "place of the plan `id`. Each service is a run of `run.list` with a departure in seconds, an "
            "optional repeat and a colour. Returns its id and the revision. One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=RunPlanSetParams,
        result=RunPlanRevisionResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="run_plan.remove",
        summary="Delete a service plan. One history entry; undo restores its row byte for byte.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=RunPlanIdParams,
        result=RunPlanRevisionResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="run_plan.list",
        summary=(
            "List the active variant's service plans, each service with the run it has now: the run it was "
            "stored with, or a computed run of the same alignment, trainset, direction, tier and pattern."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=RunPlanListResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="run_plan.tracks",
        summary=(
            "The tracks of a plan's time-distance diagrams: per alignment its services run on, that "
            "alignment (a derived track's reference) and every parallel track derived from it, each with its "
            "stations beside the alignment's own."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=RunPlanIdParams,
        result=RunPlanTracksResult,
        errors=(*_READ_ERRORS, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND),
    ),
)
"""The service plans (T-295): two commands and two reads."""

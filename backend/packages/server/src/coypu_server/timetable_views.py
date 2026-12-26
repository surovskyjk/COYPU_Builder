"""The timetables' reads (T-311) and the look-ups their commands share.

**The run of a direction** is found as a service plan finds a service's (`run_plan_views.served_run`): the run
it was stored with, else a computed run of the same alignment, trainset, direction, tier and pattern.

**A run's calls** are its stops with the arrival and the departure `run.get` gives, and the run's two ends
where no stop lies: a line whose end stops the run does not name is matched to them by station.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from typing import Any, Final

import msgspec

from coypu_design.run_plan import PlanRun
from coypu_design.timetable import checks, duties
from coypu_design.timetable.checks import STATION_TOLERANCE_M, RunStop
from coypu_design.timetable.model import (
    KIND,
    Block,
    LineDirection,
    Timetable,
    Trip,
    timetable_data,
)
from coypu_design.timetable.resolved import Resolved
from coypu_document import timetable_rows
from coypu_document.design_tables import DesignRow
from coypu_kernel.ids import new_id
from coypu_kernel.messages import MessageError, keyed
from coypu_kinematics.run import KinematicsRun
from coypu_kinematics.table import bake_run_table
from coypu_protocol import messages_timetable as wire
from coypu_protocol.messages import RunSummary
from coypu_protocol.messages_run_plan import PlanRunDTO
from coypu_protocol.spec import ErrorCode, MessageRef
from coypu_server import computed_runs, handlers
from coypu_server.message_keys import MESSAGES, refusal, refusal_of
from coypu_server.run_plan_views import plan_run_of, runs_of, served_run
from coypu_server.session import ProjectState, Session

HandlerResult = tuple[dict[str, Any], dict[str, Any]]
MAX_ISSUES: Final = 2_000
TABLE_STEP_S: Final = 10.0
"""The step of the table baked for a run's stop times, which do not depend on it."""


def refused(code: ErrorCode, key: str, /, **args: Any) -> Exception:
    return refusal(code, keyed(MESSAGES, key, **args))


def stored_row(project: ProjectState, timetable_id: str) -> DesignRow:
    """The row `timetable_id` of the active variant; refused with `timetable.unknown`."""
    row = project.design.get(timetable_id)
    if row is None or row.kind != KIND or row.variant_id != project.active_variant_id():
        raise refused(ErrorCode.NOT_FOUND, "timetable.unknown", id=timetable_id)
    return row


def timetable_row(project: ProjectState, timetable_id: str) -> tuple[DesignRow, Timetable]:
    row = stored_row(project, timetable_id)
    try:
        return row, timetable_rows.timetable_in(row.data)
    except ValueError as exc:
        raise refusal_of(ErrorCode.INTERNAL, exc) from exc


def _problem(wrong: ValueError) -> MessageRef:
    if isinstance(wrong, MessageError):
        return MessageRef(key=wrong.key, args=dict(wrong.message_args), message=wrong.message)
    refusal_ = keyed(MESSAGES, "timetable.unreadable", reason=str(wrong))
    return MessageRef(key=refusal_.key, args=dict(refusal_.message_args), message=refusal_.message)


def _summaries(project: ProjectState) -> Iterator[wire.TimetableSummaryDTO]:
    """The timetables of the active variant; one that cannot be read is named with the reason."""
    for row_id, row in project.design.items():
        if row.kind != KIND or row.variant_id != project.active_variant_id():
            continue
        try:
            timetable = timetable_rows.timetable_in(row.data)
        except ValueError as exc:
            name = timetable_rows.name_in(row.data) or row_id
            yield wire.TimetableSummaryDTO(
                id=row_id, name=name, day_types=(), lines=0, trips=0, blocks=0, problem=_problem(exc)
            )
            continue
        yield wire.TimetableSummaryDTO(
            id=row_id,
            name=timetable.name,
            day_types=tuple(wire.DayTypeDTO(code=day.code, name=day.name) for day in timetable.day_types),
            lines=len(timetable.lines),
            trips=len(timetable.trips),
            blocks=len(timetable.blocks),
        )


def mint() -> str:
    return str(new_id())


def day_type_checked(timetable: Timetable, code: str) -> str:
    if all(day.code != code for day in timetable.day_types):
        raise refused(ErrorCode.NOT_FOUND, "timetable.no_day_type", code=code[:20])
    return code


def lines_checked(timetable: Timetable, line_ids: tuple[str, ...]) -> frozenset[str] | None:
    """The lines asked for; None is every line."""
    held = {line.id for line in timetable.lines}
    unknown = next((line_id for line_id in line_ids if line_id not in held), None)
    if unknown is not None:
        raise refused(ErrorCode.NOT_FOUND, "timetable.unknown_line", id=unknown[:80])
    return frozenset(line_ids) or None


# --- the runs -----------------------------------------------------------------------------------------------


def run_with_id(project: ProjectState, run_id: str) -> KinematicsRun | None:
    entry = project.runs.get(run_id)
    if entry is not None:
        return entry.run
    found = computed_runs.computed_run(project, run_id)
    return None if found is None else found[0]


def stops_called(run: KinematicsRun) -> list[RunStop]:
    """The run's stops with their times on the run's clock; one whose stand the table cannot draw is left
    out."""
    table = bake_run_table(run, dt=TABLE_STEP_S)
    return [
        RunStop(stop.station_m, at.arrive_s, at.depart_s, stop.name, stop.stop_id)
        for stop, at in zip(table.stops, table.stop_times, strict=True)
        if at is not None
    ]


def _ends(run: KinematicsRun) -> tuple[RunStop, RunStop]:
    first, last = float(run.time_s[0]), float(run.time_s[-1])
    return (
        RunStop(float(run.station_m[0]), first, first),
        RunStop(float(run.station_m[-1]), last, last),
    )


def calls_of(run: KinematicsRun) -> list[RunStop]:
    calls = stops_called(run)
    first, last = _ends(run)
    if not any(abs(call.station - first.station) <= STATION_TOLERANCE_M for call in calls):
        calls.insert(0, first)
    if not any(abs(call.station - last.station) <= STATION_TOLERANCE_M for call in calls):
        calls.append(last)
    return calls


def runs_now(project: ProjectState, timetable: Timetable) -> dict[tuple[str, int], RunSummary]:
    """The run each direction has now, by the line's id and the direction."""
    if all(direction.run is None for line in timetable.lines for direction in line.directions):
        return {}
    runs = runs_of(project)
    found = {}
    for line in timetable.lines:
        for index, direction in enumerate(line.directions):
            now = None if direction.run is None else served_run(project, runs, direction.run)
            if now is not None:
                found[(line.id, index)] = now
    return found


def run_calls(
    project: ProjectState, runs: dict[tuple[str, int], RunSummary]
) -> dict[tuple[str, int], list[RunStop]]:
    calls: dict[str, list[RunStop]] = {}
    for summary in runs.values():
        run = run_with_id(project, summary.run_id)
        if run is not None and summary.run_id not in calls:
            calls[summary.run_id] = calls_of(run)
    return {key: calls[summary.run_id] for key, summary in runs.items() if summary.run_id in calls}


def _run_dto(run: PlanRun, now: RunSummary | None) -> PlanRunDTO:
    return PlanRunDTO(
        run_id=None if now is None else now.run_id,
        alignment_id=run.alignment_id,
        trainset_id=run.trainset_id,
        direction=run.direction,
        tier=run.tier,
        pattern=run.pattern,
        duration_s=None if now is None else now.duration_s,
        stale=now is not None and now.stale,
    )


# --- list and get -------------------------------------------------------------------------------------------


def handle_timetable_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    entries = tuple(sorted(_summaries(project), key=lambda entry: (entry.name, entry.id)))
    return msgspec.to_builtins(wire.TimetableListResult(revision=project.revision, timetables=entries)), {}


def trip_data(trip: Trip) -> dict[str, Any]:
    """A trip as `TripDTO` is on the wire."""
    data = {name: getattr(trip, name) for name in Trip.__slots__}
    data["departure_s"] = float(trip.departure_s)
    if trip.times is not None:
        data["times"] = [
            None
            if time is None
            else {"arrival_s": float(time.arrival_s), "departure_s": float(time.departure_s)}
            for time in trip.times
        ]
    return data


def block_data(block: Block) -> dict[str, Any]:
    """A duty as `BlockDTO` is on the wire."""
    data = {name: getattr(block, name) for name in Block.__slots__}
    for name in ("pull_out_s", "pull_in_s"):
        data[name] = None if data[name] is None else float(data[name])
    return data


def handle_timetable_get(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.TimetableIdParams)
    _row, timetable = timetable_row(project, req.id)
    now = runs_now(project, timetable)
    data = timetable_data(timetable)
    for line, raw in zip(timetable.lines, data["lines"], strict=True):
        for index, (direction, part) in enumerate(zip(line.directions, raw["directions"], strict=True)):
            if direction.run is not None:
                part["run"] = msgspec.to_builtins(_run_dto(direction.run, now.get((line.id, index))))
            for stop in part["stops"]:
                stop["run_s"], stop["dwell_s"] = float(stop["run_s"]), float(stop["dwell_s"])
    data["trips"] = [trip_data(trip) for trip in timetable.trips]
    data["blocks"] = [block_data(block) for block in timetable.blocks]
    return {"id": req.id, "revision": project.revision, "timetable": data}, {}


# --- running times, trips and duties ------------------------------------------------------------------------


def handle_timetable_running_times(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.RunningTimesParams)
    summary = runs_of(project).get(req.run_id)
    run = run_with_id(project, req.run_id)
    if summary is None or run is None:
        raise refused(ErrorCode.NOT_FOUND, "run_plan.unknown_run", id=req.run_id)
    calls = stops_called(run)
    if len(calls) < 2:
        calls = list(_ends(run))
    zero = calls[0].departure_s
    stops, clock = [], 0
    for index, call in enumerate(calls):
        arrival = 0 if index == 0 else math.ceil(call.arrival_s - zero - 1e-6)
        departure = 0 if index == 0 else max(arrival, math.ceil(call.departure_s - zero - 1e-6))
        dwell = math.ceil(call.departure_s - call.arrival_s - 1e-6) if index == 0 else departure - arrival
        stops.append(
            wire.RunningTimeDTO(
                stop_id=call.stop_id or None,
                name=call.name,
                station=float(call.station),
                run_s=float(arrival - clock),
                dwell_s=float(dwell),
            )
        )
        clock = departure
    identity = plan_run_of(project, summary)
    result = wire.RunningTimesResult(
        revision=project.revision,
        run=None if identity is None else _run_dto(identity, summary),
        stops=tuple(stops),
    )
    return msgspec.to_builtins(result), {}


def _direction_of(timetable: Timetable, line_id: str, index: int) -> LineDirection:
    lines_checked(timetable, (line_id,))
    line = next(line for line in timetable.lines if line.id == line_id)
    if not 0 <= index < len(line.directions):
        raise refused(ErrorCode.BAD_PARAMS, "timetable.no_direction", line=line.number)
    return line.directions[index]


def handle_timetable_generate(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.GenerateParams)
    _row, timetable = timetable_row(project, req.id)
    _direction_of(timetable, req.line_id, req.direction)
    if not req.day_types:
        raise refused(ErrorCode.BAD_PARAMS, "timetable.no_day_type", code="")
    asked = {day_type_checked(timetable, code) for code in req.day_types}
    try:
        trips = duties.generate(
            line_id=req.line_id,
            index=req.direction,
            day_types=tuple(day.code for day in timetable.day_types if day.code in asked),
            first_s=req.first_s,
            last_s=req.last_s,
            headway_s=req.headway_s,
            number_from=req.number_from,
            number_step=req.number_step,
            trainset_id=req.trainset_id,
            new_id=mint,
        )
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc
    return {"trips": [trip_data(trip) for trip in trips]}, {}


def handle_timetable_make_blocks(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.MakeBlocksParams)
    _row, timetable = timetable_row(project, req.id)
    day_type_checked(timetable, req.day_type)
    lines = lines_checked(timetable, req.line_ids)
    try:
        blocks, replaces = duties.make_blocks(
            Resolved(timetable), req.day_type, lines, req.min_layover_s, mint
        )
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc
    return {"blocks": [block_data(block) for block in blocks], "replaces": list(replaces)}, {}


# --- check --------------------------------------------------------------------------------------------------


def handle_timetable_check(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.TimetableCheckParams)
    _row, timetable = timetable_row(project, req.id)
    calls = run_calls(project, runs_now(project, timetable))
    resolved = Resolved(timetable)
    try:
        issues = checks.issues_of(resolved, calls, req.min_layover_s, req.min_gap_s)
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc
    summary = checks.summary_of(resolved, calls, req.min_layover_s)
    result = wire.TimetableCheckResult(
        revision=project.revision,
        issues=tuple(
            wire.TimetableIssueDTO(**{name: getattr(issue, name) for name in checks.Issue.__slots__})
            for issue in issues[:MAX_ISSUES]
        ),
        issue_count=len(issues),
        summary=tuple(
            wire.DayTypeSummaryDTO(**{name: getattr(day, name) for name in checks.DaySummary.__slots__})
            for day in summary
        ),
    )
    return msgspec.to_builtins(result), {}

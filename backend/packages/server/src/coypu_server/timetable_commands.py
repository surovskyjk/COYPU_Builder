"""The timetables' commands (T-311): `timetable.set`, `timetable.edit`, `timetable.delete` and
`timetable.to_plan`, each one history entry.

A timetable is a design row of the active variant (`coypu_document.timetable_rows`), checked by
`coypu_design.timetable.model`. A direction names a run as a service plan's service does: a run the project
serves, or one the stored timetable already has, so a timetable whose runs wait for a compute can still be
changed.

A timetable is no input of the engines, so its commands leave the computed runs current
(`run_plan_commands._keeping_runs`).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import replace
from typing import Any

import msgspec

from coypu_design.run_plan import KIND as PLAN_KIND
from coypu_design.run_plan import (
    MAX_NAME_CHARS,
    MAX_SERVICES,
    MAX_TRAINS,
    PlanRun,
    PlanService,
    RunPlan,
    plan_data,
    plan_of,
)
from coypu_design.timetable import checks, model
from coypu_design.timetable.model import KIND, Timetable
from coypu_design.timetable.plan import repeated
from coypu_design.timetable.resolved import Resolved
from coypu_document import run_plan_rows, timetable_rows
from coypu_document.design_tables import DesignRow
from coypu_document.recorder import ENTITY
from coypu_kernel.messages import MessageError
from coypu_protocol import messages_timetable as wire
from coypu_protocol.spec import ErrorCode
from coypu_server.camera_path_views import alignment_in
from coypu_server.commands import CommandOutcome, command
from coypu_server.message_keys import refusal
from coypu_server.run_plan_commands import _keeping_runs
from coypu_server.run_plan_views import plan_row, plan_run_of, runs_of
from coypu_server.session import ProjectState, Session
from coypu_server.timetable_views import (
    calls_of,
    day_type_checked,
    mint,
    refused,
    run_with_id,
    runs_now,
    stored_row,
    timetable_row,
)

RunNamed = Callable[[dict[str, Any]], PlanRun]


def _run_named(project: ProjectState, stored: Timetable | None) -> RunNamed:
    """What a direction keeps of the run a `PlanRunDTO` names."""
    runs = runs_of(project)
    held = [
        direction.run
        for line in (stored.lines if stored is not None else ())
        for direction in line.directions
        if direction.run is not None
    ]

    def named(raw: dict[str, Any]) -> PlanRun:
        run_id = raw["run_id"]
        summary = runs.get(run_id) if run_id else None
        if summary is not None:
            found = plan_run_of(project, summary)
            if found is None:
                raise refused(ErrorCode.BAD_PARAMS, "run_plan.unusable_run", id=run_id)
            return found
        asked = tuple(raw[name] for name in ("alignment_id", "trainset_id", "direction", "tier", "pattern"))
        same = next((run for run in held if run.identity() == asked and run_id in (None, run.run_id)), None)
        if same is not None:
            return same
        place = alignment_in(project, raw["alignment_id"], project.active_variant_id())
        if run_id or place is None:
            raise refused(ErrorCode.NOT_FOUND, "run_plan.unknown_run", id=run_id or raw["alignment_id"])
        kept = ("alignment_id", "trainset_id", "direction", "tier", "pattern")
        return PlanRun(run_id="", **{name: raw[name] for name in kept}, on_design=place[1])

    return named


def _with_ids(parts: Iterable[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    for part in parts:
        yield part if part["id"] else part | {"id": mint()}


def _lines(raw: Iterable[dict[str, Any]], named: RunNamed) -> list[dict[str, Any]]:
    lines = list(_with_ids(raw))
    for line in lines:
        for direction in line["directions"]:
            if direction["run"] is not None:
                direction["run"] = named(direction["run"])
    return lines


def _result(row_id: str, project: ProjectState, **more: Any) -> dict[str, Any]:
    return {"id": row_id, "revision": project.revision, **more}


def new_row(project: ProjectState, kind: str, data: str) -> DesignRow:
    return DesignRow(
        id=mint(),
        kind=kind,
        parent=None,
        data=data,
        variant_id=project.active_variant_id(),
        lineage=mint(),
        status="new",
    )


def store(
    project: ProjectState, row: DesignRow | None, timetable: Timetable, **more: Any
) -> tuple[dict[str, Any], frozenset[tuple[str, str]]]:
    """Puts the timetable into `row`, or into a new one; the same timetable again writes nothing."""
    data = timetable_rows.timetable_text(timetable)
    if row is None:
        row = new_row(project, KIND, data)
    elif data == row.data:
        return _result(row.id, project, **more), frozenset()
    project.design[row.id] = replace(row, data=data)
    return _result(row.id, project, **more), frozenset({(ENTITY, row.id)})


# --- set, edit, delete --------------------------------------------------------------------------------------


@command(
    "timetable.set", wire.TimetableSetParams, lambda req: f"Set the timetable '{req.timetable.name.strip()}'"
)
def _timetable_set(session: Session, project: ProjectState, req: wire.TimetableSetParams) -> CommandOutcome:
    row, stored = (None, None) if req.id is None else timetable_row(project, req.id)
    record = msgspec.to_builtins(req.timetable)
    record["lines"] = _lines(record["lines"], _run_named(project, stored))
    record["trips"] = list(_with_ids(record["trips"]))
    record["blocks"] = list(_with_ids(record["blocks"]))
    try:
        timetable = model.timetable_of(record)
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc
    return store(project, row, timetable)


def _put[T](stored: Iterable[T], put: Iterable[T], dropped: frozenset[str]) -> tuple[T, ...]:
    """The parts without those dropped; a part that is put takes the place of the one with its id."""
    held = {part.id: part for part in stored if part.id not in dropped}  # type: ignore[attr-defined]
    held.update((part.id, part) for part in put)  # type: ignore[attr-defined]
    return tuple(held.values())


def _edited(project: ProjectState, stored: Timetable, req: wire.TimetableEditParams) -> tuple[Any, ...]:
    trips = [model.trip_of(raw) for raw in _with_ids(msgspec.to_builtins(req.put_trips))]
    blocks = [model.block_of(raw) for raw in _with_ids(msgspec.to_builtins(req.put_blocks))]
    for name, asked, parts in (
        ("trip", req.drop_trips, stored.trips),
        ("duty", req.drop_blocks, stored.blocks),
    ):
        missing = set(asked) - {part.id for part in parts}
        if missing:
            raise refused(ErrorCode.NOT_FOUND, "timetable.nothing_to_drop", name=name, id=min(missing)[:80])
    lines = stored.lines
    if req.lines is not None:
        raw = _lines(msgspec.to_builtins(req.lines), _run_named(project, stored))
        lines = tuple(model.line_of(line, index) for index, line in enumerate(raw))
    kept = {line.id for line in lines}
    dropped = set(req.drop_trips) | {trip.id for trip in stored.trips if trip.line_id not in kept}
    dropped -= {trip.id for trip in trips}
    held = tuple(
        replace(block, trips=tuple(trip for trip in block.trips if trip not in dropped))
        if dropped.intersection(block.trips)
        else block
        for block in stored.blocks
    )
    days = stored.day_types
    if req.day_types is not None:
        days = tuple(model.day_type_of(day) for day in msgspec.to_builtins(req.day_types))
    timetable = model.whole(
        Timetable(
            name=stored.name if req.name is None else model.name_of({"name": req.name}),
            day_types=days,
            lines=lines,
            trips=_put(stored.trips, trips, frozenset(dropped)),
            blocks=_put(held, blocks, frozenset(req.drop_blocks)),
        )
    )
    return timetable, [trip.id for trip in trips], [block.id for block in blocks]


def _edit_label(req: wire.TimetableEditParams) -> str:
    trips, blocks = len(req.put_trips) + len(req.drop_trips), len(req.put_blocks) + len(req.drop_blocks)
    if req.lines is not None:
        return "Change a timetable's lines"
    if trips:
        return "Change a trip" if trips == 1 else f"Change {trips} trips"
    if blocks:
        return "Change a vehicle duty" if blocks == 1 else f"Change {blocks} vehicle duties"
    return "Change a timetable"


@command("timetable.edit", wire.TimetableEditParams, _edit_label)
def _timetable_edit(session: Session, project: ProjectState, req: wire.TimetableEditParams) -> CommandOutcome:
    row, stored = timetable_row(project, req.id)
    try:
        timetable, trips, blocks = _edited(project, stored, req)
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc
    return store(project, row, timetable, trip_ids=trips, block_ids=blocks)


@command("timetable.delete", wire.TimetableIdParams, lambda req: "Delete a timetable")
def _timetable_delete(session: Session, project: ProjectState, req: wire.TimetableIdParams) -> CommandOutcome:
    row = stored_row(project, req.id)
    project.design.pop(row.id, None)
    return _result(row.id, project), frozenset({(ENTITY, row.id)})


# --- to_plan ------------------------------------------------------------------------------------------------


def clock(time_s: float) -> str:
    """A time of the service day as `H:MM`."""
    minutes = int(time_s) // 60
    return f"{minutes // 60}:{minutes % 60:02d}"


def _services(
    project: ProjectState, timetable: Timetable, req: wire.ToPlanParams
) -> tuple[list[PlanService], list[str], list[str], float]:
    """The services, the trips left out as they have no run and as they serve only a part of their direction,
    and the time of day at the plan's zero."""
    resolved, runs = Resolved(timetable), runs_now(project, timetable)
    lead: dict[tuple[str, int], tuple[PlanRun, float]] = {}
    for key, summary in runs.items():
        identity, run = plan_run_of(project, summary), run_with_id(project, summary.run_id)
        if identity is None or run is None:
            continue
        first = checks.match_calls(resolved.lines[key[0]].directions[key[1]], calls_of(run))[0]
        lead[key] = (identity, 0.0 if first is None else first.departure_s)
    starts: dict[tuple[str, int], list[int]] = {}
    without_run, part_only = [], []
    for trip in resolved.on_day(req.day_type):
        if not req.from_s <= trip.departure_s < req.to_s:
            continue
        first, last = resolved.ends(trip)
        whole = first.index == 0 and last.index == len(resolved.direction(trip).stops) - 1
        key = (trip.line_id, trip.direction)
        if key not in lead or not whole:
            (part_only if key in lead else without_run).append(trip.id)
            continue
        starts.setdefault(key, []).append(trip.departure_s)
    # a run that starts before its first stop leaves before the window opens, and a plan has no time below 0
    zero = min([req.from_s, *(min(group) - lead[key][1] for key, group in starts.items())])
    if sum(map(len, starts.values())) > MAX_TRAINS:
        raise refused(ErrorCode.BAD_PARAMS, "timetable.too_many_trains", limit=MAX_TRAINS)
    services = []
    for (line_id, direction), group in sorted(starts.items()):
        line = resolved.lines[line_id]
        name = f"{line.number} {line.directions[direction].name or line.name}".strip()[:MAX_NAME_CHARS]
        run, lead_s = lead[(line_id, direction)]
        for first_s, step, count in repeated(group):
            services.append(PlanService(run, first_s - lead_s - zero, step, count, line.colour, name))
    if len(services) > MAX_SERVICES:
        raise refused(ErrorCode.BAD_PARAMS, "timetable.too_uneven", count=len(services), limit=MAX_SERVICES)
    services.sort(key=lambda service: service.departure_s)
    return services, without_run, part_only, zero


_WINDOW = re.compile(r" \S+ \d+:\d\d–\d+:\d\d")


def _named_by_us(plan: RunPlan, timetable: Timetable) -> bool:
    """Whether a plan has the name `timetable.to_plan` gave it, and not one a person chose."""
    found = _WINDOW.search(plan.name)
    return (
        found is not None
        and found.end() == len(plan.name)
        and timetable.name.startswith(plan.name[: found.start()])
    )


@command("timetable.to_plan", wire.ToPlanParams, lambda req: "Make a service plan of a timetable")
def _timetable_to_plan(session: Session, project: ProjectState, req: wire.ToPlanParams) -> CommandOutcome:
    _row, timetable = timetable_row(project, req.id)
    day_type_checked(timetable, req.day_type)
    if not 0 <= req.from_s < req.to_s <= model.MAX_TIME_S:
        raise refused(ErrorCode.BAD_PARAMS, "timetable.bad_window")
    stored = None if req.plan_id is None else plan_row(project, req.plan_id)
    services, without_run, part_only, zero = _services(project, timetable, req)
    if not services:
        key = "timetable.only_parts" if part_only and not without_run else "timetable.nothing_to_play"
        raise refused(ErrorCode.BAD_PARAMS, key, count=len(without_run) + len(part_only))
    tail = f" {req.day_type} {clock(req.from_s)}–{clock(req.to_s)}"
    name = timetable.name[: MAX_NAME_CHARS - len(tail)] + tail
    plan = RunPlan(name=name, services=tuple(services))
    if stored is not None:
        kept_name = name if _named_by_us(stored[1], timetable) else stored[1].name
        plan = replace(plan, name=kept_name, headway_s=stored[1].headway_s)
    try:
        plan = plan_of(plan_data(plan))
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc
    data = run_plan_rows.plan_text(plan)
    row = new_row(project, PLAN_KIND, data) if stored is None else replace(stored[0], data=data)
    changed = stored is None or stored[0].data != data
    project.design[row.id] = row
    result = wire.ToPlanResult(
        plan_id=row.id,
        revision=project.revision,
        services=len(services),
        trains=sum(service.trains for service in services),
        start_s=zero,
        without_run=tuple(without_run),
        part_only=tuple(part_only),
    )
    return msgspec.to_builtins(result), frozenset({(ENTITY, row.id)} if changed else ())


handle_timetable_set = _keeping_runs("timetable.set")
handle_timetable_edit = _keeping_runs("timetable.edit")
handle_timetable_delete = _keeping_runs("timetable.delete")
handle_timetable_to_plan = _keeping_runs("timetable.to_plan")

"""The service plans' reads (T-295): `run_plan.list` and `run_plan.tracks`, and the look-ups the commands
share.

**The run of a service.** `run_plan.list` gives the run a service was stored with while the project serves it
on the service's alignment. Else it gives the computed run of the same alignment, trainset, direction, tier
and pattern, one that is not stale first: a computed run's id is a hash of its inputs, so it changes with an
edit of the design.

**The tracks of a diagram.** Services share a time-distance diagram when they run on one alignment or on the
parallel tracks derived from it. The diagram's distance is the reference's station: a derived track's stations
are projected onto it (`parallel.cross_stations`), at most every `STEP_M` metres, and at most `MAX_ROWS` rows
a track.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, Final

import msgspec
import numpy as np

from coypu_design.alignment import parallel
from coypu_design.run_plan import KIND, PlanRun, RunPlan
from coypu_document import run_plan_rows
from coypu_document.design_tables import DesignRow
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.messages import keyed
from coypu_protocol import messages_run_plan as wire
from coypu_protocol.messages import RunSummary
from coypu_protocol.spec import ErrorCode
from coypu_server import computed_runs, design_commands, handlers
from coypu_server.camera_path_views import alignment_in
from coypu_server.message_keys import MESSAGES, refusal, refusal_of
from coypu_server.session import DesignEntry, ProjectState, Session

HandlerResult = tuple[dict[str, Any], dict[str, Any]]
STEP_M: Final = 50.0
MAX_ROWS: Final = 1000


def plan_row(project: ProjectState, plan_id: str) -> tuple[DesignRow, RunPlan]:
    """The row and the plan `plan_id` of the active variant; refused with `run_plan.unknown`."""
    row = project.design.get(plan_id)
    if row is None or row.kind != KIND or row.variant_id != project.active_variant_id():
        raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "run_plan.unknown", id=plan_id))
    try:
        return row, run_plan_rows.plan_in(row.data)
    except ValueError as exc:
        raise refusal_of(ErrorCode.INTERNAL, exc) from exc


def _plans(project: ProjectState) -> Iterator[tuple[str, RunPlan]]:
    for row_id, row in sorted(project.design.items()):
        if row.kind == KIND and row.variant_id == project.active_variant_id():
            yield row_id, plan_row(project, row_id)[1]


def runs_of(project: ProjectState) -> dict[str, RunSummary]:
    """Every run the project serves now, imported and computed, by id, as `run.list` lists them."""
    return {summary.run_id: summary for summary in handlers.run_summaries(project)}


def plan_run_of(project: ProjectState, summary: RunSummary) -> PlanRun | None:
    """What a service keeps of a run; None when the run names no trainset or no alignment of the variant."""
    if summary.alignment_id is None or summary.trainset_id not in project.trainsets:
        return None
    found = alignment_in(project, summary.alignment_id, project.active_variant_id())
    if found is None:
        return None
    return PlanRun(
        run_id=summary.run_id,
        alignment_id=summary.alignment_id,
        trainset_id=str(summary.trainset_id),
        direction=summary.direction,
        tier=summary.tier,
        pattern=summary.pattern,
        on_design=found[1],
    )


def served_run(project: ProjectState, runs: dict[str, RunSummary], run: PlanRun) -> RunSummary | None:
    """The run a service has now, or None."""
    if alignment_in(project, run.alignment_id, project.active_variant_id()) is None:
        return None
    own = runs.get(run.run_id)
    if own is not None and own.alignment_id == run.alignment_id and not own.stale:
        return own
    same = [
        summary
        for summary in runs.values()
        if summary.origin == computed_runs.COMPUTED_ORIGIN
        and (found := plan_run_of(project, summary)) is not None
        and run.same_run(found)
    ]
    if same:
        return min(same, key=lambda summary: summary.stale)
    return own if own is not None and own.alignment_id == run.alignment_id else None


def handle_run_plan_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    runs = runs_of(project)
    entries = []
    for row_id, plan in sorted(_plans(project), key=lambda pair: (pair[1].name, pair[0])):
        states = []
        for service in plan.services:
            now = served_run(project, runs, service.run)
            states.append(
                wire.PlanRunDTO(
                    run_id=None if now is None else now.run_id,
                    alignment_id=service.run.alignment_id,
                    trainset_id=service.run.trainset_id,
                    direction=service.run.direction,
                    tier=service.run.tier,
                    pattern=service.run.pattern,
                    duration_s=None if now is None else now.duration_s,
                    stale=now is not None and now.stale,
                )
            )
        services = tuple(
            wire.PlanServiceDTO(
                run_id=service.run.run_id,
                departure_s=service.departure_s,
                repeat_s=service.repeat_s,
                trains=service.trains,
                colour=service.colour,
                name=service.name,
            )
            for service in plan.services
        )
        dto = wire.RunPlanDTO(name=plan.name, services=services, headway_s=plan.headway_s)
        entries.append(wire.RunPlanEntryDTO(id=row_id, plan=dto, runs=tuple(states)))
    result = wire.RunPlanListResult(revision=project.revision, plans=tuple(entries))
    return msgspec.to_builtins(result), {}


# --- the tracks ---------------------------------------------------------------------------------------------


def _root_of(project: ProjectState, entry: DesignEntry) -> DesignEntry:
    """The design at the end of the references of a derived track, itself for any other."""
    seen = {entry.row.id}
    while (reference := design_commands.reference_of(project, entry)) is not None:
        if reference.row.id in seen:
            break
        seen.add(reference.row.id)
        entry = reference
    return entry


def _rows(alignment: Alignment) -> np.ndarray:
    length = alignment.station_end - alignment.station_start
    count = int(min(max(np.ceil(length / STEP_M), 1.0), MAX_ROWS - 1.0)) + 1
    return np.linspace(alignment.station_start, alignment.station_end, count)


def _track(alignment_id: str, name: str, alignment: Alignment, root: Alignment | None) -> wire.PlanTrackDTO:
    """A track's stations beside its root's; `root` None is the root itself, whose two ends are enough."""
    if root is None:
        ends = (float(alignment.station_start), float(alignment.station_end))
        return wire.PlanTrackDTO(alignment_id=alignment_id, name=name, stations=ends, root_stations=ends)
    stations = _rows(alignment)
    projected, _offsets = parallel.cross_stations(alignment.horizontal, root.horizontal, stations)
    beside = np.maximum.accumulate(projected)
    return wire.PlanTrackDTO(
        alignment_id=alignment_id,
        name=name,
        stations=tuple(float(value) for value in stations),
        root_stations=tuple(float(value) for value in beside),
    )


def _diagram(project: ProjectState, root: DesignEntry) -> wire.PlanDiagramDTO:
    variant_id = project.active_variant_id()
    base, _design = alignment_in(project, root.row.id, variant_id)  # type: ignore[misc]
    tracks = [_track(root.row.id, root.design.name, base, None)]
    for design_id, entry in sorted(project.alignment_designs().items()):
        if entry.variant_id != variant_id or design_id == root.row.id:
            continue
        if entry.derived is None or _root_of(project, entry).row.id != root.row.id:
            continue
        track, _design = alignment_in(project, design_id, variant_id)  # type: ignore[misc]
        tracks.append(_track(design_id, entry.design.name, track, base))
    return wire.PlanDiagramDTO(root_id=root.row.id, name=root.design.name, tracks=tuple(tracks))


def handle_run_plan_tracks(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.RunPlanIdParams)
    _row, plan = plan_row(project, req.id)
    variant_id = project.active_variant_id()
    diagrams: dict[str, wire.PlanDiagramDTO] = {}
    for service in plan.services:
        alignment_id = service.run.alignment_id
        entry = project.design_entry(alignment_id)
        if entry is not None and entry.variant_id == variant_id:
            root = _root_of(project, entry)
            if root.row.id not in diagrams:
                diagrams[root.row.id] = _diagram(project, root)
        elif alignment_id in project.alignments and alignment_id not in diagrams:
            alignment = project.alignments[alignment_id].alignment
            track = _track(alignment_id, alignment.name, alignment, None)
            diagrams[alignment_id] = wire.PlanDiagramDTO(
                root_id=alignment_id, name=alignment.name, tracks=(track,)
            )
    result = wire.RunPlanTracksResult(revision=project.revision, diagrams=tuple(diagrams.values()))
    return msgspec.to_builtins(result), {}

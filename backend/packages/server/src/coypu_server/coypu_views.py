"""The COYPU archive's scenarios: `coypu.scenarios` (T-255, contract 5). A read: no history entry, no
revision, no run.

The cells are the `scenarioMatrix` the import kept for the alignment. A cell names its vehicle by its index in
the archive, which the import kept with the trainset made for it, so a cell finds its trainset, and a computed
run with the cell's five (alignment, trainset, direction, tier and pattern) that the history position serves
is its run. That run's times are measured as COYPU's `scenario_matrix.summarizeCell` measures a cell's: the
total is its last time, and the origin-to-destination time runs from the departure at the cell's origin stop
to the arrival at its destination stop, each the time at the sample nearest the stop within
`STOP_MATCH_TOLERANCE_M`, the arrival less the stop's dwell (`batch_metrics.stopTiming`).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import msgspec
import numpy as np

from coypu_io_coypu.archive import PATTERN_KEYS
from coypu_io_coypu.catalogue.vehicles import resolve
from coypu_io_coypu.engine_adapter import (
    PUBLISHED_TIER,
    RUN_TIERS,
    coypu_vehicle_settings,
    has_published_speed,
    is_profile_permitted,
)
from coypu_io_coypu.vehicles import rows_from_spec
from coypu_kernel.messages import keyed
from coypu_kinematics.run import KinematicsRun
from coypu_kinematics.vehicle import CoypuVehicleRows
from coypu_protocol import messages_coypu as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import computed_runs, design_commands, handlers
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import ProjectState, Session

HandlerResult = tuple[dict[str, Any], dict[str, Any]]

STOP_MATCH_TOLERANCE_M = 2.0
"""COYPU's `batch_metrics.STOP_MATCH_TOLERANCE_M`: a stop further than this from every sample of a run is one
the run does not reach."""

ARCHIVE_SOURCE = "archive"
CATALOGUE_SOURCE = "catalogue"


def available_tiers(project: ProjectState) -> tuple[str, ...]:
    """The tiers a compute may take: `TTP` only when the kept settings carry the published line speed."""
    published = has_published_speed(project.engine_sources.settings)
    return tuple(tier for tier in RUN_TIERS if tier != PUBLISHED_TIER or published)


def trainset_rows(project: ProjectState, trainset_id: str) -> CoypuVehicleRows | None:
    """The rows a compute runs the trainset with: its archive vehicle's, else its catalogue vehicle's; None
    when neither can run."""
    kept = project.engine_sources.vehicle_rows.get(trainset_id)
    if kept is not None:
        return kept
    trainset = project.trainsets.get(trainset_id)
    spec = None if trainset is None else resolve(computed_runs._catalogue(), trainset.spec_key)
    if spec is None:
        return None
    try:
        return rows_from_spec(spec)
    except ValueError:
        return None


def _vehicle(project: ProjectState, trainset_id: str, tiers: Sequence[str]) -> wire.ScenarioVehicleDTO:
    trainset = project.trainsets[trainset_id]
    sources = project.engine_sources
    rows = trainset_rows(project, trainset_id)
    settings = None if rows is None else coypu_vehicle_settings(rows)
    permitted = () if settings is None else tuple(t for t in tiers if is_profile_permitted(t, settings))
    own = settings is not None and str((settings.get("speedLimitPlot") or [""])[0]) in (
        "manualSpeedLimits",
        "unlimited",
    )
    return wire.ScenarioVehicleDTO(
        trainset_id=trainset_id,
        name=trainset.name or trainset.spec_key,
        source=ARCHIVE_SOURCE if trainset_id in sources.vehicle_rows else CATALOGUE_SOURCE,
        vehicle_index=sources.vehicle_indices.get(trainset_id),
        permitted_tiers=permitted,
        own_profile=own,
    )


def _time_at(run: KinematicsRun, station_km: float) -> float | None:
    """`batch_metrics.lookupTimeAtStation` on a run: the time at the sample nearest the stop, None when the
    run does not come within `STOP_MATCH_TOLERANCE_M` of it."""
    stations = np.asarray(run.station_m, dtype=float)
    if stations.size == 0:
        return None
    index = int(np.argmin(np.abs(stations - station_km * 1000.0)))
    if abs(float(stations[index]) - station_km * 1000.0) > STOP_MATCH_TOLERANCE_M:
        return None
    return float(run.time_s[index])


def origin_dest_s(
    run: KinematicsRun, origin: Mapping[str, Any], destination: Mapping[str, Any]
) -> float | None:
    """The run's time from the departure at `origin` to the arrival at `destination`, stop records with
    COYPU's `stationingKm` and `dwellTimeS` (`batch_metrics.computeTravelTimeSectionDetails`)."""
    departure = _time_at(run, float(origin["stationingKm"]))
    reached = _time_at(run, float(destination["stationingKm"]))
    if departure is None or reached is None:
        return None
    arrival = max(0.0, reached - float(destination.get("dwellTimeS") or 0.0))
    return arrival - departure


def _served_runs(project: ProjectState, alignment_id: str) -> dict[tuple[str | None, int, str, str], tuple]:
    served = {}
    for computed, index in project.computed.runs_at(computed_runs.position_of(project)):
        if computed.alignment_id == alignment_id:
            served[computed.combo(index)] = (computed.run_ids[index], computed.result.runs[index])
    return served


def _cell(
    raw: Mapping[str, Any],
    trainsets: Mapping[int, str],
    records: Mapping[str, Mapping[str, Any]],
    served: Mapping[tuple[str | None, int, str, str], tuple],
) -> wire.ScenarioCellDTO:
    trainset_id = trainsets.get(int(raw["vehicle_index"]))
    found = served.get((trainset_id, int(raw["direction"]), str(raw["tier"]), str(raw["pattern"])))
    run_id = total = between = None
    if trainset_id is not None and found is not None:
        run_id, run = found
        total = float(run.time_s[-1]) - float(run.time_s[0])
        origin = records.get(raw.get("origin_stop_id") or "")
        destination = records.get(raw.get("destination_stop_id") or "")
        if origin is not None and destination is not None:
            between = origin_dest_s(run, origin, destination)
    return wire.ScenarioCellDTO(
        vehicle_index=int(raw["vehicle_index"]),
        vehicle_name=str(raw.get("vehicle_name") or ""),
        pattern=str(raw["pattern"]),
        tier=str(raw["tier"]),
        direction=int(raw["direction"]),
        status=str(raw.get("status") or ""),
        raw_total_run_s=raw.get("raw_total_run_s"),
        raw_origin_dest_s=raw.get("raw_origin_dest_s"),
        origin_stop_id=raw.get("origin_stop_id"),
        destination_stop_id=raw.get("destination_stop_id"),
        trainset_id=trainset_id,
        run_id=run_id,
        total_run_s=total,
        origin_dest_s=between,
    )


def scenarios(project: ProjectState, alignment_id: str) -> wire.CoypuScenariosResult:
    if alignment_id not in project.alignments and design_commands.active_entry(project, alignment_id) is None:
        raise refusal(
            ErrorCode.NOT_FOUND,
            keyed(MESSAGES, "coypu.scenarios.unknown_alignment", alignment_id=alignment_id),
        )
    sources = project.engine_sources
    tiers = available_tiers(project)
    by_index = {index: trainset_id for trainset_id, index in sources.vehicle_indices.items()}
    trainsets = {
        index: trainset_id for index, trainset_id in by_index.items() if trainset_id in project.trainsets
    }
    records = {
        str(record.get("stopId")): record
        for record in (sources.settings or {}).get("stopRecords") or ()
        if isinstance(record, Mapping)
    }
    served = _served_runs(project, alignment_id)
    cells = tuple(_cell(raw, trainsets, records, served) for raw in sources.scenarios.get(alignment_id, ()))
    return wire.CoypuScenariosResult(
        alignment_id=alignment_id,
        tiers=tiers,
        patterns=PATTERN_KEYS,
        active_pattern=computed_runs.active_pattern(project),
        design_tier=computed_runs.design_tier(project.engine_sources.settings),
        vehicles=tuple(_vehicle(project, trainset_id, tiers) for trainset_id in project.trainsets),
        cells=cells,
    )


def handle_coypu_scenarios(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.CoypuScenariosParams)
    return msgspec.to_builtins(scenarios(project, req.alignment_id)), {}

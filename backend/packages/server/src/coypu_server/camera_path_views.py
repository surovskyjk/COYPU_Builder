"""The camera paths' reads (T-235 Part B, ADR 0025 §4): `camera_path.list` and `camera_path.bake`.

A path's source is resolved in the path's own variant: an `along_track` path rides an imported alignment or an
alignment design of that variant, a `follow_run` path rides an imported or a computed run, whose alignment and
trainset come with it. A path whose source is gone is still listed; its bake is refused with
`camera_path.missing_source`.

The bake's lead car is posed as the trainset chain poses it (`coypu_kinematics.trainset`), vectorised over the
frames for the lead car alone: the lead car does not depend on the cars behind it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import msgspec
import numpy as np

from coypu_design import camera_path
from coypu_design.camera_path import BakeContext, CameraPathSpec, CarFrames, RunSource
from coypu_document import camera_path_rows
from coypu_document.camera_path_rows import CameraPathRecord
from coypu_document.design_tables import DesignRow
from coypu_kernel.crs import BasePoint
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames
from coypu_kernel.messages import MessageError, keyed
from coypu_kinematics.run import KinematicsRun
from coypu_kinematics.trainset_def import Trainset
from coypu_protocol import messages_camera_path as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import computed_runs, handlers
from coypu_server.design_cache import evaluation_of
from coypu_server.message_keys import MESSAGES, refusal, refusal_of
from coypu_server.session import ProjectState, Session

HandlerResult = tuple[dict[str, Any], dict[str, Any]]
KIND = camera_path_rows.KIND
_DEGENERATE_CHORD_EPS_M = 1e-9


@dataclass(frozen=True)
class RunRef:
    """A run a path may ride, with the alignment and the trainset it names (either may be None)."""

    run: KinematicsRun
    alignment_id: str | None
    trainset_id: str | None


def refuse(code: ErrorCode, key: str, **args: Any) -> Exception:
    return refusal(code, keyed(MESSAGES, key, **args))


def path_row(project: ProjectState, path_id: str) -> tuple[DesignRow, CameraPathRecord]:
    """The row and the record of the path `path_id`; refused with `camera_path.unknown`."""
    row = project.design.get(path_id)
    if row is None or row.kind != KIND:
        raise refuse(ErrorCode.NOT_FOUND, "camera_path.unknown", id=path_id)
    try:
        return row, camera_path_rows.record_of(row.data)
    except ValueError as exc:
        raise refusal_of(ErrorCode.INTERNAL, exc) from exc


def alignment_in(project: ProjectState, alignment_id: str, variant_id: str) -> tuple[Alignment, bool] | None:
    """The alignment `alignment_id` names in the variant, and whether it is a design; None when it is
    neither an imported alignment nor a design of that variant."""
    entry = project.alignments.get(alignment_id)
    if entry is not None:
        return entry.alignment, False
    design = project.design_entry(alignment_id)
    if design is None or design.variant_id != variant_id:
        return None
    return evaluation_of(project.evaluations, alignment_id, design.design).alignment, True


def run_of(project: ProjectState, run_id: str) -> RunRef | None:
    """An imported or a computed run, as `run.get` serves it."""
    entry = project.runs.get(run_id)
    if entry is not None:
        return RunRef(entry.run, entry.alignment_id, entry.trainset_id)
    found = project.computed.run(run_id, computed_runs.position_of(project))
    if found is None:
        return None
    computed, index = found
    return RunRef(computed.result.runs[index], computed.alignment_id, computed.trainset_ids[index])


def lead_body(
    alignment: Alignment, trainset: Trainset, direction: int, run: KinematicsRun
) -> Callable[[np.ndarray], CarFrames]:
    """The lead car's body at run times: the run's station at each time (linear in the run's samples), then
    the car between its two pivots, as `coypu_kinematics.trainset._car_pose` poses it."""
    time_s = np.asarray(run.time_s, dtype=np.float64)
    keep = np.concatenate([np.diff(time_s) > 0.0, [True]]) if len(time_s) > 1 else np.array([True])
    times, stations = time_s[keep], np.asarray(run.station_m, dtype=np.float64)[keep]
    car = trainset.cars[0]
    d = float(direction)
    s0, s1 = alignment.station_start, alignment.station_end

    def body(t: np.ndarray) -> CarFrames:
        front = np.interp(t, times, stations)
        p_lead = np.clip(front - d * (car.length_m - car.bogie_pivot_distance_m) / 2.0, s0, s1)
        p_trail = np.clip(front - d * (car.length_m + car.bogie_pivot_distance_m) / 2.0, s0, s1)
        n = len(front)
        fr = frames(alignment, np.concatenate([p_lead, p_trail]))
        lead, trail = fr.origin[:n], fr.origin[n:]
        chord = lead - trail
        norm = np.linalg.norm(chord, axis=1, keepdims=True)
        degenerate = norm[:, 0] < _DEGENERATE_CHORD_EPS_M
        forward = chord / np.where(degenerate[:, None], 1.0, norm)
        forward[degenerate] = d * fr.tangent[:n][degenerate]
        up_raw = fr.up[:n] + fr.up[n:]
        up_raw /= np.linalg.norm(up_raw, axis=1, keepdims=True)
        up = up_raw - np.sum(up_raw * forward, axis=1, keepdims=True) * forward
        up /= np.linalg.norm(up, axis=1, keepdims=True)
        return CarFrames(origin=(lead + trail) / 2.0, forward=forward, left=np.cross(up, forward), up=up)

    return body


def source_present(project: ProjectState, row: DesignRow, spec: CameraPathSpec) -> bool:
    """Whether the alignment or the run the path rides is still there (a keyframes path has none)."""
    if spec.along_track is not None:
        return alignment_in(project, spec.along_track.alignment_id, row.variant_id) is not None
    if spec.follow_run is not None:
        ref = run_of(project, spec.follow_run.run_id)
        return (
            ref is not None
            and ref.alignment_id is not None
            and alignment_in(project, ref.alignment_id, row.variant_id) is not None
            and ref.trainset_id in project.trainsets
        )
    return True


def context_of(project: ProjectState, row: DesignRow, spec: CameraPathSpec) -> BakeContext:
    """The bake context of a path: the base point and its one source. Refused with
    `camera_path.missing_source` when the source is gone."""
    base = project.base_point or BasePoint(0.0, 0.0, 0.0)
    origin = (base.easting, base.northing, base.height)
    if not source_present(project, row, spec):
        raise refuse(ErrorCode.NOT_FOUND, "camera_path.missing_source", id=row.id)
    if spec.along_track is not None:
        found = alignment_in(project, spec.along_track.alignment_id, row.variant_id)
        assert found is not None
        return BakeContext(base=origin, alignments={spec.along_track.alignment_id: found[0]})
    if spec.follow_run is not None:
        ref = run_of(project, spec.follow_run.run_id)
        assert ref is not None and ref.alignment_id is not None and ref.trainset_id is not None
        found = alignment_in(project, ref.alignment_id, row.variant_id)
        assert found is not None
        trainset = project.trainsets[ref.trainset_id]
        car = trainset.cars[0]
        source = RunSource(
            lead_body=lead_body(found[0], trainset, int(ref.run.direction), ref.run),
            length_m=car.length_m,
            width_m=car.width_m,
            floor_height_m=car.floor_height_m,
            duration_s=float(ref.run.time_s[-1]) if len(ref.run.time_s) else 0.0,
        )
        return BakeContext(base=origin, runs={spec.follow_run.run_id: source})
    return BakeContext(base=origin)


def spec_dto(spec: CameraPathSpec) -> wire.CameraPathSpecDTO:
    return msgspec.convert(camera_path.spec_data(spec), type=wire.CameraPathSpecDTO)


def handle_camera_path_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    variant_id = project.active_variant_id()
    found: list[wire.CameraPathDTO] = []
    for row in project.design.values():
        if row.kind != KIND or row.variant_id != variant_id:
            continue
        try:
            spec = camera_path_rows.record_of(row.data).spec
        except ValueError:
            continue
        found.append(
            wire.CameraPathDTO(
                id=row.id, name=spec.name, kind=spec.kind, duration_s=spec.duration_s, spec=spec_dto(spec)
            )
        )
    found.sort(key=lambda item: (item.name, item.id))
    return msgspec.to_builtins(wire.CameraPathListResult(paths=tuple(found))), {}


def handle_camera_path_bake(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.CameraPathBakeParams)
    row, record = path_row(project, req.id)
    context = context_of(project, row, record.spec)
    try:
        table = camera_path.bake(record.spec, context, req.fps)
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc
    result = wire.CameraPathBakeResult(
        id=row.id,
        revision=project.revision,
        fps=table.fps,
        frame_count=table.frame_count,
        duration_s=table.duration_s,
    )
    blobs = {
        "position": np.ascontiguousarray(table.position, dtype=np.float64),
        "rotation": np.ascontiguousarray(table.rotation, dtype=np.float32),
        "fov_deg": np.ascontiguousarray(table.fov_deg, dtype=np.float32),
    }
    return msgspec.to_builtins(result), blobs

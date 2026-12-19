"""The camera path commands (T-235 Part B, contract 6): `camera_path.create`, `camera_path.set` and
`camera_path.delete`, each one history entry, undone and redone byte for byte.

A path is a design row of the active variant (`coypu_document.camera_path_rows`), its spec checked by
`coypu_design.camera_path.spec_of`. A new or changed path must name an alignment of its variant or a run the
project holds; a path whose source goes later is kept, and its bake is refused (`camera_path_views`).

Each `handle_*` is the feature map's handler: it wraps `handlers.command_handler`, the shared command path.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import msgspec

from coypu_design.camera_path import CameraPathSpec, spec_of
from coypu_document import camera_path_rows
from coypu_document.camera_path_rows import CameraPathRecord
from coypu_document.design_tables import DesignRow
from coypu_document.recorder import ENTITY
from coypu_kernel.ids import new_id
from coypu_kernel.messages import MessageError
from coypu_protocol import messages_camera_path as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import handlers
from coypu_server.camera_path_views import alignment_in, path_row, refuse, run_of
from coypu_server.commands import CommandOutcome, command
from coypu_server.message_keys import refusal
from coypu_server.session import ProjectState, Session


def _spec(raw: wire.CameraPathSpecDTO) -> CameraPathSpec:
    try:
        return spec_of(msgspec.to_builtins(raw))
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc


def _record(project: ProjectState, spec: CameraPathSpec, variant_id: str) -> CameraPathRecord:
    """The record of a checked spec, its source looked up in the variant: refused when it names an alignment
    or a run that is not there."""
    if spec.along_track is not None:
        found = alignment_in(project, spec.along_track.alignment_id, variant_id)
        if found is None:
            raise refuse(
                ErrorCode.NOT_FOUND, "camera_path.unknown_alignment", id=spec.along_track.alignment_id
            )
        return CameraPathRecord(spec=spec, track_is_design=found[1])
    if spec.follow_run is not None:
        ref = run_of(project, spec.follow_run.run_id)
        if ref is None:
            raise refuse(ErrorCode.NOT_FOUND, "camera_path.unknown_run", id=spec.follow_run.run_id)
        if ref.trainset_id is None or ref.trainset_id not in project.trainsets:
            raise refuse(ErrorCode.BAD_PARAMS, "camera_path.run_without_trainset", id=spec.follow_run.run_id)
        if ref.alignment_id is None or alignment_in(project, ref.alignment_id, variant_id) is None:
            raise refuse(ErrorCode.BAD_PARAMS, "camera_path.run_without_alignment", id=spec.follow_run.run_id)
    return CameraPathRecord(spec=spec)


def _result(row_id: str, project: ProjectState) -> dict[str, Any]:
    return msgspec.to_builtins(wire.CameraPathRevisionResult(id=row_id, revision=project.revision))


@command(
    "camera_path.create",
    wire.CameraPathCreateParams,
    lambda req: f"Add a camera path '{req.spec.name.strip()}'",
)
def _camera_path_create(
    session: Session, project: ProjectState, req: wire.CameraPathCreateParams
) -> CommandOutcome:
    variant_id = project.active_variant_id()
    record = _record(project, _spec(req.spec), variant_id)
    row = DesignRow(
        id=str(new_id()),
        kind=camera_path_rows.KIND,
        parent=None,
        data=camera_path_rows.record_text(record),
        variant_id=variant_id,
        lineage=str(new_id()),
        status="new",
    )
    project.design[row.id] = row
    return _result(row.id, project), frozenset({(ENTITY, row.id)})


@command(
    "camera_path.set",
    wire.CameraPathSetParams,
    lambda req: f"Change the camera path '{req.spec.name.strip()}'",
)
def _camera_path_set(
    session: Session, project: ProjectState, req: wire.CameraPathSetParams
) -> CommandOutcome:
    row, _current = path_row(project, req.id)
    record = _record(project, _spec(req.spec), row.variant_id)
    data = camera_path_rows.record_text(record)
    if data == row.data:
        return _result(row.id, project), frozenset()
    project.design[row.id] = replace(row, data=data)
    return _result(row.id, project), frozenset({(ENTITY, row.id)})


@command("camera_path.delete", wire.CameraPathIdParams, lambda req: "Delete a camera path")
def _camera_path_delete(
    session: Session, project: ProjectState, req: wire.CameraPathIdParams
) -> CommandOutcome:
    row, _record = path_row(project, req.id)
    project.design.pop(row.id, None)
    return _result(row.id, project), frozenset({(ENTITY, row.id)})


def _command_handler(method: str) -> Any:
    """The feature map's handler of a command: the shared command path of `handlers.command_handler`."""

    def handle(session: Session, params: dict[str, Any] | None) -> Any:
        return handlers.command_handler(method)(session, params)

    return handle


handle_camera_path_create = _command_handler("camera_path.create")
handle_camera_path_set = _command_handler("camera_path.set")
handle_camera_path_delete = _command_handler("camera_path.delete")

"""The IFC reads and jobs (ADR 0024, T-222): `ifc.export` and `ifc.validate` (jobs), `ifc.mapping` and
`ifc.classes`.

The export and the validation run on a worker thread under the request's job token (ADR 0013 §8). The export
reads a snapshot taken on the event loop (`ifc_view.snapshot_of`) and writes nothing to the document. A
refusal of io-ifc arrives as its keyed `MessageError`, and goes to the client with its key and arguments (ADR
0019)."""

from __future__ import annotations

import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Any, Final

import msgspec

from coypu_design.sections.evaluate import CrossSection
from coypu_io_ifc import payload as ifc_payload
from coypu_io_ifc import schema_table
from coypu_io_ifc.errors import refuse
from coypu_io_ifc.export import EXPORT_JOB_TARGET, ExportOptions, decode_report
from coypu_io_ifc.guid import global_id
from coypu_io_ifc.mapping import effective_class, object_class
from coypu_io_ifc.validate import validate
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import MessageError
from coypu_protocol import messages_ifc as wire
from coypu_protocol.spec import ErrorCode, MessageRef
from coypu_server import handlers
from coypu_server.errors import ProtocolError
from coypu_server.ifc_view import OBJECT_KIND, canonical_id, entity_of, needs_heights, snapshot_of
from coypu_server.session import Session, current_job


def _is_section(obj: object) -> bool:
    return isinstance(obj, CrossSection)


EXPORT_DEADLINE_S: Final = 300.0
"""The most an export child may run (ADR 0024 §12 budgets the export at 60 s; the deadline is a backstop)."""
REFUSAL_CODES = {"ifc.unavailable": ErrorCode.INTERNAL, "ifc.no_crs": ErrorCode.CRS_REQUIRED}
"""The keys whose refusal has its own error code; every other keyed refusal is BAD_PARAMS."""


def _require_project(session: Session) -> Any:
    return handlers._require_project(session)


def _convert(params: dict[str, Any] | None, kind: type) -> Any:
    return handlers._convert(params, kind)


def _refusal(exc: MessageError) -> ProtocolError:
    return ProtocolError(
        REFUSAL_CODES.get(exc.key, ErrorCode.BAD_PARAMS),
        exc.message,
        key=exc.key,
        args=dict(exc.message_args),
    )


def _token() -> CancelToken:
    job = current_job()
    return job.token if job is not None else CancelToken()


def _options(req: wire.IfcExportParams) -> ExportOptions:
    try:
        return ExportOptions(
            terrain=req.options.terrain,
            sleepers=req.options.sleepers,
            time=req.options.time,
            overwrite=req.overwrite,
            terrain_buffer_m=req.options.terrain_buffer_m,
        )
    except MessageError as exc:
        raise _refusal(exc) from None


async def handle_ifc_export(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    project = _require_project(session)
    req = _convert(params, wire.IfcExportParams)
    out_path = handlers._checked_output_path(req.path)
    options = _options(req)
    stack = None
    if options.terrain:
        stack = (await handlers._ensure_terrain(session, project)).stack
        if stack is not None and not stack.surfaces:
            stack = None
    heights = None
    if needs_heights(
        project, req.variant
    ):  # the structures' layouts and the quantities stand on it (T-224 B)
        heights = await handlers._structure_heights(session, project)
    token = _token()

    def work() -> Any:
        # the junction solves run here, on the job's thread, not on the event loop (ADR 0013 §8); the model is
        # built and written in a child process (ADR 0003 addendum), which a cancel terminates
        from coypu_io_gis import jobs as parse_jobs  # deferred: numpy costs time at start-up (ADR 0012)

        view = snapshot_of(project, req.variant, stack, heights)
        directory = Path(tempfile.mkdtemp(prefix="coypu-ifc-"))  # private to this export, removed below
        temporary = out_path.with_name(f"{out_path.stem}-{uuid.uuid4().hex}.ifc.tmp")
        try:
            snapshot_file = directory / "snapshot.bin"
            ifc_payload.write(view, snapshot_file, _is_section, token)
            report = parse_jobs.run_job(
                EXPORT_JOB_TARGET,
                (str(snapshot_file), str(out_path), str(temporary), options),
                EXPORT_DEADLINE_S,
                "the IFC export",
                token,
            )
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
        finally:
            shutil.rmtree(directory, ignore_errors=True)
        return decode_report(report)

    try:
        summary = await handlers._offload(session, work)
    except MessageError as exc:
        raise _refusal(exc) from None
    refs = tuple(MessageRef(key=w.key, args=dict(w.args), message=w.message) for w in summary.warnings)
    result = wire.IfcExportResult(
        path=summary.path,
        bytes=summary.bytes,
        products=summary.products,
        unmapped=tuple(wire.IfcKindCountDTO(kind=k.kind, count=k.count) for k in summary.unmapped),
        deferred=tuple(wire.IfcKindCountDTO(kind=k.kind, count=k.count) for k in summary.deferred),
        warnings=tuple(ref.message for ref in refs),
        warning_refs=refs,
    )
    return msgspec.to_builtins(result), {}


async def handle_ifc_validate(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    req = _convert(params, wire.IfcValidateParams)
    path = Path(req.path)
    token = _token()

    def work() -> Any:
        return validate(path, token)

    try:
        report = await handlers._offload(session, work)
    except MessageError as exc:
        raise _refusal(exc) from None
    findings = tuple(
        wire.IfcFindingDTO(
            layer=finding.layer,
            key=finding.key,
            message=finding.message,
            args={
                name: value for name, value in finding.args.items() if isinstance(value, str | int | float)
            },
            global_id=finding.global_id,
        )
        for finding in report.findings
    )
    result = wire.IfcValidateResult(findings=findings, counts=dict(report.counts))
    return msgspec.to_builtins(result), {}


def handle_ifc_mapping(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    project = _require_project(session)
    req = _convert(params, wire.IfcMappingParams)
    entries = []
    for entity_id in req.ids:
        row_id = canonical_id(project, entity_id)
        view = None if row_id is None else entity_of(project, row_id)
        if view is None:
            raise ProtocolError(
                ErrorCode.NOT_FOUND,
                str(refuse("ifc.unknown_entity", id=entity_id)),
                key="ifc.unknown_entity",
                args={"id": entity_id},
            )
        role = view.role
        if view.kind == OBJECT_KIND:  # an object resolves as the export writes it (T-224 B)
            resolved = object_class(role, view.item_ifc, view.override)
        else:
            resolved = effective_class(view.kind, role, view.item_ifc, view.override)
        entries.append(
            wire.IfcMappingEntryDTO(
                id=view.id,
                ifc_class=None if resolved is None else resolved[0],
                predefined_type=None if resolved is None else resolved[1],
                source=None if resolved is None else resolved[2],
                global_id=view.global_id or global_id(view.id),
            )
        )
    return msgspec.to_builtins(wire.IfcMappingResult(entries=tuple(entries))), {}


def handle_ifc_classes(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    classes = tuple(
        wire.IfcClassDTO(
            ifc_class=name,
            predefined_types=schema_table.predefined_types(name),
        )
        for name in schema_table.product_classes()
    )
    return msgspec.to_builtins(wire.IfcClassesResult(classes=classes)), {}

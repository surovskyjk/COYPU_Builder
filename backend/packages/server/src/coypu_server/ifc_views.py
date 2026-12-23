"""The IFC reads and jobs (ADR 0024, T-222): `ifc.export` and `ifc.validate` (jobs), `ifc.mapping` and
`ifc.classes`.

The export and the validation run on a worker thread under the request's job token (ADR 0013 §8). The export
reads a snapshot taken on the event loop (`ifc_view.snapshot_of`) and writes nothing to the document. A
refusal of io-ifc arrives as its keyed `MessageError`, and goes to the client with its key and arguments (ADR
0019).

The export's own validation is `ifc.validate` on the file it wrote (T-227 contract 2, F197): the export keeps
the kernel alignments it wrote, by GlobalId, with the file's size and modification time, and a validation of
that same file gives them to layer 3 as the expected ones. A file changed since, or written by anything else,
is validated without them."""

from __future__ import annotations

import shutil
import tempfile
import threading
import uuid
from collections import OrderedDict
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final

import msgspec

from coypu_design.sections.evaluate import CrossSection
from coypu_io_ifc import payload as ifc_payload
from coypu_io_ifc import schema_table
from coypu_io_ifc.errors import refuse
from coypu_io_ifc.export import EXPORT_JOB_TARGET, ExportOptions, Keyed, decode_report
from coypu_io_ifc.guid import global_id
from coypu_io_ifc.mapping import effective_class, object_class
from coypu_io_ifc.validate import validate
from coypu_kernel.cancel import CancelToken
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.messages import MessageError
from coypu_protocol import messages_ifc as wire
from coypu_protocol.spec import ErrorCode, ExportIssueDTO, MessageRef
from coypu_server import handlers
from coypu_server.errors import ProtocolError
from coypu_server.export_issues import objects_dto
from coypu_server.ifc_view import OBJECT_KIND, canonical_id, entity_of, needs_heights, snapshot_of
from coypu_server.session import ProjectState, Session, current_job


def _is_section(obj: object) -> bool:
    return isinstance(obj, CrossSection)


EXPORT_DEADLINE_S: Final = 300.0
"""The most an export child may run (ADR 0024 §12 budgets the export at 60 s; the deadline is a backstop)."""
REFUSAL_CODES = {"ifc.unavailable": ErrorCode.INTERNAL, "ifc.no_crs": ErrorCode.CRS_REQUIRED}
"""The keys whose refusal has its own error code; every other keyed refusal is BAD_PARAMS."""


EXPORTED_KEPT: Final = 16
"""How many exported files keep their expected alignments for a later validation (the oldest go first)."""
DESIGN_KIND: Final = "alignment_design"
_exported: OrderedDict[tuple[str, int, int], Mapping[str, Alignment]] = OrderedDict()
_exported_lock = threading.Lock()


def _file_key(path: Path) -> tuple[str, int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return str(path.resolve()), stat.st_size, stat.st_mtime_ns


def exported_alignments(view: Any) -> dict[str, Alignment]:
    """The kernel alignment of every design an export of `view` writes, by the GlobalId of its `IfcAlignment`
    (`global_id` of the design's id, as `alignment_export` writes it)."""
    found = {}
    for entity in view.entities():
        if entity.kind != DESIGN_KIND or entity.alignment is None:
            continue
        if effective_class(entity.kind, entity.role, entity.item_ifc, entity.override) is None:
            continue  # an unmapped design writes no part, and so no alignment
        found[global_id(entity.id)] = entity.alignment
    return found


def remember_export(path: Path, alignments: Mapping[str, Alignment]) -> None:
    """Keeps the alignments an export wrote to `path`, as the file stands now."""
    key = _file_key(path)
    if key is None:
        return
    with _exported_lock:
        _exported[key] = dict(alignments)
        _exported.move_to_end(key)
        while len(_exported) > EXPORTED_KEPT:
            _exported.popitem(last=False)


def expected_alignments(path: Path) -> Mapping[str, Alignment] | None:
    """The alignments an export wrote to `path`, when the file is still the one it wrote; else None."""
    key = _file_key(path)
    if key is None:
        return None
    with _exported_lock:
        return _exported.get(key)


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


def _issue(project: ProjectState, found: Keyed) -> ExportIssueDTO:
    """A warning or a note of the export with the entities it is about (T-291). The export names an entity by
    its UUID, which the project's rows may write another way."""
    ids = [row_id for text in found.ids if (row_id := canonical_id(project, text)) is not None]
    return ExportIssueDTO(
        key=found.key,
        message=found.message,
        args=dict(found.args),
        count=int(found.args.get("count", 1)),
        objects=objects_dto(project, ids),
    )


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
    written: dict[str, Any] = {}

    def work() -> Any:
        # the junction solves run here, on the job's thread, not on the event loop (ADR 0013 §8); the model is
        # built and written in a child process (ADR 0003 addendum), which a cancel terminates
        from coypu_io_gis import jobs as parse_jobs  # deferred: numpy costs time at start-up (ADR 0012)

        view = snapshot_of(project, req.variant, stack, heights)
        written["alignments"] = exported_alignments(view)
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
    remember_export(Path(summary.path), written.get("alignments", {}))
    refs = tuple(MessageRef(key=w.key, args=dict(w.args), message=w.message) for w in summary.warnings)
    notes = tuple(MessageRef(key=n.key, args=dict(n.args), message=n.message) for n in summary.notes)
    result = wire.IfcExportResult(
        path=summary.path,
        bytes=summary.bytes,
        products=summary.products,
        unmapped=tuple(wire.IfcKindCountDTO(kind=k.kind, count=k.count) for k in summary.unmapped),
        deferred=tuple(wire.IfcKindCountDTO(kind=k.kind, count=k.count) for k in summary.deferred),
        warnings=tuple(ref.message for ref in refs),
        warning_refs=refs,
        notes=tuple(note.message for note in notes),
        note_refs=notes,
        issues=tuple(_issue(project, item) for item in (*summary.warnings, *summary.notes)),
    )
    return msgspec.to_builtins(result), {}


async def handle_ifc_validate(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    req = _convert(params, wire.IfcValidateParams)
    path = Path(req.path)
    token = _token()
    expected = expected_alignments(path) if path.is_absolute() else None

    def work() -> Any:
        return validate(path, token, expected)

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

"""The IFC commands: the override `entity.set_ifc` (ADR 0024 §3, T-222) and the alignment import
`import.ifc_alignments` (ADR 0024 §11, T-223 B), each one undoable history entry.

An override is an `ifc_map` row: the class and predefined type the user chose for one entity, with the
GlobalId the export writes for it (`exported_global_id`: an object's from its `guid`, any other entity's from
its id, F216). The export never reads that column. Both fields null clears the override.
The class must be a product class of IFC 4.3, and the predefined type one of the class's enumeration. A
refused call changes nothing: every id and value is checked before the first override is set.

The alignment import reads the file on a worker thread under the request's job token: ifcopenshell releases
the GIL while it opens a file (measured for T-223 B: the event loop's longest gap was about 18 ms, the Windows
timer step, while a 15 MB file opened in 2 s), and the business logic of a few alignments is a short read, so
no child process is needed (ADR 0003's addendum). The command then runs on the event loop, like
`import.landxml`: it resolves the CRS, gives each alignment its id, keeps its GlobalId in the alignment's
record, and with `reimport` replaces an alignment an earlier IFC import made, reporting what changed. Designs
are never touched."""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import msgspec
import numpy as np

from coypu_document import recorder
from coypu_document.coypub import IfcMapRecord
from coypu_io_ifc import alignment_import, schema_table
from coypu_io_ifc.alignment_import import AlignmentFile, AlignmentWarning, ImportedAlignment, SegmentSpec
from coypu_io_ifc.elements_objects import object_global_id
from coypu_io_ifc.errors import refuse
from coypu_io_ifc.guid import entity_id_of, global_id
from coypu_io_ifc.mapping import Pair
from coypu_kernel.cancel import CancelToken
from coypu_kernel.crs import BasePoint, ProjectCRS
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.messages import MessageError
from coypu_protocol import messages_ifc as wire
from coypu_protocol.spec import ErrorCode, MessageRef
from coypu_server import commands, handlers, ifc_view
from coypu_server.commands import CommandOutcome, command
from coypu_server.context_import import taken_ids
from coypu_server.errors import ProtocolError
from coypu_server.ifc_view import canonical_id
from coypu_server.session import (
    AlignmentEntry,
    ProjectState,
    Session,
    check_job,
    current_job,
    report_progress,
)


def _label(req: wire.IfcSetParams) -> str:
    return "Clear the IFC class" if req.ifc_class is None else "Set the IFC class"


def _keyed(exc: MessageError, code: ErrorCode = ErrorCode.BAD_PARAMS) -> ProtocolError:
    return ProtocolError(code, exc.message, key=exc.key, args=dict(exc.message_args))


def _row_id(project: ProjectState, entity_id: str) -> str:
    """The design row an id names.

    A text that is not a UUID is refused as bad; a UUID no row has is not found.
    """
    try:
        uuid.UUID(entity_id)
    except ValueError:
        raise _keyed(refuse("ifc.bad_id", id=entity_id)) from None
    row_id = canonical_id(project, entity_id)
    if row_id is None:
        raise ProtocolError(
            ErrorCode.NOT_FOUND,
            str(refuse("ifc.unknown_entity", id=entity_id)),
            key="ifc.unknown_entity",
            args={"id": entity_id},
        )
    return row_id


def _checked_class(ifc_class: str, predefined_type: str | None) -> Pair:
    """The class and type to store. Raises the keyed refusal of the first value that is wrong."""
    if not schema_table.is_product_class(ifc_class):
        raise refuse("ifc.not_product", ifc_class=ifc_class)
    if predefined_type is None:
        return ifc_class, None
    enumeration = schema_table.predefined_types(ifc_class)
    if enumeration is None or predefined_type not in enumeration:
        raise refuse("ifc.unknown_type", predefined_type=predefined_type, ifc_class=ifc_class)
    return ifc_class, predefined_type


def exported_global_id(project: ProjectState, row_id: str) -> str:
    """The GlobalId the export writes for the design row `row_id` (F216, T-250), from the export's own view of
    the row and its own function: an object's comes from its `guid` (ADR 0024 §4), any other entity's from its
    id."""
    entity = ifc_view.entity_of(project, row_id)
    if entity is None:
        return global_id(row_id)
    return object_global_id(entity) if entity.kind == ifc_view.OBJECT_KIND else global_id(entity.id)


@command("entity.set_ifc", wire.IfcSetParams, _label)
def _set_ifc(session: Session, project: ProjectState, req: wire.IfcSetParams) -> CommandOutcome:
    if req.ifc_class is None and req.predefined_type is not None:
        raise _keyed(refuse("ifc.type_without_class"))
    row_ids = [_row_id(project, entity_id) for entity_id in req.ids]
    stored: Pair | None = None
    if req.ifc_class is not None:
        try:
            stored = _checked_class(req.ifc_class, req.predefined_type)
        except MessageError as exc:
            raise _keyed(exc) from None
    changed: set[recorder.RowKey] = set()
    for row_id in dict.fromkeys(row_ids):
        current = project.ifc_map.get(row_id)
        if stored is None:
            if current is None:
                continue
            del project.ifc_map[row_id]
        else:
            record = IfcMapRecord(row_id, stored[0], stored[1], exported_global_id(project, row_id))
            if current == record:
                continue
            project.ifc_map[row_id] = record
        changed.add((recorder.IFC_MAP, row_id))
    return {"changed": len(changed)}, frozenset(changed)


handle_entity_set_ifc: Any = handlers.command_handler("entity.set_ifc")
"""The handler of `entity.set_ifc`, made after the decorator above has registered the command."""


# --- import.ifc_alignments (T-223 B) ----------------------------------------------------------------------

IMPORT_METHOD: Final = "import.ifc_alignments"
SAMPLE_STEP_M: Final = 1.0
"""The step of the re-import's position comparison (contract 6)."""
IMPORT_CODES: Final = {
    "ifc.unavailable": ErrorCode.INTERNAL,
    "ifc.file_not_found": ErrorCode.NOT_FOUND,
    "ifc.no_alignments": ErrorCode.EMPTY,
    "ifc.import_no_crs": ErrorCode.CRS_REQUIRED,
}
"""The keys whose refusal has its own error code; every other keyed refusal is BAD_PARAMS."""
_PLACE_KEY: Final[recorder.RowKey] = (recorder.PROJECT, recorder.PROJECT_KEY)


@dataclass(frozen=True)
class AlignmentImport:
    """The command's request: the method's params, and the file the handler read on a worker thread."""

    params: wire.ImportIfcAlignmentsParams
    file: AlignmentFile


def _import_refusal(exc: MessageError) -> ProtocolError:
    return _keyed(exc, IMPORT_CODES.get(exc.key, ErrorCode.BAD_PARAMS))


def _crs_code(crs: ProjectCRS | None) -> str | None:
    if crs is None:
        return None
    return f"EPSG:{crs.epsg}" if crs.epsg is not None else crs.name


def _given_crs(text: str | None) -> ProjectCRS | None:
    if text is None:
        return None
    try:
        return ProjectCRS(text)
    except Exception:  # pyproj refuses a text it cannot read with its own errors
        raise _keyed(refuse("ifc.bad_option", option="crs", value=text)) from None


def _settle_crs(project: ProjectState, file: AlignmentFile, given: ProjectCRS | None) -> None:
    """Refuses a file in another CRS than the project's; a project without a CRS takes the file's."""
    file_code = alignment_import.file_crs(file, _crs_code(given))
    try:
        alignment_import.check_crs(file, _crs_code(project.crs), _crs_code(given))
    except MessageError as exc:
        raise _import_refusal(exc) from None
    if project.crs is not None:
        return
    if file_code is None:
        raise _import_refusal(refuse("ifc.import_no_crs"))
    try:
        project.crs = given or ProjectCRS(file_code)
    except Exception:  # a CRS name pyproj cannot read: the caller passes `crs`
        raise _import_refusal(refuse("ifc.import_no_crs")) from None


def _taken(project: ProjectState) -> set[uuid.UUID]:
    found: set[uuid.UUID] = set()
    for text in taken_ids(project):
        try:
            found.add(uuid.UUID(text))
        except ValueError:
            continue
    return found


def _previous(project: ProjectState, gid: str) -> str | None:
    """The alignment an earlier IFC import made from the IfcAlignment `gid`, or None."""
    return next((key for key, entry in project.alignments.items() if entry.ifc_global_id == gid), None)


def _fresh_id(
    project: ProjectState, imported: ImportedAlignment, taken: set[uuid.UUID]
) -> tuple[str, AlignmentWarning | None]:
    """The id its GlobalId expands to; when another entity holds it, the UUID version 5 of
    `ifc-alignment/<GlobalId>` with the warning `ifc.id_in_use` (contract 6)."""
    try:
        candidate: uuid.UUID | None = entity_id_of(imported.global_id)
    except ValueError:  # a GlobalId that no UUID gives: it takes the second form
        candidate = None
    if candidate is not None and candidate not in taken:
        return str(candidate), None
    derived = alignment_import.ifc_alignment_id(project.project_id, imported.global_id)
    if derived in taken:
        raise _import_refusal(
            refuse("ifc.already_imported", alignment=imported.name, global_id=imported.global_id)
        )
    message = refuse("ifc.id_in_use", alignment=imported.name, global_id=imported.global_id, id=str(derived))
    warning = AlignmentWarning(message.key, dict(message.message_args), message.message)
    return str(derived), warning


def _state(spec: SegmentSpec | None) -> wire.IfcSegmentStateDTO | None:
    if spec is None:
        return None
    return wire.IfcSegmentStateDTO(type=spec.type, parameters=dict(spec.parameters), kind=spec.kind)


def _max_position(before: Alignment, after: Alignment) -> float | None:
    """The largest 3D distance between the two alignments at one station, sampled every 1 m over the
    stations both have; None when they share none."""
    start = max(before.station_start, after.station_start)
    end = min(before.station_end, after.station_end)
    if end < start:
        return None
    count = int(math.floor((end - start) / SAMPLE_STEP_M)) + 1
    stations = np.unique(np.append(start + SAMPLE_STEP_M * np.arange(count), end))

    def points(alignment: Alignment) -> np.ndarray:
        plan = alignment.horizontal.point(stations)
        return np.column_stack([plan, alignment.vertical.elevation(stations)])

    return float(np.max(np.linalg.norm(points(after) - points(before), axis=1)))


def _derived_designs(project: ProjectState, alignment_id: str) -> tuple[str, ...]:
    found = []
    for row_id in sorted(project.design):
        entry = project.design_entry(row_id)
        if entry is not None and entry.source_alignment_id == alignment_id:
            found.append(row_id)
    return tuple(found)


def _origin(project: ProjectState, file: AlignmentFile) -> tuple[float, float, float]:
    base = project.base_point
    return file.origin if base is None else (base.easting, base.northing, base.height)


def _changes(
    project: ProjectState,
    alignment_id: str,
    imported: ImportedAlignment,
    before: Alignment,
    origin: tuple[float, float, float],
) -> wire.IfcAlignmentChangesDTO:
    segments = []
    for layout, index, old, new in alignment_import.spec_differences(imported.alignment, before, origin):
        change = "added" if old is None else ("removed" if new is None else "changed")
        segments.append(
            wire.IfcSegmentChangeDTO(
                layout=layout, index=index, change=change, before=_state(old), after=_state(new)
            )
        )
    return wire.IfcAlignmentChangesDTO(
        alignment_id=alignment_id,
        global_id=imported.global_id,
        segments=tuple(segments),
        max_position_m=_max_position(before, imported.alignment),
        designs=_derived_designs(project, alignment_id),
    )


def _summary(
    alignment_id: str,
    imported: ImportedAlignment,
    warnings: tuple[AlignmentWarning, ...],
    replaced: bool,
) -> wire.IfcImportedAlignmentDTO:
    alignment = imported.alignment
    return wire.IfcImportedAlignmentDTO(
        alignment_id=alignment_id,
        global_id=imported.global_id,
        name=imported.name,
        mode=alignment.mode.value,
        station_start=alignment.station_start,
        station_end=alignment.station_end,
        length=alignment.length,
        replaced=replaced,
        breaks=tuple(
            wire.IfcBreakDTO(station=item.station, back=item.back, ahead=item.ahead)
            for item in imported.breaks
        ),
        warnings=tuple(item.message for item in warnings),
        warning_refs=tuple(
            MessageRef(key=item.key, args=dict(item.args), message=item.message) for item in warnings
        ),
    )


def _set_base_point(project: ProjectState, alignment: Alignment) -> None:
    if project.base_point is not None:
        return
    start = alignment.station_start
    plan = alignment.horizontal.point(np.array([start]))[0]
    height = float(alignment.vertical.elevation(np.array([start]))[0])
    project.base_point = BasePoint.rounded(float(plan[0]), float(plan[1]), height)


@command(IMPORT_METHOD, wire.ImportIfcAlignmentsParams, lambda req: "Import IFC alignments")
def _import_ifc_alignments(session: Session, project: ProjectState, req: AlignmentImport) -> CommandOutcome:
    """Every check runs before the first change, so a refused import changes nothing."""
    params, file = req.params, req.file
    given = _given_crs(params.crs)
    plan: list[tuple[str, ImportedAlignment, tuple[AlignmentWarning, ...], AlignmentEntry | None]] = []
    taken = _taken(project)
    for imported in file.alignments:
        previous = _previous(project, imported.global_id)
        if previous is not None and not params.reimport:
            raise _import_refusal(
                refuse("ifc.already_imported", alignment=imported.name, global_id=imported.global_id)
            )
        warnings = imported.warnings
        if previous is not None:
            alignment_id = previous
        else:
            alignment_id, extra = _fresh_id(project, imported, taken)
            if extra is not None:
                warnings = (*warnings, extra)
            taken.add(uuid.UUID(alignment_id))
        old = None if previous is None else project.alignments[previous]
        plan.append((alignment_id, imported, warnings, old))
    _settle_crs(project, file, given)
    origin = _origin(project, file)
    summaries = []
    changes = []
    for alignment_id, imported, warnings, old in plan:
        if old is not None:
            changes.append(_changes(project, alignment_id, imported, old.alignment, origin))
        project.alignments[alignment_id] = AlignmentEntry(
            imported.alignment,
            tuple(item.message for item in warnings),
            False,
            ifc_global_id=imported.global_id,
        )
        _set_base_point(project, imported.alignment)
        summaries.append(_summary(alignment_id, imported, warnings, old is not None))
    result = wire.ImportIfcAlignmentsResult(alignments=tuple(summaries), changes=tuple(changes))
    keys = {_PLACE_KEY, *((recorder.ENTITY, alignment_id) for alignment_id, *_ in plan)}
    return msgspec.to_builtins(result), frozenset(keys)


def _token() -> CancelToken:
    job = current_job()
    return job.token if job is not None else CancelToken()


async def handle_import_ifc_alignments(
    session: Session, params: dict[str, Any] | None
) -> handlers.HandlerResult:
    """Reads the file on a worker thread, then runs the import as one command on the event loop."""
    handlers._require_project(session)
    req = handlers._convert(params, wire.ImportIfcAlignmentsParams)
    token = _token()
    report_progress("reading", 0)
    try:
        file = await handlers._offload(session, alignment_import.read_alignment_file, Path(req.path), token)
    except MessageError as exc:
        raise _import_refusal(exc) from None
    if not file.alignments:
        raise _import_refusal(refuse("ifc.no_alignments", name=Path(req.path).name))
    check_job()  # a cancel stops the import here, before it changes the project (T-163 Part B)
    project = handlers._require_project(session)
    result = commands.run(
        session,
        project,
        commands.COMMANDS[IMPORT_METHOD],
        AlignmentImport(req, file),
        handlers._journal_params(params),
        handlers._snapshot,
    )
    return result, {}

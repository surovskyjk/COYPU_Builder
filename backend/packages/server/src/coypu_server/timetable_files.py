"""The timetable's files (T-311): `timetable.import`, a command, and `timetable.export`, which writes one.

A file is read on a worker thread, within the limits of its reader (`coypu_io_reports.timetable_files`), and
put into the timetable it changes (`timetable_merge`) once the reading is over, as one history entry. The
journal keeps no path.

An export writes beside its target and renames the file once it is complete (ADR 0010). The stops of a GTFS
feed have the position of their station on the alignment of their direction's run.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Final

import msgspec
import numpy as np

from coypu_design.timetable.model import Timetable
from coypu_document import coypub
from coypu_io_reports import files, timetable_files, timetable_gtfs, timetable_merge
from coypu_io_reports import timetable_grid as grid
from coypu_io_reports.labels import LANGUAGES
from coypu_io_reports.message_keys import MESSAGES as REPORT_MESSAGES
from coypu_io_reports.timetable_reader import ReadTimetable
from coypu_io_reports.xlsx_writer import xlsx_available
from coypu_kernel.lrs import frames
from coypu_kernel.messages import MessageError, keyed
from coypu_protocol import messages_timetable as wire
from coypu_protocol.spec import ErrorCode, MessageRef
from coypu_server import commands, computed_runs, handlers, timetable_print
from coypu_server.camera_path_views import alignment_in
from coypu_server.commands import CommandOutcome, command
from coypu_server.input_checks import input_file
from coypu_server.message_keys import no_project, refusal
from coypu_server.session import ProjectState, Session
from coypu_server.timetable_commands import store
from coypu_server.timetable_views import day_type_checked, lines_checked, mint, timetable_row

HandlerResult = tuple[dict[str, Any], dict[str, Any]]
AUTO: Final = "auto"
CSV: Final = "csv"
XLSX: Final = "xlsx"
GTFS: Final = "gtfs"
PDF: Final = "pdf"
SUFFIXES: Final = {CSV: ".csv", XLSX: ".xlsx", GTFS: ".zip", PDF: ".pdf"}
READ_FORMATS: Final = (AUTO, CSV, XLSX, GTFS)
MAX_SKIPPED: Final = 500
MAX_NAMED: Final = 20
Reader = Callable[[bytes, Timetable | None], ReadTimetable]
READERS: Final[dict[str, Reader]] = {
    CSV: timetable_files.read_csv,
    XLSX: timetable_files.read_xlsx,
    GTFS: lambda data, _stored: timetable_gtfs.read_gtfs(data),
}


def _refuse(key: str, code: ErrorCode = ErrorCode.BAD_PARAMS, /, **args: Any) -> Exception:
    return refusal(code, keyed(REPORT_MESSAGES, key, **args))


# --- import -------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ImportRequest:
    """The command's request: what the file held, already read, put into the timetable `id`."""

    read: ReadTimetable
    name: str
    format: str
    id: str | None


def _format_of(path: Path, asked: str) -> str:
    if asked not in READ_FORMATS:
        raise _refuse("timetable_file.bad_format", formats=", ".join(READ_FORMATS), format=asked[:20])
    if asked != AUTO:
        return asked
    suffix = path.suffix.lower()
    if suffix in (".csv", ".tsv", ".txt"):
        return CSV
    if suffix in (".xlsx", ".xlsm"):
        return XLSX
    if suffix in (".zip", ".gtfs"):
        return GTFS
    raise _refuse("timetable_file.unknown_kind", name=path.name)


def _read(path: Path, chosen: str, stored: Timetable | None) -> ReadTimetable:
    try:
        with path.open("rb") as stream:
            data = stream.read(timetable_files.MAX_BYTES + 1)
    except OSError as wrong:
        reason = type(wrong).__name__
        raise keyed(REPORT_MESSAGES, "timetable_file.not_readable", reason=reason) from None
    return READERS[chosen](data, stored)


def _skipped(read: ReadTimetable) -> tuple[wire.SkippedRowDTO, ...]:
    return tuple(
        wire.SkippedRowDTO(
            sheet=row.sheet,
            line=row.line,
            column=row.column,
            kept=row.kept,
            key=row.reason.key,
            args=dict(row.reason.message_args),
            message=row.reason.message,
        )
        for row in read.skipped[:MAX_SKIPPED]
    )


def _part(count: timetable_merge.Count) -> wire.PartChangesDTO:
    return wire.PartChangesDTO(
        added=count.added,
        changed=count.changed,
        removed=len(count.removed),
        removed_names=count.removed[:MAX_NAMED],
    )


def _notes(read: ReadTimetable) -> tuple[MessageRef, ...]:
    if not read.unused_times:
        return ()
    numbers = ", ".join(str(number) for number in read.unused_times[:MAX_NAMED])
    numbers += ", …" if len(read.unused_times) > MAX_NAMED else ""
    note = keyed(REPORT_MESSAGES, "timetable_file.unused_times", numbers=numbers)
    return (MessageRef(key=note.key, args=dict(note.message_args), message=note.message),)


def _put_in(project: ProjectState, req: ImportRequest) -> tuple[Timetable, dict[str, Any]]:
    """The timetable with what the file holds, and what the answer says of it."""
    stored = None if req.id is None else timetable_row(project, req.id)[1]
    read = req.read
    if not (read.lines or read.blocks):
        raise _refuse("timetable_file.nothing_read")
    try:
        timetable = timetable_merge.merged(read, stored, req.name, mint)
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc
    found = timetable_merge.changes(stored, timetable)
    parts = {name: _part(getattr(found, name)) for name in ("lines", "stops", "trips", "blocks")}
    return timetable, {
        "format": req.format,
        "dry_run": False,
        "from_export": read.exported,
        "name": timetable.name,
        "lines": len(timetable.lines),
        "trips": len(timetable.trips),
        "blocks": len(timetable.blocks),
        "changes": msgspec.to_builtins(wire.TimetableChangesDTO(**parts)),
        "skipped": msgspec.to_builtins(_skipped(read)),
        "skipped_count": len(read.skipped),
        "notes": msgspec.to_builtins(_notes(read)),
    }


@command("timetable.import", ImportRequest, lambda req: "Import a timetable", private=frozenset({"path"}))
def _timetable_import(session: Session, project: ProjectState, req: ImportRequest) -> CommandOutcome:
    timetable, more = _put_in(project, req)
    row = None if req.id is None else timetable_row(project, req.id)[0]
    return store(project, row, timetable, **more)


async def handle_timetable_import(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.TimetableImportParams)
    path = input_file(Path(req.path))
    chosen = _format_of(path, req.format)
    if chosen == XLSX and not xlsx_available():
        raise _refuse("report.xlsx_unavailable")
    stored = None if req.id is None else timetable_row(project, req.id)[1]
    try:
        read = await handlers._offload(session, _read, path, chosen, stored)
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc
    if session.project is not project:  # closed, or another one opened, while the file was read
        raise no_project()
    name = "".join(mark for mark in path.stem if mark.isprintable()).strip()[:80]
    request = ImportRequest(read, name or "1", chosen, req.id)
    if req.dry_run:
        _timetable, more = _put_in(project, request)
        return {"id": req.id, "revision": project.revision, **more, "dry_run": True}, {}
    before = computed_runs.position_of(project)
    known = commands.COMMANDS["timetable.import"]
    reply = commands.run(session, project, known, request, params, handlers._snapshot)
    project.computed.carry(before, computed_runs.position_of(project))
    return reply, {}


# --- export -------------------------------------------------------------------------------------------------


def _target(req: wire.TimetableExportParams) -> Path:
    """The checked path, by ADR 0010's write rules."""
    path = handlers._checked_output_path(req.path)
    if req.format not in SUFFIXES:
        raise _refuse("timetable_file.bad_format", formats=", ".join(SUFFIXES), format=req.format[:20])
    if req.form not in grid.FORMS:
        raise _refuse("timetable_file.bad_form", forms=", ".join(grid.FORMS), form=req.form[:20])
    if req.language not in LANGUAGES:
        raise _refuse("report.bad_language", language=req.language[:20])
    expected = SUFFIXES[req.format]
    if path.is_dir():
        raise _refuse("report.target_is_folder", path=str(path), expected=expected)
    if path.suffix.lower() != expected:
        raise _refuse("report.path_suffix", format=req.format, expected=expected, path=str(path))
    if not path.parent.is_dir():
        raise _refuse("report.no_folder", path=str(path))
    if path.exists() and not req.overwrite:
        raise _refuse("report.overwrite_refused", path=str(path))
    return path


def _positions(
    project: ProjectState, timetable: Timetable
) -> dict[tuple[str, int, int], tuple[float, float]]:
    """The latitude and the longitude of the stops that have a station on an alignment the project knows."""
    if project.crs is None:
        return {}
    found: dict[tuple[str, int, int], tuple[float, float]] = {}
    for line in timetable.lines:
        for at, direction in enumerate(line.directions):
            place = (
                None
                if direction.run is None
                else alignment_in(project, direction.run.alignment_id, project.active_variant_id())
            )
            if place is None:
                continue
            alignment = place[0]
            held = [
                (index, stop.station)
                for index, stop in enumerate(direction.stops)
                if stop.station is not None
                and alignment.station_start <= stop.station <= alignment.station_end
            ]
            if not held:
                continue
            origin = frames(alignment, np.array([station for _index, station in held])).origin
            lon, lat = project.crs.to_wgs84(origin[:, 0], origin[:, 1])
            for (index, _station), x, y in zip(held, lon, lat, strict=True):
                if np.isfinite(x) and np.isfinite(y):
                    found[(line.id, at, index)] = (float(y), float(x))
    return found


async def handle_timetable_export(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.TimetableExportParams)
    _row, timetable = timetable_row(project, req.id)
    if req.line_id is not None:
        lines_checked(timetable, (req.line_id,))
    if req.day_type is not None:
        day_type_checked(timetable, req.day_type)
    path = _target(req)
    if req.format == XLSX and not xlsx_available():
        raise _refuse("report.xlsx_unavailable")
    now = datetime.fromisoformat(coypub.now_iso())
    positions = _positions(project, timetable) if req.format == GTFS else {}
    asked = {
        "form": req.form,
        "line_id": req.line_id,
        "day_type": req.day_type,
        "language": req.language,
    }

    def work() -> tuple[int, int | None, tuple[MessageError, ...]]:
        pages, warnings = None, ()
        if req.format == GTFS:
            data, warnings = timetable_gtfs.gtfs_bytes(
                timetable, positions, year=now.year, language=req.language
            )
        elif req.format == PDF:
            data, pages = timetable_print.timetable_pdf(timetable, time=now, **asked)
        else:
            sheets = grid.sheets_of(timetable, **asked)
            data = (
                timetable_files.csv_bytes(sheets, req.language)
                if req.format == CSV
                else timetable_files.xlsx_bytes(sheets, timetable.name)
            )
        files.write_all(((path, data),), lambda: None)
        return len(data), pages, warnings

    try:
        size, pages, warnings = await handlers._offload(session, work)
    except files.ReportWriteError as exc:
        raise _refuse(
            "report.cannot_write", ErrorCode.INTERNAL, path=str(exc.path), reason=exc.reason
        ) from None
    except MessageError as exc:  # the PDF writer without its extra
        raise refusal(ErrorCode.BAD_PARAMS, exc) from None
    reply = wire.TimetableExportResult(
        path=str(path),
        bytes=size,
        format=req.format,
        pages=pages,
        warnings=tuple(warning.message for warning in warnings),
        warning_refs=tuple(
            MessageRef(key=warning.key, args=dict(warning.message_args), message=warning.message)
            for warning in warnings
        ),
    )
    return msgspec.to_builtins(reply), {}

"""The timetables' wire messages (T-311): a line's trips and the vehicles' duties, typed in tables.

`timetable.set`, `timetable.edit`, `timetable.delete`, `timetable.import` and `timetable.to_plan` change the
document, each as one history entry; the other methods read. `TIMETABLE_METHODS` joins the method table
through `messages.FEATURE_METHODS`. This module imports `spec.py` and the DTO of a run (`messages_run_plan`).

**Times** are whole seconds from midnight of the service day, 0 to 108000 (30 h), so 25:10 is ten past one of
the next night; the server rounds a fraction. **A trip's times:** with `times` null the trip follows its
line's planned times: it departs the first stop at `departure_s`, arrives at stop i `run_s` of that stop after
its departure from stop i-1, and departs again `dwell_s` later. The dwell of the first and of the last stop
counts nothing, so there arrival and departure are equal.

**The stored form.** The server answers a timetable as it is stored: trips by line, direction, departure and
number, a duty's trips in order of departure, `departure_s` the departure from the first stop served, and
`times` null where they equal the planned times. At the first and the last stop a trip serves, its arrival
and departure are equal.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.messages_run_plan import PlanRunDTO
from coypu_protocol.spec import ErrorCode, MessageRef, MethodSpec, Stability

_READ_ERRORS = (ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT)
_ID_ERRORS = (*_READ_ERRORS, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND, ErrorCode.INTERNAL)


class DayTypeDTO(msgspec.Struct, frozen=True, kw_only=True):
    code: str  # 1 to 8 characters without a space, unique in the timetable
    name: str = ""


class LineStopDTO(msgspec.Struct, frozen=True, kw_only=True):
    stop_id: str | None = None  # a stop of the project, if the line's stop is one
    name: str
    station: float | None = None  # along the direction's alignment, in metres
    run_s: float = 0.0  # the planned time from the stop before; 0 at the first
    dwell_s: float = 0.0
    timing_point: bool = False


class LineDirectionDTO(msgspec.Struct, frozen=True, kw_only=True):
    name: str = ""
    stops: tuple[LineStopDTO, ...]  # 2 to 200
    run: PlanRunDTO | None = None  # the project's run that plays this direction, if any


class TimetableLineDTO(msgspec.Struct, frozen=True, kw_only=True):
    id: str = ""  # "" lets the server give one
    number: str  # as it is shown to a passenger, unique in the timetable
    name: str = ""
    mode: str = "light_rail_tram"  # heavy_rail, light_rail_tram, trolleybus or road_service
    colour: str | None = None  # "#rrggbb"; null takes the next of the built-in palette
    directions: tuple[LineDirectionDTO, ...]  # 1 or 2


class TripTimeDTO(msgspec.Struct, frozen=True, kw_only=True):
    arrival_s: float
    departure_s: float


class TripDTO(msgspec.Struct, frozen=True, kw_only=True):
    id: str = ""  # "" lets the server give one
    line_id: str
    direction: int = 0  # 0 or 1, the index in the line's directions
    number: int
    day_types: tuple[str, ...]  # the codes of the days the trip runs on, at least one
    departure_s: float  # with `times` the server puts the departure from the first stop served here
    # null: the line's planned times from `departure_s`. Else one entry for each stop of the direction, null
    # where the trip passes the stop without a stop, or does not reach it; at least two are not null
    times: tuple[TripTimeDTO | None, ...] | None = None
    trainset_id: str | None = None
    note: str = ""


class BlockDTO(msgspec.Struct, frozen=True, kw_only=True):
    """A vehicle duty: what one vehicle does all day on one day type."""

    id: str = ""  # "" lets the server give one
    number: str
    name: str = ""
    day_type: str
    trainset_id: str | None = None
    pull_out_s: float | None = None  # when it leaves the depot
    pull_in_s: float | None = None  # when it is back
    trips: tuple[str, ...] = ()  # the trips' ids; the server puts them in order of departure
    note: str = ""


class TimetableDTO(msgspec.Struct, frozen=True, kw_only=True):
    name: str
    day_types: tuple[DayTypeDTO, ...]  # 1 to 20
    lines: tuple[TimetableLineDTO, ...] = ()  # up to 40
    trips: tuple[TripDTO, ...] = ()  # up to 5000
    blocks: tuple[BlockDTO, ...] = ()  # up to 1000


# --- list, get, delete, set, edit ---------------------------------------------------------------------------


class TimetableIdParams(msgspec.Struct, frozen=True, kw_only=True):
    id: str


class TimetableSummaryDTO(msgspec.Struct, frozen=True, kw_only=True):
    id: str
    name: str
    day_types: tuple[DayTypeDTO, ...]
    lines: int
    trips: int
    blocks: int
    problem: MessageRef | None = None  # why it cannot be read; it can only be deleted then


class TimetableListResult(msgspec.Struct, frozen=True, kw_only=True):
    revision: int
    timetables: tuple[TimetableSummaryDTO, ...]  # by name, then id


class TimetableGetResult(msgspec.Struct, frozen=True, kw_only=True):
    id: str
    revision: int
    timetable: TimetableDTO


class TimetableRevisionResult(msgspec.Struct, frozen=True, kw_only=True):
    id: str
    revision: int  # the revision the command made


class TimetableSetParams(msgspec.Struct, frozen=True, kw_only=True):
    timetable: TimetableDTO
    id: str | None = None  # null makes a new timetable


class TimetableEditParams(msgspec.Struct, frozen=True, kw_only=True):
    """A change of a timetable. A part that is null or empty stays as it is. `put_trips` and `put_blocks` add
    those whose id the timetable does not hold and replace those it holds; a new one may bring an id of its
    own, so that a new duty can name a new trip. A dropped trip also leaves its duties. A new list of `lines`
    or `day_types` replaces the old one; the trips of a line that is gone go with it."""

    id: str
    name: str | None = None
    day_types: tuple[DayTypeDTO, ...] | None = None
    lines: tuple[TimetableLineDTO, ...] | None = None
    put_trips: tuple[TripDTO, ...] = ()
    drop_trips: tuple[str, ...] = ()
    put_blocks: tuple[BlockDTO, ...] = ()
    drop_blocks: tuple[str, ...] = ()


class TimetableEditResult(msgspec.Struct, frozen=True, kw_only=True):
    id: str
    revision: int
    trip_ids: tuple[str, ...] = ()  # parallel to `put_trips`, with the ids the server gave
    block_ids: tuple[str, ...] = ()  # parallel to `put_blocks`


# --- running times, generate, make_blocks -------------------------------------------------------------------


class RunningTimesParams(msgspec.Struct, frozen=True, kw_only=True):
    run_id: str  # of `run.list`


class RunningTimeDTO(msgspec.Struct, frozen=True, kw_only=True):
    stop_id: str | None = None
    name: str = ""
    station: float
    run_s: float
    dwell_s: float


class RunningTimesResult(msgspec.Struct, frozen=True, kw_only=True):
    """The run's stops in the order it calls at them, or its two ends without a name when it has fewer than
    two stops. Times are whole seconds rounded up along the run, so the check never calls a line filled with
    them too fast. `run` is what a line's direction keeps of the run."""

    revision: int
    run: PlanRunDTO | None  # null when the run has no alignment or no trainset of the project
    stops: tuple[RunningTimeDTO, ...]


class GenerateParams(msgspec.Struct, frozen=True, kw_only=True):
    id: str
    line_id: str
    direction: int = 0
    day_types: tuple[str, ...]
    first_s: float  # the first departure
    last_s: float  # no departure is after this one
    headway_s: float  # at least 10
    number_from: int = 1
    number_step: int = 2
    trainset_id: str | None = None


class GenerateResult(msgspec.Struct, frozen=True, kw_only=True):
    trips: tuple[TripDTO, ...]  # with ids and `times` null, not stored: `timetable.edit` puts them


class MakeBlocksParams(msgspec.Struct, frozen=True, kw_only=True):
    id: str
    day_type: str
    line_ids: tuple[str, ...] = ()  # empty: every line
    min_layover_s: float = 180.0  # the least stand between two trips, 0 to 7200


class MakeBlocksResult(msgspec.Struct, frozen=True, kw_only=True):
    blocks: tuple[BlockDTO, ...]  # with ids, not stored
    replaces: tuple[str, ...]  # the stored duties of the day type that hold one of these trips: drop them


# --- check --------------------------------------------------------------------------------------------------


class TimetableCheckParams(msgspec.Struct, frozen=True, kw_only=True):
    id: str
    min_layover_s: float = 180.0  # a shorter stand between two trips of a duty is an issue, 0 to 7200
    # two vehicles closer than this at an end stop are a note, 0 to 3600; 0 leaves the note out, as an end
    # stop with two tracks holds the vehicle that comes and the one that leaves
    min_gap_s: float = 0.0


class TimetableIssueDTO(msgspec.Struct, frozen=True, kw_only=True):
    key: str
    args: dict[str, str | int | float] = {}
    message: str  # the English of `key` with `args`
    severity: str  # "error", "warning" or "note"
    trip_id: str | None = None
    block_id: str | None = None
    stop_index: int | None = None  # in the direction of the trip `trip_id`
    day_type: str | None = None  # null when it holds on every day of the trip


class DayTypeSummaryDTO(msgspec.Struct, frozen=True, kw_only=True):
    day_type: str
    trips: int
    vehicles: int  # the fewest vehicles that can run the trips with `min_layover_s`
    blocks: int  # the duties stored for the day type
    vehicle_hours: float  # of the duties, from depot to depot, and of the trips in no duty
    kilometres: float  # of the trips whose length is known
    trips_without_length: int = 0  # the others: their line has no run and no stations


class TimetableCheckResult(msgspec.Struct, frozen=True, kw_only=True):
    revision: int
    issues: tuple[TimetableIssueDTO, ...]  # errors first, at most 2000
    issue_count: int  # all of them
    summary: tuple[DayTypeSummaryDTO, ...]  # in the order of the day types


# --- to_plan ------------------------------------------------------------------------------------------------


class ToPlanParams(msgspec.Struct, frozen=True, kw_only=True):
    id: str
    day_type: str
    from_s: float  # the trips that depart from here on
    to_s: float  # and before this
    plan_id: str | None = None  # a service plan to replace; null makes a new one


class ToPlanResult(msgspec.Struct, frozen=True, kw_only=True):
    plan_id: str
    revision: int
    services: int
    trains: int
    start_s: float  # the time of day at the plan's zero
    without_run: tuple[str, ...]  # the trips of the window left out, as their direction has no run now
    part_only: tuple[str, ...] = ()  # those left out as they serve only a part of their direction


# --- import, export -----------------------------------------------------------------------------------------


class TimetableImportParams(msgspec.Struct, frozen=True, kw_only=True):
    path: str
    format: str = "auto"  # auto (by the file's ending and content), csv, xlsx or gtfs
    # A timetable the file changes. The file's directions and duties take the place of the stored ones, and
    # what the file does not speak of stays: other lines, a direction it has no table of, other day types,
    # and duties of other lines. A cell that cannot be read keeps its stored value, and a file that would
    # delete something because of one is refused. The ids, runs, stop ids and trainsets stay too. null makes
    # a new timetable
    id: str | None = None
    dry_run: bool = False  # reads and counts, and stores nothing


class SkippedRowDTO(msgspec.Struct, frozen=True, kw_only=True):
    sheet: str = ""  # the sheet of a workbook, or the file of a GTFS feed
    line: int  # from 1; 0 for the whole file
    column: int = 0  # from 1; 0 for the whole row
    kept: bool = False  # the timetable `id` keeps its value there
    key: str
    args: dict[str, str | int | float] = {}
    message: str


class PartChangesDTO(msgspec.Struct, frozen=True, kw_only=True):
    """What an import does to the lines, stops, trips or duties of a timetable, by their identity and not by
    their count: a trip that takes another number at the same times is changed."""

    added: int = 0
    changed: int = 0
    removed: int = 0
    removed_names: tuple[str, ...] = ()  # the numbers, or a stop's name, of the first 20 removed


class TimetableChangesDTO(msgspec.Struct, frozen=True, kw_only=True):
    lines: PartChangesDTO
    stops: PartChangesDTO
    trips: PartChangesDTO
    blocks: PartChangesDTO


class TimetableImportResult(msgspec.Struct, frozen=True, kw_only=True):
    id: str | None  # null for a dry run that would make a new timetable
    revision: int
    dry_run: bool = False
    from_export: bool = False  # `timetable.export` wrote the file, whatever changed in it since
    format: str  # csv, xlsx or gtfs
    name: str
    lines: int
    trips: int
    blocks: int
    changes: TimetableChangesDTO  # against the timetable `id`; a new one has only additions
    skipped: tuple[SkippedRowDTO, ...] = ()  # the first 500 rows and cells that were not read
    skipped_count: int = 0
    notes: tuple[MessageRef, ...] = ()  # what was read and changes nothing


class TimetableExportParams(msgspec.Struct, frozen=True, kw_only=True):
    id: str
    path: str  # absolute, ends in .csv, .xlsx, .pdf, or .zip for gtfs
    format: str  # csv, xlsx, gtfs or pdf
    form: str = "all"  # line, vehicle or all; a GTFS feed always holds both
    line_id: str | None = None  # null: every line
    day_type: str | None = None  # null: every day type
    language: str = "en"  # en or cs, of the labels in csv, xlsx and pdf
    overwrite: bool = False


class TimetableExportResult(msgspec.Struct, frozen=True, kw_only=True):
    path: str
    bytes: int
    format: str
    pages: int | None = None  # of a PDF
    warnings: tuple[str, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings`


TIMETABLE_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="timetable.list",
        summary="List the active variant's timetables with their day types and the counts of their parts.",
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=TimetableListResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="timetable.get",
        summary=(
            "A whole timetable: day types, lines with their stops and planned times, trips, and vehicle "
            "duties. A direction's `run` is the run it has now, with `run_id` null while there is none."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=TimetableIdParams,
        result=TimetableGetResult,
        errors=_ID_ERRORS,
    ),
    MethodSpec(
        name="timetable.set",
        summary=(
            "Store a whole timetable in the active variant: a new one, or in place of the timetable `id`. "
            "Refused with a key when it does not hold together, for example a trip of an unknown line. One "
            "history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=TimetableSetParams,
        result=TimetableRevisionResult,
        errors=_ID_ERRORS,
    ),
    MethodSpec(
        name="timetable.edit",
        summary=(
            "Change parts of a timetable: its name, day types or lines as a whole, and single trips and "
            "duties by id. The result is checked as a whole, and nothing changes when it is refused. One "
            "history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=TimetableEditParams,
        result=TimetableEditResult,
        errors=_ID_ERRORS,
    ),
    MethodSpec(
        name="timetable.delete",
        summary="Delete a timetable. One history entry; undo restores its row byte for byte.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=TimetableIdParams,
        result=TimetableRevisionResult,
        errors=_ID_ERRORS,
    ),
    MethodSpec(
        name="timetable.running_times",
        summary=(
            "The running time and the dwell of a run at each of its stops, in whole seconds rounded up along "
            "the run, to fill a line's planned times."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=RunningTimesParams,
        result=RunningTimesResult,
        errors=_ID_ERRORS,
    ),
    MethodSpec(
        name="timetable.generate",
        summary=(
            "Trips of one direction from a first to a last departure at an even headway, with numbers. They "
            "are returned and not stored."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=GenerateParams,
        result=GenerateResult,
        errors=_ID_ERRORS,
    ),
    MethodSpec(
        name="timetable.make_blocks",
        summary=(
            "Vehicle duties that cover every trip of a day type with the fewest vehicles: at each end stop "
            "the vehicle that came first leaves first, after the least layover. They are returned and not "
            "stored."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=MakeBlocksParams,
        result=MakeBlocksResult,
        errors=_ID_ERRORS,
    ),
    MethodSpec(
        name="timetable.check",
        summary=(
            "Check a timetable: trips faster than their run, times that go back, numbers used twice, duties "
            "that overlap or do not join, short layovers, trips in no duty and vehicles close to each other "
            "at an end stop; and for each day type the trips, vehicles, vehicle hours and kilometres."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=TimetableCheckParams,
        result=TimetableCheckResult,
        errors=_ID_ERRORS,
    ),
    MethodSpec(
        name="timetable.to_plan",
        summary=(
            "Make a service plan (`run_plan.list`) of a day type's trips that depart in a window, or replace "
            "one: trips of one run at an even headway become one repeated service. Trips whose direction has "
            "no run now are left out and named. One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ToPlanParams,
        result=ToPlanResult,
        errors=_ID_ERRORS,
    ),
    MethodSpec(
        name="timetable.import",
        summary=(
            "Read a timetable from a CSV file or an XLSX workbook in the layout of the exported tables, or "
            "from a GTFS feed, and store it as a new one or into the timetable `id`, whose other lines and "
            "day types stay. The answer counts what is added, changed and removed, and names each cell that "
            "could not be read; the timetable keeps its value there. `dry_run` answers without storing. One "
            "history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=TimetableImportParams,
        result=TimetableImportResult,
        errors=(*_ID_ERRORS, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="timetable.export",
        summary=(
            "Write a timetable as CSV, XLSX or PDF, in the form of a line timetable, of a vehicle timetable "
            "or both, or as a GTFS feed. `path` is absolute and outside the repository; an existing file is "
            "replaced only with `overwrite`. It changes nothing in the document."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=TimetableExportParams,
        result=TimetableExportResult,
        effects=("file_write",),
        errors=(*_ID_ERRORS, ErrorCode.BUSY),
    ),
)
"""The timetables (T-311): five commands and seven reads, one of which writes a file."""

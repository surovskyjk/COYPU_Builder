"""The keyed sentences of the reports (ADR 0019, T-213): the refusals and the warning of `report.export`.

Each key is a stable dotted name, its template holds the English, and its `{name}` fields are the named
arguments. A key is never reused for another meaning. The report's own labels are in `labels`, not here: a
message is answered in English with its key, and a label is written into a file in the report's language."""

from __future__ import annotations

from typing import Final

from coypu_kernel.extras import SYNC_COMMAND

MESSAGES: Final[dict[str, str]] = {
    "report.xlsx_unavailable": (
        f"XLSX output needs the optional openpyxl, which is not installed: run {SYNC_COMMAND}"
    ),
    "report.cannot_write": "cannot write {path}: {reason}",
    "report.bad_format": "the report format must be csv or xlsx, got '{format}'",
    "report.bad_language": "the report language must be en or cs, got '{language}'",
    "report.unknown_section": "'{section}' is not a report section; the sections are {sections}",
    "report.no_sections": "name at least one report section",
    "report.path_suffix": "the {format} report path must end in {expected}, got '{path}'",
    "report.target_is_folder": "{path} is a folder; give a file name ending in {expected}",
    "report.overwrite_refused": "{path} exists; set overwrite to replace it",
    "report.no_folder": "the folder of {path} does not exist or is not a folder",
    "report.no_quantities": (
        "the variant {variant} holds no computed quantities; compute the quantities first"
    ),
    "report.compare_needs_variant": "the comparison section needs a second variant to compare with",
    "report.stale": (
        "the quantities are of history position {position}, not of the current one {current}; the report's "
        "summary says so"
    ),
    # T-311: the timetable's files
    "timetable_file.bad_format": "the timetable's format is one of {formats}, got '{format}'",
    "timetable_file.bad_form": "the timetable's form is one of {forms}, got '{form}'",
    "timetable_file.unknown_kind": "{name} is none of CSV, XLSX and GTFS; choose the format",
    "timetable_file.too_large": "the file is larger than {limit} MB",
    "timetable_file.too_many_rows": "the file has more than {limit} rows",
    "timetable_file.too_many_columns": "a row of the file has more than {limit} cells",
    "timetable_file.unpacks_too_large": (
        "the file unpacks to more than {limit} MB, or to far more than its size, so it is not read"
    ),
    "timetable_file.not_an_archive": "the file is not a workbook or a feed: it is no ZIP archive",
    "timetable_file.encrypted": "the file is encrypted, so it cannot be read",
    "timetable_file.not_text": "the file is not a text in a known encoding",
    "timetable_file.not_readable": "the file cannot be read: {reason}",
    "timetable_file.nothing_read": "the file holds no timetable that could be read",
    "timetable_file.unknown_row": "'{text}': this row belongs to no table",
    "timetable_file.bad_time": "'{text}' is not a time",
    "timetable_file.bad_number": "'{text}' is not a number",
    "timetable_file.bad_span": "'{text}' is not a duration; write minutes and seconds, such as 0:02:30",
    "timetable_file.bad_trip_time": "trip {number}: '{text}' is not a time",
    "timetable_file.bad_trip_number": "'{text}' is not a trip number, which is a whole number",
    "timetable_file.no_trip_number": "there are times here but no trip number",
    "timetable_file.bad_day_type": "trip {number} runs on '{text}', which is no day type; there are {codes}",
    "timetable_file.bad_stop_name": "a stop has a name of 1 to {limit} characters",
    "timetable_file.bad_note": "a note is one line of at most {limit} characters",
    "timetable_file.bad_line_number": "a line has a number of 1 to {limit} characters",
    "timetable_file.bad_duty": (
        "a duty has a number of 1 to {limit} characters, and its name and note are one line each"
    ),
    "timetable_file.long_run": (
        "a running time of {text} is hours, minutes and seconds, far longer than the trips take; "
        "two minutes are 0:02:00"
    ),
    "timetable_file.long_dwell": (
        "a dwell of {text} is hours, minutes and seconds, which is long; half a minute is 0:00:30"
    ),
    "timetable_file.table_without_line": "the number of the table's line could not be read",
    "timetable_file.would_lose_trips": (
        "{place} could not be read, and without it the import would delete these trips: {names}. Nothing was "
        "changed: correct it in the file and import again"
    ),
    "timetable_file.would_lose_stops": (
        "{place} could not be read, and without it the import would delete these stops: {names}. Nothing was "
        "changed: correct it in the file and import again"
    ),
    "timetable_file.would_lose_duties": (
        "{place} could not be read, and without it the import would delete these duties: {names}. Nothing "
        "was changed: correct it in the file and import again"
    ),
    "timetable_file.would_leave_duty": (
        "{place} names no trip of the timetable, so these trips would lose their duty: {names}. Nothing was "
        "changed: correct it in the file and import again"
    ),
    "timetable_file.unused_times": (
        "these trips have another time in the vehicle timetable only, which changes nothing: {numbers}. "
        "Change it in the line timetable"
    ),
    "timetable_file.bad_stops": "the table has {count} stops; a direction has {low} to {high}",
    "timetable_file.third_direction": "line {line} has two directions already",
    "timetable_file.unknown_trip": "line {line} has no trip {number} left for this duty",
    "timetable_file.gtfs_missing": "the feed has no {name}",
    "timetable_file.gtfs_column": "{name} has no column {column}",
    "timetable_file.gtfs_unknown": "{name} names '{id}', which the feed does not hold",
    "timetable_file.gtfs_no_positions": (
        "{count} stops have no position, since their line has no run or no stations; a feed needs every one"
    ),
    "timetable_file.gtfs_calendar": (
        "the weekdays of the day types {codes} are not known; set them in the feed's calendar"
    ),
}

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
    "timetable_file.unknown_row": "'{text}' starts no known row",
    "timetable_file.bad_time": "'{text}' is not a time",
    "timetable_file.bad_number": "'{text}' is not a number",
    "timetable_file.bad_trip": "trip {number}: {reason}",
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

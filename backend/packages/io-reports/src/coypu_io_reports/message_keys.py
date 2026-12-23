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
}

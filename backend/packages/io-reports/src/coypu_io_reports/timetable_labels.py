"""The labels of the timetable's files (T-311): one keyed table per language, with identical keys.

The CSV and XLSX readers find their way in a file by these words, in either language, so no two keys that
start a row or head a column may share a word."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Final

from coypu_io_reports.labels import CZECH, ENGLISH

EN: Final[Mapping[str, str]] = {
    "line_timetable": "Line timetable",
    "vehicle_timetable": "Vehicle timetable",
    "page": "Page {page} of {pages}",
    # the first cell of a row
    "timetable": "Timetable",
    "day": "Day type",
    "line": "Line",
    "direction": "Direction",
    "stop": "Stop",
    "runs_on": "Runs on",
    "note": "Note",
    "duty": "Vehicle duty",
    "depot_out": "Out of the depot",
    "depot_in": "Back in the depot",
    # the columns of a line timetable
    "station": "Station (m)",
    "run": "Running time (min:s)",
    "dwell": "Dwell (min:s)",
    "timing_point": "Timing point",
    "side": "Arr./dep.",
    "arrives": "arr.",
    "departs": "dep.",
    # the columns of a vehicle timetable
    "trip": "Trip",
    "from": "From",
    "departure": "Departure",
    "to": "To",
    "arrival": "Arrival",
    "layover": "Layover (min:s)",
}

CS: Final[Mapping[str, str]] = {
    "line_timetable": "Linkový jízdní řád",
    "vehicle_timetable": "Vozový jízdní řád",
    "page": "Strana {page} z {pages}",
    "timetable": "Jízdní řád",
    "day": "Druh dne",
    "line": "Linka",
    "direction": "Směr",
    "stop": "Zastávka",
    "runs_on": "Jede",
    "note": "Poznámka",
    "duty": "Vozový výkon",
    "depot_out": "Výjezd z vozovny",
    "depot_in": "Zátah do vozovny",
    "station": "Staničení (m)",
    "run": "Jízdní doba (min:s)",
    "dwell": "Pobyt (min:s)",
    "timing_point": "Časový bod",
    "side": "Př./odj.",
    "arrives": "př.",
    "departs": "odj.",
    "trip": "Spoj",
    "from": "Z",
    "departure": "Odjezd",
    "to": "Do",
    "arrival": "Příjezd",
    "layover": "Obrat (min:s)",
}

TABLES: Final[Mapping[str, Mapping[str, str]]] = {ENGLISH: EN, CZECH: CS}
_UNIT = re.compile(r"\s*\([^)]*\)$")


def label(language: str, key: str, **args: object) -> str:
    text = TABLES[language][key]
    return text.format(**args) if args else text


def word(text: str) -> str:
    """A cell's text as the labels are compared: without its unit, a colon at its end, and case."""
    return _UNIT.sub("", text.strip()).rstrip(":").strip().casefold()


KEYS: Final[Mapping[str, str]] = {
    word(text): key
    for table in TABLES.values()
    for key, text in table.items()
    if key not in ("line_timetable", "vehicle_timetable", "page")
}
"""The key of each word a row or a column starts with, in either language."""

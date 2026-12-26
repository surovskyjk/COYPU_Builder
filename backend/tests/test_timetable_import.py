"""T-311, repair round: a workbook exported, changed by hand in a spreadsheet program and imported into the
open timetable loses nothing. What cannot be read keeps its stored value and is named with its place; an
import that would delete something because of such a cell is refused; and the answer counts what it did.
"""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from itertools import count
from pathlib import Path
from typing import Any

import pytest

from coypu_design.run_plan import PlanRun
from coypu_design.timetable import model
from coypu_design.timetable.model import Timetable
from coypu_design.timetable.resolved import Resolved
from coypu_document import timetable_rows
from coypu_io_reports import timetable_files as files
from coypu_io_reports import timetable_grid as grid
from coypu_io_reports import timetable_merge as merge
from coypu_io_reports.timetable_cells import clock_of, span_of
from coypu_io_reports.timetable_grid import Clock
from coypu_io_reports.timetable_reader import ReadTimetable
from coypu_kernel.messages import MessageError
from fixtures.synthetic.timetables import tram_line
from test_run_plans import _refusal, _state, _wire

STOPS = ["Mill", "Market", "Station", "School", "Woodside"]
RUN = PlanRun(
    run_id="r1", alignment_id="a", trainset_id="t", direction=1, tier=None, pattern=None, on_design=False
)
H = 3600


def _new_ids() -> Callable[[], str]:
    numbers = count(1)
    return lambda: f"new-{next(numbers)}"


def _stops(names: list[str], run_s: int = 120) -> list[dict[str, Any]]:
    last = len(names) - 1
    return [
        {"name": name, "run_s": run_s if at else 0, "dwell_s": 30 if 0 < at < last else 0}
        for at, name in enumerate(names)
    ]


def _trip(name: str, line: str, way: int, number: int, departure: int) -> dict[str, Any]:
    return {
        "id": name,
        "line_id": line,
        "direction": way,
        "number": number,
        "day_types": ["W"],
        "departure_s": departure,
    }


def _two_lines() -> Timetable:
    """Line 4 with five stops and line 7 with two, both ways, five trips and three duties. Line 4 has runs."""
    made = model.timetable_of(
        {
            "name": "City",
            "day_types": [{"code": "W", "name": "Working days"}, {"code": "Sa", "name": "Saturdays"}],
            "lines": [
                {
                    "id": "L4",
                    "number": "4",
                    "directions": [{"stops": _stops(STOPS)}, {"stops": _stops(STOPS[::-1])}],
                },
                {
                    "id": "L7",
                    "number": "7",
                    "directions": [
                        {"stops": _stops(["Depot", "Mill"])},
                        {"stops": _stops(["Mill", "Depot"])},
                    ],
                },
            ],
            "trips": [
                _trip("a", "L4", 0, 1, 6 * H),
                _trip("b", "L4", 0, 3, 6 * H + 600),
                _trip("c", "L4", 1, 2, 6 * H + 900),
                _trip("x", "L7", 0, 701, 7 * H),
                _trip("y", "L7", 1, 702, 7 * H + 600),
            ],
            "blocks": [
                {"id": "B1", "number": "1", "day_type": "W", "pull_out_s": 5 * H, "trips": ["a", "c"]},
                {"id": "B2", "number": "2", "day_type": "W", "trips": ["b"]},
                {"id": "B7", "number": "7", "day_type": "W", "trips": ["x", "y"], "note": "keep"},
            ],
        }
    )
    four = made.lines[0]
    ways = tuple(replace(way, run=RUN) for way in four.directions)
    return replace(made, lines=(replace(four, directions=ways), *made.lines[1:]))


STORED = _two_lines()
Change = Callable[[Any], None]


def _workbook(timetable: Timetable, change: Change = lambda book: None, **part: Any) -> bytes:
    from openpyxl import load_workbook

    asked = {"form": grid.ALL, "line_id": None, "day_type": None} | part
    book = load_workbook(io.BytesIO(files.xlsx_bytes(grid.sheets_of(timetable, language="en", **asked), "x")))
    change(book)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _cell(page: Any, first: str, column: int | str, table: int = 0) -> Any:
    """The cell of the row that starts with `first`, in a column or in that of the trip of the first table."""
    rows = [row for row in page.iter_rows() if row[0].value == first]
    if isinstance(column, str):
        heads = [row for row in page.iter_rows() if row[0].value == "Stop"][table]
        column = next(at for at, cell in enumerate(heads) if cell.value == int(column))
    return page.cell(row=rows[table][0].row, column=column + 1)


def _put(first: str, column: int | str, value: Any, sheet: str = "Line 4") -> Change:
    def change(book: Any) -> None:
        _cell(book[sheet], first, column).value = value

    return change


def _into(data: bytes, stored: Timetable = STORED) -> tuple[ReadTimetable, Timetable]:
    read = files.read_xlsx(data, stored)
    after = merge.merged(read, stored, "x", _new_ids())
    text = timetable_rows.timetable_text(after)
    assert timetable_rows.timetable_in(text) == after, "the project can read what was stored"
    return read, after


def _keys(read: ReadTimetable) -> list[tuple[str, str]]:
    return [(merge.cell_name(row), row.reason.key.split(".")[-1]) for row in read.skipped]


def _times(timetable: Timetable, name: str) -> list[int | None]:
    resolved = Resolved(timetable)
    return [None if at is None else at.departure_s for at in resolved.times(resolved.trips[name])]


# --- 1: numbers typed over times ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("typed", "seconds"),
    [(603, 6 * H + 180), (6.03, 6 * H + 180), (6, 6 * H), ("6;03", 6 * H + 180), ("603", 6 * H + 180)],
)
def test_a_number_typed_over_a_time_is_the_time_it_says(typed, seconds):
    read, after = _into(_workbook(STORED, _put("Market", "1", typed)))
    assert read.skipped == []
    assert _times(after, "a")[1] == seconds


def test_a_number_typed_into_a_cell_of_the_day_is_the_time_too():
    def change(book: Any) -> None:
        cell = _cell(book["Line 4"], "Mill", "1")
        cell.value, cell.number_format = 5.55, "h:mm"

    assert _times(_into(_workbook(STORED, change))[1], "a")[0] == 5 * H + 55 * 60


def test_a_time_after_midnight_in_a_cell_of_the_day_stays():
    def change(book: Any) -> None:
        cell = _cell(book["Line 4"], "Woodside", "1")
        cell.value, cell.number_format = 1 + 10 / 1440, "h:mm"

    assert _times(_into(_workbook(STORED, change))[1], "a")[-1] == 24 * H + 600


@pytest.mark.parametrize("days", [45_000, 675, 31.25 / 24, 99.99])
def test_a_number_that_says_no_time_is_refused(days):
    with pytest.raises(MessageError) as refused:
        clock_of(Clock(round(days * grid.DAY_S)))
    assert refused.value.key == "timetable_file.bad_time"


def test_a_time_out_of_the_day_is_never_stored():
    trip = STORED.trips[0]
    for wrong in (-1, model.MAX_TIME_S + 1, 54_432_000):
        times = tuple(model.TripTime(6 * H + at, 6 * H + at) for at in range(4))
        for bad in (
            replace(trip, times=(*times, model.TripTime(wrong, wrong))),
            replace(trip, times=None, departure_s=wrong),
        ):
            with pytest.raises(MessageError):
                model.whole(replace(STORED, trips=(bad, *STORED.trips[1:])))
        with pytest.raises(MessageError):
            model.whole(replace(STORED, blocks=(replace(STORED.blocks[0], pull_out_s=wrong),)))
    late = {"id": "z", "line_id": "L4", "number": 9, "day_types": ["W"], "departure_s": 54_432_000}
    with pytest.raises(MessageError) as refused:
        model.trip_of(late)
    assert "departure_s" not in refused.value.message and "15120:00" in refused.value.message


async def test_a_broken_timetable_is_named_and_the_others_still_work(tmp_path):
    wire, _design, _runs = await _wire(tmp_path)
    made = [(await wire.ok("timetable.set", {"timetable": tram_line()}))["id"] for _ in range(2)]
    project = wire.session.project
    row = project.design[made[0]]
    data = json.loads(row.data)
    data["trips"][0]["departure_s"] = 54_432_000
    project.design[made[0]] = replace(row, data=json.dumps(data))
    listed = {one["id"]: one for one in (await wire.ok("timetable.list", {}))["timetables"]}
    assert listed[made[0]]["name"] == "Harbour line"
    assert listed[made[0]]["problem"]["key"] == "timetable.bad_time"
    assert listed[made[1]]["problem"] is None and listed[made[1]]["trips"] == 220
    await wire.ok("timetable.edit", {"id": made[1], "name": "Good"})
    copy = timetable_rows.copy_timetable_row(project.design[made[0]], "copy", "other")
    assert copy.data == project.design[made[0]].data
    await wire.ok("timetable.delete", {"id": made[0]})
    assert [one["name"] for one in (await wire.ok("timetable.list", {}))["timetables"]] == ["Good"]


# --- 2 and 6: what the file does not speak of ---------------------------------------------------------------


@pytest.mark.parametrize("part", [{"line_id": "L4"}, {"form": grid.VEHICLE, "line_id": "L4"}, {}])
def test_one_line_exported_and_imported_leaves_the_duties_of_the_others(part):
    read, after = _into(_workbook(STORED, **part))
    assert read.skipped == [] and after == STORED


def test_a_duty_that_is_gone_from_the_file_goes_when_it_is_of_its_lines():
    def change(book: Any) -> None:
        page = book["Vehicle timetable"]
        first = next(row[0].row for row in page.iter_rows() if row[1].value == "2")
        page.delete_rows(first, 3)

    after = _into(_workbook(STORED, change, line_id="L4"))[1]
    assert [block.number for block in after.blocks] == ["1", "7"]
    assert merge.changes(STORED, after).blocks.removed == ("2",)


def test_a_table_of_one_direction_leaves_the_other():
    table = "Stop;2;4\n" + "\n".join(
        f"{name};6:{15 + 2 * at};6:{25 + 2 * at}" for at, name in enumerate(STOPS[::-1])
    )
    read = files.read_csv(table.encode(), STORED)
    after = merge.merged(read, STORED, "x", _new_ids())
    assert [line.number for line in after.lines] == ["4", "7"], "the line is known by its stops"
    assert [stop.name for stop in after.lines[0].directions[0].stops] == STOPS
    assert {trip.id for trip in after.trips} == {"a", "b", "c", "x", "y", "new-1"}
    assert {trip.number: trip.direction for trip in after.trips if trip.line_id == "L4"} == {
        1: 0,
        3: 0,
        2: 1,
        4: 1,
    }
    assert all(way.run for way in after.lines[0].directions) and after.blocks == STORED.blocks


# --- 3: durations -------------------------------------------------------------------------------------------


def test_a_number_typed_over_a_duration_is_minutes_and_for_a_dwell_seconds():
    read, after = _into(_workbook(STORED, _put("Station", 2, 3)))
    assert read.skipped == [] and after.lines[0].directions[0].stops[2].run_s == 180
    read, after = _into(_workbook(STORED, _put("Station", 3, 45)))
    assert read.skipped == [] and after.lines[0].directions[0].stops[2].dwell_s == 45
    assert (span_of("1.5"), span_of("1:30"), span_of("45", whole_s=1)) == (90, 90, 45)


@pytest.mark.parametrize(("column", "typed"), [(2, timedelta(hours=2)), (3, timedelta(minutes=30))])
def test_hours_typed_for_minutes_are_told_and_the_stored_time_stays(column, typed):
    read, after = _into(_workbook(STORED, _put("Station", column, typed)))
    assert _keys(read) == [("Line 4!" + "CD"[column - 2] + "8", "long_run" if column == 2 else "long_dwell")]
    assert read.skipped[0].kept and after == STORED


def test_a_long_running_time_that_the_trips_take_is_no_mistake():
    raw = model.timetable_data(STORED)
    raw["lines"][0]["directions"][0]["stops"][2]["run_s"] = 90 * 60
    far = model.timetable_of(raw)
    data = _workbook(far)
    assert _into(data, far)[1] == far
    fresh = merge.merged(files.read_xlsx(data), None, "x", _new_ids())
    assert fresh.lines[0].directions[0].stops[2].run_s == 90 * 60


def test_a_depot_time_typed_as_a_number_is_a_time():
    read, after = _into(_workbook(STORED, _put("Out of the depot", 1, 450, "Vehicle timetable")))
    assert read.skipped == [] and after.blocks[0].pull_out_s == 4 * H + 50 * 60
    read, after = _into(_workbook(STORED, _put("Out of the depot", 1, "early", "Vehicle timetable")))
    assert _keys(read) == [("Vehicle timetable!B2", "bad_time")]
    assert read.skipped[0].kept and after == STORED


# --- 4 and 5: what cannot be read ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "place", "key"),
    [
        (_put("Market", "1", "6;0x"), "Line 4!G7", "bad_trip_time"),
        (_put("Market", 2, "two"), "Line 4!C7", "bad_span"),
        (_put("Market", 1, "half"), "Line 4!B7", "bad_number"),
        (_put("Runs on", "1", "Weekends"), "Line 4!G5", "bad_day_type"),
        (_put("Runs on", "1", "Every other"), "Line 4!G5", "bad_day_type"),
    ],
)
def test_a_cell_that_cannot_be_read_keeps_the_stored_value(change, place, key):
    read, after = _into(_workbook(STORED, change))
    assert _keys(read) == [(place, key)] and read.skipped[0].kept
    assert after == STORED


@pytest.mark.parametrize(("typed", "codes"), [("w", ("W",)), ("SA w", ("W", "Sa"))])
def test_a_day_type_is_known_without_case(typed, codes):
    read, after = _into(_workbook(STORED, _put("Runs on", "1", typed)))
    assert read.skipped == [] and after.day_types == STORED.day_types
    assert next(trip for trip in after.trips if trip.id == "a").day_types == codes


def test_a_day_type_is_known_by_its_name():
    after = _into(_workbook(STORED, _put("Runs on", "3", "Saturdays"), form=grid.LINE))[1]
    assert next(trip for trip in after.trips if trip.id == "b").day_types == ("Sa",)


@pytest.mark.parametrize(
    ("change", "place", "names"),
    [
        (_put("Stop", "1", "1a"), "Line 4!G4", "1"),
        (_put("Stop", "1", None), "Line 4!G4", "1"),
        (_put("Market", 0, None), "Line 4!A7", "Market"),
    ],
)
def test_an_import_that_would_delete_because_of_a_cell_is_refused_with_its_place(change, place, names):
    with pytest.raises(MessageError) as refused:
        _into(_workbook(STORED, change))
    assert refused.value.key.startswith("timetable_file.would_lose_")
    assert refused.value.message_args == {"place": place, "names": names}


def test_a_duty_row_that_names_no_trip_does_not_take_the_trip_out_of_its_duty():
    def change(book: Any) -> None:
        page = book["Vehicle timetable"]
        next(row for row in page.iter_rows() if row[2].value == 1)[2].value = "1a"

    with pytest.raises(MessageError) as refused:
        _into(_workbook(STORED, change))
    assert refused.value.key == "timetable_file.would_leave_duty"
    assert refused.value.message_args == {"place": "Vehicle timetable!C4", "names": "1"}


def test_a_new_column_without_a_number_is_told():
    def change(book: Any) -> None:
        page = book["Line 4"]
        head = _cell(page, "Stop", "3")
        for at in range(5):
            page.cell(row=head.row + 2 + at, column=head.column + 1).value = f"8:{2 * at:02d}"

    read, after = _into(_workbook(STORED, change))
    assert _keys(read) == [("Line 4!I4", "no_trip_number")] and after == STORED


def test_a_blank_row_between_stops_or_trips_ends_nothing():
    def change(book: Any) -> None:
        page = book["Line 4"]
        page.insert_rows(_cell(page, "School", 0, 1).row)
        page.insert_rows(_cell(page, "Station", 0).row, 2)
        duty = book["Vehicle timetable"]
        duty.insert_rows(next(row[0].row for row in duty.iter_rows() if row[2].value == 2))

    read, after = _into(_workbook(STORED, change))
    assert read.skipped == [] and after == STORED


# --- 7: what an import did ----------------------------------------------------------------------------------


def test_the_changes_are_counted_by_identity():
    def change(book: Any) -> None:
        page = book["Line 4"]
        _cell(page, "Stop", "3").value = 5
        _cell(page, "Market", "1").value = "6:03"
        head = _cell(page, "Stop", "2", 1)
        for row in range(head.row, head.row + 7):
            page.cell(row=row, column=head.column).value = None

    found = merge.changes(STORED, _into(_workbook(STORED, change, form=grid.LINE))[1])
    assert (found.trips.added, found.trips.changed, found.trips.removed) == (0, 2, ("2",))
    assert (found.blocks.added, found.blocks.changed, found.blocks.removed) == (0, 1, ())
    assert found.stops == found.lines == merge.Count()
    whole = merge.changes(None, STORED)
    assert (whole.lines.added, whole.stops.added, whole.trips.added, whole.blocks.added) == (2, 14, 5, 3)


def test_a_stop_taken_out_is_counted():
    def change(book: Any) -> None:
        page = book["Line 4"]
        page.delete_rows(_cell(page, "Station", 0).row)

    after = _into(_workbook(STORED, change))[1]
    assert merge.changes(STORED, after).stops == merge.Count(0, 0, ("Station",))
    assert after.lines[0].directions[0].run == RUN, "the other stops are still the run's"


async def test_a_dry_run_counts_and_stores_nothing(tmp_path):
    wire, _design, _runs = await _wire(tmp_path)
    made = (await wire.ok("timetable.set", {"timetable": tram_line()}))["id"]
    path = str(tmp_path / "t.xlsx")
    await wire.ok("timetable.export", {"id": made, "path": path, "format": "xlsx"})
    extra = {"line_id": "line-1", "direction": 0, "number": 999, "day_types": ["W"], "departure_s": 36_000}
    await wire.ok("timetable.edit", {"id": made, "put_trips": [extra]})
    before = _state(wire)
    dry = await wire.ok("timetable.import", {"path": path, "id": made, "dry_run": True})
    assert _state(wire) == before
    assert dry["changes"]["trips"] == {"added": 0, "changed": 0, "removed": 1, "removed_names": ["999"]}
    assert (dry["id"], dry["dry_run"], dry["from_export"], dry["name"]) == (made, True, True, "Harbour line")
    done = await wire.ok("timetable.import", {"path": path, "id": made})
    assert done["changes"] == dry["changes"] and not done["dry_run"]
    assert _state(wire) != before
    new = await wire.ok("timetable.import", {"path": path, "dry_run": True})
    assert new["id"] is None and new["changes"]["trips"]["added"] == 220
    Path(tmp_path / "plain.csv").write_bytes(b"Stop;1\nA;6:00\nB;6:10\n")
    plain = await wire.ok("timetable.import", {"path": str(tmp_path / "plain.csv"), "dry_run": True})
    assert plain["from_export"] is False


async def test_a_refused_import_says_where_and_changes_nothing(tmp_path):
    wire, _design, _runs = await _wire(tmp_path)
    made = (await wire.ok("timetable.set", {"timetable": model.timetable_data(_plain_runs())}))["id"]
    path = tmp_path / "t.xlsx"
    path.write_bytes(_workbook(_plain_runs(), _put("Stop", "1", "1a")))
    before = _state(wire)
    error = await _refusal(wire, "timetable.import", {"path": str(path), "id": made})
    assert error.key == "timetable_file.would_lose_trips" and _state(wire) == before
    path.write_bytes(_workbook(_plain_runs(), _put("Market", "1", "late")))
    (row,) = (await wire.ok("timetable.import", {"path": str(path), "id": made}))["skipped"]
    assert (row["sheet"], row["line"], row["column"], row["kept"]) == ("Line 4", 7, 7, True)


def _plain_runs() -> Timetable:
    lines = tuple(
        replace(line, directions=tuple(replace(way, run=None) for way in line.directions))
        for line in STORED.lines
    )
    return replace(STORED, lines=lines)


# --- 8: the vehicle sheet and a stop's name -----------------------------------------------------------------


def test_a_time_changed_in_the_vehicle_timetable_alone_is_told():
    def change(book: Any) -> None:
        page = book["Vehicle timetable"]
        next(row for row in page.iter_rows() if row[2].value == 1)[4].value = "6:05"

    read, after = _into(_workbook(STORED, change))
    assert read.unused_times == [1] and after == STORED
    # a time changed in the line timetable, where it belongs, is no reason to tell
    read, after = _into(_workbook(STORED, _put("Mill", "1", "5:58")))
    assert read.unused_times == [] and after != STORED


def test_a_corrected_name_of_a_stop_keeps_the_runs_of_both_directions():
    def change(book: Any) -> None:
        for _direction in range(2):
            _cell(book["Line 4"], "Market", 0).value = "Market Square"

    after = _into(_workbook(STORED, change))[1]
    ways = after.lines[0].directions
    assert ways[0].stops[1].name == "Market Square" == ways[1].stops[3].name
    assert [way.run for way in ways] == [RUN, RUN]
    assert merge.changes(STORED, after).stops == merge.Count(changed=2)


def test_other_stops_do_not_keep_the_run():
    def change(book: Any) -> None:
        for at, name in enumerate(STOPS):
            _cell(book["Line 4"], name, 0, 0).value = f"Elsewhere {at}"

    ways = _into(_workbook(STORED, change))[1].lines[0].directions
    assert [way.run for way in ways] == [None, RUN]

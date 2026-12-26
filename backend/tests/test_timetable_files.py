"""T-311 A, criteria 1 and 2: a timetable exported and imported again is the same timetable in each format,
also with passed stops, faults and formulas in its texts; a table copied out of a spreadsheet reads; and a
hostile file is refused or made harmless.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from itertools import count
from pathlib import Path
from typing import Any

import pytest

from coypu_design.timetable import model
from coypu_document.canonical import dump
from coypu_io_drawings.grid_pdf import grid_pdf  # noqa: F401  (the PDF needs its extra)
from coypu_io_reports import timetable_files as files
from coypu_io_reports import timetable_grid as grid
from coypu_io_reports import timetable_gtfs as gtfs
from coypu_io_reports import timetable_reader as reader
from coypu_io_reports.timetable_cells import clock_of
from coypu_io_reports.timetable_labels import CS, EN, KEYS
from coypu_io_reports.timetable_merge import merged
from coypu_kernel import ids
from coypu_kernel.messages import MessageError
from coypu_server.inproc import InProcessError
from coypu_server.recipes.runner import run_recipe
from fixtures.synthetic.timetables import clock, tram_line, trip
from test_export_recipe import _session
from test_run_plans import _refusal, _state, _undone, _wire
from test_timetables import _with_run

FORMULA = re.compile(r"^[=+\-@\t\r]")


def _ids() -> Any:
    numbers = count(1)
    return lambda: f"new-{next(numbers)}"


def _hard_case() -> model.Timetable:
    """The tram line with what a table can lose: passed and unserved stops, longer stands, a time that goes
    back, notes, two day types in one trip, times past midnight, and texts that begin a formula."""
    raw = tram_line()
    at = clock("23:50")
    planned = model.planned_times(model.planned_offsets(model.timetable_of(raw).lines[0].directions[0]), at)
    times: list[Any] = [[time.arrival_s, time.departure_s] for time in planned]
    longer = [[a, d + 40] if index == 7 else [a, d] for index, (a, d) in enumerate(times)]
    passing = [None if index in (0, 5, 6, 23) else time for index, time in enumerate(times)]
    wrong = [[a + 90, d] if index == 4 else [a, d] for index, (a, d) in enumerate(times)]
    raw["trips"] += [
        trip(9001, 0, at, "W", times=longer, note="=1+1"),
        trip(9003, 0, at, "W", times=passing),
        trip(9005, 0, at, "W", times=wrong),
        trip(9007, 0, at, "W", id="both", day_types=["W", "+"], note='long, night; "last"'),
        # the number of a workday trip, on a Sunday
        trip(101, 0, clock("8:00"), "+", id="again"),
    ]
    raw["day_types"].append({"code": "+", "name": "-cmd|' /C calc'!A0"})
    raw["blocks"].append(
        {"id": "b+", "number": "N1", "day_type": "+", "trips": ["again", "both"], "note": "@SUM(A1)"}
    )
    raw["lines"][0]["directions"][0]["stops"][3]["name"] = "=HYPERLINK(1)"
    raw["lines"][0]["directions"][0]["stops"][4] |= {"name": "Note", "station": -12.5}
    raw["lines"].append(
        {
            "id": "line-2",
            "number": "N2",
            "mode": "trolleybus",
            "directions": [{"stops": [{"name": "A", "run_s": 0}, {"name": "A", "run_s": 90}]}],
        }
    )
    return model.timetable_of(raw)


def _written(timetable: model.Timetable, kind: str, language: str, **part: Any) -> bytes:
    if kind == "gtfs":
        return gtfs.gtfs_bytes(timetable, {}, year=2030, language=language)[0]
    asked = {"form": grid.ALL, "line_id": None, "day_type": None} | part
    sheets = grid.sheets_of(timetable, language=language, **asked)
    if kind == "csv":
        return files.csv_bytes(sheets, language)
    return files.xlsx_bytes(sheets, timetable.name)


def _read(data: bytes, kind: str, stored: model.Timetable | None = None) -> reader.ReadTimetable:
    if kind == "gtfs":
        return gtfs.read_gtfs(data)
    return (files.read_csv if kind == "csv" else files.read_xlsx)(data, stored)


def _plain(timetable: model.Timetable) -> dict[str, Any]:
    """The timetable with the ids by what they name, as a file without ids gives them."""
    data = model.timetable_data(timetable)
    lines = {line["id"]: line["number"] for line in data["lines"]}
    trips = {one["id"]: at for at, one in enumerate(data["trips"])}
    for one in data["lines"]:
        one["id"] = lines[one["id"]]
    for one in data["trips"]:
        one["id"], one["line_id"] = trips[one["id"]], lines[one["line_id"]]
    for at, one in enumerate(data["blocks"]):
        one["id"], one["trips"] = at, [trips[name] for name in one["trips"]]
    return data


# --- there and back -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("language", ["en", "cs"])
@pytest.mark.parametrize("kind", ["csv", "xlsx", "gtfs"])
@pytest.mark.parametrize("make", [lambda: model.timetable_of(tram_line()), _hard_case], ids=["line", "hard"])
def test_a_timetable_exported_and_imported_is_the_same(make, kind, language):
    timetable = make()
    data = _written(timetable, kind, language)
    assert _written(timetable, kind, language) == data, "equal timetables give equal bytes"
    read = _read(data, kind)
    assert read.skipped == []
    assert merged(read, timetable, "x", _ids()) == timetable, "into itself, ids and all"
    assert _plain(merged(read, None, "x", _ids())) == _plain(timetable), "as a new one"


def test_a_file_of_a_part_leaves_the_rest_as_it_was():
    timetable = _hard_case()
    for part in (
        {"form": grid.LINE},
        {"form": grid.VEHICLE},
        {"line_id": "line-1"},
        {"day_type": "W"},
        {"form": grid.VEHICLE, "day_type": "S"},
    ):
        read = _read(_written(timetable, "csv", "en", **part), "csv", timetable)
        assert read.skipped == [], part
        assert merged(read, timetable, "x", _ids()) == timetable, part


def test_a_changed_cell_comes_back_and_a_dropped_trip_leaves_its_duty():
    timetable = model.timetable_of(tram_line())
    text = _written(timetable, "csv", "en").decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    head = next(at for at, row in enumerate(rows) if row[:1] == ["Stop"])
    column = rows[head].index("103")
    rows[head + 2][column] = "4:40"
    gone = rows[head].index("105")
    rows = [
        row if not head <= at < head + 26 else row[:gone] + row[gone + 1 :] for at, row in enumerate(rows)
    ]
    stream = io.StringIO()
    csv.writer(stream).writerows(rows)
    read = _read(stream.getvalue().encode(), "csv")
    assert [row.reason.key for row in read.skipped] == ["timetable_file.unknown_trip"]
    after = merged(read, timetable, "x", _ids())
    (moved,) = [one for one in after.trips if one.id == "tW103"]
    assert moved.departure_s == clock("4:40") and moved.times is not None
    assert "tW105" not in {one.id for one in after.trips}
    assert len(after.trips) == 219 and all("tW105" not in block.trips for block in after.blocks)


def test_a_table_pasted_from_a_spreadsheet_is_a_timetable_of_one_line():
    table = "\n".join(
        [
            "Zastávka\t1\t3\t5\t7",
            "Přístav\t630\t6.45\t0700\t23:50",
            "Lom\t6:35\t|\t7:06\t23:56",
            "Sídliště\t6:42\t6:55\t7:13\t0:03",
        ]
    )
    for data in (table.encode("utf-8"), table.encode("cp1250"), table.encode("utf-16")):
        read = _read(data, "csv")
        assert read.skipped == []
        timetable = merged(read, None, "Pasted", _ids())
        (line,) = timetable.lines
        assert [stop.name for stop in line.directions[0].stops] == ["Přístav", "Lom", "Sídliště"]
        assert [stop.run_s for stop in line.directions[0].stops] == [0, 360, 420]
        assert [one.number for one in timetable.trips] == [1, 3, 5, 7]
        assert timetable.trips[1].times[1] is None and timetable.trips[0].departure_s == clock("6:30")
        assert timetable.trips[3].times is None or timetable.trips[3].times[2].arrival_s == clock("24:03")
        assert timetable.name == "Pasted"


@pytest.mark.parametrize(
    ("value", "seconds"),
    [
        ("6:30", 23_400),
        ("6.30", 23_400),
        ("06:30:15", 23_415),
        ("630", 23_400),
        ("0630", 23_400),
        (630, 23_400),
        (6.3, 23_400),
        (0.2708333333333333, 23_400),
        ("25:10", 90_600),
        ("|", None),
        ("-", None),
        ("", None),
        (None, None),
    ],
)
def test_the_times_a_cell_may_hold(value, seconds):
    assert clock_of(value) == seconds


@pytest.mark.parametrize("value", ["6:70", "31:00", "six", "=1", "6", "12345", "6:30:99", "٦:٣٠x"])
def test_a_wrong_time_is_refused(value):
    with pytest.raises(MessageError) as refused:
        clock_of(value)
    assert refused.value.key == "timetable_file.bad_time"


def test_what_cannot_be_read_is_named_with_its_line():
    text = "\n".join(
        [
            "Timetable,Mixed",
            "Day type,much too long a code",
            "Line,1,One",
            "Direction,1",
            "Stop,Station,1,2,3",
            "A,0,6:00,6:10,6:20",
            "B,half,6:05,6:15,6:25",
            "C,900,6:10,late,",
            "",
            "what is this",
            "Duty,4,,1",
            "Vehicle duty,4,,1",
            "Line,Direction,Trip",
            "1,,1",
            "1,,77",
        ]
    )
    read = _read(text.encode(), "csv")
    assert [(row.line, row.column, row.reason.key) for row in read.skipped] == [
        (2, 2, "timetable.bad_code"),
        (8, 4, "timetable_file.bad_trip_time"),
        (7, 2, "timetable_file.bad_number"),
        (10, 0, "timetable_file.unknown_row"),
        (11, 0, "timetable_file.unknown_row"),
        (15, 3, "timetable_file.unknown_trip"),
    ]
    assert [one.number for one in read.trips] == [1, 3], "a stop whose station is unreadable is still a stop"
    assert len(read.blocks) == 1 and len(read.blocks[0].trips) == 1


def test_the_labels_are_told_apart_in_both_languages():
    assert EN.keys() == CS.keys()
    assert set(KEYS.values()) == EN.keys() - {"line_timetable", "vehicle_timetable", "page"}


# --- GTFS ---------------------------------------------------------------------------------------------------


def _feed(tables: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in tables.items():
            archive.writestr(name, text)
    return buffer.getvalue()


def _foreign() -> dict[str, str]:
    """A feed another program wrote: one route, a full trip and a short one that turns back early."""
    return {
        "agency.txt": "agency_id,agency_name,agency_url,agency_timezone\n1,Town,https://example.org,UTC\n",
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\na,Port,1,2\nb,Hill,1,2\nc,Mine,1,2\nd,Mill,1,2\n",
        "routes.txt": "route_id,route_short_name,route_type\nr,5,900\n",
        "calendar.txt": "service_id\nweek-days\n",
        "trips.txt": (
            "route_id,service_id,trip_id,block_id\nr,week-days,x,v1\nr,week-days,y,v1\nq,week-days,z,\n"
        ),
        "stop_times.txt": (
            "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
            "x,06:00:00,06:00:00,a,10\nx,06:05:00,06:05:30,b,20\nx,06:12:00,06:12:00,d,40\n"
            "y,07:00:00,07:00:00,a,1\ny,07:07:00,07:07:00,c,3\ny,7:0:0,07:07:00,b,2\n"
        ),
    }


def test_a_feed_of_another_program_is_read():
    read = gtfs.read_gtfs(_feed(_foreign()))
    assert [(row.sheet, row.line, row.reason.key) for row in read.skipped] == [
        ("trips.txt", 4, "timetable_file.gtfs_unknown"),
        ("stop_times.txt", 7, "timetable_file.bad_time"),
    ]
    timetable = merged(read, None, "x", _ids())
    (line,) = timetable.lines
    assert (timetable.name, line.number, line.mode) == ("Town", "5", "light_rail_tram")
    names = [stop.name for stop in line.directions[0].stops]
    assert names.index("Port") < names.index("Hill") < names.index("Mill") and "Mine" in names
    assert [day.name for day in timetable.day_types] == ["week-days"], "a code has eight characters"
    assert len(timetable.trips) == 2 and len(timetable.blocks[0].trips) == 2


def test_a_feed_has_the_tables_the_format_asks_for_and_says_what_needs_a_look():
    timetable = model.timetable_of(tram_line())
    data, warnings = gtfs.gtfs_bytes(timetable, {("line-1", 0, 0): (50.0, 14.0)}, year=2030, language="en")
    assert [(one.key, one.message_args) for one in warnings] == [
        ("timetable_file.gtfs_no_positions", {"count": 23})
    ]
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        tables = {
            name: list(csv.DictReader(io.StringIO(archive.read(name).decode())))
            for name in archive.namelist()
        }
    needed = {"agency.txt", "stops.txt", "routes.txt", "trips.txt", "stop_times.txt", "calendar.txt"}
    assert needed <= tables.keys()
    assert len(tables["stops.txt"]) == 24 and tables["stops.txt"][0]["stop_lat"] == "50.0000000"
    assert len(tables["stop_times.txt"]) == 220 * 24
    assert tables["routes.txt"][0]["route_type"] == "0"
    assert {row["block_id"] for row in tables["trips.txt"]} == {block.id for block in timetable.blocks}
    (work, saturday) = tables["calendar.txt"]
    assert (work["service_id"], work["friday"], work["saturday"]) == ("W", "1", "0")
    assert (saturday["service_id"], saturday["friday"], saturday["saturday"]) == ("S", "0", "1")
    odd = tram_line()
    odd["day_types"].append({"code": "H1", "name": "Holidays"})
    _data, warnings = gtfs.gtfs_bytes(model.timetable_of(odd), {}, year=2030, language="en")
    assert warnings[-1].message_args == {"codes": "H1"}


# --- hostile files ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("language", ["en", "cs"])
def test_no_exported_cell_begins_a_formula(language):
    from openpyxl import load_workbook

    timetable = _hard_case()
    text = _written(timetable, "csv", language).decode("utf-8-sig")
    cells = [cell for row in csv.reader(io.StringIO(text), delimiter=files._separator(text)) for cell in row]
    assert [cell for cell in cells if FORMULA.match(cell)] == ["-12.5" if language == "en" else "-12,5"]
    assert "'=HYPERLINK(1)" in cells and "'+" in cells and "'@SUM(A1)" in cells
    workbook = load_workbook(io.BytesIO(_written(timetable, "xlsx", language)))
    kinds = {cell.data_type for page in workbook for row in page.iter_rows() for cell in row}
    assert "f" not in kinds
    with zipfile.ZipFile(io.BytesIO(_written(timetable, "gtfs", language))) as feed:
        for name in feed.namelist():
            rows = csv.reader(io.StringIO(feed.read(name).decode()))
            found = [cell for row in rows for cell in row if FORMULA.match(cell)]
            assert found in ([], ["-12.5"]), name


def test_a_formula_in_a_workbook_is_not_run():
    from openpyxl import Workbook

    workbook = Workbook()
    page = workbook.active
    for row in (["Stop", 1], ["A", "=1/4"], ["B", 0.26]):
        page.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    read = files.read_xlsx(buffer.getvalue())
    assert [row.reason.key for row in read.skipped] == ["timetable.trip_too_short"], "it has no stored value"


@pytest.mark.parametrize(
    ("data", "kind", "key"),
    [
        (lambda: _feed({"stops.txt": "0" * 300_000_000}), "gtfs", "unpacks_too_large"),
        (lambda: _feed({"xl/worksheets/sheet1.xml": " " * 5_000_000}), "xlsx", "unpacks_too_large"),
        (lambda: _feed({f"{at}.txt": "" for at in range(2_001)}), "gtfs", "unpacks_too_large"),
        (lambda: b"PK\x03\x04 and no more", "xlsx", "not_an_archive"),
        (lambda: _feed({"a.txt": "b"}), "xlsx", "not_readable"),
        (lambda: _feed({"stops.txt": "stop_id\n"}), "gtfs", "gtfs_missing"),
        (lambda: _feed(_foreign() | {"stops.txt": "stop_name\nPort\n"}), "gtfs", "gtfs_column"),
        (lambda: b"a,b\n" * 1_000_000, "csv", "too_many_rows"),
        (lambda: b"," * 100_000, "csv", "too_many_columns"),
        (lambda: b"a\x00b", "csv", "not_text"),
        (lambda: b"x" * (files.MAX_BYTES + 1), "csv", "too_large"),
        (lambda: b'"' + b"x" * 1_000_000, "csv", "not_readable"),
    ],
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_a_hostile_file_is_refused(data, kind, key):
    with pytest.raises(MessageError) as refused:
        _read(data(), kind)
    assert refused.value.key == f"timetable_file.{key}"


def test_entities_and_a_wrong_dimension_in_a_workbook_do_no_harm():
    from openpyxl import Workbook

    workbook = Workbook()
    for row in (["Stop", 1], ["A", "6:00"], ["B", "6:10"]):
        workbook.active.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    names = "".join(f'<!ENTITY a{at} "{f"&a{at - 1};" * 10}">' for at in range(1, 10))
    doctype = f'<!DOCTYPE x [<!ENTITY a0 "0123456789">{names}]><worksheet'

    def changed(old: str, new: str) -> bytes:
        with zipfile.ZipFile(buffer) as archive:
            tables = {name: archive.read(name).decode() for name in archive.namelist()}
        page = "xl/worksheets/sheet1.xml"
        assert old in tables[page]
        return _feed(tables | {page: tables[page].replace(old, new, 1)})

    entity = changed("<worksheet", doctype)
    with pytest.raises(MessageError) as refused:
        files.read_xlsx(entity)
    assert refused.value.key == "timetable_file.not_readable"
    assert len(files.read_xlsx(changed('ref="A1:B3"', 'ref="A1:XFD1048576"')).trips) == 1


def test_a_path_in_an_archive_is_never_followed(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    tables = {f"../../{name}": text for name, text in _foreign().items()} | {"/tmp/evil.txt": "x"}
    assert len(gtfs.read_gtfs(_feed(tables)).trips) == 2
    assert list(tmp_path.iterdir()) == []


# --- the methods --------------------------------------------------------------------------------------------


async def _line(tmp_path: Any) -> tuple[Any, str]:
    wire, _design, _runs = await _wire(tmp_path)
    return wire, (await wire.ok("timetable.set", {"timetable": tram_line()}))["id"]


async def test_the_files_go_out_and_come_back_through_the_wire(tmp_path):
    wire, made = await _line(tmp_path)
    got = (await wire.ok("timetable.get", {"id": made}))["timetable"]
    for kind, name in (("csv", "t.csv"), ("xlsx", "t.xlsx"), ("gtfs", "t.zip")):
        ask = {"id": made, "path": str(tmp_path / name), "format": kind, "language": "cs"}
        before = _state(wire)
        out = await wire.ok("timetable.export", ask)
        assert _state(wire) == before and out["bytes"] == (tmp_path / name).stat().st_size
        assert [ref["key"] for ref in out["warning_refs"]] == (
            ["timetable_file.gtfs_no_positions"] if kind == "gtfs" else []
        )
        assert (await _refusal(wire, "timetable.export", ask)).key == "report.overwrite_refused"
        await wire.ok("timetable.edit", {"id": made, "drop_trips": [got["trips"][0]["id"]]})
        reply = await _undone(wire, "timetable.import", {"path": ask["path"], "id": made})
        assert (reply["format"], reply["trips"], reply["blocks"]) == (kind, 220, 11)
        assert (reply["skipped"], reply["skipped_count"]) == ([], 0)
        after = (await wire.ok("timetable.get", {"id": made}))["timetable"]
        new = {one["number"]: one["id"] for one in after["trips"] if one["id"] not in _ids_of(got)}
        assert len(new) == 1, "every trip but the dropped one keeps its id"
        await wire.ok("timetable.set", {"id": made, "timetable": got})
    reply = await wire.ok("timetable.import", {"path": str(tmp_path / "t.csv")})
    assert reply["id"] != made and reply["name"] == "Harbour line"
    params = [entry["label"] for entry in (await wire.ok("history.list", {}))["entries"]]
    assert "Import a timetable" in params


def _ids_of(timetable: dict[str, Any]) -> set[str]:
    return {one["id"] for one in timetable["trips"]}


async def test_the_pdf_holds_both_forms(tmp_path):
    wire, made = await _line(tmp_path)
    ask = {"id": made, "format": "pdf", "path": str(tmp_path / "all.pdf"), "language": "cs"}
    whole = await wire.ok("timetable.export", ask)
    assert whole["pages"] > 10 and (tmp_path / "all.pdf").read_bytes().startswith(b"%PDF")
    pages = {}
    for form in ("line", "vehicle"):
        path = str(tmp_path / f"{form}.pdf")
        part = {"form": form, "path": path, "day_type": "S", "line_id": "line-1"}
        pages[form] = (await wire.ok("timetable.export", ask | part))["pages"]
    # 40 trips each way are three tables of up to 16 trips, one a page; four duties of 20 trips, one a page
    assert pages == {"line": 6, "vehicle": 4}


async def test_the_exports_and_imports_refuse_with_keys(tmp_path):
    wire, made = await _line(tmp_path)
    good = {"id": made, "path": str(tmp_path / "t.csv"), "format": "csv"}
    for change, key in (
        ({"format": "doc"}, "timetable_file.bad_format"),
        ({"form": "both"}, "timetable_file.bad_form"),
        ({"language": "xx"}, "report.bad_language"),
        ({"path": str(tmp_path / "t.txt")}, "report.path_suffix"),
        ({"path": str(tmp_path / "gone" / "t.csv")}, "report.no_folder"),
        ({"path": "t.csv"}, "output.path_not_absolute"),
        ({"line_id": "gone"}, "timetable.unknown_line"),
        ({"day_type": "Z"}, "timetable.no_day_type"),
        ({"id": "gone"}, "timetable.unknown"),
    ):
        assert (await _refusal(wire, "timetable.export", good | change)).key == key
    (tmp_path / "empty.csv").write_bytes(b"\n\n")
    (tmp_path / "odd.doc").write_bytes(b"x")
    before = _state(wire)
    for params, key in (
        ({"path": str(tmp_path / "empty.csv")}, "timetable_file.nothing_read"),
        ({"path": str(tmp_path / "odd.doc")}, "timetable_file.unknown_kind"),
        ({"path": str(tmp_path / "odd.doc"), "format": "pdf"}, "timetable_file.bad_format"),
        ({"path": str(tmp_path / "odd.doc"), "format": "gtfs"}, "timetable_file.not_an_archive"),
        ({"path": str(tmp_path / "gone.csv")}, "file.not_found"),
        ({"path": str(tmp_path / "empty.csv"), "id": "gone"}, "timetable.unknown"),
    ):
        assert (await _refusal(wire, "timetable.import", params)).key == key
    assert _state(wire) == before


async def test_a_line_keeps_its_run_through_a_spreadsheet_and_its_stops_have_positions(tmp_path):
    wire, made, _run, calls = await _with_run(tmp_path)
    ask = {"id": made, "line_id": "k", "day_types": ["W"], "first_s": 25_200, "last_s": 28_800}
    trips = (await wire.ok("timetable.generate", ask | {"headway_s": 1200}))["trips"]
    await wire.ok("timetable.edit", {"id": made, "put_trips": trips})
    path = str(tmp_path / "local.xlsx")
    await wire.ok("timetable.export", {"id": made, "path": path, "format": "xlsx"})
    before = _state(wire)
    await wire.ok("timetable.import", {"id": made, "path": path})
    assert _state(wire) == before, "the same timetable, and still with its run"
    feed = str(tmp_path / "local.zip")
    out = await wire.ok("timetable.export", {"id": made, "path": feed, "format": "gtfs"})
    assert out["warnings"] == []
    with zipfile.ZipFile(feed) as archive:
        stops = list(csv.DictReader(io.StringIO(archive.read("stops.txt").decode())))
    assert len(stops) == len(calls)
    assert all(50.1 < float(stop["stop_lat"]) < 50.4 for stop in stops)
    assert all(14.2 < float(stop["stop_lon"]) < 14.6 for stop in stops)


def test_a_history_with_timetables_is_a_recipe_unless_one_was_imported(tmp_path):
    seed = "timetable-recipe"
    recipe = str(tmp_path / "recipe" / "r.yaml")
    raw = tram_line()
    raw["trips"], raw["blocks"] = raw["trips"][:4], []
    with _session(ids.seeded_source(seed)) as session:
        made = session.call("timetable.set", {"timetable": raw})["id"]
        block = {"number": "1", "day_type": "W", "trips": [raw["trips"][0]["id"]]}
        session.call("timetable.edit", {"id": made, "put_blocks": [block], "drop_trips": ["tW103"]})
        session.save_as(str(tmp_path / "app.coypub"))
        reply = session.call("history.export_recipe", {"path": recipe})
        assert (reply["entries"], reply["literal_ids"]) == (2, 0)
        path = str(tmp_path / "t.csv")
        session.call("timetable.export", {"id": made, "path": path, "format": "csv"})
        session.call("timetable.import", {"path": path})
        with pytest.raises(InProcessError) as refused:
            session.call("history.export_recipe", {"path": recipe, "overwrite": True})
    assert refused.value.key == "recipe.file_unavailable"
    assert refused.value.message_args == {"seq": 3, "method": "timetable.import"}
    run_recipe(Path(recipe), tmp_path / "built.coypub", seed=seed)
    assert dump(tmp_path / "built.coypub") == dump(tmp_path / "app.coypub")

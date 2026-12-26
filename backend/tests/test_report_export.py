"""T-213 (ADR 0027 §8, contracts 5 and 6, criteria 1, 3, 4, 5 and 6): `report.export`, run in process and over
a connection, and the CLI's `report`.

On Kralupy's design with the example list, every number of the `quantities` and `estimate` sections is what
`quantities.get` and `estimate.get` answer for the same grouping: a float by its `repr`, money as the same
text. The write rules of ADR 0010 refuse a relative path, a wrong extension, an existing file without
`overwrite` and a path whose folder is a file, each with its key; `overwrite` replaces the file. A cancel
leaves no file and no temporary file. A stale result is written with a line saying so and answered with a
warning. The report's date comes from the document clock, so two exports of one state at one date are
byte-identical. The XLSX of the default sections and the records on the scenario-sized model is within 5 s.
Every subprocess and every connection has a deadline.
"""

from __future__ import annotations

import asyncio
import io
import json
import re
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from websockets.asyncio.client import connect

from coypu_document import coypub
from coypu_io_reports import files as report_files
from coypu_io_reports import xlsx_writer
from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import decode_frame, encode_frame
from coypu_protocol.messages import Envelope, ErrorCode
from coypu_server.app import serve
from coypu_server.inproc import InProcessError, InProcessSession
from coypu_server.recipes.exports import EXPORTS, options_of
from quantity_support import build_kralupy
from test_reports_csv import parse_report, parse_section
from timing_budget import assert_within_budget, measuring

BACKEND = Path(__file__).resolve().parents[1]
HELLO = {"client": "pytest", "client_version": "0"}
DEADLINE_S = 300
HANG_S = 60.0  # a hang guard, unscaled
BUDGET_MS = 5000.0
BUDGET_SAMPLES = 3
GROUPINGS = (["track", "code"], ["wbs", "status"], [])
CLOCK = datetime(2026, 12, 16, 9, 30, tzinfo=UTC)


def _builtin_hash(session: InProcessSession) -> str:
    return session.call("pricelist.list", {})["builtin"][0]["hash"]


@pytest.fixture
def session():
    opened = InProcessSession()
    opened.new_project(crs="EPSG:5514")
    opened.call("pricelist.set_active", {"hash": _builtin_hash(opened)})
    opened.call("quantities.compute", {"job_id": "q"})
    yield opened
    opened.close()


@pytest.fixture(scope="module")
def kralupy(tmp_path_factory):
    model = build_kralupy(tmp_path_factory.mktemp("report_kralupy"))
    model.call("pricelist.set_active", {"hash": _builtin_hash(model.session)})
    model.call("quantities.compute", {"job_id": "q-kralupy"})
    yield model
    model.close()


def _refused(session: InProcessSession, params: dict[str, Any], code: str, key: str) -> InProcessError:
    with pytest.raises(InProcessError) as refused:
        session.call("report.export", params)
    assert (refused.value.code, refused.value.key) == (code, key), refused.value
    return refused.value


def _rows(table: list[list[str]]) -> list[list[str]]:
    return table[1:]


# --- criterion 1: the same numbers everywhere ------------------------------------------------------------


@pytest.mark.parametrize("group_by", GROUPINGS)
def test_on_kralupy_every_number_is_what_quantities_get_and_estimate_get_answer(kralupy, tmp_path, group_by):
    out = tmp_path / "kralupy.csv"
    reply = kralupy.call(
        "report.export", {"path": str(out), "format": "csv", "group_by": group_by, "overwrite": False}
    )
    assert reply["sections"] == ["quantities", "estimate"] and reply["stale"] is False
    parsed = parse_report(out.read_bytes())
    got = kralupy.call("quantities.get", {"group_by": group_by})
    units = {"length": "m", "area": "m2", "volume": "m3", "mass": "kg", "count": "pcs"}
    groups, total = parsed["quantities"]
    expected = [
        [
            *part["labels"],
            item["code"],
            item["dimension"],
            units[item["dimension"]],
            repr(item["value"]),
            str(item["count"]),
        ]
        for part in got["groups"]
        for item in part["sums"]
    ]
    assert _rows(groups) == expected
    assert len(expected) > 10
    assert _rows(total) == [
        [item["code"], item["dimension"], units[item["dimension"]], repr(item["value"]), str(item["count"])]
        for item in got["total"]
    ]
    priced = kralupy.call("estimate.get", {"group_by": group_by})
    lines, subtotals, adjustments, totals, counts = parsed["estimate"]
    currency = priced["currency"]
    assert _rows(lines) == [
        [
            *line["labels"],
            line["code"],
            line["name"],
            line["unit"],
            line["quantity"],
            line["unit_price"],
            line["amount"],
            currency,
            str(line["count"]),
        ]
        for line in priced["lines"]
    ]
    assert _rows(subtotals) == [[*item["labels"], item["amount"], currency] for item in priced["subtotals"]]
    assert _rows(adjustments) == [
        [
            item["code"],
            item["name"],
            item["percent"],
            item["applies_to"],
            item["base"],
            item["amount"],
            currency,
        ]
        for item in priced["adjustments"]
    ]
    grouping = ", ".join(group_by) or "none"
    assert [row[1:] for row in _rows(totals)] == [
        [grouping, priced["priced_total"], currency],
        [grouping, priced["total"], currency],
    ]
    unpriced = [row for row in _rows(counts) if row[0] == "unpriced"]
    assert [[row[1], row[2]] for row in unpriced] == [
        [item["status"], str(item["count"])] for item in priced["unpriced_counts"]
    ]


def test_on_kralupy_the_xlsx_numbers_are_the_methods_numbers(kralupy, tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    out = tmp_path / "kralupy.xlsx"
    kralupy.call("report.export", {"path": str(out), "format": "xlsx", "group_by": ["track", "code"]})
    workbook = openpyxl.load_workbook(out)
    got = kralupy.call("quantities.get", {"group_by": ["track", "code"]})
    values = [
        row[5]
        for row in workbook["quantities"].iter_rows(min_row=2, values_only=True)
        if row[5] is not None and not isinstance(row[5], str)
    ]
    expected = [item["value"] for part in got["groups"] for item in part["sums"]]
    assert values[: len(expected)] == expected
    priced = kralupy.call("estimate.get", {"group_by": ["track", "code"]})
    amounts = [
        row[7]
        for row in workbook["estimate"].iter_rows(
            min_row=2, max_row=1 + len(priced["lines"]), values_only=True
        )
    ]
    assert [format(value, f".{priced['decimals']}f") for value in amounts] == [
        line["amount"] for line in priced["lines"]
    ]


# --- criterion 4: the write rules ------------------------------------------------------------------------


def test_a_relative_path_a_wrong_extension_and_a_folder_that_is_a_file_are_refused(session, tmp_path):
    _refused(session, {"path": "report.xlsx", "format": "xlsx"}, "E_BAD_PARAMS", "output.path_not_absolute")
    for name, report_format in (("report.exe", "xlsx"), ("report.exe", "csv"), ("report.csv", "xlsx")):
        refused = _refused(
            session,
            {"path": str(tmp_path / name), "format": report_format},
            "E_BAD_PARAMS",
            "report.path_suffix",
        )
        assert refused.message_args["format"] == report_format
    blocker = tmp_path / "blocker.txt"
    blocker.write_bytes(b"a file, not a folder")
    _refused(
        session, {"path": str(blocker / "report.xlsx"), "format": "xlsx"}, "E_BAD_PARAMS", "report.no_folder"
    )
    _refused(
        session,
        {"path": str(tmp_path / "none" / "report.csv"), "format": "csv"},
        "E_BAD_PARAMS",
        "report.no_folder",
    )
    (tmp_path / "folder.xlsx").mkdir()
    _refused(
        session,
        {"path": str(tmp_path / "folder.xlsx"), "format": "xlsx"},
        "E_BAD_PARAMS",
        "report.target_is_folder",
    )
    assert sorted(path.name for path in tmp_path.iterdir()) == ["blocker.txt", "folder.xlsx"]


def test_an_existing_file_is_kept_without_overwrite_and_replaced_with_it(session, tmp_path):
    out = tmp_path / "report.csv"
    out.write_bytes(b"an older report")
    refused = _refused(
        session, {"path": str(out), "format": "csv"}, "E_BAD_PARAMS", "report.overwrite_refused"
    )
    assert refused.message_args == {"path": str(out)}
    assert out.read_bytes() == b"an older report"
    reply = session.call("report.export", {"path": str(out), "format": "csv", "overwrite": True})
    assert out.read_bytes().startswith(b"\xef\xbb\xbf# quantities\r\n")
    assert reply["files"] == [{"path": str(out), "bytes": out.stat().st_size, "section": None}]
    assert sorted(path.name for path in tmp_path.iterdir()) == ["report.csv"]


def test_a_folder_gets_one_file_per_section_and_keeps_an_existing_one(session, tmp_path):
    reply = session.call(
        "report.export", {"path": str(tmp_path), "format": "csv", "sections": ["estimate", "summary"]}
    )
    names = ["Untitled_summary.csv", "Untitled_estimate.csv"]
    assert [Path(item["path"]).name for item in reply["files"]] == names
    assert [item["section"] for item in reply["files"]] == ["summary", "estimate"]
    for item in reply["files"]:
        assert Path(item["path"]).stat().st_size == item["bytes"]
    assert parse_section((tmp_path / names[0]).read_bytes())[0][0] == ["Item", "Value", "Unit"]
    before = (tmp_path / names[1]).read_bytes()
    _refused(
        session,
        {"path": str(tmp_path), "format": "csv", "sections": ["estimate"]},
        "E_BAD_PARAMS",
        "report.overwrite_refused",
    )
    assert (tmp_path / names[1]).read_bytes() == before
    assert sorted(path.name for path in tmp_path.iterdir()) == sorted(names)


def test_the_request_is_checked_before_anything_is_written(session, tmp_path, monkeypatch):
    target = str(tmp_path / "report.xlsx")
    _refused(session, {"path": target, "format": "pdf"}, "E_BAD_PARAMS", "report.bad_format")
    _refused(
        session, {"path": target, "format": "xlsx", "language": "de"}, "E_BAD_PARAMS", "report.bad_language"
    )
    refused = _refused(
        session,
        {"path": target, "format": "xlsx", "sections": ["charts"]},
        "E_BAD_PARAMS",
        "report.unknown_section",
    )
    assert refused.message_args["section"] == "charts"
    _refused(
        session, {"path": target, "format": "xlsx", "sections": []}, "E_BAD_PARAMS", "report.no_sections"
    )
    _refused(
        session,
        {"path": target, "format": "xlsx", "sections": ["compare"]},
        "E_BAD_PARAMS",
        "report.compare_needs_variant",
    )
    _refused(
        session,
        {"path": target, "format": "xlsx", "group_by": ["colour"]},
        "E_BAD_PARAMS",
        "quantities.unknown_key",
    )
    monkeypatch.setattr(xlsx_writer, "xlsx_available", lambda: False)
    _refused(session, {"path": target, "format": "xlsx"}, "E_BAD_PARAMS", "report.xlsx_unavailable")
    assert list(tmp_path.iterdir()) == []


def test_a_variant_with_no_quantities_and_a_project_with_no_list_are_refused(tmp_path):
    fresh = InProcessSession()
    try:
        fresh.new_project(crs="EPSG:5514")
        target = str(tmp_path / "report.csv")
        refused = _refused(fresh, {"path": target, "format": "csv"}, "E_NOT_FOUND", "report.no_quantities")
        assert refused.message_args == {"variant": fresh.project.active_variant_id()}
        fresh.call("quantities.compute", {"job_id": "q"})
        _refused(fresh, {"path": target, "format": "csv"}, "E_NOT_FOUND", "pricelist.none_active")
        reply = fresh.call(
            "report.export", {"path": target, "format": "csv", "sections": ["summary", "quantities"]}
        )
        assert [item["section"] for item in reply["files"]] == [None]
    finally:
        fresh.close()


def test_write_all_discards_its_temporaries_when_the_checkpoint_raises(tmp_path):
    calls = []

    class Stop(Exception):
        pass

    def checkpoint() -> None:
        calls.append(len(list(tmp_path.iterdir())))
        if len(calls) == 3:  # after both files are staged, before the renames
            raise Stop

    files = [(tmp_path / "a.csv", b"a"), (tmp_path / "b.csv", b"b")]
    with pytest.raises(Stop):
        report_files.write_all(files, checkpoint)
    assert calls == [0, 1, 2]
    assert list(tmp_path.iterdir()) == []
    assert report_files.write_all(files, lambda: None) == (tmp_path / "a.csv", tmp_path / "b.csv")
    assert sorted(path.name for path in tmp_path.iterdir()) == ["a.csv", "b.csv"]


# --- stale results, the clock and the language -----------------------------------------------------------


def test_a_stale_result_is_written_with_a_line_and_answered_with_a_warning(session, tmp_path):
    session.call("variant.create", {"name": "later"})  # a history entry: the result is now stale
    out = tmp_path / "stale.csv"
    reply = session.call("report.export", {"path": str(out), "format": "csv", "sections": ["summary"]})
    assert reply["stale"] is True
    (ref,) = reply["warning_refs"]
    assert ref["key"] == "report.stale" and ref["args"]["position"] == reply["history_position"]
    assert reply["warnings"] == [ref["message"]]
    captions = {row[0]: row[1] for row in parse_report(out.read_bytes())["summary"][0]}
    assert captions["Stale"].startswith("The quantities are of an earlier history position")
    session.call("quantities.compute", {"job_id": "q-again"})
    fresh = session.call(
        "report.export", {"path": str(out), "format": "csv", "sections": ["summary"], "overwrite": True}
    )
    assert fresh["stale"] is False and fresh["warning_refs"] == []
    assert "Stale" not in {row[0] for row in parse_report(out.read_bytes())["summary"][0]}


def test_one_state_and_one_date_give_byte_identical_files_and_another_date_only_its_cell(session, tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    params = {"format": "xlsx", "sections": ["summary", "quantities", "estimate", "records"]}
    with coypub.use_clock(lambda: CLOCK):
        session.call("report.export", {**params, "path": str(tmp_path / "first.xlsx")})
        session.call("report.export", {**params, "path": str(tmp_path / "second.xlsx")})
        session.call("report.export", {**params, "format": "csv", "path": str(tmp_path / "first.csv")})
        session.call("report.export", {**params, "format": "csv", "path": str(tmp_path / "second.csv")})
    with coypub.use_clock(lambda: datetime(2027, 3, 1, tzinfo=UTC)):
        session.call("report.export", {**params, "path": str(tmp_path / "later.xlsx")})
    assert (tmp_path / "first.xlsx").read_bytes() == (tmp_path / "second.xlsx").read_bytes()
    assert (tmp_path / "first.csv").read_bytes() == (tmp_path / "second.csv").read_bytes()
    first = openpyxl.load_workbook(tmp_path / "first.xlsx")
    later = openpyxl.load_workbook(tmp_path / "later.xlsx")
    differing = [
        (sheet.title, cell.coordinate, cell.value, other.value)
        for sheet in first.worksheets
        for row, other_row in zip(sheet.iter_rows(), later[sheet.title].iter_rows(), strict=True)
        for cell, other in zip(row, other_row, strict=True)
        if cell.value != other.value
    ]
    assert differing == [("summary", "B6", "2026-12-16", "2027-03-01")]


def test_a_czech_report_has_czech_labels_and_the_english_numbers(kralupy, tmp_path):
    english, czech = tmp_path / "en.csv", tmp_path / "cs.csv"
    params = {"format": "csv", "sections": ["summary", "quantities", "estimate"], "group_by": ["track"]}
    kralupy.call("report.export", {**params, "path": str(english)})
    reply = kralupy.call("report.export", {**params, "path": str(czech), "language": "cs"})
    assert reply["language"] == "cs"
    en, cs = parse_report(english.read_bytes()), parse_report(czech.read_bytes(), "cs")
    assert cs["quantities"][0][0][:2] == ["Kolej", "Kód výměry"]
    numbers = 0
    for key in en:
        for en_table, cs_table in zip(en[key], cs[key], strict=True):
            for en_row, cs_row in zip(en_table[1:], cs_table[1:], strict=True):
                for en_cell, cs_cell in zip(en_row, cs_row, strict=True):
                    if en_cell[:1].isdigit() and "," not in en_cell and "-" not in en_cell:
                        numbers += 1
                        assert cs_cell.replace(",", ".") == en_cell
    assert numbers > 50
    openpyxl = pytest.importorskip("openpyxl")
    kralupy.call("report.export", {**params, "format": "xlsx", "path": str(tmp_path / "en.xlsx")})
    kralupy.call(
        "report.export", {**params, "format": "xlsx", "path": str(tmp_path / "cs.xlsx"), "language": "cs"}
    )
    en_book = openpyxl.load_workbook(tmp_path / "en.xlsx")
    cs_book = openpyxl.load_workbook(tmp_path / "cs.xlsx")
    assert cs_book.sheetnames == ["Souhrn", "Výkaz výměr", "Rozpočet", "Pravidla měření"]
    cells = {value for sheet in cs_book for row in sheet.iter_rows(values_only=True) for value in row}
    assert {"délka", "ks"} <= cells and not {"length", "area", "volume", "count", "pcs"} & cells
    for sheet, cs_sheet in zip(en_book.worksheets, cs_book.worksheets, strict=True):
        for row, cs_row in zip(
            sheet.iter_rows(values_only=True), cs_sheet.iter_rows(values_only=True), strict=True
        ):
            for value, cs_value in zip(row, cs_row, strict=True):
                if isinstance(value, int | float):
                    assert cs_value == value


# --- criterion 6: the budget ---------------------------------------------------------------------------


def test_the_xlsx_of_the_default_sections_and_the_records_is_within_its_budget(kralupy, tmp_path):
    pytest.importorskip("openpyxl")
    params = {
        "format": "xlsx",
        "sections": ["quantities", "estimate", "records"],
        "group_by": ["track", "code"],
    }
    records = len(
        kralupy.project.quantity_results[next(reversed(list(kralupy.project.quantity_results)))].records
    )
    times: list[float] = []
    with measuring():
        for attempt in range(BUDGET_SAMPLES):
            started = time.perf_counter()
            kralupy.call("report.export", {**params, "path": str(tmp_path / f"budget_{attempt}.xlsx")})
            times.append((time.perf_counter() - started) * 1000.0)
    print(f"\nreport.export xlsx with {records} records: {[round(value) for value in times]} ms")
    assert records > 100
    assert_within_budget(times, BUDGET_MS, "the XLSX report of scenario 1 with its records", inclusive=True)


# --- the job over a connection ---------------------------------------------------------------------------


@pytest.fixture
async def server_url():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


async def _send(ws, request_id: str, method: str, params: dict[str, Any] | None = None) -> None:
    await ws.send(
        encode_frame(Envelope(v=PROTOCOL_VERSION, id=request_id, type="req", method=method, params=params))
    )


async def _reply(ws, request_id: str, timeout: float = 120.0) -> Envelope:
    async with asyncio.timeout(timeout):
        while True:
            envelope, _tail = decode_frame(await ws.recv())
            if envelope.id == request_id:
                return envelope


async def _ok(ws, request_id: str, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    await _send(ws, request_id, method, params)
    reply = await _reply(ws, request_id)
    assert reply.type == "res", reply.error
    return reply.result


async def test_a_cancel_after_the_files_are_staged_leaves_no_file_and_no_temporary_file(
    server_url, tmp_path, monkeypatch
):
    """The job is held after its temporary file is written, until the cancel is answered; then it is let go
    and ends cancelled at the checkpoint before the rename."""
    out = tmp_path / "cancelled.xlsx"
    reached = threading.Event()
    release = threading.Event()
    stage = report_files._stage

    def held(target: Path, data: bytes) -> str:
        staged = stage(target, data)
        reached.set()
        assert release.wait(HANG_S), "the test never let the job go"
        return staged

    monkeypatch.setattr(report_files, "_stage", held)
    async with connect(server_url) as ws:
        await _ok(ws, "hello", "session.hello", HELLO)
        await _ok(ws, "new", "project.new", {"crs": "EPSG:5514"})
        await _ok(ws, "q", "quantities.compute", {"job_id": "q"})
        await _send(
            ws,
            "report",
            "report.export",
            {
                "path": str(out),
                "format": "csv" if not xlsx_writer.xlsx_available() else "xlsx",
                "sections": ["summary"],
                "job_id": "report-1",
            },
        )
        assert await asyncio.to_thread(reached.wait, HANG_S), "the job never staged its file"
        assert len(list(tmp_path.iterdir())) == 1  # the temporary file
        await _send(ws, "cancel", "job.cancel", {"job_id": "report-1"})
        cancelled = await _reply(ws, "cancel")
        release.set()
        reply = await _reply(ws, "report")
    assert cancelled.type == "res" and cancelled.result == {"cancelled": True}
    assert reply.type == "err" and reply.error.code == ErrorCode.CANCELLED, reply
    assert list(tmp_path.iterdir()) == []


# --- the CLI and the export table ------------------------------------------------------------------------


def _cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "coypu_cli", *args],
        capture_output=True,
        text=True,
        timeout=DEADLINE_S,
        check=False,
        cwd=BACKEND,
    )


@pytest.fixture
def project_file(tmp_path) -> Path:
    path = tmp_path / "plan.coypub"
    saved = InProcessSession()
    try:
        saved.new_project(crs="EPSG:5514")
        saved.call("pricelist.set_active", {"hash": _builtin_hash(saved)})
        saved.call("project.save", {"path": str(path)})
    finally:
        saved.close()
    return path


def test_the_cli_writes_the_report_and_exits_zero(project_file, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    done = _cli("report", str(project_file), "--out", str(out / "plan.xlsx"), "--json")
    if not xlsx_writer.xlsx_available():
        assert done.returncode == 2
        return
    assert done.returncode == 0, done.stderr
    payload = json.loads(done.stdout)
    assert payload["ok"] is True and payload["report"]["format"] == "xlsx"
    assert (out / "plan.xlsx").stat().st_size == payload["report"]["files"][0]["bytes"]
    folder = _cli(
        "report", str(project_file), "--out", str(out), "--sections", "summary", "records", "--language", "cs"
    )
    assert folder.returncode == 0, folder.stderr
    assert sorted(path.name for path in out.iterdir()) == [
        "plan.xlsx",
        "plan_records.csv",
        "plan_summary.csv",
    ]
    assert parse_section((out / "plan_summary.csv").read_bytes(), "cs")[0][0] == [
        "Údaj",
        "Hodnota",
        "Jednotka",
    ]


def test_the_cli_exits_two_on_a_usage_or_file_error(project_file, tmp_path):
    assert _cli("report", str(tmp_path / "none.coypub"), "--out", str(tmp_path / "r.csv")).returncode == 2
    refused = _cli("report", str(project_file), "--out", str(tmp_path / "r.exe"), "--format", "csv")
    assert refused.returncode == 2 and "must end in" in refused.stderr
    existing = tmp_path / "r.csv"
    existing.write_bytes(b"keep")
    assert _cli("report", str(project_file), "--out", str(existing)).returncode == 2
    assert existing.read_bytes() == b"keep"
    assert _cli("report", str(project_file), "--out", str(existing), "--force").returncode == 0
    assert existing.read_bytes().startswith(b"\xef\xbb\xbf# quantities")


def test_the_export_table_has_a_report_row_that_computes_first(tmp_path):
    fresh = InProcessSession()
    try:
        fresh.new_project(crs="EPSG:5514")
        fresh.call("pricelist.set_active", {"hash": _builtin_hash(fresh)})
        target = tmp_path / "table.csv"
        reply = EXPORTS["report"].run(fresh, options_of("report", {"path": str(target)}))
        assert reply["format"] == "csv" and target.is_file()
        assert parse_report(target.read_bytes())["quantities"][0][0][0] == "Quantity code"
    finally:
        fresh.close()


def test_report_files_use_lf_free_crlf_rows_only(session, tmp_path):
    out = tmp_path / "rows.csv"
    session.call("report.export", {"path": str(out), "format": "csv", "sections": ["summary", "estimate"]})
    text = io.TextIOWrapper(io.BytesIO(out.read_bytes()), encoding="utf-8", newline="").read()
    assert text.count("\n") == text.count("\r\n") > 0


# --- the measuring rules (T-322) ----------------------------------------------------------------------------

BED = "layer.ballast.volume"
PLAIN = ["quantities", "estimate", "unpriced", "records"]


def _with_rules(session, **rules: str | None) -> None:
    keys = {"fill": "measure.fill_from", "bed": "measure.ballast_sleepers"}
    (first, value), *rest = [(keys[name], value) for name, value in rules.items()]
    session.call("project.set_setting", {"key": first, "value": value, "also": dict(rest)})
    session.call("quantities.compute", {})


def test_another_rule_adds_one_last_column_and_the_default_ones_none(kralupy, tmp_path):
    """By the default rules a report names no rule, so its bytes are what they were; by another, the column
    "Measured" is the last of each table that lists quantities, and the head stays in row 1."""
    params = {"format": "csv", "sections": PLAIN, "group_by": ["code"]}
    before, after, back = (tmp_path / f"{name}.csv" for name in ("before", "after", "back"))
    kralupy.call("report.export", {**params, "path": str(before)})
    _with_rules(kralupy, fill="stripped_ground", bed="deducted")
    try:
        kralupy.call("report.export", {**params, "path": str(after)})
        beds = kralupy.call("quantities.get", {})["junction_beds"]
        openpyxl = pytest.importorskip("openpyxl")
        book_path = tmp_path / "after.xlsx"
        kralupy.call("report.export", {**params, "format": "xlsx", "path": str(book_path)})
    finally:
        _with_rules(kralupy, fill=None, bed=None)
    kralupy.call("report.export", {**params, "path": str(back)})
    assert before.read_bytes() == back.read_bytes()
    assert b"Measured" not in before.read_bytes() and b"measuring" not in before.read_bytes().lower()

    plain, ruled = parse_report(before.read_bytes()), parse_report(after.read_bytes())
    texts = {
        "earthworks.fill": "from the ground after the topsoil is taken off",
        BED: "without the space its sleepers take",
    }
    seen = 0
    for key, tables in ruled.items():
        for table, was in zip(tables, plain[key], strict=True):
            if table[0][-1] != "Measured":
                assert table[0] == was[0]
                continue
            assert table[0][:-1] == was[0]
            if "Quantity code" not in table[0]:
                continue
            at = table[0].index("Quantity code")
            for row in table[1:]:
                code = re.sub(r"^layer\.ballast_\d+", "layer.ballast", row[at])
                own = code == BED and row[-1] == "with the space their bearers take"
                assert own or row[-1].startswith(texts.get(code, "")), row
                assert bool(row[-1]) == (code in texts), row
                seen += bool(row[-1])
    assert seen >= 8
    assert beds == 0.0 or f"beds of {beds:.3f} m3" in after.read_text(encoding="utf-8-sig")

    book = openpyxl.load_workbook(book_path)
    assert book.sheetnames[-1] == "Measuring rules"
    for sheet in book:
        assert sheet.freeze_panes == "A2"
    assert book["quantities"]["B1"].value == "Dimension" or book["quantities"]["A1"].value
    rows = [row[:2] for row in book["Measuring rules"].iter_rows(values_only=True)]
    assert rows[0] == ("Measuring rule", "Measured")
    assert rows[1:3] == [("Fill", texts["earthworks.fill"]), ("Ballast bed", texts[BED])]

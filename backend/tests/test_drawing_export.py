"""`drawing.export` and `export_sheets` (T-220, contract 4; acceptance 6, and the cancel of acceptance 7): the
path rules refuse before any write, the writers get every sheet, the DXF's image files are checked before the
write, a cancel leaves no file, and the export table's `drawings` row runs the export."""

from __future__ import annotations

import asyncio
import threading
import time
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import ezdxf
import pytest
from websockets.asyncio.client import connect

from coypu_drafting.model import ComposedSheet
from coypu_io_drawings import _files
from coypu_io_drawings.dxf import write_dxf
from coypu_kernel.cancel import Cancelled, CancelToken
from coypu_kernel.messages import MessageError
from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import decode_frame, encode_frame
from coypu_protocol.messages import Envelope, ErrorCode
from coypu_server import drawing_export, drawing_views
from coypu_server.app import serve
from coypu_server.drawing_export import (
    ExportSheet,
    ExportState,
    dxf_image_files,
    export_sheets,
    export_state,
    label_counts,
)
from coypu_server.inproc import InProcessError, InProcessSession
from coypu_server.recipes.exports import EXPORTS, options_of
from drawing_fixtures import CRS_BOUNDS, regions, sheets
from timing_budget import assert_within_budget, measuring

REPO = Path(__file__).resolve().parents[2]
HELLO = {"client": "pytest", "client_version": "0"}
HANG_S = 60.0  # a hang guard, unscaled
TIME = "2026-12-19T10:00:00"
SHEETS = 3
CANCEL_BUDGET_MS = 500.0
CANCEL_SAMPLES = 10
LEGEND = {"kind": "legend", "rect": [20, 145, 390, 142], "scale_n": 1}


def _small(session: InProcessSession) -> tuple[str, list[str]]:
    """A set of `SHEETS` legend sheets on A3, in a fresh project."""
    session.new_project(crs="EPSG:5514")
    set_id = session.call("sheet_set.create", {"name": "Legends"})["sheet_set_id"]
    sheet_ids = []
    for index in range(SHEETS):
        sheet = session.call(
            "sheet.create",
            {
                "sheet_set_id": set_id,
                "title": f"Legend {index + 1}",
                "template": "a3_landscape",
                "style": "neutral",
            },
        )["sheet_id"]
        session.call("viewport.add", {"sheet_id": sheet, "viewport": LEGEND})
        sheet_ids.append(sheet)
    session.settle()  # the new project's terrain job ends, so the content key holds still
    return set_id, sheet_ids


@pytest.fixture
def small() -> Iterator[tuple[InProcessSession, str, list[str]]]:
    session = InProcessSession()
    try:
        set_id, sheet_ids = _small(session)
        yield session, set_id, sheet_ids
    finally:
        session.close()


def _export(session: InProcessSession, **params: Any) -> dict[str, Any]:
    return session.call("drawing.export", {"time": TIME, **params})


def _refused(session: InProcessSession, **params: Any) -> InProcessError:
    with pytest.raises(InProcessError) as caught:
        _export(session, **params)
    return caught.value


# --- acceptance 6: the path rules ---------------------------------------------------------------------------


def test_a_relative_path_is_refused_before_any_write(small, tmp_path: Path) -> None:
    session, set_id, _ids = small
    error = _refused(session, sheet_set_id=set_id, format="pdf", path="drawings.pdf")
    assert (error.code, error.key) == ("E_BAD_PARAMS", "output.path_not_absolute")
    assert not Path("drawings.pdf").exists()


def test_a_path_inside_the_repository_is_refused_before_any_write(small) -> None:
    session, set_id, _ids = small
    target = REPO / "backend" / "t220_refused.dxf"
    error = _refused(session, sheet_set_id=set_id, format="dxf", path=str(target))
    assert error.key == "output.path_in_repository"
    assert not target.exists()


def test_a_missing_folder_is_refused_before_any_write(small, tmp_path: Path) -> None:
    session, set_id, _ids = small
    error = _refused(session, sheet_set_id=set_id, format="svg", path=str(tmp_path / "missing" / "s.svg"))
    assert error.key == "drawing.export_no_folder"
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("export_format", "existing"), [("pdf", "set.pdf"), ("dxf", "set.dxf"), ("svg", "set-2.svg")]
)
def test_an_existing_file_is_refused_without_overwrite_and_replaced_with_it(
    small, tmp_path: Path, export_format: str, existing: str
) -> None:
    session, set_id, _ids = small
    (tmp_path / existing).write_bytes(b"keep")
    target = tmp_path / f"set.{export_format}"
    error = _refused(session, sheet_set_id=set_id, format=export_format, path=str(target))
    assert error.key == "drawing.export_overwrite"
    assert [path.name for path in tmp_path.iterdir()] == [existing]
    assert (tmp_path / existing).read_bytes() == b"keep"
    if export_format == "pdf":
        pytest.importorskip("reportlab")
    _export(session, sheet_set_id=set_id, format=export_format, path=str(target), overwrite=True)
    assert (tmp_path / existing).read_bytes() != b"keep"


def test_the_format_the_suffix_the_time_and_the_sheets_are_checked(small, tmp_path: Path) -> None:
    session, set_id, ids = small
    target = str(tmp_path / "set.pdf")
    assert _refused(session, sheet_set_id=set_id, format="gif", path=target).key == "drawing.export_format"
    odd = _refused(session, sheet_set_id=set_id, format="png", path=str(tmp_path / "a.png"), dpi=72)
    assert odd.key == "drawing.png_dpi"
    assert _refused(session, sheet_set_id=set_id, format="dxf", path=target).key == "drawing.export_suffix"
    bad_time = _refused(session, sheet_set_id=set_id, format="pdf", path=target, time="tomorrow")
    assert bad_time.key == "drawing.export_time"
    assert _refused(session, format="pdf", path=target).key == "drawing.export_no_sheets"
    both = _refused(session, sheet_ids=ids, sheet_set_id=set_id, format="pdf", path=target)
    assert both.key == "drawing.export_both"
    twice = _refused(session, sheet_ids=[ids[0], ids[0]], format="pdf", path=target)
    assert twice.key == "drawing.export_duplicate"
    unknown = _refused(session, sheet_ids=["no-such-sheet"], format="pdf", path=target)
    assert (unknown.code, unknown.key) == ("E_NOT_FOUND", "sheet.unknown_sheet")
    assert list(tmp_path.iterdir()) == []


# --- the writers --------------------------------------------------------------------------------------------


def test_the_svg_export_writes_one_file_per_sheet_in_order(small, tmp_path: Path) -> None:
    session, _set_id, ids = small
    order = [ids[2], ids[0], ids[1]]
    reply = _export(session, sheet_ids=order, format="svg", path=str(tmp_path / "set.svg"))
    assert reply["sheets"] == SHEETS
    assert reply["files"] == [str(tmp_path / f"set-{n}.svg") for n in range(1, SHEETS + 1)]
    for number, sheet_id in enumerate(order, start=1):
        root = ET.fromstring((tmp_path / f"set-{number}.svg").read_bytes())
        assert root.tag.endswith("svg")
        title = session.call("sheet.get", {"sheet_id": sheet_id})["title"]
        assert title.encode("utf-8") in (tmp_path / f"set-{number}.svg").read_bytes()


def test_the_dxf_names_each_layout_by_its_sheet_and_the_same_time_gives_the_same_bytes(
    small, tmp_path: Path
) -> None:
    session, set_id, _ids = small
    first = _export(session, sheet_set_id=set_id, format="dxf", path=str(tmp_path / "a.dxf"))
    second = _export(session, sheet_set_id=set_id, format="dxf", path=str(tmp_path / "b.dxf"))
    assert first["files"] == [str(tmp_path / "a.dxf")] and second["sheets"] == SHEETS
    assert (tmp_path / "a.dxf").read_bytes() == (tmp_path / "b.dxf").read_bytes()
    doc = ezdxf.readfile(tmp_path / "a.dxf")
    assert sorted(layout.name for layout in doc.layouts if layout.name != "Model") == ["1", "2", "3"]
    assert not doc.audit().has_errors


def test_a_fresh_projects_first_composition_is_served_from_the_cache(
    small, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The content key reads the terrain revision through `terrain_cache()`, so a fresh project's first
    composition is stored under the key the next request computes (finding 1 of T-220)."""
    session, _set_id, ids = small
    composed: list[str] = []
    compose_wire = drawing_views.compose_wire

    def counted(prepared, cancel):
        composed.append(prepared.sheet_id)
        return compose_wire(prepared, cancel)

    monkeypatch.setattr(drawing_views, "compose_wire", counted)
    first = session.call("drawing.compose", {"sheet_id": ids[0]})
    second = session.call("drawing.compose", {"sheet_id": ids[0]})
    assert (first["cached"], second["cached"]) == (False, True)
    assert composed == [ids[0]]


def test_an_export_serves_the_cache_and_fills_it(small, tmp_path: Path) -> None:
    session, set_id, ids = small
    project = session.project
    composed = session.call("drawing.compose", {"sheet_id": ids[0]})
    assert composed["cached"] is False
    state = export_state(project, ids)
    assert state.sheets[ids[0]].cached is not None and state.sheets[ids[0]].prepared is None
    assert all(state.sheets[sheet_id].prepared is not None for sheet_id in ids[1:])
    _export(session, sheet_set_id=set_id, format="svg", path=str(tmp_path / "s.svg"))
    assert session.call("drawing.compose", {"sheet_id": ids[2]})["cached"] is True
    assert all(export_state(project, ids).sheets[sheet_id].prepared is None for sheet_id in ids)


def test_the_dxf_image_files_are_the_writers_and_are_checked_before_the_write(tmp_path: Path) -> None:
    composed = sheets()
    target = tmp_path / "images.dxf"
    expected = dxf_image_files(target, composed, regions(composed))
    assert expected
    report = write_dxf(composed, regions(composed), target, time=None)
    assert list(report.files[1:]) == expected
    out = tmp_path / "again"
    out.mkdir()
    state = _cached_state(composed)
    clash = out / "again_1.png"
    clash.write_bytes(b"keep")
    with pytest.raises(MessageError) as caught:
        export_sheets(state, list(state.sheets), "dxf", out / "again.dxf")
    assert caught.value.key == "drawing.export_overwrite"
    assert sorted(path.name for path in out.iterdir()) == ["again_1.png"]
    result = export_sheets(state, list(state.sheets), "dxf", out / "again.dxf", overwrite=True)
    again = dxf_image_files(out / "again.dxf", composed, regions(composed))
    assert [path.name for path in again] == [path.name.replace("images", "again") for path in expected]
    assert list(result.files) == [out / "again.dxf", *again]


def _cached_state(composed: tuple[ComposedSheet, ...]) -> ExportState:
    return ExportState(
        sheets={
            sheet.sheet_id: ExportSheet(sheet.sheet_id, sheet.sheet_id, sheet, None) for sheet in composed
        },
        crs_bounds=CRS_BOUNDS,
    )


def test_label_counts_count_a_point_of_a_section_table_once(tmp_path: Path) -> None:
    sheet = sheets()[0]
    placed, unplaced = label_counts(sheet)
    keyed = {item.key for item in sheet.paper_items if getattr(item, "key", None) and hasattr(item, "text")}
    assert placed == len(keyed) and unplaced == len(sheet.unplaced)


# --- the cancel (acceptance 7) ------------------------------------------------------------------------------


def _held_export(
    state: ExportState, ids: list[str], export_format: str, target: Path, phase: str
) -> tuple[float, BaseException | None]:
    """Runs an export on a thread, held at the first progress report of `phase`; cancels it there and lets
    it go. The milliseconds from the cancel to the export's end, and what it raised."""
    token = CancelToken()
    reached = threading.Event()
    release = threading.Event()
    ended: list[float] = []
    raised: list[BaseException] = []

    def progress(name: str, done: int, total: int | None) -> None:
        if name == phase and not reached.is_set():
            reached.set()
            assert release.wait(HANG_S), "the test never let the export go"

    def run() -> None:
        try:
            export_sheets(state, ids, export_format, target, overwrite=True, cancel=token, progress=progress)
        except BaseException as error:  # noqa: BLE001  (the test reads what it raised)
            raised.append(error)
        finally:
            ended.append(time.perf_counter())

    worker = threading.Thread(target=run)
    worker.start()
    assert reached.wait(HANG_S), "the export never reached its checkpoint"
    start = time.perf_counter()
    token.cancel()
    release.set()
    worker.join(HANG_S)
    assert not worker.is_alive()
    return (ended[0] - start) * 1000.0, raised[0] if raised else None


@pytest.mark.parametrize(
    ("export_format", "phase"),
    [("dxf", "writing"), ("svg", "composing"), ("pdf", "writing"), ("png", "writing")],
)
def test_a_cancel_ends_the_export_within_half_a_second_and_leaves_no_file(
    small, tmp_path: Path, export_format: str, phase: str
) -> None:
    if export_format == "pdf":
        pytest.importorskip("reportlab")
    session, _set_id, ids = small
    times = []
    with measuring():
        for sample in range(CANCEL_SAMPLES):
            folder = tmp_path / f"cancel{sample}"
            folder.mkdir()
            state = export_state(session.project, ids)
            elapsed, raised = _held_export(state, ids, export_format, folder / f"set.{export_format}", phase)
            assert isinstance(raised, Cancelled), raised
            assert list(folder.iterdir()) == []
            times.append(elapsed)
    assert_within_budget(times, CANCEL_BUDGET_MS, f"the {export_format} export's cancel", inclusive=True)


def test_a_cancel_between_two_staged_files_leaves_no_file_and_no_temporary_file(
    small, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session, _set_id, ids = small
    token = CancelToken()
    stage = _files._stage
    staged: list[Path] = []

    def staging(target: Path, data: bytes) -> str:
        made = stage(target, data)
        staged.append(target)
        token.cancel()  # the first file is staged: the second's check ends the write
        return made

    monkeypatch.setattr(_files, "_stage", staging)
    state = export_state(session.project, ids)
    with pytest.raises(Cancelled):
        export_sheets(state, ids, "svg", tmp_path / "set.svg", cancel=token)
    assert len(staged) == 1
    assert list(tmp_path.iterdir()) == []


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


@pytest.fixture
async def server_url():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


async def test_job_cancel_ends_the_export_with_e_cancelled_and_leaves_no_file(
    server_url, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The job is held at its writing checkpoint until the cancel is answered; then it is let go."""
    reached = threading.Event()
    release = threading.Event()
    report = drawing_export.report_progress

    def held(phase: str, done: int, total: int | None = None) -> None:
        report(phase, done, total)
        if phase == "writing" and not reached.is_set():
            reached.set()
            assert release.wait(HANG_S), "the test never let the job go"

    monkeypatch.setattr(drawing_export, "report_progress", held)
    out = tmp_path / "cancelled.dxf"
    async with connect(server_url) as ws:
        await _ok(ws, "hello", "session.hello", HELLO)
        await _ok(ws, "new", "project.new", {"crs": "EPSG:5514"})
        set_id = (await _ok(ws, "set", "sheet_set.create", {"name": "Legends"}))["sheet_set_id"]
        for index in range(SHEETS):
            sheet = await _ok(
                ws,
                f"sheet{index}",
                "sheet.create",
                {"sheet_set_id": set_id, "title": "Legend", "template": "a3_landscape", "style": "neutral"},
            )
            await _ok(ws, f"vp{index}", "viewport.add", {"sheet_id": sheet["sheet_id"], "viewport": LEGEND})
        params = {"sheet_set_id": set_id, "format": "dxf", "path": str(out), "job_id": "export-1"}
        await _send(ws, "export", "drawing.export", params)
        assert await asyncio.to_thread(reached.wait, HANG_S), "the job never reached its writing checkpoint"
        await _send(ws, "cancel", "job.cancel", {"job_id": "export-1"})
        cancelled = await _reply(ws, "cancel")
        start = time.perf_counter()
        release.set()
        reply = await _reply(ws, "export")
        elapsed_ms = (time.perf_counter() - start) * 1000.0
    assert cancelled.type == "res" and cancelled.result == {"cancelled": True}
    assert reply.type == "err" and reply.error.code == ErrorCode.CANCELLED, reply
    assert list(tmp_path.iterdir()) == []
    print(f"the export job ended {elapsed_ms:.1f} ms after it was let go")


# --- the export table ---------------------------------------------------------------------------------------


def test_the_export_table_has_a_drawings_row_that_runs_the_export(small, tmp_path: Path) -> None:
    session, set_id, _ids = small
    target = tmp_path / "table.dxf"
    reply = EXPORTS["drawings"].run(session, options_of("drawings", {"path": str(target), "time": TIME}))
    assert reply["sheets"] == SHEETS and target.is_file()
    by_set = EXPORTS["drawings"].run(
        session, options_of("drawings", {"path": str(tmp_path / "s.svg"), "sheet_set_id": set_id})
    )
    assert len(by_set["files"]) == SHEETS

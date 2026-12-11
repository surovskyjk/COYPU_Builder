"""T-173, criteria 4 and 5: the frame table of a design equals the frames of its evaluated alignment;
after an edit the frames outside the span are those of before, at stations shifted by the change in
length; the design exports to LandXML and imports again equal to its evaluated alignment, with its
chainage breaks read back as `StaEquation` values. Also the warnings of the file (F99 for a
non-clothoid transition, F100 for negative Krovak tokens) and the refusal of a relative export path."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest
from websockets.asyncio.client import connect

from coypu_design.alignment.alignment_design import PI, TransitionSpec, evaluate_full
from coypu_document import coypub
from coypu_io_landxml.reader import read_landxml, to_alignment
from coypu_kernel.crs import points_to_godot
from coypu_kernel.lrs import frames
from coypu_kernel.sampling import bake_frame_table, bake_stations
from coypu_server.app import serve
from fixtures.synthetic.project_wire import Client, _kralupy

# The wire carries float32 (Godot axes and stations): at 18 km a sample is quantised to about 2 mm.
WIRE_STATION_TOL_M = 2.5e-3
WIRE_POSITION_TOL_M = 1e-3
# The LandXML round trip of a design: the writer's coordinates and the reader's parse agree to this (T-169).
LANDXML_POSITION_TOL_M = 1e-6
LANDXML_STATION_TOL_M = 1e-6
ROTATION_TOL = 1e-5  # the quaternion of a frame, float32: unit length to about 1e-7
SPACING_M = 5.0


@pytest.fixture
async def server():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield srv
    finally:
        srv.close()
        await srv.wait_closed()


@pytest.fixture
def server_url(server) -> str:
    port = server.sockets[0].getsockname()[1]
    return f"ws://127.0.0.1:{port}"


def _end_move(design: dict[str, Any], distance: float) -> dict[str, Any]:
    pis = design["pis"]
    end, previous = pis[-1], pis[-2]
    dx, dy = end["e"] - previous["e"], end["n"] - previous["n"]
    length = (dx * dx + dy * dy) ** 0.5
    return {
        "kind": "move_pi",
        "index": len(pis) - 1,
        "e": end["e"] + distance * dx / length,
        "n": end["n"] + distance * dy / length,
    }


@pytest.fixture
async def edited(server_url, tmp_path) -> tuple[Path, str]:
    """A Kralupy-derived design, edited once with keep_chainage (so it has a chainage break), and saved."""
    path = tmp_path / "export.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await _kralupy(client)
        info = await client.ok("g", "project.get")
        derived = await client.ok(
            "d", "design.derive", {"alignment_id": info["alignments"][0]["alignment_id"]}
        )
        assert derived["stored"] is True, derived["report"]
        design_id = derived["design_id"]
        await client.ok("s", "project.save", {"path": str(path)})
        design = await client.ok("get", "design.get", {"design_id": design_id})
        await client.ok(
            "e",
            "design.edit",
            {"design_id": design_id, "edit": _end_move(design, 1.5), "keep_chainage": True},
        )
        await client.ok("s2", "project.save", {"path": str(path)})
    return path, design_id


def _stored(path: Path, design_id: str) -> coypub.StoredDesign:
    return coypub.read_document(path).alignment_designs()[design_id]


async def test_the_frames_of_a_design_equal_those_of_its_evaluated_alignment(edited, server_url):
    """Criterion 4: the design's frame table, over IPC, equals the frames of its evaluated alignment,
    the wire's float32 resolution."""
    path, design_id = edited
    document = coypub.read_document(path)
    expected = bake_frame_table(evaluate_full(_stored(path, design_id).design).alignment, spacing_m=SPACING_M)
    base = document.base_point
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        reply, blobs = await client.call(
            "ft", "alignment.frame_table", {"alignment_id": design_id, "spacing_m": SPACING_M}
        )
    assert reply.type == "res", reply.error
    assert blobs["station"].shape == expected.station.shape
    np.testing.assert_allclose(blobs["station"], expected.station, rtol=0.0, atol=WIRE_STATION_TOL_M)
    np.testing.assert_allclose(
        blobs["position"],
        points_to_godot(np.asarray(expected.origin, dtype=np.float64), base, dtype=np.float32),
        rtol=0.0,
        atol=WIRE_POSITION_TOL_M,
    )


async def test_after_an_edit_the_frames_outside_the_span_are_those_of_before(edited, server_url):
    """Criterion 4: after an edit, a re-fetched table keeps the rows before the span, and the rows after
    those of before at stations shifted by the span's change in length."""
    path, design_id = edited
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        design = await client.ok("get", "design.get", {"design_id": design_id})
        _, before = await client.call(
            "ft0", "alignment.frame_table", {"alignment_id": design_id, "spacing_m": SPACING_M}
        )
        reply = await client.ok(
            "e",
            "design.edit",
            {"design_id": design_id, "edit": _end_move(design, 2.0), "keep_chainage": False},
        )
        span = reply["span"]
        _, after = await client.call(
            "ft1", "alignment.frame_table", {"alignment_id": design_id, "spacing_m": SPACING_M}
        )
    assert span["delta"] != 0.0
    stations_before = before["station"]
    stations_after = after["station"]
    head_before = stations_before < span["before_start"]
    head_after = stations_after < span["after_start"]
    assert head_before.sum() > 0
    assert int(head_before.sum()) == int(head_after.sum())
    np.testing.assert_allclose(
        before["position"][head_before], after["position"][head_after], rtol=0.0, atol=WIRE_POSITION_TOL_M
    )
    np.testing.assert_allclose(
        before["rotation"][head_before], after["rotation"][head_after], rtol=0.0, atol=ROTATION_TOL
    )
    tail_before = stations_before > span["before_end"]
    if tail_before.any():
        np.testing.assert_allclose(
            stations_after[-int(tail_before.sum()) :],
            stations_before[tail_before] + span["delta"],
            rtol=0.0,
            atol=WIRE_STATION_TOL_M,
        )


async def test_export_then_import_equals_the_evaluated_alignment_and_reads_back_the_breaks(
    edited, server_url, tmp_path
):
    """Criterion 5: the exported file imports to the design's evaluated alignment, within tolerance,
    and its chainage breaks read back with their back and ahead values."""
    path, design_id = edited
    out = tmp_path / "design_export.xml"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        exported = await client.ok(
            "x",
            "design.export_landxml",
            {"design_ids": [design_id], "path": str(out), "krovak_tokens": "positive"},
        )
    assert exported["design_count"] == 1
    assert exported["station_equations"] == len(_stored(path, design_id).design.chainage_breaks) > 0
    document = coypub.read_document(path)
    stored = document.alignment_designs()[design_id].design
    evaluated = evaluate_full(stored).alignment
    raw = read_landxml(out)[0]
    imported = to_alignment(raw, document.crs).alignment
    stations = np.linspace(evaluated.station_start, evaluated.station_end, 400)
    mine = frames(evaluated, stations, None)
    theirs = frames(imported, stations, None)
    np.testing.assert_allclose(theirs.origin, mine.origin, rtol=0.0, atol=LANDXML_POSITION_TOL_M)
    assert len(raw.station_equations) == len(stored.chainage_breaks)
    for read, breaks in zip(raw.station_equations, stored.chainage_breaks, strict=True):
        assert read.station == pytest.approx(breaks.station, abs=LANDXML_STATION_TOL_M)
        assert read.back == pytest.approx(breaks.back, abs=LANDXML_STATION_TOL_M)
        assert read.ahead == pytest.approx(breaks.ahead, abs=LANDXML_STATION_TOL_M)


async def test_the_export_warns_on_negative_krovak_tokens(edited, server_url, tmp_path):
    """F100: a file that asks for negative Krovak tokens is written with a warning, since COYPU reads only the
    positive ones."""
    path, design_id = edited
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        exported = await client.ok(
            "x",
            "design.export_landxml",
            {"design_ids": [design_id], "path": str(tmp_path / "negative.xml"), "krovak_tokens": "negative"},
        )
    assert any("negative" in warning for warning in exported["warnings"])


async def test_the_export_refuses_a_relative_path(edited, server_url):
    path, design_id = edited
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        reply, _ = await client.call(
            "rel", "design.export_landxml", {"design_ids": [design_id], "path": "relative.xml"}
        )
    assert reply.type == "err"
    assert reply.error.code == "E_BAD_PARAMS"


def test_a_non_clothoid_transition_is_a_warning_f99_in_the_file(tmp_path):
    """F99: COYPU reads every spiral as a clothoid, so a Bloss transition is written with a warning."""
    from coypu_design.alignment.alignment_design import VPI, AlignmentDesign
    from coypu_io_landxml.writer import landxml_warnings
    from coypu_kernel.modes import Mode

    design = AlignmentDesign(
        id="bloss",
        name="Bloss design",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=(
            PI(e=0.0, n=0.0, radius=None),
            PI(
                e=0.0,
                n=1000.0,
                radius=300.0,
                entry=TransitionSpec("bloss", 60.0),
                exit=TransitionSpec("bloss", 60.0),
            ),
            PI(e=800.0, n=1000.0, radius=None),
        ),
        vpis=(VPI(station=0.0, height=200.0), VPI(station=1500.0, height=203.0)),
    )
    alignment = evaluate_full(design).alignment
    warnings = landxml_warnings([alignment], krovak_tokens="positive")
    assert warnings and any("clothoid" in warning for warning in warnings)
    assert landxml_warnings([alignment], krovak_tokens="positive") == warnings


async def _frame_range(client: Client, design_id: str, station_from: float | None, station_to: float | None):
    params: dict[str, Any] = {"alignment_id": design_id, "spacing_m": SPACING_M}
    if station_from is not None:
        params["station_from"] = station_from
    if station_to is not None:
        params["station_to"] = station_to
    return await client.call("ft-range", "alignment.frame_table", params)


async def test_a_frame_table_range_holds_the_whole_tables_rows_inside_it_inclusive(edited, server_url):
    """T-173 item 2: `station_from` and `station_to` bound the frames to the range, inclusive. Each row
    is the whole table's row. The oracle is the float64 station grid, so the boundary rows are exact."""
    path, design_id = edited
    alignment = evaluate_full(_stored(path, design_id).design).alignment
    grid = bake_stations(alignment, SPACING_M)
    low, high = float(grid[5]), float(grid[20])
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        whole_reply, whole = await client.call(
            "ft-whole", "alignment.frame_table", {"alignment_id": design_id, "spacing_m": SPACING_M}
        )
        ranged_reply, ranged = await _frame_range(client, design_id, low, high)
    assert whole_reply.type == "res" and ranged_reply.type == "res", ranged_reply.error
    assert ranged["station"].shape == (16,)
    np.testing.assert_allclose(ranged["station"], grid[5:21], rtol=0.0, atol=WIRE_STATION_TOL_M)
    assert np.array_equal(ranged["position"], whole["position"][5:21])
    assert np.array_equal(ranged["station"], whole["station"][5:21])


async def test_a_frame_table_range_with_one_missing_end_runs_to_the_alignment_end(edited, server_url):
    path, design_id = edited
    alignment = evaluate_full(_stored(path, design_id).design).alignment
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        reply, blobs = await _frame_range(client, design_id, alignment.station_end - 100.0, None)
    assert reply.type == "res", reply.error
    assert blobs["station"][-1] <= alignment.station_end + WIRE_STATION_TOL_M
    assert blobs["station"][0] >= alignment.station_end - 100.0 - WIRE_STATION_TOL_M


async def test_an_inverted_frame_table_range_is_refused_with_its_sentence(edited, server_url):
    path, design_id = edited
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        reply, blobs = await _frame_range(client, design_id, 900.0, 300.0)
    assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
    assert reply.error.message == "station_from must not exceed station_to"
    assert blobs == {}


async def test_a_frame_table_range_outside_the_alignment_is_refused_with_its_sentence(edited, server_url):
    path, design_id = edited
    alignment = evaluate_full(_stored(path, design_id).design).alignment
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        reply, _ = await _frame_range(client, design_id, alignment.station_start - 50.0, 300.0)
    assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
    assert reply.error.message.startswith("stations must lie in the alignment, from ")

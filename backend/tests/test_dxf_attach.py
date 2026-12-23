"""A drawing before and after its import (T-283, contracts 1, 4 and 5): the preview, the state of its file,
and a drawn line as a design."""

from __future__ import annotations

import cmath
import math
from pathlib import Path

import ezdxf
import numpy as np
import pytest

from coypu_io_gis.vector import dxf as dxf_reader
from coypu_kernel.lrs import project_xy
from coypu_protocol.spec import ErrorCode
from coypu_server.dxf_attach import box_gap, file_state
from fixtures.synthetic.junctions import junction_core
from fixtures.synthetic.placement import bend_session, call, ok, refused

E0, N0 = -740000.0, -1040000.0
RADIUS = 300.0
TURN = math.radians(40.0)


def write_drawing(path: Path, *, moved: float = 0.0, unit: int = 6, z: float = 0.0) -> None:
    """A line-arc-line twice, once with a bulge on PLAN and once as chords on SKETCH 100 m north, a line on
    DIMENSIONS and a text on NAMES. The unit scales the coordinates."""
    scale = {4: 1000.0, 6: 1.0}[unit]
    doc = ezdxf.new("R2013")
    doc.header["$INSUNITS"] = unit
    for name, colour in (("PLAN", 1), ("SKETCH", 3), ("DIMENSIONS", 5), ("NAMES", 7)):
        doc.layers.add(name, color=colour)
    space = doc.modelspace()

    def at(x: float, y: float) -> tuple[float, float]:
        return ((E0 + x + moved) * scale, (N0 + y) * scale)

    end = (100.0 + RADIUS * math.sin(TURN), RADIUS * (1.0 - math.cos(TURN)))
    last = (end[0] + 80.0 * math.cos(TURN), end[1] + 80.0 * math.sin(TURN))
    corners = [(0.0, 0.0, 0.0), (100.0, 0.0, math.tan(TURN / 4)), (*end, 0.0), (*last, 0.0)]
    space.add_lwpolyline(
        [(*at(x, y), bulge) for x, y, bulge in corners],
        format="xyb",
        dxfattribs={"layer": "PLAN", "elevation": z * scale},
    )
    angles = np.linspace(0.0, TURN, 25)
    chords = [
        (0.0, 0.0),
        *((100.0 + RADIUS * math.sin(a), RADIUS * (1.0 - math.cos(a))) for a in angles),
        last,
    ]
    space.add_lwpolyline([at(x, y + 100.0) for x, y in chords], dxfattribs={"layer": "SKETCH"})
    space.add_line(at(0.0, 300.0), at(50.0, 300.0), dxfattribs={"layer": "DIMENSIONS"})
    space.add_text("A", dxfattribs={"layer": "NAMES", "insert": at(5.0, 5.0), "height": 2.0 * scale})
    doc.saveas(path)


SETTINGS = {"horizontal_crs": "EPSG:5514"}


async def attach(session, path: Path, **settings) -> str:
    result = await ok(
        session, "import.run", {"path": str(path), "kind": "basemap", "settings": {**SETTINGS, **settings}}
    )
    return result["source_id"]


# --- the preview ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("unit", [6, 4])
async def test_the_preview_lists_the_layers_and_places_the_lines_with_the_designs(tmp_path, unit):
    session, _design = await bend_session()
    path = tmp_path / "plan.dxf"
    write_drawing(path, unit=unit)
    reply, blobs = await call(session, "dxf.preview", {"path": str(path)})
    rows = {layer["name"]: layer for layer in reply["layers"]}
    assert list(rows) == ["DIMENSIONS", "NAMES", "PLAN", "SKETCH"]
    assert [rows[name]["entities"] for name in rows] == [1, 1, 1, 1]
    assert (rows["NAMES"]["texts"], rows["PLAN"]["lines"]) == (1, 1)
    assert tuple(rows["PLAN"]["colour"]) == (255, 0, 0)
    assert reply["unit"] == {6: "metres", 4: "millimetres"}[unit]
    assert reply["extent"][0] == pytest.approx(E0, abs=1e-6) and reply["extent"][3] == pytest.approx(
        N0 + 300.0
    )
    assert (reply["lines"], reply["lines_drawn"], reply["distance_m"]) == (3, 3, 0.0)
    assert blobs["xy"].dtype == np.float32 and len(blobs["counts"]) == len(blobs["layer"]) == 3
    absolute = blobs["xy"].astype(np.float64) + np.array(reply["origin"])
    first = absolute[: blobs["counts"][0]]
    assert reply["layers"][blobs["layer"][0]]["name"] in ("PLAN", "SKETCH")
    assert first[0][0] == pytest.approx(E0, abs=0.01)
    axis = blobs["design_xy"].astype(np.float64) + np.array(reply["origin"])
    assert len(blobs["design_counts"]) == 1
    assert tuple(axis[0]) == pytest.approx((E0, N0), abs=0.01)


async def test_the_preview_says_how_far_a_misplaced_drawing_lies_and_changes_nothing(tmp_path):
    session, _design = await bend_session()
    path = tmp_path / "plan.dxf"
    write_drawing(path, moved=-50_000.0)
    revision = session.revision
    reply = await ok(session, "dxf.preview", {"path": str(path)})
    assert reply["distance_m"] == pytest.approx(50_000.0 - (reply["extent"][2] - reply["extent"][0]), abs=0.1)
    assert session.revision == revision and not session.project.sources


def test_the_gap_of_two_boxes():
    assert box_gap((0, 0, 1, 1), (0.5, 0.5, 3, 3)) == 0.0
    assert box_gap((0, 0, 1, 1), (4, 5, 6, 7)) == pytest.approx(5.0)
    assert box_gap((4, 5, 6, 7), (0, 0, 1, 1)) == pytest.approx(5.0)


async def test_a_broken_an_empty_and_a_foreign_file_are_refused_by_key(tmp_path):
    session, _design = await bend_session()
    foreign = tmp_path / "notes.dxf"
    foreign.write_bytes(b"not a drawing\n")
    empty = tmp_path / "empty.dxf"
    ezdxf.new("R2013").saveas(empty)
    whole = tmp_path / "plan.dxf"
    write_drawing(whole)
    broken = tmp_path / "broken.dxf"
    broken.write_bytes(whole.read_bytes()[:3000])
    for path, key in ((foreign, "dxf.not_dxf"), (empty, "dxf.no_geometry")):
        error = await refused(session, "dxf.preview", {"path": str(path)})
        assert (error.code, error.key) == (ErrorCode.BAD_PARAMS, key)
    error = await refused(session, "dxf.preview", {"path": str(broken)})
    assert error.code == ErrorCode.BAD_PARAMS and error.key


async def test_the_limits_of_the_import_hold_for_the_preview(tmp_path, monkeypatch):
    session, _design = await bend_session()
    path = tmp_path / "plan.dxf"
    write_drawing(path)
    monkeypatch.setattr(dxf_reader, "MAX_VERTICES", 10)
    error = await refused(session, "dxf.preview", {"path": str(path)})
    assert error.code == ErrorCode.BAD_PARAMS and error.key


# --- the files --------------------------------------------------------------------------------------------


# --- the move by picked points ----------------------------------------------------------------------------


def turned(point: tuple[float, float], turn: float, scale: float, about: tuple[float, float]) -> tuple:
    moved = complex(*about) + scale * cmath.rect(1.0, turn) * (complex(*point) - complex(*about))
    return (moved.real + 7.0, moved.imag - 3.0)


async def move(session, source_id: str, path: Path, pairs, **options) -> dict:
    reply = await ok(session, "dxf.placement", {"source_id": source_id, "pairs": pairs, **options})
    settings = {**SETTINGS, "placement": reply["placement"]}
    params = {"path": str(path), "kind": "basemap", "settings": settings, "reimport_of": source_id}
    await ok(session, "import.run", params)
    return reply


async def test_two_pairs_shift_turn_and_scale_the_drawing_and_a_second_move_follows_the_first(tmp_path):
    session, _design = await bend_session()
    path = tmp_path / "plan.dxf"
    write_drawing(path)
    source_id = await attach(session, path)

    def ends() -> tuple:
        entry = session.project.sources[source_id]
        line = next(p for p in entry.payloads.values() if getattr(p, "layer", "") == "DIMENSIONS")
        return tuple(tuple(point[:2].tolist()) for point in line.points[[0, -1]])

    before = ends()
    goal = [turned(point, math.radians(25.0), 1.5, before[0]) for point in before]
    pairs = [(*a, *b) for a, b in zip(before, goal, strict=True)]
    reply = await move(session, source_id, path, pairs)
    assert (reply["turn_deg"], reply["scale"]) == (pytest.approx(25.0), pytest.approx(1.5))
    assert reply["error_m"] < 1e-6 and reply["shift_m"] == pytest.approx(math.hypot(7.0, 3.0))
    assert np.allclose(ends(), goal, rtol=0.0, atol=1e-6)
    (text,) = [p for p in session.project.sources[source_id].payloads.values() if hasattr(p, "rotation_deg")]
    assert (text.rotation_deg, text.height_m) == (pytest.approx(25.0), pytest.approx(3.0))
    # one pair shifts it on, from where it lies now, and the drawing's own vertex is taken
    near = (goal[0][0] + 0.3, goal[0][1])
    reply = await move(session, source_id, path, [(*near, goal[0][0], goal[0][1] + 10.0)], snap_m=1.0)
    assert reply["snapped"][0] == pytest.approx(goal[0], abs=1e-6)
    assert np.allclose(ends(), [(e, n + 10.0) for e, n in goal], rtol=0.0, atol=1e-6)
    # an undo takes the last move back
    await ok(session, "history.undo", {})
    assert np.allclose(ends(), goal, rtol=0.0, atol=1e-6)


async def test_a_move_can_keep_the_size_and_bad_pairs_are_refused_by_key(tmp_path):
    session, _design = await bend_session()
    path = tmp_path / "plan.dxf"
    write_drawing(path)
    source_id = await attach(session, path)
    pairs = [(E0, N0, E0, N0), (E0 + 100.0, N0, E0 + 102.0, N0)]
    reply = await ok(session, "dxf.placement", {"source_id": source_id, "pairs": pairs, "keep_size": True})
    assert (reply["scale"], reply["error_m"]) == (pytest.approx(1.0), pytest.approx(1.0, abs=1e-6))
    for bad, key in (
        ([], "dxf_move.pairs"),
        ([pairs[0], (E0 + 0.01, N0, E0 + 5.0, N0)], "dxf_move.too_close"),
        ([pairs[0], (E0 + 0.2, N0, E0 + 5000.0, N0)], "import.placement"),
    ):
        error = await refused(session, "dxf.placement", {"source_id": source_id, "pairs": bad})
        assert error.key == key


async def test_a_file_changed_or_gone_on_disk_is_told(tmp_path):
    session, _design = await bend_session()
    path = tmp_path / "plan.dxf"
    write_drawing(path)
    source_id = await attach(session, path)

    async def state() -> str:
        (row,) = (await ok(session, "dxf.files"))["files"]
        assert (row["source_id"], row["path"]) == (source_id, str(path))
        return row["state"]

    assert await state() == "same"
    write_drawing(path, moved=1.0)
    assert await state() == "changed"
    await ok(
        session,
        "import.run",
        {"path": str(path), "kind": "basemap", "settings": SETTINGS, "reimport_of": source_id},
    )
    assert await state() == "same"
    path.unlink()
    assert await state() == "missing"
    assert file_state(Path("site.dxf"), "00") == "unknown"


# --- a line as a design -----------------------------------------------------------------------------------


@pytest.mark.parametrize(("layer", "north"), [("PLAN", 0.0), ("SKETCH", 100.0)])
async def test_a_drawn_line_arc_line_becomes_a_design_with_its_radius(tmp_path, layer, north):
    session, _design = await bend_session()
    path = tmp_path / "plan.dxf"
    write_drawing(path)
    source_id = await attach(session, path)
    found = await ok(session, "dxf.line_at", {"e": E0 + 50.0, "n": N0 + north + 2.0})
    assert (found["found"], found["layer"], found["source_id"]) == (True, layer, source_id)
    assert [item["kind"] for item in found["elements"]] == ["line", "arc", "line"]
    assert found["problem"] == "" and len(found["points"]) > 10
    made = await ok(
        session, "design.from_line", {"source_id": source_id, "key": found["key"], "name": "Drawn"}
    )
    assert made["elements"][1]["radius_m"] == pytest.approx(RADIUS, rel=1e-3)
    assert made["deviation_m"] == found["deviation_m"] <= 0.02
    entry = session.project.design_entry(made["design_id"])
    assert entry.design.name == "Drawn"
    alignment = junction_core.evaluation(session.project, entry).alignment
    middle = np.array(
        [[E0 + 100.0 + RADIUS * math.sin(TURN / 2), N0 + north + RADIUS * (1.0 - math.cos(TURN / 2))]]
    )
    _station, offset = project_xy(alignment, middle)
    assert abs(float(offset[0])) < 0.02
    await ok(session, "history.undo")
    assert session.project.design_entry(made["design_id"]) is None


async def test_a_reversed_line_starts_at_its_end_and_file_heights_make_the_profile(tmp_path):
    session, _design = await bend_session()
    path = tmp_path / "plan.dxf"
    write_drawing(path, z=231.5)
    source_id = await attach(session, path, height_mode="file")
    found = await ok(session, "dxf.line_at", {"e": E0 + 50.0, "n": N0})
    made = await ok(
        session,
        "design.from_line",
        {"source_id": source_id, "key": found["key"], "reverse": True, "station_start": 1000.0},
    )
    design = session.project.design_entry(made["design_id"]).design
    assert (design.pis[-1].e, design.pis[-1].n) == pytest.approx((E0, N0), abs=1e-3)
    assert design.station_start == 1000.0 and design.name == "PLAN"
    assert [vpi.height for vpi in design.vpis] == pytest.approx([231.5, 231.5])


async def test_no_line_near_a_hidden_layer_and_a_wrong_request(tmp_path):
    session, _design = await bend_session()
    path = tmp_path / "plan.dxf"
    write_drawing(path)
    source_id = await attach(session, path)
    point = {"e": E0 + 50.0, "n": N0 + 2.0}
    assert (await ok(session, "dxf.line_at", {**point, "radius_m": 1.0}))["found"] is False
    await ok(session, "source.update", {"source_id": source_id, "hidden_layers": ["PLAN"]})
    assert (await ok(session, "dxf.line_at", point))["found"] is False
    for key, params in {
        "from_line.point_or_key": {"e": 1.0},
        "from_line.tolerance": {**point, "tolerance_m": 0.0},
        "from_line.radius": {**point, "radius_m": -1.0},
        "from_line.unknown_line": {"source_id": source_id, "key": "nothing"},
    }.items():
        assert (await refused(session, "dxf.line_at", params)).key == key

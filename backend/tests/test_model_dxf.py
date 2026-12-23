"""The model as one DXF (T-283, contract 3, acceptance 1): the file is read again with ezdxf and compared with
the kernel's own geometry, never with the writer's."""

from __future__ import annotations

import math
from pathlib import Path

import ezdxf
import numpy as np
import pytest

from coypu_io_drawings import model_dxf
from coypu_io_drawings.model_dxf import ModelDrawing, ModelLayer, ModelPolyline, write_model_dxf
from coypu_kernel.cancel import Cancelled, CancelToken
from coypu_kernel.lrs import to_xyz
from coypu_kernel.messages import MessageError
from coypu_protocol.spec import ErrorCode
from fixtures.synthetic.junctions import kralupy_tracks, place
from fixtures.synthetic.placement import bend_session, ok, refused
from test_document_edits import Wire
from test_drawing_structure_outlines import _use_ground
from test_structure_authoring import build, straight_with_corridor

TURNOUT = "heavy_rail_turnout_r500_1in12"
MAST = "catenary_mast_assembly"
TIME = "2026-01-02T03:04:05"
MM = 1e-3


async def export(session, path: Path, **params) -> tuple[dict, ezdxf.document.Drawing]:
    result = await ok(session, "export.model_dxf", {"path": str(path), "time": TIME, **params})
    doc = ezdxf.readfile(path)
    assert not doc.audit().errors
    return result, doc


async def layers_with(session, **changes: dict) -> list[dict]:
    held = (await ok(session, "export.model_dxf_layers", {}))["layers"]
    return [{**layer, **changes.get(layer["key"], {})} for layer in held]


def alignment_of(session, design_id: str):
    from fixtures.synthetic.junctions import junction_core

    project = session.project
    return junction_core.evaluation(project, project.design_entry(design_id)).alignment


def on(doc, kind: str, layer: str) -> list:
    return list(doc.modelspace().query(f'{kind}[layer=="{layer}"]'))


def written(result: dict) -> dict[str, int]:
    return {row["key"]: row["entities"] for row in result["written"]}


async def test_the_axis_is_lines_and_arcs_whose_ends_are_the_elements_ends_within_a_millimetre(tmp_path):
    session, design_id = await bend_session()
    _result, doc = await export(session, tmp_path / "bend.dxf")
    horizontal = alignment_of(session, design_id).horizontal
    expected = {"line": [], "arc": []}
    for segment in horizontal.segments:
        expected[segment.kind].append((np.asarray(segment.start), np.asarray(segment.end), segment))
    lines, arcs = on(doc, "LINE", "ALIGNMENT"), on(doc, "ARC", "ALIGNMENT")
    assert len(lines) == len(expected["line"]) == 4 and len(arcs) == len(expected["arc"]) == 3
    for entity, (start, end, _segment) in zip(lines, expected["line"], strict=True):
        assert math.dist(tuple(entity.dxf.start)[:2], start) < MM
        assert math.dist(tuple(entity.dxf.end)[:2], end) < MM
    for entity, (start, end, segment) in zip(arcs, expected["arc"], strict=True):
        ends = (tuple(entity.start_point)[:2], tuple(entity.end_point)[:2])
        assert math.dist(ends[0], start if segment.curvature > 0 else end) < MM
        assert math.dist(ends[1], end if segment.curvature > 0 else start) < MM
        assert entity.dxf.radius == pytest.approx(1.0 / abs(segment.curvature), abs=1e-6)
        assert math.radians((entity.dxf.end_angle - entity.dxf.start_angle) % 360.0) * entity.dxf.radius == (
            pytest.approx(segment.length, abs=MM)
        )


async def test_a_transition_is_a_polyline_within_the_tolerance_of_the_clothoid(tmp_path):
    session, design_id = await bend_session()
    spiral = {"kind": "clothoid", "length": 80.0}
    await ok(
        session,
        "design.edit",
        {
            "design_id": design_id,
            "edit": {"kind": "set_transition", "index": 1, "entry": spiral, "exit": spiral},
        },
    )
    _result, doc = await export(session, tmp_path / "t.dxf", tolerance_m=0.002)
    horizontal = alignment_of(session, design_id).horizontal
    found = on(doc, "LWPOLYLINE", "ALIGNMENT")
    assert len(found) == 2
    dense = horizontal.point(np.linspace(horizontal.stations[0], horizontal.stations[-1], 200_000))
    for entity in found:
        points = np.array([point[:2] for point in entity.get_points()])
        middles = (points[:-1] + points[1:]) / 2.0
        for point in np.vstack([points, middles]):
            assert np.hypot(*(dense - point).T).min() < 0.002 + 0.01


async def test_rails_and_centre_line_lie_on_the_kernels_frames(tmp_path):
    session, design_id = await bend_session()
    _result, doc = await export(session, tmp_path / "3d.dxf", dimension="3d")
    alignment = alignment_of(session, design_id)
    gauge = alignment.gauge_mm / 1000.0 if hasattr(alignment, "gauge_mm") else 1.435
    dense = np.linspace(alignment.station_start, alignment.station_end, 400_000)
    for layer, offsets in (("TRACK_CENTRE", (0.0,)), ("RAIL", (gauge / 2, -gauge / 2))):
        lines = on(doc, "POLYLINE", layer)
        assert len(lines) == len(offsets)
        for entity, y in zip(sorted(lines, key=lambda line: line.dxf.handle), offsets, strict=True):
            ends = np.array([tuple(entity.vertices[k].dxf.location) for k in (0, -1)])
            wanted = [to_xyz(alignment, dense[[0, -1]], side) for side in {y, -y}]
            assert min(float(np.abs(ends - row).max()) for row in wanted) < MM


async def test_every_object_is_an_insert_with_its_name_type_and_station(tmp_path):
    session, design_id = await bend_session()
    stations = (100.0, 500.0, 1500.0)
    for station in stations:
        await ok(
            session,
            "object.place",
            {"ref": MAST, "placement": {"kind": "lrs", "alignment_id": design_id, "s": station, "y": 3.0}},
        )
    result, doc = await export(session, tmp_path / "objects.dxf")
    inserts = on(doc, "INSERT", "OBJECT")
    assert len(inserts) == written(result)["object"] == 3
    alignment = alignment_of(session, design_id)
    by_station = sorted(inserts, key=lambda insert: insert.dxf.insert.x)
    for insert, station in zip(by_station, stations, strict=True):
        held = {attribute.dxf.tag: attribute.dxf.text for attribute in insert.attribs}
        assert set(held) >= {"NAME", "TYPE", "STATION", "TRACK", "ID"}
        assert held["TRACK"] == "Bend" and held["NAME"] and held["TYPE"]
        assert float(held["STATION"].replace("km", "").strip()) * 1000.0 == pytest.approx(station, abs=0.01)
        at = to_xyz(alignment, np.array([station]), 3.0)[0]
        assert math.dist(tuple(insert.dxf.insert)[:2], at[:2]) < MM
        assert len(doc.blocks[insert.dxf.name].query("LWPOLYLINE")) >= 1
    assert len({insert.dxf.name for insert in inserts}) == 1, "one item and outline is one block"


async def test_two_exports_are_byte_equal_and_a_changed_model_is_not(tmp_path):
    session, design_id = await bend_session()
    paths = [tmp_path / name for name in ("a.dxf", "b.dxf", "c.dxf")]
    await export(session, paths[0])
    await export(session, paths[1])
    assert paths[0].read_bytes() == paths[1].read_bytes()
    await ok(
        session,
        "object.place",
        {"ref": MAST, "placement": {"kind": "lrs", "alignment_id": design_id, "s": 100.0, "y": 3.0}},
    )
    await export(session, paths[2])
    assert paths[0].read_bytes() != paths[2].read_bytes()


async def test_a_2d_file_is_flat_and_a_3d_file_holds_the_heights(tmp_path):
    session, _design = await bend_session()
    _result, flat = await export(session, tmp_path / "2d.dxf")
    assert all(entity.dxf.start.z == 0.0 for entity in on(flat, "LINE", "ALIGNMENT"))
    _result, solid = await export(session, tmp_path / "3d.dxf", dimension="3d")
    axis = on(solid, "POLYLINE", "ALIGNMENT")
    assert len(axis) == 1
    assert {round(vertex.dxf.location.z, 6) for vertex in axis[0].vertices} == {200.0}


async def test_a_range_keeps_what_stands_inside_it(tmp_path):
    session, design_id = await bend_session()
    for station in (100.0, 700.0):
        await ok(
            session,
            "object.place",
            {"ref": MAST, "placement": {"kind": "lrs", "alignment_id": design_id, "s": station, "y": 3.0}},
        )
    result, doc = await export(
        session, tmp_path / "range.dxf", alignment_id=design_id, station_from=50.0, station_to=350.0
    )
    assert written(result)["object"] == 1
    beyond = {"alignment_id": design_id, "station_from": 9000.0, "station_to": 9100.0}
    error = await refused(session, "export.model_dxf", {"path": str(tmp_path / "no.dxf"), **beyond})
    assert error.key == "dxf_model.nothing"
    alignment = alignment_of(session, design_id)
    line = on(doc, "LINE", "ALIGNMENT")[0]
    for end, station in ((line.dxf.start, 50.0), (line.dxf.end, 350.0)):
        assert math.dist(tuple(end)[:2], alignment.horizontal.point(np.array([station]))[0]) < MM


async def test_layers_are_renamed_coloured_and_left_out_by_the_map(tmp_path):
    session, _design = await bend_session()
    layers = await layers_with(session, alignment={"name": "OSY", "colour": "#010203"}, rail={"on": False})
    result, doc = await export(session, tmp_path / "map.dxf", layers=layers)
    assert doc.layers.get("OSY").rgb == (1, 2, 3)
    assert on(doc, "LINE", "OSY") and not on(doc, "LINE", "ALIGNMENT")
    assert "rail" not in written(result) and not on(doc, "LWPOLYLINE", "RAIL")


async def test_corridor_lines_structures_and_ground_have_layers_of_their_own(monkeypatch, tmp_path):
    _use_ground(monkeypatch)
    wire = Wire()
    design_id = await straight_with_corridor(wire)
    for family, span in (("bridge_beam_spans_max30", (150.0, 240.0)), ("noise_wall_3m", (1000.0, 1100.0))):
        await wire.ok(
            "structure.place",
            {"alignment_id": design_id, "s_from": span[0], "s_to": span[1], "family": family},
        )
    path = tmp_path / "before.dxf"
    before = await wire.ok("export.model_dxf", {"path": str(path)})
    assert "corridor" not in written(before)
    assert [row["key"] for row in before["left_out"]].count("dxf_model.corridor_not_built") == 1
    await build(wire, design_id)
    session = wire.session
    layers = await layers_with(session, terrain={"on": True}, contour={"on": True})
    result, doc = await export(session, tmp_path / "built.dxf", dimension="3d", layers=layers)
    counts = written(result)
    assert (
        counts["structure"] >= 2 and counts["corridor"] >= 2 and counts["toe"] >= 1 and counts["terrain"] > 0
    )
    names = {layer.dxf.name for layer in doc.layers}
    assert any(name.startswith("BREAKLINE_") for name in names)
    assert len(on(doc, "3DFACE", "TERRAIN_TRIANGLES")) == counts["terrain"]


async def test_a_junction_writes_its_points_and_the_rails_stop_at_it(tmp_path):
    session, design, _parallel = await kralupy_tracks(tmp_path / "k.coypub")
    before, _doc = await export(session, tmp_path / "before.dxf", alignment_id=design)
    await place(session, TURNOUT, design, 3000.0, hand="left")
    result, _doc = await export(session, tmp_path / "junction.dxf")
    counts = written(result)
    assert counts["junction"] >= 1 and counts["junction_rail"] >= 2
    assert counts["rail"] > written(before)["rail"]


async def test_the_refusals_name_their_reason(tmp_path):
    session, design_id = await bend_session()
    path = str(tmp_path / "x.dxf")
    cases = {
        "dxf_model.dimension": {"dimension": "4d"},
        "dxf_model.range": {"station_from": 5.0},
        "dxf_model.unknown_design": {"alignment_id": "0" * 32},
        "dxf_model.number_range": {"tolerance_m": 5.0},
        "dxf_model.layer_key": {"layers": [{"key": "spoons", "name": "A", "colour": "#000000"}]},
        "dxf_model.no_layers": {"layers": []},
        "dxf_model.layer_name": {
            "layers": await layers_with(session, rail={"name": "A/B"}),
        },
        "dxf_model.layer_two_colours": {"layers": await layers_with(session, rail={"name": "ALIGNMENT"})},
    }
    for key, params in cases.items():
        error = await refused(session, "export.model_dxf", {"path": path, **params})
        assert error.key == key, (key, error.message)
    assert not Path(path).exists()
    await ok(session, "export.model_dxf", {"path": path})
    flat = {"path": str(tmp_path / "flat.dxf"), "layers": await layers_with(session, terrain={"on": True})}
    assert [row["key"] for row in (await ok(session, "export.model_dxf", flat))["left_out"]] == [
        "dxf_model.triangles_need_3d"
    ]
    held = await refused(session, "export.model_dxf", {"path": path})
    assert held.code == ErrorCode.BAD_PARAMS
    await ok(session, "export.model_dxf", {"path": path, "overwrite": True})


def _one_line(count: int) -> ModelDrawing:
    points = np.column_stack([np.arange(count), np.zeros(count), np.zeros(count)]).astype(np.float64)
    return ModelDrawing((ModelLayer("a", "A", "#000000"),), (ModelPolyline("a", points),))


def test_a_file_past_the_vertex_limit_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(model_dxf, "MAX_VERTICES", 10)
    write_model_dxf(_one_line(10), tmp_path / "ok.dxf", three_d=False)
    with pytest.raises(MessageError) as caught:
        write_model_dxf(_one_line(11), tmp_path / "no.dxf", three_d=False)
    assert caught.value.key == "dxf_model.too_large"
    assert not (tmp_path / "no.dxf").exists()


def test_a_cancelled_write_leaves_no_file(tmp_path):
    token = CancelToken()
    token.cancel()
    with pytest.raises(Cancelled):
        write_model_dxf(_one_line(10), tmp_path / "no.dxf", three_d=False, cancel=token)
    assert list(tmp_path.iterdir()) == []

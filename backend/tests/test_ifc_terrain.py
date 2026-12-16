"""The terrain of the IFC export (ADR 0024 §9, T-225 acceptance 5 and 6): the terrain inside the corridor,
clipped
to the envelope buffered by the option, each vertex at the stack's height, one `IfcGeographicElement` per tile
contained in the site with a tile-local body, and no terrain element when the option is off.

The clipping is tested on an analytic synthetic terrain (`fixtures.synthetic.terrain.surface`), so every
height is
known exactly. The export tests use the repository's Kralupy fixture through the server.
"""

from __future__ import annotations

import time

import numpy as np
import pytest
import shapely

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, evaluate
from coypu_design.corridor import plan_centreline
from coypu_io_gis.envelope import EnvelopeOptions, corridor_envelope
from coypu_io_ifc import spatial, terrain
from coypu_io_ifc.view import ProjectInfo, TerrainTileInfo
from coypu_kernel.geometry.cant import RotationPivot
from coypu_kernel.modes import Mode
from coypu_kernel.terrain import TerrainGrid
from coypu_kernel.terrain_surface import GridSurface, TerrainStack
from coypu_server import ifc_terrain
from coypu_server.ifc_view import snapshot_of
from fixtures.synthetic.terrain import sample_irregular, surface
from test_document_edits import Wire, _add_terrain
from test_ifc_server import TIME, _kralupy, _open
from timing_budget import assert_median_within_budget, measuring

ifcopenshell = pytest.importorskip("ifcopenshell")

E0, N0, H0 = -745000.0, -1036000.0, 180.0
PROJECT_ID = "0a1b2c3d-0000-4000-8000-000000000001"
DESIGN_ID = "0a1b2c3d-0000-4000-8000-0000000000b1"
BUFFER_M = 50.0
TOLERANCE_M = 1e-6
AREA_TOLERANCE = 1e-3
TILE_EDGE_M = 512.0
TERRAIN_BUDGET_MS = 15_000.0


def _alignment(length_m: float = 600.0):
    """A straight track of `length_m` metres on the synthetic terrain's plane."""
    design = AlignmentDesign(
        DESIGN_ID,
        "Straight track",
        Mode.HEAVY_RAIL,
        0.0,
        pis=(PI(E0, N0, None), PI(E0 + length_m, N0, None)),
        vpis=(VPI(0.0, H0), VPI(length_m, H0)),
        chainage_breaks=(),
        pivot=RotationPivot.LOW_RAIL,
    )
    return evaluate(design)


def _grid_stack(alignment, cell_m: float = 2.0, margin_m: float = 150.0) -> TerrainStack:
    """One grid surface over the corridor plus `margin_m`, its heights the analytic surface at the cell
    centres."""
    points = np.asarray(plan_centreline(alignment), dtype=np.float64)
    low_e, low_n = points[:, 0].min() - margin_m, points[:, 1].min() - margin_m
    high_e, high_n = points[:, 0].max() + margin_m, points[:, 1].max() + margin_m
    cols = int(np.ceil((high_e - low_e) / cell_m))
    rows = int(np.ceil((high_n - low_n) / cell_m))
    origin_e, origin_n = low_e, low_n + rows * cell_m
    centres_e = origin_e + cell_m * (np.arange(cols) + 0.5)
    centres_n = origin_n - cell_m * (np.arange(rows) + 0.5)
    ee, nn = np.meshgrid(centres_e, centres_n)
    grid = TerrainGrid(origin_e, origin_n, cell_m, cell_m, surface(ee, nn))
    return TerrainStack((GridSurface(grid),))


def _envelope(alignment, buffer_m: float = BUFFER_M):
    return corridor_envelope([alignment], EnvelopeOptions(buffer_m=buffer_m))


def _tiles(stack: TerrainStack, alignment, buffer_m: float = BUFFER_M) -> tuple[TerrainTileInfo, ...]:
    return ifc_terrain.terrain_tiles(stack, [alignment], buffer_m)


def _corners(tiles) -> np.ndarray:
    """The corners of every triangle of every tile, as (k, 3, 3) E, N, H."""
    return np.concatenate([tile.vertices[tile.triangles] for tile in tiles])


def _planar_area(corners: np.ndarray) -> float:
    edge_a = corners[:, 1, :2] - corners[:, 0, :2]
    edge_b = corners[:, 2, :2] - corners[:, 0, :2]
    return float(np.abs(edge_a[:, 0] * edge_b[:, 1] - edge_a[:, 1] * edge_b[:, 0]).sum() / 2.0)


def _points_of(corners: np.ndarray) -> np.ndarray:
    return corners.reshape(-1, 3)


def test_a_triangle_crossing_the_envelope_is_clipped_not_kept_whole():
    """Mutant: a triangle that crosses the envelope's edge is kept whole. Every vertex of the clipped terrain
    then
    lies inside the envelope buffered by 1e-6 m."""
    alignment = _alignment()
    stack = _grid_stack(alignment)
    envelope = _envelope(alignment)
    tiles = _tiles(stack, alignment)
    assert tiles
    vertices = _points_of(_corners(tiles))
    inside = shapely.covers(envelope.buffer(TOLERANCE_M), shapely.points(vertices[:, :2]))
    assert inside.all(), f"{int((~inside).sum())} vertices lie outside the buffered envelope"


def test_each_vertex_height_is_the_stack_height_to_a_micrometre():
    alignment = _alignment()
    stack = _grid_stack(alignment)
    vertices = _points_of(_corners(_tiles(stack, alignment)))
    expected = stack.heights(vertices[:, 0], vertices[:, 1])
    assert np.isfinite(expected).all()
    assert np.max(np.abs(vertices[:, 2] - expected)) <= TOLERANCE_M


def test_the_plan_area_is_the_envelope_area_inside_the_terrain_extent():
    alignment = _alignment()
    stack = _grid_stack(alignment)
    area = _planar_area(_corners(_tiles(stack, alignment)))
    expected = _envelope(alignment).intersection(shapely.box(*stack.bounds())).area
    assert expected > 0.0
    assert abs(area - expected) <= AREA_TOLERANCE * expected


def test_the_tiles_lie_on_the_terrain_tile_grid_and_no_alignment_gives_none():
    alignment = _alignment()
    stack = _grid_stack(alignment)
    for tile in _tiles(stack, alignment):
        low_e, low_n = tile.ix * TILE_EDGE_M, tile.iy * TILE_EDGE_M
        high_e, high_n = low_e + TILE_EDGE_M, low_n + TILE_EDGE_M
        assert (tile.vertices[:, 0] >= low_e - TOLERANCE_M).all()
        assert (tile.vertices[:, 0] <= high_e + TOLERANCE_M).all()
        assert (tile.vertices[:, 1] >= low_n - TOLERANCE_M).all()
        assert (tile.vertices[:, 1] <= high_n + TOLERANCE_M).all()
    assert ifc_terrain.terrain_tiles(stack, [], BUFFER_M) == ()


def _site_file(tiles: tuple[TerrainTileInfo, ...], origin=(E0, N0, H0)):
    file = spatial.new_file(ifcopenshell, "COYPU Builder", TIME, "terrain.ifc")
    project = ProjectInfo(PROJECT_ID, "Fixture", "EPSG:5514", "Bpv", origin)
    skeleton = spatial.build(file, project, {"heavy_rail"})
    count = terrain.write(skeleton, tiles, origin)
    return skeleton, count


def test_each_tile_is_one_geographic_element_in_the_site_with_a_tile_local_body():
    alignment = _alignment()
    stack = _grid_stack(alignment)
    tiles = _tiles(stack, alignment)
    skeleton, count = _site_file(tiles)
    file = skeleton.file
    assert count == len(tiles) == len(file.by_type("IfcGeographicElement"))
    containment = file.by_type("IfcRelContainedInSpatialStructure")
    assert len(containment) == 1
    assert containment[0].RelatingStructure == skeleton.site
    assert len(containment[0].RelatedElements) == len(tiles)
    base = np.asarray([E0, N0, H0])
    for tile in tiles:
        path = skeleton.gid(f"terrain/{tile.ix}/{tile.iy}")
        element = next(e for e in file.by_type("IfcGeographicElement") if e.GlobalId == path)
        assert element.PredefinedType == "TERRAIN"
        location = np.asarray(
            element.ObjectPlacement.RelativePlacement.Location.Coordinates, dtype=np.float64
        )
        body = element.Representation.Representations[0].Items[0]
        local = np.asarray(body.Coordinates.CoordList, dtype=np.float64)
        assert np.max(np.abs(local + location - (tile.vertices - base))) <= 1e-9
        assert (local.min(axis=0) >= -1e-9).all()
        assert np.allclose(local.min(axis=0), 0.0, atol=1e-9)
        assert [tuple(index) for index in body.CoordIndex] == [
            tuple(int(v) + 1 for v in t) for t in tile.triangles
        ]


def test_the_terrain_tiles_name_their_own_tile_index_in_their_path():
    alignment = _alignment()
    stack = _grid_stack(alignment)
    tiles = _tiles(stack, alignment)
    skeleton, _count = _site_file(tiles)
    paths = {e.GlobalId for e in skeleton.file.by_type("IfcGeographicElement")}
    assert paths == {skeleton.gid(f"terrain/{tile.ix}/{tile.iy}") for tile in tiles}


async def test_the_export_without_the_option_writes_no_terrain_element(tmp_path):
    wire = Wire()
    await _kralupy(wire)
    out = tmp_path / "out" / "plain.ifc"
    out.parent.mkdir()
    await wire.ok("ifc.export", {"path": str(out), "options": {"time": TIME}})
    assert len(_open(out).by_type("IfcGeographicElement")) == 0


async def test_the_option_with_no_terrain_writes_none_and_warns(tmp_path):
    wire = Wire()
    await _kralupy(wire)
    out = tmp_path / "out" / "bare.ifc"
    out.parent.mkdir()
    result = await wire.ok("ifc.export", {"path": str(out), "options": {"time": TIME, "terrain": True}})
    assert len(_open(out).by_type("IfcGeographicElement")) == 0
    assert [ref["key"] for ref in result["warning_refs"]] == ["ifc.no_terrain"]


def _corridor_points(alignment, margin_m: float = 300.0, spacing_m: float = 25.0) -> np.ndarray:
    points = np.asarray(plan_centreline(alignment), dtype=np.float64)
    bbox = (
        points[:, 0].min() - margin_m,
        points[:, 1].min() - margin_m,
        points[:, 0].max() + margin_m,
        points[:, 1].max() + margin_m,
    )
    return sample_irregular(bbox, spacing_m, seed=3)


async def test_the_option_with_terrain_writes_tiles_that_validate(tmp_path):
    wire = Wire()
    await _kralupy(wire)
    track = next(
        item for item in snapshot_of(wire.project, None).entities() if item.role == "track" and item.alignment
    )
    _add_terrain(wire, "Ground", _corridor_points(track.alignment), 25.0)
    out = tmp_path / "out" / "terrain.ifc"
    out.parent.mkdir()
    result = await wire.ok("ifc.export", {"path": str(out), "options": {"time": TIME, "terrain": True}})
    assert result["warnings"] == []
    assert len(_open(out).by_type("IfcGeographicElement")) >= 1
    report = await wire.ok("ifc.validate", {"path": str(out)})
    assert report["findings"] == []


def test_the_buffer_is_fifty_metres_by_default_and_above_zero_at_most_five_thousand():
    assert terrain.DEFAULT_BUFFER_M == 50.0
    assert terrain.buffer_ok(50.0) and terrain.buffer_ok(5000.0)
    assert not terrain.buffer_ok(0.0) and not terrain.buffer_ok(5000.5)


def test_the_terrain_of_a_one_metre_grid_with_a_fifty_metre_buffer_takes_at_most_fifteen_seconds():
    alignment = _alignment(length_m=400.0)
    stack = _grid_stack(alignment, cell_m=1.0, margin_m=80.0)
    times_ms: list[float] = []
    with measuring():
        for _ in range(3):
            started = time.perf_counter()
            _site_file(_tiles(stack, alignment))
            times_ms.append((time.perf_counter() - started) * 1000.0)
    assert_median_within_budget(times_ms, TERRAIN_BUDGET_MS, "the terrain of a 1 m grid with a 50 m buffer")


def test_the_terrain_element_list_is_empty_when_no_tile_is_given():
    skeleton, count = _site_file(())
    assert count == 0
    assert len(skeleton.file.by_type("IfcGeographicElement")) == 0

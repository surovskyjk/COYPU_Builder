"""T-151, Part A: buildings as LOD1 blocks (`io/mesh/buildings.py`, `io/mesh/context_mesh.py`).

Walls per ring edge with holes, roofs triangulated with holes open, the winding of Godot's front faces, the
surface-model sampling and the builder registry. Synthetic footprints only; the terrain is a flat or stepped
test surface.
"""

from __future__ import annotations

import logging
import math
import time

import numpy as np
import pytest
from shapely import Polygon, contains_xy

from coypu_builder.domain.buildings import STOREY_M
from coypu_builder.domain.context import ContextFeature, GeometryType
from coypu_builder.domain.crs import BasePoint
from coypu_builder.domain.sources import ImportSettings, SourceKind
from coypu_builder.domain.terrain_surface import TerrainStack
from coypu_builder.io.mesh import buildings as building_mesh
from coypu_builder.io.mesh.buildings import build_buildings, footprint_samples, wall_quads
from coypu_builder.io.mesh.context_mesh import (
    MAX_REPAIR_VERTICES,
    MAX_TRIANGULATE_VERTICES,
    MESH_BUILDERS,
    THIN_TOLERANCES_M,
    DrapedFeature,
    MeshBakeTimeout,
    footprint_geometry,
    thin_rings,
    triangulate_footprint,
)
from coypu_builder.server.context import mesh_context

CENTRE = (15.0, 15.0)
BASE = BasePoint(CENTRE[0], CENTRE[1], 100.0)  # at the building, so float32 keeps the areas exact


class Flat:
    """A height surface over the whole plane, or over a box (NaN elsewhere)."""

    def __init__(self, height: float, box: tuple[float, float, float, float] | None = None):
        self.height = height
        self.box = box

    def heights(self, e, n):
        e = np.asarray(e, dtype=np.float64)
        n = np.asarray(n, dtype=np.float64)
        out = np.full(e.shape, self.height, dtype=np.float64)
        if self.box is not None:
            min_e, min_n, max_e, max_n = self.box
            outside = (e < min_e) | (e > max_e) | (n < min_n) | (n > max_n)
            out[outside] = np.nan
        return out

    def bounds(self):
        return (-1e9, -1e9, 1e9, 1e9)


class Ramp:
    """Ground that rises 10 cm per metre eastwards."""

    def heights(self, e, n):
        return 100.0 + 0.1 * np.asarray(e, dtype=np.float64)

    def bounds(self):
        return (-1e9, -1e9, 1e9, 1e9)


def _polygon(rings: list[list[tuple[float, float]]], key: str = "b", attributes=None, subclass="building"):
    coords = np.vstack([np.asarray(ring, dtype=np.float64) for ring in rings])
    starts = np.cumsum([0] + [len(ring) for ring in rings[:-1]]).astype(np.int32)
    return ContextFeature(
        key,
        GeometryType.POLYGON,
        coords,
        starts,
        np.array([0], dtype=np.int32),
        {"height": "6"} if attributes is None else attributes,
        (float(rings[0][0][0]), float(rings[0][0][1])),
        subclass,
    )


def _square(box: tuple[float, float, float, float], key: str = "b", attributes=None) -> ContextFeature:
    min_e, min_n, max_e, max_n = box
    shell = [(min_e, min_n), (max_e, min_n), (max_e, max_n), (min_e, max_n)]
    return _polygon([shell], key, attributes)


def _square_with_hole() -> ContextFeature:
    shell = [(10.0, 10.0), (20.0, 10.0), (20.0, 20.0), (10.0, 20.0)]
    hole = [(13.0, 13.0), (17.0, 13.0), (17.0, 17.0), (13.0, 17.0)]
    return _polygon([shell, hole])


def _draped(feature: ContextFeature, heights=None, key: str = "g1", source: str = "s") -> DrapedFeature:
    if heights is None:
        heights = np.full(feature.vertex_count, 100.0)
    return DrapedFeature(key, source, feature, np.asarray(heights, dtype=np.float64))


def _context(stack=None, settings=None, base=BASE):
    stack = stack if stack is not None else TerrainStack((Flat(100.0),))
    return mesh_context(stack, base, 0, 0, [], settings or {"s": ImportSettings()})


def _build(draped, context=None):
    return build_buildings(draped, context if context is not None else _context())


def _godot_triangles(surface) -> np.ndarray:
    return surface.positions.astype(np.float64)[surface.indices.astype(np.int64).reshape(-1, 3)]


# --- the LOD1 block of a square with a square hole ----------------------------------------------------------


def test_a_square_with_a_square_hole_gives_eight_walls_and_one_roof():
    mesh = _build([_draped(_square_with_hole())])
    walls, roofs = mesh.surfaces
    assert (walls.name, roofs.name) == ("walls", "roofs")
    assert len(walls.positions) == 8 * 4 and len(walls.indices) == 8 * 6
    assert len(roofs.positions) // 3 == len(roofs.indices) // 3


def test_the_roof_area_equals_the_footprint_area_with_the_hole_open():
    feature = _square_with_hole()
    roofs = _build([_draped(feature)]).surfaces[1]
    tri = _godot_triangles(roofs)
    # Godot axes: plan is (x, -z). The area of each triangle in plan.
    plan = np.stack([tri[:, :, 0], -tri[:, :, 2]], axis=2)
    a, b, c = plan[:, 0], plan[:, 1], plan[:, 2]
    area = 0.5 * np.abs((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1]))
    footprint_area = 10.0 * 10.0 - 4.0 * 4.0
    assert float(area.sum()) == pytest.approx(footprint_area, rel=1e-6)


def test_wall_normals_point_out_of_the_solid_and_hole_walls_into_the_courtyard():
    walls = _build([_draped(_square_with_hole())]).surfaces[0]
    tri = _godot_triangles(walls)
    centre = np.array([CENTRE[0], 0.0, -CENTRE[1]])
    normals = walls.normals.astype(np.float64)
    for quad in range(8):
        vertices = walls.positions[quad * 4 : quad * 4 + 4].astype(np.float64)
        normal = normals[quad * 4]
        midpoint = vertices.mean(axis=0) - centre
        midpoint[1] = 0.0
        distance = float(np.hypot(midpoint[0], midpoint[2]))
        outward = float(normal[0] * midpoint[0] + normal[2] * midpoint[2])
        assert np.allclose(normal[1], 0.0)
        if distance > 3.5:  # the exterior edges are 5 m from the centre, the hole's 2 m
            assert outward > 0.0
        else:
            assert outward < 0.0
    assert tri.shape[0] == 16


def test_roof_normals_point_up_and_wall_normals_are_flat_and_unit():
    walls, roofs = _build([_draped(_square_with_hole())]).surfaces
    assert np.allclose(roofs.normals, [0.0, 1.0, 0.0])
    assert np.allclose(np.linalg.norm(walls.normals.astype(np.float64), axis=1), 1.0, atol=1e-6)
    assert np.all(walls.normals[:, 1] == 0.0)


@pytest.mark.parametrize("surface_index", [0, 1])
def test_every_triangle_is_a_godot_front_face_clockwise_seen_from_outside(surface_index):
    """The standard cross product of a front face points into the solid, opposite to its outward normal: the
    same
    convention as `client/scene/terrain/heightfield_mesh.gd`, whose top faces are front faces with normal
    up."""
    surface = _build([_draped(_square_with_hole())]).surfaces[surface_index]
    tri = _godot_triangles(surface)
    cross = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    normal = surface.normals.astype(np.float64)[surface.indices.astype(np.int64).reshape(-1, 3)[:, 0]]
    assert np.all(np.sum(cross * normal, axis=1) < 0.0)


def test_every_index_is_in_range_and_the_object_ranges_are_whole_triangles():
    draped = [_draped(_square_with_hole(), key="a"), _draped(_square((30, 30, 34, 34)), key="b")]
    mesh = _build(draped)
    for surface in mesh.surfaces:
        assert surface.indices.max() < len(surface.positions)
        ranges = surface.object_ranges
        assert len(ranges) == len(mesh.objects) + 1
        assert ranges[-1] == len(surface.indices)
        assert np.all(np.diff(ranges) >= 0) and np.all(ranges % 3 == 0)


def test_a_wall_quad_is_flat_along_its_edge_with_its_normal_outward_for_a_clockwise_ring():
    ring = np.array([[0.0, 0.0], [0.0, 5.0], [5.0, 5.0], [5.0, 0.0]])  # clockwise: the solid lies outside it
    corners, normals = wall_quads(building_mesh._solid_on_left(ring, exterior=True), 0.0, 3.0)
    assert len(corners) == 4
    midpoint = corners[:, :2, :2].mean(axis=1)
    for edge in range(4):
        assert float(np.dot(normals[edge, :2], midpoint[edge] - np.array([2.5, 2.5]))) > 0.0


# --- the levels ---------------------------------------------------------------------------------------------


def test_on_a_slope_the_foot_is_the_lowest_vertex_and_the_roof_the_median_plus_the_height():
    feature = _square((0.0, 10.0, 10.0, 20.0), attributes={"height": "12"})
    context = _context(stack=TerrainStack((Ramp(),)), base=BasePoint(5.0, 15.0, 100.0))
    heights = 100.0 + 0.1 * feature.coords[:, 0]
    mesh = build_buildings([_draped(feature, heights=heights)], context)
    summary = mesh.objects[0]
    assert summary["foot_y"] == pytest.approx(0.0)  # the lowest corner is at E = 0, height 100, base 100
    assert summary["roof_y"] == pytest.approx(np.median(heights) + 12.0 - 100.0)
    walls = mesh.surfaces[0]
    assert float(walls.positions[:, 1].min()) == pytest.approx(0.0, abs=1e-4)


def test_the_levels_of_a_building_are_in_the_summary_relative_to_the_base_point():
    mesh = _build([_draped(_square((10.0, 10.0, 20.0, 20.0)), heights=np.full(4, 100.5))])
    summary = mesh.objects[0]
    assert summary["foot_y"] == pytest.approx(0.5)
    assert summary["roof_y"] == pytest.approx(0.5 + 6.0)
    assert summary["height_m"] == 6.0 and summary["height_rule"] == "attribute"


# --- the sampling of the surface model ----------------------------------------------------------------------


def test_a_square_footprint_is_sampled_on_whole_metres_and_holes_are_excluded():
    feature = _square_with_hole()
    polygons = building_mesh.feature_polygons(feature)
    points = footprint_samples(footprint_geometry(polygons), feature.anchor)
    assert np.all(points == np.round(points))
    footprint = Polygon(polygons[0][0], polygons[0][1:])
    assert np.all(contains_xy(footprint, points[:, 0], points[:, 1]))
    assert len(points) == 81 - 25  # the 9 x 9 whole metres inside the outer ring, less the 5 x 5 of the hole


def test_a_footprint_takes_at_most_400_samples_at_a_widened_spacing():
    for size in (100.0, 1000.0):
        feature = _square((0.0, 0.0, size, size))
        points = footprint_samples(footprint_geometry(building_mesh.feature_polygons(feature)), (1.0, 1.0))
        assert 0 < len(points) <= 400


def test_the_anchor_stands_in_when_the_grid_gives_no_sample():
    sliver = _polygon([[(0.2, 0.2), (0.8, 0.2), (0.5, 0.8)]])
    points = footprint_samples(footprint_geometry(building_mesh.feature_polygons(sliver)), sliver.anchor)
    assert points.tolist() == [list(sliver.anchor)]


def test_a_surface_model_15_m_above_the_ground_gives_a_surface_height_of_15_m():
    ground = Flat(100.0)
    model = Flat(115.0, box=(0.0, 0.0, 40.0, 40.0))
    stack = TerrainStack((model, ground), surface_model=(True, False))
    untagged = _square((10.0, 10.0, 20.0, 20.0), attributes={})
    mesh = build_buildings([_draped(untagged)], _context(stack=stack))
    summary = mesh.objects[0]
    assert summary["height_rule"] == "surface"
    assert summary["height_m"] == pytest.approx(15.0)
    assert set(summary["inputs"]) == {"samples", "valid_samples"}
    assert summary["inputs"]["valid_samples"] == summary["inputs"]["samples"]


def test_without_a_surface_model_the_surface_rule_costs_nothing(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("no surface model: nothing is sampled")

    monkeypatch.setattr(building_mesh, "footprint_samples", refuse)
    mesh = _build([_draped(_square((10.0, 10.0, 20.0, 20.0), attributes={}))])
    assert mesh.objects[0]["height_rule"] == "default"
    assert mesh.objects[0]["height_m"] == 9.0


def test_a_building_with_a_height_attribute_is_not_sampled(monkeypatch):
    calls: list[int] = []
    real = building_mesh.footprint_samples

    def spy(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(building_mesh, "footprint_samples", spy)
    model = Flat(115.0)
    stack = TerrainStack((model, Flat(100.0)), surface_model=(True, False))
    tagged = _square((10.0, 10.0, 20.0, 20.0), key="tagged")
    untagged = _square((25.0, 25.0, 30.0, 30.0), key="untagged", attributes={})
    mesh = build_buildings([_draped(tagged, key="t"), _draped(untagged, key="u")], _context(stack=stack))
    assert calls == [1]  # the one without an attribute
    assert [o["height_rule"] for o in mesh.objects] == ["attribute", "surface"]


def test_the_settings_of_the_source_name_the_height_and_floors_attributes():
    feature = _square((10.0, 10.0, 20.0, 20.0), attributes={"hoehe": "12", "height": "30"})
    settings = {"s": ImportSettings(height_attribute="hoehe")}
    mesh = _build([_draped(feature)], _context(settings=settings))
    assert mesh.objects[0]["height_m"] == 12.0
    floors = _square((10.0, 10.0, 20.0, 20.0), attributes={"storeys": "4"})
    settings = {"s": ImportSettings(floors_attribute="storeys")}
    mesh = _build([_draped(floors)], _context(settings=settings))
    assert mesh.objects[0]["height_m"] == 4 * STOREY_M
    assert mesh.objects[0]["height_rule"] == "floors"


# --- what is skipped, and the summaries ---------------------------------------------------------------------


def test_points_and_lines_are_skipped_and_not_extruded():
    point = ContextFeature("p", GeometryType.POINT, np.array([[12.0, 12.0]]), np.array([0], np.int32),
                           np.empty(0, np.int32), {}, (12.0, 12.0))  # fmt: skip
    line = ContextFeature("l", GeometryType.LINE, np.array([[10.0, 10.0], [20.0, 20.0]]),
                          np.array([0], np.int32), np.empty(0, np.int32), {}, (15.0, 15.0))  # fmt: skip
    mesh = _build([_draped(point, key="p"), _draped(line, key="l"), _draped(_square((1, 1, 3, 3)), key="b")])
    assert mesh.skipped == 2
    assert len(mesh.objects) == 1 and mesh.objects[0]["id"] == "b"


def test_a_polygon_after_a_line_and_a_point_gives_the_same_block_as_without_them():
    point = ContextFeature("p", GeometryType.POINT, np.array([[12.0, 12.0]]), np.array([0], np.int32),
                           np.empty(0, np.int32), {}, (12.0, 12.0))  # fmt: skip
    line = ContextFeature("l", GeometryType.LINE, np.array([[10.0, 10.0], [20.0, 20.0]]),
                          np.array([0], np.int32), np.empty(0, np.int32), {}, (15.0, 15.0))  # fmt: skip
    first, second = _square((1, 1, 3, 3)), _square((5, 5, 7, 7), key="c")
    mixed = _build([_draped(first, key="a"), _draped(line, key="l"), _draped(second, key="c"),
                    _draped(point, key="p")])  # fmt: skip
    alone = _build([_draped(first, key="a"), _draped(second, key="c")])
    assert mixed.skipped == 2
    assert [o["id"] for o in mixed.objects] == ["a", "c"]
    for got, want in zip(mixed.surfaces, alone.surfaces, strict=True):
        assert got.name == want.name
        assert np.array_equal(got.positions, want.positions)
        assert np.array_equal(got.indices, want.indices)
        assert np.array_equal(got.object_ranges, want.object_ranges)


def test_a_footprint_whose_roof_cannot_be_triangulated_keeps_its_walls_and_is_counted_not_logged(caplog):
    collinear = _polygon([[(10.0, 10.0), (15.0, 10.0), (20.0, 10.0)]])
    with caplog.at_level(logging.DEBUG):
        mesh = _build([_draped(collinear)])
    walls, roofs = mesh.surfaces
    assert len(walls.indices) > 0 and len(roofs.indices) == 0
    assert list(roofs.object_ranges) == [0, 0]
    assert mesh.roofless == 1
    assert not [record for record in caplog.records if record.levelno >= logging.WARNING]


def test_the_summary_carries_the_inputs_the_rule_used():
    mesh = _build([_draped(_square((10.0, 10.0, 20.0, 20.0), attributes={"building:levels": "4"}))])
    summary = mesh.objects[0]
    assert summary["inputs"] == {
        "floors": 4,
        "storey_m": STOREY_M,
        "attribute": "building:levels",
        "value": "4",
    }
    assert summary["subclass"] == "building" and summary["source_id"] == "s"


def test_the_triangulation_helper_gives_clockwise_triangles_that_cover_the_footprint():
    triangles = triangulate_footprint(footprint_geometry(building_mesh.feature_polygons(_square_with_hole())))
    assert triangles is not None and len(triangles) == 8
    a, b, c = triangles[:, 0], triangles[:, 1], triangles[:, 2]
    signed = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    assert np.all(signed < 0.0)


# --- the registry -------------------------------------------------------------------------------------------


def test_the_buildings_builder_is_the_only_one_registered_and_it_is_dispatched_by_kind():
    assert set(MESH_BUILDERS) == {SourceKind.BUILDINGS}
    assert MESH_BUILDERS[SourceKind.BUILDINGS] is build_buildings
    assert SourceKind.VEGETATION not in MESH_BUILDERS and SourceKind.WATER not in MESH_BUILDERS


# --- crafted and large footprints (decision 1) --------------------------------------------------------------


def _star(n: int, radius: float = 50.0) -> np.ndarray:
    """The star polygon {n/(n//2 - 1)} as an open (n, 2) ring: self-crossing, so invalid."""
    k = n // 2 - 1
    angle = 2.0 * np.pi * (np.arange(n) * k % n) / n
    return np.column_stack([CENTRE[0] + radius * np.cos(angle), CENTRE[1] + radius * np.sin(angle)])


def _plan_area(surface) -> float:
    """The area of a surface's triangles in plan: Godot's (x, -z)."""
    tri = _godot_triangles(surface)
    plan = np.stack([tri[:, :, 0], -tri[:, :, 2]], axis=2)
    a, b, c = plan[:, 0], plan[:, 1], plan[:, 2]
    cross = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    return float(0.5 * np.abs(cross).sum())


def test_a_121_vertex_star_footprint_is_repaired_and_bakes_in_under_two_seconds():
    feature = _polygon([_star(121)])
    start = time.perf_counter()
    mesh = _build([_draped(feature)])
    assert time.perf_counter() - start < 2.0
    assert mesh.roofless == 0 and len(mesh.surfaces[1].indices) > 0


def test_an_invalid_footprint_over_the_repair_cap_gives_walls_and_no_roof():
    mesh = _build([_draped(_polygon([_star(MAX_REPAIR_VERTICES + 1)]))])
    walls, roofs = mesh.surfaces
    assert len(walls.indices) > 0 and len(roofs.indices) == 0
    assert mesh.roofless == 1


def test_a_valid_footprint_is_never_capped_by_the_repair_limit():
    angles = np.linspace(0.0, 2.0 * np.pi, 3 * MAX_REPAIR_VERTICES, endpoint=False)
    ring = np.column_stack([CENTRE[0] + 20.0 * np.cos(angles), CENTRE[1] + 20.0 * np.sin(angles)])
    mesh = _build([_draped(_polygon([ring]))])
    assert mesh.roofless == 0 and len(mesh.surfaces[1].indices) > 0


def test_each_footprint_is_repaired_once_for_both_the_roof_and_the_sampler(monkeypatch):
    calls: list[int] = []
    real = building_mesh.footprint_geometry

    def counting(polygons):
        calls.append(1)
        return real(polygons)

    monkeypatch.setattr(building_mesh, "footprint_geometry", counting)
    stack = TerrainStack((Flat(115.0), Flat(100.0)), surface_model=(True, False))
    draped = [_draped(_square((10.0, 10.0, 20.0, 20.0), key="a", attributes={})),
              _draped(_square((30.0, 30.0, 40.0, 40.0), key="b", attributes={}))]  # fmt: skip
    mesh = build_buildings(draped, _context(stack=stack))
    assert len(calls) == 2 and [o["height_rule"] for o in mesh.objects] == ["surface", "surface"]


def test_a_bake_past_its_deadline_stops_between_buildings():
    context = mesh_context(
        TerrainStack((Flat(100.0),)), BASE, 0, 0, [], {"s": ImportSettings()}, deadline=time.monotonic() - 1.0
    )
    with pytest.raises(MeshBakeTimeout):
        build_buildings([_draped(_square((10.0, 10.0, 20.0, 20.0)))], context)


# --- the roof and the walls of crafted shapes -------------------------------------------------------------


def test_the_roof_of_a_concave_l_shape_has_no_triangle_outside_the_polygon():
    outline = [(10.0, 10.0), (30.0, 10.0), (30.0, 20.0), (20.0, 20.0), (20.0, 30.0), (10.0, 30.0)]
    roofs = _build([_draped(_polygon([outline]))]).surfaces[1]
    tri = _godot_triangles(roofs)
    east = tri[:, :, 0].mean(axis=1)
    north = -tri[:, :, 2].mean(axis=1)
    assert np.all(contains_xy(Polygon(outline), east, north))
    assert _plan_area(roofs) == pytest.approx(300.0, rel=1e-6)


def test_a_hole_that_crosses_its_shell_gives_the_area_of_the_structure_repair():
    shell = [(10.0, 10.0), (30.0, 10.0), (30.0, 30.0), (10.0, 30.0)]
    hole = [(25.0, 8.0), (35.0, 8.0), (35.0, 25.0), (25.0, 25.0)]
    roofs = _build([_draped(_polygon([shell, hole]))]).surfaces[1]
    assert _plan_area(roofs) == pytest.approx(325.0, rel=1e-6)


def test_a_terrain_change_moves_the_feet_and_the_roof_of_the_block():
    feature = _square((10.0, 10.0, 20.0, 20.0))
    low = _build([_draped(feature, heights=np.full(4, 100.0))])
    high = _build([_draped(feature, heights=np.full(4, 102.5))])
    assert low.objects[0]["foot_y"] == pytest.approx(0.0)
    assert high.objects[0]["foot_y"] == pytest.approx(2.5)
    assert high.objects[0]["roof_y"] - low.objects[0]["roof_y"] == pytest.approx(2.5)
    assert float(high.surfaces[0].positions[:, 1].min()) == pytest.approx(2.5, abs=1e-4)


# --- the surface model, per kind of source (decision 3) -------------------------------------------------


@pytest.mark.parametrize("order", ["model_first", "ground_first"])
def test_the_surface_rule_takes_each_surface_from_its_own_kind_whatever_the_order_in_the_stack(order):
    model, ground = Flat(115.0, box=(0.0, 0.0, 40.0, 40.0)), Flat(100.0)
    if order == "model_first":
        stack = TerrainStack((model, ground), surface_model=(True, False))
    else:
        stack = TerrainStack((ground, model), surface_model=(False, True))
    mesh = build_buildings([_draped(_square((10.0, 10.0, 20.0, 20.0), attributes={}))], _context(stack=stack))
    assert mesh.objects[0]["height_rule"] == "surface"
    assert mesh.objects[0]["height_m"] == pytest.approx(15.0)


def test_a_surface_model_that_covers_part_of_a_footprint_counts_only_the_samples_it_covers():
    model = Flat(115.0, box=(0.0, 0.0, 15.0, 40.0))
    stack = TerrainStack((model, Flat(100.0)), surface_model=(True, False))
    mesh = build_buildings([_draped(_square((10.0, 10.0, 25.0, 20.0), attributes={}))], _context(stack=stack))
    inputs = mesh.objects[0]["inputs"]
    assert 0 < inputs["valid_samples"] < inputs["samples"]
    assert mesh.objects[0]["height_m"] == pytest.approx(15.0)


def test_a_surface_model_gives_the_height_before_the_storey_count_is_used():
    stack = TerrainStack((Flat(115.0, box=(0.0, 0.0, 40.0, 40.0)), Flat(100.0)), surface_model=(True, False))
    feature = _square((10.0, 10.0, 20.0, 20.0), attributes={"building:levels": "4"})
    summary = build_buildings([_draped(feature)], _context(stack=stack)).objects[0]
    assert summary["height_rule"] == "surface"
    assert summary["height_m"] == pytest.approx(15.0)


def test_a_huge_number_in_an_attribute_falls_through_instead_of_failing_the_tile():
    feature = _square((10.0, 10.0, 20.0, 20.0), attributes={"height": 10**400, "building:levels": "4"})
    summary = _build([_draped(feature)]).objects[0]
    assert summary["height_rule"] == "floors" and summary["height_m"] == pytest.approx(4 * STOREY_M)


# --- the repair cap's value and the deadline (T-151 A, fix round 2, items 1, 4) ---


def test_the_repair_cap_is_at_most_200_and_the_worst_star_at_it_repairs_in_under_half_a_second():
    assert MAX_REPAIR_VERTICES <= 200
    start = time.perf_counter()
    footprint_geometry([[_star(MAX_REPAIR_VERTICES)]])
    assert time.perf_counter() - start < 0.5


def test_the_deadline_is_checked_before_each_footprint_is_sampled(monkeypatch):
    calls: list[int] = []
    sampled: list[int] = []
    real_samples = building_mesh.footprint_samples

    def expire_on_the_second_check(context):
        calls.append(1)
        if len(calls) >= 2:
            raise MeshBakeTimeout()

    def spy_samples(*args, **kwargs):
        sampled.append(1)
        return real_samples(*args, **kwargs)

    monkeypatch.setattr(building_mesh, "check_deadline", expire_on_the_second_check)
    monkeypatch.setattr(building_mesh, "footprint_samples", spy_samples)
    stack = TerrainStack((Flat(115.0), Flat(100.0)), surface_model=(True, False))
    with pytest.raises(MeshBakeTimeout):
        build_buildings([_draped(_square((10.0, 10.0, 20.0, 20.0), attributes={}))], _context(stack=stack))
    assert len(calls) == 2 and sampled == []


# --- the triangulation cap and the thinning of large areas (T-151 A, fix round 2, item 1) ---


def _comb(teeth: int, per_side: int) -> np.ndarray:
    """A valid comb of `teeth` teeth, 1 m wide and 50 m tall, 1 m apart, each vertical edge split into
    `per_side + 1` points: 2 * teeth * (per_side + 1) + 2 open vertices on one simple outline."""
    ring = [(0.0, -5.0)]
    for index in range(teeth):
        x = 2.0 * index
        ring += [(x, 50.0 * step / per_side) for step in range(per_side + 1)]
        ring += [(x + 1.0, 50.0 * step / per_side) for step in range(per_side, -1, -1)]
    ring.append((2.0 * teeth - 1.0, -5.0))
    return np.array(ring, dtype=np.float64)


def _circle(count: int, radius: float) -> np.ndarray:
    angles = np.arange(count) * 2.0 * np.pi / count
    return np.column_stack([radius * np.cos(angles), radius * np.sin(angles)])


def _holed_square(count: int) -> list[np.ndarray]:
    """A square with `count` small square holes on a grid: 5 + 5 * count closed coordinates, all valid."""
    side = math.ceil(math.sqrt(count))
    outer = np.array([(-1.0, -1.0), (side + 1.0, -1.0), (side + 1.0, side + 1.0), (-1.0, side + 1.0)])
    holes = []
    for index in range(count):
        x, y = float(index % side), float(index // side)
        holes.append(np.array([(x, y), (x + 0.4, y), (x + 0.4, y + 0.4), (x, y + 0.4)]))
    return [outer, *holes]


def _ring_area(ring: np.ndarray) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return abs(0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)))


def _vertices(polygons) -> int:
    return sum(len(ring) for rings in polygons for ring in rings)


def test_a_valid_footprint_over_the_triangulation_cap_gives_walls_and_no_roof():
    ring = _circle(MAX_TRIANGULATE_VERTICES + 10, 20.0)
    mesh = _build([_draped(_polygon([ring]))])
    walls, roofs = mesh.surfaces
    assert len(walls.indices) > 0 and len(roofs.indices) == 0
    assert mesh.roofless == 1
    assert triangulate_footprint(footprint_geometry([[ring]])) is None


def test_the_triangulation_cap_is_counted_before_any_geos_triangulation(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("an over-cap footprint is not triangulated")

    monkeypatch.setattr("shapely.constrained_delaunay_triangles", refuse)
    assert triangulate_footprint(footprint_geometry([[_circle(MAX_TRIANGULATE_VERTICES + 10, 20.0)]])) is None


def test_a_valid_40000_vertex_comb_bakes_in_under_two_seconds_with_its_roof_skipped():
    feature = _polygon([_comb(200, 99)])
    start = time.perf_counter()
    mesh = _build([_draped(feature)])
    assert time.perf_counter() - start < 2.0
    walls, roofs = mesh.surfaces
    assert mesh.roofless == 1 and len(walls.indices) > 0 and len(roofs.indices) == 0


def test_the_worst_valid_shape_at_the_cap_triangulates_in_under_a_second():
    rings = _holed_square((MAX_TRIANGULATE_VERTICES - 5) // 5)
    start = time.perf_counter()
    triangles = triangulate_footprint(footprint_geometry([rings]))
    assert time.perf_counter() - start < 1.0
    assert triangles is not None and len(triangles) > 0


def test_a_30000_vertex_circle_of_radius_500_thins_to_the_cap_and_keeps_its_area_within_one_per_cent():
    circle = _circle(30_000, 500.0)
    thinned, tolerance = thin_rings([[circle]])
    assert _vertices(thinned) <= MAX_TRIANGULATE_VERTICES and tolerance in THIN_TOLERANCES_M
    assert _ring_area(thinned[0][0]) == pytest.approx(_ring_area(circle), rel=0.01)


def test_a_40000_vertex_comb_ends_under_the_cap():
    thinned, tolerance = thin_rings([[_comb(200, 99)]])
    assert _vertices(thinned) <= MAX_TRIANGULATE_VERTICES and tolerance in THIN_TOLERANCES_M


def test_input_within_the_cap_comes_back_unchanged_with_zero_tolerance():
    polygons = [[_circle(100, 5.0)], [_circle(50, 2.0), _circle(40, 1.0)]]
    result, tolerance = thin_rings(polygons)
    assert result is polygons and tolerance == 0.0


def test_a_hole_that_collapses_under_the_tolerance_is_dropped():
    exterior = _circle(4000, 500.0)
    hole = np.array([(0.0, 0.0), (0.3, 0.0), (0.3, 0.3), (0.0, 0.3)])
    thinned, _tolerance = thin_rings([[exterior, hole]])
    assert len(thinned) == 1 and len(thinned[0]) == 1
    assert len(thinned[0][0]) <= MAX_TRIANGULATE_VERTICES


def test_an_exterior_that_collapses_keeps_three_vertices_evenly_spaced_by_index():
    tiny = _circle(30_000, 0.05)
    thinned, tolerance = thin_rings([[tiny]])
    ring = thinned[0][0]
    expected = tiny[np.linspace(0, len(tiny) - 1, 3).round().astype(np.intp)]
    assert tolerance == THIN_TOLERANCES_M[0]
    assert np.array_equal(ring, expected)


def test_a_77000_vertex_ring_is_thinned_in_linear_time():
    ring = _circle(77_000, 500.0)
    start = time.perf_counter()
    thin_rings([[ring]])
    assert time.perf_counter() - start < 0.2

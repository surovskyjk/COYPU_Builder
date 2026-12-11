"""T-153: water as baked meshes (`coypu_io_mesh/water.py`): flat areas at their shore level, watercourse
ribbons
on the ground, the fallbacks, the deadline and the crafted bounds. Synthetic terrain and features only.

The tile is (0, 0) with the base point at (0, 0, 100), so a position's x is its easting and its z is minus its
northing, and y is the height above 100 m.
"""

from __future__ import annotations

import math
import sys
import time

import numpy as np
import pytest
import shapely

from coypu_io_mesh import water as water_mesh
from coypu_io_mesh.context_mesh import MESH_BUILDERS, DrapedFeature, MeshBakeTimeout
from coypu_io_mesh.water import MAX_LINE_PARTS, MAX_TILE_RIBBON_SAMPLES, SAMPLE_CHUNK, build_water
from coypu_kernel.crs import BasePoint
from coypu_kernel.terrain_surface import TerrainStack
from coypu_model.context import ContextFeature, GeometryType
from coypu_model.sources import SourceKind
from coypu_model.water import MAX_RIBBON_SAMPLES, MAX_SHORE_SAMPLES, MITRE_LIMIT, WATER_LIFT_M, ribbon_line
from coypu_server.context import mesh_context
from mesh_fixtures import _circle, _star

BASE = BasePoint(0.0, 0.0, 100.0)


class Ground:
    """A height function over the plane, `fn(e, n)` vectorised; NaN outside `box` when one is given."""

    def __init__(self, fn, box=None):
        self.fn = fn
        self.box = box

    def heights(self, e, n):
        e = np.asarray(e, dtype=np.float64)
        n = np.asarray(n, dtype=np.float64)
        out = np.asarray(self.fn(e, n), dtype=np.float64) * np.ones(e.shape)
        if self.box is not None:
            min_e, min_n, max_e, max_n = self.box
            outside = (e < min_e) | (e > max_e) | (n < min_n) | (n > max_n)
            out[outside] = np.nan
        return out

    def bounds(self):
        return (-1e9, -1e9, 1e9, 1e9)


class Counting:
    """A surface that counts the points it is asked for, so a test can bound the terrain queries."""

    def __init__(self, inner):
        self.inner = inner
        self.points = 0

    def heights(self, e, n):
        self.points += len(np.atleast_1d(e))
        return self.inner.heights(e, n)

    def bounds(self):
        return self.inner.bounds()


def _stack(*surfaces) -> TerrainStack:
    return TerrainStack(tuple(surfaces))


def _context(stack=None, deadline=None):
    stack = stack if stack is not None else _stack(Ground(lambda e, n: 100.0))
    return mesh_context(stack, BASE, 0, 0, [], {}, deadline=deadline)


def _polygon(rings, key="w", subclass="lake", attributes=None) -> ContextFeature:
    coords = np.vstack([np.asarray(ring, dtype=np.float64) for ring in rings])
    starts = np.cumsum([0] + [len(ring) for ring in rings[:-1]]).astype(np.int32)
    return ContextFeature(
        key,
        GeometryType.POLYGON,
        coords,
        starts,
        np.array([0], dtype=np.int32),
        {} if attributes is None else attributes,
        (float(rings[0][0][0]), float(rings[0][0][1])),
        subclass,
    )


def _square(box, key="w", subclass="lake", attributes=None) -> ContextFeature:
    min_e, min_n, max_e, max_n = box
    shell = [(min_e, min_n), (max_e, min_n), (max_e, max_n), (min_e, max_n)]
    return _polygon([shell], key, subclass, attributes)


def _line(coords, key="r", subclass="river", attributes=None) -> ContextFeature:
    coords = np.asarray(coords, dtype=np.float64)
    return ContextFeature(
        key,
        GeometryType.LINE,
        coords,
        np.array([0], dtype=np.int32),
        np.array([], dtype=np.int32),
        {} if attributes is None else attributes,
        (float(coords[0][0]), float(coords[0][1])),
        subclass,
    )


def _multiline(parts, key="r", subclass="river", attributes=None) -> ContextFeature:
    arrays = [np.asarray(part, dtype=np.float64) for part in parts]
    coords = np.vstack(arrays)
    starts = np.cumsum([0] + [len(part) for part in arrays[:-1]]).astype(np.int32)
    return ContextFeature(
        key,
        GeometryType.LINE,
        coords,
        starts,
        np.array([], dtype=np.int32),
        {} if attributes is None else attributes,
        (float(coords[0][0]), float(coords[0][1])),
        subclass,
    )


def _point(key="p") -> ContextFeature:
    return ContextFeature(
        key,
        GeometryType.POINT,
        np.array([[5.0, 5.0]]),
        np.array([0], dtype=np.int32),
        np.array([], dtype=np.int32),
        {},
        (5.0, 5.0),
        "spring",
    )


def _draped(feature: ContextFeature, key="g", source="s") -> DrapedFeature:
    return DrapedFeature(key, source, feature, np.full(feature.vertex_count, 100.0))


def _surfaces(mesh):
    water, courses = mesh.surfaces
    assert (water.name, courses.name) == ("water", "watercourse")
    return water, courses


def _plan(surface) -> np.ndarray:
    """The vertices of a surface in plan, (E, N) = (x, -z), as float64 (n, 2)."""
    xyz = surface.positions.astype(np.float64)
    return np.column_stack([xyz[:, 0], -xyz[:, 2]])


def _triangles_plan(surface) -> np.ndarray:
    return _plan(surface)[surface.indices.astype(np.int64).reshape(-1, 3)]


def _heights(surface) -> np.ndarray:
    return surface.positions.astype(np.float64)[:, 1]


def _pond_terrain():
    """The bank rises from 200 m at the pond's west shore to 210 m at its east edge. A bump of 45 m on the
    south shore puts its dam vertex at 250 m."""

    def fn(e, n):
        bank = 200.0 + np.clip(e - 20.0, 0.0, 10.0)
        dam = 45.0 * ((np.abs(e - 25.0) < 0.5) & (np.abs(n - 10.0) < 0.5))
        return bank + dam

    return Ground(fn)


# --- the level of a flat area


def test_the_pond_lies_flat_at_its_shore_level_and_the_dam_vertex_is_ignored():
    pond = _polygon([[(10.0, 10.0), (25.0, 10.0), (30.0, 10.0), (30.0, 30.0), (10.0, 30.0)]])
    mesh = build_water([_draped(pond)], _context(_stack(_pond_terrain())))
    water, _ = _surfaces(mesh)
    (summary,) = mesh.objects
    assert summary["level_rule"] == "shore"
    level = summary["level_y"] + BASE.height
    assert 200.0 <= level <= 201.0
    assert np.allclose(_heights(water), level - BASE.height + WATER_LIFT_M)
    assert np.allclose(water.normals.astype(np.float64), [0.0, 1.0, 0.0])


def test_the_level_is_the_tenth_percentile_not_the_mean_or_the_maximum():
    # 16 shore samples: five at 200 m (both west corners and the west edge), two each at 205, 210 and 215 m,
    # and five at 220 m. The 10th percentile of the sixteen is 200 m; the mean is about 211 m, the maximum.
    pond = _square((10.0, 10.0, 30.0, 30.0))
    terrain = _stack(Ground(lambda e, n: 200.0 + np.clip(e - 10.0, 0.0, 20.0)))
    mesh = build_water([_draped(pond)], _context(terrain))
    level = mesh.objects[0]["level_y"] + BASE.height
    assert level == pytest.approx(200.0, abs=1e-9)


def test_a_lake_with_an_island_has_the_area_of_its_polygon_and_no_triangle_over_the_island():
    shell = [(0.0, 0.0), (40.0, 0.0), (40.0, 40.0), (0.0, 40.0)]
    island = [(15.0, 15.0), (25.0, 15.0), (25.0, 25.0), (15.0, 25.0)]
    lake = _polygon([shell, island], subclass="lake")
    mesh = build_water([_draped(lake)], _context())
    water, _ = _surfaces(mesh)
    triangles = _triangles_plan(water)
    edge_1, edge_2 = triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
    area = float(0.5 * np.abs(edge_1[:, 0] * edge_2[:, 1] - edge_1[:, 1] * edge_2[:, 0]).sum())
    assert area == pytest.approx(1600.0 - 100.0, rel=1e-6)
    polygon = shapely.Polygon(shell, [island])
    for t in triangles:
        assert polygon.contains(shapely.Point(*t.mean(axis=0)))
    assert mesh.objects[0]["area_m2"] == pytest.approx(1500.0, rel=1e-6)


def test_an_area_outside_the_terrain_gets_rule_none_at_the_base_height():
    terrain = _stack(Ground(lambda e, n: 100.0, box=(1000.0, 1000.0, 2000.0, 2000.0)))
    lake = _square((0.0, 0.0, 40.0, 40.0))
    mesh = build_water([_draped(lake)], _context(terrain))
    water, _ = _surfaces(mesh)
    (summary,) = mesh.objects
    assert summary["level_rule"] == "none"
    assert summary["level_y"] == pytest.approx(0.0)
    assert np.allclose(_heights(water), WATER_LIFT_M)


def test_a_shore_with_too_few_draped_samples_takes_the_anchor_height():
    lake = _square((10.0, 10.0, 30.0, 30.0))
    anchor_only = Ground(lambda e, n: 207.0, box=(9.9, 9.9, 10.1, 10.1))
    mesh = build_water([_draped(lake)], _context(_stack(anchor_only)))
    (summary,) = mesh.objects
    assert summary["level_rule"] == "anchor"
    assert summary["level_y"] + BASE.height == pytest.approx(207.0)


def test_an_invalid_area_over_the_repair_limit_is_repaired_by_the_worker_and_kept():
    star = _polygon([_star(200)], subclass="lake")
    mesh = build_water([_draped(star), _draped(_square((0.0, 0.0, 5.0, 5.0)), key="ok")], _context())
    assert mesh.skipped == 0  # the repair worker makes the valid form (T-163, F79)
    assert sorted(o["id"] for o in mesh.objects) == ["g", "ok"]  # the repaired star and the square, both kept


def test_a_feature_with_a_non_finite_coordinate_is_skipped():
    bad = _polygon([[(0.0, 0.0), (np.nan, 0.0), (5.0, 5.0)]])
    mesh = build_water([_draped(bad)], _context())
    assert mesh.skipped == 1 and mesh.objects == ()


# --- the watercourse ribbon


def _sloped_terrain():
    return _stack(Ground(lambda e, n: 100.0 + 0.05 * e))


def test_a_ribbon_on_a_5_percent_slope_is_as_wide_as_its_attribute_on_every_sample():
    river = _line([(0.0, 20.0), (50.0, 20.0), (100.0, 20.0), (200.0, 20.0)], attributes={"width": "8 m"})
    mesh = build_water([_draped(river)], _context(_sloped_terrain()))
    _, courses = _surfaces(mesh)
    left, right = _plan(courses)[0::2], _plan(courses)[1::2]
    assert np.allclose(np.hypot(*(left - right).T), 8.0, atol=1e-3)


def test_each_ribbon_vertex_is_5_cm_above_the_ground_under_it():
    river = _line([(0.0, 20.0), (50.0, 20.0), (100.0, 20.0), (200.0, 20.0)], attributes={"width": "8 m"})
    mesh = build_water([_draped(river)], _context(_sloped_terrain()))
    _, courses = _surfaces(mesh)
    east = _plan(courses)[:, 0]
    expected_y = 0.05 * east + WATER_LIFT_M
    assert np.allclose(_heights(courses), expected_y, atol=1e-4)


def test_ribbon_normals_are_unit_and_tilt_with_the_slope():
    river = _line([(0.0, 20.0), (50.0, 20.0), (100.0, 20.0), (200.0, 20.0)], attributes={"width": "8 m"})
    mesh = build_water([_draped(river)], _context(_sloped_terrain()))
    _, courses = _surfaces(mesh)
    normals = courses.normals.astype(np.float64)
    assert np.allclose(np.linalg.norm(normals, axis=1), 1.0, atol=1e-6)
    assert np.allclose(normals, np.array([-0.05, 1.0, 0.0]) / math.sqrt(1.0025), atol=1e-6)


def test_a_sharp_bend_keeps_its_mitre_within_the_clamp():
    turn = math.radians(120.0)
    bend = _line(
        [(0.0, 20.0), (50.0, 20.0), (50.0 + 50.0 * math.cos(turn), 20.0 + 50.0 * math.sin(turn))],
        attributes={"width": "8 m"},
    )
    mesh = build_water([_draped(bend)], _context())
    _, courses = _surfaces(mesh)
    plan = _plan(courses)
    assert np.all(np.isfinite(plan))
    reach = np.hypot(plan[:, 0] - 50.0, plan[:, 1] - 20.0)
    at_mitre = plan[np.isclose(reach, 2.0 * 4.0, atol=1e-6)]
    assert len(at_mitre) == 2
    assert np.all(reach[np.isclose(reach, 2.0 * 4.0, atol=1e-6)] <= MITRE_LIMIT * 4.0)


def test_a_180_degree_reversal_is_finite_and_its_mitre_is_clamped():
    back = _line([(0.0, 20.0), (50.0, 20.0), (0.0, 20.0)], attributes={"width": "8 m"})
    mesh = build_water([_draped(back)], _context())
    _, courses = _surfaces(mesh)
    xyz = courses.positions.astype(np.float64)
    normals = courses.normals.astype(np.float64)
    assert np.all(np.isfinite(xyz)) and np.all(np.isfinite(normals))
    reach = np.hypot(_plan(courses)[:, 0] - 50.0, _plan(courses)[:, 1] - 20.0)
    assert np.isclose(reach, MITRE_LIMIT * 4.0, atol=1e-6).sum() == 2


@pytest.mark.parametrize(
    ("subclass", "width"),
    [
        ("river", 20.0),
        ("canal", 12.0),
        ("stream", 4.0),
        ("ditch", 1.5),
        ("drain", 1.5),
        ("", 4.0),
        ("weir", 4.0),
    ],
)
def test_the_default_width_of_each_subclass_is_in_the_summary(subclass, width):
    line = _line([(0.0, 0.0), (30.0, 0.0)], subclass=subclass)
    mesh = build_water([_draped(line)], _context())
    (summary,) = mesh.objects
    assert summary["width_m"] == width and summary["width_rule"] == "default"
    assert summary["length_m"] == pytest.approx(30.0)
    assert set(summary) == {"id", "source_id", "subclass", "width_m", "width_rule", "length_m"}


def test_a_width_attribute_gives_its_width_and_the_attribute_rule():
    line = _line([(0.0, 0.0), (30.0, 0.0)], subclass="river", attributes={"width": "8 m"})
    (summary,) = build_water([_draped(line)], _context()).objects
    assert (summary["width_m"], summary["width_rule"]) == (8.0, "attribute")


def test_a_point_of_kind_water_is_not_drawn_and_counts_as_skipped():
    mesh = build_water([_draped(_point())], _context())
    assert mesh.skipped == 1 and mesh.objects == ()
    assert all(len(s.positions) == 0 for s in mesh.surfaces)


def test_a_line_and_an_area_of_one_project_are_both_drawn_and_the_line_is_not_cut_out():
    lake = _square((0.0, 0.0, 40.0, 40.0))
    river = _line([(-20.0, 20.0), (60.0, 20.0)], attributes={"width": "6 m"})
    mesh = build_water([_draped(lake, key="a"), _draped(river, key="b")], _context())
    water, courses = _surfaces(mesh)
    assert [o["id"] for o in mesh.objects] == ["a", "b"]
    assert len(water.indices) > 0 and len(courses.indices) > 0


def test_the_object_ranges_name_each_object_on_both_surfaces_in_the_same_order():
    lake = _square((0.0, 0.0, 40.0, 40.0))
    river = _line([(-20.0, 20.0), (60.0, 20.0)], attributes={"width": "6 m"})
    mesh = build_water([_draped(lake, key="a"), _draped(river, key="b")], _context())
    water, courses = _surfaces(mesh)
    for surface in (water, courses):
        assert len(surface.object_ranges) == len(mesh.objects) + 1
        assert surface.object_ranges[-1] == len(surface.indices)
    water_ranges = np.diff(water.object_ranges)
    course_ranges = np.diff(courses.object_ranges)
    assert water_ranges[0] > 0 and water_ranges[1] == 0
    assert course_ranges[0] == 0 and course_ranges[1] > 0


def test_the_summaries_carry_exactly_the_keys_of_the_contract():
    lake = _square((0.0, 0.0, 40.0, 40.0), subclass="reservoir")
    mesh = build_water([_draped(lake)], _context())
    assert set(mesh.objects[0]) == {
        "id",
        "source_id",
        "subclass",
        "level_y",
        "level_rule",
        "inputs",
        "area_m2",
    }
    assert mesh.objects[0]["inputs"] == {"terrain": "bare"}
    assert mesh.objects[0]["subclass"] == "reservoir"


# --- the deadline and the bounds


def test_a_bake_past_its_deadline_stops_between_features():
    context = _context(deadline=time.monotonic() - 1.0)
    with pytest.raises(MeshBakeTimeout):
        build_water([_draped(_square((0.0, 0.0, 5.0, 5.0)))], context)


def test_the_terrain_is_queried_in_chunks_with_the_deadline_checked_before_each(monkeypatch):
    checks: list[int] = []
    monkeypatch.setattr(water_mesh, "check_deadline", lambda context: checks.append(1))
    heights = water_mesh._ground(_context(), np.zeros((2 * SAMPLE_CHUNK + 5, 2)), None)
    assert len(heights) == 2 * SAMPLE_CHUNK + 5
    assert len(checks) == 3


def test_a_crafted_ring_of_10_000_km_gives_at_most_the_shore_cap_and_bakes_in_under_two_seconds():
    counting = Counting(Ground(lambda e, n: 100.0))
    ring = [(0.0, 0.0), (1e7, 0.0), (1e7, 1e7), (0.0, 1e7)]
    start = time.perf_counter()
    mesh = build_water([_draped(_polygon([ring]))], _context(_stack(counting)))
    elapsed = time.perf_counter() - start
    assert elapsed < 2.0
    assert counting.points <= MAX_SHORE_SAMPLES + 1
    assert mesh.objects and mesh.skipped == 0


def test_a_crafted_line_of_10_000_km_gives_at_most_the_ribbon_cap_and_bakes_in_under_two_seconds():
    counting = Counting(Ground(lambda e, n: 100.0))
    line = _line([(0.0, 0.0), (1e7, 0.0)], attributes={"width": "8 m"})
    start = time.perf_counter()
    mesh = build_water([_draped(line)], _context(_stack(counting)))
    elapsed = time.perf_counter() - start
    assert elapsed < 2.0
    assert counting.points <= 3 * MAX_RIBBON_SAMPLES  # the centre and both edges of each sample
    assert mesh.objects and len(mesh.surfaces[1].indices) // 3 <= 2 * MAX_RIBBON_SAMPLES


def test_lines_past_the_tile_budget_are_skipped_and_the_frame_stays_bounded():
    lines = [
        _draped(_line([(0.0, 0.0), (1e7, 0.0)], attributes={"width": "8 m"}), key=f"g{k}") for k in range(3)
    ]
    mesh = build_water(lines, _context())
    assert [o["id"] for o in mesh.objects] == ["g0", "g1"] and mesh.skipped == 1
    assert len(mesh.surfaces[1].indices) // 3 <= MAX_TILE_RIBBON_SAMPLES * 2 + 2


# --- the edges of the terrain, the surface fallback and the anchor's tile


def test_a_river_that_leaves_the_terrain_draws_no_vertex_past_its_edge():
    terrain = _stack(Ground(lambda e, n: 300.0 + 0.0 * e, box=(0.0, -50.0, 100.0, 50.0)))
    river = _line([(0.0, 0.0), (200.0, 0.0)], attributes={"width": "6 m"})
    mesh = build_water([_draped(river)], _context(terrain))
    _, courses = _surfaces(mesh)
    assert len(courses.positions) > 0
    assert _plan(courses)[:, 0].max() <= 100.0 + 1e-9
    assert np.all(np.isfinite(courses.positions.astype(np.float64)))


def test_a_river_leaving_the_terrain_has_no_step_steeper_than_the_slope():
    terrain = _stack(Ground(lambda e, n: 100.0 + 0.05 * e, box=(0.0, -50.0, 100.0, 50.0)))
    river = _line([(0.0, 0.0), (200.0, 0.0)], attributes={"width": "6 m"})
    mesh = build_water([_draped(river)], _context(terrain))
    _, courses = _surfaces(mesh)
    left = _plan(courses)[0::2]
    heights = _heights(courses)[0::2]
    assert np.all(np.abs(np.diff(heights)) <= 0.05 * np.abs(np.diff(left[:, 0])) + 1e-4)


def test_a_river_that_leaves_and_re_enters_the_terrain_draws_two_pieces():
    terrain = _stack(Ground(lambda e, n: 300.0 + 0.0 * e, box=(0.0, 0.0, 100.0, 100.0)))
    river = ribbon_line(
        np.array([[50.0, 20.0], [150.0, 20.0], [150.0, 60.0], [50.0, 60.0]]), half_width_m=3.0
    )
    assert river is not None
    ((edge, centre),) = water_mesh._line_grounds(_context(terrain), [river])
    pieces = water_mesh._ribbon_pieces(river, edge, centre)
    assert len(pieces) == 2
    for xyz, _normals, _triangles in pieces:
        assert np.all(xyz[:, 0] <= 100.0 + 1e-9)


def test_a_river_entirely_off_the_terrain_is_skipped():
    terrain = _stack(Ground(lambda e, n: 300.0, box=(0.0, 0.0, 10.0, 10.0)))
    river = _line([(100.0, 100.0), (200.0, 100.0)])
    mesh = build_water([_draped(river)], _context(terrain))
    assert mesh.objects == () and mesh.skipped == 1


def test_a_project_with_only_surface_models_takes_the_shore_from_them():
    model = Ground(lambda e, n: 230.0)
    pond = _square((10.0, 10.0, 30.0, 30.0))
    mesh = build_water([_draped(pond)], _context(TerrainStack((model,), surface_model=(True,))))
    (summary,) = mesh.objects
    assert summary["level_rule"] == "shore"
    assert summary["inputs"] == {"terrain": "surface"}
    assert summary["level_y"] + BASE.height == pytest.approx(230.0)


def test_the_bare_ground_is_the_shore_when_it_covers_it_even_with_a_surface_model():
    terrain = TerrainStack(
        (Ground(lambda e, n: 260.0), Ground(lambda e, n: 200.0)), surface_model=(True, False)
    )
    pond = _square((10.0, 10.0, 30.0, 30.0))
    (summary,) = build_water([_draped(pond)], _context(terrain)).objects
    assert summary["inputs"] == {"terrain": "bare"}
    assert summary["level_y"] + BASE.height == pytest.approx(200.0)


def test_a_lake_with_an_island_at_another_height_takes_its_level_from_the_exterior_ring_only():
    shell = [(0.0, 0.0), (40.0, 0.0), (40.0, 40.0), (0.0, 40.0)]
    island = [(15.0, 15.0), (25.0, 15.0), (25.0, 25.0), (15.0, 25.0)]

    def fn(e, n):
        inside = (e >= 15.0) & (e <= 25.0) & (n >= 15.0) & (n <= 25.0)
        return np.where(inside, 100.0, 200.0)

    mesh = build_water([_draped(_polygon([shell, island]))], _context(_stack(Ground(fn))))
    assert mesh.objects[0]["level_y"] + BASE.height == pytest.approx(200.0)


def test_a_lake_of_5000_vertices_is_drawn_and_its_area_is_kept():
    mesh = build_water([_draped(_polygon([_circle(5000, 500.0)]))], _context())
    assert mesh.skipped == 0 and len(mesh.objects) == 1
    assert mesh.objects[0]["area_m2"] == pytest.approx(math.pi * 500.0**2, rel=1e-2)


def test_every_area_triangle_is_clockwise_in_plan_at_mesh_level():
    mesh = build_water([_draped(_square((0.0, 0.0, 40.0, 40.0)))], _context())
    water, _ = _surfaces(mesh)
    triangles = _triangles_plan(water)
    edge_1, edge_2 = triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
    area2 = edge_1[:, 0] * edge_2[:, 1] - edge_1[:, 1] * edge_2[:, 0]
    assert len(triangles) > 0 and np.all(area2 < 0.0)


def test_a_multi_part_line_draws_every_part_and_its_length_is_over_all_of_them():
    feature = _multiline(
        [[(0.0, 0.0), (100.0, 0.0)], [(0.0, 30.0), (50.0, 30.0)]], attributes={"width": "4 m"}
    )
    mesh = build_water([_draped(feature)], _context())
    (summary,) = mesh.objects
    assert summary["length_m"] == pytest.approx(150.0)
    _, courses = _surfaces(mesh)
    north = _plan(courses)[:, 1]
    assert np.any(np.abs(north) < 2.1) and np.any(np.abs(north - 30.0) < 2.1)


def test_a_line_over_the_tile_budget_is_refused_before_any_terrain_is_sampled(monkeypatch):
    monkeypatch.setattr(water_mesh, "MAX_TILE_RIBBON_SAMPLES", 50)
    counting = Counting(Ground(lambda e, n: 100.0))
    two_parts = _multiline([[(0.0, 0.0), (200.0, 0.0)], [(0.0, 30.0), (200.0, 30.0)]])
    mesh = build_water([_draped(two_parts)], _context(_stack(counting)))
    assert mesh.objects == () and mesh.skipped == 1
    assert counting.points == 0


def test_a_line_exactly_at_the_tile_budget_is_drawn_and_one_sample_more_is_skipped(monkeypatch):
    samples = ribbon_line(np.array([[0.0, 0.0], [200.0, 0.0]]), half_width_m=3.0).count
    line = _line([(0.0, 0.0), (200.0, 0.0)], attributes={"width": "6 m"})
    monkeypatch.setattr(water_mesh, "MAX_TILE_RIBBON_SAMPLES", samples)
    drawn = build_water([_draped(line)], _context())
    assert len(drawn.objects) == 1 and drawn.skipped == 0
    monkeypatch.setattr(water_mesh, "MAX_TILE_RIBBON_SAMPLES", samples - 1)
    refused = build_water([_draped(line)], _context())
    assert refused.objects == () and refused.skipped == 1


def test_the_deadline_is_checked_between_features_and_before_the_surfaces_are_built(monkeypatch):
    callers: list[str] = []

    def record(context):
        callers.append(sys._getframe(1).f_code.co_name)

    monkeypatch.setattr(water_mesh, "check_deadline", record)
    features = [_draped(_square((0.0, 0.0, 5.0, 5.0))), _draped(_line([(0.0, 0.0), (30.0, 0.0)]), key="r")]
    build_water(features, _context())
    assert callers.count("build_water") == 3


def test_a_river_anchored_in_one_tile_bakes_whole_past_its_edge():
    river = _line([(400.0, 100.0), (700.0, 100.0)], attributes={"width": "6 m"})
    context = mesh_context(_stack(Ground(lambda e, n: 100.0)), BASE, 0, 0, [], {}, deadline=None)
    mesh = build_water([_draped(river)], context)
    _, courses = _surfaces(mesh)
    assert mesh.skipped == 0 and len(mesh.objects) == 1
    assert _plan(courses)[:, 0].max() > 512.0


# --- the cut ribbon's edges, the evidence of a level, flat rivers and the part cap


class Calls:
    """A surface that counts the calls made to it, not the points."""

    def __init__(self):
        self.calls = 0

    def heights(self, e, n):
        self.calls += 1
        return np.full(np.shape(e), 100.0)

    def bounds(self):
        return (-1e9, -1e9, 1e9, 1e9)


def test_a_river_with_one_edge_off_the_terrain_is_skipped():
    terrain = _stack(Ground(lambda e, n: 300.0 + 0.0 * e, box=(0.0, -50.0, 300.0, 50.0)))
    river = _line([(0.0, 48.0), (100.0, 48.0)], attributes={"width": "6 m"})
    mesh = build_water([_draped(river)], _context(terrain))
    assert mesh.objects == () and mesh.skipped == 1


def test_a_river_leaving_the_terrain_reaches_its_last_sample_exactly():
    terrain = _stack(Ground(lambda e, n: 300.0 + 0.0 * e, box=(0.0, -50.0, 100.0, 50.0)))
    river = _line([(0.0, 0.0), (200.0, 0.0)], attributes={"width": "6 m"})
    mesh = build_water([_draped(river)], _context(terrain))
    _, courses = _surfaces(mesh)
    assert _plan(courses)[:, 0].max() == pytest.approx(100.0, abs=1e-6)


def test_a_run_of_one_sample_is_dropped_and_a_run_of_two_is_drawn():
    river = _line([(0.0, 0.0), (100.0, 0.0)], attributes={"width": "6 m"})
    one = _stack(Ground(lambda e, n: 300.0, box=(0.0, -50.0, 2.0, 50.0)))
    two = _stack(Ground(lambda e, n: 300.0, box=(0.0, -50.0, 5.0, 50.0)))
    dropped = build_water([_draped(river)], _context(one))
    assert dropped.objects == () and dropped.skipped == 1
    drawn = build_water([_draped(river)], _context(two))
    assert len(drawn.objects) == 1 and len(drawn.surfaces[1].indices) == 6


def test_exactly_three_bare_shore_samples_give_the_bare_shore_over_a_surface_model():
    bare = Ground(lambda e, n: 200.0, box=(9.0, 9.0, 13.0, 13.0))
    terrain = TerrainStack((bare, Ground(lambda e, n: 250.0)), surface_model=(False, True))
    triangle = _polygon([[(10.0, 10.0), (12.0, 10.0), (11.0, 11.5)]])
    (summary,) = build_water([_draped(triangle)], _context(terrain)).objects
    assert summary["level_rule"] == "shore"
    assert summary["inputs"] == {"terrain": "bare"}
    assert summary["level_y"] + BASE.height == pytest.approx(200.0)


def test_a_surface_only_project_takes_the_anchor_from_the_surface_model():
    model = Ground(lambda e, n: 207.0, box=(9.9, 9.9, 10.1, 10.1))
    pond = _square((10.0, 10.0, 30.0, 30.0))
    (summary,) = build_water([_draped(pond)], _context(TerrainStack((model,), surface_model=(True,)))).objects
    assert summary["level_rule"] == "anchor"
    assert summary["inputs"] == {"terrain": "surface"}
    assert summary["level_y"] + BASE.height == pytest.approx(207.0)


def test_a_dtm_only_project_with_one_bare_shore_sample_takes_the_anchor_from_the_bare_ground():
    ground = Ground(lambda e, n: 200.0, box=(9.9, 9.9, 10.1, 10.1))
    (summary,) = build_water([_draped(_square((10.0, 10.0, 30.0, 30.0)))], _context(_stack(ground))).objects
    assert summary["level_rule"] == "anchor"
    assert summary["inputs"] == {"terrain": "bare"}


def test_a_lake_off_every_terrain_has_no_inputs_with_or_without_a_surface_model():
    off = Ground(lambda e, n: 100.0, box=(1000.0, 1000.0, 2000.0, 2000.0))
    lake = _square((0.0, 0.0, 40.0, 40.0))
    (plain,) = build_water([_draped(lake)], _context(_stack(off))).objects
    (modelled,) = build_water([_draped(lake)], _context(TerrainStack((off,), surface_model=(True,)))).objects
    for summary in (plain, modelled):
        assert summary["level_rule"] == "none"
        assert summary["inputs"] == {}


def test_a_project_with_no_terrain_draws_its_rivers_flat_and_its_lakes_at_the_base_height():
    river = _line([(0.0, 0.0), (100.0, 0.0)], attributes={"width": "6 m"})
    lake = _square((0.0, 0.0, 40.0, 40.0))
    mesh = build_water([_draped(lake, key="a"), _draped(river, key="b")], _context(TerrainStack(())))
    _, courses = _surfaces(mesh)
    lake_summary, river_summary = mesh.objects
    assert lake_summary["level_rule"] == "none" and lake_summary["level_y"] == pytest.approx(0.0)
    assert river_summary["width_m"] == 6.0 and mesh.skipped == 0
    assert np.allclose(_heights(courses), WATER_LIFT_M)


def test_a_multi_part_line_checks_the_deadline_between_its_parts(monkeypatch):
    callers: list[str] = []

    def record(context):
        callers.append(sys._getframe(1).f_code.co_name)

    monkeypatch.setattr(water_mesh, "check_deadline", record)
    line = _multiline([[(0.0, 0.0), (10.0, 0.0)], [(0.0, 30.0), (10.0, 30.0)], [(0.0, 60.0), (10.0, 60.0)]])
    build_water([_draped(line)], _context())
    assert callers.count("_course") == 3


def test_all_the_parts_of_a_line_are_sampled_in_one_terrain_query():
    spy = Calls()
    line = _multiline([[(0.0, 0.0), (10.0, 0.0)], [(0.0, 30.0), (10.0, 30.0)], [(0.0, 60.0), (10.0, 60.0)]])
    build_water([_draped(line)], _context(_stack(spy)))
    assert spy.calls == 1


def test_the_part_limit_is_pinned_and_a_line_at_it_is_drawn():
    assert MAX_LINE_PARTS == 1_000
    parts = [[(2.0 * k, 0.0), (2.0 * k, 10.0)] for k in range(MAX_LINE_PARTS)]
    mesh = build_water([_draped(_multiline(parts, attributes={"width": "6 m"}))], _context())
    assert len(mesh.objects) == 1 and mesh.skipped == 0


def test_a_line_of_20000_parts_is_skipped_in_under_two_seconds():
    parts = [[(2.0 * k, 0.0), (2.0 * k, 10.0)] for k in range(20_000)]
    crafted = _multiline(parts, attributes={"width": "6 m"})
    start = time.perf_counter()
    mesh = build_water([_draped(crafted)], _context())
    elapsed = time.perf_counter() - start
    assert elapsed < 2.0
    assert mesh.objects == () and mesh.skipped == 1


# --- the registry


def test_the_water_builder_is_registered_under_its_kind():
    assert MESH_BUILDERS[SourceKind.WATER] is build_water

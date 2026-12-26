"""T-152: vegetation as canopy volumes and instanced trees (`coypu_io_mesh/vegetation.py`).

The canopy of a woodland outside the band near the track, the trees inside it, single trees from points, tree
rows, the cap, the deadline, the transforms and the models. Synthetic woods, a straight alignment and flat or
surface-model terrain, built by the tests.
"""

from __future__ import annotations

import math
import time

import numpy as np
import pytest
from shapely import Polygon, box, contains_xy

from coypu_io_mesh import vegetation as vegetation_mesh
from coypu_io_mesh.context_mesh import MESH_BUILDERS, DrapedFeature, MeshBakeTimeout, MeshContext
from coypu_kernel.crs import BasePoint, points_to_godot
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.terrain_surface import TerrainStack
from coypu_model import vegetation as veg
from coypu_model.buildings import HeightRule
from coypu_model.context import ContextFeature, GeometryType
from coypu_model.sources import ImportSettings, SourceKind
from mesh_fixtures import Flat, Ramp, _star

BASE = BasePoint(15.0, 15.0, 100.0)
BOUNDS = (-1000.0, -1000.0, 1000.0, 1000.0)  # wide enough that the band is never clipped by the tile
WOOD = (0.0, 0.0, 600.0, 600.0)  # the 600 m x 600 m wood of the acceptance test
BAND_CENTRE_N = 300.0  # the straight alignment runs east through the middle of the wood


def _straight_alignment() -> Alignment:
    """A straight alignment running east at the band's centre line, longer than the wood on both sides."""
    horizontal = HorizontalAlignment((Line(-200.0, BAND_CENTRE_N, 0.0, 1000.0),))
    return Alignment.flat(horizontal)


def _ring_feature(
    rings: list[list[tuple[float, float]]], key: str, attributes=None, subclass: str = "wood"
) -> ContextFeature:
    coords = np.vstack([np.asarray(ring, dtype=np.float64) for ring in rings])
    starts = np.cumsum([0] + [len(ring) for ring in rings[:-1]]).astype(np.int32)
    exterior = np.asarray(rings[0], dtype=np.float64)
    anchor = (float(exterior[:, 0].mean()), float(exterior[:, 1].mean()))
    return ContextFeature(
        key,
        GeometryType.POLYGON,
        coords,
        starts,
        np.array([0], dtype=np.int32),
        {} if attributes is None else attributes,
        anchor,
        subclass,
    )


def _square(box_m: tuple[float, float, float, float], key: str, attributes=None, subclass: str = "wood"):
    min_e, min_n, max_e, max_n = box_m
    ring = [(min_e, min_n), (max_e, min_n), (max_e, max_n), (min_e, max_n)]
    return _ring_feature([ring], key, attributes, subclass)


def _point(e: float, n: float, key: str, attributes=None, subclass: str = "tree") -> ContextFeature:
    return ContextFeature(
        key,
        GeometryType.POINT,
        np.array([[e, n]], dtype=np.float64),
        np.array([0], dtype=np.int32),
        np.zeros(0, dtype=np.int32),
        {} if attributes is None else attributes,
        (e, n),
        subclass,
    )


def _row(points: list[tuple[float, float]], key: str, attributes=None) -> ContextFeature:
    coords = np.asarray(points, dtype=np.float64)
    return ContextFeature(
        key,
        GeometryType.LINE,
        coords,
        np.array([0], dtype=np.int32),
        np.zeros(0, dtype=np.int32),
        {} if attributes is None else attributes,
        (float(coords[len(coords) // 2, 0]), float(coords[len(coords) // 2, 1])),
        "tree_row",
    )


def _draped(feature: ContextFeature, guid: str, source: str = "s") -> DrapedFeature:
    return DrapedFeature(guid, source, feature, np.full(feature.vertex_count, 100.0))


def _context(
    stack: TerrainStack | None = None,
    alignments=(),
    settings: dict | None = None,
    deadline: float | None = None,
) -> MeshContext:
    stack = stack if stack is not None else TerrainStack((Flat(100.0),))
    min_e, min_n = BOUNDS[0], BOUNDS[1]
    origin = points_to_godot(np.array([[min_e, min_n, BASE.height]]), BASE, dtype=np.float64)[0]
    return MeshContext(
        stack=stack,
        base=BASE,
        origin=(float(origin[0]), float(origin[1]), float(origin[2])),
        bounds=BOUNDS,
        alignments=tuple(alignments),
        settings=settings if settings is not None else {"s": ImportSettings()},
        deadline=deadline,
    )


def _build(draped, context=None):
    return vegetation_mesh.build_vegetation(draped, context if context is not None else _context())


def _surface(mesh, name: str):
    return next(surface for surface in mesh.surfaces if surface.name == name)


def _plan_area(surface) -> float:
    """The plan area of a surface's triangles, from Godot's X and Z (which are E and -N)."""
    tri = surface.positions.astype(np.float64)[surface.indices.astype(np.int64).reshape(-1, 3)]
    x, z = tri[..., 0], tri[..., 2]
    area2 = (x[:, 1] - x[:, 0]) * (z[:, 2] - z[:, 0]) - (x[:, 2] - x[:, 0]) * (z[:, 1] - z[:, 0])
    return float(np.abs(area2).sum() / 2.0)


def _triangle_centroids(surface) -> np.ndarray:
    """The plan (E, N) centroid of each triangle of a surface, from its tile-local Godot X and Z."""
    tri = surface.positions.astype(np.float64)[surface.indices.astype(np.int64).reshape(-1, 3)]
    east = tri[..., 0].mean(axis=1) + BOUNDS[0]
    north = BOUNDS[1] - tri[..., 2].mean(axis=1)
    return np.column_stack([east, north])


def _tree_origins(mesh) -> np.ndarray:
    """Every instance's origin as project (E, N): the tile origin is the bounds' south-west corner."""
    transforms = np.concatenate([instance.transforms for instance in mesh.instances]).astype(np.float64)
    e = transforms[:, 9] + BOUNDS[0]
    n = BOUNDS[1] - transforms[:, 11]
    return np.column_stack([e, n])


def _one_model(mesh, name: str):
    return next((instance for instance in mesh.instances if instance.model == name), None)


def _wood_object(mesh, index: int = 0) -> dict:
    return dict(mesh.objects[index])


# --- constants and the pure rules ---


def test_the_contract_constants_have_their_stated_values():
    assert veg.CANOPY_DEFAULT_M == {"wood": 18.0, "scrub": 3.0, "": 15.0}
    assert veg.TREE_DEFAULT_M == 12.0
    assert veg.NEAR_BAND_M == 150.0
    assert veg.TREE_SPACING_M == 7.0
    assert veg.ROW_SPACING_M == 8.0
    assert veg.MAX_TREES_PER_TILE == 60_000


def test_the_vegetation_builder_is_registered_under_its_kind():
    assert MESH_BUILDERS[SourceKind.VEGETATION] is vegetation_mesh.build_vegetation


# --- AC1: the canopy height ---


def test_a_surface_model_20_m_above_the_ground_gives_a_canopy_of_20_m_by_surface():
    samples = np.full(40, 20.0)
    height = veg.canopy_height(samples, None, "wood")
    assert height.height_m == pytest.approx(20.0) and height.rule is HeightRule.SURFACE


def test_with_no_surface_model_a_wood_gets_18_m_by_default():
    height = veg.canopy_height(None, None, "wood")
    assert (height.height_m, height.rule) == (18.0, HeightRule.DEFAULT)


def test_scrub_gets_3_m_and_an_unknown_subclass_15_m():
    assert veg.canopy_height(None, None, "scrub").height_m == 3.0
    assert veg.canopy_height(None, None, "").height_m == 15.0


def test_a_height_attribute_is_used_only_when_the_surface_gives_too_few_valid_samples():
    attribute = (14.0, "height", "14")
    too_few = np.full(40, np.nan)
    too_few[:3] = 25.0
    assert veg.canopy_height(too_few, attribute, "wood").rule is HeightRule.ATTRIBUTE
    enough = np.full(40, 25.0)
    assert veg.canopy_height(enough, attribute, "wood").rule is HeightRule.SURFACE


def test_the_surface_canopy_is_clamped_to_the_range():
    assert veg.canopy_height(np.full(40, 90.0), None, "wood").height_m == veg.CANOPY_MAX_M
    assert veg.canopy_height(np.full(40, 0.5), None, "wood").height_m == veg.CANOPY_MIN_M


def test_a_single_tree_takes_its_attribute_then_its_surface_then_the_default():
    heights, rules = veg.single_tree_heights(
        np.array([9.0, np.nan, np.nan]), np.array([np.nan, 20.0, np.nan])
    )
    assert heights.tolist() == [9.0, 20.0, veg.TREE_DEFAULT_M]
    assert rules.tolist() == ["attribute", "surface", "default"]


def test_a_crown_is_0_3_of_the_height_clamped_to_1_and_8_m():
    assert veg.crown_radius(np.array([2.0, 10.0, 30.0])).tolist() == pytest.approx([1.0, 3.0, 8.0])


def test_the_model_follows_the_subclass_and_the_leaf_type():
    assert veg.tree_model("scrub", "needleleaved") == "shrub"
    assert veg.tree_model("wood", "needleleaved") == "tree_conifer"
    assert veg.tree_model("wood", "broadleaved") == "tree_broadleaf"
    assert veg.tree_model("wood", "mixed") == "tree_broadleaf"
    assert veg.tree_model("wood", None) == "tree_broadleaf"


def test_the_leaf_type_is_read_whatever_the_case_of_its_name():
    assert veg.leaf_type_of({"LEAF_TYPE": " NeedleLeaved "}) == "needleleaved"
    assert veg.leaf_type_of({"name": "x"}) is None


# --- the seeds and the grid ---


def test_the_same_guid_seeds_the_same_numbers_in_every_call():
    first = veg.seeded_units("guid-a", veg.SALT_SIZE, np.arange(50))
    assert np.array_equal(first, veg.seeded_units("guid-a", veg.SALT_SIZE, np.arange(50)))
    assert not np.array_equal(first, veg.seeded_units("guid-b", veg.SALT_SIZE, np.arange(50)))
    assert 0.0 <= first.min() and first.max() < 1.0


def test_each_cell_holds_one_candidate_within_the_jitter_bound_and_its_seeds_are_its_own():
    i, j = np.meshgrid(np.arange(-3, 4), np.arange(10, 16))
    i, j = i.ravel(), j.ravel()
    east, north, factor, yaw = veg.cell_trees("g", i, j, 7.0)
    assert np.all(np.abs(east - (i + 0.5) * 7.0) <= veg.JITTER * 7.0 + 1e-9)
    assert np.all(np.abs(north - (j + 0.5) * 7.0) <= veg.JITTER * 7.0 + 1e-9)
    alone = veg.cell_trees("g", i[5:6], j[5:6], 7.0)
    assert east[5] == alone[0][0] and factor[5] == alone[2][0] and yaw[5] == alone[3][0]


def test_a_cell_gets_the_same_candidate_in_whichever_batch_it_is_computed():
    i = np.arange(-20, 20)
    j = np.full(40, 7)
    whole = veg.cell_trees("g", i, j, 7.0)
    first = veg.cell_trees("g", i[:20], j[:20], 7.0)
    second = veg.cell_trees("g", i[20:], j[20:], 7.0)
    for value, left, right in zip(whole, first, second, strict=True):
        assert np.array_equal(value, np.concatenate([left, right]))


def test_the_grid_is_anchored_to_absolute_metres_so_a_box_covers_the_same_cells_wherever_it_is():
    assert veg.grid_span(70.0, 70.0, 140.0, 140.0, 7.0) == (10, 10, 11, 11)
    assert veg.grid_span(70.0, 70.0, 139.0, 139.0, 7.0) == (10, 10, 10, 10)


def test_a_row_of_80_m_has_ten_trees_the_first_at_4_m():
    distances = veg.row_distances(80.0)
    assert len(distances) == 10
    assert distances[0] == pytest.approx(4.0) and distances[-1] == pytest.approx(76.0)


def test_the_size_factors_and_cell_yaws_are_in_their_ranges_and_vary():
    index = np.arange(500)
    _east, _north, factors, angles = veg.cell_trees("g", index, index * 0, 7.0)
    assert factors.min() >= 0.8 and factors.max() <= 1.2 and factors.std() > 0.0
    assert angles.min() >= 0.0 and angles.max() < 2.0 * math.pi and angles.std() > 0.0


def test_the_seeded_units_are_uniform_and_do_not_track_their_neighbours():
    values = veg.seeded_units("g", veg.SALT_JITTER_E, np.arange(20000), np.zeros(20000, dtype=np.int64))
    assert abs(values.mean() - 0.5) < 0.01
    assert abs(np.corrcoef(values[:-1], values[1:])[0, 1]) < 0.05


def test_the_east_and_north_streams_of_a_block_of_cells_share_no_value_and_a_column_has_no_repeat():
    """P2 (T-152, F2). The salt must not shift one stream into another: no east value of a 100 x 100 block of
    cells equals a north value of it, and 100 rows of one column give 100 distinct values."""
    i, j = np.meshgrid(np.arange(100), np.arange(100), indexing="ij")
    east = veg.seeded_units("g", veg.SALT_JITTER_E, i.ravel(), j.ravel())
    north = veg.seeded_units("g", veg.SALT_JITTER_N, i.ravel(), j.ravel())
    assert np.intersect1d(east, north).size == 0
    column = veg.seeded_units("g", veg.SALT_JITTER_E, np.full(100, 5), np.arange(100))
    assert np.unique(column).size == 100


# --- AC2: the band ---


def test_the_canopy_of_a_600_m_wood_crossed_by_a_150_m_band_is_the_wood_minus_the_band_within_1_percent():
    mesh = _build([_draped(_square(WOOD, "w"), "w")], _context(alignments=[_straight_alignment()]))
    canopy = _plan_area(_surface(mesh, "canopy_top"))
    wood_area = 600.0 * 600.0
    band_in_wood = 600.0 * 300.0
    assert canopy == pytest.approx(wood_area - band_in_wood, rel=0.01)
    band = box(-1000, BAND_CENTRE_N - 150, 1000, BAND_CENTRE_N + 150)
    centroids = _triangle_centroids(_surface(mesh, "canopy_top"))
    assert not contains_xy(band, centroids[:, 0], centroids[:, 1]).any()
    assert _wood_object(mesh)["area_m2"] == pytest.approx(wood_area)


def test_the_tree_positions_lie_within_the_band_and_inside_the_wood():
    mesh = _build([_draped(_square(WOOD, "w"), "w")], _context(alignments=[_straight_alignment()]))
    origins = _tree_origins(mesh)
    assert len(origins) > 0
    wood = Polygon([(0, 0), (600, 0), (600, 600), (0, 600)])
    band = box(-1000, BAND_CENTRE_N - 150, 1000, BAND_CENTRE_N + 150)
    assert contains_xy(wood, origins[:, 0], origins[:, 1]).all()
    assert contains_xy(band, origins[:, 0], origins[:, 1]).all()


def test_with_near_band_0_no_tree_is_placed_and_the_whole_wood_is_canopy():
    settings = {"s": ImportSettings(near_band_m=0.0)}
    mesh = _build(
        [_draped(_square(WOOD, "w"), "w")], _context(alignments=[_straight_alignment()], settings=settings)
    )
    assert mesh.instances == ()
    assert _plan_area(_surface(mesh, "canopy_top")) == pytest.approx(600.0 * 600.0)


def test_with_no_alignment_every_wood_is_canopy_and_no_wood_gets_a_tree():
    mesh = _build([_draped(_square(WOOD, "w"), "w")], _context(alignments=[]))
    assert mesh.instances == ()
    assert _plan_area(_surface(mesh, "canopy_top")) == pytest.approx(600.0 * 600.0)
    assert _wood_object(mesh)["trees"] == 0


# --- AC3: placement ---


def test_the_tree_count_is_within_10_percent_of_the_band_area_over_the_spacing_squared():
    mesh = _build([_draped(_square(WOOD, "w"), "w")], _context(alignments=[_straight_alignment()]))
    # Today's set (T-245): the extra set, which only the presentation look draws, is not in the count.
    trees = sum(int((instance.set_index == veg.SET_TODAY).sum()) for instance in mesh.instances)
    expected = 600.0 * 300.0 / veg.TREE_SPACING_M**2
    assert trees == _wood_object(mesh)["trees"]
    assert trees == pytest.approx(expected, rel=0.10)


def test_two_bakes_of_the_same_wood_are_bit_identical():
    context = _context(alignments=[_straight_alignment()])
    first = _build([_draped(_square(WOOD, "w"), "w")], context)
    second = _build([_draped(_square(WOOD, "w"), "w")], context)
    for left, right in zip(first.instances, second.instances, strict=True):
        assert left.transforms.tobytes() == right.transforms.tobytes()
        assert left.object_index.tobytes() == right.object_index.tobytes()
    assert (
        _surface(first, "canopy_top").positions.tobytes()
        == _surface(second, "canopy_top").positions.tobytes()
    )


def test_a_changed_guid_gives_a_different_layout():
    context = _context(alignments=[_straight_alignment()])
    first = _build([_draped(_square(WOOD, "w"), "guid-one")], context)
    second = _build([_draped(_square(WOOD, "w"), "guid-two")], context)
    assert not np.array_equal(_tree_origins(first), _tree_origins(second))


def test_a_tree_row_of_80_m_gives_ten_trees_owned_by_the_row():
    row = _row([(0.0, 0.0), (80.0, 0.0)], "r")
    mesh = _build([_draped(row, "row-guid")])
    instance = _one_model(mesh, "tree_broadleaf")
    assert len(instance.transforms) == 10
    assert set(instance.object_index.tolist()) == {0}
    assert mesh.objects[0]["trees"] == 10


# --- AC4: the instances ---


def test_each_transform_stands_the_tree_at_its_height_with_its_crown_radius_in_the_plane():
    point = _point(100.0, 100.0, "p", {"height": "9"})  # 9 m: the crown radius is 0.3 x 9 = 2.7 m
    mesh = _build([_draped(point, "p-guid")])
    transform = _one_model(mesh, "tree_broadleaf").transforms[0].astype(np.float64)
    cols = transform[:9].reshape(3, 3).T  # the basis columns: x, y (the height), z
    assert np.linalg.norm(cols[1]) == pytest.approx(9.0, rel=1e-6)
    assert np.linalg.norm(cols[0]) == pytest.approx(2.7, rel=1e-6)
    assert np.linalg.norm(cols[2]) == pytest.approx(2.7, rel=1e-6)
    assert float(np.dot(cols[0], cols[2])) == pytest.approx(0.0, abs=1e-4)
    assert float(np.dot(cols[0], cols[1])) == pytest.approx(0.0, abs=1e-4)
    assert float(np.dot(cols[1], cols[2])) == pytest.approx(0.0, abs=1e-4)
    assert cols[1] == pytest.approx([0.0, 9.0, 0.0], abs=1e-4)
    assert mesh.objects[0]["height_m"] == 9.0
    assert mesh.objects[0]["crown_m"] == pytest.approx(2.7)


def test_a_two_metre_tree_has_a_crown_of_one_metre_the_minimum():
    point = _point(100.0, 100.0, "p", {"height": "2"})
    mesh = _build([_draped(point, "p-guid")])
    transform = _one_model(mesh, "tree_broadleaf").transforms[0].astype(np.float64)
    assert np.linalg.norm(transform[0:3]) == pytest.approx(1.0, rel=1e-6)
    assert np.linalg.norm(transform[3:6]) == pytest.approx(2.0, rel=1e-6)


def test_the_object_index_of_every_instance_is_in_range():
    mesh = _build(
        [
            _draped(_square(WOOD, "w"), "w"),
            _draped(_point(50.0, 50.0, "p"), "p"),
            _draped(_row([(0.0, 0.0), (80.0, 0.0)], "r"), "r"),
        ],
        _context(alignments=[_straight_alignment()]),
    )
    for instance in mesh.instances:
        assert instance.object_index.min() >= 0 and instance.object_index.max() < len(mesh.objects)


def test_the_leaf_type_picks_the_model_and_scrub_is_a_shrub():
    conifer = _square(WOOD, "w", {"leaf_type": "needleleaved"})
    mesh = _build([_draped(conifer, "w")], _context(alignments=[_straight_alignment()]))
    assert _one_model(mesh, "tree_conifer") is not None
    assert _one_model(mesh, "tree_broadleaf") is None
    shrubs = _square(WOOD, "s", subclass="scrub")
    mesh = _build([_draped(shrubs, "s")], _context(alignments=[_straight_alignment()]))
    assert _one_model(mesh, "shrub") is not None and _one_model(mesh, "tree_broadleaf") is None


def test_zabaged_style_wood_with_a_height_attribute_and_no_surface_model_is_14_m():
    wood = _square(WOOD, "w", {"height": "14", "leaf_type": "broadleaved"})
    mesh = _build([_draped(wood, "w")], _context(alignments=[_straight_alignment()]))
    summary = _wood_object(mesh)
    assert summary["height_m"] == 14.0 and summary["height_rule"] == "attribute"


def test_a_surface_model_20_m_above_the_ground_gives_a_wood_of_20_m_and_its_canopy_top_at_20_m():
    stack = TerrainStack((Flat(120.0), Flat(100.0)), surface_model=(True, False))
    mesh = _build([_draped(_square(WOOD, "w"), "w")], _context(stack=stack))
    summary = _wood_object(mesh)
    assert summary["height_rule"] == "surface"
    assert summary["height_m"] == pytest.approx(20.0)
    tops = _surface(mesh, "canopy_top").positions.astype(np.float64)
    assert np.allclose(tops[:, 1], 20.0)


def test_the_canopy_top_follows_the_ground_under_each_vertex():
    mesh = _build([_draped(_square(WOOD, "w"), "w")], _context(stack=TerrainStack((Ramp(),))))
    tops = _surface(mesh, "canopy_top").positions.astype(np.float64)
    assert np.unique(np.round(tops[:, 1], 6)).size > 1


# --- AC5: the cap ---


def test_a_tile_over_the_cap_stays_within_it_and_reports_thinned(monkeypatch):
    monkeypatch.setattr(veg, "MAX_TREES_PER_TILE", 500)
    mesh = _build([_draped(_square(WOOD, "w"), "w")], _context(alignments=[_straight_alignment()]))
    trees = sum(len(instance.transforms) for instance in mesh.instances)
    assert trees <= 500 and trees > 0
    assert mesh.thinned is True


def test_a_tile_within_the_cap_is_not_thinned():
    mesh = _build([_draped(_square(WOOD, "w"), "w")], _context(alignments=[_straight_alignment()]))
    assert mesh.thinned is False


# --- AC2 extension: the wood's shape and the invalid woods (decisions 1 and 2) ---


def test_an_invalid_wood_over_the_repair_limit_is_repaired_by_the_worker_not_skipped():
    star = [tuple(p) for p in _star(200)]
    mesh = _build(
        [_draped(_ring_feature([star], "star"), "star")], _context(alignments=[_straight_alignment()])
    )
    assert mesh.skipped == 0  # the repair worker makes the valid form (T-163, F79)
    assert len(mesh.objects) == 1


def test_a_dense_valid_wood_is_thinned_for_its_canopy_and_is_not_dropped():
    circle = [
        (300 + 280 * math.cos(t), 300 + 280 * math.sin(t))
        for t in np.linspace(0, 2 * math.pi, 4000, endpoint=False)
    ]
    mesh = _build([_draped(_ring_feature([circle], "c"), "c")], _context(alignments=[]))
    assert mesh.roofless == 0 and mesh.skipped == 0
    assert _plan_area(_surface(mesh, "canopy_top")) == pytest.approx(math.pi * 280.0**2, rel=0.02)


def test_a_wood_with_a_hole_has_a_canopy_top_without_the_hole():
    outer = [(0.0, 0.0), (600.0, 0.0), (600.0, 600.0), (0.0, 600.0)]
    hole = [(100.0, 100.0), (200.0, 100.0), (200.0, 200.0), (100.0, 200.0)]
    mesh = _build([_draped(_ring_feature([outer, hole], "h"), "h")], _context(alignments=[]))
    assert _plan_area(_surface(mesh, "canopy_top")) == pytest.approx(600.0 * 600.0 - 100.0 * 100.0, rel=1e-9)
    assert mesh.roofless == 0


# --- single trees and rows ---


def test_a_single_tree_with_no_attribute_and_no_surface_model_is_12_m_by_default():
    mesh = _build([_draped(_point(100.0, 100.0, "p"), "p")])
    assert mesh.objects[0]["height_rule"] == "default"
    assert mesh.objects[0]["height_m"] == veg.TREE_DEFAULT_M
    assert mesh.objects[0]["crown_m"] == pytest.approx(veg.TREE_DEFAULT_M * veg.CROWN_RATIO)


def test_a_single_tree_is_an_object_with_its_guid_and_its_own_instance():
    mesh = _build([_draped(_point(100.0, 100.0, "p"), "tree-guid")])
    assert mesh.objects[0]["id"] == "tree-guid"
    assert len(_one_model(mesh, "tree_broadleaf").transforms) == 1


def test_the_deadline_stops_the_bake_with_a_timeout_when_it_has_passed():
    context = _context(alignments=[_straight_alignment()], deadline=time.monotonic() - 1.0)
    with pytest.raises(MeshBakeTimeout):
        _build([_draped(_square(WOOD, "w"), "w")], context)


def test_the_deadline_is_checked_before_every_chunk_of_candidates_of_the_placement(monkeypatch):
    events: list[str] = []
    real_cells = veg.cell_trees

    def counted_cells(guid, i, j, spacing):
        events.append("cells")
        return real_cells(guid, i, j, spacing)

    monkeypatch.setattr(vegetation_mesh, "check_deadline", lambda context: events.append("deadline"))
    monkeypatch.setattr(veg, "cell_trees", counted_cells)
    _build([_draped(_square(WOOD, "w"), "w")], _context(alignments=[_straight_alignment()]))
    # The inside part spans 0..600 m by 150..450 m: 86 x 44 cells of 7 m, in chunks of 1 000.
    columns, rows = veg.grid_span(0.0, 150.0, 600.0, 450.0, veg.TREE_SPACING_M)[2:]
    assert events.count("cells") == math.ceil(columns * rows / 1000)
    for index, event in enumerate(events):
        if event == "cells":
            assert events[index - 1] == "deadline"


def test_a_wood_with_an_empty_band_part_places_no_tree_and_keeps_its_canopy():
    far = _square((5000.0, 5000.0, 5100.0, 5100.0), "far")
    mesh = _build([_draped(far, "far")], _context(alignments=[_straight_alignment()]))
    assert mesh.instances == ()
    assert _wood_object(mesh)["trees"] == 0


def test_the_object_ranges_of_the_canopy_surfaces_cover_every_object_in_order():
    mesh = _build(
        [
            _draped(_square(WOOD, "w"), "w"),
            _draped(_point(50.0, 50.0, "p"), "p"),
            _draped(_row([(0.0, 0.0), (80.0, 0.0)], "r"), "r"),
        ],
        _context(alignments=[_straight_alignment()]),
    )
    for name in ("canopy_top", "canopy_edge"):
        ranges = _surface(mesh, name).object_ranges
        assert len(ranges) == len(mesh.objects) + 1
        assert np.all(np.diff(ranges) >= 0) and ranges[-1] == len(_surface(mesh, name).indices)
    assert _surface(mesh, "canopy_top").object_ranges[1] == _surface(mesh, "canopy_top").object_ranges[2]


def test_a_single_tree_in_a_surface_model_takes_the_surface_height_by_its_surface_rule():
    stack = TerrainStack((Flat(115.0), Flat(100.0)), surface_model=(True, False))
    mesh = _build([_draped(_point(100.0, 100.0, "p"), "p")], _context(stack=stack))
    assert mesh.objects[0]["height_rule"] == "surface"
    assert mesh.objects[0]["height_m"] == pytest.approx(15.0)


def test_import_settings_accept_the_ranges_and_refuse_outside_them_naming_the_field():
    assert ImportSettings(near_band_m=0.0, tree_spacing_m=3.0).near_band_m == 0.0
    assert ImportSettings(near_band_m=1000.0, tree_spacing_m=30.0).tree_spacing_m == 30.0
    with pytest.raises(ValueError, match="near_band_m"):
        ImportSettings(near_band_m=1000.5)
    with pytest.raises(ValueError, match="near_band_m"):
        ImportSettings(near_band_m=-1.0)
    with pytest.raises(ValueError, match="tree_spacing_m"):
        ImportSettings(tree_spacing_m=2.9)
    with pytest.raises(ValueError, match="tree_spacing_m"):
        ImportSettings(tree_spacing_m=float("nan"))


@pytest.mark.parametrize("surface_name", ["canopy_top", "canopy_edge"])
def test_every_canopy_triangle_is_a_godot_front_face_clockwise_seen_from_outside(surface_name):
    outer = [(0.0, 0.0), (600.0, 0.0), (600.0, 600.0), (0.0, 600.0)]
    hole = [(100.0, 100.0), (200.0, 100.0), (200.0, 200.0), (100.0, 200.0)]
    mesh = _build(
        [_draped(_ring_feature([outer, hole], "h"), "h")], _context(alignments=[_straight_alignment()])
    )
    surface = _surface(mesh, surface_name)
    tri = surface.positions.astype(np.float64)[surface.indices.astype(np.int64).reshape(-1, 3)]
    cross = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    normal = surface.normals.astype(np.float64)[surface.indices.astype(np.int64).reshape(-1, 3)[:, 0]]
    assert np.all(np.sum(cross * normal, axis=1) < 0.0)


def test_the_canopy_top_normals_point_up_and_the_skirt_normals_point_out_of_the_wood():
    mesh = _build(
        [_draped(_square(WOOD, "w"), "w")], _context(stack=TerrainStack((Flat(100.0),)), alignments=[])
    )
    top = _surface(mesh, "canopy_top")
    assert np.allclose(top.normals, [0.0, 1.0, 0.0])
    edge = _surface(mesh, "canopy_edge")
    centre = top.positions.astype(np.float64).mean(axis=0)
    for quad in range(len(edge.positions) // 4):
        corners = edge.positions[quad * 4 : quad * 4 + 4].astype(np.float64)
        normal = edge.normals[quad * 4].astype(np.float64)
        midpoint = corners.mean(axis=0) - centre
        assert normal[1] == 0.0
        assert float(np.dot(normal[[0, 2]], midpoint[[0, 2]])) > 0.0


def test_a_shrub_is_never_drawn_as_tall_as_a_tree():
    """T-318: a scrub's canopy may come from a surface model or an attribute, far too high for shrubs."""
    height, crown = veg.shrub_size(np.array([2.0, 3.0, 18.0, 60.0]))
    assert height.tolist() == [2.0, 3.0, veg.SHRUB_MAX_M, veg.SHRUB_MAX_M]
    assert np.all(crown >= veg.CROWN_MIN_M) and np.all(crown < height)
    scrub = _square(WOOD, "s", {"height": "25"}, "scrub")
    mesh = _build([_draped(scrub, "s")], _context(alignments=[_straight_alignment()]))
    drawn = _one_model(mesh, "shrub").transforms[:, 4]
    assert 0.0 < drawn.min() and drawn.max() <= veg.SHRUB_MAX_M + 1e-6
    assert mesh.objects[0]["height_m"] == 25.0  # the data's own height is still reported

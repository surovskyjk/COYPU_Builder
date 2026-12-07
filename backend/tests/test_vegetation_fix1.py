"""T-152, fix round 1: the tile edge, the world grid, the order of the cap, the track clearance, the heights,
the seeds and the bounds on one feature's work. Synthetic woods, rows, points and terrain, built by the tests
(the helpers come from `test_vegetation_mesh`, and the shared mesh helpers from `mesh_fixtures`).
"""

from __future__ import annotations

import math
import time
import tracemalloc

import numpy as np
import pytest
from shapely import Polygon, box, contains_xy

from coypu_builder.domain import vegetation as veg
from coypu_builder.domain.buildings import HeightRule
from coypu_builder.domain.context import ContextFeature, GeometryType
from coypu_builder.domain.geometry.alignment import Alignment
from coypu_builder.domain.geometry.horizontal import HorizontalAlignment
from coypu_builder.domain.geometry.line import Line
from coypu_builder.domain.sources import ImportSettings
from coypu_builder.domain.terrain_surface import TerrainStack
from coypu_builder.io.mesh import vegetation as vegetation_mesh
from coypu_builder.io.mesh.context_mesh import MeshBakeTimeout
from coypu_builder.protocol.messages import ImportSettingsDTO
from coypu_builder.server.context import mesh_context
from mesh_fixtures import Flat, _comb
from test_vegetation_mesh import (
    BAND_CENTRE_N,
    BASE,
    BOUNDS,
    WOOD,
    _build,
    _context,
    _draped,
    _one_model,
    _plan_area,
    _point,
    _ring_feature,
    _row,
    _square,
    _straight_alignment,
    _surface,
    _tree_origins,
    _wood_object,
)


def _alignment_at(north: float, length_m: float = 1000.0) -> Alignment:
    """A straight alignment running east at `north`, from 200 m west of the origin for `length_m`."""
    return Alignment.flat(HorizontalAlignment((Line(-200.0, north, 0.0, length_m),)))


def _multipolygon(polygons: list[list[np.ndarray]], key: str) -> ContextFeature:
    """A polygon feature of several polygons, each a list of its rings (exterior first)."""
    coords, parts, starts = [], [], []
    for rings in polygons:
        starts.append(len(parts))
        for ring in rings:
            parts.append(len(coords))
            coords.extend(np.asarray(ring, dtype=np.float64).tolist())
    stacked = np.asarray(coords, dtype=np.float64)
    anchor = (float(stacked[:, 0].mean()), float(stacked[:, 1].mean()))
    return ContextFeature(
        key,
        GeometryType.POLYGON,
        stacked,
        np.asarray(parts, dtype=np.int32),
        np.asarray(starts, dtype=np.int32),
        {},
        anchor,
        "wood",
    )


def _multipoint(points: list[tuple[float, float]], key: str, attributes=None) -> ContextFeature:
    coords = np.asarray(points, dtype=np.float64)
    return ContextFeature(
        key,
        GeometryType.POINT,
        coords,
        np.arange(len(coords), dtype=np.int32),
        np.zeros(0, dtype=np.int32),
        {} if attributes is None else attributes,
        (float(coords[0, 0]), float(coords[0, 1])),
        "tree",
    )


def _heights(mesh, model: str = "tree_broadleaf") -> np.ndarray:
    """Each tree's height: the length of its y column."""
    transforms = _one_model(mesh, model).transforms.astype(np.float64)
    return np.linalg.norm(transforms[:, 3:6], axis=1)


def _yaw(transform: np.ndarray) -> float:
    """The yaw of one tree: the direction of its x column."""
    return math.atan2(-float(transform[2]), float(transform[0]))


# --- B1: a wood past its tile's edge keeps its band (decision B1) ---


def test_a_wood_past_its_tiles_edge_keeps_its_band_and_gets_trees_across_it():
    context = mesh_context(
        TerrainStack((Flat(100.0),)), BASE, 0, 0, [_alignment_at(250.0)], {"s": ImportSettings()}
    )
    wood = _square((-100.0, 100.0, 600.0, 400.0), "w")
    mesh = vegetation_mesh.build_vegetation([_draped(wood, "w")], context)
    assert _plan_area(_surface(mesh, "canopy_top")) < 1.0
    transforms = np.concatenate([instance.transforms for instance in mesh.instances]).astype(np.float64)
    east = transforms[:, 9] + context.bounds[0]
    north = context.bounds[1] - transforms[:, 11]
    assert east.max() > 550.0 and east.min() < 0.0
    assert np.all(np.abs(north - 250.0) <= 150.0 + 1e-3)


# --- AC2: holes and the clearance of the track ---


def test_no_tree_stands_in_a_hole_of_a_wood_inside_the_band():
    outer = [(0.0, 0.0), (600.0, 0.0), (600.0, 600.0), (0.0, 600.0)]
    hole = [(200.0, 200.0), (400.0, 200.0), (400.0, 400.0), (200.0, 400.0)]
    mesh = _build(
        [_draped(_ring_feature([outer, hole], "h"), "h")], _context(alignments=[_straight_alignment()])
    )
    origins = _tree_origins(mesh)
    assert len(origins) > 0
    assert not contains_xy(Polygon(hole), origins[:, 0], origins[:, 1]).any()


def test_no_tree_stands_within_the_track_clearance_of_its_centreline():
    mesh = _build([_draped(_square(WOOD, "w"), "w")], _context(alignments=[_straight_alignment()]))
    origins = _tree_origins(mesh)
    assert len(origins) > 0
    assert np.all(np.abs(origins[:, 1] - 300.0) >= veg.TRACK_CLEARANCE_M - 1e-6)


# --- the canopy: the skirt, the tree base and the part cap ---


def test_the_skirt_runs_from_the_ground_to_the_canopy_top_and_the_top_is_at_the_height():
    mesh = _build([_draped(_square(WOOD, "w"), "w")], _context(alignments=[]))
    edge_heights = np.round(_surface(mesh, "canopy_edge").positions[:, 1].astype(np.float64), 6)
    top_heights = np.round(_surface(mesh, "canopy_top").positions[:, 1].astype(np.float64), 6)
    assert np.unique(edge_heights).tolist() == [0.0, 18.0]
    assert np.unique(top_heights).tolist() == [18.0]


def test_a_tree_stands_on_the_ground_under_it():
    stack = TerrainStack((Flat(105.0),))
    mesh = _build([_draped(_point(100.0, 100.0, "p"), "p")], _context(stack=stack))
    assert _one_model(mesh, "tree_broadleaf").transforms[0, 10] == pytest.approx(5.0, abs=1e-4)
    woodland = _build(
        [_draped(_square(WOOD, "w"), "w")], _context(stack=stack, alignments=[_straight_alignment()])
    )
    assert np.allclose(_one_model(woodland, "tree_broadleaf").transforms[:, 10], 5.0, atol=1e-4)


def test_a_canopy_keeps_its_largest_parts_up_to_the_part_cap_and_counts_the_rest(monkeypatch):
    monkeypatch.setattr(vegetation_mesh, "MAX_CANOPY_PARTS", 2)
    sizes = [10.0, 20.0, 30.0, 40.0, 50.0]
    rings = [
        [box(index * 100.0, 0.0, index * 100.0 + size, size).exterior.coords[:-1]]
        for index, size in enumerate(sizes)
    ]
    mesh = _build([_draped(_multipolygon(rings, "m"), "m")], _context(alignments=[]))
    assert _plan_area(_surface(mesh, "canopy_top")) == pytest.approx(50.0**2 + 40.0**2, rel=1e-9)
    assert mesh.roofless == 3


def test_a_canopy_top_that_cannot_be_made_keeps_its_skirt_and_is_counted(monkeypatch):
    monkeypatch.setattr(vegetation_mesh, "area_surface", lambda rings: (None, None))
    mesh = _build([_draped(_square(WOOD, "w"), "w")], _context(alignments=[]))
    assert len(_surface(mesh, "canopy_edge").indices) > 0
    assert len(_surface(mesh, "canopy_top").indices) == 0
    assert mesh.roofless == 1


def test_the_reviewers_25000_vertex_comb_wood_bakes_in_under_5_seconds_and_checks_its_deadline(monkeypatch):
    calls = []
    real = vegetation_mesh.check_deadline

    def counting(context):
        calls.append(1)
        real(context)

    monkeypatch.setattr(vegetation_mesh, "check_deadline", counting)
    ring = _comb(2500, 4)  # 25 002 open vertices, valid
    settings = {"s": ImportSettings(near_band_m=10.0)}
    started = time.perf_counter()
    mesh = _build(
        [_draped(_ring_feature([ring], "c"), "c")],
        _context(alignments=[_alignment_at(20.0, length_m=6000.0)], settings=settings),
    )
    elapsed = time.perf_counter() - started
    assert elapsed < 5.0
    assert mesh.skipped == 0 and mesh.roofless >= 1500
    assert len(calls) >= 1000  # the canopy checks the deadline in its loops, not only between features


# --- the cap: the order of the authored trees, the widening and the stride ---


def test_authored_trees_are_admitted_nearest_the_track_first_and_a_row_is_kept_or_refused_whole(monkeypatch):
    monkeypatch.setattr(veg, "MAX_TREES_PER_TILE", 3)
    point = _point(100.0, 300.0, "p")  # on the track: distance 0, one tree
    row_b = _row([(0.0, 320.0), (24.0, 320.0)], "b")  # 20 m from the track, three trees
    row_a = _row([(0.0, 500.0), (16.0, 500.0)], "a")  # 200 m from the track, two trees
    mesh = _build(
        [_draped(point, "p"), _draped(row_b, "b"), _draped(row_a, "a")],
        _context(alignments=[_straight_alignment()]),
    )
    assert [obj["trees"] for obj in mesh.objects] == [1, 0, 2]
    assert mesh.skipped == 1 and mesh.thinned is True


def test_a_single_point_over_the_cap_is_refused_whole_as_a_row_is(monkeypatch):
    monkeypatch.setattr(veg, "MAX_TREES_PER_TILE", 2)
    points = [_draped(_point(100.0 + 20.0 * k, 300.0, f"p{k}"), f"p{k}") for k in range(3)]
    mesh = _build(points, _context(alignments=[_straight_alignment()]))
    assert sum(obj["trees"] for obj in mesh.objects) == 2
    assert mesh.skipped == 1 and mesh.thinned is True


def test_woodland_trees_widen_their_spacing_to_fit_the_cap_and_are_not_cut_at_the_tail(monkeypatch):
    monkeypatch.setattr(veg, "MAX_TREES_PER_TILE", 1500)
    mesh = _build([_draped(_square(WOOD, "w"), "w")], _context(alignments=[_straight_alignment()]))
    origins = _tree_origins(mesh)
    assert 1200 <= len(origins) < 1500  # widened to fit, not cut by a stride that fills the budget exactly
    assert mesh.thinned is True
    assert origins[:, 1].min() < 170.0 and origins[:, 1].max() > 430.0


def test_woodland_trees_past_the_last_widening_are_thinned_by_a_uniform_stride(monkeypatch):
    monkeypatch.setattr(veg, "MAX_TREES_PER_TILE", 1500)
    monkeypatch.setattr(vegetation_mesh, "BUDGET_STEPS", 0)
    mesh = _build([_draped(_square(WOOD, "w"), "w")], _context(alignments=[_straight_alignment()]))
    origins = _tree_origins(mesh)
    assert len(origins) == 1500
    assert origins[:, 1].min() < 170.0 and origins[:, 1].max() > 430.0
    assert mesh.thinned is True


def test_a_tile_over_the_cap_of_authored_trees_refuses_the_rest_and_places_no_woodland_tree(monkeypatch):
    monkeypatch.setattr(veg, "MAX_TREES_PER_TILE", 1)
    mesh = _build(
        [_draped(_point(100.0, 300.0, "p"), "p"), _draped(_square(WOOD, "w"), "w")],
        _context(alignments=[_straight_alignment()]),
    )
    assert _wood_object(mesh, 1)["trees"] == 0
    assert mesh.thinned is True


# --- the seeds: the yaws of single, row and woodland trees follow their GUID (decisions 10 to 12) ---


def test_a_single_tree_yaw_follows_its_guid():
    first = _build([_draped(_point(100.0, 100.0, "p"), "guid-a")])
    again = _build([_draped(_point(100.0, 100.0, "p"), "guid-a")])
    other = _build([_draped(_point(100.0, 100.0, "p"), "guid-b")])
    yaw = _yaw(_one_model(first, "tree_broadleaf").transforms[0].astype(np.float64))
    assert yaw == _yaw(_one_model(again, "tree_broadleaf").transforms[0].astype(np.float64))
    assert yaw != _yaw(_one_model(other, "tree_broadleaf").transforms[0].astype(np.float64))


def test_a_row_tree_yaw_follows_its_guid():
    first = _build([_draped(_row([(0.0, 0.0), (80.0, 0.0)], "r"), "row-a")])
    other = _build([_draped(_row([(0.0, 0.0), (80.0, 0.0)], "r"), "row-b")])
    left = _one_model(first, "tree_broadleaf").transforms.astype(np.float64)
    right = _one_model(other, "tree_broadleaf").transforms.astype(np.float64)
    assert not np.array_equal(left[:, 0:3], right[:, 0:3])


def test_the_yaws_of_the_points_of_a_multipoint_differ_from_one_tree_to_the_next():
    mesh = _build([_draped(_multipoint([(100.0 + 10.0 * k, 100.0) for k in range(6)], "mp"), "mp")])
    transforms = _one_model(mesh, "tree_broadleaf").transforms.astype(np.float64)
    assert len(transforms) == 6
    assert len({round(_yaw(transform), 6) for transform in transforms}) == 6


def test_the_yaws_of_a_row_differ_from_one_tree_to_the_next():
    mesh = _build([_draped(_row([(0.0, 0.0), (80.0, 0.0)], "r"), "r")])
    transforms = _one_model(mesh, "tree_broadleaf").transforms.astype(np.float64)
    assert len(transforms) == 10
    assert len({round(_yaw(transform), 6) for transform in transforms}) == 10


def test_a_woodland_tree_size_and_yaw_follow_its_guid():
    context = _context(alignments=[_straight_alignment()])
    first = _build([_draped(_square(WOOD, "w"), "wood-a")], context)
    other = _build([_draped(_square(WOOD, "w"), "wood-b")], context)
    assert not np.array_equal(_heights(first), _heights(other))
    left = _one_model(first, "tree_broadleaf").transforms.astype(np.float64)
    right = _one_model(other, "tree_broadleaf").transforms.astype(np.float64)
    assert not np.array_equal(left[:, 0:3], right[:, 0:3])


# --- the heights: percentile, clamp, valid-sample fraction, rules (decisions 15-19, 32-35) ---


def test_the_canopy_is_the_75th_percentile_of_a_field_with_spread():
    assert veg.canopy_height(np.linspace(0.0, 40.0, 41), None, "wood").height_m == pytest.approx(30.0)


def test_an_attribute_height_is_clamped_to_the_range_by_the_literal_limits():
    assert veg.canopy_height(None, (80.0, "height", "80"), "wood").height_m == 60.0
    assert veg.canopy_height(None, (1.0, "height", "1"), "wood").height_m == 2.0


def test_a_surface_canopy_is_clamped_by_the_literal_limits():
    assert veg.canopy_height(np.full(40, 90.0), None, "wood").height_m == 60.0
    assert veg.canopy_height(np.full(40, 0.5), None, "wood").height_m == 2.0


def test_the_surface_needs_a_tenth_of_its_samples_and_not_just_five():
    samples = np.full(40, np.nan)
    samples[:9] = 20.0
    assert veg.canopy_height(samples, None, "wood").rule is HeightRule.DEFAULT
    samples[9] = 20.0
    assert veg.canopy_height(samples, None, "wood").rule is HeightRule.SURFACE


def test_a_single_tree_attribute_height_is_clamped_to_the_range():
    mesh = _build([_draped(_point(100.0, 100.0, "p", {"height": "400"}), "p")])
    assert mesh.objects[0]["height_m"] == 60.0
    assert mesh.objects[0]["height_rule"] == "attribute"


def test_a_single_tree_takes_its_attribute_before_the_surface_model():
    stack = TerrainStack((Flat(120.0), Flat(100.0)), surface_model=(True, False))
    mesh = _build([_draped(_point(100.0, 100.0, "p", {"height": "9"}), "p")], _context(stack=stack))
    assert mesh.objects[0]["height_rule"] == "attribute"
    assert mesh.objects[0]["height_m"] == pytest.approx(9.0)


def test_a_row_takes_its_height_attribute():
    mesh = _build([_draped(_row([(0.0, 0.0), (80.0, 0.0)], "r", {"height": "9"}), "r")])
    assert np.allclose(_heights(mesh), 9.0)


def test_the_woodland_tree_heights_are_the_canopy_times_a_seeded_factor_in_its_range():
    mesh = _build(
        [_draped(_square(WOOD, "w", {"height": "20"}), "w")], _context(alignments=[_straight_alignment()])
    )
    heights = _heights(mesh)
    assert heights.min() >= 20.0 * 0.8 - 1e-4 and heights.max() <= 20.0 * 1.2 + 1e-4
    assert heights.std() > 0.0


# --- the multipoint and the bound on one feature's work (decisions S2, S3) ---


def test_a_multipoint_is_one_object_with_one_tree_per_point():
    mesh = _build([_draped(_multipoint([(100.0, 100.0), (110.0, 100.0), (120.0, 100.0)], "mp"), "mp")])
    assert len(mesh.objects) == 1
    assert mesh.objects[0]["trees"] == 3
    assert len(_one_model(mesh, "tree_broadleaf").transforms) == 3
    assert set(_one_model(mesh, "tree_broadleaf").object_index.tolist()) == {0}


def test_a_billion_metre_row_is_refused_before_its_trees_are_built():
    row = _row([(0.0, 0.0), (1e9, 0.0)], "r")
    tracemalloc.start()
    try:
        mesh = _build([_draped(row, "r")])
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 50 * 2**20
    assert mesh.instances == () and mesh.skipped == 1 and mesh.thinned is True


# --- the protocol's defaults (decisions S6, 26 and 27) ---


def test_the_import_settings_defaults_are_the_domain_constants():
    settings = ImportSettingsDTO()
    assert settings.near_band_m == veg.NEAR_BAND_M
    assert settings.tree_spacing_m == veg.TREE_SPACING_M


# --- the grid's bound before allocation (decision S5) ---


def test_the_candidates_of_a_tile_are_bounded_before_any_is_built(monkeypatch):
    """Each placement pass builds at most MAX_CANDIDATES_PER_TILE candidates, and the passes after the first
    (which widen the spacing to fit the tree cap) build fewer than the one before them."""
    built = []
    passes = []
    real = veg.cell_trees
    real_all = vegetation_mesh._Bake._place_all

    def counting(guid, i, j, spacing):
        built.append(len(i))
        return real(guid, i, j, spacing)

    def counting_pass(self, scale):
        built.clear()
        blocks = real_all(self, scale)
        passes.append(sum(built))
        return blocks

    monkeypatch.setattr(veg, "cell_trees", counting)
    monkeypatch.setattr(vegetation_mesh._Bake, "_place_all", counting_pass)
    wide = [(-1000.0, 100.0), (60000.0, 100.0), (60000.0, 500.0), (-1000.0, 500.0)]
    alignment = _alignment_at(300.0, length_m=62000.0)
    mesh = _build([_draped(_ring_feature([wide], "far"), "far")], _context(alignments=[alignment]))
    assert passes, "the woodland was never placed"
    assert all(count <= veg.MAX_CANDIDATES_PER_TILE for count in passes), passes
    assert passes == sorted(passes, reverse=True), passes
    assert mesh.thinned is True


# --- F3: the behaviours the decisions pin (T-152, fix round 2: P1, P3 to P6, the deadline, near_band_m 4) ---


def _wood_trees_at(north: float) -> np.ndarray:
    """The absolute (E, N) of the trees of a 500 m wood at the origin, with a track east along `north`."""
    mesh = _build(
        [_draped(_square((0.0, 0.0, 500.0, 500.0), "w"), "w")], _context(alignments=[_alignment_at(north)])
    )
    return _tree_origins(mesh)


def test_a_tree_far_from_both_band_edges_and_tracks_stays_put_when_the_track_moves_10_m():
    """P1 (T-152, F3, decision S5): every tree more than 12 m from each band edge and from both tracks is in
    both bakes. The move is 10 m, not 1 m: at 1 m the cell index of the wood's bounds does not change, so a
    bounds-relative grid would pass."""
    before = _wood_trees_at(270.0)
    after = _wood_trees_at(280.0)
    lines = (120.0, 130.0, 420.0, 430.0, 270.0, 280.0)

    def interior(points: np.ndarray) -> np.ndarray:
        keep = np.ones(len(points), dtype=bool)
        for line in lines:
            keep &= np.abs(points[:, 1] - line) > 12.0
        return keep

    kept_before = {(float(e), float(n)) for e, n in before[interior(before)]}
    kept_after = {(float(e), float(n)) for e, n in after[interior(after)]}
    assert len(kept_before) > 1000
    assert kept_before <= {(float(e), float(n)) for e, n in after}
    assert kept_after <= {(float(e), float(n)) for e, n in before}


def test_the_same_cell_takes_different_sizes_and_yaws_in_two_woods():
    """P3 (T-152, F3, R12): the seeds of a cell depend on its wood's GUID, so two woods never share a cell's
    size factor or yaw."""
    i = np.arange(50)
    j = np.full(50, 3)
    _east_a, _north_a, factor_a, yaw_a = veg.cell_trees("wood-a", i, j, 7.0)
    _east_b, _north_b, factor_b, yaw_b = veg.cell_trees("wood-b", i, j, 7.0)
    assert np.all(factor_a != factor_b)
    assert np.all(yaw_a != yaw_b)


def test_a_near_point_wins_the_cap_over_a_far_point_whatever_their_guids(monkeypatch):
    """P4 (T-152, F3, N18): with room for one tree, the point nearer the track wins, though its GUID sorts
    last."""
    monkeypatch.setattr(veg, "MAX_TREES_PER_TILE", 1)
    far = _draped(_point(100.0, 500.0, "a-far"), "a-far")
    near = _draped(_point(100.0, 300.0, "z-near"), "z-near")
    mesh = _build([far, near], _context(alignments=[_straight_alignment()]))
    assert {obj["id"]: obj["trees"] for obj in mesh.objects} == {"a-far": 0, "z-near": 1}
    assert mesh.skipped == 1 and mesh.thinned is True


def test_the_clearance_the_jitter_and_the_size_range_are_pinned_to_their_literal_values():
    """P5 (T-152, F3, N04 and N22): the constants are the decided values, not values read back by the
    tests."""
    assert veg.TRACK_CLEARANCE_M == 6.0
    assert veg.JITTER == 0.4
    assert veg.SIZE_FACTOR_RANGE == (0.8, 1.2)


def test_a_diagonal_strip_whose_grid_exceeds_the_bound_is_widened_and_thinned_below_3000_trees():
    """P6 (T-152, F3, N30): a 30 m by 5 km strip on the diagonal, beside a track on the same diagonal. Its
    bounding box holds about 258 000 cells at spacing 7 m, above MAX_CANDIDATES_PER_TILE, so the spacing
    widens; the strip holds fewer than 3 000 trees, and the tile is thinned."""
    direction = np.array([1.0, 1.0]) / math.sqrt(2.0)
    normal = np.array([-1.0, 1.0]) / math.sqrt(2.0)
    start = np.zeros(2)
    end = start + 5000.0 * direction
    ring = [
        tuple(start + 15.0 * normal),
        tuple(end + 15.0 * normal),
        tuple(end - 15.0 * normal),
        tuple(start - 15.0 * normal),
    ]
    track = start + 40.0 * normal
    alignment = Alignment.flat(HorizontalAlignment((Line(track[0], track[1], math.pi / 4, 6000.0),)))
    mesh = _build([_draped(_ring_feature([ring], "d"), "d")], _context(alignments=[alignment]))
    trees = sum(obj["trees"] for obj in mesh.objects)
    assert 0 < trees < 3000
    assert mesh.thinned is True


def test_the_deadline_raises_on_its_50th_check_inside_the_comb_bake_and_the_timeout_propagates(monkeypatch):
    """The deadline (T-152, F3, N15 and N16): a bake of 2 500 teeth passes many checks, and the 50th raises.
    The timeout must reach the caller; a mutant that checks less often never reaches the 50th."""
    calls = []

    def expiring(context):
        calls.append(1)
        if len(calls) == 50:
            raise MeshBakeTimeout()

    monkeypatch.setattr(vegetation_mesh, "check_deadline", expiring)
    settings = {"s": ImportSettings(near_band_m=10.0)}
    with pytest.raises(MeshBakeTimeout):
        _build(
            [_draped(_ring_feature([_comb(2500, 4)], "c"), "c")],
            _context(alignments=[_alignment_at(20.0, length_m=6000.0)], settings=settings),
        )
    assert len(calls) == 50


def test_a_near_band_below_the_clearance_keeps_the_canopy_outside_the_clearance():
    """Decision 4 (T-152, round 2): the effective band is max(near_band_m, TRACK_CLEARANCE_M), so at 4 m no
    canopy vertex lies within 6 m of the track."""
    settings = {"s": ImportSettings(near_band_m=4.0)}
    mesh = _build(
        [_draped(_square(WOOD, "w"), "w")], _context(alignments=[_straight_alignment()], settings=settings)
    )
    for name in ("canopy_top", "canopy_edge"):
        positions = _surface(mesh, name).positions.astype(np.float64)
        assert len(positions) > 0
        north = BOUNDS[1] - positions[:, 2]
        assert np.abs(north - BAND_CENTRE_N).min() >= veg.TRACK_CLEARANCE_M - 1e-3

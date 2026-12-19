"""T-245: a woodland's extra set of trees, which the presentation look draws beside today's set.

The extra set stands on the world grid shifted by half a cell, with salts of its own. It is placed after
today's set, so today's set is unchanged, and it fills only what the tile's cap leaves. Points and rows have
none. Each instance carries its set on the wire (`<instances>.set`).

The reference for "unchanged" is the same bake with the extra set's placement switched off, which is master's
code path: the arrays of today's set must be bit-identical to it, and a prefix of each instance set.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import numpy as np
import pytest
from shapely import Polygon, contains_xy

from coypu_io_mesh import vegetation as vegetation_mesh
from coypu_io_mesh.context_mesh import MeshContext
from coypu_kernel.crs import BasePoint, points_to_godot
from coypu_kernel.terrain_surface import TerrainStack
from coypu_model import vegetation as veg
from coypu_model.sources import ImportSettings
from mesh_fixtures import Flat
from test_vegetation_mesh import (
    BOUNDS,
    WOOD,
    _build,
    _context,
    _draped,
    _point,
    _ring_feature,
    _row,
    _square,
    _straight_alignment,
)
from test_vegetation_protocol import _import, _mesh, _wire, _woods_scene

REPO_ROOT = Path(__file__).resolve().parents[2]
DOUBLING_TOLERANCE = 0.05  # criterion 2: the extra set doubles the woodland trees within 5 %
LARGE_WOOD_TREES = 100  # a wood with at least this many trees of today's set is held to the 5 % on its own


def _no_extra(monkeypatch) -> None:
    """Master's bake: the extra set is not placed."""
    monkeypatch.setattr(vegetation_mesh._Bake, "_place_extra", lambda self, remaining: None)


def _set_of(instance) -> np.ndarray:
    assert instance.set_index is not None, instance.name
    assert instance.set_index.dtype == np.uint8 and instance.set_index.shape == (len(instance.transforms),)
    return instance.set_index


def _counts(mesh) -> tuple[int, int]:
    today = sum(int((_set_of(instance) == veg.SET_TODAY).sum()) for instance in mesh.instances)
    extra = sum(int((_set_of(instance) == veg.SET_EXTRA).sum()) for instance in mesh.instances)
    return today, extra


def _mixed_scene():
    """A wood crossed by the band, a point tree and a tree row inside the band, and a second wood."""
    return [
        _draped(_square(WOOD, "wood-a"), "wood-a"),
        _draped(_square((-400.0, 200.0, -100.0, 420.0), "wood-b", subclass="scrub"), "wood-b"),
        _draped(_point(-150.0, 310.0, "point"), "point"),
        _draped(_row([(-180.0, 290.0), (-20.0, 290.0)], "row"), "row"),
    ]


def _assert_today_is_master(mesh, master) -> None:
    """Every instance set of `master` is a prefix of the same set of `mesh`, bit for bit, and `mesh` adds only
    extra trees after it; the objects are the same."""
    by_name = {instance.name: instance for instance in mesh.instances}
    assert set(by_name) == {instance.name for instance in master.instances}
    for reference in master.instances:
        instance = by_name[reference.name]
        count = len(reference.transforms)
        sets = _set_of(instance)
        assert (sets[:count] == veg.SET_TODAY).all() and (sets[count:] == veg.SET_EXTRA).all()
        assert instance.transforms[:count].tobytes() == reference.transforms.tobytes()
        assert instance.object_index[:count].tobytes() == reference.object_index.tobytes()
    assert [dict(obj) for obj in mesh.objects] == [dict(obj) for obj in master.objects]
    assert mesh.thinned == master.thinned


# --- the grid and its salts ---


def test_the_extra_grid_is_the_world_grid_shifted_by_half_a_cell():
    spacing = 7.0
    i0, j0, columns, rows = veg.extra_grid_span(0.0, 0.0, 70.0, 70.0, spacing)
    assert (i0, j0, columns, rows) == (-1, -1, 11, 11)
    i = np.arange(-5, 6)
    j = np.arange(3, 14)
    east, north, _factor, _yaw = veg.extra_cell_trees("g", i, j, spacing)
    bound = veg.JITTER * spacing + 1e-9
    assert np.all(np.abs(east - (i + 1.0) * spacing) <= bound)
    assert np.all(np.abs(north - (j + 1.0) * spacing) <= bound)


def test_the_extra_set_has_its_own_jitter_size_and_yaw_streams():
    i = np.arange(0, 400) % 20
    j = np.arange(0, 400) // 20
    today = veg.cell_trees("guid", i, j, 7.0)
    extra = veg.extra_cell_trees("guid", i, j, 7.0)
    # The offsets from each grid's own centres differ, and so do the sizes and the yaws.
    assert not np.allclose(today[0] - (i + 0.5) * 7.0, extra[0] - (i + 1.0) * 7.0)
    assert not np.allclose(today[1] - (j + 0.5) * 7.0, extra[1] - (j + 1.0) * 7.0)
    assert not np.allclose(today[2], extra[2])
    assert not np.allclose(today[3], extra[3])
    low, high = veg.SIZE_FACTOR_RANGE
    assert np.all((extra[2] >= low) & (extra[2] <= high))
    assert np.all((extra[3] >= 0.0) & (extra[3] < 2.0 * np.pi))


def test_the_extra_salts_are_new_streams():
    salts = [
        veg.SALT_JITTER_E,
        veg.SALT_JITTER_N,
        veg.SALT_SIZE,
        veg.SALT_CELL_YAW,
        veg.SALT_POINT_YAW,
        veg.SALT_ROW_YAW,
        veg.SALT_EXTRA_JITTER_E,
        veg.SALT_EXTRA_JITTER_N,
        veg.SALT_EXTRA_SIZE,
        veg.SALT_EXTRA_YAW,
    ]
    assert len(set(salts)) == len(salts)


# --- today's set unchanged (criterion 2, mutant "the extra set placed before set 0") ---


def test_todays_set_is_bit_identical_to_the_bake_without_the_extra_set(monkeypatch):
    context = _context(alignments=[_straight_alignment()])
    mesh = _build(_mixed_scene(), context)
    _no_extra(monkeypatch)
    master = _build(_mixed_scene(), context)
    _assert_today_is_master(mesh, master)
    assert _counts(mesh)[1] > 0


def test_a_cap_that_cuts_the_extra_set_leaves_todays_set_whole(monkeypatch):
    context = _context(alignments=[_straight_alignment()])
    full = _build(_mixed_scene(), context)
    today, extra = _counts(full)
    cap = today + extra // 3
    monkeypatch.setattr(veg, "MAX_TREES_PER_TILE", cap)
    mesh = _build(_mixed_scene(), context)
    assert _counts(mesh) == (today, cap - today)
    assert mesh.thinned is False
    _no_extra(monkeypatch)
    master = _build(_mixed_scene(), context)
    _assert_today_is_master(mesh, master)


def test_the_cut_extra_set_is_spread_across_the_woods_by_a_uniform_stride(monkeypatch):
    context = _context(alignments=[_straight_alignment()])
    today, extra = _counts(_build(_mixed_scene(), context))
    monkeypatch.setattr(veg, "MAX_TREES_PER_TILE", today + extra // 2)
    mesh = _build(_mixed_scene(), context)
    owners = np.concatenate(
        [instance.object_index[_set_of(instance) == veg.SET_EXTRA] for instance in mesh.instances]
    )
    assert set(owners.tolist()) == {0, 1}  # both woods keep a share of the extra set


# --- the cap (criterion 2) ---


def test_a_tile_at_its_cap_holds_no_extra_tree(monkeypatch):
    monkeypatch.setattr(veg, "MAX_TREES_PER_TILE", 500)
    mesh = _build(_mixed_scene(), _context(alignments=[_straight_alignment()]))
    assert mesh.thinned is True
    today, extra = _counts(mesh)
    assert today <= 500 and extra == 0


def test_a_tile_whose_trees_fit_exactly_holds_no_extra_tree(monkeypatch):
    context = _context(alignments=[_straight_alignment()])
    today, _extra = _counts(_build(_mixed_scene(), context))
    monkeypatch.setattr(veg, "MAX_TREES_PER_TILE", today)
    mesh = _build(_mixed_scene(), context)
    assert _counts(mesh) == (today, 0)
    assert mesh.thinned is False


def test_the_tile_cap_counts_both_sets(monkeypatch):
    context = _context(alignments=[_straight_alignment()])
    today, extra = _counts(_build(_mixed_scene(), context))
    for cap in (today + 1, today + extra // 2, today + extra - 1):
        monkeypatch.setattr(veg, "MAX_TREES_PER_TILE", cap)
        mesh = _build(_mixed_scene(), context)
        assert sum(len(instance.transforms) for instance in mesh.instances) == cap


# --- which trees have an extra set ---


def test_points_and_rows_have_no_extra_set():
    scene = [
        _draped(_point(-150.0, 310.0, "point"), "point"),
        _draped(_row([(0, 290), (160, 290)], "row"), "row"),
    ]
    mesh = _build(scene, _context(alignments=[_straight_alignment()]))
    today, extra = _counts(mesh)
    assert today == 1 + veg.row_count(160.0) and extra == 0


def test_the_extra_trees_stand_in_the_band_inside_the_wood_and_clear_of_the_track():
    mesh = _build([_draped(_square(WOOD, "w"), "w")], _context(alignments=[_straight_alignment()]))
    instance = mesh.instances[0]
    extra = instance.transforms[_set_of(instance) == veg.SET_EXTRA].astype(np.float64)
    east = extra[:, 9] + BOUNDS[0]
    north = BOUNDS[1] - extra[:, 11]
    inside = Polygon([(WOOD[0], WOOD[1]), (WOOD[2], WOOD[1]), (WOOD[2], WOOD[3]), (WOOD[0], WOOD[3])])
    assert contains_xy(inside, east, north).all()
    distance = np.abs(north - 300.0)
    assert np.all(distance <= veg.NEAR_BAND_M + 1e-3) and np.all(distance >= veg.TRACK_CLEARANCE_M - 1e-3)


def test_an_extra_tree_belongs_to_its_woodland_and_takes_its_model():
    mesh = _build(_mixed_scene(), _context(alignments=[_straight_alignment()]))
    for instance in mesh.instances:
        owners = instance.object_index[_set_of(instance) == veg.SET_EXTRA]
        subclasses = {mesh.objects[int(owner)]["subclass"] for owner in owners}
        assert subclasses <= {"wood", "scrub"}
        if instance.model == "shrub":
            assert subclasses <= {"scrub"}


def test_a_woodlands_tree_count_is_its_set_of_today():
    mesh = _build(_mixed_scene(), _context(alignments=[_straight_alignment()]))
    for index in (0, 1):
        owned = sum(
            int(((instance.object_index == index) & (_set_of(instance) == veg.SET_TODAY)).sum())
            for instance in mesh.instances
        )
        assert mesh.objects[index]["trees"] == owned > 0


# --- doubling on the context fixture (criterion 2) ---


@pytest.fixture(scope="module")
def context_woods() -> tuple[list[list[list[float]]], object]:
    """The capture's synthetic woods (tools/write_import_samples.py) and the Kralupy alignment they lie by."""
    pytest.importorskip("rasterio")
    pytest.importorskip("scipy")
    spec = importlib.util.spec_from_file_location(
        "write_import_samples", REPO_ROOT / "tools" / "write_import_samples.py"
    )
    assert spec is not None and spec.loader is not None
    module: ModuleType = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _footprints, rings, _water, _rows = module.context_layout()

    from coypu_io_landxml.reader import read_landxml, to_alignment
    from coypu_kernel.crs import ProjectCRS

    raw = read_landxml(module.LANDXML_FIXTURE)[0]
    alignment = to_alignment(raw, ProjectCRS(f"EPSG:{module.EPSG_S_JTSK}")).alignment
    return rings, alignment


def _wood_context(ring: np.ndarray, alignment) -> MeshContext:
    """A tile of its own for one wood, so the cap is never what limits it."""
    min_e, min_n = ring.min(axis=0) - 50.0
    max_e, max_n = ring.max(axis=0) + 50.0
    base = BasePoint(float(min_e), float(min_n), 100.0)
    origin = points_to_godot(np.array([[min_e, min_n, base.height]]), base, dtype=np.float64)[0]
    return MeshContext(
        stack=TerrainStack((Flat(100.0),)),
        base=base,
        origin=(float(origin[0]), float(origin[1]), float(origin[2])),
        bounds=(float(min_e), float(min_n), float(max_e), float(max_n)),
        alignments=(alignment,),
        settings={"s": ImportSettings()},
    )


def test_on_the_context_fixture_the_extra_set_doubles_the_woodland_trees(context_woods):
    rings, alignment = context_woods
    totals = np.zeros(2)
    large = 0
    for number, ring in enumerate(rings):
        points = np.asarray(ring[:-1], dtype=np.float64)
        feature = _ring_feature([[tuple(p) for p in points]], f"wood-{number}")
        mesh = _build([_draped(feature, f"wood-{number}")], _wood_context(points, alignment))
        assert mesh.thinned is False
        today, extra = _counts(mesh)
        totals += (today, extra)
        if today >= LARGE_WOOD_TREES:
            large += 1
            assert (today + extra) / today == pytest.approx(2.0, rel=DOUBLING_TOLERANCE), number
    assert large >= 10
    assert totals[0] > 0
    assert (totals[0] + totals[1]) / totals[0] == pytest.approx(2.0, rel=DOUBLING_TOLERANCE)


# --- the wire ---


async def test_each_instance_carries_its_set_on_the_wire_as_one_byte(tmp_path):
    wire = await _wire()
    await _import(wire, _woods_scene(tmp_path))
    reply, blobs, _events = await _mesh(wire)
    assert reply.type == "res", reply.error
    result = reply.result
    for instance in result["instances"]:
        sets = np.asarray(blobs[f"{instance['name']}.set"])
        owners = np.asarray(blobs[f"{instance['name']}.object_index"])
        assert sets.dtype == np.uint8 and sets.shape == (instance["count"],)
        assert set(np.unique(sets).tolist()) <= {veg.SET_TODAY, veg.SET_EXTRA}
        first_extra = int(np.argmax(sets == veg.SET_EXTRA)) if (sets == veg.SET_EXTRA).any() else len(sets)
        assert (sets[:first_extra] == veg.SET_TODAY).all() and (sets[first_extra:] == veg.SET_EXTRA).all()
        extra_owners = {int(owner) for owner in owners[sets == veg.SET_EXTRA]}
        assert all(result["objects"][owner]["subclass"] == "" for owner in extra_owners)
    today = sum(int((np.asarray(blobs[f"{i['name']}.set"]) == 0).sum()) for i in result["instances"])
    extra = sum(int((np.asarray(blobs[f"{i['name']}.set"]) == 1).sum()) for i in result["instances"])
    assert today == sum(obj["trees"] for obj in result["objects"])
    assert extra > 0

"""T-150 Part B, fix round 3: a killing test for each item of the round-2 re-review (F1 to F7, M61 and the
cost items), and for the survivors X03, X04, X08, X10, X24, X25, X26, X27, X31 and X32 of its mutation
battery."""

from __future__ import annotations

import gc
import math
import random
import struct
import time
from pathlib import Path

import numpy as np
import pytest
import shapefile

from coypu_io_gis.vector import features
from coypu_io_gis.vector import osm_xml as osm_module
from coypu_io_gis.vector import shapefile as shapefile_reader_module
from coypu_io_gis.vector.features import (
    MIN_POLYGON_AREA_M2,
    ZERO_AREA_REASON,
    RawFeature,
    _candidate_pairs,
    _feature,
    shapely,
    zero_area,
)
from coypu_io_gis.vector.osm_xml import OsmXmlReader
from coypu_io_gis.vector.shapefile import ShapefileReader
from coypu_model import context
from coypu_model.context import GeometryType
from coypu_model.sources import SourceKind
from test_context_vector_b import (  # noqa: F401  (the fixtures are used by name)
    _by_key,
    _document,
    _finish,
    _import,
    _member,
    _node,
    _relation,
    _way,
    _write_osm,
    vector_readers,
)

CX, CY = 14.4, 50.1  # the corner that the sectors share


def _sector_rings(count: int, span_factor: float = 0.8) -> list[list[tuple[float, float]]]:
    """`count` rings of 100 vertices, each fanning from one corner into its own sector, so that they touch at
    the corner and never overlap. Each ring is closed on its first vertex."""
    rings = []
    for k in range(count):
        start = 2 * math.pi * k / count
        span = 2 * math.pi / count * span_factor
        arc = [
            (CX + 0.01 * math.cos(start + span * t / 98), CY + 0.01 * math.sin(start + span * t / 98))
            for t in range(99)
        ]
        ring = [(CX, CY), *arc]
        rings.append([*ring, ring[0]])
    return rings


def _sector_shapefile(folder: Path, count: int, name: str = "sectors") -> Path:
    writer = shapefile.Writer(str(folder / name), shapeType=shapefile.POLYGON)
    writer.field("n", "C", size=4)
    writer.poly(_sector_rings(count))
    writer.record("x")
    return _finish(writer, folder, name, prj=False)


def _points_shapefile(folder: Path, name: str, count: int) -> Path:
    writer = shapefile.Writer(str(folder / name), shapeType=shapefile.POINT)
    writer.field("name", "C", size=8)
    for i in range(count):
        writer.point(14.4 + i * 0.01, 50.1)
        writer.record(f"p{i}")
    return _finish(writer, folder, name, prj=False)


def _square_ring(x0: float, y0: float, side: float) -> np.ndarray:
    return np.array([(x0, y0), (x0 + side, y0), (x0 + side, y0 + side), (x0, y0 + side)], dtype=np.float64)


def _square_elements(first: int, lon: float, lat: float, side: float = 0.01) -> list[str]:
    corners = [(lon, lat), (lon + side, lat), (lon + side, lat + side), (lon, lat + side)]
    return [_node(first + i, x, y) for i, (x, y) in enumerate(corners)]


def _inspect_osm(path: Path):
    return OsmXmlReader().inspect(path)


# --- F1: the boundary contacts of rings are bounded (MAX_TOUCHING_VERTICES) -------------------------------


def test_f1_three_hundred_rings_sharing_a_corner_are_refused_naming_the_touching_limit_in_under_two_seconds(
    tmp_path,
):
    path = _sector_shapefile(tmp_path, 300)
    started = time.perf_counter()
    with pytest.raises(ValueError, match="MAX_TOUCHING_VERTICES = 1000000"):
        ShapefileReader().inspect(path)
    # one sample: a guard against counting every contact before the refusal (about 0.1 s now)
    assert time.perf_counter() - started < 2.0


def test_f1_a_relation_whose_rings_share_a_corner_is_refused_naming_the_touching_limit(tmp_path):
    corner = _node(1, CX, CY)
    elements, members, node_id, way_id = [corner], [], 1, 0
    for role, count in (("outer", 150), ("inner", 150)):
        for ring in _sector_rings(count):
            refs = [1]
            for lon, lat in ring[1:-1]:
                node_id += 1
                elements.append(_node(node_id, lon, lat))
                refs.append(node_id)
            way_id += 1
            elements.append(_way(way_id, [*refs, 1]))
            members.append(_member(role, way_id))
    elements.append(_relation(900, members, type="multipolygon", building="yes"))
    path = _write_osm(tmp_path, _document(*elements))
    with pytest.raises(ValueError, match="MAX_TOUCHING_VERTICES = 1000000"):
        _inspect_osm(path)


def test_f1_rings_that_touch_at_one_corner_under_the_budget_are_still_read(tmp_path):
    path = _sector_shapefile(tmp_path, 40)
    assert ShapefileReader().inspect(path).counts == {"polygon": 1}


# --- F2: coincident rings do not nest in each other -----------------------------------------------------


def _polygon_counts(path: Path) -> list[int]:
    """The number of polygons of each imported feature, from the feature itself and not from its count."""
    return [len(feature.polygons) for feature in _by_key(_import(path, SourceKind.BUILDINGS)).values()]


def test_f2_a_square_repeated_in_one_shapefile_record_is_one_polygon(tmp_path):
    square = [(14.40, 50.10), (14.40, 50.11), (14.41, 50.11), (14.41, 50.10), (14.40, 50.10)]
    writer = shapefile.Writer(str(tmp_path / "dup"), shapeType=shapefile.POLYGON)
    writer.field("n", "C", size=4)
    writer.poly([square, list(square)])
    writer.record("x")
    path = _finish(writer, tmp_path, "dup", prj=False)
    report = ShapefileReader().inspect(path)
    assert report.counts == {"polygon": 1}
    # the repeated ring is skipped with its reason (T-150 B, round 4): this verdict changed from round 3
    assert "1 skipped: a ring that repeats another ring of its record" in report.warnings
    assert _polygon_counts(path) == [1]


def test_f2_a_duplicate_pair_beside_a_third_ring_keeps_one_copy_of_each_polygon(tmp_path):
    square = [(14.40, 50.10), (14.40, 50.11), (14.41, 50.11), (14.41, 50.10), (14.40, 50.10)]
    other = [(14.42, 50.10), (14.42, 50.11), (14.43, 50.11), (14.43, 50.10), (14.42, 50.10)]
    writer = shapefile.Writer(str(tmp_path / "dup3"), shapeType=shapefile.POLYGON)
    writer.field("n", "C", size=4)
    writer.poly([square, list(square), other])
    writer.record("x")
    path = _finish(writer, tmp_path, "dup3", prj=False)
    report = ShapefileReader().inspect(path)
    assert report.counts == {"polygon": 1}
    assert not any("hole" in warning for warning in report.warnings)
    assert _polygon_counts(path) == [2]


def test_f2_an_osm_inner_way_identical_to_its_outer_way_is_skipped_with_its_warning(tmp_path):
    elements = [*_square_elements(1, 14.40, 50.10, 0.01)]
    elements += [_way(21, [1, 2, 3, 4, 1]), _way(22, [1, 2, 3, 4, 1])]
    elements.append(
        _relation(23, [_member("outer", 21), _member("inner", 22)], type="multipolygon", building="yes")
    )
    report = _inspect_osm(_write_osm(tmp_path, _document(*elements)))
    assert report.counts == {"polygon": 1}
    assert "1 inner ring skipped: it lies outside every outer ring" in report.warnings


# --- F3: a .shp without a .shx that holds more shapes than the .dbf has records says so ----------------


def test_f3_a_shp_with_more_shapes_than_dbf_records_and_no_shx_says_so(tmp_path):
    shp = _points_shapefile(tmp_path, "noshx", 3)
    (tmp_path / "noshx.shx").unlink()
    data = bytearray((tmp_path / "noshx.dbf").read_bytes())
    data[4:8] = struct.pack("<I", 2)  # the dbf declares two records; the shp holds three
    (tmp_path / "noshx.dbf").write_bytes(bytes(data))
    report = ShapefileReader().inspect(shp)
    assert report.counts == {"point": 2}
    assert any("more than 2 shape(s)" in warning for warning in report.warnings)


# --- F4: a relation is charged for the member vertices it expands -------------------------------------


def test_f4_a_long_way_named_by_many_relations_reaches_max_vertices(tmp_path, monkeypatch):
    monkeypatch.setattr(context, "MAX_VERTICES", 3000)
    nodes = [_node(i, 14.4 + i * 1e-5, 50.1 + (i % 7) * 1e-5) for i in range(1, 1001)]
    elements = [*nodes, _way(5000, [*range(1, 1001), 1])]
    for relation in range(1, 4):
        elements.append(_relation(relation, [_member("outer", 5000)], type="multipolygon", building="yes"))
    with pytest.raises(ValueError, match="MAX_VERTICES = 3000"):
        _inspect_osm(_write_osm(tmp_path, _document(*elements)))


# --- F5: zero area by rule ------------------------------------------------------------------------------


def _grid_ring(count: int = 20000) -> np.ndarray:
    return np.array(
        [(14 + 0.1 * (i % 500) / 500, 50 + 0.1 * (i // 500) / 60) for i in range(count)], dtype=np.float64
    )


def test_f5_the_self_crossing_grid_ring_has_zero_area_by_the_same_rule_for_every_start_and_direction():
    ring = _grid_ring()
    rng = random.Random(1)
    verdicts = set()
    for _ in range(60):
        rolled = np.roll(ring, -rng.randrange(len(ring)), axis=0)
        if rng.random() < 0.5:
            rolled = rolled[::-1]
        verdicts.add(zero_area(rolled))
    assert verdicts == {True}


def test_f5_a_diagonal_and_an_axis_aligned_collinear_ring_have_zero_area_at_every_magnitude():
    for base_x, base_y, scale in ((14.4, 50.1, 1e-2), (-740000.0, -1050000.0, 1e3)):
        axis = np.array([(base_x, base_y + k * scale) for k in range(3)])
        diagonal = np.array([(base_x + k * scale, base_y + k * scale) for k in range(3)])
        assert zero_area(axis)
        assert zero_area(diagonal)


def test_f5_a_100_metre_by_1_millimetre_sliver_is_kept():
    for base_x, base_y in ((0.0, 0.0), (-740000.0, -1050000.0)):
        sliver = np.array(
            [
                (base_x, base_y),
                (base_x + 100.0, base_y),
                (base_x + 100.0, base_y + 0.001),
                (base_x, base_y + 0.001),
            ]
        )
        assert not zero_area(sliver)


# --- F6 and the survivors -------------------------------------------------------------------------------


def test_x25_the_warning_capture_holds_the_module_lock(tmp_path):
    with shapefile_reader_module._captured([], tmp_path / "a.shp"):
        assert shapefile_reader_module._WARNINGS_LOCK.locked()
    assert not shapefile_reader_module._WARNINGS_LOCK.locked()


def test_x26_a_shx_entry_past_the_dbf_record_count_is_not_walked(tmp_path):
    shp = _points_shapefile(tmp_path, "walk", 3)
    (tmp_path / "walk.dbf").write_bytes(_with_records(tmp_path / "walk.dbf", 2))
    shx = tmp_path / "walk.shx"
    data = bytearray(shx.read_bytes())
    data[100 + 2 * 8 + 4 : 100 + 2 * 8 + 8] = struct.pack(">i", 1 << 28)  # the third entry's length overruns
    shx.write_bytes(bytes(data))
    assert ShapefileReader().inspect(shp).counts == {"point": 2}


def test_x27_a_shp_walk_without_a_shx_is_not_run_past_one_shape_beyond_the_records(tmp_path):
    shp = _points_shapefile(tmp_path, "run", 4)
    (tmp_path / "run.shx").unlink()
    (tmp_path / "run.dbf").write_bytes(_with_records(tmp_path / "run.dbf", 2))
    raw = bytearray(shp.read_bytes())
    fourth = 100 + 3 * 28
    raw[fourth + 4 : fourth + 8] = struct.pack(">i", 1 << 28)
    shp.write_bytes(bytes(raw))
    report = ShapefileReader().inspect(shp)
    assert report.counts == {"point": 2}


def _with_records(dbf: Path, records: int) -> bytes:
    data = bytearray(dbf.read_bytes())
    data[4:8] = struct.pack("<I", records)
    return bytes(data)


def test_x03_the_read_threshold_keeps_a_two_millimetre_square_at_s_jtsk_magnitude():
    shp = shapely()
    base = (-740000.123456, -1050000.654321)
    coords = _square_ring(base[0], base[1], 0.002)
    raw = RawFeature("record:0", GeometryType.POLYGON, polygons=[[coords]])
    feature = _feature(raw, coords, [4], shp)
    assert not isinstance(feature, str)


def test_x03_the_read_threshold_skips_a_half_millimetre_square_at_s_jtsk_magnitude():
    shp = shapely()
    base = (-740000.123456, -1050000.654321)
    coords = _square_ring(base[0], base[1], 0.0005)
    raw = RawFeature("record:0", GeometryType.POLYGON, polygons=[[coords]])
    assert _feature(raw, coords, [4], shp) == ZERO_AREA_REASON


def test_x04_the_read_area_subtracts_the_hole_from_the_exterior():
    shp = shapely()
    exterior = _square_ring(0.0, 0.0, 1.0)
    hole = _square_ring(2.5e-7, 2.5e-7, 0.9999995)  # the exterior less the hole is under a square millimetre
    coords = np.vstack([exterior, hole])
    raw = RawFeature("record:0", GeometryType.POLYGON, polygons=[[exterior, hole]])
    assert MIN_POLYGON_AREA_M2 > 1 - 0.9999995**2
    assert _feature(raw, coords, [4, 4], shp) == ZERO_AREA_REASON


def test_x08_the_summed_member_vertices_at_the_limit_are_kept_and_one_more_is_refused(tmp_path, monkeypatch):
    elements = [
        _node(i, lon, lat)
        for i, (lon, lat) in enumerate(((14.40, 50.10), (14.41, 50.10), (14.41, 50.11), (14.40, 50.11)), 1)
    ]
    elements += [_way(21, [1, 2, 3]), _way(22, [3, 4, 1])]
    elements.append(
        _relation(23, [_member("outer", 21), _member("outer", 22)], type="multipolygon", building="yes")
    )
    path = _write_osm(tmp_path, _document(*elements))
    monkeypatch.setattr(context, "MAX_FEATURE_VERTICES", 6)
    assert _inspect_osm(path).counts == {"polygon": 1}
    monkeypatch.setattr(context, "MAX_FEATURE_VERTICES", 5)
    with pytest.raises(ValueError, match="MAX_FEATURE_VERTICES = 5"):
        _inspect_osm(path)


def test_x10_the_candidate_pairs_at_the_nesting_limit_are_kept_and_one_more_is_refused(monkeypatch):
    shp = shapely()
    shells = np.array(
        [shp.Polygon([(0, 0), (1, 0), (1, 1), (0, 1)]), shp.Polygon([(0, 0), (2, 0), (2, 2), (0, 2)])],
        dtype=object,
    )
    points = np.array([shp.Point(0.5, 0.5), shp.Point(1.5, 1.5)], dtype=object)
    tree = shp.STRtree(shells)
    monkeypatch.setattr(features, "MAX_NESTING_PAIRS", 3)
    assert _candidate_pairs(tree, points) is not None
    monkeypatch.setattr(features, "MAX_NESTING_PAIRS", 2)
    assert _candidate_pairs(tree, points) is None


def test_x24_an_inner_way_of_the_same_kind_and_another_subclass_stays_a_feature(tmp_path):
    elements = [*_square_elements(1, 14.40, 50.10, 0.04), *_square_elements(11, 14.41, 50.11, 0.01)]
    elements += [_way(21, [1, 2, 3, 4, 1]), _way(22, [11, 12, 13, 14, 11], natural="wood")]
    elements.append(
        _relation(23, [_member("outer", 21), _member("inner", 22)], type="multipolygon", natural="scrub")
    )
    path = _write_osm(tmp_path, _document(*elements))
    vegetation = _by_key(_import(path, SourceKind.VEGETATION, "EPSG:4326"))
    assert set(vegetation) == {"relation/23", "way/22"}


def test_x31_each_way_of_the_ring_join_is_read_a_bounded_number_of_times():
    reads = {}
    for count in (2000, 8000):
        ways = _CountingWays(_shuffled_chain(count))
        rings = osm_module._rings(ways)
        assert rings is not None and len(rings) == 1 and len(rings[0]) == count + 1
        reads[count] = ways.reads
        assert ways.reads <= 6 * count
    assert reads[8000] <= 4.5 * reads[2000]


def test_x32_the_ring_join_time_grows_linearly_in_the_member_ways():
    small, large = _shuffled_chain(2_000), _shuffled_chain(32_000)
    assert _reference_join(small) == osm_module._rings(small), (
        "the reference walk must give the join's rings, or it times another algorithm"
    )
    # A linear join gives a normalised value of about 1 and a quadratic one about 16, the 32 000 over 2 000
    # size ratio, so the bound is 3. Three attempts are allowed because wall-clock time is noisy, and the
    # reference walk (the linear join written as test code) is timed beside the join so that memory effects
    # cancel in the quotient.
    attempts = []
    for _ in range(3):
        join_small = _best_seconds(lambda: osm_module._rings(small))
        join_large = _best_seconds(lambda: osm_module._rings(large))
        reference_small = _best_seconds(lambda: _reference_join(small))
        reference_large = _best_seconds(lambda: _reference_join(large))
        join_ratio = join_large / join_small
        reference_ratio = reference_large / reference_small
        normalised = join_ratio / reference_ratio
        attempts.append((join_ratio, reference_ratio, normalised))
        if normalised < 3:
            return
        if normalised >= 30:
            break
    pytest.fail(
        "the ring join does not grow linearly against the reference walk (ratios are 32 000 ways over 2 000; "
        "bound 3): "
        + "; ".join(
            f"join ratio {join:.2f}, reference ratio {reference:.2f}, normalised {norm:.2f}"
            for join, reference, norm in attempts
        )
    )


def _best_seconds(work) -> float:
    """The fastest of five timed runs, each after a collection and with the collector off during the run. The
    repeats stop once the runs add up to more than 3 seconds, so a slow join fails in minutes."""
    timings = []
    for _ in range(5):
        gc.collect()
        collector_on = gc.isenabled()
        gc.disable()
        try:
            started = time.perf_counter()
            work()
            timings.append(time.perf_counter() - started)
        finally:
            if collector_on:
                gc.enable()
        if sum(timings) > 3:
            break
    return min(timings)


def _reference_join(ways: list[list[int]]) -> list[list[int]]:
    """The linear ring join of `osm_xml._rings`, written as test code for the chains timed here: the same
    end-node index, the same take, and each ring grown in place with extend."""
    ends: dict[int, list[int]] = {}
    for index, way in enumerate(ways):
        if way[0] != way[-1]:
            ends.setdefault(way[0], []).append(index)
            ends.setdefault(way[-1], []).append(index)
    used = [False] * len(ways)

    def take(node: int) -> int | None:
        candidates = ends.get(node, [])
        while candidates:
            index = candidates.pop()
            if not used[index]:
                used[index] = True
                return index
        return None

    rings = []
    for index, way in enumerate(ways):
        if used[index]:
            continue
        used[index] = True
        ring = list(way)
        while ring[0] != ring[-1]:
            after = take(ring[-1])
            assert after is not None, "a chain of ways always closes"
            other = ways[after]
            ring.extend(other[1:] if other[0] == ring[-1] else reversed(other[:-1]))
        rings.append(ring)
    return rings


class _CountingWays(list):
    """The ways of a join: every read of a way through the list is counted, so the test measures the work the
    join does and not wall-clock time."""

    def __init__(self, items):
        super().__init__(items)
        self.reads = 0

    def __iter__(self):
        for way in super().__iter__():
            self.reads += 1
            yield way

    def __getitem__(self, index):
        self.reads += 1
        return super().__getitem__(index)


def _shuffled_chain(count: int, seed: int = 3) -> list[list[int]]:
    rng = random.Random(seed)
    ways = []
    for i in range(count):
        a, b = i + 1, (i + 1) % count + 1
        if rng.random() < 0.5:
            a, b = b, a
        ways.append([a, b])
    rng.shuffle(ways)
    return ways

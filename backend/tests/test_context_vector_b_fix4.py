"""T-150 Part B, fix round 4: the prepared shells (G2), the survivors and gaps of the round-3 re-review (G3),
the reports of repeated rings (G4) and the refusals that name the limit they were raised for (G6). The X32
retry (G1) is in the round-3 file; G5 and X03 need no test."""

from __future__ import annotations

import math

import numpy as np
import pytest
import shapefile

from coypu_builder.domain.sources import SourceKind
from coypu_builder.io.vector import features
from coypu_builder.io.vector import shapefile as shapefile_reader_module
from coypu_builder.io.vector.features import shapely, signed_area, zero_area
from coypu_builder.io.vector.osm_xml import OsmXmlReader
from coypu_builder.io.vector.shapefile import ShapefileReader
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

SQUARE = [(14.40, 50.10), (14.41, 50.10), (14.41, 50.11), (14.40, 50.11)]
HOLE = [(14.405, 50.105), (14.406, 50.105), (14.406, 50.106), (14.405, 50.106)]
REPEATED = "a ring that repeats another ring of its record"
ZERO_AREA_DEGENERATE = "a ring with fewer than three vertices, or with zero area"
# three collinear vertices whose float area is not exactly 0.0: only the zero-area rule skips the ring
DIAGONAL = [(14.4001, 50.10013), (14.4018, 50.10123), (14.4052, 50.10343)]


def _closed(points):
    return [*points, points[0]]


def _record(folder, name, rings):
    writer = shapefile.Writer(str(folder / name), shapeType=shapefile.POLYGON)
    writer.field("n", "C", size=4)
    writer.poly([_closed(ring) for ring in rings])
    writer.record("x")
    return _finish(writer, folder, name, prj=False)


def _polygon_counts(path):
    return [len(feature.polygons) for feature in _by_key(_import(path, SourceKind.BUILDINGS)).values()]


def _ring_counts(path):
    """The rings of each imported feature, exterior and holes together."""
    return [len(feature.parts) for feature in _by_key(_import(path, SourceKind.BUILDINGS)).values()]


def _inspect_osm(path):
    return OsmXmlReader().inspect(path)


# --- G2: a shell is prepared once, and is the first argument of each contains and intersects ----------------


def _islands_rings():
    shell = [
        (14.4 + 0.05 * math.cos(-2 * math.pi * i / 200), 50.1 + 0.05 * math.sin(-2 * math.pi * i / 200))
        for i in range(200)
    ]
    xs = (14.39 + 0.002 * k for k in range(30))
    islands = [[(x, 50.095), (x + 0.001, 50.095), (x, 50.096)] for x in xs]
    return [shell, *islands]


def test_g2_every_contains_and_intersects_takes_a_prepared_shell_first(tmp_path, monkeypatch):
    lib = shapely()
    path = _record(tmp_path, "islands", _islands_rings())
    assert ShapefileReader().inspect(path).counts == {"polygon": 1}
    assert _ring_counts(path) == [31]  # one shell and its 30 islands, read as one polygon
    calls: list[bool] = []

    def spy(name):
        real = getattr(lib, name)

        def checked(first, second, *args, **kwargs):
            calls.append(bool(np.all(lib.is_prepared(first))))
            return real(first, second, *args, **kwargs)

        return checked

    for name in ("contains", "intersects", "within"):  # within is spied too: the shell must never be second
        monkeypatch.setattr(lib, name, spy(name))
    assert ShapefileReader().inspect(path).counts == {"polygon": 1}
    assert calls and all(calls), "every contains, intersects and within must take a prepared shell first"


# --- G3: the zero-area rule is wired into both readers, not only tested as a function -----------------------


def test_g3_a_collinear_diagonal_hole_is_skipped_as_zero_area_by_the_shapefile_reader(tmp_path):
    assert signed_area(np.array(DIAGONAL)) != 0.0  # so an exact comparison with 0.0 would keep the hole
    path = _record(tmp_path, "diagonal", [SQUARE, DIAGONAL])
    report = ShapefileReader().inspect(path)
    assert report.counts == {"polygon": 1}
    assert f"1 skipped: {ZERO_AREA_DEGENERATE}" in report.warnings
    assert _ring_counts(path) == [1]


def test_g3_a_collinear_diagonal_inner_way_is_skipped_as_zero_area_by_the_osm_reader(tmp_path):
    assert signed_area(np.array(DIAGONAL)) != 0.0
    elements = _square_elements(1, 14.40, 50.10, 0.02)
    elements += [_node(5, 14.4001, 50.10013), _node(6, 14.4018, 50.10123), _node(7, 14.4052, 50.10343)]
    elements += [_way(21, [1, 2, 3, 4, 1]), _way(22, [5, 6, 7, 5])]
    elements.append(
        _relation(23, [_member("outer", 21), _member("inner", 22)], type="multipolygon", building="yes")
    )
    path = _write_osm(tmp_path, _document(*elements))
    report = _inspect_osm(path)
    assert report.counts == {"polygon": 1}
    assert "1 inner ring skipped: it has zero area" in report.warnings
    assert _ring_counts(path) == [1]


def _square_elements(first, lon, lat, side):
    corners = [(lon, lat), (lon + side, lat), (lon + side, lat + side), (lon, lat + side)]
    return [_node(first + i, x, y) for i, (x, y) in enumerate(corners)]


def test_g3_a_square_with_its_rotation_reverse_and_reversed_rotation_is_one_polygon(tmp_path):
    rotated = SQUARE[2:] + SQUARE[:2]
    path = _record(tmp_path, "variants", [SQUARE, rotated, SQUARE[::-1], rotated[::-1]])
    report = ShapefileReader().inspect(path)
    assert report.counts == {"polygon": 1}
    assert f"3 skipped: {REPEATED}" in report.warnings
    assert _polygon_counts(path) == [1]


def test_g3_a_repeated_hole_is_kept_once(tmp_path):
    exterior = [(14.40, 50.10), (14.42, 50.10), (14.42, 50.12), (14.40, 50.12)]
    path = _record(tmp_path, "holes", [exterior, HOLE, HOLE[::-1]])
    report = ShapefileReader().inspect(path)
    assert report.counts == {"polygon": 1}
    assert f"1 skipped: {REPEATED}" in report.warnings
    assert _ring_counts(path) == [2]  # the exterior and one hole


# The hole's first vertex lies on the exterior's edge, so the record has one contact of 4 + 4 vertices, which
# costs 2 * (4 + 4) = 16 of MAX_TOUCHING_VERTICES: the factor 2 and both rings of the pair decide the count.
TOUCH_EXTERIOR = [(14.40, 50.10), (14.41, 50.10), (14.41, 50.11), (14.40, 50.11)]
TOUCH_HOLE = [(14.40, 50.105), (14.402, 50.105), (14.402, 50.107), (14.40, 50.107)]


def test_g3_the_touching_budget_reads_a_record_at_its_limit_and_refuses_one_below(tmp_path, monkeypatch):
    path = _record(tmp_path, "touching", [TOUCH_EXTERIOR, TOUCH_HOLE])
    monkeypatch.setattr(features, "MAX_TOUCHING_VERTICES", 16)
    assert ShapefileReader().inspect(path).counts == {"polygon": 1}
    monkeypatch.setattr(features, "MAX_TOUCHING_VERTICES", 15)
    # the refusal formats the limit it was raised for, so a limit changed at run time is the one named (G6)
    with pytest.raises(ValueError, match="MAX_TOUCHING_VERTICES = 15"):
        ShapefileReader().inspect(path)


@pytest.mark.parametrize("origin", [(0.0, 0.0), (-740000.0, -1050000.0)])
def test_g3_a_rotated_sliver_is_kept_at_one_millimetre_and_zero_at_ten_nanometres(origin):
    theta = math.radians(30)
    along = (math.cos(theta), math.sin(theta))
    across = (-math.sin(theta), math.cos(theta))

    def at(a, b):
        return (origin[0] + a * along[0] + b * across[0], origin[1] + a * along[1] + b * across[1])

    def sliver(width):
        return np.array([at(0, 0), at(100, 0), at(100, width), at(0, width)])

    assert not zero_area(sliver(1e-3))  # 100 m by 1 mm: width over length is 1e-5, far above 1e-9
    assert zero_area(sliver(1e-8))  # 100 m by 10 nm: width over length is 1e-10, below the rule's 1e-9


# --- G4: a repeated outer way of a relation is skipped with the same reason ---------------------------------


def test_g4_a_repeated_outer_way_is_skipped_with_its_reason_in_any_rotation_or_direction(tmp_path):
    elements = _square_elements(1, 14.40, 50.10, 0.01)
    elements += [_way(21, [1, 2, 3, 4, 1]), _way(22, [3, 4, 1, 2, 3]), _way(23, [1, 4, 3, 2, 1])]
    elements.append(
        _relation(
            24,
            [_member("outer", 21), _member("outer", 22), _member("outer", 23)],
            type="multipolygon",
            building="yes",
        )
    )
    path = _write_osm(tmp_path, _document(*elements))
    report = _inspect_osm(path)
    assert report.counts == {"polygon": 1}
    assert f"2 outer rings skipped: {REPEATED}" in report.warnings
    assert _polygon_counts(path) == [1]


# --- G6: a host stage that gives no answer is the named refusal, not an unpacking error ---------------------


def test_g6_a_host_stage_that_returns_none_is_the_named_refusal_not_an_unpacking_error(tmp_path, monkeypatch):
    path = _record(tmp_path, "hosted", [SQUARE, HOLE])
    monkeypatch.setattr(shapefile_reader_module, "host_of_holes", lambda *args: None)
    with pytest.raises(ValueError, match="MAX_NESTING_PAIRS = 1000000"):
        ShapefileReader().inspect(path)

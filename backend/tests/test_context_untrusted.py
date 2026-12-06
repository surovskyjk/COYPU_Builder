"""T-150, Part A, fix round 1: the untrusted input of the vector readers. A nested or overrunning WKB blob is
refused before shapely reads it; a crafted GeoPackage cannot stall or read through a view; the counts and the
totals are checked before a file is read; a GeoJSON file is parsed once per import; and a feature the readers
cannot use is skipped with its reason. Every file is written by the test: the coordinates are invented.
"""

from __future__ import annotations

import sqlite3
import struct
import time
from pathlib import Path
from typing import Any

import pytest
import shapely

from coypu_builder.domain import context
from coypu_builder.domain.context import ContextFeature, GeometryType, clean_attributes, feature_hash
from coypu_builder.domain.crs import ProjectCRS
from coypu_builder.domain.sources import ImportSettings, SourceKind
from coypu_builder.io.sources import registry
from coypu_builder.io.sources.runner import run_import
from coypu_builder.io.vector import geojson as geojson_module
from coypu_builder.io.vector import geopackage as geopackage_module
from coypu_builder.io.vector import register_vector_readers
from coypu_builder.io.vector.features import anchor_of
from coypu_builder.io.vector.geopackage import gp_geometry
from coypu_builder.io.vector.wkb import MAX_WKB_DEPTH, check_wkb
from fixtures.synthetic.vector import gp_blob, write_geojson, write_gpkg

POINT_LONLAT = (14.42, 50.07)
SQUARE = [[14.40, 50.05], [14.44, 50.05], [14.44, 50.09], [14.40, 50.09], [14.40, 50.05]]
HOLE = [[14.41, 50.06], [14.42, 50.06], [14.42, 50.07], [14.41, 50.07], [14.41, 50.06]]


@pytest.fixture(autouse=True)
def vector_readers(monkeypatch):
    monkeypatch.setattr(registry, "_READERS", {})
    register_vector_readers()


def _wkb_point(e: float, n: float) -> bytes:
    return struct.pack("<BIdd", 1, 1, e, n)


def _ring(points: list[tuple[float, float]]) -> bytes:
    return struct.pack("<I", len(points)) + b"".join(struct.pack("<dd", e, n) for e, n in points)


def _header(code: int, order: str = "<") -> bytes:
    return struct.pack(order + "BI", 1 if order == "<" else 0, code)


def _nested(code: int, depth: int, leaf: bytes) -> bytes:
    """`depth` collections of type `code`, each holding one child, around `leaf`: built in one join."""
    frame = _header(code) + struct.pack("<I", 1)
    return frame * depth + leaf


def _square_with_hole() -> bytes:
    return (
        _header(6)
        + struct.pack("<I", 1)
        + _header(3)
        + struct.pack("<I", 2)
        + _ring([(0, 0), (4, 0), (4, 4), (0, 4), (0, 0)])
        + _ring([(1, 1), (2, 1), (2, 2), (1, 2), (1, 1)])
    )


# --- WKB header walk (F1)


def test_a_deep_geometry_collection_is_refused_quickly_before_shapely(tmp_path):
    blob = _nested(7, 10_000, _wkb_point(1.0, 2.0))
    started = time.monotonic()
    with pytest.raises(ValueError, match=f"nested deeper than {MAX_WKB_DEPTH} levels"):
        check_wkb(blob)
    assert time.monotonic() - started < 2.0


def test_a_deep_multipolygon_is_refused_quickly(tmp_path):
    leaf = _header(3) + struct.pack("<I", 1) + _ring([(0, 0), (1, 0), (1, 1), (0, 0)])
    started = time.monotonic()
    with pytest.raises(ValueError, match="nested deeper than 8 levels"):
        check_wkb(_nested(6, 10_000, leaf))
    assert time.monotonic() - started < 2.0


def test_nesting_at_the_depth_limit_is_read_and_one_deeper_is_refused():
    leaf = _wkb_point(1.0, 2.0)
    check_wkb(_nested(7, MAX_WKB_DEPTH - 1, leaf))
    with pytest.raises(ValueError, match="nested deeper"):
        check_wkb(_nested(7, MAX_WKB_DEPTH, leaf))


def test_a_normal_multipolygon_with_a_hole_passes_the_walk_and_shapely_reads_it():
    blob = _square_with_hole()
    check_wkb(blob)
    assert shapely.from_wkb(blob).area == pytest.approx(16.0 - 1.0)


def test_a_truncated_blob_is_refused():
    blob = _square_with_hole()
    with pytest.raises(ValueError, match="truncated"):
        check_wkb(blob[:-8])
    with pytest.raises(ValueError, match="truncated"):
        check_wkb(_header(2) + struct.pack("<I", 10**9))


def test_a_count_that_overruns_the_blob_is_refused_before_any_read():
    with pytest.raises(ValueError, match="truncated"):
        check_wkb(_header(6) + struct.pack("<I", 4_000_000_000))


def test_big_endian_and_z_type_codes_are_walked_and_read():
    big_endian = struct.pack(">BIdd", 0, 1, 3.0, 4.0)
    check_wkb(big_endian)
    assert shapely.from_wkb(big_endian).equals(shapely.Point(3.0, 4.0))
    iso_z = struct.pack("<BIddd", 1, 1001, 1.0, 2.0, 3.0)
    check_wkb(iso_z)
    assert shapely.from_wkb(iso_z).has_z
    ewkb_z = struct.pack("<BIddd", 1, 0x80000001, 1.0, 2.0, 3.0)
    check_wkb(ewkb_z)
    ewkb_srid = struct.pack("<BIIdd", 1, 0x20000001, 4326, 1.0, 2.0)
    check_wkb(ewkb_srid)


def test_a_type_the_readers_do_not_read_is_refused():
    with pytest.raises(ValueError, match="WKB type 14"):
        check_wkb(_header(14) + struct.pack("<I", 0))
    with pytest.raises(ValueError, match="byte order"):
        check_wkb(bytes([7]) + struct.pack("<I", 1) + b"\x00" * 16)


def test_a_feature_over_the_vertex_limit_is_refused_from_the_headers(monkeypatch):
    monkeypatch.setattr(context, "MAX_FEATURE_VERTICES", 3)
    line = _header(2) + struct.pack("<I", 4) + b"".join(struct.pack("<dd", i, i) for i in range(4))
    with pytest.raises(ValueError, match="MAX_FEATURE_VERTICES"):
        check_wkb(line)
    check_wkb(_nested(7, 2, _header(2) + struct.pack("<I", 2) + struct.pack("<dddd", 0, 0, 1, 1)))


# --- GeoPackage geometry header and the deadline (F5, F7, F13)


_ENVELOPE_SIZE = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}  # the GeoPackage spec: none, XY, XYZ, XYM, XYZM envelopes


def _gp_with_envelope(kind: int, wkb: bytes) -> bytes:
    flags = (kind << 1) | 0x01
    header = b"GP" + bytes([0, flags]) + (4326).to_bytes(4, "little", signed=True)
    return header + bytes(_ENVELOPE_SIZE[kind]) + wkb


@pytest.mark.parametrize("kind", [0, 1, 2, 3, 4])
def test_each_gp_envelope_type_is_stripped_by_its_own_size(kind):
    wkb = shapely.to_wkb(shapely.Point(14.4, 50.0), byte_order=1)
    empty, stripped = gp_geometry(_gp_with_envelope(kind, wkb))
    assert not empty and bytes(stripped) == wkb


def test_an_extended_gp_geometry_is_refused():
    wkb = shapely.to_wkb(shapely.Point(14.4, 50.0), byte_order=1)
    blob = b"GP" + bytes([0, 0x21]) + (4326).to_bytes(4, "little", signed=True) + wkb
    with pytest.raises(ValueError, match="extended GeoPackage geometry"):
        gp_geometry(blob)


def _gpkg_with_srs_view(path: Path) -> Path:
    write_gpkg(path, {"survey": [(shapely.Point(14.4, 50.0), {"name": "p"})]}, srs_id=4326)
    connection = sqlite3.connect(str(path))
    connection.execute("DROP TABLE gpkg_spatial_ref_sys")
    connection.execute(
        "CREATE VIEW gpkg_spatial_ref_sys AS WITH RECURSIVE counter(n) AS (SELECT 1 UNION ALL "
        "SELECT n + 1 FROM counter) SELECT 4326 AS srs_id, 'EPSG' AS organization, "
        "4326 AS organization_coordsys_id, 'x' AS definition, 'x' AS srs_name, '' AS description FROM counter"
    )
    connection.commit()
    connection.close()
    return path


def test_a_view_in_place_of_a_gpkg_table_is_refused_at_once(tmp_path):
    path = _gpkg_with_srs_view(tmp_path / "view.gpkg")
    started = time.monotonic()
    with pytest.raises(ValueError, match="'gpkg_spatial_ref_sys' is a view of the file, not a table"):
        geopackage_module.GeoPackageReader().inspect(path)
    assert time.monotonic() - started < 5.0


def test_a_slow_crafted_query_is_stopped_by_the_deadline(tmp_path, monkeypatch):
    monkeypatch.setattr(geopackage_module, "GPKG_DEADLINE_S", 1)
    path = write_gpkg(tmp_path / "slow.gpkg", {"survey": []})
    started = time.monotonic()
    with pytest.raises(ValueError, match="took longer than 1 s to read; the file may be crafted"):
        with geopackage_module._open(path) as db:
            # bounded at 300 million rows, and aggregated, so without the progress handler the query returns
            # and the test fails by assertion with flat memory, instead of hanging (T-150 A1)
            db.all(
                "WITH RECURSIVE counter(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM counter "
                "WHERE n < 300000000) "
                "SELECT count(*) FROM counter"
            )
    assert time.monotonic() - started < 10.0


def test_a_cell_over_the_length_limit_is_refused_and_names_it(tmp_path, monkeypatch):
    monkeypatch.setattr(geopackage_module, "GPKG_CELL_LIMIT", 64)
    line = shapely.LineString([(14.4 + i / 1000, 50.0) for i in range(20)])
    path = write_gpkg(tmp_path / "cell.gpkg", {"roads": [(line, {"name": "long"})]})
    with pytest.raises(ValueError, match="holds a cell larger than the limit of 64 bytes"):
        geopackage_module.GeoPackageReader().inspect(path)


def test_the_layer_row_count_is_refused_before_any_row_is_read(tmp_path, monkeypatch):
    monkeypatch.setattr(context, "MAX_FEATURES", 2)
    rows = [(shapely.Point(14.4 + i / 100, 50.0), {"name": f"p{i}"}) for i in range(3)]
    path = write_gpkg(tmp_path / "many.gpkg", {"survey": rows})
    reads = []
    original = geopackage_module._read_layer
    monkeypatch.setattr(geopackage_module, "_read_layer", lambda *a: reads.append(1) or original(*a))
    with pytest.raises(ValueError, match="MAX_FEATURES"):
        geopackage_module.GeoPackageReader().inspect(path)
    assert reads == []


def test_the_vertex_total_is_checked_while_the_layers_are_read(tmp_path, monkeypatch):
    monkeypatch.setattr(context, "MAX_VERTICES", 3)
    lines = [
        (shapely.LineString([(14.4, 50.0 + i / 100), (14.41, 50.0)]), {"name": f"l{i}"}) for i in range(2)
    ]
    path = write_gpkg(tmp_path / "lines.gpkg", {"roads": lines})
    with pytest.raises(ValueError, match="MAX_VERTICES"):
        geopackage_module.GeoPackageReader().inspect(path)


def test_a_composite_primary_key_joins_every_key_column(tmp_path):
    path = write_gpkg(tmp_path / "pairs.gpkg", {})
    connection = sqlite3.connect(str(path))
    connection.execute(
        'CREATE TABLE "pairs" (k1 TEXT NOT NULL, k2 INTEGER NOT NULL, geom BLOB, name TEXT, height REAL, '
        "PRIMARY KEY (k1, k2))"
    )
    connection.execute(
        "INSERT INTO gpkg_contents (table_name, data_type, identifier, srs_id) "
        "VALUES ('pairs', 'features', 'pairs', 4326)"
    )
    connection.execute("INSERT INTO gpkg_geometry_columns VALUES ('pairs', 'geom', 'GEOMETRY', 4326, 0, 0)")
    for k1, k2 in (("b", 2), ("a", 1)):
        connection.execute(
            'INSERT INTO "pairs" VALUES (?, ?, ?, ?, ?)',
            (k1, k2, gp_blob(shapely.Point(14.4, 50.0), 4326), "x", None),
        )
    connection.commit()
    connection.close()
    outcome = run_import(path, SourceKind.BUILDINGS, ImportSettings(), ProjectCRS("EPSG:4326"), {})
    assert sorted(record.key for record in outcome.dataset.objects) == ["pairs:a:1", "pairs:b:2"]


def test_a_layer_name_with_a_double_quote_is_read_and_keyed(tmp_path):
    path = write_gpkg(tmp_path / "quoted.gpkg", {'we"ird': [(shapely.Point(14.4, 50.0), {"name": "q"})]})
    outcome = run_import(path, SourceKind.BUILDINGS, ImportSettings(), ProjectCRS("EPSG:4326"), {})
    assert [record.key for record in outcome.dataset.objects] == ['we"ird:1']


# --- GeoJSON: one parse, the size cap, the totals and the skipped features (F8, F11, F12)


def _collection(*features: dict[str, Any]) -> dict[str, Any]:
    return {"type": "FeatureCollection", "features": list(features)}


def _feature(identifier, geometry, properties=None) -> dict[str, Any]:
    feature: dict[str, Any] = {"type": "Feature", "geometry": geometry, "properties": properties or {}}
    if identifier is not None:
        feature["id"] = identifier
    return feature


def _import(path: Path, kind=SourceKind.BUILDINGS, crs="EPSG:4326"):
    return run_import(path, kind, ImportSettings(horizontal_crs=crs), ProjectCRS("EPSG:5514"), {})


def test_the_size_cap_is_128_mib():
    assert geojson_module.MAX_GEOJSON_BYTES == 128 * 1024 * 1024


def test_a_geojson_file_is_parsed_once_for_its_inspect_and_its_read(tmp_path, monkeypatch):
    path = write_geojson(
        tmp_path / "once.geojson",
        _collection(_feature("a", {"type": "Point", "coordinates": list(POINT_LONLAT)})),
    )
    loads = []
    original = geojson_module._load
    monkeypatch.setattr(geojson_module, "_load", lambda p: loads.append(1) or original(p))
    outcome = _import(path)
    assert len(loads) == 1 and sorted(record.key for record in outcome.dataset.objects) == ["a"]


def test_a_geopackage_is_parsed_once_for_its_inspect_and_its_read(tmp_path, monkeypatch):
    path = write_gpkg(tmp_path / "once.gpkg", {"roads": [(shapely.Point(*POINT_LONLAT), {"name": "r"})]})
    reads = []
    original = geopackage_module._read_layer
    monkeypatch.setattr(geopackage_module, "_read_layer", lambda *a: reads.append(1) or original(*a))
    outcome = _import(path)
    assert len(reads) == 1 and [record.key for record in outcome.dataset.objects] == ["roads:1"]


def test_the_feature_total_stops_a_geojson_file_at_the_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(context, "MAX_FEATURES", 2)
    features = [_feature(f"p{i}", {"type": "Point", "coordinates": [14.4, 50.0 + i / 100]}) for i in range(3)]
    path = write_geojson(tmp_path / "three.geojson", _collection(*features))
    with pytest.raises(ValueError, match="MAX_FEATURES"):
        _import(path)


def test_a_scalar_does_not_count_as_a_level_of_nesting(tmp_path):
    values = ",".join(str(i) for i in range(2000))
    path = write_geojson(
        tmp_path / "flat.geojson",
        '{"type": "FeatureCollection", "features": [{"type": "Feature", "id": "f", '
        '"geometry": {"type": "Point", "coordinates": [14.4, 50.0]}, '
        f'"properties": {{"values": [{values}]}}}}]}}',
    )
    assert sorted(record.key for record in _import(path).dataset.objects) == ["f"]


def test_duplicate_string_ids_fall_back_to_the_position_keys(tmp_path):
    path = write_geojson(
        tmp_path / "dup.geojson",
        _collection(
            _feature("a", {"type": "Point", "coordinates": [14.4, 50.0]}),
            _feature("a", {"type": "Point", "coordinates": [14.41, 50.0]}),
        ),
    )
    assert sorted(record.key for record in _import(path).dataset.objects) == ["feature:0", "feature:1"]


def test_a_position_outside_the_projection_is_skipped_with_its_reason(tmp_path):
    path = write_geojson(
        tmp_path / "far.geojson",
        _collection(
            _feature("far", {"type": "Point", "coordinates": [14.4, 950.0]}),
            _feature("near", {"type": "Point", "coordinates": list(POINT_LONLAT)}),
        ),
    )
    outcome = _import(path)
    assert sorted(record.key for record in outcome.dataset.objects) == ["near"]
    assert any(
        "1 feature(s) skipped: a feature has coordinates that are not finite" in w for w in outcome.warnings
    )


def test_a_zero_area_polygon_is_skipped_with_its_reason(tmp_path):
    """A ring flat in the file's own CRS (S-JTSK, declared by the legacy crs member), so it has no area once
    the file is read. A ring flat in longitude and latitude is not flat after the projection, and is kept."""
    flat = [
        [-746000.0, -1025000.0],
        [-745900.0, -1025000.0],
        [-745800.0, -1025000.0],
        [-746000.0, -1025000.0],
    ]
    document = _collection(
        _feature("flat", {"type": "Polygon", "coordinates": [flat]}),
        _feature(
            "square",
            {
                "type": "Polygon",
                "coordinates": [
                    [
                        [-746000.0, -1025000.0],
                        [-745900.0, -1025000.0],
                        [-745900.0, -1024900.0],
                        [-746000.0, -1024900.0],
                        [-746000.0, -1025000.0],
                    ]
                ],
            },
        ),
    )
    document["crs"] = {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::5514"}}
    path = write_geojson(tmp_path / "flat.geojson", document)
    outcome = _import(path, crs="EPSG:5514")
    assert sorted(record.key for record in outcome.dataset.objects) == ["square"]
    assert any("skipped: a feature has a degenerate or zero-area polygon" in w for w in outcome.warnings)


def test_a_400_digit_integer_coordinate_is_skipped_as_an_overflow(tmp_path):
    huge = "1" + "0" * 399
    path = write_geojson(
        tmp_path / "huge.geojson",
        '{"type": "FeatureCollection", "features": [{"type": "Feature", "id": "big", '
        f'"geometry": {{"type": "Point", "coordinates": [{huge}, 50.0]}}, "properties": {{}}}}, '
        '{"type": "Feature", "id": "ok", "geometry": {"type": "Point", '
        '"coordinates": [14.4, 50.0]}, "properties": {}}]}',
    )
    outcome = _import(path)
    assert sorted(record.key for record in outcome.dataset.objects) == ["ok"]
    assert any("skipped: a feature has a coordinate that overflows" in w for w in outcome.warnings)


@pytest.mark.parametrize("value", ['"14.4"', "true"])
def test_a_coordinate_that_is_not_a_number_is_skipped(tmp_path, value):
    path = write_geojson(
        tmp_path / "typed.geojson",
        '{"type": "FeatureCollection", "features": [{"type": "Feature", "id": "bad", '
        f'"geometry": {{"type": "Point", "coordinates": [{value}, 50.0]}}, "properties": {{}}}}, '
        '{"type": "Feature", "id": "ok", "geometry": {"type": "Point", '
        '"coordinates": [14.4, 50.0]}, "properties": {}}]}',
    )
    outcome = _import(path)
    assert sorted(record.key for record in outcome.dataset.objects) == ["ok"]
    assert any("skipped: a feature has a coordinate that is not a number" in w for w in outcome.warnings)


def test_a_name_of_64_characters_is_kept_and_one_of_65_is_dropped():
    kept, dropped = clean_attributes({"n" * 64: 1, "m" * 65: 2})
    assert list(kept) == ["n" * 64] and dropped == 1


def test_the_feature_hash_covers_the_subclass_and_the_part_offsets():
    coords = [[14.4, 50.0], [14.41, 50.0], [14.42, 50.0]]
    import numpy as np

    base = ContextFeature(
        "k",
        GeometryType.LINE,
        np.asarray(coords),
        np.array([0], np.int32),
        np.empty(0, np.int32),
        {},
        (14.41, 50.0),
    )
    other_subclass = ContextFeature(
        "k", GeometryType.LINE, base.coords, base.parts, base.polygons, {}, base.anchor, "river"
    )
    split = ContextFeature(
        "k", GeometryType.LINE, base.coords, np.array([0, 1], np.int32), base.polygons, {}, base.anchor
    )
    assert feature_hash(base) != feature_hash(other_subclass)
    assert feature_hash(base) != feature_hash(split)


def test_the_limit_on_features_is_inclusive(monkeypatch):
    import numpy as np

    monkeypatch.setattr(context, "MAX_FEATURES", 3)
    feature = ContextFeature(
        "k",
        GeometryType.POINT,
        np.zeros((1, 2)),
        np.array([0], np.int32),
        np.empty(0, np.int32),
        {},
        (0.0, 0.0),
    )
    context.check_limits([feature, feature, feature])
    with pytest.raises(ValueError, match="MAX_FEATURES"):
        context.check_limits([feature] * 4)


def test_the_anchor_of_a_polygon_is_its_representative_point_not_its_first_vertex():
    """An L-shaped polygon whose first vertex is in tile (0, 0), and whose body, and so its representative
    point, lies in tile (2, 2): the anchor must be in (2, 2), where neither the first vertex nor the centroid
    lies in the same tile as the anchor."""
    import numpy as np

    from coypu_builder.server.context import tile_of

    shape = np.array(
        [
            [100.0, 100.0],
            [130.0, 100.0],
            [1000.0, 970.0],
            [2000.0, 970.0],
            [2000.0, 2000.0],
            [1000.0, 2000.0],
            [1000.0, 1030.0],
            [130.0, 130.0],
        ]
    )
    parts = np.array([0], np.int32)
    polygons = np.array([0], np.int32)
    anchor = anchor_of(GeometryType.POLYGON, shape, parts, polygons)
    expected = shapely.Polygon(shape).representative_point()
    assert anchor == pytest.approx((expected.x, expected.y))
    assert tile_of(anchor) == (2, 2)
    assert tile_of(tuple(shape[0])) == (0, 0)
    assert anchor != (100.0, 100.0)


def test_anchor_of_a_degenerate_polygon_does_not_raise():
    import numpy as np

    flat = np.array([[1.0, 1.0], [2.0, 2.0], [3.0, 3.0]])
    anchor = anchor_of(GeometryType.POLYGON, flat, np.array([0], np.int32), np.array([0], np.int32))
    assert len(anchor) == 2 and all(np.isfinite(anchor))


def test_a_layer_named_twice_in_the_settings_is_refused():
    with pytest.raises(ValueError, match="names a layer twice"):
        ImportSettings(horizontal_crs="EPSG:4326", layers=("roads", "roads"))
    with pytest.raises(ValueError, match="at least one layer"):
        ImportSettings(horizontal_crs="EPSG:4326", layers=())


def test_the_gpkg_connection_has_the_reader_settings_of_the_project_store(tmp_path):
    path = write_gpkg(tmp_path / "settings.gpkg", {"roads": [(shapely.Point(14.4, 50.0), {"name": "r"})]})
    with geopackage_module._open(path) as db:
        assert db.all("PRAGMA trusted_schema")[0][0] == 0

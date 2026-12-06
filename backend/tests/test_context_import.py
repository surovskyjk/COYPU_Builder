"""T-150, Part A: the vector import core. GeoJSON and GeoPackage readers, the classification of a
feature into a kind, the limits, the clip, the coordinate rules, re-import and the refusals of untrusted
input.

Every file is written by the test (`fixtures/synthetic/vector.py`): the coordinates are invented, and no real
building, OpenStreetMap or ZABAGED data is used.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shapely
from pyproj import Transformer

from coypu_builder.domain import context
from coypu_builder.domain.context import (
    ContextFeature,
    GeometryType,
    check_limits,
    classify,
    clean_attributes,
    feature_hash,
)
from coypu_builder.domain.crs import ProjectCRS
from coypu_builder.domain.sources import BBoxClip, ImportSettings, SourceKind
from coypu_builder.io.sources import registry
from coypu_builder.io.sources.registry import ImportedObject, InspectReport
from coypu_builder.io.sources.runner import inspect_source, run_import
from coypu_builder.io.vector import geojson as geojson_module
from coypu_builder.io.vector import register_vector_readers
from coypu_builder.io.vector.geopackage import gp_geometry
from fixtures.synthetic.vector import gp_blob, write_geojson, write_gpkg

CORRIDOR_POINT_LONLAT = (14.42, 50.07)  # a point near the Kralupy corridor, in lon/lat (invented placement)
OUTER = [[14.40, 50.05], [14.44, 50.05], [14.44, 50.09], [14.40, 50.09], [14.40, 50.05]]
HOLE = [[14.41, 50.06], [14.42, 50.06], [14.42, 50.07], [14.41, 50.07], [14.41, 50.06]]
SQUARE_A = [[14.50, 50.10], [14.51, 50.10], [14.51, 50.11], [14.50, 50.11], [14.50, 50.10]]
SQUARE_B = [[14.52, 50.10], [14.53, 50.10], [14.53, 50.11], [14.52, 50.11], [14.52, 50.10]]


@pytest.fixture(autouse=True)
def vector_readers(monkeypatch):
    """Each test has its own registry, with the vector readers on it."""
    monkeypatch.setattr(registry, "_READERS", {})
    register_vector_readers()


def _collection(*features: dict[str, Any]) -> dict[str, Any]:
    return {"type": "FeatureCollection", "features": list(features)}


def _feature(identifier: str | None, geometry: dict[str, Any] | None, properties: dict | None = None):
    feature: dict[str, Any] = {"type": "Feature", "geometry": geometry, "properties": properties or {}}
    if identifier is not None:
        feature["id"] = identifier
    return feature


def _import(path: Path, kind: SourceKind, crs: str, settings: ImportSettings | None = None, **extra):
    settings = settings or ImportSettings(horizontal_crs=crs)
    return run_import(path, kind, settings, ProjectCRS("EPSG:5514"), {}, **extra)


def _by_key(outcome) -> dict[str, ContextFeature]:
    return {record.key: outcome.payloads[record.id] for record in outcome.dataset.objects}


# --- GeoJSON: geometry types, keys and coordinates


def test_geojson_each_geometry_type_imports_with_its_keys_and_project_coordinates(tmp_path):
    path = write_geojson(
        tmp_path / "areas.geojson",
        _collection(
            _feature("pt", {"type": "Point", "coordinates": list(CORRIDOR_POINT_LONLAT)}, {"name": "lamp"}),
            _feature(
                "ln",
                {
                    "type": "LineString",
                    "coordinates": [list(CORRIDOR_POINT_LONLAT), [14.43, 50.08], [14.44, 50.08]],
                },
            ),
            _feature(
                "pg",
                {"type": "Polygon", "coordinates": [OUTER, HOLE]},
                {"height": 12.5, "building": "yes"},
            ),
            _feature("mp", {"type": "MultiPolygon", "coordinates": [[SQUARE_A], [SQUARE_B]]}),
        ),
    )
    outcome = _import(path, SourceKind.BUILDINGS, "EPSG:4326")
    features = _by_key(outcome)
    assert sorted(features) == ["ln", "mp", "pg", "pt"]
    assert features["pt"].geometry is GeometryType.POINT
    assert features["ln"].geometry is GeometryType.LINE
    assert features["pg"].geometry is GeometryType.POLYGON
    assert features["pg"].polygons.tolist() == [0] and features["pg"].parts.tolist() == [0, 4]
    assert len(features["pg"].coords) == 8  # both rings, each open: no repeated closing vertex
    assert features["mp"].polygons.tolist() == [0, 1] and len(features["mp"].coords) == 8
    assert dict(features["pg"].attributes) == {"height": 12.5, "building": "yes"}
    assert features["pt"].subclass == "" and features["pg"].subclass == ""

    to_krovak = Transformer.from_crs(4326, 5514, always_xy=True)
    expected_e, expected_n = to_krovak.transform(CORRIDOR_POINT_LONLAT[0], CORRIDOR_POINT_LONLAT[1])
    assert features["pt"].coords[0] == pytest.approx([expected_e, expected_n], abs=0.01)
    assert features["pt"].anchor == pytest.approx((expected_e, expected_n), abs=0.01)
    assert outcome.dataset.declared_crs == "EPSG:4326"


def test_geojson_feature_without_geometry_is_skipped_with_a_warning(tmp_path):
    path = write_geojson(
        tmp_path / "gap.geojson",
        _collection(
            _feature("a", {"type": "Point", "coordinates": list(CORRIDOR_POINT_LONLAT)}),
            _feature("b", None, {"name": "nowhere"}),
        ),
    )
    report = inspect_source([path], None, SourceKind.BUILDINGS)[1]
    assert report.counts == {"point": 1}
    assert any("skipped: a feature has no geometry" in w for w in report.warnings)
    outcome = _import(path, SourceKind.BUILDINGS, "EPSG:4326")
    assert sorted(_by_key(outcome)) == ["a"]
    assert any("skipped: a feature has no geometry" in w for w in outcome.warnings)


def test_geojson_without_usable_ids_keys_features_by_position(tmp_path):
    path = write_geojson(
        tmp_path / "anon.geojson",
        _collection(
            _feature(None, {"type": "Point", "coordinates": list(CORRIDOR_POINT_LONLAT)}),
            _feature("same", {"type": "Point", "coordinates": [14.43, 50.08]}),
            _feature("same", {"type": "Point", "coordinates": [14.44, 50.08]}),
        ),
    )
    assert sorted(_by_key(_import(path, SourceKind.BUILDINGS, "EPSG:4326"))) == [
        "feature:0",
        "feature:1",
        "feature:2",
    ]


def test_geojson_keeps_only_the_attributes_the_limits_allow(tmp_path):
    properties = {f"a{i}": i for i in range(40)}
    properties["nested"] = {"deep": True}
    properties["x" * 70] = 1
    properties["text"] = "t" * 300
    path = write_geojson(
        tmp_path / "wide.geojson",
        _collection(_feature("w", {"type": "Point", "coordinates": list(CORRIDOR_POINT_LONLAT)}, properties)),
    )
    outcome = _import(path, SourceKind.BUILDINGS, "EPSG:4326")
    attributes = _by_key(outcome)["w"].attributes
    assert len(attributes) == 32 and "nested" not in attributes
    assert all(len(name) <= 64 for name in attributes)
    assert any("attribute value(s) dropped" in w for w in outcome.warnings)


def test_clean_attributes_cuts_text_and_counts_what_it_drops():
    kept, dropped = clean_attributes({"name": "x" * 300, "n": 1, "f": float("nan"), "a": [1], "z": None})
    assert kept == {"name": "x" * 256, "n": 1}
    assert dropped == 2  # the NaN and the list; a null is not counted


def test_unclosed_ring_is_read_as_closed_and_warned(tmp_path):
    open_outer = OUTER[:-1]
    path = write_geojson(
        tmp_path / "open.geojson",
        _collection(_feature("p", {"type": "Polygon", "coordinates": [open_outer]})),
    )
    report = inspect_source([path], None, SourceKind.BUILDINGS)[1]
    assert any("not closed in the file" in w for w in report.warnings)
    assert len(_by_key(_import(path, SourceKind.BUILDINGS, "EPSG:4326"))["p"].coords) == 4


# --- CRS ----------------------------------------------------------------------------------------------------


def test_geojson_in_4326_reprojected_into_krovak_lands_within_a_centimetre_of_pyproj(tmp_path):
    rng = np.random.default_rng(7)
    lonlat = np.column_stack([14.40 + 0.06 * rng.random(40), 50.05 + 0.06 * rng.random(40)])
    path = write_geojson(
        tmp_path / "scatter.geojson",
        _collection(
            *(
                _feature(f"p{i}", {"type": "Point", "coordinates": [lon, lat]})
                for i, (lon, lat) in enumerate(lonlat)
            )
        ),
    )
    outcome = _import(path, SourceKind.BUILDINGS, "EPSG:4326")
    features = _by_key(outcome)
    expected = np.column_stack(
        Transformer.from_crs(4326, 5514, always_xy=True).transform(lonlat[:, 0], lonlat[:, 1])
    )
    got = np.vstack([features[f"p{i}"].coords[0] for i in range(len(lonlat))])
    assert np.max(np.abs(got - expected)) < 0.01


def _krovak_points(path: Path, points: Sequence[tuple[float, float]]) -> Path:
    geometries = [(shapely.Point(x, y), {"name": f"p{i}"}) for i, (x, y) in enumerate(points)]
    return write_gpkg(path, {"survey": geometries}, srs_id=5514)


def test_geopackage_in_krovak_with_positive_tokens_obeys_the_sign_rule(tmp_path):
    path = _krovak_points(tmp_path / "krovak.gpkg", [(100.0, 200.0), (300.0, 400.0)])
    outcome = run_import(
        path,
        SourceKind.BUILDINGS,
        ImportSettings(),
        ProjectCRS("EPSG:5514"),
        {},
    )
    features = _by_key(outcome)
    assert features["survey:1"].coords[0].tolist() == [-100.0, -200.0]
    assert features["survey:2"].coords[0].tolist() == [-300.0, -400.0]
    assert outcome.dataset.declared_crs == "EPSG:5514"


# --- GeoPackage: layers, inspect and refusals ---------------------------------------------------------------


def _two_layers(path: Path) -> Path:
    return write_gpkg(
        path,
        {
            "roads": [(shapely.LineString([CORRIDOR_POINT_LONLAT, (14.43, 50.08)]), {"name": "road"})],
            "lakes": [(shapely.Polygon(OUTER), {"name": "lake", "height": 3.0})],
        },
    )


def test_geopackage_layers_reads_one_table_or_both(tmp_path):
    path = _two_layers(tmp_path / "two.gpkg")
    both = _by_key(_import(path, SourceKind.WATER, "EPSG:4326"))
    assert sorted(both) == ["lakes:1", "roads:1"]
    only_roads = ImportSettings(horizontal_crs="EPSG:4326", layers=("roads",))
    assert sorted(_by_key(_import(path, SourceKind.WATER, "EPSG:4326", only_roads))) == ["roads:1"]
    unknown = ImportSettings(horizontal_crs="EPSG:4326", layers=("nope",))
    with pytest.raises(ValueError, match="no feature layer named 'nope'"):
        _import(path, SourceKind.WATER, "EPSG:4326", unknown)


def test_geopackage_inspect_reports_layer_counts_and_the_declared_crs(tmp_path):
    path = _two_layers(tmp_path / "inspect.gpkg")
    report: InspectReport = inspect_source([path], None, SourceKind.VEGETATION)[1]
    assert report.counts == {"line": 1, "polygon": 1, "layer:lakes": 1, "layer:roads": 1}
    assert report.declared_crs == "EPSG:4326"
    assert report.kind is SourceKind.VEGETATION
    assert report.suggested.layers is None


def test_layers_on_a_geojson_source_is_refused(tmp_path):
    path = write_geojson(
        tmp_path / "x.geojson", _collection(_feature("a", {"type": "Point", "coordinates": [14.4, 50.0]}))
    )
    with pytest.raises(ValueError, match="GeoPackage files only"):
        _import(
            path, SourceKind.BUILDINGS, "EPSG:4326", ImportSettings(horizontal_crs="EPSG:4326", layers=("a",))
        )


def test_a_gpkg_header_of_the_wrong_shape_is_refused(tmp_path):
    good = shapely.Point(1.0, 2.0)
    wkb = shapely.to_wkb(good, byte_order=1)
    bad_blobs = {
        "magic": b"XX" + bytes([0, 1]) + (4326).to_bytes(4, "little", signed=True) + wkb,
        "version": b"GP" + bytes([1, 1]) + (4326).to_bytes(4, "little", signed=True) + wkb,
        "reserved flag": b"GP" + bytes([0, 0xC1]) + (4326).to_bytes(4, "little", signed=True) + wkb,
        "envelope": b"GP" + bytes([0, 0x0B]) + (4326).to_bytes(4, "little", signed=True) + wkb,
        "too short": b"GP\x00\x01",
        "no wkb": b"GP" + bytes([0, 1]) + (4326).to_bytes(4, "little", signed=True),
    }
    for name, blob in bad_blobs.items():
        with pytest.raises(ValueError):
            gp_geometry(blob)
        path = tmp_path / f"{name.replace(' ', '_')}.gpkg"
        connection = sqlite3.connect(str(write_gpkg(path, {"t": []})))
        connection.execute('INSERT INTO "t" (geom, name, height) VALUES (?, ?, ?)', (blob, "bad", None))
        connection.commit()
        connection.close()
        with pytest.raises(ValueError):
            _import(path, SourceKind.BUILDINGS, "EPSG:4326")


def test_a_valid_gp_header_is_stripped_before_the_wkb(tmp_path):
    blob = gp_blob(shapely.Point(14.4, 50.0), 4326)
    empty, wkb = gp_geometry(blob)
    assert not empty and shapely.from_wkb(bytes(wkb)).equals(shapely.Point(14.4, 50.0))
    assert gp_geometry(gp_blob(shapely.Point(14.4, 50.0), 4326, empty=True))[0] is True


def test_a_geopackage_is_opened_read_only_and_is_not_changed(tmp_path):
    path = _two_layers(tmp_path / "ro.gpkg")
    before = path.read_bytes()
    _import(path, SourceKind.WATER, "EPSG:4326")
    assert path.read_bytes() == before


# --- classification -----------------------------------------------------------------------------------------


def _osm(geometry: GeometryType, **tags: Any) -> ContextFeature:
    coords = {GeometryType.POINT: [[14.4, 50.0]], GeometryType.LINE: [[14.4, 50.0], [14.41, 50.0]]}
    if geometry is GeometryType.POLYGON:
        coords[GeometryType.POLYGON] = [[14.4, 50.0], [14.41, 50.0], [14.41, 50.01], [14.4, 50.01]]
    points = np.asarray(coords[geometry], dtype=np.float64)
    polygons = np.array([0], dtype=np.int32) if geometry is GeometryType.POLYGON else np.empty(0, np.int32)
    return ContextFeature(
        key="t",
        geometry=geometry,
        coords=points,
        parts=np.array([0], dtype=np.int32),
        polygons=polygons,
        attributes=dict(tags),
        anchor=(float(points[0, 0]), float(points[0, 1])),
    )


OSM_TABLE = [
    (SourceKind.BUILDINGS, GeometryType.POLYGON, {"building": "yes"}, "building"),
    (SourceKind.BUILDINGS, GeometryType.POLYGON, {"building": "house"}, "house"),
    (SourceKind.BUILDINGS, GeometryType.POLYGON, {"building": "no"}, None),
    (SourceKind.VEGETATION, GeometryType.POLYGON, {"landuse": "forest"}, "wood"),
    (SourceKind.VEGETATION, GeometryType.POLYGON, {"natural": "wood"}, "wood"),
    (SourceKind.VEGETATION, GeometryType.POLYGON, {"natural": "scrub"}, "scrub"),
    (SourceKind.VEGETATION, GeometryType.POINT, {"natural": "tree"}, "tree"),
    (SourceKind.VEGETATION, GeometryType.POLYGON, {"natural": "tree"}, None),
    (SourceKind.VEGETATION, GeometryType.LINE, {"natural": "tree_row"}, "tree_row"),
    (SourceKind.WATER, GeometryType.POLYGON, {"natural": "water", "water": "lake"}, "lake"),
    (SourceKind.WATER, GeometryType.POLYGON, {"natural": "water"}, "water"),
    (SourceKind.WATER, GeometryType.LINE, {"waterway": "river"}, "river"),
    (SourceKind.WATER, GeometryType.LINE, {"waterway": "drain"}, "drain"),
    (SourceKind.WATER, GeometryType.POLYGON, {"waterway": "river"}, None),
    (SourceKind.WATER, GeometryType.POLYGON, {"landuse": "reservoir"}, "reservoir"),
    (SourceKind.WATER, GeometryType.POLYGON, {"landuse": "basin"}, "reservoir"),
    (SourceKind.WATER, GeometryType.POLYGON, {"building": "yes"}, None),
    (SourceKind.BUILDINGS, GeometryType.POLYGON, {"natural": "wood"}, None),
]


@pytest.mark.parametrize(("kind", "geometry", "tags", "expected"), OSM_TABLE)
def test_the_osm_table_gives_the_subclasses_and_drops_what_is_outside_the_kind(
    kind, geometry, tags, expected
):
    assert classify(kind, _osm(geometry, **tags), "osm") == expected


def test_the_none_scheme_keeps_every_feature_with_an_empty_subclass():
    feature = _osm(GeometryType.POINT, anything="yes")
    assert classify(SourceKind.BUILDINGS, feature, "none") == ""
    assert classify(SourceKind.WATER, feature, "none") == ""
    with pytest.raises(ValueError, match="unknown attribute scheme"):
        classify(SourceKind.WATER, feature, "bogus")


class _TaggedReader:
    """A reader of the test that tags its features as OpenStreetMap does, to exercise the runner's rules."""

    format_id = "tagged-test"
    kinds = frozenset({SourceKind.BUILDINGS, SourceKind.WATER})
    suffixes = (".tagged",)
    native_order = "EN"
    attribute_scheme = "osm"

    def sniff(self, path: Path) -> bool:
        return False

    def inspect(self, path: Path) -> InspectReport:
        return InspectReport(
            "tagged-test", SourceKind.BUILDINGS, "EPSG:4326", None, {}, ImportSettings(), None, ()
        )

    def read(self, path, settings, transform, clip_polygon):
        rows = [
            ("house", {"building": "yes"}),
            ("lake", {"natural": "water", "water": "lake"}),
            ("tree", {"natural": "tree"}),
        ]
        found = []
        for key, tags in rows:
            feature = _osm(GeometryType.POLYGON, **tags)
            found.append(ImportedObject(key, feature_hash(feature), feature))
        return found


def test_runner_classifies_by_the_readers_scheme_and_drops_what_is_outside_the_kind(tmp_path, monkeypatch):
    monkeypatch.setitem(registry._READERS, "tagged-test", _TaggedReader())
    path = tmp_path / "tags.tagged"
    path.write_bytes(b"")
    outcome = _import(path, SourceKind.WATER, "EPSG:4326", format_id="tagged-test")
    features = _by_key(outcome)
    assert sorted(features) == ["lake"] and features["lake"].subclass == "lake"
    assert any("2 feature(s) do not belong to water" in w for w in outcome.warnings)
    buildings = _import(path, SourceKind.BUILDINGS, "EPSG:4326", format_id="tagged-test")
    assert sorted(_by_key(buildings)) == ["house"] and _by_key(buildings)["house"].subclass == "building"


# --- limits


def _three_points(tmp_path: Path) -> Path:
    return write_geojson(
        tmp_path / "three.geojson",
        _collection(
            *(_feature(f"p{i}", {"type": "Point", "coordinates": [14.4 + i / 100, 50.0]}) for i in range(3))
        ),
    )


def test_max_features_refuses_a_source_over_the_limit_and_names_it(tmp_path, monkeypatch):
    monkeypatch.setattr(context, "MAX_FEATURES", 2)
    with pytest.raises(ValueError, match="MAX_FEATURES"):
        _import(_three_points(tmp_path), SourceKind.BUILDINGS, "EPSG:4326")


def test_max_feature_vertices_refuses_a_feature_over_the_limit_and_names_it(tmp_path, monkeypatch):
    monkeypatch.setattr(context, "MAX_FEATURE_VERTICES", 3)
    path = write_geojson(
        tmp_path / "big.geojson", _collection(_feature("sq", {"type": "Polygon", "coordinates": [OUTER]}))
    )
    with pytest.raises(ValueError, match="MAX_FEATURE_VERTICES"):
        _import(path, SourceKind.BUILDINGS, "EPSG:4326")


def test_max_vertices_refuses_a_source_over_the_limit_and_names_it(monkeypatch):
    monkeypatch.setattr(context, "MAX_VERTICES", 5)
    with pytest.raises(ValueError, match="MAX_VERTICES"):
        check_limits([_osm(GeometryType.LINE) for _ in range(3)])


def test_the_limits_hold_on_the_import_path_too(tmp_path, monkeypatch):
    monkeypatch.setattr(context, "MAX_VERTICES", 5)
    path = write_geojson(
        tmp_path / "lines.geojson",
        _collection(
            *(
                _feature(
                    f"l{i}", {"type": "LineString", "coordinates": [[14.4, 50.0 + i / 100], [14.41, 50.0]]}
                )
                for i in range(3)
            )
        ),
    )
    with pytest.raises(ValueError, match="MAX_VERTICES"):
        _import(path, SourceKind.BUILDINGS, "EPSG:4326")


# --- clip


def test_a_clip_keeps_the_features_that_intersect_whole_and_drops_the_rest(tmp_path):
    inside = _feature("in", {"type": "Polygon", "coordinates": [OUTER]})
    crossing = _feature(
        "cross",
        {"type": "LineString", "coordinates": [[14.30, 50.07], [14.50, 50.07]]},
    )
    outside = _feature("out", {"type": "Point", "coordinates": [15.0, 49.0]})
    path = write_geojson(tmp_path / "clip.geojson", _collection(inside, crossing, outside))
    box = BBoxClip(14.39, 50.04, 14.45, 50.10)
    settings = ImportSettings(horizontal_crs="EPSG:4326", clip=box)
    outcome = run_import(path, SourceKind.BUILDINGS, settings, ProjectCRS("EPSG:4326"), {})
    features = _by_key(outcome)
    assert sorted(features) == ["cross", "in"]
    assert len(features["in"].coords) == 4  # the whole ring, not cut at the box
    assert len(features["cross"].coords) == 2  # the whole line, beyond the box


# --- re-import and identity ---------------------------------------------------------------------------------


def test_a_reimport_of_an_unchanged_file_keeps_every_guid_and_a_changed_one_is_reported(tmp_path):
    path = write_geojson(
        tmp_path / "keep.geojson",
        _collection(
            _feature("a", {"type": "Point", "coordinates": [14.40, 50.0]}),
            _feature("b", {"type": "Point", "coordinates": [14.41, 50.0]}),
        ),
    )
    first = _import(path, SourceKind.BUILDINGS, "EPSG:4326")
    ids = {r.key: r.id for r in first.dataset.objects}
    again = _import(path, SourceKind.BUILDINGS, "EPSG:4326", previous=first.dataset)
    assert {r.key: r.id for r in again.dataset.objects} == ids
    assert again.reconciliation.unchanged == ("a", "b") and not again.reconciliation.added

    write_geojson(
        path,
        _collection(
            _feature("a", {"type": "Point", "coordinates": [14.42, 50.0]}),
            _feature("c", {"type": "Point", "coordinates": [14.43, 50.0]}),
        ),
    )
    changed = _import(path, SourceKind.BUILDINGS, "EPSG:4326", previous=first.dataset)
    assert changed.reconciliation.changed == ("a",)
    assert changed.reconciliation.added == ("c",) and changed.reconciliation.removed == ("b",)
    assert {r.key: r.id for r in changed.dataset.objects}["a"] == ids["a"]


def test_feature_hash_follows_geometry_subclass_and_attributes_but_not_sub_millimetre_noise():
    base = _osm(GeometryType.POINT, name="x")
    assert feature_hash(base) == feature_hash(_osm(GeometryType.POINT, name="x"))
    assert feature_hash(base) != feature_hash(_osm(GeometryType.POINT, name="y"))
    moved = ContextFeature(
        "t", GeometryType.POINT, base.coords + 0.0004, base.parts, base.polygons, base.attributes, base.anchor
    )
    assert feature_hash(base) == feature_hash(moved)  # below 1 mm: the same content
    assert feature_hash(base) != feature_hash(
        ContextFeature(
            "t",
            GeometryType.POINT,
            base.coords + 0.002,
            base.parts,
            base.polygons,
            base.attributes,
            base.anchor,
        )
    )


# --- untrusted GeoJSON: depth and size ----------------------------------------------------------------------


def _nested_document(levels: int) -> str:
    """A FeatureCollection whose root is level 1, a feature's properties level 4, and the value nests on."""
    value = "[" * (levels - 4) + "]" * (levels - 4)
    return (
        '{"type": "FeatureCollection", "features": [{"type": "Feature", "id": "n", '
        '"geometry": {"type": "Point", "coordinates": [14.4, 50.0]}, '
        f'"properties": {{"deep": {value}}}}}]}}'
    )


def test_geojson_nested_65_levels_deep_is_refused(tmp_path):
    path = write_geojson(tmp_path / "deep65.geojson", _nested_document(65))
    with pytest.raises(ValueError, match="nested deeper than 64 levels"):
        inspect_source([path], None, SourceKind.BUILDINGS)


def test_geojson_nested_64_levels_deep_is_read(tmp_path):
    path = write_geojson(tmp_path / "deep64.geojson", _nested_document(64))
    assert sorted(_by_key(_import(path, SourceKind.BUILDINGS, "EPSG:4326"))) == ["n"]


def test_geojson_nested_past_the_parser_stack_is_refused_cleanly(tmp_path):
    path = write_geojson(tmp_path / "very-deep.geojson", _nested_document(5000))
    with pytest.raises(ValueError, match="nested deeper than 64 levels"):
        inspect_source([path], None, SourceKind.BUILDINGS)


def test_geojson_over_the_size_cap_is_refused_through_a_patched_cap(tmp_path, monkeypatch):
    path = write_geojson(tmp_path / "cap.geojson", "{}")
    monkeypatch.setattr(geojson_module, "MAX_GEOJSON_BYTES", 1)
    with pytest.raises(ValueError, match="more than the limit"):
        inspect_source([path], "geojson", SourceKind.BUILDINGS)


def test_a_file_that_is_not_geojson_is_refused_with_its_name(tmp_path):
    path = write_geojson(tmp_path / "plain.geojson", '{"type": "Topology"}')
    with pytest.raises(ValueError, match="plain.geojson"):
        inspect_source([path], "geojson", SourceKind.BUILDINGS)


def test_an_unreadable_gpkg_names_the_file(tmp_path):
    path = tmp_path / "broken.gpkg"
    path.write_bytes(b"not a database at all, just bytes" * 10)
    with pytest.raises(ValueError, match="broken.gpkg"):
        inspect_source([path], "gpkg", SourceKind.BUILDINGS)


def test_a_position_outside_the_projection_is_skipped_with_a_warning(tmp_path):
    path = write_geojson(
        tmp_path / "outside.geojson",
        _collection(
            _feature("far", {"type": "Point", "coordinates": [14.4, 950.0]}),
            _feature("near", {"type": "Point", "coordinates": list(CORRIDOR_POINT_LONLAT)}),
        ),
    )
    report = inspect_source([path], None, SourceKind.BUILDINGS)[1]
    assert report.counts == {"point": 2}  # read, then refused by the transform: see the import below
    outcome = _import(path, SourceKind.BUILDINGS, "EPSG:4326")
    assert sorted(_by_key(outcome)) == ["near"]
    assert any(
        "skipped: a feature has coordinates that are not finite after the transform" in w
        for w in outcome.warnings
    )


def test_the_context_feature_model_refuses_inconsistent_arrays():
    with pytest.raises(ValueError, match="parts must start at 0"):
        ContextFeature(
            "k",
            GeometryType.LINE,
            np.zeros((2, 2)),
            np.array([1], np.int32),
            np.empty(0, np.int32),
            {},
            (0.0, 0.0),
        )
    with pytest.raises(ValueError, match="only a polygon feature has polygons"):
        ContextFeature(
            "k",
            GeometryType.LINE,
            np.zeros((2, 2)),
            np.array([0], np.int32),
            np.array([0], np.int32),
            {},
            (0.0, 0.0),
        )


def test_check_limits_accepts_a_source_within_its_limits():
    check_limits([_osm(GeometryType.POINT) for _ in range(3)])
    assert context.MAX_FEATURES == 250_000 and context.MAX_VERTICES == 5_000_000
    assert context.MAX_FEATURE_VERTICES == 100_000

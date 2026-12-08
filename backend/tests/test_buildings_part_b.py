"""T-151, Part B: the CityJSON and CityGML readers, and the refusals of untrusted input.

Every file is written by the test: the coordinates are invented, and no real building, OpenStreetMap or
ZABAGED data
is used. The CRS of each file is declared, and the coordinates land in EPSG:5514 through the CrsTransform,
checked
against pyproj.
"""

from __future__ import annotations

import json
import tracemalloc
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shapely
from pyproj import Transformer

from coypu_builder.domain import context as domain_context
from coypu_builder.domain.context import GeometryType
from coypu_builder.domain.crs import ProjectCRS
from coypu_builder.domain.sources import ImportSettings, SourceKind
from coypu_builder.io import jobs
from coypu_builder.io.mesh import context_mesh
from coypu_builder.io.sources import registry
from coypu_builder.io.sources.runner import CrsRequired, inspect_source, run_import
from coypu_builder.io.vector import citygml as citygml_module
from coypu_builder.io.vector import cityjson as cityjson_module
from coypu_builder.io.vector import register_vector_readers
from coypu_builder.io.vector.citygml import CityGmlReader
from coypu_builder.io.vector.cityjson import CityJsonReader
from coypu_builder.io.vector.geojson import GeoJsonReader

PROJECT = "EPSG:5514"
ORIGIN_LON, ORIGIN_LAT = 14.4, 50.0
XY_SCALE = 1e-6
Z_SCALE = 0.001


@pytest.fixture(autouse=True)
def vector_readers(monkeypatch):
    """Each test has its own registry, with the vector readers on it."""
    monkeypatch.setattr(registry, "_READERS", {})
    register_vector_readers()


def _quantise(lon: float, lat: float, z: float) -> list[int]:
    return [round((lon - ORIGIN_LON) / XY_SCALE), round((lat - ORIGIN_LAT) / XY_SCALE), round(z / Z_SCALE)]


def _cityjson(objects: dict[str, Any], vertices: list[list[int]], *, crs: str | None = "EPSG:4326", **extra):
    metadata: dict[str, Any] = {}
    if crs is not None:
        metadata["referenceSystem"] = f"https://www.opengis.net/def/crs/{crs.replace(':', '/0/')}"
    document: dict[str, Any] = {
        "type": "CityJSON",
        "version": "2.0",
        "transform": {"scale": [XY_SCALE, XY_SCALE, Z_SCALE], "translate": [ORIGIN_LON, ORIGIN_LAT, 0.0]},
        "metadata": metadata,
        "CityObjects": objects,
        "vertices": vertices,
        **extra,
    }
    return document


def _write(path: Path, document: Any) -> Path:
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def _box(lon0: float, lat0: float, lon1: float, lat1: float, z0: float, z1: float) -> list[list[int]]:
    """The eight corners of a box: 0-3 at the floor, 4-7 at the roof."""
    corners = [(lon0, lat0), (lon1, lat0), (lon1, lat1), (lon0, lat1)]
    return [_quantise(lon, lat, z0) for lon, lat in corners] + [
        _quantise(lon, lat, z1) for lon, lat in corners
    ]


BOX_SIDES = [[0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]


def _solid_lod1(offset: int = 0) -> dict[str, Any]:
    """A LOD1 box whose floor and roof are semantic surfaces, GroundSurface and RoofSurface. Its eight
    vertices are
    `offset` to `offset + 7` in the file's vertex list."""
    sides = [[index + offset for index in side] for side in BOX_SIDES]
    shell = [
        [[offset, offset + 1, offset + 2, offset + 3]],
        [[offset + 4, offset + 5, offset + 6, offset + 7]],
    ]
    shell += [[side] for side in sides]
    values = [0, 1, *([2] * len(BOX_SIDES))]
    surfaces = [{"type": "GroundSurface"}, {"type": "RoofSurface"}, {"type": "WallSurface"}]
    return {
        "type": "Solid",
        "lod": 1,
        "boundaries": [shell],
        "semantics": {"surfaces": surfaces, "values": [values]},
    }


def _multisurface_lod2() -> dict[str, Any]:
    """A LOD2 building: its ground polygon and one roof polygon, as a MultiSurface with semantics."""
    return {
        "type": "MultiSurface",
        "lod": 2,
        "boundaries": [[[0, 1, 2, 3]], [[4, 5, 6, 7]]],
        "semantics": {"surfaces": [{"type": "GroundSurface"}, {"type": "RoofSurface"}], "values": [0, 1]},
    }


def _import(path: Path, crs: str | None = None):
    settings = ImportSettings(horizontal_crs=crs)
    return run_import(path, SourceKind.BUILDINGS, settings, ProjectCRS(PROJECT), {})


def _by_key(outcome) -> dict[str, Any]:
    return {record.key: outcome.payloads[record.id] for record in outcome.dataset.objects}


def _projected_corners(lon0: float, lat0: float, lon1: float, lat1: float) -> np.ndarray:
    """The four corners of a lon-lat box in EPSG:5514, from pyproj."""
    transformer = Transformer.from_crs("EPSG:4326", PROJECT, always_xy=True)
    xs, ys = transformer.transform([lon0, lon1, lon1, lon0], [lat0, lat0, lat1, lat1])
    return np.column_stack([xs, ys])


def _corners(lon0: float, lat0: float, lon1: float, lat1: float) -> tuple[float, float, float, float]:
    """The bounding box, in EPSG:5514, of a lon-lat box."""
    points = _projected_corners(lon0, lat0, lon1, lat1)
    return (
        float(points[:, 0].min()),
        float(points[:, 1].min()),
        float(points[:, 0].max()),
        float(points[:, 1].max()),
    )


def _quad_area(lon0: float, lat0: float, lon1: float, lat1: float) -> float:
    return float(shapely.Polygon(_projected_corners(lon0, lat0, lon1, lat1)).area)


def _area(feature) -> float:
    """The area of a polygon feature's union of rings, holes subtracted by shapely's union of its shells."""
    rings = np.split(feature.coords, feature.parts[1:])
    return float(shapely.union_all([shapely.Polygon(ring) for ring in rings]).area)


def _bounds(feature) -> tuple[float, float, float, float]:
    xs, ys = feature.coords[:, 0], feature.coords[:, 1]
    return float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max())


def _assert_bounds_match(feature, expected: tuple[float, float, float, float]) -> None:
    for got, want in zip(_bounds(feature), expected, strict=True):
        assert got == pytest.approx(want, abs=0.01)


# --- CityJSON
# ---------------------------------------------------------------------------------------------------


def _two_buildings_document() -> dict[str, Any]:
    lod1 = _box(14.400, 50.000, 14.401, 50.001, 200.0, 209.0)
    lod2_corner = [[14.410, 50.010], [14.411, 50.010], [14.411, 50.011], [14.410, 50.011]]
    lod2_vertices = [_quantise(lon, lat, 300.0) for lon, lat in lod2_corner]
    lod2_roof = [_quantise(lon, lat, 304.0) for lon, lat in lod2_corner]
    vertices = [*lod1, *lod2_vertices, *lod2_roof]
    objects = {
        "bld-lod1": {"type": "Building", "geometry": [_solid_lod1()]},
        "bld-lod2": {"type": "Building", "geometry": [_multisurface_lod2()]},
    }
    # the LOD2 building's vertices are indices 8..15; its MultiSurface boundaries name them
    objects["bld-lod2"]["geometry"][0]["boundaries"] = [[[8, 9, 10, 11]], [[12, 13, 14, 15]]]
    return _cityjson(objects, vertices)


def test_cityjson_2_0_with_transform_loads_lod1_and_lod2_footprints_heights_and_keys(tmp_path):
    path = _write(tmp_path / "city.city.json", _two_buildings_document())
    outcome = _import(path)
    features = _by_key(outcome)
    assert sorted(features) == ["bld-lod1", "bld-lod2"]
    assert features["bld-lod1"].geometry is GeometryType.POLYGON
    _assert_bounds_match(features["bld-lod1"], _corners(14.400, 50.000, 14.401, 50.001))
    _assert_bounds_match(features["bld-lod2"], _corners(14.410, 50.010, 14.411, 50.011))
    assert features["bld-lod1"].attributes["height"] == pytest.approx(9.0, abs=1e-6)
    assert features["bld-lod2"].attributes["height"] == pytest.approx(4.0, abs=1e-6)


def test_cityjson_footprint_is_the_ground_surface_not_the_roof(tmp_path):
    path = _write(tmp_path / "city.json", _two_buildings_document())
    feature = _by_key(_import(path))["bld-lod1"]
    assert _area(feature) == pytest.approx(_quad_area(14.400, 50.000, 14.401, 50.001), rel=1e-6)


def test_cityjson_footprint_excludes_an_overhanging_roof(tmp_path):
    floor = _box(14.400, 50.000, 14.401, 50.001, 200.0, 200.0)[:4]
    roof = _box(14.3995, 49.9995, 14.4015, 50.0015, 209.0, 209.0)[4:]
    document = _cityjson({"bld": {"type": "Building", "geometry": [_solid_lod1()]}}, [*floor, *roof])
    feature = _by_key(_import(_write(tmp_path / "overhang.json", document)))["bld"]
    assert _area(feature) == pytest.approx(_quad_area(14.400, 50.000, 14.401, 50.001), rel=1e-6)


def test_cityjson_sniffs_its_type_and_leaves_geojson_alone(tmp_path):
    cityjson_path = _write(tmp_path / "a.json", _two_buildings_document())
    geojson_path = _write(tmp_path / "b.json", {"type": "FeatureCollection", "features": []})
    assert CityJsonReader().sniff(cityjson_path)
    assert not CityJsonReader().sniff(geojson_path)
    assert not GeoJsonReader().sniff(cityjson_path)


def test_cityjson_with_a_zero_scale_is_refused_cleanly(tmp_path):
    document = _two_buildings_document()
    document["transform"]["scale"] = [0, XY_SCALE, Z_SCALE]
    path = _write(tmp_path / "zero.json", document)
    with pytest.raises(ValueError, match="zero scale"):
        _import(path)


@pytest.mark.parametrize("bad", [[1e-6, 1e-6], "1e-6,1e-6,0.001", [1e-6, 1e-6, float("inf")]])
def test_cityjson_with_a_malformed_or_non_finite_transform_is_refused(tmp_path, bad):
    document = _two_buildings_document()
    document["transform"]["scale"] = bad
    path = _write(tmp_path / "bad.json", document)
    with pytest.raises(ValueError):
        _import(path)


def test_cityjson_refers_to_a_vertex_the_file_lacks_so_that_object_is_skipped_and_counted(tmp_path):
    document = _two_buildings_document()
    document["CityObjects"]["bld-lod1"]["geometry"][0]["boundaries"][0][0][0] = [0, 1, 2, 99]
    path = _write(tmp_path / "missing.json", document)
    outcome = _import(path)
    assert sorted(_by_key(outcome)) == ["bld-lod2"]
    assert any("refers to a vertex the file lacks" in warning for warning in outcome.warnings)


def test_cityjson_boundaries_nested_deeper_than_their_type_are_refused_for_that_object(tmp_path):
    document = _two_buildings_document()
    document["CityObjects"]["bld-lod2"]["geometry"][0]["boundaries"] = [[[[[0, 1, 2, 3]]]]]
    path = _write(tmp_path / "deep.json", document)
    outcome = _import(path)
    assert sorted(_by_key(outcome)) == ["bld-lod1"]
    assert any("not an integer" in w or "not nested lists" in w for w in outcome.warnings)


def test_cityjson_declared_crs_is_honoured_and_lands_within_a_centimetre_of_pyproj(tmp_path):
    document = _two_buildings_document()
    path = _write(tmp_path / "crs.json", document)
    _, report = inspect_source(path, format_id="cityjson")
    assert report.declared_crs == "EPSG:4326"
    feature = _by_key(_import(path))["bld-lod2"]
    _assert_bounds_match(feature, _corners(14.410, 50.010, 14.411, 50.011))


def test_cityjson_without_a_declared_crs_is_refused_unless_the_settings_give_one(tmp_path):
    path = _write(tmp_path / "nocrs.json", _two_buildings_document() | {"metadata": {}})
    _, report = inspect_source(path, format_id="cityjson")
    assert report.declared_crs is None
    with pytest.raises(CrsRequired):
        _import(path)
    outcome = _import(path, crs="EPSG:4326")
    assert sorted(_by_key(outcome)) == ["bld-lod1", "bld-lod2"]


def test_cityjson_version_outside_one_to_two_is_refused(tmp_path):
    document = _two_buildings_document() | {"version": "3.0"}
    path = _write(tmp_path / "v3.json", document)
    with pytest.raises(ValueError, match="only versions 1.0 to 2.0"):
        _import(path)


def test_cityjson_parts_fold_into_their_building_as_one_feature(tmp_path):
    lower = _box(14.420, 50.020, 14.421, 50.021, 200.0, 203.0)
    upper = _box(14.420, 50.020, 14.421, 50.021, 203.0, 210.0)
    document = _cityjson(
        {
            "house": {"type": "Building", "geometry": []},
            "house-lower": {"type": "BuildingPart", "parents": ["house"], "geometry": [_solid_lod1()]},
            "house-upper": {
                "type": "BuildingPart",
                "parents": ["house"],
                "geometry": [_solid_lod1(offset=8)],
            },
        },
        [*lower, *upper],
    )
    features = _by_key(_import(_write(tmp_path / "parts.json", document)))
    assert sorted(features) == ["house"]
    assert features["house"].attributes["height"] == pytest.approx(10.0, abs=1e-6)


def test_cityjson_without_ground_surfaces_uses_the_convex_outline_and_counts_it(tmp_path):
    lod1 = _box(14.430, 50.030, 14.431, 50.031, 200.0, 207.0)
    solid = {
        "type": "Solid",
        "lod": 1,
        "boundaries": [[[[0, 1, 2, 3]], [[4, 5, 6, 7]], *[[s] for s in BOX_SIDES]]],
    }
    path = _write(
        tmp_path / "hull.json", _cityjson({"bare": {"type": "Building", "geometry": [solid]}}, lod1)
    )
    report = CityJsonReader().inspect(path)
    assert any("convex outline" in w for w in report.warnings)
    _assert_bounds_match(_by_key(_import(path))["bare"], _corners(14.430, 50.030, 14.431, 50.031))


def test_cityjson_inspect_suggests_the_height_attribute_and_counts_buildings(tmp_path):
    path = _write(tmp_path / "suggest.json", _two_buildings_document())
    report = CityJsonReader().inspect(path)
    assert report.counts == {"polygon": 2}
    assert report.suggested.height_attribute == "height"
    assert report.kind is SourceKind.BUILDINGS


def test_cityjson_a_non_cityjson_document_is_refused_with_its_name(tmp_path):
    path = _write(tmp_path / "other.json", {"type": "Feature"})
    with pytest.raises(ValueError, match="other.json"):
        CityJsonReader().inspect(path)


def test_cityjson_module_has_the_documented_depth_for_each_boundary_type():
    assert cityjson_module.BOUNDARY_DEPTH == {
        "MultiSurface": 3,
        "CompositeSurface": 3,
        "Solid": 4,
        "MultiSolid": 5,
        "CompositeSolid": 5,
    }


# --- CityGML
# ----------------------------------------------------------------------------------------------------

GML_NS = "http://www.opengis.net/gml"
CITYGML_NS = "http://www.opengis.net/citygml/2.0"
BLDG_NS = "http://www.opengis.net/citygml/building/2.0"


def _gml_polygon(points: list[tuple[float, float, float]]) -> str:
    coordinates = " ".join(f"{lon} {lat} {z}" for lon, lat, z in points)
    return (
        "<gml:Polygon><gml:exterior><gml:LinearRing>"
        f'<gml:posList srsDimension="3">{coordinates}</gml:posList>'
        "</gml:LinearRing></gml:exterior></gml:Polygon>"
    )


def _square(lon0: float, lat0: float, lon1: float, lat1: float, z: float) -> list[tuple[float, float, float]]:
    return [(lon0, lat0, z), (lon1, lat0, z), (lon1, lat1, z), (lon0, lat1, z), (lon0, lat0, z)]


def _citygml(body: str, *, srs: str | None = "EPSG:4326", head: str = "") -> str:
    srs_attr = f' srsName="{srs}"' if srs is not None else ""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<core:CityModel xmlns:core="{CITYGML_NS}" xmlns:bldg="{BLDG_NS}" xmlns:gml="{GML_NS}">'
        f"{head}"
        f'<gml:boundedBy><gml:Envelope{srs_attr} srsDimension="3"/></gml:boundedBy>'
        f"{body}</core:CityModel>"
    )


def _member(building_xml: str) -> str:
    return f"<core:cityObjectMember>{building_xml}</core:cityObjectMember>"


def _lod0_building(identifier: str, lon0: float, lat0: float, lon1: float, lat1: float, height: str) -> str:
    footprint = _gml_polygon(_square(lon0, lat0, lon1, lat1, 0.0))
    return (
        f'<bldg:Building gml:id="{identifier}">'
        f'<bldg:measuredHeight uom="m">{height}</bldg:measuredHeight>'
        f"<bldg:lod0FootPrint><gml:MultiSurface><gml:surfaceMember>{footprint}</gml:surfaceMember>"
        "</gml:MultiSurface></bldg:lod0FootPrint></bldg:Building>"
    )


def _parted_building(identifier: str) -> str:
    """Two parts, LOD2 only: each part has a GroundSurface and a solid whose roof is 8 m up."""

    def part(part_id: str, lon0: float, lat0: float, lon1: float, lat1: float) -> str:
        ground = _gml_polygon(_square(lon0, lat0, lon1, lat1, 0.0))
        roof = _gml_polygon(_square(lon0, lat0, lon1, lat1, 8.0))
        return (
            f'<bldg:BuildingPart gml:id="{part_id}">'
            "<bldg:boundedBy><bldg:GroundSurface><bldg:lod2MultiSurface><gml:MultiSurface>"
            f"<gml:surfaceMember>{ground}</gml:surfaceMember>"
            "</gml:MultiSurface></bldg:lod2MultiSurface></bldg:GroundSurface></bldg:boundedBy>"
            "<bldg:lod2Solid><gml:Solid><gml:exterior><gml:CompositeSurface><gml:surfaceMember>"
            f"{roof}</gml:surfaceMember></gml:CompositeSurface></gml:exterior></gml:Solid></bldg:lod2Solid>"
            "</bldg:BuildingPart>"
        )

    return (
        f'<bldg:Building gml:id="{identifier}">'
        f"<bldg:consistsOfBuildingPart>{part('p1', 14.450, 50.050, 14.451, 50.051)}"
        "</bldg:consistsOfBuildingPart>"
        f"<bldg:consistsOfBuildingPart>{part('p2', 14.451, 50.050, 14.452, 50.051)}"
        "</bldg:consistsOfBuildingPart>"
        "</bldg:Building>"
    )


def test_citygml_2_0_loads_measured_height_and_parts_with_lod2_only(tmp_path):
    body = _member(_lod0_building("A", 14.400, 50.000, 14.401, 50.001, "12.5")) + _member(
        _parted_building("B")
    )
    path = tmp_path / "city.gml"
    path.write_text(_citygml(body), encoding="utf-8")
    features = _by_key(_import(path))
    assert sorted(features) == ["A", "B"]
    assert features["A"].attributes["height"] == pytest.approx(12.5)
    assert features["B"].attributes["height"] == pytest.approx(8.0, abs=1e-9)
    _assert_bounds_match(features["B"], _corners(14.450, 50.050, 14.452, 50.051))
    # the two parts' footprints, adjacent, cover the union of their two squares
    assert _area(features["B"]) == pytest.approx(
        _quad_area(14.450, 50.050, 14.451, 50.051) + _quad_area(14.451, 50.050, 14.452, 50.051), rel=1e-6
    )


def test_citygml_measured_height_in_feet_is_converted_and_an_unknown_unit_falls_back_to_the_z_range(tmp_path):
    feet = _lod0_building("F", 14.400, 50.000, 14.401, 50.001, "40")
    feet = feet.replace('uom="m"', 'uom="ft"')
    unknown = _parted_building("U").replace(
        'gml:id="U">', 'gml:id="U"><bldg:measuredHeight uom="yd">3</bldg:measuredHeight>', 1
    )
    path = tmp_path / "units.gml"
    path.write_text(_citygml(_member(feet) + _member(unknown)), encoding="utf-8")
    outcome = _import(path)
    features = _by_key(outcome)
    assert features["F"].attributes["height"] == pytest.approx(40 * 0.3048)
    assert features["U"].attributes["height"] == pytest.approx(8.0)
    assert any("'yd'" in warning for warning in outcome.warnings)


def test_citygml_with_a_doctype_is_refused_cleanly(tmp_path):
    xml = _citygml(_member(_lod0_building("A", 14.4, 50.0, 14.401, 50.001, "5")))
    xml = xml.replace("<core:CityModel", '<!DOCTYPE core:CityModel [<!ENTITY e "x">]>\n<core:CityModel', 1)
    path = tmp_path / "dtd.gml"
    path.write_text(xml, encoding="utf-8")
    with pytest.raises(ValueError, match="has a DTD, which is refused"):
        CityGmlReader().inspect(path)


def test_citygml_building_id_at_the_key_limit_is_kept_and_one_over_is_skipped_with_its_reason(tmp_path):
    kept, refused = "a" * 256, "b" * 257
    body = _member(_lod0_building(kept, 14.400, 50.000, 14.401, 50.001, "5")) + _member(
        _lod0_building(refused, 14.402, 50.000, 14.403, 50.001, "6")
    )
    path = tmp_path / "long.gml"
    path.write_text(_citygml(body), encoding="utf-8")
    outcome = _import(path)
    assert sorted(_by_key(outcome)) == [kept]
    reason = "1 building(s) skipped: building gml:id of more than 256 characters; the building is skipped"
    assert reason in outcome.warnings


def test_citygml_declared_crs_is_honoured_and_its_absence_is_refused_without_a_setting(tmp_path):
    body = _member(_lod0_building("A", 14.410, 50.010, 14.411, 50.011, "6"))
    path = tmp_path / "srs.gml"
    path.write_text(_citygml(body), encoding="utf-8")
    report = CityGmlReader().inspect(path)
    assert report.declared_crs == "EPSG:4326"
    feature = _by_key(_import(path))["A"]
    _assert_bounds_match(feature, _corners(14.410, 50.010, 14.411, 50.011))

    bare = tmp_path / "nosrs.gml"
    bare.write_text(_citygml(body, srs=None), encoding="utf-8")
    assert CityGmlReader().inspect(bare).declared_crs is None
    with pytest.raises(CrsRequired):
        _import(bare)


def test_citygml_nested_deeper_than_the_limit_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(citygml_module, "MAX_DEPTH", 8)
    wrapped = "<bldg:Building gml:id='D'>" + "<gml:x>" * 10 + "</gml:x>" * 10 + "</bldg:Building>"
    path = tmp_path / "deep.gml"
    path.write_text(_citygml(_member(wrapped)), encoding="utf-8")
    with pytest.raises(ValueError, match="nests deeper than the limit MAX_DEPTH"):
        CityGmlReader().inspect(path)


def test_citygml_sniffs_its_model_and_leaves_other_xml_alone(tmp_path):
    gml = tmp_path / "a.gml"
    gml.write_text(_citygml(_member(_lod0_building("A", 14.4, 50.0, 14.401, 50.001, "5"))), encoding="utf-8")
    other = tmp_path / "b.xml"
    other.write_text("<root><item/></root>", encoding="utf-8")
    assert CityGmlReader().sniff(gml)
    assert not CityGmlReader().sniff(other)


def test_the_citygml_reader_reads_buildings_only_and_is_registered():
    reader = CityGmlReader()
    assert reader.kinds == frozenset({SourceKind.BUILDINGS})
    assert reader.attribute_scheme == "none"
    assert {r.format_id for r in registry.readers()} >= {"cityjson", "citygml"}


# --- T-151 B fix round 1 (the review decisions S1-S9, the nits and the missing tests)
# ----------------------------------------------------------------------------------------------------


def _add_ring(vertices: list[list[int]], points: list[tuple[float, float]], z: float) -> list[int]:
    indices = []
    for lon, lat in points:
        vertices.append(_quantise(lon, lat, z))
        indices.append(len(vertices) - 1)
    return indices


L_SHAPE = [
    (14.400, 50.000),
    (14.4015, 50.000),
    (14.4015, 50.0005),
    (14.4005, 50.0005),
    (14.4005, 50.0015),
    (14.400, 50.0015),
]
SQUARE = [(14.400, 50.000), (14.401, 50.000), (14.401, 50.001), (14.400, 50.001)]


def _projected_area(points: list[tuple[float, float]]) -> float:
    transformer = Transformer.from_crs("EPSG:4326", PROJECT, always_xy=True)
    xs, ys = transformer.transform([p[0] for p in points], [p[1] for p in points])
    return float(shapely.Polygon(np.column_stack([xs, ys])).area)


def _lod0_object(vertices: list[list[int]], rings: list[list[tuple[float, float]]], lod: Any = 0) -> dict:
    surfaces = [[_add_ring(vertices, ring, 0.0)] for ring in rings]
    return {"type": "Building", "geometry": [{"type": "MultiSurface", "lod": lod, "boundaries": surfaces}]}


def _document(objects: dict[str, Any], vertices: list[list[int]], **extra: Any) -> dict[str, Any]:
    return _cityjson(objects, vertices, **extra)


def _write_document(tmp_path: Path, name: str, document: dict[str, Any]) -> Path:
    return _write(tmp_path / name, document)


def test_cityjson_per_feature_vertex_limit_is_checked_before_any_footprint_is_built(tmp_path, monkeypatch):
    vertices: list[list[int]] = []
    big = [(14.400 + k * 1e-5, 50.0 + (k % 2) * 1e-5) for k in range(12)]
    objects = {"big": _lod0_object(vertices, [big])}
    path = _write_document(tmp_path, "limit.json", _document(objects, vertices))

    def no_footprint(*_args, **_kwargs):
        raise AssertionError("a footprint was built before the limit was checked")

    monkeypatch.setattr(domain_context, "MAX_FEATURE_VERTICES", 10)
    monkeypatch.setattr(cityjson_module, "footprint_geometry", no_footprint)
    with pytest.raises(
        ValueError, match=r"a feature has 12 vertices, more than the limit MAX_FEATURE_VERTICES"
    ):
        CityJsonReader().inspect(path)


def test_cityjson_whole_file_vertex_limit_refuses_before_any_building(tmp_path, monkeypatch):
    vertices = [_quantise(14.400, 50.000, 0.0)] * 4
    path = _write_document(tmp_path, "many.json", _document({}, vertices))
    monkeypatch.setattr(domain_context, "MAX_VERTICES", 3)
    with pytest.raises(ValueError, match="the source has 4 vertices, more than the limit MAX_VERTICES = 3"):
        CityJsonReader().inspect(path)


def test_cityjson_totals_are_checked_as_the_footprints_are_added(tmp_path, monkeypatch):
    vertices: list[list[int]] = []
    objects = {
        "a": _lod0_object(vertices, [SQUARE]),
        "b": {
            "type": "Building",
            "geometry": [{"type": "MultiSurface", "lod": 0, "boundaries": [[[0, 1, 2, 3]]]}],
        },
    }
    path = _write_document(tmp_path, "totals.json", _document(objects, vertices))  # 4 vertices in the file
    monkeypatch.setattr(domain_context, "MAX_VERTICES", 6)
    with pytest.raises(ValueError, match="more than the limit MAX_VERTICES = 6"):
        CityJsonReader().inspect(path)


def test_cityjson_footprint_over_its_part_cap_is_skipped_and_counted(tmp_path, monkeypatch):
    vertices: list[list[int]] = []
    apart = [(14.402, 50.000), (14.403, 50.000), (14.403, 50.001), (14.402, 50.001)]
    two = {
        "type": "Building",
        "geometry": [
            {
                "type": "MultiSurface",
                "lod": 0,
                "boundaries": [[_add_ring(vertices, SQUARE, 0.0)], [_add_ring(vertices, apart, 0.0)]],
            }
        ],
    }
    objects = {"two": two, "ok": _lod0_object(vertices, [SQUARE])}
    path = _write_document(tmp_path, "cap.json", _document(objects, vertices))
    monkeypatch.setattr(context_mesh, "MAX_FOOTPRINT_PARTS", 1)
    report = CityJsonReader().inspect(path)
    assert any(
        "a building has a footprint of more than MAX_FOOTPRINT_PARTS = 1 polygons" in w
        for w in report.warnings
    )
    assert sorted(_by_key(_import(path))) == ["ok"]


def test_the_footprint_part_cap_and_the_triangulation_limit_are_pinned():
    assert context_mesh.MAX_FOOTPRINT_PARTS == 700
    assert context_mesh.MAX_TRIANGULATE_VERTICES == 3_000
    assert domain_context.MAX_FEATURE_VERTICES == 100_000
    assert domain_context.MAX_VERTICES == 5_000_000
    assert domain_context.MAX_FEATURES == 250_000
    assert cityjson_module.MAX_CITYJSON_BYTES == 1 << 30
    assert citygml_module.MAX_CITYGML_BYTES == 1 << 30
    assert cityjson_module.MAX_NESTING == 64
    assert citygml_module.MAX_DEPTH == 64


def test_cityjson_thread_parse_refuses_past_its_deadline_with_the_process_message(tmp_path, monkeypatch):
    vertices: list[list[int]] = []
    path = _write_document(
        tmp_path, "slow.json", _document({"a": _lod0_object(vertices, [SQUARE])}, vertices)
    )
    monkeypatch.setattr(jobs, "PARSE_DEADLINE_S", -1.0)
    with pytest.raises(ValueError, match=r"'slow\.json' took longer than -1 s to read"):
        CityJsonReader().inspect(path)


def test_citygml_thread_parse_refuses_past_its_deadline_between_buildings(tmp_path, monkeypatch):
    path = tmp_path / "slow.gml"
    path.write_text(_citygml(_member(_lod0_building("A", 14.4, 50.0, 14.401, 50.001, "5"))), encoding="utf-8")
    monkeypatch.setattr(jobs, "PARSE_DEADLINE_S", -1.0)
    with pytest.raises(ValueError, match=r"'slow\.gml' took longer than -1 s to read"):
        CityGmlReader().inspect(path)


def test_citygml_deadline_is_checked_every_ten_thousand_events(tmp_path, monkeypatch):
    filler = "<gml:x/>" * 6000  # 12 000 events, and no building at all
    path = tmp_path / "events.gml"
    path.write_text(_citygml(filler), encoding="utf-8")
    monkeypatch.setattr(jobs, "PARSE_DEADLINE_S", -1.0)
    with pytest.raises(ValueError, match="took longer than"):
        CityGmlReader().inspect(path)


def test_citygml_vertex_budget_refuses_a_building_while_it_is_read(tmp_path, monkeypatch):
    points = [(14.400 + k * 1e-5, 50.0 + (k % 2) * 1e-5, 0.0) for k in range(12)]
    body = _member(
        '<bldg:Building gml:id="W"><bldg:lod0FootPrint><gml:MultiSurface><gml:surfaceMember>'
        f"{_gml_polygon(points)}</gml:surfaceMember></gml:MultiSurface></bldg:lod0FootPrint></bldg:Building>"
    )
    path = tmp_path / "budget.gml"
    path.write_text(_citygml(body), encoding="utf-8")

    def no_footprint(*_args, **_kwargs):
        raise AssertionError("a footprint was built for a building over the vertex limit")

    monkeypatch.setattr(domain_context, "MAX_FEATURE_VERTICES", 10)
    monkeypatch.setattr(citygml_module, "footprint_geometry", no_footprint)
    with pytest.raises(
        ValueError, match="a feature has 12 vertices, more than the limit MAX_FEATURE_VERTICES"
    ):
        CityGmlReader().inspect(path)


def test_the_citygml_byte_cap_is_checked_before_the_parse(tmp_path, monkeypatch):
    path = tmp_path / "cap.gml"
    path.write_text(_citygml(_member(_lod0_building("A", 14.4, 50.0, 14.401, 50.001, "5"))), encoding="utf-8")
    monkeypatch.setattr(citygml_module, "MAX_CITYGML_BYTES", 10)
    with pytest.raises(ValueError, match="more than the limit of 10 bytes"):
        CityGmlReader().inspect(path)


def test_the_cityjson_byte_cap_is_checked_before_a_child_starts(tmp_path, monkeypatch):
    vertices: list[list[int]] = []
    path = _write_document(tmp_path, "cap.json", _document({"a": _lod0_object(vertices, [SQUARE])}, vertices))
    monkeypatch.setattr(cityjson_module, "MAX_CITYJSON_BYTES", 10)
    with pytest.raises(ValueError, match="more than the limit of 10 bytes"):
        CityJsonReader().inspect(path)


def test_cityjson_ring_with_two_vertices_skips_its_polygon_not_the_file(tmp_path):
    vertices: list[list[int]] = []
    flat = _add_ring(vertices, [(14.400, 50.000), (14.401, 50.000), (14.400, 50.000)], 0.0)
    hole = _add_ring(
        vertices, [(14.4002, 50.0002), (14.4008, 50.0002), (14.4008, 50.0008), (14.4002, 50.0008)], 0.0
    )
    degenerate = {
        "type": "Building",
        "geometry": [{"type": "MultiSurface", "lod": 0, "boundaries": [[flat, hole]]}],
    }
    objects = {"deg": degenerate, "ok": _lod0_object(vertices, [SQUARE])}
    path = _write_document(tmp_path, "deg.json", _document(objects, vertices))
    report = CityJsonReader().inspect(path)
    assert any("'deg.json'" in w and "with a degenerate ring are skipped" in w for w in report.warnings)
    features = _by_key(_import(path))
    assert sorted(features) == ["ok"]  # the hole is not promoted to the footprint


def test_cityjson_degenerate_hole_is_dropped_and_the_building_kept(tmp_path):
    vertices: list[list[int]] = []
    hole = _add_ring(vertices, [(14.4002, 50.0002), (14.4003, 50.0002)], 0.0)
    exterior = _add_ring(vertices, SQUARE, 0.0)
    objects = {
        "holed": {
            "type": "Building",
            "geometry": [{"type": "MultiSurface", "lod": 0, "boundaries": [[exterior, hole]]}],
        }
    }
    path = _write_document(tmp_path, "hole.json", _document(objects, vertices))
    feature = _by_key(_import(path))["holed"]
    assert _area(feature) == pytest.approx(_quad_area(14.400, 50.000, 14.401, 50.001), rel=1e-6)


def test_cityjson_lod0_wins_over_ground_surface_and_an_l_ground_is_not_its_convex_outline(tmp_path):
    vertices: list[list[int]] = []
    ground = _add_ring(vertices, L_SHAPE, 0.0)
    roof = _add_ring(vertices, SQUARE, 8.0)
    solid = {
        "type": "Solid",
        "lod": 2,
        "boundaries": [[[ground], [roof]]],
        "semantics": {"surfaces": [{"type": "GroundSurface"}, {"type": "RoofSurface"}], "values": [[0, 1]]},
    }
    lod0_square = _lod0_object(vertices, [SQUARE])
    objects = {
        "ground_only": {"type": "Building", "geometry": [solid]},
        "lod0_and_ground": {"type": "Building", "geometry": [lod0_square["geometry"][0], solid]},
    }
    path = _write_document(tmp_path, "ground.json", _document(objects, vertices))
    features = _by_key(_import(path))
    assert _area(features["ground_only"]) == pytest.approx(_projected_area(L_SHAPE), rel=1e-6)
    assert _area(features["lod0_and_ground"]) == pytest.approx(_projected_area(SQUARE), rel=1e-6)


@pytest.mark.parametrize("lod", [0, 0.0, "0"])
def test_cityjson_lod0_is_read_whatever_its_spelling(tmp_path, lod):
    vertices: list[list[int]] = []
    path = _write_document(
        tmp_path, "lod.json", _document({"L": _lod0_object(vertices, [L_SHAPE], lod=lod)}, vertices)
    )
    assert _area(_by_key(_import(path))["L"]) == pytest.approx(_projected_area(L_SHAPE), rel=1e-6)


def test_cityjson_negative_vertex_index_is_skipped_and_counted(tmp_path):
    vertices: list[list[int]] = []
    ok = _lod0_object(vertices, [SQUARE])
    bad_ring = [-1, *_add_ring(vertices, [(14.402, 50.000), (14.403, 50.000), (14.403, 50.001)], 0.0)]
    objects = {
        "ok": ok,
        "neg": {
            "type": "Building",
            "geometry": [{"type": "MultiSurface", "lod": 0, "boundaries": [[bad_ring]]}],
        },
    }
    path = _write_document(tmp_path, "neg.json", _document(objects, vertices))
    report = CityJsonReader().inspect(path)
    assert any("refers to a vertex the file lacks" in w for w in report.warnings)
    assert sorted(_by_key(_import(path))) == ["ok"]


def test_cityjson_malformed_semantics_values_take_the_convex_fallback_and_are_counted(tmp_path):
    solid = _solid_lod1()
    solid["semantics"] = {"surfaces": solid["semantics"]["surfaces"], "values": 5}
    objects = {"bad_semantics": {"type": "Building", "geometry": [solid]}}
    path = _write_document(tmp_path, "sem.json", _document(objects, _two_buildings_document()["vertices"]))
    report = CityJsonReader().inspect(path)
    assert any("have neither LOD0 nor GroundSurface geometry" in w for w in report.warnings)
    assert sorted(_by_key(_import(path))) == ["bad_semantics"]


def test_cityjson_nesting_past_the_limit_is_refused(tmp_path):
    deep: Any = []
    for _ in range(70):
        deep = [deep]
    document = _document({}, [], extra=deep)
    path = _write_document(tmp_path, "nested.json", document)
    with pytest.raises(ValueError, match="nested deeper than 64 levels"):
        CityJsonReader().inspect(path)


@pytest.mark.parametrize(
    "version, accepted",
    [("1.1.3", True), ("2.0", True), ("2.0.1", True), ("2.1.0", False), ("3.0", False)],
)
def test_cityjson_versions_within_one_to_two_are_read_with_any_patch(tmp_path, version, accepted):
    vertices: list[list[int]] = []
    document = _document({"a": _lod0_object(vertices, [SQUARE])}, vertices)
    document["version"] = version
    path = _write_document(tmp_path, "version.json", document)
    if accepted:
        assert sorted(_by_key(_import(path))) == ["a"]
    else:
        with pytest.raises(ValueError, match="only versions 1.0 to 2.0 are read"):
            CityJsonReader().inspect(path)


@pytest.mark.parametrize(
    "reference",
    [
        "https://www.opengis.net/def/crs/EPSG/0/4326",
        "urn:ogc:def:crs:EPSG::4326",
        "urn:ogc:def:crs:EPSG:6.12:4326",
        "urn:ogc:def:crs,crs:EPSG::4326,crs:EPSG::5783",
        "EPSG:4326+5773",
    ],
)
def test_cityjson_srs_name_forms_give_their_horizontal_epsg_code(tmp_path, reference):
    vertices: list[list[int]] = []
    document = _document({"a": _lod0_object(vertices, [SQUARE])}, vertices, crs=None)
    document["metadata"]["referenceSystem"] = reference
    path = _write_document(tmp_path, "forms.json", document)
    assert CityJsonReader().inspect(path).declared_crs == "EPSG:4326"


def _citygml_with_srs(names: list[str]) -> str:
    extra = "".join(f'<gml:Envelope srsName="{name}" srsDimension="3"/>' for name in names[1:])
    body = _member(_lod0_building("A", 14.4, 50.0, 14.401, 50.001, "5"))
    return _citygml(body, srs=names[0], head=extra)


@pytest.mark.parametrize(
    "name",
    [
        "urn:ogc:def:crs:EPSG::4326",
        "urn:ogc:def:crs:EPSG:6.12:4326",
        "http://www.opengis.net/def/crs/EPSG/0/4326",
        "urn:ogc:def:crs,crs:EPSG::4326,crs:EPSG::5783",
        "EPSG:4326",
    ],
)
def test_citygml_srs_name_forms_give_their_horizontal_epsg_code(tmp_path, name):
    path = tmp_path / "forms.gml"
    path.write_text(_citygml_with_srs([name]), encoding="utf-8")
    assert CityGmlReader().inspect(path).declared_crs == "EPSG:4326"


def test_citygml_two_spellings_of_one_code_are_one_crs_and_two_codes_are_refused(tmp_path):
    same = tmp_path / "same.gml"
    same.write_text(_citygml_with_srs(["EPSG:4326", "urn:ogc:def:crs:EPSG::4326"]), encoding="utf-8")
    assert CityGmlReader().inspect(same).declared_crs == "EPSG:4326"
    two = tmp_path / "two.gml"
    two.write_text(_citygml_with_srs(["EPSG:4326", "EPSG:5514"]), encoding="utf-8")
    report = CityGmlReader().inspect(two)
    assert report.declared_crs is None
    assert any("more than one coordinate reference system" in w for w in report.warnings)


def _lat_first_polygon(lon0: float, lat0: float, lon1: float, lat1: float) -> str:
    coordinates = " ".join(
        f"{lat} {lon} 0.0" for lon, lat in [(lon0, lat0), (lon1, lat0), (lon1, lat1), (lon0, lat1)]
    )
    return (
        "<gml:Polygon><gml:exterior><gml:LinearRing>"
        f'<gml:posList srsDimension="3">{coordinates}</gml:posList>'
        "</gml:LinearRing></gml:exterior></gml:Polygon>"
    )


def _lod0_with_polygon(identifier: str, polygon: str) -> str:
    return (
        f'<bldg:Building gml:id="{identifier}"><bldg:measuredHeight uom="m">5</bldg:measuredHeight>'
        f"<bldg:lod0FootPrint><gml:MultiSurface><gml:surfaceMember>{polygon}</gml:surfaceMember>"
        "</gml:MultiSurface></bldg:lod0FootPrint></bldg:Building>"
    )


def test_citygml_authority_urn_with_a_north_first_crs_reads_latitude_first(tmp_path):
    body = _member(_lod0_with_polygon("N", _lat_first_polygon(14.400, 50.000, 14.401, 50.001)))
    path = tmp_path / "urn.gml"
    path.write_text(_citygml(body, srs="urn:ogc:def:crs:EPSG::4326"), encoding="utf-8")
    feature = _by_key(_import(path))["N"]
    _assert_bounds_match(feature, _corners(14.400, 50.000, 14.401, 50.001))


def test_citygml_legacy_epsg_form_reads_longitude_first(tmp_path):
    body = _member(_lod0_building("E", 14.400, 50.000, 14.401, 50.001, "5"))
    path = tmp_path / "legacy.gml"
    path.write_text(_citygml(body, srs="EPSG:4326"), encoding="utf-8")
    _assert_bounds_match(_by_key(_import(path))["E"], _corners(14.400, 50.000, 14.401, 50.001))


def test_an_explicit_coordinate_order_wins_over_the_file(tmp_path):
    body = _member(_lod0_with_polygon("N", _lat_first_polygon(14.400, 50.000, 14.401, 50.001)))
    path = tmp_path / "explicit.gml"
    path.write_text(_citygml(body, srs="urn:ogc:def:crs:EPSG::4326"), encoding="utf-8")
    settings = ImportSettings(horizontal_crs=None, coordinate_order="EN")
    outcome = run_import(path, SourceKind.BUILDINGS, settings, ProjectCRS(PROJECT), {})
    feature = _by_key(outcome)["N"]
    got = _bounds(feature)
    assert abs(got[0] - _corners(14.400, 50.000, 14.401, 50.001)[0]) > 1000.0


def _czech_box_in_northing_first(
    lon0: float, lat0: float, lon1: float, lat1: float
) -> list[tuple[float, float]]:
    transformer = Transformer.from_crs("EPSG:4326", PROJECT, always_xy=True)
    xs, ys = transformer.transform([lon0, lon1, lon1, lon0], [lat0, lat0, lat1, lat1])
    return [(float(y), float(x)) for x, y in zip(xs, ys, strict=True)]  # (N, E): the file's order


def test_citygml_area_of_use_warning_names_the_other_order_when_the_file_is_northing_first(tmp_path):
    points = _czech_box_in_northing_first(14.400, 50.000, 14.401, 50.001)
    coordinates = " ".join(f"{n} {e} 0.0" for n, e in points)
    polygon = (
        "<gml:Polygon><gml:exterior><gml:LinearRing>"
        f'<gml:posList srsDimension="3">{coordinates}</gml:posList>'
        "</gml:LinearRing></gml:exterior></gml:Polygon>"
    )
    path = tmp_path / "northing.gml"
    path.write_text(_citygml(_member(_lod0_with_polygon("N", polygon)), srs=PROJECT), encoding="utf-8")
    outcome = _import(path)
    assert any("choose the coordinate order NE in the import dialog" in w for w in outcome.warnings)


def test_cityjson_area_of_use_warning_names_the_other_order_when_the_file_is_northing_first(tmp_path):
    points = _czech_box_in_northing_first(14.400, 50.000, 14.401, 50.001)
    vertices = [[round(n / 0.001), round(e / 0.001), 0] for n, e in points]
    objects = {
        "N": {
            "type": "Building",
            "geometry": [{"type": "MultiSurface", "lod": 0, "boundaries": [[[0, 1, 2, 3]]]}],
        }
    }
    document = _document(objects, vertices, crs=None)
    document["transform"] = {"scale": [0.001, 0.001, 0.001], "translate": [0.0, 0.0, 0.0]}
    document["metadata"]["referenceSystem"] = "https://www.opengis.net/def/crs/EPSG/0/5514"
    path = _write_document(tmp_path, "northing.json", document)
    outcome = _import(path)
    assert any("choose the coordinate order NE in the import dialog" in w for w in outcome.warnings)


def test_an_easting_first_file_gets_no_area_of_use_warning(tmp_path):
    points = _czech_box_in_northing_first(14.400, 50.000, 14.401, 50.001)
    coordinates = " ".join(f"{e} {n} 0.0" for n, e in points)
    polygon = (
        "<gml:Polygon><gml:exterior><gml:LinearRing>"
        f'<gml:posList srsDimension="3">{coordinates}</gml:posList>'
        "</gml:LinearRing></gml:exterior></gml:Polygon>"
    )
    path = tmp_path / "easting.gml"
    path.write_text(_citygml(_member(_lod0_with_polygon("E", polygon)), srs=PROJECT), encoding="utf-8")
    assert not any("coordinate order" in w for w in _import(path).warnings)


def test_citygml_memory_stays_bounded_for_a_flat_file_of_empty_elements(tmp_path):
    path = tmp_path / "flat.gml"
    path.write_text(_citygml("<gml:x/>" * 300_000), encoding="utf-8")
    tracemalloc.start()
    try:
        citygml_module.parse_file(path)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 12 * 1024 * 1024


def test_citygml_malformed_number_skips_its_polygon_and_names_the_file(tmp_path):
    bad = (
        '<bldg:Building gml:id="B"><bldg:lod0FootPrint><gml:MultiSurface><gml:surfaceMember>'
        "<gml:Polygon><gml:exterior><gml:LinearRing>"
        '<gml:posList srsDimension="3">14.4 50.0 0 abc 50.0 0 14.401 50.001 0</gml:posList>'
        "</gml:LinearRing></gml:exterior></gml:Polygon>"
        "</gml:surfaceMember></gml:MultiSurface></bldg:lod0FootPrint></bldg:Building>"
    )
    body = _member(bad) + _member(_lod0_building("OK", 14.410, 50.010, 14.411, 50.011, "5"))
    path = tmp_path / "bad.gml"
    path.write_text(_citygml(body), encoding="utf-8")
    report = CityGmlReader().inspect(path)
    assert any("polygon(s) in 'bad.gml' with a malformed number were skipped" in w for w in report.warnings)
    assert sorted(_by_key(_import(path))) == ["OK"]


def test_citygml_degenerate_exterior_skips_its_polygon_and_never_promotes_a_hole(tmp_path):
    degenerate = (
        '<bldg:Building gml:id="D"><bldg:lod0FootPrint><gml:MultiSurface><gml:surfaceMember>'
        "<gml:Polygon><gml:exterior><gml:LinearRing>"
        '<gml:posList srsDimension="3">14.4 50.0 0 14.401 50.0 0 14.4 50.0 0</gml:posList>'
        "</gml:LinearRing></gml:exterior><gml:interior><gml:LinearRing>"
        f'<gml:posList srsDimension="3">'
        f"{' '.join(f'{x} {y} 0' for x, y, _ in _square(14.4002, 50.0002, 14.4008, 50.0008, 0.0)[:4])}"
        "</gml:posList>"
        "</gml:LinearRing></gml:interior></gml:Polygon>"
        "</gml:surfaceMember></gml:MultiSurface></bldg:lod0FootPrint></bldg:Building>"
    )
    body = _member(degenerate) + _member(_lod0_building("OK", 14.410, 50.010, 14.411, 50.011, "5"))
    path = tmp_path / "deg.gml"
    path.write_text(_citygml(body), encoding="utf-8")
    report = CityGmlReader().inspect(path)
    assert any("ring(s) in 'deg.gml' are degenerate" in w for w in report.warnings)
    assert sorted(_by_key(_import(path))) == ["OK"]


def test_citygml_degenerate_hole_is_dropped_and_the_building_kept(tmp_path):
    holed = (
        '<bldg:Building gml:id="H"><bldg:lod0FootPrint><gml:MultiSurface><gml:surfaceMember>'
        f"{_gml_polygon(_square(14.400, 50.000, 14.401, 50.001, 0.0))}"
        "</gml:surfaceMember></gml:MultiSurface></bldg:lod0FootPrint></bldg:Building>"
    )
    holed = holed.replace(
        "</gml:LinearRing></gml:exterior></gml:Polygon>",
        "</gml:LinearRing></gml:exterior><gml:interior><gml:LinearRing>"
        '<gml:posList srsDimension="3">14.4002 50.0002 0 14.4003 50.0002 0</gml:posList>'
        "</gml:LinearRing></gml:interior></gml:Polygon>",
    )
    path = tmp_path / "hole.gml"
    path.write_text(_citygml(_member(holed)), encoding="utf-8")
    feature = _by_key(_import(path))["H"]
    assert _area(feature) == pytest.approx(_quad_area(14.400, 50.000, 14.401, 50.001), rel=1e-6)


def test_a_geos_failure_skips_its_building_and_never_escapes(tmp_path, monkeypatch):
    vertices: list[list[int]] = []
    path = _write_document(
        tmp_path, "geos.json", _document({"a": _lod0_object(vertices, [SQUARE])}, vertices)
    )

    def refuse(*_args, **_kwargs):
        raise RuntimeError("GEOS refused the footprint")

    monkeypatch.setattr(cityjson_module, "footprint_geometry", refuse)
    report = CityJsonReader().inspect(path)
    assert any("has a footprint that GEOS could not build" in w for w in report.warnings)


def test_a_citygml_geos_failure_skips_its_building_and_never_escapes(tmp_path, monkeypatch):
    path = tmp_path / "geos.gml"
    path.write_text(_citygml(_member(_lod0_building("A", 14.4, 50.0, 14.401, 50.001, "5"))), encoding="utf-8")

    def refuse(*_args, **_kwargs):
        raise RuntimeError("GEOS refused the footprint")

    monkeypatch.setattr(citygml_module, "footprint_geometry", refuse)
    report = CityGmlReader().inspect(path)
    assert any("has a footprint that GEOS could not build" in w for w in report.warnings)


@pytest.mark.parametrize("unit", ["urn:ogc:def:uom:UCUM::m", "urn:adv:uom:m", "#m", "metre"])
def test_metre_spellings_are_read_as_metres(tmp_path, unit):
    body = _member(
        f'<bldg:Building gml:id="M"><bldg:measuredHeight uom="{unit}">7</bldg:measuredHeight>'
        "<bldg:lod0FootPrint><gml:MultiSurface><gml:surfaceMember>"
        f"{_gml_polygon(_square(14.4, 50.0, 14.401, 50.001, 0.0))}"
        "</gml:surfaceMember></gml:MultiSurface></bldg:lod0FootPrint></bldg:Building>"
    )
    path = tmp_path / "metres.gml"
    path.write_text(_citygml(body), encoding="utf-8")
    assert _by_key(_import(path))["M"].attributes["height"] == pytest.approx(7.0)


def test_an_unknown_unit_is_warned_once_per_file_not_once_per_building(tmp_path):
    buildings = "".join(
        _member(
            f'<bldg:Building gml:id="B{n}"><bldg:measuredHeight uom="urn:unknown:x">9</bldg:measuredHeight>'
            f"<bldg:lod0FootPrint><gml:MultiSurface><gml:surfaceMember>"
            f"{_gml_polygon(_square(14.4 + n * 0.001, 50.0, 14.4 + n * 0.001 + 0.0005, 50.0005, 0.0))}"
            "</gml:surfaceMember></gml:MultiSurface></bldg:lod0FootPrint></bldg:Building>"
        )
        for n in range(20)
    )
    path = tmp_path / "units.gml"
    path.write_text(_citygml(buildings), encoding="utf-8")
    report = CityGmlReader().inspect(path)
    matching = [w for w in report.warnings if "measuredHeight" in w]
    assert len(matching) == 1
    assert "20 measuredHeight(s)" in matching[0]


def test_a_ground_surface_given_by_href_gets_its_own_message(tmp_path):
    body = _member(
        '<bldg:Building gml:id="X"><bldg:boundedBy>'
        '<bldg:GroundSurface xmlns:xlink="http://www.w3.org/1999/xlink" '
        'xlink:href="#g1"/></bldg:boundedBy></bldg:Building>'
    )
    path = tmp_path / "href.gml"
    path.write_text(_citygml(body), encoding="utf-8")
    report = CityGmlReader().inspect(path)
    assert any("ground surfaces given by xlink:href are not resolved" in w for w in report.warnings)


def test_a_building_inside_a_building_is_kept_until_the_outer_one_closes(tmp_path):
    inner = _lod0_building("inner", 14.4005, 50.0005, 14.4008, 50.0008, "3")
    outer = (
        '<bldg:Building gml:id="outer"><bldg:measuredHeight uom="m">6</bldg:measuredHeight>'
        "<bldg:lod0FootPrint><gml:MultiSurface><gml:surfaceMember>"
        f"{_gml_polygon(_square(14.400, 50.000, 14.401, 50.001, 0.0))}"
        "</gml:surfaceMember></gml:MultiSurface></bldg:lod0FootPrint>"
        f"<bldg:consistsOfBuildingPart>{inner}</bldg:consistsOfBuildingPart></bldg:Building>"
    )
    path = tmp_path / "nested.gml"
    path.write_text(_citygml(_member(outer)), encoding="utf-8")
    features = _by_key(_import(path))
    assert sorted(features) == ["outer"]
    assert features["outer"].attributes["height"] == pytest.approx(6.0)


def _circle(count: int, radius: float) -> list[tuple[float, float]]:
    import math

    return [
        (14.4 + radius * math.cos(2 * math.pi * k / count), 50.0 + radius * math.sin(2 * math.pi * k / count))
        for k in range(count)
    ]


def _triangles(count: int) -> list[list[tuple[float, float]]]:
    return [
        [(14.4 + 2e-4 * k, 50.0), (14.4 + 2e-4 * k + 1e-4, 50.0), (14.4 + 2e-4 * k + 5e-5, 50.0 + 1e-4)]
        for k in range(count)
    ]


def _polygons_building_json(vertices: list[list[int]], polygons: list[list[tuple[float, float]]]) -> dict:
    boundaries = [[_add_ring(vertices, polygon, 0.0)] for polygon in polygons]
    return {"type": "Building", "geometry": [{"type": "MultiSurface", "lod": 0, "boundaries": boundaries}]}


def _polygons_building_gml(identifier: str, polygons: list[list[tuple[float, float]]]) -> str:
    surfaces = "".join(
        f"<gml:surfaceMember>{_gml_polygon([(lon, lat, 0.0) for lon, lat in polygon])}</gml:surfaceMember>"
        for polygon in polygons
    )
    return (
        f'<bldg:Building gml:id="{identifier}"><bldg:lod0FootPrint><gml:MultiSurface>{surfaces}'
        "</gml:MultiSurface></bldg:lod0FootPrint></bldg:Building>"
    )


@pytest.mark.parametrize(("count", "kept"), [(700, True), (701, False)])
def test_a_footprint_of_700_polygons_is_kept_and_701_skipped_in_cityjson(tmp_path, count, kept):
    vertices: list[list[int]] = []
    objects = {"parts": _polygons_building_json(vertices, _triangles(count))}
    path = _write_document(tmp_path, "parts.json", _document(objects, vertices))
    report = CityJsonReader().inspect(path)
    assert sorted(_by_key(_import(path))) == (["parts"] if kept else [])
    assert any("MAX_FOOTPRINT_PARTS = 700 polygons" in w for w in report.warnings) is (not kept)


@pytest.mark.parametrize(("count", "kept"), [(700, True), (701, False)])
def test_a_footprint_of_700_polygons_is_kept_and_701_skipped_in_citygml(tmp_path, count, kept):
    path = tmp_path / "parts.gml"
    path.write_text(_citygml(_member(_polygons_building_gml("P", _triangles(count)))), encoding="utf-8")
    report = CityGmlReader().inspect(path)
    assert sorted(_by_key(_import(path))) == (["P"] if kept else [])
    assert any("MAX_FOOTPRINT_PARTS = 700 polygons" in w for w in report.warnings) is (not kept)


def test_a_single_polygon_of_2900_vertices_is_kept_in_both_readers(tmp_path):
    vertices: list[list[int]] = []
    json_path = _write_document(
        tmp_path,
        "big.json",
        _document({"big": _polygons_building_json(vertices, [_circle(2900, 5e-4)])}, vertices),
    )
    assert sorted(_by_key(_import(json_path))) == ["big"]
    gml_path = tmp_path / "big.gml"
    gml_path.write_text(
        _citygml(_member(_polygons_building_gml("big", [_circle(2900, 5e-4)]))), encoding="utf-8"
    )
    assert sorted(_by_key(_import(gml_path))) == ["big"]


def test_a_footprint_over_the_triangulation_limit_is_skipped_in_both_readers(tmp_path):
    vertices: list[list[int]] = []
    json_path = _write_document(
        tmp_path,
        "over.json",
        _document({"over": _polygons_building_json(vertices, [_circle(3000, 5e-4)])}, vertices),
    )
    report = CityJsonReader().inspect(json_path)
    assert any("MAX_TRIANGULATE_VERTICES = 3000 coordinates" in w for w in report.warnings)
    assert sorted(_by_key(_import(json_path))) == []
    gml_path = tmp_path / "over.gml"
    gml_path.write_text(
        _citygml(_member(_polygons_building_gml("over", [_circle(3000, 5e-4)]))), encoding="utf-8"
    )
    report = CityGmlReader().inspect(gml_path)
    assert any("MAX_TRIANGULATE_VERTICES = 3000 coordinates" in w for w in report.warnings)
    assert sorted(_by_key(_import(gml_path))) == []


def test_citygml_footprint_over_its_part_cap_is_skipped_and_counted(tmp_path, monkeypatch):
    square = [(14.400, 50.000), (14.401, 50.000), (14.401, 50.001), (14.400, 50.001)]
    apart = [(14.402, 50.000), (14.403, 50.000), (14.403, 50.001), (14.402, 50.001)]
    body = _member(_polygons_building_gml("two", [square, apart])) + _member(
        _polygons_building_gml("ok", [square])
    )
    path = tmp_path / "cap.gml"
    path.write_text(_citygml(body), encoding="utf-8")
    monkeypatch.setattr(context_mesh, "MAX_FOOTPRINT_PARTS", 1)
    report = CityGmlReader().inspect(path)
    assert any(
        "building has a footprint of more than MAX_FOOTPRINT_PARTS = 1 polygons" in w for w in report.warnings
    )
    assert sorted(_by_key(_import(path))) == ["ok"]


def test_citygml_lod0_wins_over_a_differently_shaped_ground_surface(tmp_path):
    lod0 = _square(14.400, 50.000, 14.401, 50.001, 0.0)
    ground = _square(14.400, 50.000, 14.4005, 50.0005, 0.0)
    building = (
        '<bldg:Building gml:id="G"><bldg:lod0FootPrint><gml:MultiSurface><gml:surfaceMember>'
        f"{_gml_polygon(lod0)}</gml:surfaceMember></gml:MultiSurface></bldg:lod0FootPrint>"
        "<bldg:boundedBy><bldg:GroundSurface><bldg:lod2MultiSurface><gml:MultiSurface><gml:surfaceMember>"
        f"{_gml_polygon(ground)}</gml:surfaceMember></gml:MultiSurface></bldg:lod2MultiSurface>"
        "</bldg:GroundSurface></bldg:boundedBy></bldg:Building>"
    )
    path = tmp_path / "g5.gml"
    path.write_text(_citygml(_member(building)), encoding="utf-8")
    assert _area(_by_key(_import(path))["G"]) == pytest.approx(
        _quad_area(14.400, 50.000, 14.401, 50.001), rel=1e-6
    )


def test_citygml_totals_refuse_a_file_whose_buildings_together_pass_the_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(domain_context, "MAX_VERTICES", 9)
    square = [(14.400, 50.000), (14.401, 50.000), (14.401, 50.001), (14.400, 50.001)]
    body = "".join(_member(_polygons_building_gml(f"B{index}", [square])) for index in range(3))
    path = tmp_path / "totals.gml"
    path.write_text(_citygml(body), encoding="utf-8")
    with pytest.raises(ValueError, match="more than the limit MAX_VERTICES = 9"):
        CityGmlReader().inspect(path)


def test_a_pos_ring_over_the_vertex_limit_is_refused_not_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(domain_context, "MAX_FEATURE_VERTICES", 10)
    pos = "".join(f"<gml:pos>{14.4 + k * 1e-5} 50.0 0</gml:pos>" for k in range(12))
    building = (
        '<bldg:Building gml:id="pos"><bldg:lod0FootPrint><gml:MultiSurface><gml:surfaceMember>'
        f"<gml:Polygon><gml:exterior><gml:LinearRing>{pos}</gml:LinearRing></gml:exterior></gml:Polygon>"
        "</gml:surfaceMember></gml:MultiSurface></bldg:lod0FootPrint></bldg:Building>"
    )
    path = tmp_path / "pos.gml"
    path.write_text(_citygml(_member(building)), encoding="utf-8")
    with pytest.raises(
        ValueError, match="a feature has 11 vertices, more than the limit MAX_FEATURE_VERTICES = 10"
    ):
        CityGmlReader().inspect(path)


def test_cityjson_semantics_values_that_are_not_nested_lists_take_the_convex_fallback(tmp_path):
    solid = _solid_lod1()
    solid["semantics"] = {"surfaces": solid["semantics"]["surfaces"], "values": [0, 1]}
    objects = {"semvals": {"type": "Building", "geometry": [solid]}}
    path = _write_document(
        tmp_path, "semvals.json", _document(objects, _two_buildings_document()["vertices"])
    )
    report = CityJsonReader().inspect(path)
    assert any("have neither LOD0 nor GroundSurface geometry" in w for w in report.warnings)
    assert sorted(_by_key(_import(path))) == ["semvals"]


def test_a_ground_surface_whose_href_is_on_a_descendant_gets_the_reference_message(tmp_path):
    body = _member(
        '<bldg:Building gml:id="X"><bldg:boundedBy><bldg:GroundSurface>'
        "<bldg:lod2MultiSurface><gml:MultiSurface>"
        '<gml:surfaceMember xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="#poly1"/>'
        "</gml:MultiSurface></bldg:lod2MultiSurface></bldg:GroundSurface></bldg:boundedBy></bldg:Building>"
    )
    path = tmp_path / "descendant.gml"
    path.write_text(_citygml(body), encoding="utf-8")
    report = CityGmlReader().inspect(path)
    assert any("ground surfaces given by xlink:href are not resolved" in w for w in report.warnings)
    assert not any("neither a lod0FootPrint nor a GroundSurface" in w for w in report.warnings)


def test_nested_lod_elements_count_a_degenerate_polygon_once(tmp_path):
    flat = (
        "<gml:Polygon><gml:exterior><gml:LinearRing>"
        '<gml:posList srsDimension="3">14.4 50.0 0 14.401 50.0 0</gml:posList>'
        "</gml:LinearRing></gml:exterior></gml:Polygon>"
    )
    nested = flat
    for _ in range(40):
        nested = f"<bldg:lod2MultiSurface>{nested}</bldg:lod2MultiSurface>"
    path = tmp_path / "nested.gml"
    path.write_text(
        _citygml(_member(f'<bldg:Building gml:id="N">{nested}</bldg:Building>')), encoding="utf-8"
    )
    report = CityGmlReader().inspect(path)
    assert any("1 ring(s) in 'nested.gml' are degenerate" in w for w in report.warnings)


def test_a_krovak_file_declared_by_urn_is_read_north_first(tmp_path):
    from coypu_builder.io.vector.packed import north_first

    assert north_first("EPSG:5513") is True
    path = tmp_path / "krovak.gml"
    building = _member(_lod0_building("K", 14.4, 50.0, 14.401, 50.001, "5"))
    path.write_text(_citygml(building, srs="urn:ogc:def:crs:EPSG::5513"), encoding="utf-8")
    assert citygml_module.parse_file(path).axis_order == "NE"


def test_coordinates_outside_both_orders_give_no_area_of_use_warning(tmp_path):
    far = [(1.0e6, 1.0e6), (1.0e6 + 100.0, 1.0e6), (1.0e6 + 100.0, 1.0e6 + 100.0), (1.0e6, 1.0e6 + 100.0)]
    coordinates = " ".join(f"{n} {e} 0.0" for n, e in far)
    polygon = (
        "<gml:Polygon><gml:exterior><gml:LinearRing>"
        f'<gml:posList srsDimension="3">{coordinates}</gml:posList>'
        "</gml:LinearRing></gml:exterior></gml:Polygon>"
    )
    path = tmp_path / "far.gml"
    path.write_text(_citygml(_member(_lod0_with_polygon("F", polygon)), srs=PROJECT), encoding="utf-8")
    assert not any("coordinate order" in w for w in _import(path).warnings)


def test_bare_buildings_each_after_a_sibling_element_are_all_read(tmp_path):
    """Six Buildings, each following a `<gml:x/>` sibling with no cityObjectMember. Every Building is read:
    the clearing of the parent's children (T-151 B, S6) never drops a Building that has not been read yet."""
    squares = [
        [(14.400 + i * 0.001, 50.000), (14.400 + i * 0.001 + 5e-4, 50.000), (14.400 + i * 0.001, 50.001)]
        for i in range(6)
    ]
    body = "".join("<gml:x/>" + _polygons_building_gml(f"B{i}", [squares[i]]) for i in range(6))
    path = tmp_path / "bare.gml"
    path.write_text(_citygml(body), encoding="utf-8")
    assert sorted(_by_key(_import(path))) == [f"B{i}" for i in range(6)]


def test_an_easting_first_file_under_a_north_first_urn_names_the_order_en(tmp_path):
    lon_lat = [(14.400, 50.000), (14.401, 50.000), (14.401, 50.001), (14.400, 50.001)]
    coordinates = " ".join(f"{lon} {lat} 0.0" for lon, lat in lon_lat)
    polygon = (
        "<gml:Polygon><gml:exterior><gml:LinearRing>"
        f'<gml:posList srsDimension="3">{coordinates}</gml:posList>'
        "</gml:LinearRing></gml:exterior></gml:Polygon>"
    )
    path = tmp_path / "urn.gml"
    path.write_text(
        _citygml(_member(_lod0_with_polygon("U", polygon)), srs="urn:ogc:def:crs:EPSG::4258"),
        encoding="utf-8",
    )
    warnings = _import(path).warnings
    assert any("read as NE, and inside it read as EN; choose the coordinate order EN" in w for w in warnings)


def test_a_north_first_file_under_a_north_first_urn_has_an_east_first_inspect_extent(tmp_path):
    lat_lon = [(50.000, 14.400), (50.000, 14.401), (50.001, 14.401), (50.001, 14.400)]
    coordinates = " ".join(f"{lat} {lon} 0.0" for lat, lon in lat_lon)
    polygon = (
        "<gml:Polygon><gml:exterior><gml:LinearRing>"
        f'<gml:posList srsDimension="3">{coordinates}</gml:posList>'
        "</gml:LinearRing></gml:exterior></gml:Polygon>"
    )
    path = tmp_path / "north_first.gml"
    path.write_text(
        _citygml(_member(_lod0_with_polygon("N", polygon)), srs="urn:ogc:def:crs:EPSG::4258"),
        encoding="utf-8",
    )
    report = CityGmlReader().inspect(path)
    assert report.extent == pytest.approx((14.400, 50.000, 14.401, 50.001))

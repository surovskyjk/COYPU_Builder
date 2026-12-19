"""T-150, Part B: the Shapefile and OSM XML readers, their registration in the project store, and the refusals
of untrusted input.

Every file is written by the test: the coordinates are invented, and no real OpenStreetMap, ZABAGED or other
data is used. The OSM document is built from strings, the shapefiles with pyshp.
"""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shapefile
from pyproj import Transformer

from coypu_document import store as project_store
from coypu_io_gis.sources import registry
from coypu_io_gis.sources.runner import CrsRequired, inspect_source, run_import
from coypu_io_gis.vector import osm_xml as osm_module
from coypu_io_gis.vector import register_vector_readers
from coypu_io_gis.vector import shapefile as shapefile_reader_module
from coypu_io_gis.vector.osm_xml import OsmXmlReader
from coypu_io_gis.vector.shapefile import ShapefileReader
from coypu_kernel.crs import ProjectCRS
from coypu_model import context
from coypu_model.context import GeometryType
from coypu_model.sources import ImportSettings, SourceKind
from coypu_protocol.messages import MessageRef

WGS84_PRJ = (
    'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563]],'
    'PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]]'
)
# ESRI's rings: an exterior runs clockwise, a hole counter-clockwise.
OUTER_CW = [(14.40, 50.05), (14.40, 50.09), (14.44, 50.09), (14.44, 50.05), (14.40, 50.05)]
HOLE_CCW = [(14.41, 50.06), (14.42, 50.06), (14.42, 50.07), (14.41, 50.07), (14.41, 50.06)]


@pytest.fixture(autouse=True)
def vector_readers(monkeypatch):
    """Each test has its own registry, with the vector readers on it."""
    monkeypatch.setattr(registry, "_READERS", {})
    register_vector_readers()


@pytest.fixture
def stores(monkeypatch, tmp_path):
    """Working stores and provider caches go to a temporary folder, never to the user's cache."""
    monkeypatch.setattr(project_store, "stores_root", lambda: tmp_path / "stores")
    monkeypatch.setattr("coypu_document.locations.providers_cache_root", lambda: tmp_path / "provider-cache")
    yield
    project_store.drain_deletions(10)


def _import(path: Path, kind: SourceKind = SourceKind.BUILDINGS, crs: str | None = "EPSG:4326", **extra):
    settings = ImportSettings(horizontal_crs=crs)
    return run_import(path, kind, settings, ProjectCRS("EPSG:5514"), {}, **extra)


def _by_key(outcome) -> dict[str, Any]:
    return {record.key: outcome.payloads[record.id] for record in outcome.dataset.objects}


def _finish(writer: shapefile.Writer, folder: Path, name: str, *, prj: bool = True, cpg: str | None = None):
    """Close a pyshp writer, then write the companions the test asks for, and no others."""
    writer.close()
    stem = folder / name
    if prj:
        stem.with_suffix(".prj").write_text(WGS84_PRJ, encoding="ascii")
    if cpg is None:
        stem.with_suffix(".cpg").unlink(missing_ok=True)
    else:
        stem.with_suffix(".cpg").write_text(cpg, encoding="ascii")
    return stem.with_suffix(".shp")


def _polygon_shapefile(folder: Path, name: str = "areas", *, prj: bool = True) -> Path:
    writer = shapefile.Writer(str(folder / name), shapeType=shapefile.POLYGON)
    writer.field("name", "C", size=40)
    writer.poly([OUTER_CW, HOLE_CCW])
    writer.record("plot")
    writer.null()
    writer.record("empty")
    writer.poly([[(14.50, 50.10), (14.51, 50.10), (14.51, 50.11), (14.50, 50.11), (14.50, 50.10)]])
    writer.record("square")
    return _finish(writer, folder, name, prj=prj)


# --- Shapefile: records, keys and the .prj ------------------------------------------------------------------


def test_shapefile_with_prj_loads_with_record_keys_and_its_declared_crs(tmp_path):
    path = _polygon_shapefile(tmp_path)
    outcome = _import(path, crs=None)  # the .prj declares the CRS, so no setting is needed
    assert outcome.dataset.declared_crs == "EPSG:4326"
    features = _by_key(outcome)
    assert sorted(features) == ["record:0", "record:2"]  # record 1 is a null shape
    assert features["record:0"].geometry is GeometryType.POLYGON
    assert list(features["record:0"].parts) == [0, 4]  # the exterior and its hole
    assert list(features["record:0"].polygons) == [0]
    assert any("1 null shape(s) skipped" in warning for warning in outcome.warnings)


def test_the_declared_crs_comes_from_the_prj_and_its_coordinates_land_within_a_centimetre(tmp_path):
    path = _polygon_shapefile(tmp_path)
    features = _by_key(_import(path, crs=None))
    expected = np.column_stack(
        Transformer.from_crs(4326, 5514, always_xy=True).transform(
            np.array([p[0] for p in OUTER_CW]), np.array([p[1] for p in OUTER_CW])
        )
    )
    got = features["record:0"].coords[: len(OUTER_CW) - 1]
    assert np.max(np.abs(got - expected[:-1])) < 0.01


def test_without_a_prj_no_crs_is_declared_and_the_import_is_refused_without_a_setting(tmp_path):
    path = _polygon_shapefile(tmp_path, prj=False)
    report = inspect_source([path], None, SourceKind.BUILDINGS)[1]
    assert report.declared_crs is None
    assert any(ref.key == "import.no_crs" for ref in report.warning_refs)
    with pytest.raises(CrsRequired):
        _import(path, crs=None)


def test_points_lines_and_multipoints_keep_their_geometry_types(tmp_path):
    points = shapefile.Writer(str(tmp_path / "pts"), shapeType=shapefile.POINT)
    points.field("name", "C", size=10)
    points.point(14.40, 50.10)
    points.record("a")
    points.point(14.41, 50.11)
    points.record("b")
    _finish(points, tmp_path, "pts", prj=False)
    lines = shapefile.Writer(str(tmp_path / "lns"), shapeType=shapefile.POLYLINE)
    lines.field("name", "C", size=10)
    lines.line([[(14.40, 50.10), (14.41, 50.10)], [(14.42, 50.10), (14.43, 50.10), (14.44, 50.10)]])
    lines.record("road")
    _finish(lines, tmp_path, "lns", prj=False)
    multi = shapefile.Writer(str(tmp_path / "mp"), shapeType=shapefile.MULTIPOINT)
    multi.field("name", "C", size=10)
    multi.multipoint([(14.40, 50.10), (14.41, 50.10), (14.42, 50.10)])
    multi.record("group")
    _finish(multi, tmp_path, "mp", prj=False)
    reader = ShapefileReader()
    assert reader.inspect(tmp_path / "pts.shp").counts == {"point": 2}
    line_report = reader.inspect(tmp_path / "lns.shp")
    assert line_report.counts == {"line": 1}
    assert reader.inspect(tmp_path / "mp.shp").counts == {"point": 1}
    lines_read = _by_key(_import(tmp_path / "lns.shp", crs="EPSG:4326"))
    assert len(lines_read["record:0"].parts) == 2  # the two parts of one feature
    multi_read = _by_key(_import(tmp_path / "mp.shp", crs="EPSG:4326"))
    assert len(multi_read["record:0"].coords) == 3


def test_a_shapefile_without_a_dbf_is_refused_naming_the_file(tmp_path):
    path = _polygon_shapefile(tmp_path)
    path.with_suffix(".dbf").unlink()
    with pytest.raises(ValueError, match=r"areas\.shp' has no \.dbf"):
        inspect_source([path], None, SourceKind.BUILDINGS)


def test_a_multipatch_file_is_refused_before_its_shapes_are_read(tmp_path):
    path = _polygon_shapefile(tmp_path)
    for suffix in (".shp", ".shx"):  # the header's shape type is at byte 32 of each
        target = path.with_suffix(suffix)
        data = bytearray(target.read_bytes())
        data[32:36] = struct.pack("<i", 31)
        target.write_bytes(bytes(data))
    with pytest.raises(ValueError, match="multipatch"):
        inspect_source([path], None, SourceKind.BUILDINGS)


def test_records_are_counted_against_max_features_before_any_geometry_is_read(tmp_path, monkeypatch):
    path = _polygon_shapefile(tmp_path)  # three records
    path.write_bytes(path.read_bytes()[:100])  # the geometry is gone; the header and the .dbf remain
    monkeypatch.setattr(context, "MAX_FEATURES", 2)
    with pytest.raises(ValueError, match="MAX_FEATURES"):
        inspect_source([path], None, SourceKind.BUILDINGS)


def test_a_deleted_record_is_skipped_with_a_warning(tmp_path):
    path = _polygon_shapefile(tmp_path)
    dbf = path.with_suffix(".dbf")
    data = bytearray(dbf.read_bytes())
    header, record = struct.unpack("<HH", bytes(data[8:12]))
    data[header + 2 * record] = ord("*")  # the deletion flag of record 2 ("square")
    dbf.write_bytes(bytes(data))
    report = inspect_source([path], None, SourceKind.BUILDINGS)[1]
    assert report.counts == {"polygon": 1}
    assert any("1 deleted record(s) skipped" in warning for warning in report.warnings)


def test_a_file_that_is_not_a_shapefile_is_refused_without_its_folder_in_the_message(tmp_path):
    _polygon_shapefile(tmp_path)
    path = tmp_path / "areas.shp"
    path.write_bytes(b"not a shapefile at all" * 10)
    assert not ShapefileReader().sniff(path)
    with pytest.raises(ValueError) as caught:
        ShapefileReader().inspect(path)
    assert "areas.shp" in str(caught.value)
    assert str(tmp_path) not in str(caught.value)


def test_a_ring_outside_every_other_ring_is_an_exterior_of_its_own(tmp_path):
    writer = shapefile.Writer(str(tmp_path / "holes"), shapeType=shapefile.POLYGON)
    writer.field("name", "C", size=10)
    outside_hole = [(15.00, 50.00), (15.01, 50.00), (15.01, 50.01), (15.00, 50.01), (15.00, 50.00)]
    writer.poly([OUTER_CW, HOLE_CCW, outside_hole])
    writer.record("plot")
    _finish(writer, tmp_path, "holes", prj=False)
    report = ShapefileReader().inspect(tmp_path / "holes.shp")
    assert report.counts == {"polygon": 1}
    features = _by_key(_import(tmp_path / "holes.shp", crs="EPSG:4326"))
    assert list(features["record:0"].polygons) == [0, 2]  # the plot with its hole, and the ring outside it
    assert list(features["record:0"].parts) == [0, 4, 8]


def test_a_ring_with_zero_area_is_skipped_with_a_warning_and_its_record_is_not_a_feature(tmp_path):
    writer = shapefile.Writer(str(tmp_path / "flat"), shapeType=shapefile.POLYGON)
    writer.field("name", "C", size=10)
    writer.poly([OUTER_CW])
    writer.record("plot")
    writer.poly([[(10.0, 50.0), (11.0, 50.0), (12.0, 50.0), (11.0, 50.0), (10.0, 50.0)]])
    writer.record("flat")
    _finish(writer, tmp_path, "flat", prj=False)
    report = ShapefileReader().inspect(tmp_path / "flat.shp")
    assert any(
        "1 skipped: a ring with fewer than three vertices, or with zero area" in w for w in report.warnings
    )
    assert set(_by_key(_import(tmp_path / "flat.shp", crs="EPSG:4326"))) == {"record:0"}


# --- Shapefile: .cpg encoding and the UTF-8 / cp1250 fallback -----------------------------------------------

CP1250_TEXT = "ÄŤ"  # "AŤ": cp1250 writes it as C4 8D, which is valid UTF-8 for another character


def _text_shapefile(folder: Path, text: str, encoding: str, cpg: str | None) -> Path:
    writer = shapefile.Writer(str(folder / "towns"), shapeType=shapefile.POINT, encoding=encoding)
    writer.field("name", "C", size=20)
    writer.point(14.40, 50.10)
    writer.record(text)
    return _finish(writer, folder, "towns", prj=False, cpg=cpg)


def test_the_cpg_names_the_encoding_of_the_attribute_text(tmp_path):
    assert CP1250_TEXT.encode("cp1250") == b"\xc4\x8d"
    path = _text_shapefile(tmp_path, CP1250_TEXT, "cp1250", cpg="CP1250")
    outcome = _import(path, crs="EPSG:4326")
    assert _by_key(outcome)["record:0"].attributes["name"] == CP1250_TEXT


def test_without_a_cpg_valid_utf8_is_read_as_utf8_with_no_warning(tmp_path):
    path = _text_shapefile(tmp_path, "Třebič", "utf-8", cpg=None)
    report = inspect_source([path], None, SourceKind.BUILDINGS)[1]
    assert not any("cp1250" in w for w in report.warnings)
    assert _by_key(_import(path, crs="EPSG:4326"))["record:0"].attributes["name"] == "Třebič"


def test_without_a_cpg_text_that_is_not_utf8_falls_back_to_cp1250_with_a_warning(tmp_path):
    text = "Třebič"  # cp1250 bytes that are not valid UTF-8
    path = _text_shapefile(tmp_path, text, "cp1250", cpg=None)
    report = inspect_source([path], None, SourceKind.BUILDINGS)[1]
    assert any("read as cp1250" in w for w in report.warnings)
    assert _by_key(_import(path, crs="EPSG:4326"))["record:0"].attributes["name"] == text


def test_a_cpg_that_names_an_unknown_encoding_falls_back_with_a_warning(tmp_path):
    path = _text_shapefile(tmp_path, "x", "utf-8", cpg="LDID/87")
    report = inspect_source([path], None, SourceKind.BUILDINGS)[1]
    assert any("LDID/87" in w and "read as UTF-8" in w for w in report.warnings)
    assert _by_key(_import(path, crs="EPSG:4326"))["record:0"].attributes["name"] == "x"


def test_text_that_does_not_decode_in_the_cpg_encoding_is_refused(tmp_path):
    path = _text_shapefile(tmp_path, "Třebič", "cp1250", cpg="UTF-8")
    with pytest.raises(ValueError, match="not valid in the encoding its .cpg names"):
        inspect_source([path], None, SourceKind.BUILDINGS)


# --- Shapefile: companions in the project store -------------------------------------------------------------


def test_the_shapefile_suffixes_and_companions_are_on_the_allow_list_and_the_companion_rules():
    for suffix in (".shp", ".osm", ".dbf", ".shx", ".prj", ".cpg"):
        assert suffix in project_store.ALLOWED_SUFFIXES
    assert project_store.member_suffix("roads.shp", "roads.dbf", is_input=False) == ".dbf"
    assert project_store.member_suffix("roads.shp", "ROADS.CPG", is_input=False) == ".cpg"
    assert project_store.member_suffix("roads.shp", "roads.exe", is_input=False) is None
    assert project_store.member_suffix("roads.shp", "other.dbf", is_input=False) is None


def test_the_store_copies_a_shapefile_with_its_companions_and_the_copy_reads(tmp_path, stores):
    path = _polygon_shapefile(tmp_path)
    store = project_store.ProjectStore.create()
    try:
        staged = store.stage([path], ShapefileReader().companions, ShapefileReader.suffixes)
        names = sorted(row.name for row in staged.files)
        assert names == ["areas.dbf", "areas.prj", "areas.shp", "areas.shx"]
        assert all(row.companion_of == 0 for row in staged.files if row.name != "areas.shp")
        report = ShapefileReader().inspect(staged.read_paths[0])
        assert report.declared_crs == "EPSG:4326"
    finally:
        store.discard()


# --- OSM XML: the document and its kinds ---------------------------------------------------------


def _tags(tags: dict[str, str]) -> str:
    return "".join(f'<tag k="{key}" v="{value}"/>' for key, value in tags.items())


def _node(ident: int, lon: float, lat: float, **tags: str) -> str:
    attributes = f'id="{ident}" lat="{lat}" lon="{lon}"'
    body = _tags(tags)
    return f"<node {attributes}>{body}</node>" if body else f"<node {attributes}/>"


def _way(ident: int, refs: list[int], **tags: str) -> str:
    nodes = "".join(f'<nd ref="{ref}"/>' for ref in refs)
    return f'<way id="{ident}">{nodes}{_tags(tags)}</way>'


def _member(role: str, ident: int, kind: str = "way") -> str:
    return f'<member type="{kind}" ref="{ident}" role="{role}"/>'


def _relation(ident: int, members: list[str], **tags: str) -> str:
    return f'<relation id="{ident}">{"".join(members)}{_tags(tags)}</relation>'


def _document(*elements: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<osm version="0.6">\n' + "\n".join(elements) + "\n</osm>\n"
    )


def _square(first: int, lon: float, lat: float, side: float = 0.01) -> list[str]:
    """Four nodes of a square, from `first`, closed by the first node again in the way that uses them."""
    corners = [(lon, lat), (lon + side, lat), (lon + side, lat + side), (lon, lat + side)]
    return [_node(first + i, x, y) for i, (x, y) in enumerate(corners)]


def _kinds_document() -> str:
    elements: list[str] = []
    elements += _square(1, 14.40, 50.10)  # 1..4: a building
    elements += _square(5, 14.42, 50.10)  # 5..8: a wood
    elements += [_node(9, 14.44, 50.12, natural="tree")]
    elements += [_node(10, 14.40, 50.13), _node(11, 14.42, 50.13), _node(12, 14.44, 50.13)]
    elements += _square(31, 14.46, 50.10, 0.04)  # the lake's outer ring
    elements += _square(41, 14.47, 50.11, 0.02)  # the lake's island
    elements += _square(51, 14.52, 50.10, 0.02)  # 51..54: a building made of two ways end to end
    elements += _square(61, 14.56, 50.10)  # an untagged ring that is no feature
    elements += _square(71, 14.60, 50.10)  # a tagged outer way of a relation without tags
    elements += [
        _way(1, [1, 2, 3, 4, 1], building="yes"),
        _way(11, [5, 6, 7, 8, 5], landuse="forest"),
        _way(13, [10, 11, 12], waterway="river"),
        _way(14, [31, 32, 33, 34, 31]),
        _way(15, [41, 42, 43, 44, 41]),
        _way(16, [51, 52, 53]),
        _way(17, [51, 54, 53]),  # the second half, walked the other way round
        _way(18, [61, 62, 63, 64, 61]),
        _way(19, [71, 72, 73, 74, 71], building="yes"),
        _relation(
            20,
            [_member("outer", 14), _member("inner", 15)],
            type="multipolygon",
            natural="water",
            water="lake",
        ),
        _relation(21, [_member("outer", 16), _member("outer", 17)], type="multipolygon", building="yes"),
        _relation(22, [_member("outer", 19)], type="multipolygon"),
    ]
    return _document(*elements)


def _write_osm(folder: Path, text: str, name: str = "extract.osm") -> Path:
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def test_osm_imports_each_kind_with_its_subclasses_and_no_way_counted_twice(tmp_path):
    path = _write_osm(tmp_path, _kinds_document())
    buildings = _by_key(_import(path, SourceKind.BUILDINGS, "EPSG:4326"))
    assert sorted(buildings) == ["relation/21", "relation/22", "way/1"]
    assert buildings["way/1"].subclass == "building"
    assert buildings["relation/21"].subclass == "building"
    assert buildings["relation/22"].subclass == "building"  # the tags of the tagged outer way
    vegetation = _by_key(_import(path, SourceKind.VEGETATION, "EPSG:4326"))
    assert sorted(vegetation) == ["node/9", "way/11"]
    assert vegetation["node/9"].subclass == "tree"
    assert vegetation["way/11"].subclass == "wood"
    water = _by_key(_import(path, SourceKind.WATER, "EPSG:4326"))
    assert sorted(water) == ["relation/20", "way/13"]
    assert water["relation/20"].subclass == "lake"
    assert water["way/13"].subclass == "river"
    for member in ("way/14", "way/15", "way/16", "way/17", "way/18", "way/19"):
        assert all(member not in table for table in (buildings, vegetation, water))


def test_a_multipolygon_has_its_inner_ring_as_a_hole_and_joins_ways_end_to_end(tmp_path):
    features = _by_key(_import(_write_osm(tmp_path, _kinds_document()), SourceKind.WATER, "EPSG:4326"))
    lake = features["relation/20"]
    assert lake.geometry is GeometryType.POLYGON
    assert list(lake.polygons) == [0] and list(lake.parts) == [0, 4]  # the outer ring and its island
    building = _by_key(
        _import(_write_osm(tmp_path, _kinds_document(), "b.osm"), SourceKind.BUILDINGS, "EPSG:4326")
    )["relation/21"]
    assert len(building.coords) == 4 and list(building.parts) == [0]


def test_osm_coordinates_are_longitude_first_and_land_within_a_centimetre_of_pyproj(tmp_path):
    text = _document(_node(1, 14.44, 50.12, natural="tree"))
    features = _by_key(_import(_write_osm(tmp_path, text, "one.osm"), SourceKind.VEGETATION, "EPSG:4326"))
    expected = Transformer.from_crs(4326, 5514, always_xy=True).transform(14.44, 50.12)
    assert np.max(np.abs(features["node/1"].coords[0] - np.array(expected))) < 0.01


def test_osm_declares_epsg_4326_and_its_inspect_counts_each_geometry(tmp_path):
    report = inspect_source([_write_osm(tmp_path, _kinds_document())], None, SourceKind.WATER)[1]
    assert report.declared_crs == "EPSG:4326"
    # the pending features in file order: the tree, the building, the wood, the river, the lake and two
    # multipolygon buildings; the ways a relation took are not counted
    assert report.counts == {"point": 1, "line": 1, "polygon": 5}


def test_osm_sniffs_its_root_and_leaves_other_xml_alone(tmp_path):
    path = _write_osm(tmp_path, _kinds_document())
    assert OsmXmlReader().sniff(path)
    other = tmp_path / "other.xml"
    other.write_text("<gpx version='1.1'/>", encoding="utf-8")
    assert not OsmXmlReader().sniff(other)


# --- OSM XML: refusals and skips -----------------------------------------------------------------


def test_a_doctype_is_refused_cleanly(tmp_path):
    text = (
        '<?xml version="1.0"?>\n<!DOCTYPE osm [<!ENTITY e "x">]>\n'
        '<osm version="0.6"><node id="1" lat="50" lon="14"/></osm>'
    )
    with pytest.raises(ValueError, match="has a DTD") as caught:
        inspect_source([_write_osm(tmp_path, text)], None, SourceKind.BUILDINGS)
    assert str(tmp_path) not in str(caught.value)


def test_an_external_reference_in_the_doctype_is_refused(tmp_path):
    text = (
        '<?xml version="1.0"?>\n<!DOCTYPE osm SYSTEM "https://example.invalid/osm.dtd">\n<osm version="0.6"/>'
    )
    with pytest.raises(ValueError, match="refused"):
        inspect_source([_write_osm(tmp_path, text)], None, SourceKind.BUILDINGS)


def test_an_entity_reference_without_a_declaration_is_refused_as_not_well_formed(tmp_path):
    text = (
        '<?xml version="1.0"?>\n<osm version="0.6">'
        '<node id="1" lat="50" lon="14"><tag k="name" v="&xxe;"/></node></osm>'
    )
    with pytest.raises(ValueError, match="not well-formed XML"):
        inspect_source([_write_osm(tmp_path, text)], None, SourceKind.BUILDINGS)


def test_a_root_that_is_not_osm_is_refused(tmp_path):
    with pytest.raises(ValueError, match="not an OpenStreetMap XML file"):
        OsmXmlReader().inspect(_write_osm(tmp_path, "<gpx version='1.1'/>"))


def test_a_file_over_the_size_cap_is_refused_through_a_patched_cap(tmp_path, monkeypatch):
    path = _write_osm(tmp_path, _kinds_document())
    monkeypatch.setattr(osm_module, "MAX_OSM_BYTES", 10)
    with pytest.raises(ValueError, match="more than the limit"):
        inspect_source([path], None, SourceKind.BUILDINGS)


def test_a_way_that_names_a_node_the_file_lacks_is_skipped_with_a_warning(tmp_path):
    text = _document(
        *_square(1, 14.40, 50.10),
        _way(5, [1, 2, 3, 999, 1], building="yes"),
        _way(6, [1, 2, 3, 4, 1], building="yes"),
    )
    report = inspect_source([_write_osm(tmp_path, text)], None, SourceKind.BUILDINGS)[1]
    assert report.counts == {"polygon": 1}
    assert any("names a node that does not come before it in the file" in w for w in report.warnings)


def test_a_node_with_an_invalid_position_is_skipped_with_a_warning(tmp_path):
    text = _document(
        '<node id="1" lat="91" lon="14"><tag k="natural" v="tree"/></node>',
        _node(2, 14.4, 50.1, natural="tree"),
    )
    report = inspect_source([_write_osm(tmp_path, text)], None, SourceKind.VEGETATION)[1]
    assert report.counts == {"point": 1}
    assert any("a node whose position is not a finite number" in w for w in report.warnings)


def test_a_relation_whose_ring_cannot_be_closed_is_skipped_and_its_ways_stay_features(tmp_path):
    elements = [
        _node(1, 14.40, 50.10),
        _node(2, 14.41, 50.10),
        _node(5, 14.50, 50.20),
        _node(6, 14.51, 50.20),
        _way(81, [1, 2], waterway="river"),
        _way(82, [5, 6], waterway="river"),
        _relation(83, [_member("outer", 81), _member("outer", 82)], type="multipolygon"),
    ]
    report = inspect_source([_write_osm(tmp_path, _document(*elements))], None, SourceKind.WATER)[1]
    assert any("cannot be closed" in w for w in report.warnings)
    assert report.counts == {"line": 2}


def test_a_multipolygon_with_a_member_the_file_lacks_is_skipped_with_a_warning(tmp_path):
    elements = [
        *_square(1, 14.40, 50.10),
        _way(5, [1, 2, 3, 4, 1]),
        _relation(6, [_member("outer", 777)], type="multipolygon", building="yes"),
    ]
    report = inspect_source([_write_osm(tmp_path, _document(*elements))], None, SourceKind.BUILDINGS)[1]
    assert any("member way the file does not hold" in w for w in report.warnings)


def test_an_inner_ring_outside_every_outer_ring_is_dropped_with_a_warning(tmp_path):
    elements = [
        *_square(1, 14.40, 50.10, 0.04),
        *_square(11, 14.60, 50.10, 0.01),
        _way(21, [1, 2, 3, 4, 1]),
        _way(22, [11, 12, 13, 14, 11]),
        _relation(23, [_member("outer", 21), _member("inner", 22)], type="multipolygon", building="yes"),
    ]
    report = inspect_source([_write_osm(tmp_path, _document(*elements))], None, SourceKind.BUILDINGS)[1]
    assert any("lies outside every outer ring" in w for w in report.warnings)
    features = _by_key(
        _import(_write_osm(tmp_path, _document(*elements), "h.osm"), SourceKind.BUILDINGS, "EPSG:4326")
    )
    assert list(features["relation/23"].parts) == [0]  # no hole


def test_the_reader_refuses_as_soon_as_max_features_is_crossed_while_it_streams(tmp_path, monkeypatch):
    """The third node crosses the limit of two. The padding after it is not well-formed, and the limit is
    refused before the reader reaches it."""
    nodes = "".join(_node(i, 14.4 + i / 100, 50.1, natural="tree") for i in range(1, 4))
    text = '<?xml version="1.0"?>\n<osm version="0.6">\n' + nodes + "\n<!--" + "p" * 40000 + "-->\n<<<broken"
    path = _write_osm(tmp_path, text)
    monkeypatch.setattr(context, "MAX_FEATURES", 2)
    with pytest.raises(ValueError, match="MAX_FEATURES"):
        inspect_source([path], None, SourceKind.VEGETATION)


def test_the_reader_refuses_as_soon_as_max_vertices_is_crossed(tmp_path, monkeypatch):
    """Three buildings of four vertices each share four nodes: the total reaches 12 at the third way."""
    text = _document(
        *_square(1, 14.40, 50.10),
        _way(1, [1, 2, 3, 4, 1], building="yes"),
        _way(2, [1, 2, 3, 4, 1], building="yes"),
        _way(3, [1, 2, 3, 4, 1], building="yes"),
    )
    monkeypatch.setattr(context, "MAX_VERTICES", 10)
    with pytest.raises(ValueError, match="MAX_VERTICES"):
        inspect_source([_write_osm(tmp_path, text)], None, SourceKind.BUILDINGS)


def test_a_feature_over_max_feature_vertices_is_refused_and_named(tmp_path, monkeypatch):
    path = _write_osm(tmp_path, _kinds_document())
    monkeypatch.setattr(context, "MAX_FEATURE_VERTICES", 3)
    with pytest.raises(ValueError, match="MAX_FEATURE_VERTICES"):
        inspect_source([path], None, SourceKind.BUILDINGS)


def test_a_refused_osm_file_leaves_no_file_behind(tmp_path):
    before = sorted(p.name for p in tmp_path.iterdir())
    path = _write_osm(tmp_path, "<osm><node")
    with pytest.raises(ValueError):
        inspect_source([path], None, SourceKind.BUILDINGS)
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted([*before, "extract.osm"])


def test_a_classifying_tag_that_is_the_fortieth_of_its_element_still_classifies(tmp_path):
    filler = {f"k{i:02d}": "x" for i in range(39)}
    text = _write_osm(
        tmp_path,
        _document(
            _node(9, 14.44, 50.12, **filler, natural="tree"),
            *_square(1, 14.40, 50.10),
            _way(5, [1, 2, 3, 4, 1], **filler, building="yes"),
        ),
    )
    assert set(_by_key(_import(text, SourceKind.VEGETATION, "EPSG:4326"))) == {"node/9"}
    assert set(_by_key(_import(text, SourceKind.BUILDINGS, "EPSG:4326"))) == {"way/5"}


def test_a_degenerate_closed_way_is_skipped_with_a_warning(tmp_path):
    elements = [
        *_square(1, 14.40, 50.10),
        _node(11, 10.0, 50.0),
        _node(12, 11.0, 50.0),
        _node(13, 12.0, 50.0),
        _way(5, [11, 12, 13, 12, 11], building="yes"),
    ]
    path = _write_osm(tmp_path, _document(*elements))
    report = inspect_source([path], None, SourceKind.BUILDINGS)[1]
    assert report.counts == {"polygon": 1}
    outcome = _import(path, SourceKind.BUILDINGS, "EPSG:4326")
    assert any("a feature has a degenerate or zero-area polygon" in w for w in outcome.warnings)
    assert "way/5" not in _by_key(outcome)


def test_a_multipolygon_with_a_zero_area_outer_ring_is_skipped_and_its_ways_stay_features(tmp_path):
    elements = [
        *_square(1, 14.40, 50.10),
        _node(11, 10.0, 50.0),
        _node(12, 11.0, 50.0),
        _node(13, 12.0, 50.0),
        _way(5, [11, 12, 13, 12, 11]),
        _relation(6, [_member("outer", 5)], type="multipolygon", building="yes"),
        _way(7, [1, 2, 3, 4, 1]),
        _relation(8, [_member("outer", 7)], type="multipolygon", building="yes"),
    ]
    report = inspect_source([_write_osm(tmp_path, _document(*elements))], None, SourceKind.BUILDINGS)[1]
    assert any("a multipolygon relation with an outer ring of zero area" in w for w in report.warnings)
    assert report.counts == {"polygon": 1}


def test_a_zero_area_inner_ring_is_dropped_with_a_warning(tmp_path):
    elements = [
        *_square(1, 14.40, 50.10, 0.04),
        _node(11, 10.0, 50.0),
        _node(12, 11.0, 50.0),
        _node(13, 12.0, 50.0),
        _way(21, [1, 2, 3, 4, 1]),
        _way(22, [11, 12, 13, 12, 11]),
        _relation(23, [_member("outer", 21), _member("inner", 22)], type="multipolygon", building="yes"),
    ]
    path = _write_osm(tmp_path, _document(*elements))
    report = inspect_source([path], None, SourceKind.BUILDINGS)[1]
    assert any("1 inner ring skipped: it has zero area" in w for w in report.warnings)
    features = _by_key(_import(path, SourceKind.BUILDINGS, "EPSG:4326"))
    assert list(features["relation/23"].parts) == [0]  # the outer ring alone, no hole


def test_relation_members_of_a_multipolygon_are_ignored_and_counted_without_recursion(tmp_path):
    elements = [
        *_square(1, 14.40, 50.10),
        *_square(5, 14.50, 50.10),
        _way(10, [1, 2, 3, 4, 1]),
        _way(11, [5, 6, 7, 8, 5]),
        _relation(
            20,
            [_member("outer", 10), _member("", 21, kind="relation")],
            type="multipolygon",
            building="yes",
        ),
        _relation(
            21,
            [_member("outer", 11), _member("", 20, kind="relation")],
            type="multipolygon",
            building="yes",
        ),
    ]
    path = _write_osm(tmp_path, _document(*elements))
    report = inspect_source([path], None, SourceKind.BUILDINGS)[1]
    assert report.counts == {"polygon": 2}
    assert any(
        "2 element(s) ignored: relation members of a multipolygon relation (not followed)" in w
        for w in report.warnings
    )
    assert set(_by_key(_import(path, SourceKind.BUILDINGS, "EPSG:4326"))) == {"relation/20", "relation/21"}


@pytest.mark.parametrize("lat", ["1e400", "-inf", "NaN", "950", "true", "abc", ""])
def test_a_node_whose_coordinate_overflows_or_is_not_a_number_is_skipped(tmp_path, lat):
    text = _document(
        f'<node id="1" lat="{lat}" lon="14"><tag k="natural" v="tree"/></node>',
        _node(2, 14.4, 50.1, natural="tree"),
    )
    report = inspect_source([_write_osm(tmp_path, text)], None, SourceKind.VEGETATION)[1]
    assert report.counts == {"point": 1}
    assert any("a node whose position is not a finite number" in w for w in report.warnings)


def _east_of_14_5(coords: np.ndarray) -> np.ndarray:
    out = np.array(coords, dtype=np.float64)
    out[out[:, 0] > 14.5] = np.nan
    return out


def test_an_osm_feature_the_transform_sends_to_a_non_finite_value_is_skipped_with_a_note(
    tmp_path, monkeypatch
):
    notes: list[MessageRef] = []  # keyed since T-250
    monkeypatch.setattr(osm_module, "note", notes.append)
    path = _write_osm(
        tmp_path,
        _document(
            *_square(1, 14.40, 50.10),
            _way(1, [1, 2, 3, 4, 1], building="yes"),
            _node(5, 14.60, 50.10, natural="tree"),
        ),
    )
    objects = OsmXmlReader().read(path, ImportSettings(horizontal_crs="EPSG:4326"), _east_of_14_5, None)
    assert [obj.key for obj in objects] == ["way/1"]
    assert [ref.message for ref in notes] == [
        "1 feature(s) skipped: a feature has coordinates that are not finite after the transform"
    ]
    assert [ref.key for ref in notes] == ["vector.features_skipped"]


def test_a_shapefile_feature_the_transform_sends_to_a_non_finite_value_is_skipped_with_a_note(
    tmp_path, monkeypatch
):
    notes: list[MessageRef] = []  # keyed since T-250
    monkeypatch.setattr(shapefile_reader_module, "note", notes.append)
    writer = shapefile.Writer(str(tmp_path / "pts"), shapeType=shapefile.POINT)
    writer.field("name", "C", size=10)
    writer.point(14.40, 50.10)
    writer.record("near")
    writer.point(14.60, 50.10)
    writer.record("far")
    _finish(writer, tmp_path, "pts", prj=False)
    objects = ShapefileReader().read(
        tmp_path / "pts.shp", ImportSettings(horizontal_crs="EPSG:4326"), _east_of_14_5, None
    )
    assert [obj.key for obj in objects] == ["record:0"]
    assert [ref.message for ref in notes] == [
        "1 feature(s) skipped: a feature has coordinates that are not finite after the transform"
    ]
    assert [ref.key for ref in notes] == ["vector.features_skipped"]


def test_a_shapefile_and_an_osm_reader_are_both_registered():
    formats = {reader.format_id for reader in registry.readers()}
    assert {"shapefile", "osm-xml"} <= formats
    assert {reader.format_id: reader.suffixes for reader in registry.readers()}["osm-xml"] == (".osm",)

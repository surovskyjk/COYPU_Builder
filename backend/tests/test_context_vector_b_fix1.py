"""T-150, Part B fix round 1: the killing tests for the review's survivors and the decisions B1 to B11.

The helpers and the vector-reader fixture come from `test_context_vector_b`. Every file is written by the
test, with invented coordinates: no real OpenStreetMap, ZABAGED or other data is used.
"""

from __future__ import annotations

import struct
import time
import tracemalloc
from datetime import date
from pathlib import Path

import numpy as np
import pytest
import shapefile

from coypu_builder.domain import context
from coypu_builder.domain.context import OSM_RULES
from coypu_builder.domain.sources import SourceKind
from coypu_builder.io.sources import runner
from coypu_builder.io.vector import features
from coypu_builder.io.vector import osm_xml as osm_module
from coypu_builder.io.vector import shapefile as shapefile_reader_module
from coypu_builder.io.vector.features import signed_area
from coypu_builder.io.vector.osm_xml import OsmXmlReader
from coypu_builder.io.vector.shapefile import ShapefileReader
from test_context_vector_b import (  # noqa: F401  (the fixtures are used by name)
    HOLE_CCW,
    OUTER_CW,
    WGS84_PRJ,
    _by_key,
    _document,
    _finish,
    _import,
    _member,
    _node,
    _relation,
    _square,
    _way,
    _write_osm,
    stores,
    vector_readers,
)


def _inspect_osm(path: Path):
    return OsmXmlReader().inspect(path)


# --- B1: bounded OSM elements -------------------------------------------------------------------------------


def test_a_way_with_more_node_references_than_the_limit_is_refused_and_named(tmp_path, monkeypatch):
    monkeypatch.setattr(context, "MAX_FEATURE_VERTICES", 3)
    path = _write_osm(tmp_path, _document(*_square(1, 14.4, 50.1), _way(9, [1, 2, 3, 4, 1, 2])))
    with pytest.raises(ValueError, match="MAX_FEATURE_VERTICES = 3"):
        _inspect_osm(path)


def test_a_way_at_the_node_cap_is_accepted_and_one_more_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(context, "MAX_FEATURE_VERTICES", 4)
    accepted = _write_osm(
        tmp_path, _document(*_square(1, 14.4, 50.1), _way(9, [1, 2, 3, 4], waterway="river")), "ok.osm"
    )
    assert _inspect_osm(accepted).counts == {"line": 1}
    refused = _write_osm(tmp_path, _document(*_square(1, 14.4, 50.1), _way(9, [1, 2, 3, 4, 1])), "over.osm")
    with pytest.raises(ValueError, match="MAX_FEATURE_VERTICES = 4"):
        _inspect_osm(refused)


def test_a_relation_with_more_members_than_the_limit_is_refused_and_named(tmp_path, monkeypatch):
    monkeypatch.setattr(osm_module, "OSM_MAX_MEMBERS", 2)
    members = [_member("outer", 1), _member("outer", 2), _member("outer", 3)]
    path = _write_osm(tmp_path, _document(_relation(5, members, type="multipolygon")))
    with pytest.raises(ValueError, match="OSM_MAX_MEMBERS = 2"):
        _inspect_osm(path)


def test_an_element_with_more_tags_than_the_limit_is_refused_and_named(tmp_path, monkeypatch):
    monkeypatch.setattr(osm_module, "OSM_MAX_TAGS", 2)
    path = _write_osm(tmp_path, _document(_node(1, 14.4, 50.1, a="1", b="2", c="3")))
    with pytest.raises(ValueError, match="OSM_MAX_TAGS = 2"):
        _inspect_osm(path)


def test_nesting_deeper_than_the_limit_is_refused_and_names_it(tmp_path):
    nest = '<way id="1"><nd ref="1"><nd ref="2"><nd ref="3"><nd ref="4"></nd></nd></nd></nd></way>'
    path = _write_osm(tmp_path, _document(nest))
    with pytest.raises(ValueError, match="OSM_MAX_DEPTH = 4"):
        _inspect_osm(path)


def test_node_references_of_untagged_ways_count_against_max_vertices(tmp_path, monkeypatch):
    monkeypatch.setattr(context, "MAX_VERTICES", 5)
    elements = [*_square(1, 14.4, 50.1), _way(10, [1, 2, 3]), _way(11, [2, 3, 4]), _way(12, [1, 4, 2])]
    path = _write_osm(tmp_path, _document(*elements))
    with pytest.raises(ValueError, match="MAX_VERTICES = 5"):
        _inspect_osm(path)


def test_the_streaming_limits_stop_before_the_rest_of_the_file_is_parsed(tmp_path, monkeypatch):
    """A file broken after the limit is crossed: the refusal names the limit, not the broken XML after it."""
    monkeypatch.setattr(context, "MAX_FEATURE_VERTICES", 5)
    junk = "<<<not xml"
    body = "".join(f'<nd ref="{i}"/>' for i in range(1, 20_000))
    path = tmp_path / "early.osm"
    path.write_text(f'<osm><way id="1">{body}</way>{junk}</osm>', encoding="utf-8", newline="\n")
    with pytest.raises(ValueError, match="MAX_FEATURE_VERTICES = 5"):
        _inspect_osm(path)


def test_the_max_vertices_limit_stops_the_stream_before_later_ways(tmp_path, monkeypatch):
    monkeypatch.setattr(context, "MAX_VERTICES", 6)
    ways = "".join(f'<way id="{w}"><nd ref="1"/><nd ref="2"/><nd ref="3"/></way>' for w in range(1, 4))
    path = tmp_path / "early_vertices.osm"
    path.write_text(f"<osm>{ways}<<<not xml</osm>", encoding="utf-8", newline="\n")
    with pytest.raises(ValueError, match="MAX_VERTICES = 6"):
        _inspect_osm(path)


def test_way_references_are_kept_as_int64_arrays(tmp_path):
    element = osm_module._Element("way", {"id": "1"})
    element.add(type("Child", (), {"tag": "nd", "get": lambda self, key, default="": "7"})())
    assert element.refs.typecode == "q"
    assert list(element.refs) == [7]


def test_the_root_is_cleared_so_top_level_elements_do_not_accumulate(tmp_path):
    """The memory of parsing 200 000 top-level elements that the reader ignores stays flat (root.clear(),
    E4)."""
    notes = "".join(f'<note a="{i}" b="text"/>\n' for i in range(200_000))
    path = tmp_path / "notes.osm"
    path.write_text(f"<osm>\n{notes}</osm>\n", encoding="utf-8", newline="\n")
    tracemalloc.start()
    try:
        osm_module._parse_document(path, None)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 20 * 1024 * 1024, f"peak {peak / 1e6:.1f} MB: the root keeps its top-level elements"


# --- B2: joins and holes, with timed proofs -----------------------------------------------------------------


def test_rings_join_ways_listed_in_any_order_with_reversals(tmp_path):
    rings = osm_module._rings([[1, 2], [3, 2], [1, 3]])
    assert rings is not None and len(rings) == 1
    ring = rings[0]
    assert ring[0] == ring[-1] and sorted(set(ring)) == [1, 2, 3] and len(ring) == 4


def test_rings_join_a_cycle_listed_out_of_order(tmp_path):
    ways = [[4, 5], [1, 2], [6, 1], [3, 4], [5, 6], [2, 3]]
    rings = osm_module._rings(ways)
    assert rings is not None and len(rings) == 1
    ring = rings[0]
    assert len(ring) == 7 and ring[0] == ring[-1]
    assert sorted(set(ring)) == [1, 2, 3, 4, 5, 6]


def test_rings_refuse_a_chain_that_cannot_close():
    assert osm_module._rings([[1, 2], [2, 3]]) is None


def test_a_closed_way_is_a_ring_on_its_own():
    ring = osm_module._rings([[1, 2, 3, 1]])
    assert ring == [[1, 2, 3, 1]]


def test_a_ring_of_fewer_than_three_nodes_is_refused():
    assert osm_module._rings([[1, 2], [2, 1]]) is None


def test_twenty_thousand_shuffled_member_ways_join_in_under_five_seconds(tmp_path):
    import random

    count = osm_module.OSM_MAX_MEMBERS
    random.seed(3)
    nodes = [_node(i + 1, 14 + 0.1 * (i % 500) / 500, 50 + 0.1 * (i // 500) / 60) for i in range(count)]
    ways = []
    for i in range(count):
        a, b = i + 1, (i + 1) % count + 1
        if random.random() < 0.5:
            a, b = b, a
        ways.append(_way(count + i + 1, [a, b]))
    random.shuffle(ways)
    members = [_member("outer", count + i + 1) for i in range(count)]
    path = _write_osm(
        tmp_path, _document(*nodes, *ways, _relation(1, members, type="multipolygon", building="yes"))
    )
    started = time.perf_counter()
    report = OsmXmlReader().inspect(path)
    elapsed = time.perf_counter() - started
    print(f"{count} shuffled ways joined in {elapsed:.2f} s")
    assert elapsed < 5.0
    assert report.counts == {"polygon": 1}


def test_two_thousand_outer_and_two_thousand_inner_rings_finish_in_under_five_seconds(tmp_path):
    elements, members = [], []
    node_id = way_id = 0
    for k in range(2000):
        x0, y0 = 14 + (k % 50) * 0.02, 50 + (k // 50) * 0.02
        for role, offset, side in (("outer", 0.0, 0.01), ("inner", 0.003, 0.004)):
            corners = [
                (x0 + offset, y0 + offset),
                (x0 + offset + side, y0 + offset),
                (x0 + offset + side, y0 + offset + side),
                (x0 + offset, y0 + offset + side),
            ]
            refs = []
            for x, y in corners:
                node_id += 1
                elements.append(_node(node_id, x, y))
                refs.append(node_id)
            way_id += 1
            elements.append(_way(way_id, [*refs, refs[0]]))
            members.append(_member(role, way_id))
    path = _write_osm(
        tmp_path, _document(*elements, _relation(1, members, type="multipolygon", landuse="forest"))
    )
    started = time.perf_counter()
    report = OsmXmlReader().inspect(path)
    elapsed = time.perf_counter() - started
    print(f"2000 outer and 2000 inner rings in {elapsed:.2f} s")
    assert elapsed < 5.0
    assert report.counts == {"polygon": 1}


def test_a_shapefile_record_of_twelve_thousand_pairs_finishes_in_under_ten_seconds(tmp_path):
    writer = shapefile.Writer(str(tmp_path / "pairs"), shapeType=shapefile.POLYGON)
    writer.field("name", "C", size=10)
    rings = []
    for k in range(12_000):
        x0, y0 = 14 + (k % 120) * 0.02, 50 + (k // 120) * 0.02
        rings.append([(x0, y0), (x0, y0 + 0.01), (x0 + 0.01, y0 + 0.01), (x0 + 0.01, y0), (x0, y0)])
        rings.append(
            [
                (x0 + 0.002, y0 + 0.002),
                (x0 + 0.004, y0 + 0.002),
                (x0 + 0.004, y0 + 0.004),
                (x0 + 0.002, y0 + 0.004),
                (x0 + 0.002, y0 + 0.002),
            ]
        )
    writer.poly(rings)
    writer.record("pairs")
    _finish(writer, tmp_path, "pairs", prj=False)
    started = time.perf_counter()
    report = ShapefileReader().inspect(tmp_path / "pairs.shp")
    elapsed = time.perf_counter() - started
    print(f"12000 exterior-hole pairs in {elapsed:.2f} s")
    assert elapsed < 10.0
    assert report.counts == {"polygon": 1}


def test_a_hole_goes_to_the_smallest_exterior_that_contains_it(tmp_path):
    """Rings nest by containment: the outer square, a hole in it, and an island in the hole. The island is an
    exterior of its own, at depth two."""
    outer = [(14.00, 50.00), (14.00, 50.10), (14.10, 50.10), (14.10, 50.00), (14.00, 50.00)]
    hole = [(14.02, 50.02), (14.08, 50.02), (14.08, 50.08), (14.02, 50.08), (14.02, 50.02)]
    island = [(14.04, 50.04), (14.05, 50.04), (14.05, 50.05), (14.04, 50.05), (14.04, 50.04)]
    writer = shapefile.Writer(str(tmp_path / "nest"), shapeType=shapefile.POLYGON)
    writer.field("name", "C", size=10)
    writer.poly([outer, hole, island])
    writer.record("nest")
    _finish(writer, tmp_path, "nest", prj=False)
    feature = _by_key(_import(tmp_path / "nest.shp", crs="EPSG:4326"))["record:0"]
    assert list(feature.polygons) == [0, 2]
    assert list(feature.parts) == [0, 4, 8]


# --- B3: untrusted Shapefile headers ------------------------------------------------------------------------


def _point_shapefile(folder: Path, name: str = "pts") -> Path:
    writer = shapefile.Writer(str(folder / name), shapeType=shapefile.POINT)
    writer.field("name", "C", size=8)
    for i in range(3):
        writer.point(14.4 + i * 0.01, 50.1)
        writer.record(f"p{i}")
    return _finish(writer, folder, name, prj=False)


def test_a_shx_that_declares_another_size_is_refused_before_pyshp_reads(tmp_path):
    shp = _point_shapefile(tmp_path)
    shx = shp.with_suffix(".shx")
    data = bytearray(shx.read_bytes())
    data[24:28] = struct.pack(">i", 1000)
    shx.write_bytes(bytes(data))
    with pytest.raises(ValueError, match="declares 2000 bytes"):
        ShapefileReader().inspect(shp)


def test_a_record_whose_declared_length_overruns_the_shp_is_refused(tmp_path):
    shp = _point_shapefile(tmp_path)
    data = bytearray(shp.read_bytes())
    data[104:108] = struct.pack(">i", 0x7FFFFFF0)  # record 1's content length in words
    shp.write_bytes(bytes(data))
    with pytest.raises(ValueError, match="overruns the file"):
        ShapefileReader().inspect(shp)


def test_a_record_overrun_without_a_shx_is_refused(tmp_path):
    shp = _point_shapefile(tmp_path)
    shp.with_suffix(".shx").unlink()
    data = bytearray(shp.read_bytes())
    data[104:108] = struct.pack(">i", 0x7FFFFFF0)
    shp.write_bytes(bytes(data))
    with pytest.raises(ValueError, match="overruns the file"):
        ShapefileReader().inspect(shp)


def test_a_few_hundred_byte_header_bomb_is_refused_without_reading_its_record(tmp_path):
    shp = _point_shapefile(tmp_path)
    shp.with_suffix(".shx").unlink()
    data = bytearray(shp.read_bytes()[:128])
    data[104:108] = struct.pack(">i", 0x7FFFFFF0)
    shp.write_bytes(bytes(data))
    with pytest.raises(ValueError, match="overruns the file"):
        ShapefileReader().inspect(shp)


def test_a_truncated_dbf_and_a_corrupt_dbf_header_leave_every_file_deletable(tmp_path):
    truncated = _point_shapefile(tmp_path, "truncated")
    truncated.with_suffix(".dbf").write_bytes(truncated.with_suffix(".dbf").read_bytes()[:80])
    with pytest.raises(ValueError, match="not a readable shapefile|is not a readable|shorter"):
        ShapefileReader().inspect(truncated)
    corrupt = _point_shapefile(tmp_path, "corrupt")
    data = bytearray(corrupt.with_suffix(".dbf").read_bytes())
    data[43] = ord("Q")  # the first field's type code, which pyshp does not know
    corrupt.with_suffix(".dbf").write_bytes(bytes(data))
    with pytest.raises(ValueError):
        ShapefileReader().inspect(corrupt)
    for path in (truncated, corrupt):
        for suffix in (".shp", ".shx", ".dbf"):
            candidate = path.with_suffix(suffix)
            if candidate.exists():
                candidate.unlink()  # raises PermissionError on Windows if the reader left the file open
    assert not truncated.exists() and not corrupt.exists()


# --- B4 and B6: the .cpg and the .prj -----------------------------------------------------------------------


@pytest.mark.parametrize("codec", ["zlib_codec", "hex_codec", "rot13"])
def test_a_non_text_codec_in_the_cpg_is_refused_cleanly(tmp_path, codec):
    path = _point_shapefile(tmp_path, "codec")
    path.with_suffix(".cpg").write_text(codec, encoding="ascii")
    with pytest.raises(
        ValueError, match=f"the .cpg beside 'codec.shp' names '{codec}', which is not a text encoding"
    ):
        ShapefileReader().inspect(path)


def test_an_ansi_code_page_name_reads_as_that_code_page(tmp_path):
    writer = shapefile.Writer(str(tmp_path / "ansi"), shapeType=shapefile.POINT, encoding="cp1250")
    writer.field("name", "C", size=20)
    writer.point(14.4, 50.1)
    writer.record("Příliš")
    _finish(writer, tmp_path, "ansi", prj=False, cpg="ANSI 1250")
    feature = _by_key(_import(tmp_path / "ansi.shp", crs="EPSG:4326"))["record:0"]
    assert feature.attributes["name"] == "Příliš"


def test_an_ldid_name_falls_back_with_a_warning_naming_the_text(tmp_path):
    path = _point_shapefile(tmp_path, "ldid")
    path.with_suffix(".cpg").write_text("LDID/87", encoding="ascii")
    report = ShapefileReader().inspect(path)
    assert any("LDID/87" in warning and "read as UTF-8" in warning for warning in report.warnings)


def test_a_cpg_over_sixty_four_bytes_is_refused_and_names_the_limit(tmp_path):
    path = _point_shapefile(tmp_path, "long")
    path.with_suffix(".cpg").write_text("x" * 65, encoding="ascii")
    with pytest.raises(ValueError, match="64 bytes"):
        ShapefileReader().inspect(path)


def test_a_prj_over_sixty_four_kib_is_refused_and_names_the_limit(tmp_path):
    path = _point_shapefile(tmp_path, "bigprj")
    path.with_suffix(".prj").write_text(WGS84_PRJ + " " * (64 * 1024), encoding="ascii")
    with pytest.raises(ValueError, match="65536 bytes"):
        ShapefileReader().inspect(path)


def test_a_prj_that_is_not_wkt_is_refused_before_pyproj_reads_it(tmp_path):
    path = _point_shapefile(tmp_path, "notwkt")
    path.with_suffix(".prj").write_text("EPSG:4326", encoding="ascii")
    with pytest.raises(ValueError, match="not a WKT"):
        ShapefileReader().inspect(path)


# --- B8 and B9: merging, nesting, counts, dates, warnings ---------------------------------------------------


def test_the_signed_area_does_not_depend_on_the_distance_from_the_origin():
    near = np.array([[0.1, 0.1], [0.3, 0.1], [0.3, 0.2], [0.1, 0.2]])
    far = near + np.array([-745000.0, 1050000.0])
    assert abs(signed_area(near) - signed_area(far)) < 1e-9
    assert signed_area(near) > 0  # counter-clockwise


def test_a_collinear_ring_at_s_jtsk_magnitudes_has_no_area():
    collinear = np.array([[-745000.0 + 0.1 * k, 1050000.0 + 0.1 * k] for k in range(6)])
    assert abs(signed_area(collinear)) < 1e-9


def test_a_hole_in_two_nested_exteriors_goes_to_the_smaller_one(tmp_path):
    """Four rings nest: an exterior, a hole in it, an exterior in that hole and a hole in the inner
    exterior. The inner hole lies in both exteriors and belongs to the smaller one."""
    outer = [(14.00, 50.00), (14.00, 50.10), (14.10, 50.10), (14.10, 50.00), (14.00, 50.00)]
    hole = [(14.02, 50.02), (14.08, 50.02), (14.08, 50.08), (14.02, 50.08), (14.02, 50.02)]
    island = [(14.04, 50.04), (14.06, 50.04), (14.06, 50.06), (14.04, 50.06), (14.04, 50.04)]
    inner_hole = [(14.045, 50.045), (14.055, 50.045), (14.055, 50.055), (14.045, 50.055), (14.045, 50.045)]
    writer = shapefile.Writer(str(tmp_path / "deep"), shapeType=shapefile.POLYGON)
    writer.field("name", "C", size=10)
    writer.poly([outer, hole, island, inner_hole])
    writer.record("deep")
    _finish(writer, tmp_path, "deep", prj=False)
    feature = _by_key(_import(tmp_path / "deep.shp", crs="EPSG:4326"))["record:0"]
    assert list(feature.polygons) == [0, 2]
    assert list(feature.parts) == [0, 4, 8, 12]


def test_an_ogc_oriented_shapefile_reads_its_nesting_and_warns_once(tmp_path):
    counter_clockwise = [(14.00, 50.00), (14.10, 50.00), (14.10, 50.10), (14.00, 50.10), (14.00, 50.00)]
    clockwise_hole = [(14.02, 50.02), (14.02, 50.08), (14.08, 50.08), (14.08, 50.02), (14.02, 50.02)]
    writer = shapefile.Writer(str(tmp_path / "ogc"), shapeType=shapefile.POLYGON)
    writer.field("name", "C", size=10)
    writer.poly([counter_clockwise, clockwise_hole])
    writer.record("ogc")
    _finish(writer, tmp_path, "ogc", prj=False)
    report = ShapefileReader().inspect(tmp_path / "ogc.shp")
    assert sum("ring orientation disagrees" in w for w in report.warnings) == 1
    feature = _by_key(_import(tmp_path / "ogc.shp", crs="EPSG:4326"))["record:0"]
    assert list(feature.polygons) == [0] and list(feature.parts) == [0, 4]


def test_a_shape_count_that_disagrees_with_the_dbf_reads_the_shorter_and_names_both(tmp_path):
    writer = shapefile.Writer(str(tmp_path / "three"), shapeType=shapefile.POINT)
    writer.field("name", "C", size=8)
    for i in range(3):
        writer.point(14.4 + i * 0.01, 50.1)
        writer.record(f"p{i}")
    _finish(writer, tmp_path, "three", prj=False)
    dbf = tmp_path / "three.dbf"
    data = bytearray(dbf.read_bytes())
    data[4:8] = struct.pack("<I", 2)  # the dbf declares two records; the shp holds three shapes
    dbf.write_bytes(bytes(data))
    report = ShapefileReader().inspect(tmp_path / "three.shp")
    assert any("3 shape(s) and the .dbf 2 record(s)" in w for w in report.warnings)
    assert report.counts == {"point": 2}


def test_dbf_dates_become_iso_text(tmp_path):
    writer = shapefile.Writer(str(tmp_path / "dated"), shapeType=shapefile.POINT)
    writer.field("surveyed", "D")
    writer.point(14.4, 50.1)
    writer.record(date(2020, 1, 2))
    _finish(writer, tmp_path, "dated", prj=False)
    feature = _by_key(_import(tmp_path / "dated.shp", crs="EPSG:4326"))["record:0"]
    assert feature.attributes["surveyed"] == "2020-01-02"


def test_a_pyshp_warning_is_a_note_without_the_folder_and_is_not_printed(tmp_path, capsys):
    shp = _point_shapefile(tmp_path, "warned")
    data = bytearray(shp.read_bytes())
    data[24:28] = struct.pack(">i", 60)  # the .shp header declares a size the file does not have
    shp.write_bytes(bytes(data))
    report = ShapefileReader().inspect(shp)
    captured = capsys.readouterr()
    assert str(tmp_path) not in captured.err and str(tmp_path) not in captured.out
    assert any("reported" in warning and str(tmp_path) not in warning for warning in report.warnings)


def test_a_broken_part_is_skipped_with_a_reason_and_the_record_is_not_a_feature(tmp_path):
    writer = shapefile.Writer(str(tmp_path / "parts"), shapeType=shapefile.POLYGON)
    writer.field("name", "C", size=10)
    writer.poly([OUTER_CW, HOLE_CCW])
    writer.record("broken")
    _finish(writer, tmp_path, "parts", prj=False)
    shp = tmp_path / "parts.shp"
    data = bytearray(shp.read_bytes())
    data[152:156] = struct.pack(
        "<i", 1
    )  # the first part starts at vertex 1, not at 0 (record content at 108)
    shp.write_bytes(bytes(data))
    report = ShapefileReader().inspect(shp)
    assert any("part starts that do not run from 0" in w for w in report.warnings)
    assert report.counts == {}


def test_a_shapefile_feature_over_the_vertex_limit_is_refused_and_named(tmp_path, monkeypatch):
    monkeypatch.setattr(context, "MAX_FEATURE_VERTICES", 3)
    path = _polygon_for_vertices(tmp_path)
    with pytest.raises(ValueError, match="MAX_FEATURE_VERTICES = 3"):
        ShapefileReader().inspect(path)


def test_the_shapefile_source_vertex_total_is_refused_and_named(tmp_path, monkeypatch):
    monkeypatch.setattr(context, "MAX_VERTICES", 5)
    path = _polygon_for_vertices(tmp_path)
    with pytest.raises(ValueError, match="MAX_VERTICES = 5"):
        ShapefileReader().inspect(path)


def _polygon_for_vertices(folder: Path) -> Path:
    writer = shapefile.Writer(str(folder / "big"), shapeType=shapefile.POLYGON)
    writer.field("name", "C", size=10)
    writer.poly([OUTER_CW])  # four open vertices
    writer.record("one")
    writer.poly([OUTER_CW])
    writer.record("two")
    return _finish(writer, folder, "big", prj=False)


# --- B5 and B11: OSM relations and the classification rules -------------------------------------------------


def test_an_untagged_inner_way_is_consumed_and_is_no_feature(tmp_path):
    elements = [*_square(1, 14.40, 50.10, 0.04), *_square(11, 14.41, 50.11, 0.01)]
    elements += [_way(21, [1, 2, 3, 4, 1]), _way(22, [11, 12, 13, 14, 11])]
    elements.append(
        _relation(23, [_member("outer", 21), _member("inner", 22)], type="multipolygon", building="yes")
    )
    report = _inspect_osm(_write_osm(tmp_path, _document(*elements)))
    assert report.counts == {"polygon": 1}


def test_an_inner_way_in_a_forest_relation_that_is_a_pond_stays_water(tmp_path):
    elements = [*_square(1, 14.40, 50.10, 0.04), *_square(11, 14.41, 50.11, 0.01)]
    elements += [_way(21, [1, 2, 3, 4, 1]), _way(22, [11, 12, 13, 14, 11], natural="water")]
    elements.append(
        _relation(23, [_member("outer", 21), _member("inner", 22)], type="multipolygon", landuse="forest")
    )
    path = _write_osm(tmp_path, _document(*elements))
    assert _inspect_osm(path).counts == {"polygon": 2}
    water = _by_key(_import(path, SourceKind.WATER, "EPSG:4326"))
    assert set(water) == {"way/22"}
    assert water["way/22"].subclass == "water"


def test_a_building_inner_way_of_a_forest_relation_stays_a_building(tmp_path):
    elements = [*_square(1, 14.40, 50.10, 0.04), *_square(11, 14.41, 50.11, 0.01)]
    elements += [_way(21, [1, 2, 3, 4, 1]), _way(22, [11, 12, 13, 14, 11], building="yes")]
    elements.append(
        _relation(23, [_member("outer", 21), _member("inner", 22)], type="multipolygon", landuse="forest")
    )
    path = _write_osm(tmp_path, _document(*elements))
    buildings = _by_key(_import(path, SourceKind.BUILDINGS, "EPSG:4326"))
    assert set(buildings) == {"way/22"}


def test_a_relation_with_its_own_tags_does_not_inherit_the_outer_way_tags(tmp_path):
    elements = [*_square(1, 14.40, 50.10, 0.04), _way(21, [1, 2, 3, 4, 1], building="yes")]
    elements.append(_relation(23, [_member("outer", 21)], type="multipolygon", landuse="forest"))
    path = _write_osm(tmp_path, _document(*elements))
    assert _inspect_osm(path).counts == {"polygon": 2}
    assert set(_by_key(_import(path, SourceKind.BUILDINGS, "EPSG:4326"))) == {"way/21"}


def test_a_relation_with_only_its_type_inherits_its_outer_way_tags(tmp_path):
    elements = [*_square(1, 14.40, 50.10, 0.04), _way(21, [1, 2, 3, 4, 1], building="yes")]
    elements.append(_relation(23, [_member("outer", 21)], type="multipolygon"))
    path = _write_osm(tmp_path, _document(*elements))
    assert set(_by_key(_import(path, SourceKind.BUILDINGS, "EPSG:4326"))) == {"relation/23"}


def test_an_inner_way_whose_classes_the_relation_has_is_consumed_and_no_feature(tmp_path):
    elements = [*_square(1, 14.40, 50.10, 0.04), *_square(11, 14.41, 50.11, 0.01)]
    elements += [_way(21, [1, 2, 3, 4, 1]), _way(22, [11, 12, 13, 14, 11], landuse="forest")]
    elements.append(
        _relation(23, [_member("outer", 21), _member("inner", 22)], type="multipolygon", landuse="forest")
    )
    assert _inspect_osm(_write_osm(tmp_path, _document(*elements))).counts == {"polygon": 1}


def test_an_empty_role_is_an_outer_ring(tmp_path):
    elements = [*_square(1, 14.40, 50.10, 0.04), _way(21, [1, 2, 3, 4, 1])]
    elements.append(_relation(23, [_member("", 21)], type="multipolygon", building="yes"))
    assert _inspect_osm(_write_osm(tmp_path, _document(*elements))).counts == {"polygon": 1}


def test_per_kind_limits_count_only_the_features_of_the_import_kind(tmp_path, monkeypatch):
    monkeypatch.setattr(context, "MAX_FEATURES", 2)
    nodes = [_node(i, 14.4 + i * 0.001, 50.1 + i * 0.001) for i in range(1, 10)]
    elements = [
        _way(31, [1, 2, 3, 1], waterway="river"),
        _way(32, [4, 5, 6, 4], waterway="river"),
        _way(33, [7, 8, 9, 7], waterway="ditch"),
        _way(40, [1, 2, 3, 4, 1], building="yes"),
    ]
    path = _write_osm(tmp_path, _document(*nodes, *elements))
    assert set(_by_key(_import(path, SourceKind.BUILDINGS, "EPSG:4326"))) == {"way/40"}
    with pytest.raises(ValueError, match="water features"):
        _import(path, SourceKind.WATER, "EPSG:4326")
    with pytest.raises(ValueError, match="water features"):
        _inspect_osm(path)


def test_every_key_a_rule_reads_is_in_its_reads():
    class Recording(dict):
        accessed: set = set()

        def __getitem__(self, key):
            self.accessed.add(key)
            return super().__getitem__(key)

        def get(self, key, default=None):
            self.accessed.add(key)
            return super().get(key, default)

        def __contains__(self, key):
            self.accessed.add(key)
            return super().__contains__(key)

    for rule in OSM_RULES:
        value = next(iter(rule.values)) if rule.values else "yes"
        tags = Recording({key: "yes" for key in rule.reads})
        tags[rule.tag] = value
        tags.accessed = set()
        rule.subclass(tags)
        assert tags.accessed <= rule.reads, f"{rule.tag} reads {tags.accessed - rule.reads}"


def test_the_reader_priority_keys_come_from_the_rules_and_include_water():
    assert osm_module._RULE_TAGS == frozenset().union(*(rule.reads for rule in OSM_RULES))
    assert "water" in osm_module._RULE_TAGS


def test_a_water_tag_that_is_the_forty_first_still_gives_the_subclass(tmp_path):
    extra = {f"k{i:02d}": "x" for i in range(40)}
    elements = [
        *_square(1, 14.40, 50.10, 0.04),
        _way(21, [1, 2, 3, 4, 1], **extra, natural="water", water="lake"),
    ]
    water = _by_key(_import(_write_osm(tmp_path, _document(*elements)), SourceKind.WATER, "EPSG:4326"))
    assert water["way/21"].subclass == "lake"


def test_a_closed_waterway_is_a_closed_line(tmp_path):
    elements = [*_square(1, 14.40, 50.10, 0.04), _way(21, [1, 2, 3, 4, 1], waterway="river")]
    report = _inspect_osm(_write_osm(tmp_path, _document(*elements)))
    assert report.counts == {"line": 1}


def test_a_closed_natural_wood_is_an_area(tmp_path):
    elements = [*_square(1, 14.40, 50.10, 0.04), _way(21, [1, 2, 3, 4, 1], natural="wood")]
    assert _inspect_osm(_write_osm(tmp_path, _document(*elements))).counts == {"polygon": 1}


def test_a_closed_tree_row_is_a_closed_line(tmp_path):
    elements = [*_square(1, 14.40, 50.10, 0.04), _way(21, [1, 2, 3, 4, 1], natural="tree_row")]
    assert _inspect_osm(_write_osm(tmp_path, _document(*elements))).counts == {"line": 1}


def test_a_closed_building_is_a_polygon_and_area_no_makes_a_landuse_a_line(tmp_path):
    building = [*_square(1, 14.40, 50.10, 0.04), _way(21, [1, 2, 3, 4, 1], building="yes")]
    assert _inspect_osm(_write_osm(tmp_path, _document(*building))).counts == {"polygon": 1}
    forest = [*_square(1, 14.40, 50.10, 0.04), _way(21, [1, 2, 3, 4, 1], landuse="forest", area="no")]
    assert _inspect_osm(_write_osm(tmp_path, _document(*forest), "forest.osm")).counts == {"line": 1}


def test_an_unclosed_building_way_is_skipped_with_a_counted_warning(tmp_path):
    elements = [*_square(1, 14.40, 50.10, 0.04), _way(21, [1, 2, 3], building="yes")]
    report = _inspect_osm(_write_osm(tmp_path, _document(*elements)))
    assert report.counts == {}
    assert any("1 feature(s) skipped: a building way that is not closed" in w for w in report.warnings)


def test_an_unclosed_building_way_in_a_multipolygon_is_consumed_not_skipped(tmp_path):
    elements = [
        *_square(1, 14.40, 50.10, 0.04),
        _way(
            21,
            [1, 2, 3],
        ),
        _way(22, [3, 4, 1]),
    ]
    elements.append(
        _relation(23, [_member("outer", 21), _member("outer", 22)], type="multipolygon", building="yes")
    )
    report = _inspect_osm(_write_osm(tmp_path, _document(*elements)))
    assert report.counts == {"polygon": 1}


def test_a_refused_element_limit_names_the_kind_on_inspect(tmp_path, monkeypatch):
    monkeypatch.setattr(context, "MAX_FEATURES", 1)
    elements = [_way(31, [1, 2, 3, 1], waterway="river"), _way(32, [4, 5, 6, 4], waterway="ditch")]
    nodes = [_node(i, 14.4 + i * 0.001, 50.1) for i in range(1, 7)]
    with pytest.raises(ValueError, match="water"):
        _inspect_osm(_write_osm(tmp_path, _document(*nodes, *elements)))


# --- B8: each reader parses a file once per import ----------------------------------------------------------


def test_a_shapefile_import_parses_once(tmp_path, monkeypatch):
    path = _point_shapefile(tmp_path, "once")
    calls = []
    original = shapefile_reader_module._parse_document

    def counting(shp):
        calls.append(shp)
        return original(shp)

    monkeypatch.setattr(shapefile_reader_module, "_parse_document", counting)
    _import(path, crs="EPSG:4326")
    assert len(calls) == 1


def test_an_osm_import_parses_once(tmp_path, monkeypatch):
    path = _write_osm(
        tmp_path, _document(*_square(1, 14.40, 50.10, 0.04), _way(21, [1, 2, 3, 4, 1], building="yes"))
    )
    calls = []
    original = osm_module._parse_document

    def counting(file_path, kind):
        calls.append(file_path)
        return original(file_path, kind)

    monkeypatch.setattr(osm_module, "_parse_document", counting)
    _import(path, SourceKind.BUILDINGS, "EPSG:4326")
    assert len(calls) == 1


def test_no_screen_finite_helper_is_left_in_the_features_module():
    assert not hasattr(features, "screen_finite")


def test_the_kind_of_an_import_is_visible_to_its_reader_and_none_outside():
    assert runner.import_kind() is None

"""T-150 Part B, fix round 2: a killing test for each surviving mutation of the focused re-review
(R-numbers), and the tests for its blockers and its should-fix items (B1, B2, S1, S2 and decisions 1 to 7
of the brief)."""

from __future__ import annotations

import math
import random
import struct
import subprocess
import sys
import time
from pathlib import Path

import pytest
import shapefile

from coypu_builder.domain import context
from coypu_builder.domain.context import OsmRule
from coypu_builder.domain.sources import SourceKind
from coypu_builder.io.vector import osm_xml as osm_module
from coypu_builder.io.vector import shapefile as shapefile_reader_module
from coypu_builder.io.vector.osm_xml import OsmXmlReader, _Element, _Stream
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
    vector_readers,
)


def _points(folder: Path, name: str = "pts", *, cpg: str | None = None) -> Path:
    writer = shapefile.Writer(str(folder / name), shapeType=shapefile.POINT)
    writer.field("name", "C", size=8)
    for i in range(3):
        writer.point(14.4 + i * 0.01, 50.1)
        writer.record(f"p{i}")
    return _finish(writer, folder, name, prj=False, cpg=cpg)


def _corrupt_points(folder: Path, name: str) -> Path:
    shp = _points(folder, name)
    data = bytearray(shp.read_bytes())
    data[24:28] = struct.pack(">i", 60)  # the .shp header declares a size the file does not have
    shp.write_bytes(bytes(data))
    return shp


class _Child:
    """A child element as the streaming parser hands it over: a tag and attributes."""

    def __init__(self, tag: str, **attrib: str) -> None:
        self.tag = tag
        self._attrib = attrib

    def get(self, key: str, default: str | None = None) -> str | None:
        return self._attrib.get(key, default)


# --- R01 to R12, R14 and the R-numbered survivors of the focused re-review ------------------------


def test_r01_an_element_at_the_depth_limit_is_read_and_one_level_deeper_is_refused(tmp_path):
    at_limit = _write_osm(tmp_path, '<osm><way id="1"><x><y/></x></way></osm>', "limit.osm")
    OsmXmlReader().inspect(at_limit)
    deeper = _write_osm(tmp_path, '<osm><way id="1"><x><y><z/></y></x></way></osm>', "deeper.osm")
    with pytest.raises(ValueError, match="OSM_MAX_DEPTH = 4"):
        OsmXmlReader().inspect(deeper)


def test_r02_no_element_still_holds_its_children_once_it_has_closed(tmp_path, monkeypatch):
    real_etree, common = osm_module._xml()
    closing_children: list[int] = []

    class _SpyTree:
        @staticmethod
        def iterparse(*args, **kwargs):
            for event, elem in real_etree.iterparse(*args, **kwargs):
                if event == "end":
                    closing_children.append(len(elem))
                yield event, elem

    monkeypatch.setattr(osm_module, "_xml", lambda: (_SpyTree, common))
    path = _write_osm(tmp_path, _document(*_square(1, 14.4, 50.1), _way(9, [1, 2, 3, 4, 1], building="yes")))
    OsmXmlReader().inspect(path)
    assert closing_children
    assert max(closing_children) == 0


def test_r05_an_element_with_exactly_the_tag_limit_is_read_and_one_more_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(osm_module, "OSM_MAX_TAGS", 3)
    exact = _write_osm(tmp_path, _document(_node(1, 14.4, 50.1, a="1", b="2", c="3")), "exact.osm")
    OsmXmlReader().inspect(exact)
    over = _write_osm(tmp_path, _document(_node(1, 14.4, 50.1, a="1", b="2", c="3", d="4")), "over.osm")
    with pytest.raises(ValueError, match="OSM_MAX_TAGS = 3"):
        OsmXmlReader().inspect(over)


def test_r10_a_way_of_three_references_is_not_closed_so_an_open_building_is_skipped(tmp_path):
    path = _write_osm(
        tmp_path,
        _document(_node(1, 14.4, 50.1), _node(2, 14.41, 50.1), _way(9, [1, 2, 1], building="yes")),
    )
    report = OsmXmlReader().inspect(path)
    assert report.counts == {}
    assert any("a building way that is not closed" in warning for warning in report.warnings)


def test_r11_a_longitude_beyond_180_degrees_is_skipped_with_a_warning(tmp_path):
    path = _write_osm(tmp_path, _document(_node(1, 181.0, 50.1, building="yes")))
    report = OsmXmlReader().inspect(path)
    assert report.counts == {}
    assert any("longitude and latitude range" in warning for warning in report.warnings)


def test_r12_a_repeated_node_id_is_refused_naming_the_type_and_the_id(tmp_path):
    path = _write_osm(tmp_path, _document(_node(7, 14.4, 50.1), _node(7, 14.5, 50.1)))
    with pytest.raises(ValueError, match="repeats the node id 7"):
        OsmXmlReader().inspect(path)


def test_r48_a_repeated_way_id_is_refused_naming_the_type_and_the_id(tmp_path):
    path = _write_osm(
        tmp_path,
        _document(
            *_square(1, 14.4, 50.1), _way(9, [1, 2, 3, 4, 1]), _way(9, [1, 2, 3, 4, 1], building="yes")
        ),
    )
    with pytest.raises(ValueError, match="repeats the way id 9"):
        OsmXmlReader().inspect(path)


def test_r49_a_repeated_relation_id_is_refused_naming_the_type_and_the_id(tmp_path):
    path = _write_osm(tmp_path, _document(_relation(5, [], building="yes"), _relation(5, [], building="yes")))
    with pytest.raises(ValueError, match="repeats the relation id 5"):
        OsmXmlReader().inspect(path)


def test_a_way_naming_a_node_not_yet_read_is_skipped_with_the_nodes_first_hint(tmp_path):
    path = _write_osm(tmp_path, _document(_way(9, [1, 2, 3, 4, 1], building="yes"), *_square(1, 14.4, 50.1)))
    report = OsmXmlReader().inspect(path)
    assert any("OSM XML must list nodes before ways and relations" in warning for warning in report.warnings)


def test_r14_a_single_ring_is_an_exterior_and_never_pairs_with_itself(tmp_path):
    writer = shapefile.Writer(str(tmp_path / "one"), shapeType=shapefile.POLYGON)
    writer.field("name", "C", size=8)
    writer.poly([OUTER_CW])
    writer.record("one")
    shp = _finish(writer, tmp_path, "one", prj=False)
    feature = _by_key(_import(shp, crs="EPSG:4326"))["record:0"]
    assert list(feature.polygons) == [0]
    assert len(feature.parts) == 1


def test_r17_a_shx_whose_size_is_not_100_plus_8_for_each_shape_is_refused(tmp_path):
    shp = _points(tmp_path, "remainder")
    shx = shp.with_suffix(".shx")
    shx.write_bytes(shx.read_bytes() + b"\x00\x00\x00")
    with pytest.raises(ValueError, match="not 100 plus 8 for each shape"):
        ShapefileReader().inspect(shp)


def test_r19_a_shx_offset_inside_the_shp_header_is_refused(tmp_path):
    shp = _points(tmp_path, "offset")
    shx = shp.with_suffix(".shx")
    data = bytearray(shx.read_bytes())
    data[100:104] = struct.pack(">i", 10)  # the first record's offset: 10 words, which is byte 20
    shx.write_bytes(bytes(data))
    with pytest.raises(ValueError, match="inside the .shp header"):
        ShapefileReader().inspect(shp)


def test_r22_a_cpg_of_sixty_four_bytes_is_read_and_sixty_five_is_refused(tmp_path):
    exact = _points(tmp_path, "exact", cpg="UTF-8" + " " * 59)
    assert len(exact.with_suffix(".cpg").read_bytes()) == 64
    ShapefileReader().inspect(exact)
    over = _points(tmp_path, "over", cpg="UTF-8" + " " * 60)
    assert len(over.with_suffix(".cpg").read_bytes()) == 65
    with pytest.raises(ValueError, match="more than the limit of 64 bytes"):
        ShapefileReader().inspect(over)


def test_r23_a_pyshp_warning_note_holds_neither_the_folder_nor_its_drive(tmp_path):
    shp = _corrupt_points(tmp_path, "warned")
    report = ShapefileReader().inspect(shp)
    notes = [warning for warning in report.warnings if "reported" in warning]
    assert notes
    for note in notes:
        assert str(tmp_path.parent) not in note
        assert tmp_path.anchor not in note


def test_r23_pyshp_warnings_are_not_printed_under_the_default_warning_filter(tmp_path):
    shp = _corrupt_points(tmp_path, "printed")
    code = (
        "import sys\n"
        "from pathlib import Path\n"
        "from coypu_builder.io.vector.shapefile import ShapefileReader\n"
        "ShapefileReader().inspect(Path(sys.argv[1]))\n"
    )
    result = subprocess.run(
        [sys.executable, "-W", "default", "-c", code, str(shp)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""


def test_r28_a_memory_error_passes_through_the_shapefile_reader_unchanged(tmp_path, monkeypatch):
    shp = _points(tmp_path, "memory")

    def _exhausted(*args, **kwargs):
        raise MemoryError

    monkeypatch.setattr(shapefile_reader_module, "_records", _exhausted)
    with pytest.raises(MemoryError):
        ShapefileReader().inspect(shp)


def test_r37_an_osm_rule_must_read_the_tag_it_classifies_by():
    with pytest.raises(ValueError, match="must be in its reads"):
        OsmRule(SourceKind.BUILDINGS, "building", None, reads=frozenset({"landuse"}))


def test_r46_a_byte_order_mark_in_the_prj_and_the_cpg_is_ignored(tmp_path):
    shp = _points(tmp_path, "bom")
    shp.with_suffix(".prj").write_bytes(("\ufeff" + WGS84_PRJ).encode("utf-8"))
    shp.with_suffix(".cpg").write_bytes("\ufeffUTF-8".encode())
    report = ShapefileReader().inspect(shp)
    assert report.declared_crs == "EPSG:4326"
    assert not any("does not read" in warning or "is read as" in warning for warning in report.warnings)


# --- B1, decision 1: a relation's member ways are de-duplicated, then summed ---


def test_d1_a_relation_repeating_one_long_way_is_read_once_with_its_first_role(tmp_path):
    members = [_member("outer", 9)] * (osm_module.OSM_MAX_MEMBERS - 1)
    path = _write_osm(
        tmp_path,
        _document(
            *_square(1, 14.4, 50.1),
            _way(9, [1, 2, 3, 4, 1]),
            _relation(5, [*members, _member("inner", 9)], type="multipolygon", building="yes"),
        ),
    )
    feature = _by_key(_import(path, SourceKind.BUILDINGS, "EPSG:4326"))["relation/5"]
    assert len(feature.parts) == 1


def test_d1_distinct_member_ways_over_max_feature_vertices_are_refused_before_joining(tmp_path, monkeypatch):
    monkeypatch.setattr(context, "MAX_FEATURE_VERTICES", 10)
    path = _write_osm(
        tmp_path,
        _document(
            *_square(1, 14.4, 50.1),
            *_square(5, 14.5, 50.1),
            *_square(9, 14.6, 50.1),
            _way(9, [1, 2, 3, 4, 1]),
            _way(10, [5, 6, 7, 8, 5]),
            _way(11, [9, 10, 11, 12, 9]),
            # untagged, so only the check before the joins can refuse it
            _relation(
                5, [_member("outer", 9), _member("outer", 10), _member("outer", 11)], type="multipolygon"
            ),
        ),
    )
    with pytest.raises(ValueError, match="MAX_FEATURE_VERTICES = 10"):
        OsmXmlReader().inspect(path)


# --- B2, decision 2: ring nesting is bounded by MAX_NESTING_PAIRS ---------------------------------


def _concentric_squares(count: int, start: float, step: float, offset: float = 0.0) -> list[list[tuple]]:
    centre_x, centre_y = 14.4, 50.1
    rings = []
    for k in range(count):
        half = start - k * step - offset
        rings.append(
            [
                (centre_x - half, centre_y - half),
                (centre_x + half, centre_y - half),
                (centre_x + half, centre_y + half),
                (centre_x - half, centre_y + half),
                (centre_x - half, centre_y - half),
            ]
        )
    return rings


def test_d2_eight_thousand_concentric_shapefile_rings_are_refused_naming_max_nesting_pairs(tmp_path):
    writer = shapefile.Writer(str(tmp_path / "rings"), shapeType=shapefile.POLYGON)
    writer.field("name", "C", size=8)
    writer.poly(_concentric_squares(8000, 0.4, 0.00004))
    writer.record("rings")
    shp = _finish(writer, tmp_path, "rings", prj=False)
    with pytest.raises(ValueError, match="MAX_NESTING_PAIRS = 1000000"):
        ShapefileReader().inspect(shp)


def test_d2_concentric_osm_rings_are_refused_naming_max_nesting_pairs(tmp_path):
    elements, members, node_id, way_id = [], [], 0, 0
    for role, rings in (
        ("outer", _concentric_squares(2000, 0.4, 0.0001)),
        ("inner", _concentric_squares(2000, 0.4, 0.0001, offset=0.00005)),
    ):
        for ring in rings:
            refs = []
            for lon, lat in ring[:-1]:
                node_id += 1
                elements.append(_node(node_id, lon, lat))
                refs.append(node_id)
            way_id += 1
            elements.append(_way(way_id, [*refs, refs[0]]))
            members.append(_member(role, way_id))
    elements.append(_relation(900, members, type="multipolygon", building="yes"))
    path = _write_osm(tmp_path, _document(*elements))
    with pytest.raises(ValueError, match="MAX_NESTING_PAIRS = 1000000"):
        OsmXmlReader().inspect(path)


# --- S1, decision 3: a ring touching its parent at its first vertex nests as its control ---

TOUCHING = {
    "hole_at_an_exterior_corner": (
        [("outer", OUTER_CW), ("inner", [(14.40, 50.05), (14.42, 50.06), (14.42, 50.07), (14.40, 50.05)])],
        [("outer", OUTER_CW), ("inner", [(14.42, 50.06), (14.42, 50.07), (14.40, 50.05), (14.42, 50.06)])],
        ([0], 2),
    ),
    "hole_at_a_mid_edge_t_junction": (
        [("outer", OUTER_CW), ("inner", [(14.40, 50.07), (14.42, 50.075), (14.42, 50.065), (14.40, 50.07)])],
        [("outer", OUTER_CW), ("inner", [(14.42, 50.075), (14.42, 50.065), (14.40, 50.07), (14.42, 50.075)])],
        ([0], 2),
    ),
    "island_touching_its_hole_at_the_first_vertex": (
        [
            ("outer", OUTER_CW),
            ("inner", HOLE_CCW),
            ("outer", [(14.41, 50.06), (14.415, 50.062), (14.415, 50.068), (14.41, 50.06)]),
        ],
        [
            ("outer", OUTER_CW),
            ("inner", HOLE_CCW),
            ("outer", [(14.415, 50.062), (14.415, 50.068), (14.41, 50.06), (14.415, 50.062)]),
        ],
        ([0, 2], 3),
    ),
}


def _shapefile_structure(folder: Path, rings: list, name: str) -> tuple[list[int], int]:
    writer = shapefile.Writer(str(folder / name), shapeType=shapefile.POLYGON)
    writer.field("name", "C", size=8)
    writer.poly([list(ring) for _, ring in rings])
    writer.record("r")
    shp = _finish(writer, folder, name, prj=False)
    feature = _by_key(_import(shp, crs="EPSG:4326"))["record:0"]
    return list(feature.polygons), len(feature.parts)


def _osm_structure(folder: Path, rings: list, name: str) -> tuple[list[int], int]:
    elements, members, node_id, way_id = [], [], 0, 0
    for role, ring in rings:
        refs = []
        for lon, lat in ring[:-1]:
            node_id += 1
            elements.append(_node(node_id, lon, lat))
            refs.append(node_id)
        way_id += 1
        elements.append(_way(way_id, [*refs, refs[0]]))
        members.append(_member(role, way_id))
    elements.append(_relation(900, members, type="multipolygon", building="yes"))
    path = _write_osm(folder, _document(*elements), f"{name}.osm")
    feature = _by_key(_import(path, SourceKind.BUILDINGS, "EPSG:4326"))["relation/900"]
    return list(feature.polygons), len(feature.parts)


@pytest.mark.parametrize("case", sorted(TOUCHING))
def test_s1_a_touching_ring_nests_as_its_interior_first_control_does_in_a_shapefile(tmp_path, case):
    touching, control, expected = TOUCHING[case]
    assert _shapefile_structure(tmp_path, touching, f"{case}-touch") == expected
    assert _shapefile_structure(tmp_path, control, f"{case}-control") == expected


@pytest.mark.parametrize("case", sorted(TOUCHING))
def test_s1_a_touching_ring_nests_as_its_interior_first_control_does_in_an_osm_relation(tmp_path, case):
    touching, control, expected = TOUCHING[case]
    assert _osm_structure(tmp_path, touching, f"{case}-touch") == expected
    assert _osm_structure(tmp_path, control, f"{case}-control") == expected


# --- S2, decision 4: stored ways, relation ids and tags are bounded ---


def test_d4_a_way_with_fewer_than_two_references_is_not_stored():
    stream = _Stream("extract.osm", None)
    way = _Element("way", {"id": "9"})
    way.add(_Child("nd", ref="1"))
    stream.element(way)
    assert 9 not in stream.ways
    assert stream.skipped == {"a way with fewer than two nodes": 1}


def test_d4_an_element_keeps_the_tags_its_rules_read_and_the_first_thirty_two_others():
    rule_key = sorted(osm_module._RULE_TAGS)[0]
    way = _Element("way", {"id": "9"})
    way.add(_Child("tag", k=rule_key, v="x"))
    for index in range(context.MAX_ATTRIBUTES + 8):
        way.add(_Child("tag", k=f"other{index}", v="v"))
    assert len(way.tags) == 1 + context.MAX_ATTRIBUTES
    assert rule_key in way.tags
    assert f"other{context.MAX_ATTRIBUTES - 1}" in way.tags
    assert f"other{context.MAX_ATTRIBUTES}" not in way.tags
    assert way.overflow == 8
    stream = _Stream("extract.osm", None)
    stream.element(way)
    assert stream.dropped == 8


def test_d4_each_relation_id_counts_one_unit_against_max_vertices(monkeypatch):
    monkeypatch.setattr(context, "MAX_VERTICES", 2)
    stream = _Stream("extract.osm", None)
    for ident in ("1", "2"):
        stream.element(_Element("relation", {"id": ident}))
    with pytest.raises(ValueError, match="MAX_VERTICES = 2"):
        stream.element(_Element("relation", {"id": "3"}))


def test_d4_each_empty_way_counts_at_least_one_unit_against_max_vertices(monkeypatch):
    monkeypatch.setattr(context, "MAX_VERTICES", 2)
    stream = _Stream("extract.osm", None)
    for ident in ("1", "2"):
        stream.element(_Element("way", {"id": ident}))
    with pytest.raises(ValueError, match="MAX_VERTICES = 2"):
        stream.element(_Element("way", {"id": "3"}))


def _shuffled_member_document(folder: Path, count: int, name: str) -> Path:
    random.seed(3)
    # The nodes lie on a circle, so the ring the ways join is a simple, valid polygon.
    nodes = [
        _node(
            i + 1,
            14.4 + 0.05 * math.cos(2 * math.pi * i / count),
            50.1 + 0.05 * math.sin(2 * math.pi * i / count),
        )
        for i in range(count)
    ]
    ways = []
    for i in range(count):
        a, b = i + 1, (i + 1) % count + 1
        if random.random() < 0.5:
            a, b = b, a
        ways.append(_way(count + i + 1, [a, b]))
    random.shuffle(ways)
    members = [_member("outer", count + i + 1) for i in range(count)]
    return _write_osm(
        folder, _document(*nodes, *ways, _relation(1, members, type="multipolygon", building="yes")), name
    )


def test_a_self_crossing_ring_is_kept_the_same_on_every_platform(tmp_path):
    """Regression for the CI failure on Windows: the ring of 20 000 shuffled ways crosses itself over a grid,
    so its true area is zero, and its rounding residue used to decide whether the relation was kept. The
    area is now an exact sum, so the relation is kept on every platform."""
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
        tmp_path,
        _document(*nodes, *ways, _relation(1, members, type="multipolygon", building="yes")),
        "grid.osm",
    )
    assert OsmXmlReader().inspect(path).counts == {"polygon": 1}


def _best_time(path: Path) -> float:
    best = float("inf")
    for _ in range(2):
        started = time.perf_counter()
        OsmXmlReader().inspect(path)
        best = min(best, time.perf_counter() - started)
    return best


def test_twenty_thousand_shuffled_member_ways_take_under_six_times_five_thousand(tmp_path):
    """Linearity, not an absolute time: the join of 20 000 ways must cost under six times that of 5 000."""
    small = _shuffled_member_document(tmp_path, 5000, "small.osm")
    large = _shuffled_member_document(tmp_path, osm_module.OSM_MAX_MEMBERS, "large.osm")
    assert OsmXmlReader().inspect(large).counts == {"polygon": 1}
    assert _best_time(large) < 6 * _best_time(small)


# --- decision 5, decision 6: the lake outer way and the shared kind -------------------------------


def test_d6_a_lake_outer_way_of_the_relations_kind_is_consumed_whatever_its_subclass(tmp_path):
    path = _write_osm(
        tmp_path,
        _document(
            *_square(1, 14.4, 50.1, 0.04),
            _way(9, [1, 2, 3, 4, 1], natural="water"),
            _relation(10, [_member("outer", 9)], type="multipolygon", natural="water", water="lake"),
        ),
    )
    assert OsmXmlReader().inspect(path).counts == {"polygon": 1}


def test_d7_a_record_of_an_unknown_shape_type_is_refused_naming_the_type(tmp_path):
    shp = _points(tmp_path, "unknown")
    data = bytearray(shp.read_bytes())
    # the first record's content starts at byte 108, with its shape type
    data[108:112] = struct.pack("<i", 99)
    shp.write_bytes(bytes(data))
    with pytest.raises(ValueError, match="has a record of unknown shape type 99"):
        ShapefileReader().inspect(shp)

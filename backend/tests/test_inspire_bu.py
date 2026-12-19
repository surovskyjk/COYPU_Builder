"""T-154 B, criteria 1 and 3 and the fix round 1 rules: the INSPIRE BU reader on synthetic answers in the
schema's shape, with the attribute names the live probe confirmed (`numberOfFloorsAboveGround`, and `parts`
links that name a part by the `Id` of a GetFeatureById query). Everything here is built in the test; no real
response is used."""

from __future__ import annotations

import time
import tracemalloc
from pathlib import Path

import pytest

from coypu_io_gis import jobs
from coypu_io_gis.vector import inspire_bu
from coypu_io_gis.vector.inspire_bu import InspireBuReader, parse_answer, parse_file
from coypu_io_gis.vector.packed import north_first, unpack_raws
from coypu_model.sources import SourceKind

SRS = "urn:ogc:def:crs:EPSG::5514"
XML_DECL = '<?xml version="1.0" encoding="UTF-8"?>\n'


def root_open(srs: str | None = SRS) -> str:
    srs_attribute = f' srsName="{srs}"' if srs is not None else ""
    return (
        '<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" '
        'xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:xlink="http://www.w3.org/1999/xlink" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
        'xmlns:bu-base="http://inspire.ec.europa.eu/schemas/bu-base/4.0" '
        'xmlns:bu-core2d="http://inspire.ec.europa.eu/schemas/bu-core2d/4.0"'
        f"{srs_attribute}>"
    )


def answer(*features: str, srs: str | None = SRS) -> str:
    """A WFS answer. The root carries the CRS, as a real answer's bounding envelope does, unless `srs` is
    None, which is an empty answer's form (the probe of 2026-12-07)."""
    return XML_DECL + root_open(srs) + "".join(features) + "</wfs:FeatureCollection>"


def polygon_of(positions: str, srs_dimension: str | None = "2", srs: str = SRS) -> str:
    dimension = f' srsDimension="{srs_dimension}"' if srs_dimension is not None else ""
    return (
        f'<gml:Polygon srsName="{srs}"><gml:exterior><gml:LinearRing>'
        f"<gml:posList{dimension}>{positions}</gml:posList>"
        "</gml:LinearRing></gml:exterior></gml:Polygon>"
    )


def square(x0: float, y0: float, x1: float, y1: float, srs: str = SRS) -> str:
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    return polygon_of(" ".join(f"{x:.3f} {y:.3f}" for x, y in corners), srs=srs)


def point(x: float, y: float) -> str:
    return f'<gml:Point srsName="{SRS}"><gml:pos srsDimension="2">{x:g} {y:g}</gml:pos></gml:Point>'


def part_link(identifier: str) -> str:
    return (
        "https://services.cuzk.gov.cz/wfs/inspire-bu-wfs.asp?service=WFS&amp;request=GetFeatureById"
        f"&amp;typeName=bu:BuildingPart&amp;Id={identifier}"
    )


def feature(
    kind: str,
    gml_id: str | None,
    geometry: str = "",
    floors: int | str | None = None,
    *,
    nil: bool = False,
    links: tuple[str, ...] = (),
) -> str:
    body: list[str] = []
    if geometry:
        body.append(f"<bu-core2d:geometry2D>{geometry}</bu-core2d:geometry2D>")
    body.extend(f'<bu-base:parts xlink:href="{href}"/>' for href in links)
    if nil:
        body.append('<bu-core2d:numberOfFloorsAboveGround xsi:nil="true"/>')
    elif floors is not None:
        body.append(f"<bu-core2d:numberOfFloorsAboveGround>{floors}</bu-core2d:numberOfFloorsAboveGround>")
    attribute = f' gml:id="{gml_id}"' if gml_id is not None else ""
    return f"<bu-core2d:{kind}{attribute}>{''.join(body)}</bu-core2d:{kind}>"


def write(tmp_path: Path, text: str, name: str = "answer.gml") -> Path:
    path = tmp_path / name
    path.write_bytes(text.encode("utf-8"))
    return path


def raws_of(parsed) -> dict:
    return {raw.key: raw for raw in unpack_raws(parsed.packed)}


def x_range(raw) -> tuple[float, float]:
    lows = [float(ring[:, 0].min()) for polygon in raw.polygons for ring in polygon]
    highs = [float(ring[:, 0].max()) for polygon in raw.polygons for ring in polygon]
    return min(lows), max(highs)


def texts(parsed) -> list[str]:
    """The English of the parse's messages, each a keyed `MessageRef` since T-250."""
    return [message.message for message in parsed.messages]


def skipped(parsed) -> list[str]:
    return [message for message in texts(parsed) if "skipped" in message or "drawn as" in message]


# --- criterion 1: footprints, floors, parts ---------------------------------------------------------------


def test_a_building_keeps_its_footprint_and_its_floors(tmp_path):
    parsed = parse_file(write(tmp_path, answer(feature("Building", "B1", square(0, 0, 10, 10), floors=4))))
    raws = raws_of(parsed)
    assert list(raws) == ["B1"]
    assert raws["B1"].attributes == {"floors": 4}
    assert len(raws["B1"].polygons) == 1
    assert (parsed.declared_crs, parsed.axis_order) == ("EPSG:5514", "EN")


def test_a_building_with_no_floor_count_or_a_nil_one_has_no_floors_attribute(tmp_path):
    parsed = parse_file(
        write(
            tmp_path,
            answer(
                feature("Building", "B2", square(0, 0, 10, 10)),
                feature("Building", "B3", square(20, 0, 30, 10), nil=True),
                feature("Building", "B4", square(40, 0, 50, 10), floors=0),
            ),
        )
    )
    assert {key: raw.attributes for key, raw in raws_of(parsed).items()} == {"B2": {}, "B3": {}, "B4": {}}


def test_a_floor_count_of_five_thousand_digits_is_no_count_and_does_not_refuse_the_answer(tmp_path):
    parsed = parse_file(
        write(tmp_path, answer(feature("Building", "B5", square(0, 0, 10, 10), floors="1" * 5000)))
    )
    assert raws_of(parsed)["B5"].attributes == {}


def test_a_parts_footprint_is_drawn_as_the_part_and_its_building_is_not_drawn_in_either_order(tmp_path):
    part_one = feature("BuildingPart", "BP1", square(100, 100, 110, 110))
    part_two = feature("BuildingPart", "BP2", square(120, 100, 130, 110), floors=7)
    building = feature("Building", "B6", floors=5, links=(part_link("BP1"), part_link("BP2")))
    for features in ((part_one, part_two, building), (building, part_one, part_two)):
        parsed = parse_file(write(tmp_path, answer(*features)))
        raws = raws_of(parsed)
        assert sorted(raws) == ["BP1", "BP2"]
        assert raws["BP2"].attributes == {"floors": 7, "building_id": "B6"}
        assert raws["BP1"].attributes == {"floors": 5, "building_id": "B6"}
        assert any("1 building(s) drawn as their parts" in m for m in texts(parsed))


def test_a_part_with_no_floor_count_takes_the_highest_count_of_the_buildings_that_name_it(tmp_path):
    parsed = parse_file(
        write(
            tmp_path,
            answer(
                feature("BuildingPart", "BP3", square(0, 0, 4, 4)),
                feature("Building", "B7", floors=3, links=(part_link("BP3"),)),
                feature("Building", "B8", floors=9, links=(part_link("BP3"),)),
            ),
        )
    )
    raws = raws_of(parsed)
    assert list(raws) == ["BP3"]
    assert raws["BP3"].attributes == {"floors": 9, "building_id": "B7"}


def test_a_building_part_with_its_own_geometry_is_a_feature_of_its_own(tmp_path):
    parsed = parse_file(write(tmp_path, answer(feature("BuildingPart", "BP4", square(0, 0, 4, 4), floors=2))))
    assert list(raws_of(parsed)) == ["BP4"]
    assert raws_of(parsed)["BP4"].attributes == {"floors": 2}


def test_a_building_whose_only_named_part_was_skipped_as_degenerate_is_drawn_whole(tmp_path):
    degenerate = polygon_of("0 0 1 1")  # two positions: no ring of three vertices
    parsed = parse_file(
        write(
            tmp_path,
            answer(
                feature("BuildingPart", "BP5", degenerate),
                feature("Building", "B9", square(0, 0, 9, 9), floors=4, links=(part_link("BP5"),)),
            ),
        )
    )
    raws = raws_of(parsed)
    assert list(raws) == ["B9"]
    assert raws["B9"].attributes == {"floors": 4}
    assert not any("drawn as their parts" in m for m in texts(parsed))


def test_a_link_to_an_absent_part_leaves_its_building_drawn_whole(tmp_path):
    parsed = parse_file(
        write(
            tmp_path,
            answer(feature("Building", "B10", square(0, 0, 9, 9), floors=2, links=(part_link("NOPE"),))),
        )
    )
    assert raws_of(parsed)["B10"].attributes == {"floors": 2}


def test_a_building_with_one_annex_part_keeps_its_remainder_and_the_part_is_drawn(tmp_path):
    parsed = parse_file(
        write(
            tmp_path,
            answer(
                feature("BuildingPart", "BP6", square(0, 0, 50, 100)),
                feature("Building", "B11", square(0, 0, 100, 100), floors=4, links=(part_link("BP6"),)),
            ),
        )
    )
    raws = raws_of(parsed)
    assert sorted(raws) == ["B11", "BP6"]
    assert x_range(raws["B11"]) == (50.0, 100.0)  # the remainder east of the annex
    assert raws["B11"].attributes == {"floors": 4}
    assert raws["BP6"].attributes == {"floors": 4, "building_id": "B11"}


def test_a_building_with_two_annex_parts_keeps_the_remainder_beyond_both(tmp_path):
    parsed = parse_file(
        write(
            tmp_path,
            answer(
                feature("BuildingPart", "BP6a", square(0, 0, 50, 100)),
                feature("BuildingPart", "BP6b", square(50, 0, 80, 100)),
                feature(
                    "Building",
                    "B11a",
                    square(0, 0, 100, 100),
                    floors=4,
                    links=(part_link("BP6a"), part_link("BP6b")),
                ),
            ),
        )
    )
    raws = raws_of(parsed)
    assert x_range(raws["B11a"]) == (80.0, 100.0)  # beyond both annexes, not beyond the first alone


def test_a_building_over_the_link_limit_supplies_no_building_id_to_a_part_it_names(tmp_path):
    links = (part_link("BP14"),) + tuple(part_link(f"Q{index}") for index in range(700))
    parsed = parse_file(
        write(
            tmp_path,
            answer(
                feature("BuildingPart", "BP14", square(0, 0, 4, 4)),
                feature("Building", "B34", floors=5, links=links),
            ),
        )
    )
    assert raws_of(parsed)["BP14"].attributes == {}
    assert any("names more than MAX_FOOTPRINT_PARTS = 700 parts; it is skipped" in m for m in texts(parsed))


def test_a_remainder_under_five_per_cent_of_the_footprint_is_not_drawn(tmp_path):
    parsed = parse_file(
        write(
            tmp_path,
            answer(
                feature("BuildingPart", "BP7", square(0, 0, 96, 100)),
                feature("Building", "B12", square(0, 0, 100, 100), floors=4, links=(part_link("BP7"),)),
            ),
        )
    )
    assert sorted(raws_of(parsed)) == ["BP7"]  # the strip of 4 m by 100 m is 4 per cent: below the share


def test_a_remainder_of_one_square_metre_or_less_is_not_drawn_and_a_larger_one_is(tmp_path):
    # A 10 m² footprint: 5 % is 0.5 m², so only the one-square-metre rule keeps this 0.8 m² remainder out.
    sliver = answer(
        feature("BuildingPart", "BP8", square(0, 0, 9.2, 1)),
        feature("Building", "B13", square(0, 0, 10, 1), floors=4, links=(part_link("BP8"),)),
    )
    parsed = parse_file(write(tmp_path, sliver))
    assert sorted(raws_of(parsed)) == ["BP8"]
    # A 20 m² footprint: 5 % is 1 m², and this 1.2 m² remainder is above both limits.
    larger = answer(
        feature("BuildingPart", "BP9", square(0, 0, 18.8, 1)),
        feature("Building", "B14", square(0, 0, 20, 1), floors=4, links=(part_link("BP9"),)),
    )
    parsed = parse_file(write(tmp_path, larger, "larger.gml"))
    assert sorted(raws_of(parsed)) == ["B14", "BP9"]


def test_a_point_only_building_that_its_parts_represent_is_not_counted_as_skipped(tmp_path):
    parsed = parse_file(
        write(
            tmp_path,
            answer(
                feature("BuildingPart", "BP10", square(0, 0, 4, 4)),
                feature("Building", "B15", point(2, 2), floors=2, links=(part_link("BP10"),)),
            ),
        )
    )
    assert list(raws_of(parsed)) == ["BP10"]
    assert not any("skipped" in m for m in texts(parsed))
    assert any("1 building(s) drawn as their parts, not whole" in m for m in texts(parsed))


def test_a_point_only_building_with_no_drawn_part_is_skipped_and_counted(tmp_path):
    parsed = parse_file(write(tmp_path, answer(feature("Building", "B16", point(5, 5), floors=2))))
    assert raws_of(parsed) == {}
    assert any(
        "1 feature(s) skipped: feature with a point geometry only is skipped" in m for m in texts(parsed)
    )


def test_a_building_whose_links_name_no_part_in_the_answer_is_skipped_and_counted(tmp_path):
    parsed = parse_file(write(tmp_path, answer(feature("Building", "B17", links=(part_link("NOPE"),)))))
    assert raws_of(parsed) == {}
    assert any(
        "1 feature(s) skipped: building has no footprint, and none of the parts its links name was drawn" in m
        for m in texts(parsed)
    )


def test_a_point_only_building_naming_a_degenerate_part_is_skipped_with_the_drawn_part_reason(tmp_path):
    degenerate = polygon_of("0 0 1 1")  # two positions: the part has no footprint and is not drawn
    parsed = parse_file(
        write(
            tmp_path,
            answer(
                feature("BuildingPart", "BP13", degenerate),
                feature("Building", "B17b", point(2, 2), floors=2, links=(part_link("BP13"),)),
            ),
        )
    )
    assert raws_of(parsed) == {}
    assert any(
        "1 feature(s) skipped: building has no footprint, and none of the parts its links name was drawn" in m
        for m in texts(parsed)
    )
    assert not any("drawn as their parts" in m for m in texts(parsed))


def test_a_building_naming_more_than_the_part_limit_is_skipped_and_counted(tmp_path):
    links = tuple(part_link(f"P{index}") for index in range(701))
    parsed = parse_file(write(tmp_path, answer(feature("Building", "B18", links=links))))
    assert raws_of(parsed) == {}
    assert any("names more than MAX_FOOTPRINT_PARTS = 700 parts" in m for m in texts(parsed))


def test_a_link_names_its_part_in_any_case_and_by_fragment(tmp_path):
    upper = part_link("BP11").replace("&amp;Id=", "&amp;ID=")
    parsed = parse_file(
        write(
            tmp_path,
            answer(
                feature("BuildingPart", "BP11", square(0, 0, 2, 2)),
                feature("BuildingPart", "BP12", square(10, 0, 12, 2)),
                feature("Building", "B19", links=(upper,), floors=6),
                feature("Building", "B20", links=("https://services.cuzk.gov.cz/x#BP12",), floors=2),
            ),
        )
    )
    raws = raws_of(parsed)
    assert sorted(raws) == ["BP11", "BP12"]
    assert raws["BP11"].attributes == {"floors": 6, "building_id": "B19"}
    assert raws["BP12"].attributes == {"floors": 2, "building_id": "B20"}


def test_a_feature_without_a_gml_id_is_skipped_and_a_repeated_id_keeps_the_first(tmp_path):
    parsed = parse_file(
        write(
            tmp_path,
            answer(
                feature("Building", None, square(0, 0, 2, 2), floors=1),
                feature("Building", "B21", square(0, 0, 2, 2), floors=1),
                feature("Building", "B21", square(50, 50, 52, 52), floors=9),
            ),
        )
    )
    raws = raws_of(parsed)
    assert list(raws) == ["B21"]
    assert raws["B21"].attributes == {"floors": 1}
    assert any("1 feature(s) skipped: feature has no gml:id" in m for m in texts(parsed))
    assert any("feature id is used twice" in m for m in texts(parsed))


def test_repeated_ids_are_counted_in_one_message_not_one_per_id(tmp_path):
    features = [feature("Building", f"R{index % 2}", square(0, 0, 2, 2)) for index in range(10)]
    parsed = parse_file(write(tmp_path, answer(*features)))
    repeats = [m for m in texts(parsed) if "feature id is used twice" in m]
    assert repeats == ["8 feature(s) skipped: feature id is used twice; the later feature is skipped"]


def test_an_id_longer_than_the_key_limit_is_skipped_with_its_own_reason(tmp_path):
    parsed = parse_file(write(tmp_path, answer(feature("Building", "x" * 300, square(0, 0, 2, 2)))))
    assert raws_of(parsed) == {}
    assert any("gml:id of more than 256 characters" in m for m in texts(parsed))


def test_messages_name_no_file(tmp_path):
    malformed = feature("Building", "B22", polygon_of("1 x 2 3 4 5"))
    parsed = parse_file(write(tmp_path, answer(malformed), "hashname-7f3a.gml"))
    assert any("malformed number" in m for m in texts(parsed))
    assert not any("hashname" in m for m in texts(parsed))


def test_a_building_with_too_many_closed_coordinates_is_skipped_with_its_reason(tmp_path):
    ring = " ".join(
        f"{1000 * (1 - i % 2)} {i}" for i in range(3001)
    )  # closed by its first vertex: 3002 coords
    parsed = parse_file(write(tmp_path, answer(feature("Building", "B23", polygon_of(ring)))))
    assert raws_of(parsed) == {}
    assert any("more than MAX_TRIANGULATE_VERTICES" in m for m in texts(parsed))


def test_a_building_with_too_many_own_polygons_is_skipped_with_its_reason(tmp_path):
    polygons = "".join(square(index * 10, 0, index * 10 + 2, 2) for index in range(701))
    parsed = parse_file(
        write(tmp_path, answer(feature("Building", "B24", polygons.replace(f'srsName="{SRS}"', ""))))
    )
    assert raws_of(parsed) == {}
    assert any("more than MAX_FOOTPRINT_PARTS = 700 polygons" in m for m in texts(parsed))


# --- posList dimension (S3) --------------------------------------------------------------------------------

PENTAGON = "0 0 10 0 12 6 5 10 -2 6 0 0"


def test_a_positions_list_without_srs_dimension_is_two_dimensional_in_an_inspire_answer(tmp_path):
    parsed = parse_file(
        write(tmp_path, answer(feature("Building", "B25", polygon_of(PENTAGON, srs_dimension=None))))
    )
    ring = raws_of(parsed)["B25"].polygons[0][0]
    assert ring.shape[0] == 5
    assert sorted(map(tuple, ring[:, :2].tolist())) == sorted(
        [(0.0, 0.0), (10.0, 0.0), (12.0, 6.0), (5.0, 10.0), (-2.0, 6.0)]
    )


def test_the_nearest_declared_dimension_of_an_ancestor_is_taken(tmp_path):
    three_d = " ".join(f"{x} {y} 0" for x, y in [(0, 0), (10, 0), (12, 6), (5, 10), (-2, 6), (0, 0)])
    geometry = (
        f'<gml:Polygon srsName="{SRS}" srsDimension="3"><gml:exterior><gml:LinearRing>'
        f"<gml:posList>{three_d}</gml:posList></gml:LinearRing></gml:exterior></gml:Polygon>"
    )
    parsed = parse_file(write(tmp_path, answer(feature("Building", "B26", geometry))))
    ring = raws_of(parsed)["B26"].polygons[0][0]
    assert ring.shape[0] == 5
    assert sorted(map(tuple, ring[:, :2].tolist())) == sorted(
        [(0.0, 0.0), (10.0, 0.0), (12.0, 6.0), (5.0, 10.0), (-2.0, 6.0)]
    )


# --- criterion 3: DTDs, entities, root and CRS -------------------------------------------------------------


def test_a_dtd_is_refused(tmp_path):
    text = (
        XML_DECL
        + '<!DOCTYPE wfs:FeatureCollection SYSTEM "http://inspire.ec.europa.eu/schemas/x.dtd">\n'
        + root_open()
        + feature("Building", "B27", square(0, 0, 2, 2))
        + "</wfs:FeatureCollection>"
    )
    with pytest.raises(ValueError, match="has a DTD, which is refused"):
        parse_file(write(tmp_path, text))


def test_an_internal_entity_declaration_is_refused(tmp_path):
    text = (
        XML_DECL
        + '<!DOCTYPE wfs:FeatureCollection [<!ENTITY e "x">]>\n'
        + root_open()
        + feature("Building", "B28", square(0, 0, 2, 2))
        + "</wfs:FeatureCollection>"
    )
    with pytest.raises(ValueError, match="refused"):
        parse_file(write(tmp_path, text))


def test_an_exception_report_is_refused_with_its_exception_code(tmp_path):
    report = (
        XML_DECL
        + '<ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1" version="2.0.0">'
        + '<ows:Exception exceptionCode="NoApplicableCode"><ows:ExceptionText>busy</ows:ExceptionText>'
        + "</ows:Exception></ows:ExceptionReport>"
    )
    with pytest.raises(ValueError, match="is an ExceptionReport: exceptionCode 'NoApplicableCode'"):
        parse_answer(write(tmp_path, report))


def test_an_exception_code_longer_than_eighty_characters_is_cut_to_eighty(tmp_path):
    code = "x" * 200
    report = (
        XML_DECL
        + '<ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1" version="2.0.0">'
        + f'<ows:Exception exceptionCode="{code}"><ows:ExceptionText>busy</ows:ExceptionText>'
        + "</ows:Exception></ows:ExceptionReport>"
    )
    with pytest.raises(ValueError) as refused:
        parse_answer(write(tmp_path, report))
    message = str(refused.value)
    assert f"exceptionCode '{'x' * 80}'" in message
    assert "x" * 81 not in message


def test_an_exception_report_without_a_code_is_refused(tmp_path):
    report = XML_DECL + '<ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1"/>'
    with pytest.raises(ValueError, match="is an ExceptionReport with no exceptionCode"):
        parse_answer(write(tmp_path, report))


def test_an_answer_whose_root_is_not_a_feature_collection_is_refused(tmp_path):
    with pytest.raises(ValueError, match="is not a WFS feature collection: its root is 'osm'"):
        parse_answer(write(tmp_path, XML_DECL + '<osm version="0.6"/>'))


def test_a_dtd_before_the_root_is_refused_as_a_dtd_and_not_as_a_root(tmp_path):
    with pytest.raises(ValueError) as refused:
        parse_answer(write(tmp_path, XML_DECL + "<!DOCTYPE osm []>\n<osm/>"))
    assert "has a DTD, which is refused" in str(refused.value)
    assert "root is" not in str(refused.value)


def test_a_user_spatial_data_set_import_is_read_whatever_its_root(tmp_path):
    text = (
        XML_DECL
        + '<base:SpatialDataSet xmlns:base="http://inspire.ec.europa.eu/schemas/base/3.3" '
        + 'xmlns:gml="http://www.opengis.net/gml/3.2" '
        + 'xmlns:bu-core2d="http://inspire.ec.europa.eu/schemas/bu-core2d/4.0">'
        + "<base:member>"
        + feature("Building", "B35", square(0, 0, 2, 2), floors=3)
        + "</base:member></base:SpatialDataSet>"
    )
    parsed = parse_file(write(tmp_path, text))
    assert raws_of(parsed)["B35"].attributes == {"floors": 3}


def test_an_empty_answer_without_a_crs_is_accepted(tmp_path):
    parsed = parse_file(write(tmp_path, answer(srs=None)))
    assert parsed.counts == {"feature": 0}
    assert parsed.declared_crs is None
    assert raws_of(parsed) == {}


def test_a_vertex_bomb_of_a_million_coordinates_is_refused_with_its_time_and_peak_memory(tmp_path):
    positions = " ".join(["1 2"] * 1_000_000)
    path = write(tmp_path, answer(feature("Building", "B29", polygon_of(positions))))
    tracemalloc.start()
    started = time.perf_counter()
    try:
        with pytest.raises(ValueError, match="more than the limit MAX_FEATURE_VERTICES"):
            parse_file(path)
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    elapsed = time.perf_counter() - started
    print(f"vertex bomb: refused in {elapsed:.2f} s, peak {peak / (1 << 20):.1f} MiB")
    assert elapsed < 30.0
    assert peak < 64 * (1 << 20)


def test_a_file_over_the_byte_limit_is_refused_before_it_is_read(tmp_path, monkeypatch):
    monkeypatch.setattr(inspire_bu, "MAX_INSPIRE_BYTES", 10)
    with pytest.raises(ValueError, match="more than the limit of 10 bytes"):
        parse_file(write(tmp_path, answer(feature("Building", "B30", square(0, 0, 2, 2)))))


def test_nesting_deeper_than_the_limit_is_refused(tmp_path):
    text = answer("<x>" * 70 + "</x>" * 70)
    with pytest.raises(ValueError, match="nests deeper than the limit MAX_DEPTH"):
        parse_file(write(tmp_path, text))


def test_the_reader_is_the_inspire_bu_buildings_reader_and_sniffs_only_its_answers(tmp_path):
    reader = InspireBuReader()
    assert reader.kinds == frozenset({SourceKind.BUILDINGS})
    assert reader.sniff(write(tmp_path, answer(feature("Building", "B31", square(0, 0, 2, 2)))))
    assert not reader.sniff(write(tmp_path, '<?xml version="1.0"?><osm version="0.6"/>', "other.xml"))


def test_sixty_buildings_naming_seven_hundred_parts_share_one_union_and_read_in_bounded_time(
    tmp_path, monkeypatch
):
    import shapely.ops

    unions: list[int] = []
    original = shapely.ops.unary_union

    def counting(shapes, *args, **kwargs):
        unions.append(len(shapes))
        return original(shapes, *args, **kwargs)

    monkeypatch.setattr(shapely.ops, "unary_union", counting)
    parts = [
        feature("BuildingPart", f"P{index:03d}", square(index * 2, 0, index * 2 + 2, 2))
        for index in range(700)
    ]
    links = tuple(part_link(f"P{index:03d}") for index in range(700))
    buildings = [
        feature("Building", f"B{index:02d}", square(0, 0, 1400, 2), links=links) for index in range(60)
    ]
    path = write(tmp_path, answer(*parts, *buildings))
    started = time.perf_counter()
    parsed = parse_file(path)
    elapsed = time.perf_counter() - started
    print(f"sixty buildings over seven hundred edge to edge parts: read in {elapsed:.2f} s")
    # the union of the 700 parts is built once for the 60 buildings that name them
    assert unions.count(700) == 1
    assert elapsed < 10.0
    assert len(raws_of(parsed)) == 700  # the parts alone: the edge to edge buildings leave no remainder


LABEL = "the test box"


def _recording_unions(monkeypatch) -> list[tuple[int, int]]:
    """After each union the reader asks for, the number of unions held and the coordinates they hold."""
    record: list[tuple[int, int]] = []
    original = inspire_bu._UnionCache.get

    def recording(self, key, parts):
        union = original(self, key, parts)
        record.append((self.held, self.vertices))
        return union

    monkeypatch.setattr(inspire_bu._UnionCache, "get", recording)
    return record


def _thirty_windows(tmp_path) -> Path:
    """Thirty Buildings, each naming a different window of nine of thirty-nine parts laid edge to edge."""
    parts = [
        feature("BuildingPart", f"W{index:02d}", square(index * 2, 0, index * 2 + 2, 2))
        for index in range(39)
    ]
    buildings = [
        feature(
            "Building",
            f"WB{start:02d}",
            square(0, 0, 78, 2),
            links=tuple(part_link(f"W{index:02d}") for index in range(start, start + 9)),
        )
        for start in range(30)
    ]
    return write(tmp_path, answer(*parts, *buildings))


def _two_hundred_positions(x: float, y: float) -> str:
    """A unit square at (x, y), each edge in fifty steps: 200 positions and a close."""
    steps = [step / 50 for step in range(50)]
    corners = (
        [(x + t, y) for t in steps]
        + [(x + 1, y + t) for t in steps]
        + [(x + 1 - t, y + 1) for t in steps]
        + [(x, y + 1 - t) for t in steps]
    )
    corners.append(corners[0])
    return polygon_of(" ".join(f"{px:.3f} {py:.3f}" for px, py in corners))


def test_the_deadline_is_checked_at_each_feature_close_and_at_each_building_under_the_label(
    tmp_path, monkeypatch
):
    calls: list[str | None] = []
    real = jobs.check_deadline

    def spy(token):
        calls.append(token.label)
        if len(calls) == 2:  # the first check is at the feature's close, the second in the Building loop
            raise ValueError(f"'{token.label}' took too long")
        real(token)

    monkeypatch.setattr(jobs, "check_deadline", spy)
    with pytest.raises(ValueError) as refused:
        parse_answer(write(tmp_path, answer(feature("Building", "B40", square(0, 0, 2, 2)))), LABEL)
    assert str(refused.value) == f"'{LABEL}' took too long"
    assert calls == [LABEL, LABEL]


def test_every_periodic_deadline_check_carries_the_label(tmp_path, monkeypatch):
    monkeypatch.setattr(inspire_bu, "_EVENTS_PER_DEADLINE_CHECK", 1)
    calls: list[str | None] = []
    real = jobs.check_deadline

    def spy(token):
        calls.append(token.label)
        real(token)

    monkeypatch.setattr(jobs, "check_deadline", spy)
    parse_file(write(tmp_path, answer(feature("Building", "B41", square(0, 0, 2, 2)))), LABEL)
    assert len(calls) > 3  # one check at every event, besides the feature and the Building checks
    assert set(calls) == {LABEL}


def test_two_buildings_naming_different_part_sets_of_equal_size_each_keep_their_own_remainder(tmp_path):
    parts = (
        feature("BuildingPart", "P1", square(0, 0, 30, 80)),
        feature("BuildingPart", "P2", square(30, 0, 50, 80)),
        feature("BuildingPart", "P3", square(200, 0, 230, 80)),
        feature("BuildingPart", "P4", square(230, 0, 250, 80)),
    )
    buildings = (
        feature("Building", "BA", square(0, 0, 100, 80), links=(part_link("P1"), part_link("P2"))),
        feature("Building", "BB", square(200, 0, 300, 80), links=(part_link("P3"), part_link("P4"))),
    )
    raws = raws_of(parse_file(write(tmp_path, answer(*parts, *buildings))))
    assert x_range(raws["BA"]) == (50.0, 100.0)
    assert x_range(raws["BB"]) == (250.0, 300.0)


def test_thirty_part_sets_never_hold_more_than_eight_unions(tmp_path, monkeypatch):
    record = _recording_unions(monkeypatch)
    raws = raws_of(parse_file(_thirty_windows(tmp_path)))
    assert len(record) == 30
    assert max(held for held, _vertices in record) == inspire_bu.MAX_CACHED_UNIONS == 8
    assert all(f"WB{start:02d}" in raws for start in range(30))


def test_the_held_unions_stay_within_the_vertex_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(inspire_bu, "MAX_CACHED_UNION_VERTICES", 50)
    record = _recording_unions(monkeypatch)
    parse_file(_thirty_windows(tmp_path))
    assert len(record) == 30
    assert all(vertices <= 50 for _held, vertices in record)
    assert max(held for held, _vertices in record) == 2  # two unions of 21 coordinates fill the cap of 50


def test_a_union_over_the_vertex_cap_is_used_but_never_held(tmp_path, monkeypatch):
    monkeypatch.setattr(inspire_bu, "MAX_CACHED_UNION_VERTICES", 4)
    record = _recording_unions(monkeypatch)
    raws = raws_of(parse_file(_thirty_windows(tmp_path)))
    assert record == [(0, 0)] * 30
    assert all(f"WB{start:02d}" in raws for start in range(30))


def test_a_remainder_over_the_vertex_limit_skips_its_building_and_the_rest_is_read(tmp_path):
    parts = [
        feature("BuildingPart", f"H{i:02d}{j:02d}", _two_hundred_positions(1 + 2 * i, 1 + 2 * j))
        for i in range(35)
        for j in range(20)
    ]
    links = tuple(part_link(f"H{i:02d}{j:02d}") for i in range(35) for j in range(20))
    big = feature("Building", "BIG", square(0, 0, 80, 40), links=links)
    other = feature("Building", "OK", square(200, 0, 210, 10))
    parsed = parse_file(write(tmp_path, answer(*parts, big, other)))
    raws = raws_of(parsed)
    assert "BIG" not in raws
    assert "OK" in raws
    assert len(raws) == 700 + 1  # the 700 parts and OK
    assert (
        "1 feature(s) skipped: building's remainder beyond its parts has more than 100000 vertices"
        in texts(parsed)
    )


def test_inspire_answers_are_in_east_north_order_under_epsg_5514():
    assert north_first("EPSG:5514") is False

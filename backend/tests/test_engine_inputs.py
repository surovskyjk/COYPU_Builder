"""T-170 Part B1 acceptance 1 without COYPU: the input stage keeps COYPU's quirks and refuses what it refuses.

Each quirk of COYPU's `ParseLandXML` has a test here, and each mutant named in the task (the sign taken from
`rot.lower()`, the arc curvature taken from the geometry, `ParaCurve` in the vertical, the cant end point
dropped) fails the test named for it. The gate in `test_engine_equivalence.py` compares the whole stage with
COYPU itself.
"""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pytest

from coypu_io_coypu.engine_inputs import ENGINE_INPUT_KEYS, EngineInputError, parse

FIXTURES = Path(__file__).parent / "fixtures" / "kralupy"
NAMESPACE = "http://www.landxml.org/schema/LandXML-1.2"


def landxml(body: str, *, length: float = 100.0, sta_start: float = 0.0, extra: str = "") -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<LandXML xmlns="{NAMESPACE}" version="1.2"><Alignments>'
        f'<Alignment name="A" length="{length}" staStart="{sta_start}">'
        f"<CoordGeom>{body}</CoordGeom>{extra}"
        "</Alignment></Alignments></LandXML>"
    ).encode()


LINE_100 = '<Line length="100"><Start>0 0</Start><End>100 0</End></Line>'


def test_a_single_line_gives_the_engine_keys_with_a_synthesised_cant_and_level_vertical():
    result = parse(landxml(LINE_100))
    assert set(result) == set(ENGINE_INPUT_KEYS)
    assert np.array_equal(result["stationHorizontal"], np.array([0.0, 0.1]))
    assert result["geometryType"].tolist() == ["Line", "Line"]
    assert np.array_equal(result["curvature"], np.array([0.0, 0.0]))
    assert np.array_equal(result["curvatureSign"], np.array([1.0, 1.0]))
    assert np.array_equal(result["stationCant"], np.array([0.0, 0.1]))
    assert np.array_equal(result["cant"], np.array([0.0, 0.0]))
    assert np.array_equal(result["stationVertical"], np.array([0.0, 0.1]))
    assert np.array_equal(result["slope"], np.array([0.0]))


def test_every_array_is_float64_except_the_element_kinds_which_are_strings():
    result = parse(landxml(LINE_100))
    for key in ENGINE_INPUT_KEYS:
        if key == "geometryType":
            assert result[key].dtype.kind == "U"
        else:
            assert result[key].dtype == np.float64, key


def test_an_element_ends_at_the_next_start_and_the_last_at_the_alignment_end():
    body = (
        '<Line length="50"><Start>0 0</Start><End>50 0</End></Line>'
        '<Curve rot="cw" radius="300" length="50" staStart="50"><Start>50 0</Start><End>60 0</End>'
        "<Center>50 300</Center></Curve>"
    )
    result = parse(landxml(body, length=100.0))
    assert np.array_equal(result["stationHorizontal"], np.array([0.0, 0.05, 0.05, 0.1]))


def test_an_element_without_a_usable_start_takes_the_running_station():
    body = (
        '<Line length="40" staStart="10"><Start>0 0</Start><End>40 0</End></Line>'
        '<Line length="60"><Start>40 0</Start><End>100 0</End></Line>'
    )
    result = parse(landxml(body, length=100.0))
    # the first line's end is not after its start, so it takes its own length; the second runs to the
    # alignment end
    assert np.array_equal(result["stationHorizontal"], np.array([0.01, 0.05, 0.01, 0.1]))


def test_a_next_start_that_does_not_advance_uses_the_element_length_as_its_end():
    body = (
        '<Curve rot="cw" radius="200" length="30" staStart="0"><Start>0 0</Start><End>1 1</End>'
        "<Center>0 200</Center></Curve>"
        '<Line length="10" staStart="0"><Start>1 1</Start><End>11 1</End></Line>'
    )
    result = parse(landxml(body, length=100.0))
    assert result["stationHorizontal"][1] == pytest.approx(0.03)


def test_the_sign_is_minus_one_only_for_lowercase_ccw():
    body = (
        '<Curve rot="ccw" radius="300" length="50" staStart="0"><Start>0 0</Start><End>1 1</End>'
        "<Center>0 300</Center></Curve>"
        '<Curve rot="CCW" radius="300" length="50" staStart="50"><Start>1 1</Start><End>2 2</End>'
        "<Center>0 300</Center></Curve>"
    )
    result = parse(landxml(body, length=100.0))
    assert result["curvatureSign"].tolist() == [-1.0, -1.0, 1.0, 1.0]
    assert result["curvature"][0] == pytest.approx(-1.0 / 300.0)
    assert result["curvature"][2] == pytest.approx(1.0 / 300.0)


def test_the_arc_curvature_is_one_over_its_radius_not_the_geometry_implied_one():
    # A chord that implies radius 200 while the file states 300: COYPU takes the stated radius.
    body = (
        '<Curve rot="cw" radius="300" length="100" staStart="0"><Start>0 0</Start><End>0 200</End>'
        "<Center>0 0</Center></Curve>"
    )
    result = parse(landxml(body, length=100.0))
    assert np.array_equal(result["curvature"], np.array([1.0 / 300.0, 1.0 / 300.0]))


def test_a_spiral_takes_one_over_each_radius_and_an_infinite_or_zero_radius_gives_zero():
    body = (
        '<Spiral rot="cw" length="50" radiusStart="INF" radiusEnd="200" spiType="clothoid" staStart="0">'
        "<Start>0 0</Start><PI>1 1</PI><End>2 2</End></Spiral>"
        '<Spiral rot="cw" length="50" radiusStart="0" radiusEnd="100" spiType="clothoid" staStart="50">'
        "<Start>2 2</Start><PI>3 3</PI><End>4 4</End></Spiral>"
    )
    result = parse(landxml(body, length=100.0))
    assert result["curvature"].tolist() == [0.0, 1.0 / 200.0, 0.0, 1.0 / 100.0]


def test_a_cant_table_gets_the_alignment_end_point_appended_with_the_last_value():
    body = (
        LINE_100
        + '<CantStation station="0" appliedCant="0"/>'
        + '<CantStation station="50" appliedCant="100"/>'
    )
    result = parse(landxml(body, length=100.0, extra=""))
    assert np.array_equal(result["stationCant"], np.array([0.0, 0.05, 0.1]))
    assert np.array_equal(result["cant"], np.array([0.0, 100.0, 100.0]))


def test_the_cant_takes_the_sign_of_the_element_it_lies_on():
    body = (
        '<Curve rot="ccw" radius="300" length="100" staStart="0"><Start>0 0</Start><End>1 1</End>'
        "<Center>0 300</Center></Curve>"
    )
    extra = '<CantStation station="0" appliedCant="120"/><CantStation station="50" appliedCant="120"/>'
    result = parse(landxml(body, length=100.0, extra=extra))
    assert result["cant"].tolist() == [-120.0, -120.0, -120.0]


def test_the_cant_table_is_stable_sorted_and_an_exact_repeat_is_dropped():
    extra = (
        '<CantStation station="60" appliedCant="50"/>'
        '<CantStation station="20" appliedCant="30"/>'
        '<CantStation station="60" appliedCant="50"/>'
        '<CantStation station="60" appliedCant="70"/>'
    )
    result = parse(landxml(LINE_100, length=100.0, extra=extra))
    # sorted stably by station, the second 60 m sample repeats the first and is dropped, and the end point is
    # added
    assert result["stationCant"].tolist() == pytest.approx([0.02, 0.06, 0.06, 0.1])
    assert result["cant"].tolist() == [30.0, 50.0, 70.0, 70.0]


def test_only_pvi_and_circcurve_texts_form_the_vertical_and_a_paracurve_is_left_out():
    extra = (
        "<Profile><ProfAlign>"
        "<PVI>0 200</PVI><PVI>100 202</PVI>"
        '<ParaCurve length="40">50 500</ParaCurve>'
        '<CircCurve radius="300">150 204</CircCurve>'
        "</ProfAlign></Profile>"
    )
    result = parse(landxml(LINE_100, extra=extra))
    assert result["stationVertical"].tolist() == pytest.approx([0.0, 0.1, 0.15])
    assert result["slope"].tolist() == pytest.approx([20.0, 40.0])


def test_a_single_pvi_leaves_the_track_level():
    extra = "<Profile><ProfAlign><PVI>0 200</PVI></ProfAlign></Profile>"
    result = parse(landxml(LINE_100, extra=extra))
    assert result["stationVertical"].tolist() == [0.0]
    assert result["slope"].tolist() == [0.0]


def test_a_namespace_free_document_parses_the_same_as_a_namespaced_one():
    plain = (
        b'<LandXML><Alignments><Alignment length="100" staStart="0">'
        b'<Line length="100"><Start>0 0</Start><End>100 0</End></Line>'
        b"</Alignment></Alignments></LandXML>"
    )
    assert np.array_equal(parse(plain)["stationHorizontal"], parse(landxml(LINE_100))["stationHorizontal"])


def test_a_coordinate_text_that_is_missing_is_refused():
    body = '<Line length="100"><Start/><End>100 0</End></Line>'
    with pytest.raises(EngineInputError, match="no coordinates"):
        parse(landxml(body))


def test_a_coordinate_that_is_not_a_number_is_refused():
    body = '<Line length="100"><Start>0 zero</Start><End>100 0</End></Line>'
    with pytest.raises(EngineInputError, match="not a number"):
        parse(landxml(body))


def test_a_cant_value_that_is_not_a_number_is_refused():
    extra = '<CantStation station="50" appliedCant="wide"/>'
    with pytest.raises(EngineInputError, match="not a number"):
        parse(landxml(LINE_100, extra=extra))


def test_a_vertical_value_that_is_not_a_number_is_refused():
    extra = "<Profile><ProfAlign><PVI>0 200</PVI><PVI>100 high</PVI></ProfAlign></Profile>"
    with pytest.raises(EngineInputError, match="not a number"):
        parse(landxml(LINE_100, extra=extra))


def test_a_document_without_an_alignment_is_refused():
    with pytest.raises(EngineInputError, match="no Alignment"):
        parse(b"<LandXML><Units/></LandXML>")


def test_an_empty_document_and_a_broken_one_are_refused():
    with pytest.raises(EngineInputError, match="empty"):
        parse(b"")
    with pytest.raises(EngineInputError, match="does not parse"):
        parse(b"<LandXML><Alignments>")


def test_the_alignment_index_selects_the_alignment_and_an_index_past_the_end_takes_the_first():
    text = (
        b"<LandXML><Alignments>"
        b'<Alignment length="100" staStart="0">'
        b'<Line length="100"><Start>0 0</Start><End>100 0</End></Line></Alignment>'
        b'<Alignment length="300" staStart="1000">'
        b'<Line length="300"><Start>0 0</Start><End>300 0</End></Line>'
        b"</Alignment></Alignments></LandXML>"
    )
    second = parse(text, 1)
    assert np.array_equal(second["stationHorizontal"], np.array([1.0, 1.3]))
    assert np.array_equal(parse(text, 7)["stationHorizontal"], parse(text, 0)["stationHorizontal"])


def test_the_kralupy_file_gives_the_engine_arrays_of_its_sixty_five_elements():
    result = parse((FIXTURES / "kralupy_neratovice_092.xml").read_bytes(), 0)
    shapes = {key: result[key].shape for key in ENGINE_INPUT_KEYS}
    assert shapes == {
        "stationHorizontal": (130,),
        "geometryType": (130,),
        "curvature": (130,),
        "curvatureSign": (130,),
        "cant": (66,),
        "stationCant": (66,),
        "stationVertical": (12,),
        "slope": (11,),
    }
    assert np.all(np.diff(result["stationHorizontal"]) >= 0.0)


CP1250_NAME = '<Alignment name="Žďár" length="100" staStart="0">'
CP1250_DOC = (
    f"<LandXML><Alignments>{CP1250_NAME}<CoordGeom>{LINE_100}</CoordGeom></Alignment></Alignments></LandXML>"
)


def test_cp1250_bytes_without_a_declaration_are_read_as_cp1250():
    result = parse(CP1250_DOC.encode("cp1250"))
    assert np.array_equal(result["stationHorizontal"], np.array([0.0, 0.1]))


def test_cp1250_bytes_declared_utf8_are_read_as_cp1250_because_the_declaration_is_ignored():
    text = '<?xml version="1.0" encoding="UTF-8"?>' + CP1250_DOC
    result = parse(text.encode("cp1250"))
    assert np.array_equal(result["stationHorizontal"], np.array([0.0, 0.1]))


def test_utf8_bytes_declared_with_an_unknown_encoding_are_read_as_utf8():
    doc = landxml(LINE_100).replace(b'encoding="UTF-8"', b'encoding="bogus-9"')
    result = parse(doc)
    assert np.array_equal(result["stationHorizontal"], np.array([0.0, 0.1]))


def test_utf8_bytes_declared_utf16_are_read_as_utf8_because_the_declaration_is_ignored():
    doc = landxml(LINE_100).replace(b'encoding="UTF-8"', b'encoding="UTF-16"')
    result = parse(doc)
    assert np.array_equal(result["stationHorizontal"], np.array([0.0, 0.1]))


def test_bytes_that_are_neither_utf8_nor_cp1250_are_refused():
    # 0x81 is undefined in cp1250, and it is not a UTF-8 lead byte
    with pytest.raises(EngineInputError, match="neither UTF-8 nor cp1250"):
        parse(landxml(LINE_100) + b"\x81")


def test_a_spiral_without_a_pi_is_refused_with_its_station():
    body = (
        '<Spiral rot="cw" length="50" radiusStart="INF" radiusEnd="200" spiType="clothoid" staStart="0">'
        "<Start>0 0</Start><End>2 2</End></Spiral>"
    )
    with pytest.raises(EngineInputError, match=r"<Spiral> at station 0 m has no <PI>"):
        parse(landxml(body, length=100.0))


def test_a_curve_without_a_center_is_refused_with_its_station():
    body = '<Curve rot="cw" radius="300" length="50" staStart="50"><Start>0 0</Start><End>1 1</End></Curve>'
    with pytest.raises(EngineInputError, match=r"<Curve> at station 50 m has no <Center>"):
        parse(landxml(body, length=100.0))


def test_an_alignment_with_no_horizontal_element_is_refused():
    with pytest.raises(EngineInputError, match="no Line, Spiral or Curve"):
        parse(landxml("", length=100.0))


@pytest.mark.parametrize("value", ["inf", "nan", "1e400"])
def test_a_non_finite_alignment_length_is_refused(value):
    with pytest.raises(EngineInputError, match="not a finite number"):
        parse(landxml(LINE_100, length=value))


@pytest.mark.parametrize("value", ["inf", "nan", "1e400"])
def test_a_non_finite_element_start_is_refused(value):
    body = f'<Line length="100" staStart="{value}"><Start>0 0</Start><End>100 0</End></Line>'
    with pytest.raises(EngineInputError, match="not a finite number"):
        parse(landxml(body, length=100.0))


@pytest.mark.parametrize("value", ["inf", "nan", "1e400"])
def test_a_non_finite_curve_radius_is_refused(value):
    body = (
        f'<Curve rot="cw" radius="{value}" length="50" staStart="0"><Start>0 0</Start><End>1 1</End>'
        "<Center>0 300</Center></Curve>"
    )
    with pytest.raises(EngineInputError, match="is not finite"):
        parse(landxml(body, length=100.0))


def test_infinite_spiral_radius_is_the_straight_it_means_and_a_non_finite_spiral_radius_is_refused():
    straight = (
        '<Spiral rot="cw" length="50" radiusStart="INF" radiusEnd="200" spiType="clothoid" staStart="0">'
        "<Start>0 0</Start><PI>1 1</PI><End>2 2</End></Spiral>"
    )
    parse(landxml(straight, length=100.0))
    bad = straight.replace('radiusEnd="200"', 'radiusEnd="1e400"')
    with pytest.raises(EngineInputError, match="is not finite"):
        parse(landxml(bad, length=100.0))


@pytest.mark.parametrize("value", ["nan", "inf", "1e400"])
def test_a_non_finite_cant_station_or_value_is_refused(value):
    with pytest.raises(EngineInputError, match="not a finite number"):
        parse(landxml(LINE_100, extra=f'<CantStation station="{value}" appliedCant="0"/>'))
    with pytest.raises(EngineInputError, match="not a finite number"):
        parse(landxml(LINE_100, extra=f'<CantStation station="50" appliedCant="{value}"/>'))


def test_an_element_start_that_falls_below_the_start_before_it_is_refused():
    body = (
        '<Line length="50" staStart="50"><Start>0 0</Start><End>50 0</End></Line>'
        '<Line length="20" staStart="20"><Start>50 0</Start><End>70 0</End></Line>'
    )
    with pytest.raises(EngineInputError, match="element starts fall from 50 m to 20 m"):
        parse(landxml(body, length=100.0))


def test_a_horizontal_span_of_exactly_one_thousand_km_is_accepted_and_one_metre_more_is_refused():
    accepted = parse(landxml('<Line length="1000000"><Start>0 0</Start><End>1 0</End></Line>', length=1e6))
    assert accepted["stationHorizontal"][-1] == pytest.approx(1000.0)
    with pytest.raises(EngineInputError, match="more than the 1000 km"):
        parse(landxml('<Line length="1000001"><Start>0 0</Start><End>1 0</End></Line>', length=1000001.0))


def test_the_cant_table_is_stable_sorted_so_tied_stations_keep_document_order():
    # Keys 20, 10, 0, 0 (m). A stable sort gives 30 then 40 at station 0. The end point repeats the last
    # document value, 40, so the table ends [30, 40, 20, 10, 40]. An unstable sort reverses the tie.
    extra = (
        '<CantStation station="20" appliedCant="10"/>'
        '<CantStation station="10" appliedCant="20"/>'
        '<CantStation station="0" appliedCant="30"/>'
        '<CantStation station="0" appliedCant="40"/>'
    )
    result = parse(landxml(LINE_100, length=100.0, extra=extra))
    assert result["cant"].tolist() == [30.0, 40.0, 20.0, 10.0, 40.0]


def test_a_cant_station_at_an_element_start_takes_the_sign_of_the_element_that_starts_there():
    # The searchsorted lookup uses side="right", so a station equal to an element start belongs to the element
    # that starts there (the ccw curve), not to the one before it.
    body = (
        '<Line length="50" staStart="0"><Start>0 0</Start><End>50 0</End></Line>'
        '<Curve rot="ccw" radius="300" length="50" staStart="50"><Start>50 0</Start><End>100 0</End>'
        "<Center>50 -300</Center></Curve>"
    )
    extra = '<CantStation station="25" appliedCant="120"/><CantStation station="50" appliedCant="120"/>'
    result = parse(landxml(body, length=100.0, extra=extra))
    assert result["cant"].tolist() == [120.0, -120.0, -120.0]


ALIGNMENT_BODY = (
    '<Alignment length="100" staStart="0"><Line length="100"><Start>0 0</Start><End>100 0</End></Line>'
    "</Alignment>"
)


def _laughs_document() -> bytes:
    entities = '<!ENTITY a0 "aaaaaaaaaa">' + "".join(
        f'<!ENTITY a{i} "' + f"&a{i - 1};" * 10 + '">' for i in range(1, 10)
    )
    return (
        f'<?xml version="1.0"?><!DOCTYPE LandXML [{entities}]>'
        f'<LandXML><Alignments name="&a9;">{ALIGNMENT_BODY}</Alignments></LandXML>'
    ).encode()


def _quadratic_document() -> bytes:
    attribute = "&big;" * 20000
    return (
        '<?xml version="1.0"?><!DOCTYPE LandXML [<!ENTITY big "' + "a" * 50000 + '">]>'
        f'<LandXML><Alignments><Alignment name="{attribute}" length="100" staStart="0">'
        '<Line length="100"><Start>0 0</Start><End>100 0</End></Line></Alignment></Alignments></LandXML>'
    ).encode()


@pytest.mark.parametrize(
    "builder", [_laughs_document, _quadratic_document], ids=["billion-laughs", "quadratic"]
)
def test_an_entity_expansion_attack_is_refused_within_a_second(builder):
    # The stdlib parser (expat) has an amplification limit; the port must refuse rather than expand
    started = time.perf_counter()
    with pytest.raises(EngineInputError):
        parse(builder())
    assert time.perf_counter() - started < 1.0


@pytest.mark.parametrize(
    "doctype",
    [
        '<!DOCTYPE LandXML [<!ENTITY x SYSTEM "file:///nonexistent/coypu_test_secret.txt">]>',
        '<!DOCTYPE LandXML SYSTEM "http://127.0.0.1:9/never-fetched.dtd">',
    ],
    ids=["external-entity", "external-dtd"],
)
def test_an_external_entity_or_dtd_is_not_resolved(doctype):
    # ElementTree never fetches a SYSTEM identifier, so the reference stays undefined and the parse fails
    text = (
        f'<?xml version="1.0"?>{doctype}'
        '<LandXML><Alignments><Alignment length="100" staStart="0">'
        '<Line length="100"><Start>0 0</Start><End>100 0</End></Line>'
        "<Foo>&x;</Foo></Alignment></Alignments></LandXML>"
    )
    with pytest.raises(EngineInputError, match="does not parse as XML"):
        parse(text.encode())


def test_the_stdlib_parser_is_the_one_in_use():
    # Pin the choice: a defused third-party parser would change the module's imports
    import coypu_io_coypu.engine_inputs as module

    assert module.ET.__name__ == "xml.etree.ElementTree"

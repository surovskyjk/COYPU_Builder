"""T-169: the LandXML writer is the inverse of the reader, and the reader carries Bloss cant ramps.

Round trips compare the alignment read back with the one written. Stations, kinds, lengths, start points, the
curvatures and the cant are compared exactly wherever the round trip is exact (the Kralupy XML, its COYPU
archive and the T-165 goldens). Where the reader rebuilds a value through its own arithmetic, the tolerance is
the one the reader reaches on that alignment and is named where it is used.
"""

from __future__ import annotations

import json
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

from coypu_cli.__main__ import main
from coypu_cli.landxml import read_source, summary_lines
from coypu_io_landxml.reader import read_landxml, to_alignment
from coypu_io_landxml.writer import write_landxml
from coypu_kernel import __version__
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.bloss import BlossCurve
from coypu_kernel.geometry.cant import CantProfile, RampShape, RotationPivot
from coypu_kernel.geometry.clothoid import Clothoid
from coypu_kernel.geometry.cubic_parabola import CubicParabola
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.geometry.vertical import VerticalAlignment, VerticalCurve

LANDXML_NS = "http://www.landxml.org/schema/LandXML-1.2"
GOLDEN = Path(__file__).resolve().parents[2] / "shared" / "golden" / "transitions.json"
GOLDEN_ENTRIES = [
    (group, entry)
    for group in ("bloss", "cubic_parabola")
    for entry in json.loads(GOLDEN.read_text(encoding="utf-8"))[group]
]
EPSG_UTM = ProjectCRS("EPSG:32633")
HEADING_TOL = 1e-12
POSITION_TOL = 1e-9
KROVAK_RADIUS_REL_TOL = 1e-12  # the Krovak chain reads back at 2.1e-13 relative: 4.8 times below this
TRAM_HEADING_TOL = 2e-15  # the tram loop's one arc is one ulp off in radius; these bound that case alone
TRAM_RELATIVE_TOL = 1e-15
TRAM_POSITION_TOL = 1e-13
GOLDEN_POSITION_TOL = (
    1e-13  # two golden elements' dense samples differ by up to 4.3e-14 m with equal parameters
)
SAMPLE_M = 0.5


def _chain(e0: float = 100.0, n0: float = 200.0, station0: float = 1234.5) -> Alignment:
    """Line, Bloss entry, arc, cubic exit, clothoid, cubic entry (reversed sign), line: every element kind,
    with Bloss cant ramps between the cant stations."""
    l0 = Line(e0, n0, 0.3, 120.0)
    bloss = BlossCurve(*l0.end, l0.heading_end, 180.0, 0.0, 1 / 300)
    arc = CircularArc(*bloss.end, bloss.heading_end, 240.0, 1 / 300)
    cubic = CubicParabola(*arc.end, arc.heading_end, 110.0, 300.0, 1.0, True)
    clothoid = Clothoid(*cubic.end, cubic.heading_end, 90.0, 1 / 300, 0.0)
    cubic2 = CubicParabola(*clothoid.end, clothoid.heading_end, 120.0, 240.0, -1.0, False)
    last = Line(*cubic2.end, cubic2.heading_end, 60.0)
    horizontal = HorizontalAlignment((l0, bloss, arc, cubic, clothoid, cubic2, last), station_start=station0)
    st = horizontal.stations
    cant = CantProfile(
        np.array([st[0], st[2], st[3], st[4], st[5], st[6], st[7]]),
        np.array([0.0, 0.0, 65.0, 80.0, 40.0, 90.0, 0.0]),
        gauge_mm=1435.0,
        superelevation_base_mm=1500.0,
        pivot=RotationPivot.LOW_RAIL,
        ramp_shapes=(
            RampShape.BLOSS,
            RampShape.LINEAR,
            RampShape.BLOSS,
            RampShape.LINEAR,
            RampShape.BLOSS,
            RampShape.LINEAR,
        ),
    )
    vertical = VerticalAlignment(np.array([st[0], st[-1]]), np.array([200.0, 201.5]))
    return Alignment(horizontal, vertical, cant, name="chain")


def _round_trip(alignments, crs, **kwargs):
    data = write_landxml(list(alignments), crs, **kwargs)
    return data, [to_alignment(raw, crs) for raw in read_landxml(data)]


def _samples(alignment: Alignment) -> np.ndarray:
    count = int(round((alignment.station_end - alignment.station_start) / SAMPLE_M)) + 1
    return np.linspace(alignment.station_start, alignment.station_end, count)


def heading_difference(a, b) -> np.ndarray:
    """Angle between two headings, modulo 2 pi: a domain heading may run past pi (a loop's end tangent), the
    reader wraps it into (-pi, pi], and both are the same direction."""
    return np.abs((np.asarray(a) - np.asarray(b) + np.pi) % (2.0 * np.pi) - np.pi)


def assert_same_alignment(
    expected: Alignment,
    actual: Alignment,
    *,
    heading_tol: float = 0.0,
    rel_tol: float = 0.0,
    position_tol: float = 0.0,
) -> None:
    """The round-trip comparison. Stations, kinds, lengths, start points, vertical data and the cant are
    exact. The tolerances default to exact; a caller passes one only where the round trip is not exact, and
    says so."""
    assert actual.station_start == expected.station_start
    assert actual.station_end == expected.station_end
    assert np.array_equal(actual.horizontal.stations, expected.horizontal.stations)
    assert [s.kind for s in actual.horizontal.segments] == [s.kind for s in expected.horizontal.segments]
    for a, b in zip(expected.horizontal.segments, actual.horizontal.segments, strict=True):
        assert a.length == b.length
        assert np.array_equal(a.start, b.start)
        assert float(heading_difference(a.heading_start, b.heading_start)) <= heading_tol
        assert math.isclose(a.curvature_start, b.curvature_start, rel_tol=rel_tol, abs_tol=0.0)
        assert math.isclose(a.curvature_end, b.curvature_end, rel_tol=rel_tol, abs_tol=0.0)
        if a.kind == "arc":
            assert math.isclose(a.radius, b.radius, rel_tol=rel_tol, abs_tol=0.0)
    s = _samples(expected)
    gap = np.hypot(*(expected.horizontal.point(s) - actual.horizontal.point(s)).T)
    assert float(gap.max()) <= position_tol
    assert float(heading_difference(expected.horizontal.heading(s), actual.horizontal.heading(s)).max()) <= (
        heading_tol
    )
    assert np.array_equal(actual.vertical.pvi_stations, expected.vertical.pvi_stations)
    assert np.array_equal(actual.vertical.pvi_elevations, expected.vertical.pvi_elevations)
    assert [(c.station, c.length, c.kind, c.radius) for c in actual.vertical.curves] == [
        (c.station, c.length, c.kind, c.radius) for c in expected.vertical.curves
    ]
    assert np.array_equal(actual.vertical.elevation(s), expected.vertical.elevation(s))
    _assert_same_cant(expected.cant, actual.cant, s)


def _assert_same_cant(expected: CantProfile, actual: CantProfile, s: np.ndarray) -> None:
    assert actual.gauge_mm == expected.gauge_mm
    assert actual.superelevation_base_mm == expected.superelevation_base_mm
    assert actual.pivot == expected.pivot
    if np.any(expected.cant_mm != 0.0):
        assert np.array_equal(actual.stations, expected.stations)
        assert np.array_equal(actual.cant_mm, expected.cant_mm)
        assert (actual.ramp_shapes or None) == (expected.ramp_shapes or None)
    else:
        # A zero cant is written with no Cant element, so the stations differ; the values do not.
        assert np.array_equal(actual.cant(s), expected.cant(s))
    assert np.array_equal(actual.cant(s), expected.cant(s))


def _float_tokens(data: bytes) -> list[str]:
    """Every token of an attribute or text value written as a decimal float (with a point or an exponent)."""
    body = re.sub(r"<\?xml[^>]*\?>", "", data.decode("utf-8"))
    values = re.findall(r'="([^"]*)"', body) + re.findall(r">([^<>]+)</", body)
    pattern = re.compile(r"-?\d+\.\d+(?:e[-+]?\d+)?|-?\d+e[-+]?\d+")
    return [token for value in values for token in value.split() if pattern.fullmatch(token)]


def _elements(data: bytes, local: str) -> list[ET.Element]:
    return [el for el in ET.fromstring(data).iter() if el.tag.rsplit("}", 1)[-1] == local]


def _pi_by_element(data: bytes) -> list[tuple[str, tuple[float, float] | None]]:
    """(element kind, PI as (token1, token2) or None) for each Line, Curve and Spiral, in document order."""
    out = []
    for el in ET.fromstring(data).iter():
        local = el.tag.rsplit("}", 1)[-1]
        if local not in ("Line", "Curve", "Spiral"):
            continue
        pi = None
        for child in el:
            if child.tag.rsplit("}", 1)[-1] == "PI":
                first, second = (float(v) for v in child.text.split())
                pi = (first, second)
        out.append((local, pi))
    return out


def _golden_segment(group: str, entry: dict):
    if group == "bloss":
        return BlossCurve(
            entry["start_x"],
            entry["start_y"],
            entry["heading_start"],
            entry["length"],
            entry["curvature_start"],
            entry["curvature_end"],
        )
    return CubicParabola(
        entry["start_x"],
        entry["start_y"],
        entry["heading_start"],
        entry["length"],
        entry["radius"],
        entry["curvature_sign"],
        entry["is_exit"],
    )


# -- acceptance 1: round trips ---------------------------------------------------------------------


def assert_only_shortened_curves(report) -> None:
    """The line's file gives vertical curves that overlap, and the reader says so (T-309)."""
    [warning] = report.warnings
    assert "shortened: 2, first at 16601 m" in warning


def test_kralupy_xml_round_trip_reads_back_the_same_alignment(kralupy, krovak):
    data, [back] = _round_trip([kralupy.alignment], krovak)
    assert_only_shortened_curves(back.report)
    assert_same_alignment(kralupy.alignment, back.alignment)


def test_kralupy_coypu_archive_round_trip(kralupy_coypu, krovak):
    source = read_source(kralupy_coypu)
    assert source.crs == krovak
    [alignment] = source.alignments
    data, [back] = _round_trip([alignment], krovak)
    assert_only_shortened_curves(back.report)
    assert_same_alignment(alignment, back.alignment)


def test_synthetic_tram_loop_round_trip_outside_krovak(tram_fixture):
    _, alignments = tram_fixture
    originals = list(alignments.values())
    data, backs = _round_trip(originals, EPSG_UTM)
    # The loop retraces its line in reverse after the full circle, a heading jump of 180°: the import names
    # that kink and nothing else (T-256).
    street, loop = backs
    assert street.report.warnings == []
    (kink,) = loop.report.kinks
    assert kink.angle_deg == pytest.approx(180.0, abs=1e-6)
    assert [loop.report.keyed[text].key for text in loop.report.warnings] == ["alignment.heading_kink"]
    for original, back in zip(originals, backs, strict=True):
        assert_same_alignment(
            original,
            back.alignment,
            heading_tol=TRAM_HEADING_TOL,
            rel_tol=TRAM_RELATIVE_TOL,
            position_tol=TRAM_POSITION_TOL,
        )


@pytest.mark.parametrize("group, entry", GOLDEN_ENTRIES, ids=[entry["name"] for _, entry in GOLDEN_ENTRIES])
def test_golden_transition_elements_round_trip(group, entry):
    alignment = Alignment.flat(HorizontalAlignment((_golden_segment(group, entry),)), name=entry["name"])
    if group == "bloss" and entry["curvature_start"] * entry["curvature_end"] < 0.0:
        with pytest.raises(
            ValueError, match=rf"'{entry['name']}' element 0 \(Spiral bloss\) changes curvature sign"
        ):
            write_landxml([alignment], EPSG_UTM)
        return
    _, [back] = _round_trip([alignment], EPSG_UTM)
    assert back.report.warnings == [], entry["name"]
    assert_same_alignment(alignment, back.alignment, position_tol=GOLDEN_POSITION_TOL)


def test_built_alignment_with_bloss_ramps_and_every_element_kind_round_trips():
    alignment = _chain()
    _, [back] = _round_trip([alignment], EPSG_UTM)
    assert back.report.warnings == []
    assert back.alignment.cant.ramp_shapes == alignment.cant.ramp_shapes
    assert_same_alignment(alignment, back.alignment, heading_tol=HEADING_TOL, position_tol=POSITION_TOL)


def test_chain_at_krovak_coordinates_round_trips_within_tolerance(krovak):
    alignment = _chain(e0=-732000.0, n0=-1024000.0)
    _, [back] = _round_trip([alignment], krovak)
    assert back.report.warnings == []
    assert_same_alignment(
        alignment,
        back.alignment,
        heading_tol=HEADING_TOL,
        rel_tol=KROVAK_RADIUS_REL_TOL,
        position_tol=POSITION_TOL,
    )


def test_kralupy_second_generation_is_byte_identical(kralupy, krovak):
    first = write_landxml([kralupy.alignment], krovak)
    once = to_alignment(read_landxml(first)[0], krovak).alignment
    assert write_landxml([once], krovak) == first


def test_chain_second_generation_moves_less_than_a_picometre():
    """Writing the re-read chain moves each point and heading by under 1e-12 (it measures 4.5e-13 m)."""
    first = write_landxml([_chain()], EPSG_UTM)
    once = to_alignment(read_landxml(first)[0], EPSG_UTM).alignment
    again = to_alignment(read_landxml(write_landxml([once], EPSG_UTM))[0], EPSG_UTM).alignment
    s = _samples(once)
    assert float(np.hypot(*(once.horizontal.point(s) - again.horizontal.point(s)).T).max()) <= 1e-12
    assert float(heading_difference(once.horizontal.heading(s), again.horizontal.heading(s)).max()) <= 1e-12


# -- spirals the reader cannot read back as one element ---------------------------------------------


def test_clothoid_through_zero_curvature_is_split_into_two_exact_elements():
    clothoid = Clothoid(0.0, 0.0, 0.0, 400.0, 1 / 200, -1 / 220)
    alignment = Alignment.flat(HorizontalAlignment((clothoid,)), name="s_curve")
    data = write_landxml([alignment], EPSG_UTM)
    spirals = _elements(data, "Spiral")
    assert len(spirals) == 2
    assert [el.get("rot") for el in spirals] == ["ccw", "cw"]
    assert [el.get("spiType") for el in spirals] == ["clothoid", "clothoid"]
    s_zero = 400.0 * (1 / 200) / ((1 / 200) + (1 / 220))
    assert math.isclose(float(spirals[1].get("staStart")), s_zero, rel_tol=1e-12)
    [back] = (to_alignment(raw, EPSG_UTM).alignment for raw in read_landxml(data))
    assert [s.kind for s in back.horizontal.segments] == ["clothoid", "clothoid"]
    assert math.isclose(back.station_end, alignment.station_end, rel_tol=1e-12)
    s = _samples(alignment)
    gap = np.hypot(*(alignment.horizontal.point(s) - back.horizontal.point(s)).T)
    assert float(gap.max()) <= POSITION_TOL
    assert float(heading_difference(alignment.horizontal.heading(s), back.horizontal.heading(s)).max()) <= (
        HEADING_TOL
    )


def test_bloss_through_zero_curvature_is_refused_naming_the_element():
    bloss = BlossCurve(0.0, 0.0, 0.0, 300.0, 1 / 300, -1 / 300)
    alignment = Alignment.flat(HorizontalAlignment((bloss,)), name="bloss_s")
    with pytest.raises(ValueError, match=r"'bloss_s' element 0 \(Spiral bloss\) changes curvature sign"):
        write_landxml([alignment], EPSG_UTM)


def test_spiral_whose_pi_is_behind_its_start_is_refused_naming_the_element():
    spiral = Clothoid(1000.0, 2000.0, 0.3, 400.0, 0.0, 1 / 50)
    alignment = Alignment.flat(HorizontalAlignment((spiral,)), name="looping")
    with pytest.raises(ValueError, match=r"'looping' element 0 \(Spiral clothoid\) turns .* PI"):
        write_landxml([alignment], EPSG_UTM)


def test_spiral_turning_exactly_pi_has_no_pi_and_is_refused():
    spiral = Clothoid(0.0, 0.0, 0.0, 100.0, 0.0, 2 * math.pi / 100.0)
    alignment = Alignment.flat(HorizontalAlignment((spiral,)), name="half_turn")
    with pytest.raises(ValueError, match=r"'half_turn' element 0 \(Spiral clothoid\)"):
        write_landxml([alignment], EPSG_UTM)


# -- acceptance 3: token conventions ----------------------------------------------------------


def test_positive_and_negative_krovak_tokens_read_back_to_the_same_en(kralupy, krovak):
    original = kralupy.alignment
    _, [positive] = _round_trip([original], krovak, krovak_tokens="positive")
    _, [negative] = _round_trip([original], krovak, krovak_tokens="negative")
    s = _samples(original)
    en = original.horizontal.point(s)
    for read in (positive, negative):
        assert float(np.hypot(*(read.alignment.horizontal.point(s) - en).T).max()) <= POSITION_TOL
        assert np.array_equal(
            read.alignment.horizontal.segments[0].start, original.horizontal.segments[0].start
        )


def test_positive_tokens_are_the_engineering_values_and_negative_tokens_the_true_ones(kralupy, krovak):
    first_start = kralupy.alignment.horizontal.segments[0].start
    positive = write_landxml([kralupy.alignment], krovak, krovak_tokens="positive").decode("utf-8")
    negative = write_landxml([kralupy.alignment], krovak, krovak_tokens="negative").decode("utf-8")
    north_token, east_token = (
        float(t) for t in re.search(r"<Start>([^<]+)</Start>", positive).group(1).split()
    )
    assert north_token == -first_start[1] and east_token == -first_start[0]
    assert north_token > 0 and east_token > 0
    true_n, true_e = (float(t) for t in re.search(r"<Start>([^<]+)</Start>", negative).group(1).split())
    assert true_n == first_start[1] and true_e == first_start[0]
    assert true_n < 0 and true_e < 0


def test_default_krovak_tokens_are_the_positive_engineering_values(kralupy, krovak):
    default = write_landxml([kralupy.alignment], krovak)
    assert default == write_landxml([kralupy.alignment], krovak, krovak_tokens="positive")
    north_token, east_token = (
        float(t) for t in re.search(rb"<Start>([^<]+)</Start>", default).group(1).split()
    )
    assert north_token > 0 and east_token > 0


def test_non_krovak_crs_writes_northing_then_easting_and_reads_back(tram_fixture):
    _, alignments = tram_fixture
    street = next(v for v in alignments.values() if v.name == "street")
    data = write_landxml([street], EPSG_UTM, krovak_tokens="negative")
    north, east = (float(t) for t in re.search(rb"<Start>([^<]+)</Start>", data).group(1).split())
    start = street.horizontal.segments[0].start
    assert (north, east) == (start[1], start[0])
    _, [back] = _round_trip([street], EPSG_UTM)
    assert np.array_equal(back.alignment.horizontal.segments[0].start, start)


def test_element_the_reader_would_misread_is_refused():
    crs = ProjectCRS("EPSG:5514")
    # Positive East and North values: neither token convention lets the reader recover them.
    flipped = _chain(e0=732000.0, n0=1024000.0)
    with pytest.raises(ValueError, match="krovak_tokens"):
        write_landxml([flipped], crs, krovak_tokens="positive")
    with pytest.raises(ValueError, match="cannot be written"):
        write_landxml([flipped], crs, krovak_tokens="negative")


def test_unknown_token_mode_is_refused(kralupy, krovak):
    with pytest.raises(ValueError, match="krovak_tokens"):
        write_landxml([kralupy.alignment], krovak, krovak_tokens="both")


# -- the file format: UTF-8, LF, repr numbers, no nan or inf --------------------------------------


def test_file_is_utf8_with_declaration_lf_and_the_landxml_namespace(kralupy, krovak):
    data = write_landxml([kralupy.alignment], krovak)
    assert data.startswith(b'<?xml version="1.0" encoding="UTF-8"?>\n')
    assert b"\r" not in data
    assert b'xmlns="http://www.landxml.org/schema/LandXML-1.2"' in data
    assert b"<Units>" in data and b'linearUnit="meter"' in data
    assert b'<CoordinateSystem epsgCode="5514"' in data
    assert b"<Application " in data and b'name="COYPU Builder"' in data


def test_indent_is_two_spaces_per_level_exactly():
    alignment = Alignment.flat(HorizontalAlignment((Line(0.0, 0.0, 0.0, 80.0),)), name="snip")
    lines = write_landxml([alignment], EPSG_UTM).decode("utf-8").split("\n")
    assert lines[0] == '<?xml version="1.0" encoding="UTF-8"?>'
    assert lines[2] == f'  <Application name="COYPU Builder" version="{__version__}"/>'
    assert lines[3] == "  <Units>"
    assert lines[4] == '    <Metric linearUnit="meter" areaUnit="squareMeter" volumeUnit="cubicMeter"/>'
    assert lines[5] == "  </Units>"
    assert lines[6] == '  <CoordinateSystem epsgCode="32633" desc="EPSG:32633"/>'


def test_every_float_token_is_the_shortest_repr_of_its_value(kralupy, krovak):
    data = write_landxml([kralupy.alignment, _chain()], EPSG_UTM)
    tokens = _float_tokens(data)
    assert len(tokens) > 500
    for token in tokens:
        assert repr(float(token)) == token, token
        assert math.isfinite(float(token)), token
    assert b"nan" not in data.lower()
    infinite = {match.group(1) for match in re.finditer(rb'(\w+)="INF"', data)}
    assert infinite <= {b"radiusStart", b"radiusEnd"}  # only a straight end radius is written INF


def test_non_finite_value_raises_naming_the_element():
    bad = Clothoid(100.0, 200.0, 0.2, 80.0, float("nan"), 0.0)
    alignment = Alignment.flat(HorizontalAlignment((Line(0.0, 0.0, 0.0, 50.0), bad)), name="broken")
    with pytest.raises(ValueError, match=r"'broken' element 1 \(Spiral clothoid\)"):
        write_landxml([alignment], EPSG_UTM)


def test_non_finite_cant_raises_naming_the_cant_station():
    cant = CantProfile(np.array([0.0, 50.0]), np.array([0.0, float("inf")]))
    line = Line(0.0, 0.0, 0.0, 50.0)
    alignment = Alignment(
        HorizontalAlignment((line,)),
        VerticalAlignment.constant(0.0, 0.0, 50.0),
        cant,
        name="cant_bad",
    )
    with pytest.raises(ValueError, match="cant_bad"):
        write_landxml([alignment], EPSG_UTM)


@pytest.mark.parametrize("name", ['A&B <C> "D" E', "a'b & c", "x>y"])
def test_name_with_xml_special_characters_round_trips_exactly(name):
    alignment = Alignment.flat(HorizontalAlignment((Line(0.0, 0.0, 0.0, 50.0),)), name=name)
    data = write_landxml([alignment], EPSG_UTM)
    assert _elements(data, "Alignment")[0].get("name") == name
    [back] = (to_alignment(raw, EPSG_UTM).alignment for raw in read_landxml(data))
    assert back.name == name


@pytest.mark.parametrize("name", ["A\x0bB", "A\nB", "A\tB", "A\x00B", "A\rB"])
def test_name_with_a_control_character_is_refused(name):
    alignment = Alignment.flat(HorizontalAlignment((Line(0.0, 0.0, 0.0, 50.0),)), name=name)
    with pytest.raises(ValueError, match="control character"):
        write_landxml([alignment], EPSG_UTM)


@pytest.mark.parametrize("application", ["COYPU", "coypu", "COYPU Feeder", "Rail", "RAIL", "My COYPU Feeder"])
def test_application_name_the_reader_keys_a_dialect_on_is_refused(application):
    alignment = Alignment.flat(HorizontalAlignment((Line(0.0, 0.0, 0.0, 50.0),)), name="app")
    with pytest.raises(ValueError, match="known dialect"):
        write_landxml([alignment], EPSG_UTM, application=(application, "1"))


def test_the_default_application_name_is_accepted():
    alignment = Alignment.flat(HorizontalAlignment((Line(0.0, 0.0, 0.0, 50.0),)), name="app")
    assert b'name="COYPU Builder"' in write_landxml([alignment], EPSG_UTM, application=("COYPU Builder", "1"))


# -- what the file says, checked on the written XML --------------------------------------------


def test_curve_and_spiral_pis_agree_with_the_kralupy_source_within_a_millimetre(kralupy_xml, krovak):
    source = _pi_by_element(kralupy_xml.read_bytes())
    back = to_alignment(read_landxml(kralupy_xml)[0], krovak).alignment
    written = _pi_by_element(write_landxml([back], krovak))
    assert [kind for kind, _ in source] == [kind for kind, _ in written]
    compared = 0
    for (_, pi_source), (_, pi_written) in zip(source, written, strict=True):
        if pi_source is None:
            continue  # the source carries no PI for this element, so there is nothing to compare
        compared += 1
        assert math.dist(pi_source, pi_written) <= 1e-3
    assert compared == 32  # the source carries a PI on each of its 32 spirals and on none of its curves


def test_curve_pi_lies_on_both_tangents_of_its_arc(kralupy, krovak):
    """A Curve's PI is the intersection of its start and end tangents, so it lies on each of them. The source
    carries no curve PIs, so this is checked on the geometry rather than against the file."""
    alignments = [(kralupy.alignment, krovak), (_chain(), EPSG_UTM)]
    for alignment, crs in alignments:
        curves = [s for s in alignment.horizontal.segments if s.kind == "arc"]
        written = _elements(write_landxml([alignment], crs), "Curve")
        assert len(written) == len(curves) > 0
        for segment, element in zip(curves, written, strict=True):
            north_token, east_token = (float(v) for v in element.find(f"{{{LANDXML_NS}}}PI").text.split())
            sign = -1.0 if crs.is_krovak else 1.0  # Krovak positive tokens are (-N, -E)
            pi = np.array([sign * east_token, sign * north_token])
            d0 = np.array([math.cos(segment.heading_start), math.sin(segment.heading_start)])
            d1 = np.array([math.cos(segment.heading_end), math.sin(segment.heading_end)])
            off_start = (pi - segment.start)[0] * d0[1] - (pi - segment.start)[1] * d0[0]
            off_end = (pi - segment.end)[0] * d1[1] - (pi - segment.end)[1] * d1[0]
            assert abs(off_start) <= 1e-6 and abs(off_end) <= 1e-6, (off_start, off_end)


def test_curve_radius_attribute_is_the_element_radius(kralupy, krovak):
    data = write_landxml([kralupy.alignment], krovak)
    expected = [s.radius for s in kralupy.alignment.horizontal.segments if s.kind == "arc"]
    assert [float(el.get("radius")) for el in _elements(data, "Curve")] == expected
    chain = write_landxml([_chain()], EPSG_UTM)
    assert [float(el.get("radius")) for el in _elements(chain, "Curve")] == [300.0]


def test_cant_station_curvature_sign_carries_the_cant_direction_and_applied_cant_is_the_magnitude():
    line = Line(0.0, 0.0, 0.0, 100.0)
    right = CircularArc(*line.end, line.heading_end, 200.0, -1 / 300)
    cant = CantProfile(np.array([50.0, 250.0]), np.array([60.0, -60.0]))
    alignment = Alignment(
        HorizontalAlignment((line, right)),
        VerticalAlignment.constant(0.0, 0.0, 300.0),
        cant,
        name="cant_direction",
    )
    data = write_landxml([alignment], EPSG_UTM)
    stations = _elements(data, "CantStation")
    assert [el.get("curvature") for el in stations] == ["ccw", "cw"]
    assert [el.get("appliedCant") for el in stations] == ["60.0", "60.0"]


def test_rotation_point_for_a_centreline_pivot_is_centerline():
    line = Line(0.0, 0.0, 0.0, 80.0)
    cant = CantProfile(np.array([0.0, 80.0]), np.array([40.0, 40.0]), pivot=RotationPivot.CENTERLINE)
    alignment = Alignment(HorizontalAlignment((line,)), VerticalAlignment.constant(0.0, 0.0, 80.0), cant)
    [el] = _elements(write_landxml([alignment], EPSG_UTM), "Cant")
    assert el.get("rotationPoint") == "centerline"


def test_gauge_and_base_are_written_in_metres():
    line = Line(0.0, 0.0, 0.0, 80.0)
    cant = CantProfile(
        np.array([0.0, 80.0]),
        np.array([40.0, 40.0]),
        gauge_mm=1000.0,
        superelevation_base_mm=1100.0,
    )
    alignment = Alignment(HorizontalAlignment((line,)), VerticalAlignment.constant(0.0, 0.0, 80.0), cant)
    [el] = _elements(write_landxml([alignment], EPSG_UTM), "Cant")
    assert el.get("gauge") == "1.0"
    assert el.get("superelevationBase") == "1.1"
    [chain_cant] = _elements(write_landxml([_chain()], EPSG_UTM), "Cant")
    assert chain_cant.get("gauge") == "1.435"
    assert chain_cant.get("superelevationBase") == "1.5"


# -- profile and cant defaults ---------------------------------------------------------------------


def test_empty_profile_writes_no_profile_and_reads_back_as_the_constant_profile():
    line = Line(0.0, 0.0, 0.0, 80.0)
    alignment = Alignment.flat(HorizontalAlignment((line,)), elevation=0.0, name="flat")
    data = write_landxml([alignment], EPSG_UTM)
    assert b"<Profile" not in data
    [back] = (to_alignment(raw, EPSG_UTM).alignment for raw in read_landxml(data))
    assert np.array_equal(back.vertical.pvi_stations, np.array([0.0, 80.0]))
    assert np.array_equal(back.vertical.elevation(np.array([0.0, 40.0, 80.0])), np.zeros(3))


def test_profile_with_heights_is_written_and_read_back():
    line = Line(0.0, 0.0, 0.0, 80.0)
    vertical = VerticalAlignment(np.array([0.0, 80.0]), np.array([10.0, 12.0]))
    alignment = Alignment(HorizontalAlignment((line,)), vertical, CantProfile.zero(0.0, 80.0), name="sloped")
    data = write_landxml([alignment], EPSG_UTM)
    assert b"<Profile" in data
    [back] = (to_alignment(raw, EPSG_UTM).alignment for raw in read_landxml(data))
    assert np.array_equal(back.vertical.pvi_elevations, np.array([10.0, 12.0]))


def test_zero_cant_writes_no_cant_element_and_reads_back_as_zero():
    line = Line(0.0, 0.0, 0.0, 80.0)
    alignment = Alignment.flat(HorizontalAlignment((line,)), name="straight")
    data = write_landxml([alignment], EPSG_UTM)
    assert b"<Cant" not in data
    [back] = (to_alignment(raw, EPSG_UTM).alignment for raw in read_landxml(data))
    assert np.array_equal(back.cant.cant(np.linspace(0.0, 80.0, 9)), np.zeros(9))
    assert back.cant.gauge_mm == 1435.0


def test_zero_cant_with_a_tram_gauge_keeps_its_gauge():
    line = Line(0.0, 0.0, 0.0, 80.0)
    cant = CantProfile.zero(0.0, 80.0, gauge_mm=1000.0, superelevation_base_mm=1100.0)
    alignment = Alignment(HorizontalAlignment((line,)), VerticalAlignment.constant(0.0, 0.0, 80.0), cant)
    data = write_landxml([alignment], EPSG_UTM)
    assert b"<Cant" in data
    [back] = (to_alignment(raw, EPSG_UTM).alignment for raw in read_landxml(data))
    assert back.cant.gauge_mm == 1000.0
    assert back.cant.superelevation_base_mm == 1100.0


@pytest.mark.parametrize(
    "segment",
    [
        Line(0.0, 0.0, 0.4, 75.0),
        CircularArc(0.0, 0.0, 0.0, 120.0, 1 / 150),
        Clothoid(0.0, 0.0, 0.0, 90.0, 0.0, 1 / 200),
        BlossCurve(0.0, 0.0, 0.0, 110.0, 1 / 300, 0.0),
    ],
    ids=["line", "arc", "clothoid", "bloss"],
)
def test_single_element_alignment_round_trips(segment):
    alignment = Alignment.flat(HorizontalAlignment((segment,)), name="single")
    _, [back] = _round_trip([alignment], EPSG_UTM)
    assert back.report.warnings == []
    assert_same_alignment(alignment, back.alignment, heading_tol=HEADING_TOL, position_tol=POSITION_TOL)


def test_alignment_starting_at_a_non_zero_station_round_trips():
    alignment = _chain(station0=5432.1)
    assert alignment.station_start == 5432.1
    _, [back] = _round_trip([alignment], EPSG_UTM)
    assert back.alignment.station_start == 5432.1
    assert_same_alignment(alignment, back.alignment, heading_tol=HEADING_TOL, position_tol=POSITION_TOL)


def test_circular_and_parabolic_vertical_curves_round_trip():
    line = Line(0.0, 0.0, 0.0, 400.0)
    vertical = VerticalAlignment(
        np.array([0.0, 200.0, 400.0]),
        np.array([10.0, 12.0, 9.0]),
        (VerticalCurve(200.0, 80.0, "circular", 1200.0),),
    )
    alignment = Alignment(HorizontalAlignment((line,)), vertical, CantProfile.zero(0.0, 400.0))
    _, [back] = _round_trip([alignment], EPSG_UTM)
    assert [(c.station, c.length, c.kind, c.radius) for c in back.alignment.vertical.curves] == [
        (200.0, 80.0, "circular", 1200.0)
    ]
    parabolic = VerticalAlignment(
        np.array([0.0, 200.0, 400.0]),
        np.array([10.0, 12.0, 9.0]),
        (VerticalCurve(200.0, 60.0, "parabolic"),),
    )
    alignment = Alignment(HorizontalAlignment((line,)), parabolic, CantProfile.zero(0.0, 400.0))
    _, [back] = _round_trip([alignment], EPSG_UTM)
    assert [(c.station, c.length, c.kind) for c in back.alignment.vertical.curves] == [
        (200.0, 60.0, "parabolic")
    ]


# -- Bloss cant ramps through the reader -----------------------------------------------------


def _cant_document(stations_xml: str) -> bytes:
    text = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2" version="1.2">'
        '<Application name="COYPU synthetic" version="1"/>'
        '<Alignments><Alignment name="ramps" staStart="0" length="200">'
        '<CoordGeom><Line staStart="0"><Start>0 0</Start><End>200 0</End></Line></CoordGeom>'
        f"{stations_xml}</Alignment></Alignments></LandXML>"
    )
    return text.encode("utf-8")


def test_transition_type_bloss_reads_into_ramp_shapes():
    document = _cant_document(
        '<Cant gauge="1.435" superelevationBase="1.5" rotationPoint="insideRail">'
        '<CantStation station="0" appliedCant="0" transitionType="bloss"/>'
        '<CantStation station="100" appliedCant="80"/>'
        '<CantStation station="200" appliedCant="0"/>'
        "</Cant>"
    )
    [raw] = read_landxml(document)
    conversion = to_alignment(raw, EPSG_UTM)
    assert conversion.alignment.cant.ramp_shapes == (RampShape.BLOSS, RampShape.LINEAR)
    assert conversion.report.warnings == []
    s = np.array([50.0])
    assert math.isclose(float(conversion.alignment.cant.cant(s)[0]), 40.0)


def test_cant_without_transition_type_keeps_no_ramp_shapes():
    document = _cant_document(
        '<Cant gauge="1.435" superelevationBase="1.5" rotationPoint="insideRail">'
        '<CantStation station="0" appliedCant="0"/><CantStation station="200" appliedCant="20"/></Cant>'
    )
    [raw] = read_landxml(document)
    assert to_alignment(raw, EPSG_UTM).alignment.cant.ramp_shapes is None


def test_unknown_transition_type_warns_and_is_read_as_linear():
    document = _cant_document(
        '<Cant gauge="1.435" superelevationBase="1.5" rotationPoint="insideRail">'
        '<CantStation station="0" appliedCant="0" transitionType="sine"/>'
        '<CantStation station="200" appliedCant="20"/></Cant>'
    )
    [raw] = read_landxml(document)
    conversion = to_alignment(raw, EPSG_UTM)
    assert conversion.alignment.cant.ramp_shapes is None
    assert any("'sine'" in warning for warning in conversion.report.warnings)


def test_unsorted_cant_stations_ignore_bloss_with_a_warning():
    document = _cant_document(
        '<Cant gauge="1.435" superelevationBase="1.5" rotationPoint="insideRail">'
        '<CantStation station="200" appliedCant="0" transitionType="bloss"/>'
        '<CantStation station="0" appliedCant="20"/></Cant>'
    )
    [raw] = read_landxml(document)
    conversion = to_alignment(raw, EPSG_UTM)
    assert conversion.alignment.cant.ramp_shapes is None
    assert any("not strictly increasing" in w for w in conversion.report.warnings)


def test_bloss_on_the_last_station_has_no_interval_and_is_ignored():
    document = _cant_document(
        '<Cant gauge="1.435" superelevationBase="1.5" rotationPoint="insideRail">'
        '<CantStation station="0" appliedCant="0"/>'
        '<CantStation station="200" appliedCant="20" transitionType="bloss"/></Cant>'
    )
    [raw] = read_landxml(document)
    assert to_alignment(raw, EPSG_UTM).alignment.cant.ramp_shapes is None


def test_bloss_ramp_survives_the_written_file():
    chain = _chain()
    data = write_landxml([chain], EPSG_UTM)
    assert data.count(b'transitionType="bloss"') == 3
    _, [back] = _round_trip([chain], EPSG_UTM)
    assert back.alignment.cant.ramp_shapes == chain.cant.ramp_shapes


# -- CLI ------------------------------------------------------------------------------------


def test_cli_exports_the_kralupy_fixture_and_the_output_round_trips(kralupy_xml, krovak, tmp_path, capsys):
    out = tmp_path / "kralupy_out.xml"
    assert main(["landxml", "export", str(kralupy_xml), "-o", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "alignment 'Track 1': length 18184.972 m" in printed
    assert "Spiral 32 (clothoid 32)" in printed
    [back] = (to_alignment(raw, krovak) for raw in read_landxml(out))
    original = to_alignment(read_landxml(kralupy_xml)[0], krovak).alignment
    assert_same_alignment(original, back.alignment)


def test_cli_summary_lists_each_element_type(kralupy, krovak):
    data = write_landxml([kralupy.alignment], krovak)
    [line] = summary_lines(data)
    assert line.startswith("alignment 'Track 1': length")
    assert "Line " in line and "Curve " in line and "Spiral 32" in line


def test_cli_exports_a_coypu_archive_and_the_output_reads_back_to_the_archive_alignment(
    kralupy_coypu, tmp_path
):
    out = tmp_path / "archive_out.xml"
    assert main(["landxml", "export", str(kralupy_coypu), "-o", str(out)]) == 0
    source = read_source(kralupy_coypu)
    [back] = (to_alignment(raw, source.crs) for raw in read_landxml(out))
    assert_same_alignment(source.alignments[0], back.alignment)


def test_cli_missing_file_exits_one_with_a_sentence(tmp_path, capsys):
    code = main(["landxml", "export", str(tmp_path / "nope.xml"), "-o", str(tmp_path / "out.xml")])
    assert code == 1
    err = capsys.readouterr().err
    assert err.startswith("error: no such file")
    assert err.count("\n") == 1


def test_cli_file_without_alignments_exits_one(tmp_path, capsys):
    source = tmp_path / "empty.xml"
    source.write_bytes(b'<?xml version="1.0"?><LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2"/>')
    assert main(["landxml", "export", str(source), "-o", str(tmp_path / "out.xml")]) == 1
    assert "contains no <Alignment> element" in capsys.readouterr().err


def test_cli_unreadable_xml_exits_one(tmp_path, capsys):
    source = tmp_path / "broken.xml"
    source.write_bytes(b"<LandXML><Alignments>")
    assert main(["landxml", "export", str(source), "-o", str(tmp_path / "out.xml")]) == 1
    assert "cannot read broken.xml" in capsys.readouterr().err


def test_cli_missing_output_folder_exits_one(kralupy_xml, tmp_path, capsys):
    code = main(["landxml", "export", str(kralupy_xml), "-o", str(tmp_path / "missing" / "out.xml")])
    assert code == 1
    assert "output folder does not exist" in capsys.readouterr().err


def test_cli_refuses_to_overwrite_an_existing_output_without_force(kralupy_xml, tmp_path, capsys):
    out = tmp_path / "out.xml"
    out.write_bytes(b"keep me")
    assert main(["landxml", "export", str(kralupy_xml), "-o", str(out)]) == 1
    err = capsys.readouterr().err
    assert err.startswith("error: refusing to overwrite") and "--force" in err
    assert out.read_bytes() == b"keep me"


def test_cli_force_replaces_an_existing_output(kralupy_xml, tmp_path):
    out = tmp_path / "out.xml"
    out.write_bytes(b"old")
    assert main(["landxml", "export", str(kralupy_xml), "-o", str(out), "--force"]) == 0
    assert out.read_bytes().startswith(b'<?xml version="1.0" encoding="UTF-8"?>')


def test_cli_refuses_an_output_that_is_the_source_even_with_force(kralupy_xml, tmp_path, capsys):
    source = tmp_path / "source.xml"
    source.write_bytes(kralupy_xml.read_bytes())
    before = source.read_bytes()
    assert main(["landxml", "export", str(source), "-o", str(source), "--force"]) == 1
    assert "would overwrite the source file source.xml" in capsys.readouterr().err
    assert source.read_bytes() == before


def test_cli_refuses_a_geographic_crs_with_one_sentence(kralupy_xml, tmp_path, capsys):
    out = tmp_path / "geo.xml"
    assert main(["landxml", "export", str(kralupy_xml), "-o", str(out), "--crs", "EPSG:4326"]) == 1
    err = capsys.readouterr().err
    assert "is geographic" in err and err.count("\n") == 1
    assert not out.exists()

"""The unit of length of a LandXML file (T-309): the same line written in feet, US survey feet, millimetres
and centimetres is the line in metres, and a unit Builder does not know is refused."""

from __future__ import annotations

import math
import re
from functools import cache

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    ChainageBreak,
    CurveCant,
    TransitionSpec,
    evaluate,
)
from coypu_io_landxml.reader import StationEquation, read_landxml, to_alignment
from coypu_io_landxml.writer import write_landxml
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.lrs import frames
from coypu_kernel.messages import MessageError
from coypu_kernel.modes import Mode
from coypu_server.session import Session
from fixtures.synthetic.placement import ok, refused

KROVAK = ProjectCRS("EPSG:5514")
FOOT, SURVEY_FOOT = 0.3048, 1200.0 / 3937.0
LENGTH_ATTRIBUTES = ("staStart", "length", "radius", "radiusStart", "radiusEnd", "station", "staInternal")
LENGTH_ATTRIBUTES += ("staBack", "staAhead", "chord", "tangent", "external", "midOrd", "constant")
UNITS = {
    "foot": ("Imperial", FOOT),
    "USSurveyFoot": ("Imperial", SURVEY_FOOT),
    "millimeter": ("Metric", 0.001),
    "centimeter": ("Metric", 0.01),
    "kilometer": ("Metric", 1000.0),
}


@cache
def curved_line() -> str:
    """A line with a clothoid curve of R 300 m, a vertical curve, cant and a station equation, in metres."""
    spec = TransitionSpec("clothoid", 100.0)
    design = AlignmentDesign(
        id="line",
        name="Line",
        mode=Mode.HEAVY_RAIL,
        station_start=12_000.0,
        pis=(
            PI(-742_000.0, -1_027_000.0, None),
            PI(-741_400.0, -1_027_000.0, 300.0, spec, spec),
            PI(-741_300.0, -1_026_300.0, None),
        ),
        vpis=(VPI(12_000.0, 200.0), VPI(12_400.0, 208.0, 5_000.0), VPI(13_100.0, 201.0)),
        cant=(CurveCant(1, 100.0),),
        chainage_breaks=(ChainageBreak(12_500.0, 12_500.0, 20_000.0),),
    )
    breaks = [StationEquation(b.station, b.back, b.ahead) for b in design.chainage_breaks]
    return write_landxml([evaluate(design)], KROVAK, station_equations=[breaks]).decode()


def in_unit(text: str, name: str, *, elevation: str | None = None) -> str:
    """The LandXML `text`, which is in metres, with every length written in the unit `name`."""
    tag, metres = UNITS[name]
    height = UNITS[elevation][1] if elevation else metres

    def scaled(value: str, by: float) -> str:
        return repr(float(value) / by)

    def attributes(match: re.Match) -> str:
        if (
            match["name"] == "station"
            and "CantStation" not in match.string[: match.start()].rsplit("<", 1)[-1]
        ):
            return match[0]
        value = match["value"]
        return match[0] if value == "INF" else f'{match["name"]}="{scaled(value, metres)}"'

    pattern = rf'(?<![A-Za-z])(?P<name>{"|".join(LENGTH_ATTRIBUTES)})="(?P<value>[^"]+)"'
    text = re.sub(pattern, attributes, text)
    text = re.sub(
        r"(<(?P<tag>Start|PI|Center|End)>)([^<]+)(</(?P=tag)>)",
        lambda m: m[1] + " ".join(scaled(v, metres) for v in m[3].split()) + m[4],
        text,
    )

    def heights(match: re.Match) -> str:
        station, level = match[2].split()
        return f"{match[1]}{scaled(station, metres)} {scaled(level, height)}{match[3]}"

    text = re.sub(r"(<(?:PVI|CircCurve|ParaCurve)[^>]*>)([^<]+)(</)", heights, text)
    extra = f' elevationUnit="{elevation}"' if elevation else ""
    return re.sub(r"<Metric [^>]*/>", f'<{tag} linearUnit="{name}"{extra}/>', text)


@pytest.mark.parametrize("name", list(UNITS))
def test_a_file_in_another_unit_is_the_line_in_metres(name):
    text = curved_line()
    [metres] = read_landxml(text.encode())
    [other] = read_landxml(in_unit(text, name).encode())
    a, b = to_alignment(metres, KROVAK), to_alignment(other, KROVAK)
    assert b.alignment.length == pytest.approx(a.alignment.length, abs=1e-6)
    assert b.alignment.length > 1000.0
    stations = np.linspace(a.alignment.station_start, a.alignment.station_end, 400)
    np.testing.assert_allclose(
        frames(b.alignment, stations).origin, frames(a.alignment, stations).origin, rtol=0.0, atol=1e-5
    )
    np.testing.assert_allclose(b.alignment.cant.cant(stations), a.alignment.cant.cant(stations), atol=1e-6)
    assert b.alignment.cant.gauge_mm == pytest.approx(a.alignment.cant.gauge_mm)
    [was], [now] = a.station_equations, b.station_equations
    assert (now.station, now.back, now.ahead) == pytest.approx((was.station, was.back, was.ahead), abs=1e-6)
    kinds = [(s.kind, s.curvature_start) for s in a.alignment.horizontal.segments]
    for segment, (kind, curvature) in zip(b.alignment.horizontal.segments, kinds, strict=True):
        assert segment.kind == kind and segment.curvature_start == pytest.approx(curvature, abs=1e-12)
    [note] = [w for w in b.report.warnings if w in b.report.keyed]
    assert b.report.keyed[note].key == "landxml.unit_converted" and f"'{name}'" in note
    assert not a.report.keyed, "a file in metres says nothing"


def test_heights_in_a_unit_of_their_own():
    text = curved_line()
    [raw] = read_landxml(in_unit(text, "kilometer", elevation="foot").encode())
    [metres] = read_landxml(text.encode())
    a, b = to_alignment(metres, KROVAK).alignment, to_alignment(raw, KROVAK).alignment
    stations = np.linspace(a.station_start, a.station_end, 50)
    np.testing.assert_allclose(b.vertical.elevation(stations), a.vertical.elevation(stations), atol=1e-6)


def test_cant_in_inches_beside_a_gauge_in_feet():
    """A foot file whose gauge is not in millimetres gives its cant in inches: 4 in is 101.6 mm."""
    text = in_unit(curved_line(), "foot")
    text = re.sub(
        r' gauge="[^"]+" superelevationBase="[^"]+"', ' gauge="4.7083" superelevationBase="4.9213"', text
    )
    text = re.sub(r'appliedCant="(\d[^"]*)"', lambda m: f'appliedCant="{float(m[1]) / 25.4!r}"', text)
    assert 'gauge="4.7083"' in text
    [raw] = read_landxml(text.encode())
    [metres] = read_landxml(curved_line().encode())
    assert raw.cant.gauge == pytest.approx(1.4351, abs=1e-4)
    assert max(raw.cant.values) == pytest.approx(max(metres.cant.values))


@pytest.mark.parametrize(
    "units", ['<Metric linearUnit="yard"/>', '<Imperial linearUnit="chain"/>', "<Imperial/>"]
)
def test_an_unknown_unit_is_refused_by_its_name(units):
    text = re.sub(r"<Metric [^>]*/>", units, curved_line())
    with pytest.raises(MessageError) as caught:
        read_landxml(text.encode())
    assert caught.value.key == "landxml.unit_refused"
    assert "metres" in str(caught.value) and "feet" in str(caught.value)


def test_a_file_without_a_unit_is_in_metres():
    text = re.sub(r"<Units>.*?</Units>", "", curved_line(), flags=re.S)
    [raw] = read_landxml(text.encode())
    assert not raw.unit.converts and raw.length == pytest.approx(
        read_landxml(curved_line().encode())[0].length
    )


async def test_the_import_names_the_unit_and_refuses_an_unknown_one(tmp_path):
    session = Session(session_id="units", expected_token=None, hello_received=True)
    await ok(session, "project.new", {"crs": "EPSG:5514"})
    path = tmp_path / "feet.xml"
    path.write_bytes(in_unit(curved_line(), "foot").encode())
    [found] = (await ok(session, "import.landxml", {"path": str(path)}))["alignments"]
    keys = [ref["key"] for ref in found["warning_refs"]]
    assert "landxml.unit_converted" in keys
    assert math.isclose(found["length"], read_landxml(curved_line().encode())[0].length, abs_tol=1e-6)
    path.write_bytes(re.sub(r"<Metric [^>]*/>", '<Metric linearUnit="yard"/>', curved_line()).encode())
    error = await refused(session, "import.landxml", {"path": str(path)})
    assert error.key == "landxml.unit_refused" and "'yard'" in error.message


def test_the_writer_still_writes_metres():
    [raw] = read_landxml(in_unit(curved_line(), "foot").encode())
    text = write_landxml([to_alignment(raw, KROVAK).alignment], KROVAK).decode()
    assert '<Metric linearUnit="meter"' in text and float(re.search(r'length="([\d.]+)"', text)[1]) > 1000.0

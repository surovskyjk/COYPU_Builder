"""The station equations of a LandXML file (T-309): an import keeps them, a design derived from it takes them,
the project's file and the export give them back, and one that cannot be kept is named with its station."""

from __future__ import annotations

import re

import pytest

from coypu_cli.landxml import read_source
from coypu_io_landxml.reader import read_landxml, to_alignment
from coypu_kernel.crs import ProjectCRS
from coypu_server.session import Session
from fixtures.synthetic.placement import ok
from test_landxml_units import curved_line

EQUATION = '<StaEquation staInternal="12500.0" staBack="12500.0" staAhead="20000.0"/>'
BREAK = {"station": 12_500.0, "back": 12_500.0, "ahead": 20_000.0}


def with_equations(*items: str) -> bytes:
    text = curved_line()
    assert EQUATION in text
    return text.replace(EQUATION, "".join(items)).encode()


async def _shown(session: Session, alignment_id: str) -> list[dict]:
    return [
        dict(b)
        for b in (await ok(session, "alignment.bands", {"alignment_id": alignment_id}))["chainage_breaks"]
    ]


async def test_an_imports_equations_reach_what_is_shown_the_file_the_design_and_the_export(tmp_path):
    session = Session(session_id="equations", expected_token=None, hello_received=True)
    await ok(session, "project.new", {"crs": "EPSG:5514"})
    path = tmp_path / "line.xml"
    path.write_bytes(with_equations(EQUATION))
    [found] = (await ok(session, "import.landxml", {"path": str(path)}))["alignments"]
    line = found["alignment_id"]
    assert found["warnings"] == () and found["station_start"] == 12_000.0
    assert await _shown(session, line) == [BREAK]
    table = await ok(session, "design.setting_out", {"design_id": line, "interval_m": 250.0})
    chainages = {p["station"]: p["chainage"] for p in table["lines"][0]["points"]}
    assert chainages[12_250.0] == 12_250.0 and chainages[12_750.0] == 20_250.0

    project = tmp_path / "line.coypub"
    await ok(session, "project.save", {"path": str(project)})
    await ok(session, "project.new", {})
    await ok(session, "project.open", {"path": str(project)})
    assert await _shown(session, line) == [BREAK]

    design = (await ok(session, "design.derive", {"alignment_id": line}))["design_id"]
    assert await _shown(session, design) == [BREAK]
    out = tmp_path / "out.xml"
    await ok(session, "design.export_landxml", {"design_ids": [design], "path": str(out)})
    assert EQUATION in out.read_text("utf-8")
    [raw] = read_landxml(out)
    assert [(e.station, e.back, e.ahead) for e in raw.station_equations] == [(12_500.0, 12_500.0, 20_000.0)]


def _converted(*items: str):
    [raw] = read_landxml(with_equations(*items))
    return to_alignment(raw, ProjectCRS("EPSG:5514"))


@pytest.mark.parametrize(
    ("item", "key", "station"),
    [
        ('<StaEquation staInternal="12600" staBack="12600" staAhead="30000" staIncrement="decreasing"/>',
         "landxml.equation_decreasing", 12_600.0),
        ('<StaEquation staInternal="99000" staBack="99000" staAhead="30000"/>',
         "landxml.equation_outside", 99_000.0),
        ('<StaEquation staInternal="12500" staBack="20000" staAhead="30000"/>',
         "landxml.equation_repeated", 12_500.0),
        ('<StaEquation staBack="12700" staAhead="30000"/>', "landxml.equation_incomplete", 30_000.0),
        ('<StaEquation staInternal="12700"/>', "landxml.equation_incomplete", 12_700.0),
    ],
)  # fmt: skip
def test_an_equation_that_cannot_be_kept_is_named_with_its_station(item, key, station):
    result = _converted(EQUATION, item)
    assert [e.ahead for e in result.station_equations] == [20_000.0]
    [warning] = result.report.keyed.values()
    assert (warning.key, warning.message_args["station"]) == (key, station)
    assert f"{station:.3f} m" in warning.message and warning.message in result.report.warnings


def test_two_equations_are_kept_in_the_order_of_the_line():
    second = '<StaEquation staInternal="12800.0" staBack="20300.0" staAhead="5000.0"/>'
    result = _converted(second, EQUATION)
    assert [(e.station, e.ahead) for e in result.station_equations] == [
        (12_500.0, 20_000.0),
        (12_800.0, 5_000.0),
    ]
    assert not result.report.keyed


def test_a_missing_back_is_the_chainage_that_reaches_the_equation_and_a_wrong_one_is_named():
    result = _converted(EQUATION, '<StaEquation staInternal="12800.0" staAhead="5000.0"/>')
    assert result.station_equations[1].back == 20_300.0 and not result.report.keyed
    result = _converted(EQUATION, '<StaEquation staInternal="12800.0" staBack="20310.0" staAhead="5000.0"/>')
    assert [e.ahead for e in result.station_equations] == [20_000.0, 5_000.0]
    assert [w.key for w in result.report.keyed.values()] == ["landxml.equation_back"]


def test_the_command_line_keeps_the_equations(tmp_path):
    path = tmp_path / "line.xml"
    path.write_bytes(with_equations(EQUATION))
    [[equation]] = read_source(path).equations
    assert re.search(r'staAhead="20000.0"', EQUATION) and equation.ahead == 20_000.0

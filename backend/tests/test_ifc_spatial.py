"""The Kralupy skeleton of the IFC export (ADR 0024 §2 and §3, T-222 acceptance 3).

One project, one site, one railway with its track parts, one road with its carriageway, and the map conversion
equal to the base point.
"""

from __future__ import annotations

import pytest

from test_document_edits import Wire
from test_ifc_server import TIME, _kralupy, _open

ifcopenshell = pytest.importorskip("ifcopenshell")


async def test_the_kralupy_skeleton_has_one_project_site_railway_and_road(tmp_path):
    wire = Wire()
    await _kralupy(wire)
    out = tmp_path / "out" / "kralupy.ifc"
    out.parent.mkdir()
    result = await wire.ok("ifc.export", {"path": str(out), "options": {"time": TIME}})
    file = _open(out)
    assert result["products"] == len(file.by_type("IfcProduct"))
    # the alignments with their layouts, segments and referents (T-223) are products too
    positioning = [
        p for p in file.by_type("IfcProduct") if p.is_a("IfcPositioningElement") or p.is_a("IfcLinearElement")
    ]
    assert file.by_type("IfcAlignment") and positioning
    # the track's rails, courses and earthworks are products too (T-224 A); sleepers are off in this export
    track = [
        p
        for p in file.by_type("IfcProduct")
        if p.is_a("IfcRail")
        or p.is_a("IfcCourse")
        or p.is_a("IfcEarthworksCut")
        or p.is_a("IfcEarthworksFill")
    ]
    assert track
    assert (
        result["products"] - len(positioning) - len(track) == 7
    )  # four parts, the site, the railway, the road
    assert len(file.by_type("IfcProject")) == 1
    assert len(file.by_type("IfcSite")) == 1
    railway = file.by_type("IfcRailway")
    road = file.by_type("IfcRoad")
    assert len(railway) == 1 and len(road) == 1
    tracks = [p for p in file.by_type("IfcRailwayPart") if p.PredefinedType == "TRACK"]
    carriageways = [p for p in file.by_type("IfcRoadPart") if p.PredefinedType == "CARRIAGEWAY"]
    assert len(tracks) == 3
    assert len(carriageways) == 1


async def test_the_map_conversion_equals_the_base_point_to_a_nanometre(tmp_path):
    wire = Wire()
    await _kralupy(wire)
    out = tmp_path / "out" / "map.ifc"
    out.parent.mkdir()
    await wire.ok("ifc.export", {"path": str(out), "options": {"time": TIME}})
    file = _open(out)
    conversion = file.by_type("IfcMapConversion")[0]
    base = wire.project.base_point
    assert conversion.Eastings == pytest.approx(base.easting, abs=1e-9)
    assert conversion.Northings == pytest.approx(base.northing, abs=1e-9)
    assert conversion.OrthogonalHeight == pytest.approx(base.height, abs=1e-9)

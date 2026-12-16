"""T-224 A, contract 4: a turnout and a diamond crossing on Kralupy export with one assembly each, every rail
line by its role, and the bearers of the solved junction; the layer 1 and 2 validation finds nothing.

The bearer count is the quantity record `junction.bearer.count` (T-211 B) of the junction, not the
export's own list of bearers.
"""

from __future__ import annotations

import math
import uuid
from pathlib import Path

import pytest

from coypu_design.quantities.engine import compute
from coypu_io_ifc.export import ExportOptions, export
from coypu_io_ifc.guid import global_id, global_id_for_path
from coypu_io_ifc.mapping import JUNCTION_RAIL_TYPES, USERDEFINED
from coypu_io_ifc.validate import validate
from coypu_server.ifc_view import snapshot_of
from fixtures.synthetic.junctions import CROSSING_HALF_LENGTH_M, heading_on, point_on
from quantity_support import build_kralupy

ifcopenshell = pytest.importorskip("ifcopenshell")

TIME = "2026-12-15T10:00:00"
TURNOUT = "heavy_rail_turnout_r500_1in12"
DIAMOND = "heavy_rail_diamond_1in9"
TURNOUT_STATION = 2000.0
DIAMOND_STATION = 5000.0
DIAMOND_ANGLE_DEG = math.degrees(math.atan(1.0 / 9.0))


def _crossing(model, station: float) -> str:
    e, n, h = point_on(model, model.design_id, station)
    heading = heading_on(model, model.design_id, station) + math.radians(DIAMOND_ANGLE_DEG)
    de = CROSSING_HALF_LENGTH_M * math.cos(heading)
    dn = CROSSING_HALF_LENGTH_M * math.sin(heading)
    created = model.call(
        "design.create",
        {
            "name": "Crossing",
            "mode": "heavy_rail",
            "pis": [{"e": e - de, "n": n - dn}, {"e": e + de, "n": n + dn}],
            "vpis": [
                {"station": 0.0, "height": h},
                {"station": 2.0 * CROSSING_HALF_LENGTH_M, "height": h},
            ],
        },
    )
    return created["design_id"]


@pytest.fixture(scope="module")
def junctions(tmp_path_factory):
    model = build_kralupy(tmp_path_factory.mktemp("elements_junction"), catenary=None)
    try:
        turnout = model.call(
            "junction.place",
            {
                "family": TURNOUT,
                "placement": {"main": model.design_id, "station": TURNOUT_STATION, "hand": "left"},
            },
        )
        crossing = _crossing(model, DIAMOND_STATION)
        diamond = model.call(
            "junction.place",
            {
                "family": DIAMOND,
                "placement": {"main": model.design_id, "station": DIAMOND_STATION, "second": crossing},
            },
        )
        view = snapshot_of(model.project, None)
        out: Path = tmp_path_factory.mktemp("export_junction") / "kralupy_junctions.ifc"
        export(view, out, ExportOptions(time=TIME, sleepers="instances", overwrite=True))
        file = ifcopenshell.open(str(out))
        yield (
            model,
            view,
            file,
            out,
            (str(uuid.UUID(turnout["junction_id"])), str(uuid.UUID(diamond["junction_id"]))),
        )
    finally:
        model.close()


def _children(relating) -> list:
    children = []
    for relation in relating.IsDecomposedBy or ():
        if relation.is_a("IfcRelAggregates"):
            children.extend(relation.RelatedObjects)
    return children


@pytest.mark.parametrize("which", [0, 1], ids=["turnout", "diamond"])
def test_each_junction_is_one_assembly_with_one_rail_element_per_rail_line(junctions, which):
    model, view, file, _out, ids = junctions
    junction_id = ids[which]
    entity = next(item for item in view.entities() if item.id == junction_id)
    assemblies = [
        item for item in file.by_type("IfcElementAssembly") if item.GlobalId == global_id(junction_id)
    ]
    assert len(assemblies) == 1
    assembly = assemblies[0]
    rails = [child for child in _children(assembly) if child.is_a("IfcRail")]
    expected = entity.junction_part().rails
    assert len(rails) == len(expected) > 0
    assert sorted(rail.Name for rail in rails) == sorted(f"Rail {part.role}" for part in expected)
    for rail in rails:
        role = rail.Name.removeprefix("Rail ")
        predefined, object_type = JUNCTION_RAIL_TYPES.get(role, (USERDEFINED, role))
        assert rail.PredefinedType == predefined
        if object_type is not None:
            assert rail.ObjectType == object_type
        assert len(rail.Representation.Representations[0].Items[0].CoordIndex) > 0


def _bearer_count_record(model, junction_id: str) -> float:
    result = compute(model.view(), model.project.active_variant_id(), measures=("junctions",))
    (record,) = [
        r for r in result.records if r.code == "junction.bearer.count" and r.entity_id == junction_id
    ]
    return record.value


@pytest.mark.parametrize("which", [0, 1], ids=["turnout", "diamond"])
def test_the_bearers_are_the_junction_bearer_count_record(junctions, which):
    model, view, file, _out, ids = junctions
    junction_id = ids[which]
    expected = _bearer_count_record(model, junction_id)
    assert expected > 0
    assembly = next(
        item for item in file.by_type("IfcElementAssembly") if item.GlobalId == global_id(junction_id)
    )
    bearers = [child for child in _children(assembly) if child.is_a("IfcTrackElement")]
    assert len(bearers) == 1
    items = bearers[0].Representation.Representations[0].Items
    assert len(items) == expected


def test_each_junction_is_a_turnout_track_part_of_the_railway(junctions):
    _model, view, file, _out, ids = junctions
    project_id = str(uuid.UUID(view.project().id))
    for junction_id in ids:
        part = file.by_guid(global_id_for_path(project_id, f"part/junction/{junction_id}"))
        assert part is not None
        assert part.is_a("IfcRailwayPart")
        assert part.PredefinedType == "TURNOUTTRACK"


def test_validation_finds_nothing_on_the_junction_export(junctions):
    _model, _view, file, out, _ids = junctions
    assert file.by_type("IfcEarthworksCut")
    report = validate(out)
    assert report.findings == (), [finding.key for finding in report.findings]

"""T-282 contract 7: the cables of an IFC export: a cable as an `IfcCableSegment`, a route's pipes and trough
as its carrier, the cabinet and the chamber as distribution elements, and their quantities on them."""

from __future__ import annotations

import pytest

from coypu_io_ifc.guid import global_id
from coypu_io_ifc.validate import SCHEMA_LAYER, STRUCTURAL_LAYER, validate
from coypu_server.inproc import InProcessSession

ifcopenshell = pytest.importorskip("ifcopenshell")
element_util = pytest.importorskip("ifcopenshell.util.element")

E0, N0 = -740000.0, -1040000.0
LENGTH = 400.0


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    session = InProcessSession()
    try:
        session.new_project(crs="EPSG:5514", base_point=(E0, N0, 200.0))
        points = {
            "pis": [{"e": E0, "n": N0, "radius": None}, {"e": E0 + LENGTH, "n": N0, "radius": None}],
            "vpis": [{"station": 0.0, "height": 200.0}, {"station": LENGTH, "height": 200.0}],
        }
        design = session.call("design.create", {"name": "Line", **points})["design_id"]

        def piece(name: str, s0: float, s1: float) -> dict:
            place = {"kind": "along", "alignment_id": design, "s_from": s0, "s_to": s1, "offset": 5.0}
            return {**place, "type": name}

        def put(ref: str, s: float) -> str:
            at = {"kind": "lrs", "alignment_id": design, "s": s, "y": 7.0}
            return session.call("object.place", {"ref": ref, "placement": at, "name": ref})["object_id"]

        ids = {}
        pieces = {
            "trough": [piece("trough_concrete", 50.0, 150.0)],
            "mixed": [piece("trough_concrete", 200.0, 250.0), piece("duct_three_pipes", 250.0, 300.0)],
            "open": [piece("trench_cable", 320.0, 380.0)],
        }
        for name, given in pieces.items():
            ids[name] = session.call("cable.add_route", {"name": name, "pieces": given})["id"]
        ids["cabinet"], ids["lamp"] = put("feeding_cabinet", 50.0), put("street_lamp", 150.0)
        ids["chamber"] = put("cable_chamber", 100.0)
        cable = {"name": "W1", "system": "lighting", "type": "4 x 10", "cores": 4, "route_id": ids["trough"]}
        cable |= {"from_id": ids["cabinet"], "to_id": ids["lamp"]}
        ids["cable"] = session.call("cable.add", {"cable": cable})["id"]
        session.settle()
        out = tmp_path_factory.mktemp("cables") / "cables.ifc"
        reply = session.call("ifc.export", {"path": str(out), "overwrite": True})
        yield ids, out, reply
    finally:
        session.close()


def test_the_cable_and_the_carriers_are_elements_of_the_site(exported):
    ids, out, reply = exported
    file = ifcopenshell.open(str(out))
    found = {}
    for name in ("cable", "trough", "mixed"):
        product = file.by_guid(global_id(ids[name]))
        assert element_util.get_container(product).is_a("IfcSite")
        assert product.Representation is not None
        found[name] = (product.is_a(), product.PredefinedType, product.ObjectType)
    assert found == {
        "cable": ("IfcCableSegment", "CABLESEGMENT", None),
        "trough": ("IfcCableCarrierSegment", "CABLETRUNKINGSEGMENT", None),
        "mixed": ("IfcCableCarrierSegment", "USERDEFINED", "CABLEROUTE"),
    }
    # an open trench has no carrier: counted, not written
    assert reply["deferred"] == [{"kind": "cable_route", "count": 1}] and reply["unmapped"] == []
    assert global_id(ids["open"]) not in {item.GlobalId for item in file.by_type("IfcRoot")}


def test_the_cabinet_and_the_chamber_are_distribution_elements(exported):
    ids, out, _reply = exported
    file = ifcopenshell.open(str(out))
    names = {item.Name: item.is_a() for item in file.by_type("IfcDistributionElement")}
    assert names["cable_chamber"] == "IfcDistributionChamberElement"
    assert names["feeding_cabinet"] == "IfcElectricDistributionBoard"


def test_a_cable_carries_its_length_and_the_file_has_no_finding(exported):
    ids, out, _reply = exported
    file = ifcopenshell.open(str(out))
    cable = file.by_guid(global_id(ids["cable"]))
    quantities = element_util.get_psets(cable, qtos_only=True)["COYPU_Quantities"]
    assert quantities["cable.laid.lighting.length"] > 100.0
    findings = validate(out)
    assert [f for f in findings.findings if f.layer in (SCHEMA_LAYER, STRUCTURAL_LAYER)] == []

"""The common property sets of the export (ADR 0024 §8, T-222 acceptance 5): every value of an object's sets
is written with its type and reads back, and each design status gives its `Status` value in the class's
common set.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from coypu_io_ifc import psets
from coypu_io_ifc.export import ExportOptions, export
from coypu_io_ifc.guid import global_id
from coypu_io_ifc.view import EntityInfo
from coypu_kernel.messages import MessageError
from test_ifc_export_job import PROJECT_ID, TIME, FixedView, _entities

ifcopenshell = pytest.importorskip("ifcopenshell")
element = pytest.importorskip("ifcopenshell.util.element")

LONG_NOTE = "n" * 300
PROPS = {
    "classification": {"code": "B2.1", "system": "Fixture classes"},
    "material": {"name": "Fixture steel"},
    "manufacturer": {"name": "Fixture maker"},
    "product_type": {"name": "Fixture type 7"},
    "user": {"comment": "checked", "count": 3.5, "flag": True},
    "track": {"gauge_mm": 1435.0, "single": False, "note": LONG_NOTE},
}


def _track(status: str, props: dict | None = None) -> EntityInfo:
    base = _entities()[0]
    return replace(
        base,
        id="0a1b2c3d-0000-4000-8000-0000000000b1",
        status=status,
        lineage="0a1b2c3d-0000-4000-8000-0000000000b1",
        props=PROPS if props is None else props,
    )


def _export_view(tmp_path, entities, name="psets.ifc"):
    target = tmp_path / name
    export(FixedView(entities=tuple(entities)), target, ExportOptions(time=TIME))
    return ifcopenshell.open(str(target))


def _part(file, name: str):
    return next(p for p in file.by_type("IfcRailwayPart") if p.Name == name)


def _pset_entity(product, name: str):
    for rel in product.IsDefinedBy or ():
        if rel.is_a("IfcRelDefinesByProperties") and rel.RelatingPropertyDefinition.Name == name:
            return rel.RelatingPropertyDefinition
    return None


def test_every_common_set_holds_its_values_with_their_types(tmp_path):
    file = _export_view(tmp_path, [_track("existing")])
    track = _part(file, "Main line")

    rels = [r for r in file.by_type("IfcRelAssociatesClassification")]
    assert rels and rels[0].RelatingClassification.Identification == "B2.1"
    assert rels[0].RelatingClassification.ReferencedSource.Name == "Fixture classes"
    assert [m.Name for m in file.by_type("IfcMaterial")] == ["Fixture steel"]

    manufacturer = _pset_entity(track, psets.MANUFACTURER_SET)
    assert manufacturer is not None
    values = {p.Name: p.NominalValue for p in manufacturer.HasProperties}
    assert values["Manufacturer"].wrappedValue == "Fixture maker"
    assert values["ModelLabel"].wrappedValue == "Fixture type 7"

    user = _pset_entity(track, psets.COYPU_USER)
    types = {p.Name: (p.NominalValue.is_a(), p.NominalValue.wrappedValue) for p in user.HasProperties}
    assert types["comment"] == ("IfcLabel", "checked")
    assert types["count"] == ("IfcReal", 3.5)
    assert types["flag"] == ("IfcBoolean", True)

    kind = _pset_entity(track, psets.COYPU_PREFIX + "track")
    assert kind is not None
    kinds = {p.Name: p.NominalValue.is_a() for p in kind.HasProperties}
    assert kinds == {"gauge_mm": "IfcReal", "single": "IfcBoolean", "note": "IfcText"}

    design = _pset_entity(track, psets.COYPU_DESIGN)
    design_values = {p.Name: p.NominalValue.wrappedValue for p in design.HasProperties}
    assert design_values["Status"] == "existing"
    assert design_values["Variant"] == "Base"
    assert design_values["Revision"] == 7
    identity = _pset_entity(track, psets.COYPU_IDENTITY)
    identity_values = {p.Name: p.NominalValue.wrappedValue for p in identity.HasProperties}
    assert identity_values["EntityId"] == "0a1b2c3d-0000-4000-8000-0000000000b1"


def _wall_with_status(status: str):
    file = ifcopenshell.file(schema="IFC4X3_ADD2")
    wall = file.create_entity(
        "IfcWall",
        GlobalId=global_id("0a1b2c3d-0000-4000-8000-0000000000c1"),
        Name="Retaining wall",
        PredefinedType="RETAININGWALL",
    )
    entity = replace(_track(status, props={}), kind="structure", role="wall")
    psets.PropertyWriter(file, PROJECT_ID).attach(wall, entity, "IfcWall", "RETAININGWALL", "Base", 7)
    return wall


def _common_sets(product) -> list:
    return [
        pset
        for rel in product.IsDefinedBy or ()
        if rel.is_a("IfcRelDefinesByProperties")
        for pset in [rel.RelatingPropertyDefinition]
        if pset.Name.startswith("Pset_") and pset.Name.endswith("Common")
    ]


@pytest.mark.parametrize(
    ("status", "ifc_value"),
    [("existing", "EXISTING"), ("new", "NEW"), ("to_be_removed", "DEMOLISH"), ("modified", "OTHER")],
)
def test_each_status_gives_its_ifc_value_in_the_common_set(status, ifc_value):
    common = _common_sets(_wall_with_status(status))
    assert [pset.Name for pset in common] == ["Pset_WallCommon"]
    values = {p.Name: p.NominalValue.wrappedValue for p in common[0].HasProperties}
    assert values["Status"] == ifc_value


def test_a_railway_part_has_no_common_status_set_and_keeps_its_status_in_coypu_design(tmp_path):
    target = tmp_path / "track.ifc"
    export(FixedView(entities=(_track("modified", props={}),)), target, ExportOptions(time=TIME))
    track = _part(ifcopenshell.open(str(target)), "Main line")
    assert _common_sets(track) == []
    assert _pset_entity(track, psets.COYPU_DESIGN) is not None


def test_a_value_of_an_unsupported_type_is_refused():
    with pytest.raises(MessageError) as refused:
        psets.kind_of_value(["a", "list"])
    assert refused.value.key == "ifc.value_type"


def test_a_label_takes_a_text_only_past_the_label_limit():
    file = ifcopenshell.file(schema="IFC4X3_ADD2")
    assert psets.value_entity(file, "x" * psets.LABEL_LIMIT).is_a() == "IfcLabel"
    assert psets.value_entity(file, "x" * (psets.LABEL_LIMIT + 1)).is_a() == "IfcText"


def test_a_non_finite_number_is_refused():
    file = ifcopenshell.file(schema="IFC4X3_ADD2")
    with pytest.raises(MessageError) as refused:
        psets.value_entity(file, float("nan"))
    assert refused.value.key == "ifc.value_not_finite"

"""Offline validation of an IFC file (ADR 0024 §10, T-222 acceptance 7): a clean export has no finding in
layers 1 and 2, and each of five hand-made defective files gives exactly its own finding.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from coypu_io_ifc.export import ExportOptions, export
from coypu_io_ifc.guid import global_id
from coypu_io_ifc.validate import validate
from coypu_kernel.messages import MessageError
from test_ifc_export_job import TIME, FixedView

ifcopenshell = pytest.importorskip("ifcopenshell")

TRACK_NAME = "Main line"
ROAD_NAME = "Access road"


@pytest.fixture
def clean(tmp_path: Path) -> Path:
    target = tmp_path / "clean" / "clean.ifc"
    target.parent.mkdir()
    export(FixedView(), target, ExportOptions(time=TIME))
    return target


def _rewritten(clean: Path, tmp_path: Path, name: str, change) -> Path:
    file = ifcopenshell.open(str(clean))
    change(file)
    target = tmp_path / name / f"{name}.ifc"
    target.parent.mkdir()
    file.write(str(target))
    return target


def _part(file, name: str):
    return next(p for p in file.by_type("IfcRailwayPart") + file.by_type("IfcRoadPart") if p.Name == name)


def _keys(report) -> list[str]:
    return sorted(finding.key for finding in report.findings)


def test_a_clean_export_has_no_finding_in_layers_one_and_two(clean):
    report = validate(clean)
    assert report.findings == ()
    assert dict(report.counts) == {}


def test_a_duplicate_global_id_is_one_finding(clean, tmp_path):
    def duplicate(file):
        _part(file, ROAD_NAME).GlobalId = _part(file, TRACK_NAME).GlobalId

    report = validate(_rewritten(clean, tmp_path, "duplicate", duplicate))
    assert _keys(report) == ["ifc.duplicate_global_id"]
    assert report.findings[0].global_id == _part(ifcopenshell.open(str(clean)), TRACK_NAME).GlobalId


def test_an_uncontained_product_is_one_finding(clean, tmp_path):
    def uncontained(file):
        part = _part(file, TRACK_NAME)
        for rel in file.by_type("IfcRelAggregates"):
            if part in (rel.RelatedObjects or ()):
                file.remove(rel)

    report = validate(_rewritten(clean, tmp_path, "uncontained", uncontained))
    assert _keys(report) == ["ifc.not_contained"]


def test_a_wrong_value_type_is_one_finding(clean, tmp_path):
    def wrong_type(file):
        pset = next(p for p in file.by_type("IfcPropertySet") if p.Name == "COYPU_Design")
        revision = next(single for single in pset.HasProperties if single.Name == "Revision")
        revision.NominalValue = file.create_entity("IfcLabel", "seven")

    report = validate(_rewritten(clean, tmp_path, "wrongtype", wrong_type))
    assert _keys(report) == ["ifc.property_type"]


def test_a_reserved_prefix_is_one_finding(clean, tmp_path):
    def reserved(file):
        site = file.by_type("IfcSite")[0]
        value = file.create_entity(
            "IfcPropertySingleValue", Name="Note", NominalValue=file.create_entity("IfcLabel", "x")
        )
        pset = file.create_entity(
            "IfcPropertySet",
            GlobalId=global_id("0a1b2c3d-0000-4000-8000-0000000000d1"),
            Name="Pset_Custom",
            HasProperties=[value],
        )
        file.create_entity(
            "IfcRelDefinesByProperties",
            GlobalId=global_id("0a1b2c3d-0000-4000-8000-0000000000d2"),
            RelatedObjects=[site],
            RelatingPropertyDefinition=pset,
        )

    report = validate(_rewritten(clean, tmp_path, "reserved", reserved))
    assert _keys(report) == ["ifc.reserved_prefix"]


def test_a_schema_violation_is_one_finding(clean, tmp_path):
    # ifcopenshell refuses to clear a mandatory attribute, so the file's text is edited: the track's UsageType
    # (`.LONGITUDINAL.`) is left out.
    text = clean.read_text(encoding="utf-8")
    line = next(ln for ln in text.splitlines() if "IFCRAILWAYPART(" in ln and "'Main line'" in ln)
    target = tmp_path / "schema" / "schema.ifc"
    target.parent.mkdir()
    target.write_text(
        text.replace(line, line.replace(".LONGITUDINAL.,", "$,"), 1), encoding="utf-8", newline="\n"
    )
    report = validate(target)
    assert _keys(report) == ["ifc.schema"]


def test_a_product_contained_twice_is_one_finding(clean, tmp_path):
    def twice(file):
        road = _part(file, ROAD_NAME)
        site = file.by_type("IfcSite")[0]
        file.create_entity(
            "IfcRelContainedInSpatialStructure",
            GlobalId=global_id("0a1b2c3d-0000-4000-8000-0000000000e1"),
            RelatedElements=[road],
            RelatingStructure=site,
        )

    report = validate(_rewritten(clean, tmp_path, "twice", twice))
    assert _keys(report) == ["ifc.contained_twice"]


def test_a_relative_path_is_refused():
    with pytest.raises(MessageError) as refused:
        validate(Path("relative.ifc"))
    assert refused.value.key == "ifc.path_not_absolute"


def test_a_missing_file_is_refused_as_unreadable(tmp_path):
    with pytest.raises(MessageError) as refused:
        validate(tmp_path / "missing.ifc")
    assert refused.value.key == "ifc.cannot_read"

"""T-227 contract 2 and acceptance 4: `coypu-builder-backend ifc validate <file> [--json]`.

The exit code is 0 for a valid file, 3 for a file with findings and 2 for a usage or file error (ADR 0028 §2).
The acceptance fixture's export is valid; each of T-222's five defective files (`test_ifc_validate`) gives 3
with its own key in the JSON; a missing file gives 2. Every subprocess has a deadline.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

import ifc_fixture
from coypu_io_ifc.export import ExportOptions, export
from coypu_io_ifc.guid import global_id
from test_ifc_export_job import TIME, FixedView
from test_ifc_validate import ROAD_NAME, TRACK_NAME, _part, _rewritten

ifcopenshell = pytest.importorskip("ifcopenshell")

BACKEND = Path(__file__).resolve().parents[1]
DEADLINE_S = 600


def _cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "coypu_cli", "ifc", "validate", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=DEADLINE_S,
        check=False,
        cwd=BACKEND,
    )


def _duplicate(file):
    _part(file, ROAD_NAME).GlobalId = _part(file, TRACK_NAME).GlobalId


def _uncontained(file):
    part = _part(file, TRACK_NAME)
    for rel in file.by_type("IfcRelAggregates"):
        if part in (rel.RelatedObjects or ()):
            file.remove(rel)


def _wrong_type(file):
    pset = next(p for p in file.by_type("IfcPropertySet") if p.Name == "COYPU_Design")
    revision = next(single for single in pset.HasProperties if single.Name == "Revision")
    revision.NominalValue = file.create_entity("IfcLabel", "seven")


def _reserved(file):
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


DEFECTS = {
    "duplicate": (_duplicate, "ifc.duplicate_global_id"),
    "uncontained": (_uncontained, "ifc.not_contained"),
    "wrongtype": (_wrong_type, "ifc.property_type"),
    "reserved": (_reserved, "ifc.reserved_prefix"),
}
"""T-222's defective files made by editing a clean file, with the key each gives; the fifth, the schema
violation, is an edit of the file's text (`_schema_violation`)."""


@pytest.fixture(scope="module")
def clean(tmp_path_factory) -> Path:
    target = tmp_path_factory.mktemp("cli_clean") / "clean.ifc"
    export(FixedView(), target, ExportOptions(time=TIME))
    return target


def _schema_violation(clean: Path, tmp_path: Path) -> Path:
    data = clean.read_bytes().decode("utf-8")
    line = next(ln for ln in data.splitlines() if "IFCRAILWAYPART(" in ln and f"'{TRACK_NAME}'" in ln)
    target = tmp_path / "schema" / "schema.ifc"
    target.parent.mkdir()
    target.write_bytes(data.replace(line, line.replace(".LONGITUDINAL.,", "$,"), 1).encode("utf-8"))
    return target


def test_the_acceptance_fixtures_export_is_valid(tmp_path_factory):
    exported = ifc_fixture.cached_export(tmp_path_factory)
    run = _cli(str(exported.path), "--json")
    assert run.returncode == 0, run.stdout[-2000:] + run.stderr[-2000:]
    reply = json.loads(run.stdout)
    assert reply["ok"] is True and reply["exit"] == 0
    assert reply["findings"] == [] and reply["counts"] == {}


@pytest.mark.parametrize("name", sorted(DEFECTS))
def test_each_defective_file_exits_3_with_its_key(clean, tmp_path, name):
    change, key = DEFECTS[name]
    run = _cli(str(_rewritten(clean, tmp_path, name, change)), "--json")
    assert run.returncode == 3, run.stdout[-2000:] + run.stderr[-2000:]
    reply = json.loads(run.stdout)
    assert reply["ok"] is False and reply["exit"] == 3
    assert [finding["key"] for finding in reply["findings"]] == [key]
    assert reply["counts"] == {key: 1}


def test_a_schema_violation_exits_3_with_its_key(clean, tmp_path):
    run = _cli(str(_schema_violation(clean, tmp_path)), "--json")
    assert run.returncode == 3, run.stdout[-2000:] + run.stderr[-2000:]
    reply = json.loads(run.stdout)
    assert {finding["key"] for finding in reply["findings"]} == {"ifc.schema"}
    assert all(finding["layer"] == 1 for finding in reply["findings"])


def test_findings_exit_3_in_the_text_report_too(clean, tmp_path):
    run = _cli(str(_rewritten(clean, tmp_path, "duplicate", _duplicate)))
    assert run.returncode == 3
    assert "ifc.duplicate_global_id" in run.stdout
    assert run.stdout.splitlines()[-1] == "ifc.duplicate_global_id: 1"


def test_a_clean_file_exits_0_in_the_text_report(clean):
    run = _cli(str(clean))
    assert run.returncode == 0, run.stdout + run.stderr
    assert run.stdout.splitlines()[0].endswith(": 0 finding(s)")


def test_a_missing_file_exits_2(tmp_path):
    run = _cli(str(tmp_path / "missing.ifc"), "--json")
    assert run.returncode == 2
    reply = json.loads(run.stdout)
    assert reply == {"ok": False, "exit": 2, "key": "ifc.cannot_read", "message": reply["message"]}
    assert "ifc validate failed" in run.stderr


def test_a_file_ifcopenshell_cannot_read_exits_2(tmp_path):
    broken = tmp_path / "broken.ifc"
    broken.write_bytes(b"this is not a STEP file\n")
    run = _cli(str(broken), "--json")
    assert run.returncode == 2, run.stdout + run.stderr
    assert json.loads(run.stdout)["key"] == "ifc.cannot_read"


def test_validate_refuses_a_file_ifcopenshell_cannot_parse_by_its_key(tmp_path):
    """`validate` turns ifcopenshell's own parse error into the keyed refusal, so `ifc.validate` refuses it
    too instead of failing as an internal error."""
    from coypu_io_ifc.validate import validate
    from coypu_kernel.messages import MessageError

    broken = tmp_path / "broken.ifc"
    broken.write_bytes(b"this is not a STEP file\n")
    with pytest.raises(MessageError) as refused:
        validate(broken)
    assert refused.value.key == "ifc.cannot_read"


def test_a_usage_error_exits_2():
    run = subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "coypu_cli", "ifc", "validate"],
        capture_output=True,
        text=True,
        timeout=DEADLINE_S,
        check=False,
        cwd=BACKEND,
    )
    assert run.returncode == 2

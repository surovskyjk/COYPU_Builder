"""T-256 over the wire: the import's keyed kink warning (LandXML and COYPU), the checks report's kinks, the
refusal `design.derive_kinks`, the tolerances `design.derive` passes through and their limits, and the
tolerance a derived design records (contracts 1 and 2). Synthetic alignments only, written to LandXML at
test time (`fixtures.synthetic.kinks`); the COYPU archive is the repository's fixture with its LandXML
replaced by a synthetic one.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Any

import pytest

from coypu_design.alignment.derive import heading_kinks
from coypu_io_landxml import write_landxml
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.geometry.alignment import Alignment
from fixtures.synthetic import kinks as synthetic
from fixtures.synthetic.project_wire import KRALUPY_COYPU
from test_document_edits import Wire

KROVAK = ProjectCRS("EPSG:5514")
KINK_KEY = "alignment.heading_kink"


def _write(tmp_path: Path, alignment: Alignment, name: str) -> Path:
    path = tmp_path / f"{name}.xml"
    path.write_bytes(write_landxml([alignment], KROVAK))
    return path


async def _imported(wire: Wire, path: Path) -> dict[str, Any]:
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    (summary,) = (await wire.ok("import.landxml", {"path": str(path)}))["alignments"]
    return summary


def _tolerances(tol_m: float) -> dict[str, float]:
    factor = tol_m / 1e-3
    return {
        "pos_tol_m": tol_m,
        "sta_tol_m": tol_m,
        "sta_rel": min(1e-7 * factor, 0.01),
        "h_tol_m": min(1e-4 * factor, 0.05),
    }


async def _refusal(wire: Wire, method: str, params: dict[str, Any]):
    reply, _blobs, _events = await wire.call(method, params)
    assert reply.type == "err", reply.result
    assert reply.error.code == "E_BAD_PARAMS"
    return reply.error


# --- contract 1 ---------------------------------------------------------------------------------------------


async def test_a_kinked_import_warns_once_the_check_lists_both_and_derive_names_the_first(tmp_path):
    aln = synthetic.two_kinks()
    kinks = heading_kinks(aln.horizontal)
    wire = Wire()
    summary = await _imported(wire, _write(tmp_path, aln, "kinks"))
    (warning,) = [text for text in summary["warnings"] if "kink" in text]
    refs = summary["warning_refs"]
    assert len(refs) == len(summary["warnings"])
    (ref,) = [ref for ref in refs if ref["key"] == KINK_KEY]
    assert ref["message"] == warning and ref["args"]["count"] == 2
    for kink in kinks:
        assert f"{kink.station_m:.3f} m" in warning

    await wire.ok("checks.run")
    issues = (await wire.ok("checks.issues", {"object": summary["alignment_id"]}))["issues"]
    found = [issue for issue in issues if issue["check"] == KINK_KEY]
    assert [issue["s_from"] for issue in found] == pytest.approx([k.station_m for k in kinks], abs=1e-6)
    assert [issue["value"] for issue in found] == pytest.approx([0.5, 0.02], abs=1e-9)
    assert all(issue["severity"] == "warning" for issue in found)
    assert "0.500° at " in found[0]["message"]
    by_mode = (await wire.ok("checks.issues", {"mode": "heavy_rail"}))["issues"]
    assert len([issue for issue in by_mode if issue["check"] == KINK_KEY]) == 2

    error = await _refusal(wire, "design.derive", {"alignment_id": summary["alignment_id"]})
    assert error.key == "design.derive_kinks"
    assert error.args["count"] == 2
    assert error.args["station"] == pytest.approx(kinks[0].station_m, abs=1e-6)
    assert error.args["angle_deg"] == pytest.approx(0.5, abs=1e-9)
    assert not any(item["design"] for item in (await wire.ok("project.get"))["alignments"])


async def test_the_project_setting_moves_the_kink_threshold_of_the_import_the_check_and_derive(tmp_path):
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    await wire.ok("project.set_setting", {"key": "import.kink_deg", "value": 1.0})
    (summary,) = (
        await wire.ok("import.landxml", {"path": str(_write(tmp_path, synthetic.two_kinks(), "k"))})
    )["alignments"]
    assert not any("kink" in text for text in summary["warnings"])
    assert summary["warning_refs"] == []
    await wire.ok("checks.run")
    issues = (await wire.ok("checks.issues"))["issues"]
    assert [issue for issue in issues if issue["check"] == KINK_KEY] == []
    derived = await wire.ok("design.derive", {"alignment_id": summary["alignment_id"]})
    assert derived["stored"] is False  # no kink at 1°, so the kink's deviation refuses it, as before T-256
    assert derived["report"]["max_position_m"] > 0.1


async def test_a_coypu_archive_with_a_kinked_alignment_keys_its_warning(tmp_path):
    archive = tmp_path / "kinked.coypu"
    with zipfile.ZipFile(KRALUPY_COYPU) as source, zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as out:
        for name in source.namelist():
            data = source.read(name)
            if name.endswith(".xml"):
                data = write_landxml([synthetic.two_kinks()], KROVAK)
            out.writestr(name, data)
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    result = await wire.ok("import.coypu", {"path": str(archive)})
    assert len(result["warning_refs"]) == len(result["warnings"])
    (ref,) = [ref for ref in result["warning_refs"] if ref["key"] == KINK_KEY]
    assert ref["args"]["count"] == 2
    assert ref["message"] in result["warnings"]
    (summary,) = result["alignments"]
    assert [item["key"] for item in summary["warning_refs"]].count(KINK_KEY) == 1


# --- contract 2 ---------------------------------------------------------------------------------------------


async def test_lengths_off_are_refused_at_1_mm_and_derive_at_5_mm_with_the_tolerance_recorded(tmp_path):
    wire = Wire()
    summary = await _imported(wire, _write(tmp_path, synthetic.lengths_off(), "off"))
    alignment_id = summary["alignment_id"]
    strict = await wire.ok("design.derive", {"alignment_id": alignment_id, **_tolerances(1e-3)})
    assert strict["stored"] is False and strict["report"]["element_report"]
    loose = await wire.ok("design.derive", {"alignment_id": alignment_id, **_tolerances(5e-3)})
    assert loose["stored"] is True, loose["report"]
    assert loose["report"]["tolerance_m"] == pytest.approx(5e-3, abs=1e-15)
    assert loose["report"]["notes"] == [
        "derived within a position tolerance of 5 mm, above the default of 1 mm"
    ]
    designs = [item for item in (await wire.ok("project.get"))["alignments"] if item["design"]]
    (design,) = designs
    assert design["derived_tolerance_m"] == pytest.approx(5e-3, abs=1e-15)
    assert design["source_alignment_id"] == alignment_id


async def test_a_derivation_at_the_default_records_1_mm_and_adds_no_note(tmp_path):
    wire = Wire()
    summary = await _imported(wire, _write(tmp_path, synthetic.clean(), "clean"))
    derived = await wire.ok("design.derive", {"alignment_id": summary["alignment_id"]})
    assert derived["stored"] is True
    assert derived["report"]["tolerance_m"] == pytest.approx(1e-3, abs=1e-15)
    assert derived["report"]["notes"] == []
    assert derived["report"]["max_position_m"] <= 1e-6
    (design,) = [item for item in (await wire.ok("project.get"))["alignments"] if item["design"]]
    assert design["derived_tolerance_m"] == pytest.approx(1e-3, abs=1e-15)


@pytest.mark.parametrize(
    "name, value",
    [
        ("pos_tol_m", 0.1001),
        ("pos_tol_m", 0.0),
        ("pos_tol_m", -0.001),
        ("sta_tol_m", 0.2),
        ("sta_rel", 0.02),
        ("h_tol_m", 0.06),
    ],
)
async def test_a_tolerance_out_of_its_range_is_refused_before_anything_is_derived(tmp_path, name, value):
    wire = Wire()
    summary = await _imported(wire, _write(tmp_path, synthetic.clean(), "clean"))
    revision = (await wire.ok("project.get"))["revision"]
    error = await _refusal(wire, "design.derive", {"alignment_id": summary["alignment_id"], name: value})
    assert error.key == "design.derive_tolerance"
    assert error.args["name"] == name
    assert error.args["value"] == value
    assert (await wire.ok("project.get"))["revision"] == revision


async def test_the_largest_tolerance_the_dialog_offers_is_taken(tmp_path):
    wire = Wire()
    summary = await _imported(wire, _write(tmp_path, synthetic.clean(), "clean"))
    derived = await wire.ok("design.derive", {"alignment_id": summary["alignment_id"], **_tolerances(0.1)})
    assert derived["stored"] is True
    assert derived["report"]["tolerance_m"] == pytest.approx(0.1, abs=1e-15)


async def test_a_reopened_project_keeps_the_derived_tolerance(tmp_path):
    wire = Wire()
    summary = await _imported(wire, _write(tmp_path, synthetic.lengths_off(), "off"))
    await wire.ok("design.derive", {"alignment_id": summary["alignment_id"], **_tolerances(5e-3)})
    path = tmp_path / "kept.coypub"
    await wire.ok("project.save", {"path": str(path)})
    reopened = Wire()
    await reopened.ok("project.open", {"path": str(path)})
    (design,) = [item for item in (await reopened.ok("project.get"))["alignments"] if item["design"]]
    assert design["derived_tolerance_m"] == pytest.approx(5e-3, abs=1e-15)

"""T-231 B (F181): the `ifc`, `gltf` and `bcf` rows of the export table. A recipe names them under `exports`,
the CLI's `export` takes them as `--ifc`, `--gltf` and `--bcf` (each flag is a row's key, so the quantity
report is `--report`), and an IFC file is validated after it is written: a validation with findings fails the
export with exit code 3. No method that writes a file may be a step: each is excluded with its reason."""

from __future__ import annotations

from pathlib import Path

import pytest

from coypu_cli.__main__ import build_parser, main
from coypu_io_ifc.validate import Finding, ValidationReport
from coypu_protocol.messages import METHODS
from coypu_server import ifc_views
from coypu_server.recipes.exports import EXPORTS, ExportValidationError, ifc_verdict
from coypu_server.recipes.runner import ExportError, run_recipe
from coypu_server.recipes.schema import RECIPE_EXCLUDED, RecipeError, parse_recipe

HEADER = "schema: coypu/build/1\nproject:\n  name: exports\n  crs: EPSG:5514\n  base_point: auto\nsteps:\n"
DESIGN_STEP = (
    "  - design.create:\n      name: a\n"
    "      pis:\n        - {e: -1000, n: -1000}\n        - {e: -1500, n: -1000, radius: 300}\n"
    "        - {e: -1900, n: -1300}\n"
    "      vpis:\n        - {station: 0, height: 200}\n        - {station: 400, height: 210, radius: 3000}\n"
    "        - {station: 700, height: 205}\n"
)
FAULT = Finding(
    layer=2, key="ifc.duplicate_global_id", args={"global_id": "x"}, message="a GlobalId is used twice"
)


def _recipe(folder: Path, exports: str = "") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "recipe.yaml"
    path.write_bytes((HEADER + DESIGN_STEP + exports).encode("utf-8"))
    return path


@pytest.fixture
def faulty_validation(monkeypatch):
    """`ifc.validate` finds one fault in any file."""
    monkeypatch.setattr(
        ifc_views, "validate", lambda path, token, expected=None: ValidationReport(findings=(FAULT,))
    )


def test_every_method_that_writes_a_file_is_excluded_from_the_steps():
    writes = {spec.name for spec in METHODS if "file_write" in spec.effects}
    assert writes <= set(RECIPE_EXCLUDED), sorted(writes - set(RECIPE_EXCLUDED))
    for name in ("ifc.export", "gltf.export", "review.export_bcf", "history.export_recipe"):
        assert RECIPE_EXCLUDED[name].startswith("a file write")


def test_the_export_table_has_the_ifc_gltf_and_bcf_rows_and_the_cli_a_flag_for_each_row():
    assert {"landxml", "report", "ifc", "gltf", "bcf"} <= set(EXPORTS)
    parsed = build_parser().parse_args(
        ["export", "p.coypub", "--ifc", "m.ifc", "--gltf", "s.glb", "--bcf", "r.bcf", "--report", "q.csv"]
    )
    assert (parsed.ifc, parsed.gltf, parsed.bcf, parsed.report) == ("m.ifc", "s.glb", "r.bcf", "q.csv")


def test_an_unknown_option_of_a_new_row_is_refused_with_its_line(tmp_path):
    text = HEADER + DESIGN_STEP + "exports:\n  - gltf:\n      path: s.glb\n      colour: red\n"
    with pytest.raises(RecipeError) as refused:
        parse_recipe(text, source="r.yaml", folder=tmp_path)
    assert (
        refused.value.key == "recipe.export_options" and refused.value.line == 18
    )  # the options' first line


def test_the_ifc_verdict_is_the_count_of_the_findings_and_the_first_sentence():
    assert ifc_verdict({"findings": []}) == (0, "")
    reply = {"findings": [{"key": "a.b", "message": "first"}, {"key": "c.d", "message": "second"}]}
    assert ifc_verdict(reply) == (2, "first")


def test_a_recipe_writes_its_ifc_gltf_and_bcf_exports_and_the_ifc_is_validated(tmp_path):
    pytest.importorskip("ifcopenshell")
    exports = (
        "exports:\n  - ifc:\n      path: model.ifc\n  - gltf:\n      path: scene.glb\n"
        "  - bcf:\n      path: review.bcf\n"
    )
    recipe = _recipe(tmp_path / "r", exports)
    report = run_recipe(recipe, tmp_path / "r" / "built.coypub")
    assert [item.kind for item in report.exports] == ["ifc", "gltf", "bcf"]
    for name in ("model.ifc", "scene.glb", "review.bcf"):
        assert (tmp_path / "r" / name).stat().st_size > 0
    assert report.exports[0].reply["products"] > 0
    assert report.exports[2].reply["topics"] == 0


def test_an_ifc_whose_validation_finds_a_fault_fails_the_build_with_exit_three(tmp_path, faulty_validation):
    pytest.importorskip("ifcopenshell")
    recipe = _recipe(tmp_path / "r", "exports:\n  - ifc:\n      path: model.ifc\n")
    out = tmp_path / "r" / "built.coypub"
    with pytest.raises(ExportError) as failed:
        run_recipe(recipe, out)
    assert failed.value.kind == "ifc" and "1 finding(s)" in failed.value.message
    assert FAULT.message in failed.value.message
    assert not out.exists()
    assert main(["build", str(recipe), "-o", str(out)]) == 3
    assert not out.exists()


def test_the_cli_export_of_an_ifc_with_a_fault_exits_three_and_without_validation_zero(tmp_path, monkeypatch):
    pytest.importorskip("ifcopenshell")
    project = tmp_path / "built.coypub"
    run_recipe(_recipe(tmp_path / "r"), project)
    assert main(["export", str(project), "--ifc", str(tmp_path / "ok.ifc")]) == 0
    monkeypatch.setattr(
        ifc_views, "validate", lambda path, token, expected=None: ValidationReport(findings=(FAULT,))
    )
    assert main(["export", str(project), "--ifc", str(tmp_path / "bad.ifc")]) == 3
    with pytest.raises(ExportValidationError):
        EXPORTS["ifc"].run(_Calls(), EXPORTS["ifc"].options(path=str(tmp_path / "x.ifc")))


class _Calls:
    """A session that answers the two IFC calls: the export, and a validation with one finding."""

    def call(self, method: str, params: dict) -> dict:
        if method == "ifc.validate":
            return {"findings": [{"key": FAULT.key, "message": FAULT.message}]}
        return {"path": params["path"], "products": 1}

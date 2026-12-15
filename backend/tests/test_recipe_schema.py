"""T-231 A, contract 2 and criterion 2: the build recipe `coypu/build/1` refuses each rule it breaks with
its key and
its line, and accepts the smoke recipe. The refusals are checked statically; nothing here runs a command."""

from __future__ import annotations

from pathlib import Path

import pytest

from coypu_params import DefinitionError
from coypu_protocol.messages import METHODS
from coypu_server.recipes.schema import (
    DATA_VARIABLE,
    RECIPE_EXCLUDED,
    InvalidRecipe,
    RecipeError,
    parse_recipe,
)

SMOKE = Path(__file__).resolve().parent / "fixtures" / "recipes" / "kralupy_smoke"
HEADER = "schema: coypu/build/1\nproject:\n  name: t\n  crs: EPSG:5514\n  base_point: auto\nsteps:\n"


def _parse(steps: str, folder: Path, environ: dict[str, str] | None = None):
    return parse_recipe(HEADER + steps, source="r.yaml", folder=folder, environ=environ or {})


def _refused(steps: str, folder: Path, environ: dict[str, str] | None = None) -> RecipeError:
    with pytest.raises(RecipeError) as caught:
        _parse(steps, folder, environ)
    return caught.value


def test_the_smoke_recipes_alignment_is_a_byte_copy_of_the_kralupy_fixture():
    """A recipe reads only files in its folder, so the smoke recipe keeps its own copy; it must not drift."""
    original = SMOKE.parents[1] / "kralupy" / "kralupy_neratovice_092.xml"
    assert (SMOKE / "kralupy_neratovice_092.xml").read_bytes() == original.read_bytes()


def test_the_smoke_recipe_is_valid_and_names_nine_steps():
    recipe = parse_recipe(
        (SMOKE / "recipe.yaml").read_text(encoding="utf-8"), source="recipe.yaml", folder=SMOKE, environ={}
    )
    assert recipe.project.crs == "EPSG:5514"
    assert recipe.project.base_point is None  # auto
    assert [step.method for step in recipe.steps][:2] == ["import.landxml", "design.derive"]
    assert [step.symbol for step in recipe.steps][:2] == ["track", "main"]
    assert recipe.steps[0].line == 7  # the line of `- import.landxml:` in the smoke recipe
    assert len(recipe.steps) == 9


def test_an_unknown_method_is_refused_with_its_key_and_line(tmp_path):
    error = _refused("  - no.such_method: {}\n", tmp_path)
    assert error.key == "recipe.unknown_method"
    assert error.message_args == {"method": "no.such_method"}
    assert error.line == HEADER.count("\n") + 1


def test_an_excluded_method_is_refused_with_its_reason(tmp_path):
    error = _refused("  - project.save:\n      path: x.coypub\n", tmp_path)
    assert error.key == "recipe.method_excluded"
    assert error.message_args["method"] == "project.save"
    assert error.message_args["reason"] == RECIPE_EXCLUDED["project.save"]
    assert error.line == HEADER.count("\n") + 1


def test_each_excluded_method_is_a_real_method():
    names = {spec.name for spec in METHODS}
    assert set(RECIPE_EXCLUDED) <= names
    assert all(reason for reason in RECIPE_EXCLUDED.values())


def test_a_mutating_command_and_a_read_are_allowed_by_name(tmp_path):
    recipe = _parse("  - design.create:\n      name: a\n      pis: []\n  - project.get: {}\n", tmp_path)
    assert [step.method for step in recipe.steps] == ["design.create", "project.get"]


def test_a_symbol_used_before_a_step_names_it_is_refused(tmp_path):
    error = _refused(
        "  - design.derive:\n      alignment_id: $later\n  - import.landxml:\n      path: x\n    as: later\n",
        tmp_path,
    )
    assert error.key == "recipe.symbol_undefined"
    assert error.message_args == {"symbol": "later"}
    assert error.line == HEADER.count("\n") + 2


def test_a_symbol_is_usable_after_its_step_with_a_field(tmp_path):
    recipe = _parse(
        "  - design.derive:\n      alignment_id: a\n    as: main\n"
        "  - section.assign:\n      design_id: $main.design_id\n      regions: []\n",
        tmp_path,
    )
    assert recipe.steps[1].params["design_id"] == "$main.design_id"


def test_a_symbol_named_twice_is_refused(tmp_path):
    error = _refused(
        "  - import.landxml:\n      path: x.xml\n    as: track\n"
        "  - import.landxml:\n      path: y.xml\n    as: track\n",
        tmp_path,
    )
    assert error.key == "recipe.symbol_duplicate"
    assert error.message_args == {"symbol": "track"}
    assert error.line == HEADER.count("\n") + 6  # the second step's `as`


def test_a_file_that_leaves_the_recipe_folder_is_refused(tmp_path):
    folder = tmp_path / "recipe"
    folder.mkdir()
    error = _refused("  - import.landxml:\n      path:\n        file: ../outside.xml\n", folder)
    assert error.key == "recipe.path_outside"
    assert error.message_args == {"path": "../outside.xml"}


def test_a_missing_file_beside_the_recipe_is_refused(tmp_path):
    error = _refused("  - import.landxml:\n      path:\n        file: nope.xml\n", tmp_path)
    assert error.key == "recipe.file_missing"


def test_a_data_path_with_the_variable_unset_names_the_variable(tmp_path):
    steps = "  - import.landxml:\n      path: ${COYPU_DATA}/Envelopes/a.xml\n"
    error = _refused(steps, tmp_path, environ={})
    assert error.key == "recipe.data_unset"
    assert error.message_args == {"variable": DATA_VARIABLE}
    assert DATA_VARIABLE in error.message


def test_a_data_path_with_the_variable_set_is_accepted(tmp_path):
    recipe = _parse(
        "  - import.landxml:\n      path: ${COYPU_DATA}/Envelopes/a.xml\n",
        tmp_path,
        environ={DATA_VARIABLE: str(tmp_path / "data")},
    )
    assert recipe.steps[0].params["path"].startswith("${COYPU_DATA}")


def test_a_step_that_names_two_methods_is_refused(tmp_path):
    error = _refused("  - design.create: {}\n    project.get: {}\n", tmp_path)
    assert error.key == "recipe.step_shape"
    assert error.message_args == {"count": 2}


def test_an_unknown_export_is_refused(tmp_path):
    steps = "  - project.get: {}\nexports:\n  - nothing:\n      path: x\n"
    error = _refused(steps, tmp_path)
    assert error.key == "recipe.unknown_export"
    assert error.message_args == {"kind": "nothing"}


def test_an_export_with_unknown_options_is_refused(tmp_path):
    steps = (
        "  - project.get: {}\nexports:\n  - landxml:\n"
        "      path: x.xml\n      design_ids: [a]\n      bogus: 1\n"
    )
    error = _refused(steps, tmp_path)
    assert error.key == "recipe.export_options"
    assert error.message_args["kind"] == "landxml"


def test_a_recipe_the_schema_refuses_raises_invalid_recipe_with_its_line(tmp_path):
    text = "schema: coypu/build/1\nproject:\n  name: t\n  base_point: auto\nsteps: []\n"
    with pytest.raises(InvalidRecipe) as caught:
        parse_recipe(text, source="bad.yaml", folder=tmp_path, environ={})
    assert "bad.yaml:" in str(caught.value)


def test_a_file_the_definition_language_refuses_is_invalid_recipe(tmp_path):
    with pytest.raises(InvalidRecipe) as caught:
        parse_recipe("schema: coypu/build/1\nschema: coypu/build/1\n", source="d.yaml", folder=tmp_path)
    assert isinstance(caught.value.__cause__, DefinitionError)

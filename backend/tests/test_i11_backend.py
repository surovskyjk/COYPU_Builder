"""T-231 B: the I11 proof on the backend, and F147. A seeded session made as the app makes it (through the
server's request path, with the app's absolute paths and job ids) builds the reduced scenario: an imported
alignment, a section, a VPI moved, a catenary array, a turnout and a bridge. Its history is exported as a
recipe, the CLI builds the recipe with the same seed, and the two canonical dumps are byte-identical.

The ids a method makes are keyed by the params the journal keeps (`id_scope.scope_params`): an import's path
and a request's `job_id` are not part of the key, so an app's import and a recipe's import of the same file at
another path make the same ids. F147: a command that adds no history entry leaves none of the ids it made in
the document, so the same command at the same position, which makes the same ids, finds none of them taken."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from coypu_document import migrations
from coypu_document.canonical import dump
from coypu_kernel import ids
from coypu_server import handlers
from coypu_server.commands import RECORDED_METHODS
from coypu_server.id_scope import REQUEST_PARAMS, scope_params
from test_document_edits import Wire

BACKEND = Path(__file__).resolve().parents[1]
KRALUPY_XML = BACKEND / "tests" / "fixtures" / "kralupy" / "kralupy_neratovice_092.xml"
SEED = "i11-backend-seed"
TURNOUT = "heavy_rail_turnout_r300_1in9"
BRIDGE = "bridge_beam_spans_max30"
DEADLINE_S = 600


def _cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "coypu_cli", *args],
        capture_output=True,
        text=True,
        timeout=DEADLINE_S,
        check=False,
        cwd=BACKEND,
    )


async def _reduced_scenario(wire: Wire, xml: Path) -> None:
    """The reduced scenario of criterion 6, sent as the app sends it."""
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    imported = await wire.ok("import.landxml", {"path": str(xml), "job_id": "app-import-1"})
    alignment = imported["alignments"][0]["alignment_id"]
    design = (await wire.ok("design.derive", {"alignment_id": alignment}))["design_id"]
    sections = (await wire.ok("section.list"))["sections"]
    section = next(item["section_ref"] for item in sections if item["name"] == "heavy_rail_ballasted_single")
    region = {
        "station_from": 1000.0,
        "station_to": 9000.0,
        "section_ref": section,
        "bindings": {},
        "parameter_overrides": {},
    }
    await wire.ok("section.assign", {"design_id": design, "regions": [region]})
    edit = {"kind": "move_vpi", "index": 1, "height": 171.3125}
    await wire.ok("design.edit", {"design_id": design, "edit": edit})
    spec = {"kind": "array", "alignment": design, "s_from": 3900.0, "s_to": 4600.0, "spacing": 50.0}
    await wire.ok(
        "generator.create",
        {"kind": "array", "ref": "catenary_mast_h", "spec": spec, "parameters": {}, "name": "catenary"},
    )
    placement = {"main": design, "station": 5000.0, "hand": "left", "direction": 1}
    await wire.ok("junction.place", {"family": TURNOUT, "placement": placement})
    await wire.ok(
        "structure.place", {"alignment_id": design, "s_from": 6000.0, "s_to": 6090.0, "family": BRIDGE}
    )


async def test_the_reduced_scenario_built_as_the_app_builds_it_equals_its_recipe_built_by_the_cli(tmp_path):
    xml = tmp_path / "data" / "from the app.xml"  # the app's own path, which the recipe does not repeat
    xml.parent.mkdir()
    shutil.copyfile(KRALUPY_XML, xml)
    app_file = tmp_path / "app" / "scenario.coypub"
    app_file.parent.mkdir()
    wire = Wire()
    with ids.use_id_source(ids.seeded_source(SEED)):
        await _reduced_scenario(wire, xml)
        await wire.ok("project.save", {"path": str(app_file)})
        exported = await wire.ok(
            "history.export_recipe", {"path": str(tmp_path / "recipe" / "scenario.yaml")}
        )
    handlers.release_project(wire.session.project)
    assert exported["entries"] == 7 and exported["literal_ids"] == 0
    built = tmp_path / "cli" / "scenario.coypub"
    built.parent.mkdir()
    result = _cli("build", str(tmp_path / "recipe" / "scenario.yaml"), "-o", str(built), "--id-seed", SEED)
    assert result.returncode == 0, result.stderr
    assert dump(built) == dump(app_file)


def test_the_id_key_drops_an_imports_path_and_query_and_every_requests_job_id():
    params = {
        "path": "/projects/a.xml",
        "paths": ["/projects/b.xml"],
        "query": "q",
        "job_id": "j",
        "mode": "x",
    }
    for method in RECORDED_METHODS:
        assert scope_params(method, params) == {"mode": "x"}
    assert scope_params("design.edit", params) == {k: v for k, v in params.items() if k not in REQUEST_PARAMS}
    assert scope_params("design.edit", None) == {}


async def _imported_alignment(path: Path, job_id: str) -> str:
    wire = Wire()
    with ids.use_id_source(ids.seeded_source(SEED)):
        await wire.ok("project.new", {"crs": "EPSG:5514"})
        imported = await wire.ok("import.landxml", {"path": str(path), "job_id": job_id})
    handlers.release_project(wire.session.project)
    return imported["alignments"][0]["alignment_id"]


async def test_one_file_imported_from_two_paths_with_two_job_ids_makes_the_same_ids(tmp_path):
    other = tmp_path / "elsewhere" / "copy.xml"
    other.parent.mkdir()
    shutil.copyfile(KRALUPY_XML, other)
    assert await _imported_alignment(KRALUPY_XML, "a") == await _imported_alignment(other, "b")


def _ids_of_scope(cursor: int, method: str, params: dict, count: int = 64) -> set[str]:
    source = ids.seeded_source(SEED)
    scope = scope_params(method, params)
    return {str(ids.scoped_id(source, cursor, method, scope, index)) for index in range(count)}


async def test_a_command_that_adds_no_entry_leaves_none_of_its_ids_and_the_same_command_after_it_takes_them(
    tmp_path,
):
    """F147: a turnout placed on a design the active variant does not hold is refused, and adds no entry.
    With the Base active again, the same command at the same position makes the same ids, none taken."""
    wire = Wire()
    saved = tmp_path / "f147.coypub"
    with ids.use_id_source(ids.seeded_source(SEED)):
        await wire.ok("project.new", {"crs": "EPSG:5514"})
        imported = await wire.ok("import.landxml", {"path": str(KRALUPY_XML)})
        alignment = imported["alignments"][0]["alignment_id"]
        design = (await wire.ok("design.derive", {"alignment_id": alignment}))["design_id"]
        base = migrations.base_variant_id(wire.project.project_id)
        other = (await wire.ok("variant.create", {"name": "B"}))["id"]
        await wire.ok("variant.activate", {"id": other})
        await wire.ok("project.save", {"path": str(saved)})
        before = dump(saved)
        cursor = wire.project.history_cursor
        params = {
            "family": TURNOUT,
            "placement": {"main": design, "station": 5000.0, "hand": "left", "direction": 1},
        }
        reply, _blobs, _events = await wire.call("junction.place", params)
        assert reply.type == "err"
        await wire.ok("variant.activate", {"id": base})  # changes the session only: no entry
        assert wire.project.history_cursor == cursor
        await wire.ok("project.save", {"path": str(saved)})
        after_refusal = dump(saved)
        placed = await wire.ok("junction.place", params)
        assert wire.project.history_cursor == cursor + 1
        await wire.ok("project.save", {"path": str(saved)})
        after_place = dump(saved)
    handlers.release_project(wire.session.project)
    keyed = _ids_of_scope(cursor, "junction.place", params)
    assert after_refusal == before
    assert not {ident for ident in keyed if ident.encode() in after_refusal}
    assert placed["junction_id"] in keyed
    assert placed["junction_id"].encode() in after_place

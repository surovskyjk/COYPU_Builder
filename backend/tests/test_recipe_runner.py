"""T-231 A, contract 3 and criteria 2 and 4 (the runner's share): references resolve, a failed step writes
nothing unless `keep_partial`, a `wait` step is awaited before the next and before the exports, the seed is
the recipe's text (not its path), the outputs are guarded, and the landxml export writes its file."""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import pytest

from coypu_kernel import ids
from coypu_server.commands import DocumentChange
from coypu_server.inproc import InProcessSession
from coypu_server.recipes import runner
from coypu_server.recipes.runner import BuildError, ExportError, OutputError, Symbol, resolve, run_recipe

SMOKE_XML = Path(__file__).resolve().parent / "fixtures" / "kralupy" / "kralupy_neratovice_092.xml"
HEADER = "schema: coypu/build/1\nproject:\n  name: runner\n  crs: EPSG:5514\n  base_point: auto\nsteps:\n"


def _write(folder: Path, steps: str, name: str = "recipe.yaml") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes((HEADER + steps).encode("utf-8"))
    return path


def _change(added: tuple[str, ...]) -> DocumentChange:
    return DocumentChange(revision=1, added=added)


def _project_id(project: Path) -> str:
    conn = sqlite3.connect(project)
    try:
        return conn.execute("select id from project").fetchone()[0]
    finally:
        conn.close()


def test_a_symbol_is_its_reply_id_or_else_the_first_entity_it_added(tmp_path):
    made = Symbol(reply={"id": "reply-id"}, change=None)
    assert resolve("$made", {"made": made}, tmp_path, {}) == "reply-id"
    added = Symbol(reply={"design_id": "d-1"}, change=_change(("entity-1", "entity-2")))
    assert resolve("$added", {"added": added}, tmp_path, {}) == "entity-1"
    assert resolve("$added.design_id", {"added": added}, tmp_path, {}) == "d-1"


def test_a_symbol_with_no_id_or_no_field_is_a_build_error(tmp_path):
    bare = Symbol(reply={"ok": True}, change=None)
    with pytest.raises(BuildError) as no_id:
        resolve("$bare", {"bare": bare}, tmp_path, {})
    assert no_id.value.key == "recipe.symbol_no_id"
    with pytest.raises(BuildError) as no_field:
        resolve("$bare.missing", {"bare": bare}, tmp_path, {})
    assert no_field.value.key == "recipe.symbol_no_field"


def test_a_file_is_its_text_for_a_text_parameter_and_its_path_otherwise(tmp_path):
    (tmp_path / "body.txt").write_text("gamma-text", encoding="utf-8", newline="\n")
    assert resolve({"text": {"file": "body.txt"}}, {}, tmp_path, {}) == {"text": "gamma-text"}
    assert resolve({"path": {"file": "body.txt"}}, {}, tmp_path, {})["path"] == str(tmp_path / "body.txt")


def test_a_data_path_expands_from_the_variable_and_nothing_else_changes(tmp_path):
    data = tmp_path / "data"
    value = resolve("${COYPU_DATA}/Envelopes/a.geojson", {}, tmp_path, {"COYPU_DATA": str(data)})
    assert Path(value) == data / "Envelopes" / "a.geojson"
    assert resolve("plain", {}, tmp_path, {}) == "plain"


def test_a_failed_step_writes_nothing_and_names_its_index_and_line(tmp_path):
    recipe = _write(
        tmp_path / "r",
        "  - variant.create:\n      name: a\n  - variant.create:\n      name: b\n"
        "  - variant.create:\n      name: c\n  - variant.activate:\n      id: no-such-variant\n",
    )
    out = tmp_path / "out" / "project.coypub"
    out.parent.mkdir()
    with pytest.raises(BuildError) as caught:
        run_recipe(recipe, out)
    assert caught.value.step is not None and caught.value.step.index == 4
    assert caught.value.step.line == len(HEADER.splitlines()) + 7
    assert caught.value.step.method == "variant.activate"
    assert not out.exists()
    assert list(out.parent.iterdir()) == []  # neither the output nor the build folder remains


def test_keep_partial_writes_the_project_as_it_stood_after_the_last_good_step(tmp_path):
    recipe = _write(
        tmp_path / "r",
        "  - variant.create:\n      name: a\n  - variant.create:\n      name: b\n"
        "  - variant.create:\n      name: c\n  - variant.activate:\n      id: no-such-variant\n",
    )
    out = tmp_path / "out" / "partial.coypub"
    out.parent.mkdir()
    with pytest.raises(BuildError):
        run_recipe(recipe, out, keep_partial=True)
    session = InProcessSession()
    try:
        session.open_project(str(out), read_only=True)
        assert session.project is not None and session.project.history_cursor == 3
    finally:
        session.close()


def test_a_wait_step_is_awaited_before_the_next_step_starts(tmp_path, monkeypatch):
    events: list[str] = []
    original_settle = InProcessSession.settle
    original_step = runner._run_step

    def settling(self):
        events.append("settle")
        original_settle(self)

    def stepping(session, step, *args, **kwargs):
        events.append(f"step {step.index}")
        return original_step(session, step, *args, **kwargs)

    monkeypatch.setattr(InProcessSession, "settle", settling)
    monkeypatch.setattr(runner, "_run_step", stepping)
    recipe = _write(
        tmp_path / "r",
        "  - variant.create:\n      name: a\n    wait: true\n  - variant.create:\n      name: b\n",
    )
    run_recipe(recipe, tmp_path / "out.coypub")
    # the wait step settles before step 2 starts; the build settles again after its steps and its exports
    assert events[:3] == ["step 1", "settle", "step 2"]
    assert events.count("settle") == 3


def test_the_seed_is_the_recipe_text_so_a_copy_at_another_path_builds_the_same_ids(tmp_path):
    steps = "  - variant.create:\n      name: a\n"
    first = _write(tmp_path / "one", steps)
    second = _write(tmp_path / "two", steps)
    run_recipe(first, tmp_path / "one.coypub")
    run_recipe(second, tmp_path / "two.coypub")
    assert _project_id(tmp_path / "one.coypub") == _project_id(tmp_path / "two.coypub")


def test_a_random_seed_gives_other_ids_and_an_explicit_seed_is_the_seed(tmp_path):
    steps = "  - variant.create:\n      name: a\n"
    recipe = _write(tmp_path / "r", steps)
    run_recipe(recipe, tmp_path / "seeded.coypub")
    run_recipe(recipe, tmp_path / "random.coypub", seed="random")
    run_recipe(recipe, tmp_path / "given.coypub", seed="a seed of its own")
    run_recipe(recipe, tmp_path / "given2.coypub", seed="a seed of its own")
    assert _project_id(tmp_path / "seeded.coypub") != _project_id(tmp_path / "random.coypub")
    assert _project_id(tmp_path / "given.coypub") == _project_id(tmp_path / "given2.coypub")
    assert _project_id(tmp_path / "given.coypub") != _project_id(tmp_path / "seeded.coypub")


def test_the_output_is_refused_without_force_and_replaced_with_it(tmp_path):
    recipe = _write(tmp_path / "r", "  - variant.create:\n      name: a\n")
    out = tmp_path / "project.coypub"
    out.write_bytes(b"not a project")
    with pytest.raises(OutputError) as refused:
        run_recipe(recipe, out)
    assert refused.value.key == "build.output_exists"
    run_recipe(recipe, out, force=True)
    assert out.read_bytes()[:16] == b"SQLite format 3\x00"


def test_the_output_needs_the_project_suffix_and_an_existing_folder(tmp_path):
    recipe = _write(tmp_path / "r", "  - variant.create:\n      name: a\n")
    with pytest.raises(OutputError) as suffix:
        run_recipe(recipe, tmp_path / "project.zip")
    assert suffix.value.key == "build.output_suffix"
    with pytest.raises(OutputError) as folder:
        run_recipe(recipe, tmp_path / "missing" / "project.coypub")
    assert folder.value.key == "build.output_folder"


def test_the_landxml_export_writes_the_design_it_names(tmp_path):
    folder = tmp_path / "r"
    folder.mkdir()
    shutil.copy(SMOKE_XML, folder / "kralupy.xml")
    recipe = _write(
        folder,
        "  - import.landxml:\n      path:\n        file: kralupy.xml\n    as: track\n"
        "  - design.derive:\n      alignment_id: $track\n    as: main\n"
        "exports:\n  - landxml:\n      path: exported.xml\n      design_ids: [$main.design_id]\n",
    )
    report = run_recipe(recipe, tmp_path / "out.coypub")
    exported = Path(report.exports[0].path)
    assert exported == folder / "exported.xml"
    text = exported.read_text(encoding="utf-8")
    assert "LandXML" in text
    assert report.exports[0].reply["design_count"] == 1


def test_an_export_that_the_design_refuses_is_an_export_error(tmp_path):
    recipe = _write(
        tmp_path / "r",
        "  - variant.create:\n      name: a\n"
        "exports:\n  - landxml:\n      path: out.xml\n      design_ids: [no-such-design]\n",
    )
    with pytest.raises(ExportError) as caught:
        run_recipe(recipe, tmp_path / "out.coypub")
    assert caught.value.kind == "landxml"
    assert not (tmp_path / "out.coypub").exists()


def test_the_build_folder_is_removed_and_the_default_id_source_is_restored(tmp_path):
    recipe = _write(tmp_path / "r", "  - variant.create:\n      name: a\n")
    run_recipe(recipe, tmp_path / "a.coypub")
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".building")] == []
    assert isinstance(ids.active_source(), ids.RandomIdSource)


PROBE = "probe_feature"


def test_an_in_process_session_runs_a_mapped_method_through_the_socket_path(monkeypatch):
    """A method that lives in the lazy feature map runs through the same dispatch as on the socket: the
    in-process session names its origin `cli` and gets the handler's reply, with no change kept."""
    import sys

    from coypu_server import app, commands, features
    from coypu_server.features import FeatureHandler

    monkeypatch.delitem(sys.modules, PROBE, raising=False)
    monkeypatch.setattr(commands, "COMMANDS", {})
    monkeypatch.setattr(
        features,
        "FEATURE_HANDLERS",
        {"probe.read": FeatureHandler(PROBE, "handle_probe_read")},
    )
    monkeypatch.setattr(app, "_FEATURE_FUNCTIONS", {})
    session = InProcessSession()
    try:
        assert session.call("probe.read") == {"probe": "read"}
        assert session.last_change is None
    finally:
        session.close()

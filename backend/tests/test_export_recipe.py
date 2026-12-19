"""T-231 B, contract 7, criteria 5 and 7 and the mutant "an id from an earlier step left literal":
`history.export_recipe` writes the applied history as a build recipe. A history of 40 entries made through the
server (designs, edits, an undo, a variant) rebuilds to the same canonical dump with the same seed; an id an
earlier entry made is a reference to that step, never literal; the variant each entry was made in is activated
before it; an import's file and a definition given as text are written beside the recipe; an untracked entry
refuses the export with its key; 500 entries are exported within 5 s."""

from __future__ import annotations

import json
import re
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from coypu_document import history, migrations, recorder
from coypu_document.canonical import dump
from coypu_kernel import ids
from coypu_server.inproc import InProcessError, InProcessSession
from coypu_server.recipes import export_recipe
from coypu_server.recipes.runner import BuildError, run_recipe
from coypu_server.recipes.schema import parse_recipe
from timing_budget import assert_median_within_budget, measuring

FIXTURES = Path(__file__).resolve().parent / "fixtures"
KRALUPY_XML = FIXTURES / "kralupy" / "kralupy_neratovice_092.xml"
SEED = "export-recipe-seed"
TURNOUT = "heavy_rail_turnout_r300_1in9"
ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
EXPORT_BUDGET_MS = 5000.0


def _design(name: str, east: float) -> dict:
    return {
        "name": name,
        "pis": [{"e": east, "n": -1000}, {"e": east - 500, "n": -1000}, {"e": east - 900, "n": -1300}],
        "vpis": [
            {"station": 0, "height": 200},
            {"station": 400, "height": 210},
            {"station": 700, "height": 205},
        ],
    }


def _move_vpi(design: str, height: float) -> dict:
    return {"design_id": design, "edit": {"kind": "move_vpi", "index": 1, "height": height}}


@contextmanager
def _session(source: ids.IdSource) -> Iterator[InProcessSession]:
    with ids.use_id_source(source):
        session = InProcessSession()
        try:
            session.new_project(crs="EPSG:5514")
            yield session
        finally:
            session.close()


def _active_design(session: InProcessSession) -> str:
    return session.call("project.get")["alignments"][0]["alignment_id"]


def _forty_entries(session: InProcessSession) -> dict[str, str]:
    """Forty entries: two designs and their edits, an undo, a variant made and activated, edits of the
    variant's copy and of a design made in it, and the base again."""
    first = session.call("design.create", _design("first", -1000.0))["design_id"]
    second = session.call("design.create", _design("second", -3000.0))["design_id"]
    for index in range(10):
        session.call("design.edit", _move_vpi(first, 210.5 + index * 0.125))
    session.call("history.undo", {})
    for index in range(8):
        session.call("design.edit", _move_vpi(second, 211.0 + index / 3.0))
    variant = session.call("variant.create", {"name": "Option B"})["id"]
    session.call("variant.activate", {"id": variant})
    copies = [row["alignment_id"] for row in session.call("project.get")["alignments"]]
    for index in range(6):
        session.call("design.edit", _move_vpi(copies[0], 205.0 + index * 0.5))
    third = session.call("design.create", _design("third", -5000.0))["design_id"]
    for index in range(5):
        session.call("design.edit", _move_vpi(third, 207.5 + index * 0.75))
    base = _base_variant(session)
    session.call("variant.activate", {"id": base})
    for index in range(8):
        session.call("design.edit", _move_vpi(first, 212.0 + index * 0.0625))
    return {"first": first, "second": second, "variant": variant, "third": third, "base": base}


def _base_variant(session: InProcessSession) -> str:
    project = session.project
    assert project is not None
    return migrations.base_variant_id(project.project_id)


def _created_ids(project_file: Path) -> set[str]:
    conn = sqlite3.connect(project_file)
    try:
        entries = history.entries(conn)
    finally:
        conn.close()
    made: set[str] = set()
    for entry in entries:
        made.update(export_recipe._created(recorder.decode(entry.change_set)))
    return made


@pytest.fixture(scope="module")
def forty(tmp_path_factory) -> dict:
    """The forty-entry history, saved, and its recipe exported, under one seed."""
    root = tmp_path_factory.mktemp("forty")
    original = root / "app" / "plan.coypub"
    original.parent.mkdir()
    with _session(ids.seeded_source(SEED)) as session:
        made = _forty_entries(session)
        project = session.project
        assert project is not None
        cursor = project.history_cursor
        session.save_as(str(original))
        reply = session.call("history.export_recipe", {"path": str(root / "recipe" / "recipe.yaml")})
    return {"root": root, "original": original, "cursor": cursor, "reply": reply, "made": made}


def test_a_history_of_forty_entries_rebuilds_to_the_same_dump_with_the_same_seed(forty):
    assert forty["cursor"] == 40
    assert forty["reply"]["entries"] == 40
    recipe = forty["root"] / "recipe" / "recipe.yaml"
    rebuilt = forty["root"] / "cli" / "plan.coypub"
    rebuilt.parent.mkdir()
    report = run_recipe(recipe, rebuilt, seed=SEED)
    assert report.cursor == 40
    assert dump(rebuilt) == dump(forty["original"])


def test_no_id_an_earlier_entry_made_is_left_literal(forty):
    text = (forty["root"] / "recipe" / "recipe.yaml").read_bytes().decode("utf-8")
    made = _created_ids(forty["original"])
    assert forty["made"]["first"] in made and forty["made"]["variant"] in made
    assert not set(ID.findall(text)) & made
    assert forty["reply"]["literal_ids"] == 0
    assert '"design_id": "$s1"' in text and "    as: s1\n" in text
    assert '- variant.activate: {"id": "$s20"}' in text and '- variant.activate: {"id": "$base"}' in text
    assert re.search(r'"design_id": "\$s20/\$s[12]"', text)  # the variant's copy of a design


def test_the_variant_each_entry_was_made_in_is_recorded_and_activated_before_it(forty):
    conn = sqlite3.connect(forty["original"])
    try:
        variants = [entry.variant_id for entry in history.entries(conn)]
    finally:
        conn.close()
    made = forty["made"]
    assert variants[:20] == [made["base"]] * 20  # the variant is made while the Base is active
    assert variants[20:32] == [made["variant"]] * 12
    assert variants[32:] == [made["base"]] * 8
    steps = parse_recipe(
        (forty["root"] / "recipe" / "recipe.yaml").read_bytes().decode("utf-8"),
        source="recipe.yaml",
        folder=forty["root"] / "recipe",
    ).steps
    activations = [index for index, step in enumerate(steps) if step.method == "variant.activate"]
    assert activations == [20, 33]
    assert steps[33].params == {"id": "$base"}  # the Base variant is no entry's: it is the project's own
    assert len(steps) == 42 == forty["reply"]["steps"]


def _without_ids(data: bytes) -> list[str]:
    return sorted(ID.sub("<id>", line) for line in data.decode("utf-8").splitlines())


def test_the_recipe_builds_under_another_seed_and_differs_only_in_ids(forty, tmp_path):
    rebuilt = tmp_path / "plan.coypub"
    run_recipe(forty["root"] / "recipe" / "recipe.yaml", rebuilt)  # the seed is the recipe's text
    original, other = dump(forty["original"]), dump(rebuilt)
    assert original != other
    assert _without_ids(other) == _without_ids(original)


def test_an_id_named_by_the_order_its_step_made_it_builds_under_any_seed_but_a_random_one(tmp_path):
    original = tmp_path / "app" / "j.coypub"
    original.parent.mkdir()
    with _session(ids.seeded_source(SEED)) as session:
        design = session.call("design.create", _design("a", -1000.0))["design_id"]
        placement = {"main": design, "station": 300.0, "hand": "left", "direction": 1}
        placed = session.call("junction.place", {"family": TURNOUT, "placement": placement})
        session.call("junction.delete", {"id": placed["junction_id"]})
        session.save_as(str(original))
        session.call("history.export_recipe", {"path": str(tmp_path / "recipe" / "r.yaml")})
    recipe = tmp_path / "recipe" / "r.yaml"
    text = recipe.read_bytes().decode("utf-8")
    assert re.search(r'- junction\.delete: \{"id": "\$s2#\d+"\}', text) and placed["junction_id"] not in text
    same = tmp_path / "same" / "j.coypub"
    same.parent.mkdir()
    run_recipe(recipe, same, seed=SEED)
    assert dump(same) == dump(original)
    other = tmp_path / "other" / "j.coypub"
    other.parent.mkdir()
    run_recipe(recipe, other)
    assert _without_ids(dump(other)) == _without_ids(dump(original))
    with pytest.raises(BuildError) as failed:
        run_recipe(recipe, tmp_path / "random.coypub", seed="random")
    assert failed.value.key == "build.step_failed" and "only a seeded build" in failed.value.message
    assert not (tmp_path / "random.coypub").exists()


def test_an_unseeded_app_names_what_its_steps_name_and_counts_the_rest_as_literal(tmp_path):
    with _session(ids.random_source()) as session:
        design = session.call("design.create", _design("a", -1000.0))["design_id"]
        session.call("design.edit", _move_vpi(design, 206.0))
        variant = session.call("variant.create", {"name": "B"})["id"]
        session.call("variant.activate", {"id": variant})
        copy = _active_design(session)
        session.call("design.edit", _move_vpi(copy, 207.0))
        placed = session.call(
            "junction.place",
            {
                "family": TURNOUT,
                "placement": {"main": copy, "station": 300.0, "hand": "left", "direction": 1},
            },
        )
        session.call("junction.delete", {"id": placed["junction_id"]})
        reply = session.call("history.export_recipe", {"path": str(tmp_path / "r.yaml")})
    text = (tmp_path / "r.yaml").read_bytes().decode("utf-8")
    assert '"design_id": "$s1"' in text and '{"id": "$s3"}' in text and '"design_id": "$s3/$s1"' in text
    assert design not in text and variant not in text and copy not in text
    assert (
        reply["literal_ids"] == 1
    )  # the junction: its step made several ids, and a random source has no order
    assert placed["junction_id"] in text


def test_the_import_file_is_written_beside_the_recipe_and_named_by_its_digest(tmp_path):
    with _session(ids.seeded_source(SEED)) as session:
        alignment = session.call("import.landxml", {"path": str(KRALUPY_XML), "job_id": "app-job-1"})
        alignment_id = alignment["alignments"][0]["alignment_id"]
        session.call("design.derive", {"alignment_id": alignment_id})
        reply = session.call("history.export_recipe", {"path": str(tmp_path / "recipe" / "r.yaml")})
    (name,) = reply["files"]
    assert re.fullmatch(r"files/[0-9a-f]{64}\.xml", name)
    written = (tmp_path / "recipe" / name).read_bytes()
    assert written.decode("utf-8").replace("\r\n", "\n") == KRALUPY_XML.read_bytes().decode("utf-8").replace(
        "\r\n", "\n"
    )
    text = (tmp_path / "recipe" / "r.yaml").read_bytes().decode("utf-8")
    assert f'- import.landxml: {{"path": {{"file": "{name}"}}}}' in text
    assert "job_id" not in text and str(KRALUPY_XML.parent) not in text
    assert '- design.derive: {"alignment_id": "$s1"}' in text


def test_a_definition_given_as_text_is_written_beside_the_recipe(tmp_path):
    with _session(ids.seeded_source(SEED)) as session:
        builtin = session.call("section.list")["sections"][0]["section_ref"]
        copied = session.call("section.duplicate", {"section_ref": builtin})["section_ref"]
        text = session.call("section.get_text", {"section_ref": copied})["text"]
        edited = text + "\n# edited for the recipe's test\n"
        session.call("section.replace_text", {"section_ref": copied, "text": edited})
        original = tmp_path / "app" / "s.coypub"
        original.parent.mkdir()
        session.save_as(str(original))
        reply = session.call("history.export_recipe", {"path": str(tmp_path / "recipe" / "r.yaml")})
    (name,) = reply["files"]
    assert name.endswith(".yaml")
    assert (tmp_path / "recipe" / name).read_bytes() == edited.encode("utf-8")
    recipe = (tmp_path / "recipe" / "r.yaml").read_bytes().decode("utf-8")
    assert f'"text": {{"file": "{name}"}}' in recipe
    rebuilt = tmp_path / "cli" / "s.coypub"
    rebuilt.parent.mkdir()
    run_recipe(tmp_path / "recipe" / "r.yaml", rebuilt, seed=SEED)
    assert dump(rebuilt) == dump(original)


def _add_untracked(session: InProcessSession) -> int:
    project = session.project
    assert project is not None and project.working is not None
    seq = project.history_cursor + 1
    conn = project.working.connect()
    try:
        history.append(
            conn,
            history.Entry(
                seq=seq,
                command="import.landxml",
                params="{}",
                label="Import LandXML",
                time="2026-12-19T00:00:00+00:00",
                origin="app",
                variant_id=None,
                change_set=history.untracked_change_set("import.landxml"),
                revision=project.revision + 1,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    project.history_cursor = seq
    return seq


def test_an_untracked_entry_refuses_the_export_with_its_key(tmp_path):
    with _session(ids.seeded_source(SEED)) as session:
        session.call("design.create", _design("a", -1000.0))
        seq = _add_untracked(session)
        with pytest.raises(InProcessError) as refused:
            session.call("history.export_recipe", {"path": str(tmp_path / "r.yaml")})
    assert (refused.value.key, refused.value.message_args) == ("recipe.untracked_entry", {"seq": seq})
    assert refused.value.code == "E_BAD_PARAMS"
    assert not (tmp_path / "r.yaml").exists()


def test_the_target_is_a_yaml_file_outside_the_repository_and_replaced_only_with_overwrite(tmp_path):
    with _session(ids.seeded_source(SEED)) as session:
        session.call("design.create", _design("a", -1000.0))
        for path, key in (
            (tmp_path / "r.json", "recipe.export_suffix"),
            (Path(__file__).resolve().parent / "r.yaml", "output.path_in_repository"),
            (Path("relative.yaml"), "output.path_not_absolute"),
        ):
            with pytest.raises(InProcessError) as refused:
                session.call("history.export_recipe", {"path": str(path)})
            assert refused.value.key == key
        target = tmp_path / "r.yaml"
        target.write_bytes(b"kept")
        with pytest.raises(InProcessError) as exists:
            session.call("history.export_recipe", {"path": str(target)})
        assert exists.value.key == "recipe.export_exists"
        assert target.read_bytes() == b"kept"
        session.call("history.export_recipe", {"path": str(target), "overwrite": True})
    assert target.read_bytes().startswith(b"# The applied history")


def test_an_empty_history_is_a_recipe_with_no_steps(tmp_path):
    with _session(ids.seeded_source(SEED)) as session:
        reply = session.call("history.export_recipe", {"path": str(tmp_path / "r.yaml")})
    assert (reply["entries"], reply["steps"]) == (0, 0)
    recipe = parse_recipe((tmp_path / "r.yaml").read_bytes().decode("utf-8"), source="r", folder=tmp_path)
    assert recipe.steps == () and recipe.project.crs == "EPSG:5514" and recipe.project.base_point is None


def test_a_history_of_500_entries_is_exported_within_5_s(tmp_path):
    with _session(ids.seeded_source(SEED)) as session:
        design = session.call("design.create", _design("a", -1000.0))["design_id"]
        for index in range(499):
            session.call("design.edit", _move_vpi(design, 205.0 + (index % 40) * 0.25 + index * 1e-3))
        project = session.project
        assert project is not None and project.history_cursor == 500
        samples: list[float] = []
        with measuring():
            for _repeat in range(3):
                started = time.perf_counter()
                reply = session.call(
                    "history.export_recipe", {"path": str(tmp_path / "r.yaml"), "overwrite": True}
                )
                samples.append((time.perf_counter() - started) * 1000.0)
    assert reply["entries"] == 500
    assert json.loads(json.dumps(reply))["steps"] == 500
    assert_median_within_budget(samples, EXPORT_BUDGET_MS, "a recipe of 500 history entries")

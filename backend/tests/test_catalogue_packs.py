"""T-261 contract item 1 and criterion 1: catalogue packs.

The synthetic pack `fixtures/synthetic/packs/basic` imports from its folder and from a ZIP (under one top
folder), with its counts by kind. A file that does not load refuses the whole pack, naming the file, and the
project is as it was. A saved project with an imported pack opens in a new session with the pack's folder
gone: its definitions came with it. A definition the project holds with another text is a conflict, kept,
replaced or renamed as the request says; `activate` makes the pack's rule pack the active one."""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

import pytest

from coypu_server import pack_views
from coypu_server.session import Session
from fixtures.synthetic.placement import ok, refused, saved
from fixtures.synthetic.systems import design, new_project, objects, rule_params

PACK = Path(__file__).parent / "fixtures" / "synthetic" / "packs" / "basic"
COUNTS = {"section": 1, "item": 6, "assembly": 3, "layout": 7, "rules": 1, "material": 0}
TOTAL = sum(COUNTS.values())


def _counts(reply) -> dict[str, int]:
    return {item["kind"]: item["count"] for item in reply["counts"]}


def _copy(tmp_path: Path, name: str = "pack") -> Path:
    target = tmp_path / name
    shutil.copytree(PACK, target)
    return target


def _zip(folder: Path, target: Path, top: str | None = "basic", extra: dict[str, str] | None = None) -> Path:
    with zipfile.ZipFile(target, "w") as archive:
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                name = path.relative_to(folder).as_posix()
                archive.writestr(f"{top}/{name}" if top else name, path.read_bytes())
        for name, text in (extra or {}).items():
            archive.writestr(name, text)
    return target


def _edit(path: Path, old: str, new: str) -> None:
    text = path.read_bytes().decode("utf-8")
    assert old in text
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text.replace(old, new))


async def _held(session: Session) -> dict[str, str]:
    """The project's definitions, by SHA-256 to `<kind>/<name>`."""
    return {sha: f"{record.kind}/{record.name}" for sha, record in session.project.definitions.items()}


# --- reading and counting -----------------------------------------------------------------------------------


async def test_a_pack_folder_is_inspected_with_its_counts_and_no_conflicts():
    session = await new_project()
    reply = await ok(session, "catalogue.inspect_pack", {"path": str(PACK)})
    assert reply["name"] == "basic"
    assert _counts(reply) == COUNTS
    assert list(reply["conflicts"]) == [] and reply["held"] == 0
    assert list(reply["modes"]) == ["heavy_rail"]
    assert session.project.definitions == {}  # a read changes nothing


async def test_a_pack_folder_imports_with_its_counts_and_every_definition(tmp_path):
    """Criterion 1: the folder imports as one command; every definition is in the project by its hash, the
    section is listed as the project's and the rule pack among the project's packs."""
    session = await new_project()
    before = session.project.revision
    reply = await ok(session, "catalogue.import_pack", {"path": str(PACK)})
    assert _counts(reply) == COUNTS
    assert session.project.revision == before + 1
    held = await _held(session)
    names = set(held.values())
    for kind, folder in (("item", "items"), ("assembly", "assemblies"), ("layout", "layouts")):
        for path in (PACK / folder).glob("*.yaml"):
            name = path.read_bytes().decode().split("\nname: ", 1)[1].split("\n", 1)[0]
            assert f"{kind}/{name}" in names
    assert "section/pack_double_right" in names
    assert set(reply["added"]) <= set(held)
    listed = (await ok(session, "section.list"))["sections"]
    assert any(item["name"] == "pack_double_right" and item["source"] == "project" for item in listed)
    packs = (await ok(session, "rules.list"))["packs"]
    assert any(item["name"] == "synthetic pack rules" for item in packs)
    rules = (await ok(session, "rule.list"))["rules"]
    assert {"pack_posts", "pack_portal_rule", "pack_signals_main"} <= {item["name"] for item in rules}
    await ok(session, "history.undo")
    assert session.project.definitions == {}


async def test_a_pack_zip_under_one_top_folder_imports_the_same(tmp_path):
    archive = _zip(PACK, tmp_path / "basic.zip", extra={"basic/README.txt": "a note"})
    session = await new_project()
    inspected = await ok(session, "catalogue.inspect_pack", {"path": str(archive)})
    assert _counts(inspected) == COUNTS and list(inspected["ignored"]) == ["README.txt"]
    reply = await ok(session, "catalogue.import_pack", {"path": str(archive)})
    assert _counts(reply) == COUNTS
    folder = await new_project()
    await ok(folder, "catalogue.import_pack", {"path": str(PACK)})
    assert set(session.project.definitions) == set(folder.project.definitions)


async def test_a_packs_own_readme_and_recipe_are_not_listed_as_ignored_and_other_files_are(tmp_path):
    """T-268 contract 4 (F382): a `README.md` in any case and a `*.recipe.yaml` at the pack's root are the
    pack's own; the same names in a sub-folder, and any other file outside the kind folders, are listed."""
    extra = {
        "basic/ReadMe.MD": "a note",
        "basic/library.recipe.yaml": "schema: x\n",
        "basic/notes.txt": "a note",
        "basic/docs/README.md": "a note",
        "basic/docs/other.recipe.yaml": "schema: x\n",
    }
    archive = _zip(PACK, tmp_path / "own.zip", extra=extra)
    session = await new_project()
    inspected = await ok(session, "catalogue.inspect_pack", {"path": str(archive)})
    assert _counts(inspected) == COUNTS
    assert sorted(inspected["ignored"]) == ["docs/README.md", "docs/other.recipe.yaml", "notes.txt"]
    folder = _copy(tmp_path)
    for name, text in extra.items():
        path = folder / name.removeprefix("basic/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())
    raw = pack_views.read_pack(str(folder))
    assert sorted(raw.ignored) == ["docs/README.md", "docs/other.recipe.yaml", "notes.txt"]


async def test_a_zip_at_its_root_imports_and_an_unsafe_name_refuses_it(tmp_path):
    session = await new_project()
    root = _zip(PACK, tmp_path / "root.zip", top=None)
    assert _counts(await ok(session, "catalogue.import_pack", {"path": str(root)})) == COUNTS
    unsafe = _zip(PACK, tmp_path / "unsafe.zip", top=None, extra={"items/../../evil.yaml": "x"})
    error = await refused(session, "catalogue.inspect_pack", {"path": str(unsafe)})
    assert error.key == "pack.unsafe_name"


async def test_an_invalid_file_refuses_the_whole_pack_naming_it(tmp_path):
    """Criterion 1: one layout rule names a parameter with no unit; the import is refused with the file's
    name and the reason, and the project holds nothing of the pack."""
    folder = _copy(tmp_path)
    _edit(folder / "layouts" / "pack_posts.yaml", "  offset: 2.5 m\n", "  offset: 2.5\n")
    session = await new_project()
    before = session.project.revision
    for method in ("catalogue.inspect_pack", "catalogue.import_pack"):
        error = await refused(session, method, {"path": str(folder)})
        assert error.key == "pack.invalid_file"
        assert error.message_args["file"] == "layouts/pack_posts.yaml"
        assert error.message_args["reason"]
        assert "layouts/pack_posts.yaml" in str(error)
    assert session.project.definitions == {} and session.project.revision == before
    assert session.project.rules.packs == ()


async def test_an_assembly_whose_part_is_missing_refuses_the_pack_and_changes_nothing(tmp_path):
    folder = _copy(tmp_path)
    (folder / "items" / "pack_canopy.yaml").unlink()
    session = await new_project()
    error = await refused(session, "catalogue.import_pack", {"path": str(folder)})
    assert error.key == "pack.invalid_file"
    assert error.message_args["file"] == "assemblies/pack_platform_canopy.yaml"
    assert session.project.definitions == {} and session.project.rules.packs == ()


async def test_an_item_in_the_assemblies_folder_is_refused(tmp_path):
    folder = _copy(tmp_path)
    shutil.copy(folder / "items" / "pack_dropper.yaml", folder / "assemblies" / "pack_dropper.yaml")
    session = await new_project()
    error = await refused(session, "catalogue.inspect_pack", {"path": str(folder)})
    assert error.key == "pack.invalid_file" and error.message_args["file"] == "assemblies/pack_dropper.yaml"


@pytest.mark.parametrize(
    ("make", "key"),
    [
        (lambda tmp: tmp / "missing", "pack.no_file"),
        (lambda tmp: "projects/pack", "pack.path_not_absolute"),
        (lambda tmp: tmp / "empty", "pack.empty"),
    ],
)
async def test_a_path_that_is_no_pack_is_refused_with_its_key(tmp_path, make, key):
    (tmp_path / "empty").mkdir()
    (tmp_path / "empty" / "notes.txt").write_bytes(b"x")
    session = await new_project()
    error = await refused(session, "catalogue.inspect_pack", {"path": str(make(tmp_path))})
    assert error.key == key


def test_a_file_over_the_cap_is_refused_before_it_is_read(tmp_path):
    folder = _copy(tmp_path)
    with open(folder / "items" / "big.yaml", "wb") as handle:
        handle.write(b"#" * (pack_views.MAX_FILE_BYTES + 1))
    with pytest.raises(Exception) as caught:
        pack_views.read_pack(str(folder))
    assert caught.value.key == "pack.file_too_large"


# --- the project opens elsewhere ----------------------------------------------------------------------------


async def test_a_saved_project_with_an_imported_pack_opens_with_the_pack_gone(tmp_path):
    """Criterion 1: the pack is imported from a copy, a post generator is made with it, and the project is
    saved; the copy is deleted and the project opens in a new session, its posts and the pack's
    definitions whole."""
    folder = _copy(tmp_path)
    session = await new_project()
    await ok(session, "catalogue.import_pack", {"path": str(folder), "activate": True})
    track = await design(session, "Main", [(0.0, 0.0, None), (2500.0, 0.0, None)], "heavy_rail")
    created = await ok(session, "generator.create", rule_params("pack_posts", [(track, 0.0, 2500.0)]))
    texts = sorted(item["text"] for item in objects(session, created["generator_id"]).values())
    path = tmp_path / "plan.coypub"
    await saved(session, path)
    shutil.rmtree(folder)
    reopened = Session(session_id="elsewhere", expected_token=None, hello_received=True)
    await ok(reopened, "project.open", {"path": str(path)})
    assert set(reopened.project.definitions) == set(session.project.definitions)
    again = sorted(item["text"] for item in objects(reopened, created["generator_id"]).values())
    assert again == texts and "1" in texts and "2.5" in texts
    packs = (await ok(reopened, "rules.list"))["packs"]
    assert any(item["name"] == "synthetic pack rules" for item in packs)
    listed = (await ok(reopened, "section.list"))["sections"]
    assert any(item["name"] == "pack_double_right" for item in listed)


# --- conflicts ----------------------------------------------------------------------------------------------


async def _changed_pack(tmp_path):
    """A project that imported the pack, and a copy of the pack whose kilometre post is taller."""
    session = await new_project()
    await ok(session, "catalogue.import_pack", {"path": str(PACK), "activate": True})
    folder = _copy(tmp_path, "changed")
    _edit(folder / "items" / "pack_km_post.yaml", "  height: 1.5 m\n", "  height: 1.6 m\n")
    return session, folder


async def test_a_changed_definition_is_a_conflict_by_id(tmp_path):
    session, folder = await _changed_pack(tmp_path)
    reply = await ok(session, "catalogue.inspect_pack", {"path": str(folder)})
    assert [item["id"] for item in reply["conflicts"]] == ["item/pack_km_post"]
    (conflict,) = reply["conflicts"]
    assert conflict["file"] == "items/pack_km_post.yaml"
    assert conflict["held"] in session.project.definitions and conflict["incoming"] != conflict["held"]
    assert reply["held"] == TOTAL - 1
    error = await refused(session, "catalogue.import_pack", {"path": str(folder)})
    assert error.key == "pack.conflict_unresolved" and error.message_args["id"] == "item/pack_km_post"
    error = await refused(
        session, "catalogue.import_pack", {"path": str(folder), "conflicts": {"item/pack_km_post": "merge"}}
    )
    assert error.key == "pack.conflict_choice"
    error = await refused(
        session, "catalogue.import_pack", {"path": str(folder), "conflicts": {"item/x": "keep"}}
    )
    assert error.key == "pack.conflict_unknown"


async def test_keep_leaves_the_projects_definition(tmp_path):
    session, folder = await _changed_pack(tmp_path)
    before = dict(session.project.definitions)
    reply = await ok(
        session, "catalogue.import_pack", {"path": str(folder), "conflicts": {"item/pack_km_post": "keep"}}
    )
    assert list(reply["kept"]) == ["item/pack_km_post"] and list(reply["added"]) == []
    assert session.project.definitions == before


async def test_rename_imports_the_pack_definition_under_a_free_name_with_its_references(tmp_path):
    """The renamed post is `pack_km_post_2`; the posts rule that places it is rewritten to name it, so it
    differs from the project's and is renamed in turn."""
    session, folder = await _changed_pack(tmp_path)
    reply = await ok(
        session, "catalogue.import_pack", {"path": str(folder), "conflicts": {"item/pack_km_post": "rename"}}
    )
    renamed = {(item["kind"], item["name"]): item["to"] for item in reply["renamed"]}
    assert renamed == {("item", "pack_km_post"): "pack_km_post_2", ("layout", "pack_posts"): "pack_posts_2"}
    names = set((await _held(session)).values())
    assert {"item/pack_km_post", "item/pack_km_post_2", "layout/pack_posts", "layout/pack_posts_2"} <= names
    rules = {item["name"]: item for item in (await ok(session, "rule.list"))["rules"]}
    assert rules["pack_posts_2"]["places"]["kilometre"] == "pack_km_post_2"
    assert rules["pack_posts"]["places"]["kilometre"] == "pack_km_post"


async def test_replace_repoints_the_placed_posts_and_drops_the_old_definition(tmp_path):
    session, folder = await _changed_pack(tmp_path)
    track = await design(session, "Main", [(0.0, 0.0, None), (2500.0, 0.0, None)], "heavy_rail")
    created = await ok(session, "generator.create", rule_params("pack_posts", [(track, 0.0, 2500.0)]))
    generator = created["generator_id"]
    old = next(sha for sha, name in (await _held(session)).items() if name == "item/pack_km_post")
    guids = {key: item["guid"] for key, item in objects(session, generator).items()}
    reply = await ok(
        session, "catalogue.import_pack", {"path": str(folder), "conflicts": {"item/pack_km_post": "replace"}}
    )
    assert list(reply["replaced"]) == ["item/pack_km_post"]
    held = await _held(session)
    assert old not in held
    (new,) = [sha for sha, name in held.items() if name == "item/pack_km_post"]
    found = objects(session, generator)
    assert {key: item["guid"] for key, item in found.items()} == guids
    assert all(item["ref"] == new for key, item in found.items() if key.startswith("kilometre@"))
    await ok(session, "history.undo")
    assert old in await _held(session) and new not in await _held(session)


async def test_activate_makes_the_pack_rules_active_and_two_packs_for_a_mode_refuse(tmp_path):
    session = await new_project()
    reply = await ok(session, "catalogue.import_pack", {"path": str(PACK), "activate": True})
    (active,) = reply["active"]
    assert active["mode"] == "heavy_rail"
    assert dict(session.project.rules.active)["heavy_rail"] == active["hash"]
    folder = _copy(tmp_path)
    second = (folder / "rules" / "pack_rules.yaml").read_bytes().decode("utf-8")
    with open(folder / "rules" / "other.yaml", "w", encoding="utf-8", newline="\n") as handle:
        handle.write(second.replace("name: synthetic pack rules", "name: other synthetic rules"))
    fresh = await new_project()
    error = await refused(fresh, "catalogue.import_pack", {"path": str(folder), "activate": True})
    assert error.key == "pack.activate_twice" and error.message_args["mode"] == "heavy_rail"
    assert fresh.project.definitions == {} and fresh.project.rules.active == ()

"""T-289 contract 1 (F428): the titles of items and assemblies. A definition may carry its own
`title {en, cs}`; the shipped ones have theirs in two tables beside them, so no shipped text and no hash
moves; and `catalogue.list` sends the title and the bundled pack of each entry, whose name stays the
identity."""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path

import pytest

from coypu_design.placement import errors
from coypu_design.placement.assembly import load_any, load_assembly
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.item import load_item
from coypu_design.placement.title import MAX_TITLE_LENGTH, Title
from coypu_server import item_titles
from fixtures.synthetic.placement import ok
from fixtures.synthetic.systems import new_project
from test_item_primitives import item_text

DESIGN = Path(str(resources.files("coypu_design")))
BOX = "box: {size: [1, 1, 1]}"
TITLE = "title: {en: Own bench, cs: Vlastní lavička}\n"
ASSEMBLY = """schema: coypu/assembly/1
name: pair
parts:
  - {name: seat, item: bench}
licence: CC0-1.0
attribution: test
"""


def test_an_item_and_an_assembly_may_carry_a_title():
    assert load_item(item_text(BOX, TITLE), source="own.yaml").title == Title("Own bench", "Vlastní lavička")
    assert load_item(item_text(BOX), source="own.yaml").title is None
    assert load_assembly(ASSEMBLY + TITLE, source="pair.yaml").title == Title("Own bench", "Vlastní lavička")
    longest = "x" * MAX_TITLE_LENGTH
    titled = load_item(item_text(BOX, f"title: {{en: {longest}, cs: a}}\n"), source="own.yaml")
    assert titled.title == Title(longest, "a")


@pytest.mark.parametrize(
    "title",
    [
        "title: {en: Bench}",
        'title: {en: "", cs: Lavička}',
        'title: {en: "  ", cs: Lavička}',
        f"title: {{en: {'x' * 61}, cs: Lavička}}",
        "title: {en: Bench, cs: Lavička, de: Bank}",
        "title: Bench",
    ],
)
def test_a_title_without_both_texts_or_too_long_is_refused(title: str):
    with pytest.raises(PlacementError) as refusal:
        load_item(item_text(BOX, title + "\n"), source="own.yaml")
    assert refusal.value.key == errors.DEFINITION
    assert "title" in str(refusal.value)


def _shipped(*folders: Path) -> set[str]:
    return {load_any(p.read_text("utf-8"), source=p.name).name for d in folders for p in d.glob("*.yaml")}


def test_every_shipped_definition_has_a_title_of_its_own_in_both_languages():
    names = _shipped(DESIGN / "placement" / "catalogue")
    assert names == set(item_titles.builtin_titles())
    packed: dict[str, set[str]] = {}
    for name, (pack, _title) in item_titles.pack_titles().items():
        packed.setdefault(pack, set()).add(name)
    folders = [folder for folder in (DESIGN / "packs").iterdir() if (folder / "items").is_dir()]
    assert packed == {folder.name: _shipped(folder / "items", folder / "assemblies") for folder in folders}
    for titles in (
        list(item_titles.builtin_titles().values()),
        [title for _pack, title in item_titles.pack_titles().values()],
    ):
        for texts in ([title.en for title in titles], [title.cs for title in titles]):
            assert len(set(texts)) == len(texts), "two items of one table read alike"
            assert all(0 < len(text) <= MAX_TITLE_LENGTH and text == text.strip() for text in texts)
            assert not any("_" in text for text in texts)


def test_a_table_names_no_definition_twice():
    for table in ("placement", "packs"):
        text = (DESIGN / table / "titles.json").read_text("utf-8")
        names: list[str] = []
        json.loads(
            text,
            object_pairs_hook=lambda pairs, names=names: names.extend(k for k, _ in pairs) or dict(pairs),
        )
        items = [name for name in names if name not in ("en", "cs")]
        assert len(items) == len(set(items))


async def test_the_catalogue_sends_the_title_and_the_pack_and_the_own_title_wins():
    session = await new_project()
    for text in (
        item_text(BOX, TITLE).replace("name: probe", "name: bench"),
        item_text(BOX).replace("name: probe", "name: my_own_box"),
        (DESIGN / "packs" / "cz_rail" / "items" / "cz_whistle_post.yaml").read_text("utf-8"),
    ):
        await ok(session, "catalogue.import", {"text": text})
    entries = (await ok(session, "catalogue.list"))["entries"]
    benches = {item["source"]: item["title"] for item in entries if item["name"] == "bench"}
    assert benches == {
        "project": {"en": "Own bench", "cs": "Vlastní lavička"},
        "builtin": {"en": "Bench without a back", "cs": "Lavička bez opěradla"},
    }
    by_name = {item["name"]: item for item in entries}
    assert by_name["my_own_box"]["title"] is None and by_name["my_own_box"]["pack"] == ""
    assert by_name["cz_whistle_post"]["title"] == {"en": "Whistle post", "cs": "Výstražný kolík"}
    assert by_name["cz_whistle_post"]["pack"] == "cz_rail" and by_name["bollard"]["pack"] == ""
    assert by_name["stop_shelter_set"]["title"]["cs"] == "Přístřešek s vitrínou a košem"

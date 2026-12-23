"""The `drawing` member of `coypu/item/1` (T-216 A, contract A7; acceptance criterion 9): every catalogue item
keeps the hash it had before the member existed, and an item with a `drawing` member loads, round-trips, and
refuses a malformed member with a stable key."""

from __future__ import annotations

from importlib import resources

import pytest

from coypu_design.placement.errors import PlacementError
from coypu_design.placement.item import DrawingMember, item_of, load_definition, load_item, text_hash

CATALOGUE = resources.files("coypu_design.placement") / "catalogue"

# The SHA-256 of each starter item's file bytes at the commit before the `drawing` member (a07a769). A change
# to a catalogue file changes its identity, so these must not move by accident. T-286 and T-300 redrew the
# marked ones on purpose: a project keeps the definition it holds, by its hash, and gets the new one when it
# places it anew. An item added since is not among them.
HASHES_BEFORE_DRAWING = {
    "barrier_arm.yaml": "609a24544f64543d8d5e2c0ea87a9eca8a4baaa4b46deb99a03ba5d5ca92dd4c",
    "bench.yaml": "b6d63a9d27f95cddad576a85dc20a6fc82f2582bb9d90a0c1e62147f26966be2",  # T-286
    "bollard.yaml": "aaae6715686353ca048a78269a893606b368705de7b5fbe1cb48ffd60493fe6c",  # T-286
    "cantilever_simple.yaml": "8e752930ff342759d5b1e114c77d73015fce7a3be00b2913857f3f673b3d96de",  # T-300
    "catenary_mast_assembly.yaml": "126235c9244b880074d0783e1b28b461b4ca399cb7cc91dcf0ff64ecc7c57762",
    "catenary_mast_h.yaml": "7915383bd91f2cf426f5ba13ab873e77a3191a29f97e31eb430ef86dbf5ad5aa",
    "contact_wire.yaml": "7035ace62d862ef3895601b27ee49de25f2d3828dfb76dc5cb7355a15b10d861",
    "crossing_deck.yaml": "a874568271398919c73e67687b9f70ac7d5ed8b726049140b7ef75bf7be579e1",
    "fence_panel.yaml": "21fc0425225086c158bf3141f0907432787d07c9c552b734257bb47a55f5af12",  # T-286
    "foundation_block.yaml": "3c283e191f54e3617e0800cd26606055a29af06cd3c5c92366b97f3740feb167",  # T-300
    "insulator_simple.yaml": "d1a587f0ab75cb86f49bcff80e50ea15ffe7b2bb3cca22e319dda459d7a38ecf",
    "platform_edge_block.yaml": "c818f278d02c17e23e05c9e2610dcfe71ce9ed0975be7fde8c13eb81b56f6a15",
    "platform_section.yaml": "5ae1c5c060e969ed0fbe40be0bebf3ea417744fe3ed96ece0bbed3159aa02e30",
    "signal_post.yaml": "ac7b2cbb0e2f4ee5bfdaf6cf1251fe91c663fd08fce8544350b192a87bb4d1b9",
    "tram_pole_bracket.yaml": "f29e3f8f28857f3b2295e4021f0e61535a8519ef72a3281ed32f6ae8e1c4d5dd",  # T-300
    "tree_simple.yaml": "28f3b53cfeefa9c06eeabe6b3a3f0a3c2d39d609b183742c079af505f0cb0a76",
    "trolleybus_pole.yaml": "b11b79d3406f8882ba29a3f1670e4d38a15e8a6d160a0a49333ca36a02d61700",
}

MEMBER = 'drawing:\n  plan_symbol: tick\n  layer: object\n  label: "Signal {name}"\n'


def _bollard_with(member: str) -> str:
    text = (CATALOGUE / "bollard.yaml").read_bytes().decode("utf-8")
    assert "licence: CC0-1.0\n" in text
    return text.replace("licence: CC0-1.0\n", member + "licence: CC0-1.0\n", 1)


def test_every_catalogue_item_file_keeps_its_hash():
    names = {path.name for path in CATALOGUE.iterdir() if path.name.endswith(".yaml")}
    assert set(HASHES_BEFORE_DRAWING) <= names
    for name in sorted(names):
        assert b"\r" not in (CATALOGUE / name).read_bytes(), name
    for name, expected in HASHES_BEFORE_DRAWING.items():
        assert text_hash((CATALOGUE / name).read_bytes().decode("utf-8")) == expected, name


def test_every_catalogue_item_loads_with_no_drawing_member():
    items = 0
    for name in HASHES_BEFORE_DRAWING:
        text = (CATALOGUE / name).read_bytes().decode("utf-8")
        if "schema: coypu/item/1\n" not in text:
            continue
        items += 1
        assert load_item(text, source=name).drawing is None, name
    assert items == 16


def test_an_item_with_a_drawing_member_loads_its_fields():
    item = load_item(_bollard_with(MEMBER), source="bollard_drawn.yaml")
    assert item.drawing == DrawingMember(plan_symbol="tick", layer="object", label="Signal {name}")


def test_the_drawing_member_round_trips_through_the_same_text():
    text = _bollard_with(MEMBER)
    first = load_item(text, source="bollard_drawn.yaml")
    second = load_item(text, source="bollard_drawn.yaml")
    assert first == second
    assert text_hash(text) == text_hash(text)
    assert first.drawing == second.drawing


def test_a_missing_member_is_the_default_and_its_layer_is_object():
    item = load_item(_bollard_with("drawing:\n  plan_symbol: tick\n"), source="bollard_drawn.yaml")
    assert item.drawing == DrawingMember(plan_symbol="tick", layer="object", label=None)


@pytest.mark.parametrize(
    "member",
    [
        "drawing:\n  plan_symbol: Not A Symbol!\n",
        "drawing:\n  layer: Bad Layer\n",
        "drawing:\n  colour: red\n",
        "drawing:\n  label: " + ("x" * 201) + "\n",
    ],
)
def test_a_malformed_drawing_member_is_refused_with_a_key(member):
    with pytest.raises(PlacementError) as caught:
        load_item(_bollard_with(member), source="bollard_bad.yaml")
    assert isinstance(caught.value.key, str) and caught.value.key
    assert caught.value.key != ""


def test_the_definition_loader_and_item_check_agree_on_the_member():
    text = _bollard_with(MEMBER)
    definition = load_definition(text, source="bollard_drawn.yaml")
    assert item_of(definition, text).drawing == DrawingMember(
        plan_symbol="tick", layer="object", label="Signal {name}"
    )

"""The `drawing` member of `coypu/item/1` (T-216 A, contract A7; acceptance criterion 9): every catalogue item
keeps the hash it had before the member existed, and an item with a `drawing` member loads, round-trips, and
refuses a malformed member with a stable key."""

from __future__ import annotations

from importlib import resources

import pytest

from coypu_design.placement.errors import PlacementError
from coypu_design.placement.item import DrawingMember, item_of, load_definition, load_item, text_hash
from test_items_assemblies import STARTER

CATALOGUE = resources.files("coypu_design.placement") / "catalogue"

# The SHA-256 of each starter item's file bytes at the commit before the `drawing` member (a07a769). A change
# to a catalogue file changes its identity, so these must not move by accident. T-286 redrew three of them on
# purpose: a project keeps the definition it holds, by its hash, and gets the new one when it places it anew.
HASHES_BEFORE_DRAWING = {
    "barrier_arm.yaml": "609a24544f64543d8d5e2c0ea87a9eca8a4baaa4b46deb99a03ba5d5ca92dd4c",
    "bench.yaml": "8f2bacb6ccb629101c5884fd4b9d12db52c349ff05ca9f1b55981df7c641805d",  # T-286
    "bollard.yaml": "bd210407f2d910959c18d6eeb50d1f210b149a5d12fb65fbd721c0d50a1eff38",  # T-286
    "cantilever_simple.yaml": "1a9e5c27d693ffe1c1c1517fddfc3e3a0256143aea1a68eb557ffdfa88bd1dbf",
    "catenary_mast_assembly.yaml": "a5cd8baeb86c2bcbb27ddafc1890f28b0278e73c139f7cafdd50e846040e7268",
    "catenary_mast_h.yaml": "7915383bd91f2cf426f5ba13ab873e77a3191a29f97e31eb430ef86dbf5ad5aa",
    "contact_wire.yaml": "7035ace62d862ef3895601b27ee49de25f2d3828dfb76dc5cb7355a15b10d861",
    "crossing_deck.yaml": "cfdbbf797bdeb537ca66388329e326d9f47e62b8f61a0f546ee8249b1b3a367f",
    "fence_panel.yaml": "e70c1a287d097dc5cb2e7dd813a2915b09403109f58aa9bbe971bb8b2d2601a7",  # T-286
    "foundation_block.yaml": "80390f085c404bf0612fb5e6c26f3fc3ecb0c0288fa3c54f386d368094532178",
    "insulator_simple.yaml": "d1a587f0ab75cb86f49bcff80e50ea15ffe7b2bb3cca22e319dda459d7a38ecf",
    "platform_edge_block.yaml": "c818f278d02c17e23e05c9e2610dcfe71ce9ed0975be7fde8c13eb81b56f6a15",
    "platform_section.yaml": "5ae1c5c060e969ed0fbe40be0bebf3ea417744fe3ed96ece0bbed3159aa02e30",
    "signal_post.yaml": "ac7b2cbb0e2f4ee5bfdaf6cf1251fe91c663fd08fce8544350b192a87bb4d1b9",
    "tram_pole_bracket.yaml": "267d752d66d4e8b07783e16a3539f6f7a1c340f5ec66ee8f8ab73524cea83639",
    "tree_simple.yaml": "28f3b53cfeefa9c06eeabe6b3a3f0a3c2d39d609b183742c079af505f0cb0a76",
    "trolleybus_pole.yaml": "b11b79d3406f8882ba29a3f1670e4d38a15e8a6d160a0a49333ca36a02d61700",
}

MEMBER = 'drawing:\n  plan_symbol: tick\n  layer: object\n  label: "Signal {name}"\n'


def _bollard_with(member: str) -> str:
    text = (CATALOGUE / "bollard.yaml").read_bytes().decode("utf-8")
    assert "licence: CC0-1.0\n" in text
    return text.replace("licence: CC0-1.0\n", member + "licence: CC0-1.0\n", 1)


def test_every_catalogue_item_file_keeps_its_hash():
    names = sorted(path.name for path in CATALOGUE.iterdir() if path.name.endswith(".yaml"))
    assert set(names) == set(HASHES_BEFORE_DRAWING) | {f"{name}.yaml" for name in STARTER}
    for name in HASHES_BEFORE_DRAWING:
        data = (CATALOGUE / name).read_bytes()
        assert b"\r" not in data, name
        assert text_hash(data.decode("utf-8")) == HASHES_BEFORE_DRAWING[name], name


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

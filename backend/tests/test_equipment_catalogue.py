"""T-286, criterion 1: the built-in equipment for tracks, platforms, stops, streets and vegetation, and the
two item members it brought, `library` and `limits`.

Every item loads, resolves at its default, at both ends of every limit and with all of them at once, is closed
there with a volume, stays under 3 000 triangles, draws only known materials, and names a product class and a
type that IFC has. The Czech pack's equipment is held to the same."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from importlib import resources
from pathlib import Path

import numpy as np
import pytest

from coypu_design.placement import errors
from coypu_design.placement.assembly import Assembly, flatten, load_any
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.item import Item, load_item
from coypu_design.placement.primitives import item_mesh, volume
from coypu_io_ifc import schema_table
from coypu_server import placement_catalogue
from fixtures.synthetic.placement import ok
from fixtures.synthetic.systems import new_project
from test_item_primitives import assert_closed, item_text

BUILTIN = Path(str(resources.files("coypu_design.placement").joinpath("catalogue")))
PACK = Path(str(resources.files("coypu_design").joinpath("packs", "cz_rail", "items")))
PALETTE = Path(__file__).parents[2] / "shared" / "materials.json"
PREFIX = "ObjectMaterial_"
MAX_TRIANGLES = 3000

GROUPS = {
    "track": {
        "buffer_stop_fixed",
        "buffer_stop_friction",
        "wheel_stop",
        "fouling_point_marker",
        "point_machine",
        "hand_lever",
        "rail_lubricator",
        "point_heating_cabinet",
        "section_insulator",
        "tension_weight",
        "signalling_cabinet",
    },
    "platform": {
        "platform_shelter",
        "platform_shelter_large",
        "platform_canopy",
        "bench",
        "bench_with_back",
        "litter_bin",
        "platform_lamp",
        "platform_lamp_double",
        "station_clock",
        "information_display",
        "ticket_machine",
        "timetable_case",
        "tactile_strip",
        "railing",
        "platform_steps",
        "platform_ramp",
    },
    "street": {
        "street_lamp",
        "street_lamp_double",
        "bollard",
        "fence_panel",
        "fence_gate",
        "noise_barrier_panel",
        "noise_barrier_door",
        "guard_rail",
        "bridge_screen",
        "sand_box",
    },
    "vegetation": {"tree_spruce", "tree_lime", "tree_birch"},
}
EQUIPMENT = set().union(*GROUPS.values())
CZECH = {
    "cz_buffer_stop",
    "cz_fouling_marker",
    "cz_platform_shelter",
    "cz_tactile_strip",
    "cz_platform_railing",
    "cz_lighting_column",
}


def text_of(name: str) -> str:
    folder = PACK if name.startswith("cz_") else BUILTIN
    return (folder / f"{name}.yaml").read_bytes().decode("utf-8")


def load(name: str) -> Item:
    return load_item(text_of(name), source=name)


def extremes(item: Item) -> Iterator[dict[str, float]]:
    """The defaults, each limit alone at either end, then all of them low and all of them high."""
    ranged = {p.name: p.limits for p in item.parameters if p.limits is not None}
    yield {}
    for name, bounds in ranged.items():
        for value in bounds:
            yield {name: value}
    for end in (0, 1):
        yield {name: bounds[end] for name, bounds in ranged.items()}


@pytest.mark.parametrize("name", sorted(EQUIPMENT | CZECH))
def test_an_item_is_closed_light_and_drawn_in_known_materials_at_every_limit(name):
    item = load(name)
    names = [entry["name"] for entry in json.loads(PALETTE.read_bytes())["materials"]]
    known = {name.removeprefix(PREFIX) for name in names if name.startswith(PREFIX)}
    for values in extremes(item):
        mesh = item_mesh(item.resolve(values))
        assert_closed(mesh)
        assert volume(mesh.positions, mesh.triangles) > 0.0, values
        assert len(mesh.triangles) < MAX_TRIANGLES, (values, len(mesh.triangles))
        assert set(mesh.materials) <= known, set(mesh.materials) - known


@pytest.mark.parametrize("name", sorted(EQUIPMENT | CZECH))
def test_an_item_says_what_it_is_in_ifc_and_how_the_library_finds_it(name):
    item = load(name)
    assert item.ifc_class is not None and schema_table.is_product_class(item.ifc_class)
    if item.ifc_predefined_type is not None:
        assert item.ifc_predefined_type in schema_table.predefined_types(item.ifc_class)
    group = item.library.group
    assert name.startswith("cz_") or name in GROUPS[group]
    assert group in GROUPS and len(item.library.words) >= 3
    assert any(not word.isascii() for word in item.library.words), "no Czech word with its diacritics"
    assert "\r" not in text_of(name)
    for parameter in item.parameters:
        assert parameter.is_text or parameter.limits is not None, parameter.name


@pytest.mark.parametrize("name", sorted(EQUIPMENT - {"fouling_point_marker", "section_insulator"}))
def test_an_items_foot_is_at_its_origin_or_below(name):
    """Nothing floats: the lowest point is at or under the height the item is placed at, except the canopy's
    and the strip's, which stand on a platform's top."""
    item = load(name)
    low = float(item_mesh(item.resolve()).positions[:, 2].min())
    assert low == pytest.approx(0.5) if name == "tactile_strip" else low <= 1e-9


def test_the_shelter_set_stands_its_bin_and_timetable_clear_of_the_shelter():
    texts = {name: load_any(text_of(name), source=name) for name in EQUIPMENT}
    assembly = load_any(text_of("stop_shelter_set"), source="set")
    assert isinstance(assembly, Assembly)
    parts = flatten(assembly, {}, lambda _kind, ref: (texts[ref].sha256, texts[ref]))
    spans = []
    for part in parts:
        found = next(item for item in texts.values() if item.sha256 == part.item_hash)
        mesh = item_mesh(found.resolve(dict(part.parameters)))
        at = np.asarray(part.local_transform).reshape(4, 4)
        x = (mesh.positions @ at[:3, :3].T + at[:3, 3])[:, 0]
        spans.append((float(x.min()), float(x.max())))
    spans.sort()
    assert len(spans) == 3
    assert all(b[0] - a[1] > 0.1 for a, b in zip(spans, spans[1:], strict=False)), spans


# --- limits and the library member --------------------------------------------------------------------------

BOX = "box: {size: [length, 1 m, 1 m]}"


def _probe(extra: str) -> Item:
    return load_item(item_text(BOX, f"parameters: {{length: 2 m}}\n{extra}"), source="probe.yaml")


def test_a_value_outside_its_limits_is_refused_with_the_bounds():
    """Mutant: a check that compares only the upper bound lets 0.5 m through."""
    item = _probe("limits: {length: [1 m, 300 cm]}\n")
    assert item.resolve({"length": 3.0}).parameters == (("length", 3.0),)
    for value in (0.5, 3.1):
        with pytest.raises(PlacementError) as caught:
            item.resolve({"length": value})
        assert caught.value.key == errors.PARAMETER
        args = caught.value.args_map
        assert (args["minimum"], args["maximum"], args["parameter"]) == (1.0, 3.0, "length")


@pytest.mark.parametrize(
    ("limits", "key"),
    [
        ("{length: [3 m, 4 m]}", errors.PARAMETER),  # the default lies outside
        ("{length: [4 m, 1 m]}", errors.PARAMETER),
        ("{length: [1, 4]}", errors.PARAMETER),  # no unit
        ("{length: [1 deg, 4 m]}", errors.PARAMETER),
        ("{width: [1 m, 4 m]}", errors.UNKNOWN_PARAMETER),
        ("{length: [1 m]}", errors.DEFINITION),
    ],
)
def test_a_bad_limit_is_refused_when_the_item_loads(limits, key):
    with pytest.raises(PlacementError) as caught:
        _probe(f"limits: {limits}\n")
    assert caught.value.key == key
    assert caught.value.args_map["line"]


def test_an_item_without_the_new_members_has_no_group_and_no_limits():
    item = _probe("")
    assert item.library.group == "" and item.library.words == ()
    assert item.parameters[0].limits is None
    assert item.resolve({"length": 1e6}).parameters == (("length", 1e6),)


async def test_the_catalogue_lists_groups_words_views_and_limits():
    session = await new_project()
    entries = {item["name"]: item for item in (await ok(session, "catalogue.list"))["entries"]}
    assert EQUIPMENT <= set(entries)
    shelter = entries["platform_shelter"]
    assert shelter["group"] == "platform" and "přístřešek" in shelter["words"]
    assert tuple(shelter["view"]) == load("platform_shelter").library.view
    limits = {item["name"]: item["limits"] for item in shelter["parameters"]}
    assert tuple(limits["length"]) == (3.0, 6.0)
    assert entries["stop_shelter_set"]["group"] == "platform"
    assert entries["signal_post"]["group"] == ""
    assert entries["signal_post"]["parameters"][0]["limits"] is None


async def test_the_first_catalogue_list_parses_the_items_off_the_event_loop(monkeypatch):
    session = await new_project()
    threads: list[threading.Thread] = []
    builtin = placement_catalogue.builtin
    monkeypatch.setattr(
        placement_catalogue, "builtin", lambda: threads.append(threading.current_thread()) or builtin()
    )
    await ok(session, "catalogue.list", {})
    assert threads[0] is not threading.main_thread()

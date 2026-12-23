"""T-281, contracts 1 to 3 and 5 and criteria 1 and 3: the signs and the light signals of the starter
catalogue and of the Czech railway pack, and the aspects an item declares.

Every one loads, is closed, stays under 2 500 triangles with each aspect it can show, draws only named
materials and has its IFC class and its search words; every value of the pack has its source. A signal's
aspect is data of its definition: the lamps it lights are the parts it names, and an aspect it lacks is
refused."""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path

import pytest

from coypu_design.placement import errors
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.item import Item, ResolvedItem, load_item
from coypu_design.placement.primitives import item_mesh, volume
from coypu_params import load as load_definition
from fixtures.synthetic.placement import ok, refused
from fixtures.synthetic.systems import new_project
from test_item_primitives import assert_closed

CATALOGUE = Path(str(resources.files("coypu_design.placement").joinpath("catalogue")))
PACK = Path(str(resources.files("coypu_design").joinpath("packs", "cz_rail", "items")))
MATERIALS = json.loads((Path(__file__).parents[2] / "shared" / "materials.json").read_text(encoding="utf-8"))
GENERIC = (
    "distant_signal",
    "gradient_board",
    "kilometre_board",
    "main_signal_five_lamps",
    "main_signal_three_lamps",
    "main_signal_two_lamps",
    "no_entry_board",
    "platform_number_board",
    "power_off_board",
    "power_on_board",
    "shunting_signal",
    "speed_board",
    "speed_warning_board",
    "station_name_board",
    "stop_board",
    "stop_post",
    "whistle_board",
)
OTHERS = (
    "cz_buffer_stop",
    "cz_contact_wire",
    "cz_crossing_",
    "cz_lighting_column",
    "cz_ocl_",
    "cz_platform_canopy",
    "cz_platform_railing",
    "cz_platform_shelter",
    "cz_platform_slab",
    "cz_tactile_strip",
)
CZECH = tuple(sorted(p.stem for p in PACK.glob("*.yaml") if not p.stem.startswith(OTHERS)))
MAX_TRIANGLES = 2500


def text_of(name: str) -> str:
    folder = PACK if name.startswith("cz_") else CATALOGUE
    return (folder / f"{name}.yaml").read_bytes().decode("utf-8")


def item(name: str) -> Item:
    return load_item(text_of(name), source=f"{name}.yaml")


def lit(resolved: ResolvedItem) -> list[tuple[str, float]]:
    """The lamps that glow, each with its height, from the top down."""
    lamps = [
        (p.material, round(float(p.transform[11]), 6))
        for p in resolved.primitives
        if p.material.startswith("lamp_") and p.material != "lamp_off"
    ]
    return sorted(lamps, key=lambda lamp: -lamp[1])


def states(name: str) -> list[dict[str, str]]:
    aspects = item(name).aspects
    return [{}] if aspects is None else [{aspects.parameter: state} for state in aspects.states]


# --- criterion 1: every item ----------------------------------------------------------------------------


def test_the_pack_holds_the_railway_set_of_the_contract():
    assert len(CZECH) == 53
    assert {
        "cz_speed_board",
        "cz_speed_warning_board",
        "cz_temporary_speed_start",
        "cz_km_post",
        "cz_gradient_board",
        "cz_distance_board_main",
        "cz_trapezoid_board",
        "cz_whistle_post",
        "cz_shunting_limit",
        "cz_fouling_point_marker",
        "cz_platform_end_board",
        "cz_ohl_lower",
        "cz_etcs_end_board",
        "cz_signal_main_mast",
        "cz_signal_distant_mast",
        "cz_signal_repeater_mast",
        "cz_signal_shunting_dwarf",
        "cz_signal_crossing_driver",
        "cz_station_name_board",
        "cz_station_name_board_old",
        "cz_track_number",
        "cz_exit_sign",
        "cz_stop_post",
    } <= set(CZECH)


@pytest.mark.parametrize("name", GENERIC + CZECH)
def test_every_sign_and_signal_is_closed_light_and_drawn_in_named_materials(name):
    loaded = item(name)
    assert loaded.name == name
    assert loaded.ifc_class in ("IfcSign", "IfcSignal") and loaded.ifc_predefined_type
    assert loaded.keywords, "the library finds it by its other names"
    known = {entry["name"].removeprefix("ObjectMaterial_") for entry in MATERIALS["materials"]}
    for parameters in states(name):
        mesh = item_mesh(loaded.resolve(parameters))
        assert_closed(mesh)
        assert volume(mesh.positions, mesh.triangles) > 0.0
        assert len(mesh.triangles) < MAX_TRIANGLES, (name, parameters, len(mesh.triangles))
        assert set(mesh.materials) <= known, set(mesh.materials) - known
        # a `sign_*` face takes the client's own label over the letters
        assert not [material for material in mesh.materials if material.startswith("sign_")]


@pytest.mark.parametrize("name", CZECH)
def test_every_value_of_the_pack_has_a_source_or_is_typical(name):
    data = load_definition(text_of(name), source=name).data
    sources = data["sources"]
    missing = [key for key in data["parameters"] if f"parameters/{key}" not in sources]
    assert not missing
    assert "geometry" in sources, "the look of the face"
    for key, entry in sources.items():
        assert entry.get("typical") is True or entry.get("ref"), key


@pytest.mark.parametrize(
    "name", [n for n in GENERIC + CZECH if "text" in {p.name for p in item(n).parameters}]
)
def test_the_faces_that_carry_a_text_carry_the_one_they_are_given(name):
    values = [p.value for p in item(name).resolve({"text": "7"}).primitives if p.kind == "text"]
    assert "7" in values


# --- the faces ------------------------------------------------------------------------------------------


def _letters(name: str, **parameters: float | str):
    """The letters of `text` alone, as a mesh, with the item's values."""
    resolved = item(name).resolve(parameters)
    values = dict(resolved.parameters)
    texts = [p for p in resolved.primitives if p.kind == "text" and p.value == values["text"]]
    alone = ResolvedItem(resolved.item, resolved.parameters, tuple(texts), {})
    return item_mesh(alone).positions, values


@pytest.mark.parametrize("name", ["station_name_board", "cz_station_name_board", "cz_station_name_board_old"])
@pytest.mark.parametrize("text", ["Ústí", "Žďár nad Sázavou", "Příšerně žluťoučký kůň úpěl ďábelské ó"])
def test_a_name_with_czech_letters_fits_its_boards_width_and_height(name, text):
    """Criterion 3. A short name keeps its width; a long one is narrowed to the board less its margins."""
    positions, values = _letters(name, text=text)
    width = positions[:, 1].max() - positions[:, 1].min()
    room = values["board_width"] - 2.0 * values["side_margin"]
    assert width <= room + 1e-9
    assert (width == pytest.approx(room, abs=0.02)) == (len(text) > 10)
    assert positions[:, 2].min() >= values["board_bottom"] - 1e-9
    assert positions[:, 2].max() <= values["board_bottom"] + values["board_height"] + 1e-9


def test_a_gradient_boards_arrow_turns_with_its_direction():
    """The apex of the white arrow is at its top for a rise and at its bottom for a fall."""
    for name in ("gradient_board", "cz_gradient_board"):
        for direction in (1, -1):
            resolved = item(name).resolve({"direction": direction})
            (arrow,) = [p for p in resolved.primitives if len(p.profile) == 5]
            apex = next(z for y, z in arrow.profile if y == 0.0)
            assert apex * direction == max(abs(z) for _y, z in arrow.profile)


def test_a_distance_board_shows_as_many_marks_as_it_is_told():
    """The marks it does not show are painted as the field."""
    for name, mark, words in (
        ("cz_distance_board_main", "retro_white", ("one", "two", "three")),
        ("cz_distance_board_distant", "paint_black", ("one", "two", "three", "four")),
    ):
        loaded = item(name)
        parts = [shape.part for shape in loaded.shapes]
        for count, word in enumerate(words, start=1):
            shown = loaded.resolve({"marks": word}).primitives
            assert (
                sum(1 for part, p in zip(parts, shown, strict=True) if part and p.material == mark) == count
            )


# --- contract 5: the aspects ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "aspect", "lamps"),
    [
        ("main_signal_two_lamps", "clear", ["lamp_green"]),
        ("main_signal_three_lamps", "caution", ["lamp_yellow"]),
        ("main_signal_five_lamps", "slow_clear", ["lamp_green", "lamp_yellow"]),
        ("cz_signal_main_mast", "stop", ["lamp_red"]),
        ("cz_signal_main_mast", "speed_40_caution", ["lamp_yellow", "lamp_yellow"]),
        ("cz_signal_main_mast", "off", []),
        ("cz_signal_repeater_mast", "clear", ["lamp_green", "lamp_white"]),
        ("cz_signal_shunting_dwarf", "shunting_stop", ["lamp_blue"]),
        ("cz_signal_crossing_driver", "crossing_closed", ["lamp_white", "lamp_yellow", "lamp_yellow"]),
    ],
)
def test_an_aspect_lights_the_lamps_it_names_from_the_top_down(name, aspect, lamps):
    """Mutant: an aspect that is not applied leaves every lamp dark."""
    assert [material for material, _height in lit(item(name).resolve({"aspect": aspect}))] == lamps


def test_the_lamps_of_an_entry_signal_stand_in_their_order():
    """Yellow, green, red, white, yellow from the top, 0.28 m apart, the lowest over 3 m above the rail."""
    loaded = item("cz_signal_main_mast")
    heights = {
        shape.part: float(p.transform[11])
        for shape, p in zip(loaded.shapes, loaded.resolve().primitives, strict=True)
        if shape.part
    }
    assert sorted(heights, key=lambda part: -heights[part]) == [
        "yellow_top",
        "green",
        "red",
        "white",
        "yellow_low",
    ]
    assert heights["yellow_top"] - heights["yellow_low"] == pytest.approx(4 * 0.28, abs=1e-9)
    assert heights["yellow_low"] > 3.0


SIGNAL = """schema: coypu/item/1
name: lamp
kind: equipment
modes: [heavy_rail]
parameters:
  size: 0.2 m
  aspect: {text: "stop", max_length: 20}
geometry:
  - box: {size: [size, size, size]}
    part: lens
    material: lamp_off
aspects:
  parameter: aspect
  states:
    stop: {lens: lamp_red}
    off: {}
anchoring: lrs
height_ref: top_of_rail
follows: level
licence: CC0-1.0
attribution: COYPU Builder project
"""


def test_an_aspect_the_item_lacks_is_refused_with_the_ones_it_has():
    lamp = load_item(SIGNAL, source="lamp.yaml")
    assert [p.material for p in lamp.resolve().primitives] == ["lamp_red"]
    assert [p.material for p in lamp.resolve({"aspect": "off"}).primitives] == ["lamp_off"]
    with pytest.raises(PlacementError) as caught:
        lamp.resolve({"aspect": "clear"})
    assert caught.value.key == errors.ASPECT
    assert caught.value.args_map["known"] == "stop, off"


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("parameter: aspect", "parameter: size"),
        ("parameter: aspect", "parameter: missing"),
        ("{lens: lamp_red}", "{lans: lamp_red}"),
        ('{text: "stop"', '{text: "clear"'),
    ],
)
def test_aspects_that_name_nothing_are_refused_when_the_item_loads(old, new):
    assert SIGNAL.count(old) == 1
    with pytest.raises(PlacementError) as caught:
        load_item(SIGNAL.replace(old, new), source="lamp.yaml")
    assert caught.value.key == errors.ASPECT


# --- the wire -------------------------------------------------------------------------------------------


async def test_the_library_lists_the_groups_the_search_words_and_the_choices():
    session = await new_project()
    entries = {entry["name"]: entry for entry in (await ok(session, "catalogue.list"))["entries"]}
    assert {
        name: entries[name]["group"] for name in ("speed_board", "main_signal_two_lamps", "contact_wire")
    } == {
        "speed_board": "signs",
        "main_signal_two_lamps": "signals",
        "contact_wire": "",
    }
    assert "rychlostník" in entries["speed_board"]["keywords"]
    parameters = {p["name"]: p for p in entries["main_signal_two_lamps"]["parameters"]}
    assert parameters["aspect"]["choices"] == ("stop", "clear", "off")
    assert parameters["label"]["choices"] == ()


async def test_a_placed_signals_aspect_is_a_text_parameter_and_changes_its_mesh():
    session = await new_project()
    placement = {"kind": "world", "e": 10.0, "n": 20.0, "h": 200.0, "yaw": 0.0}
    text = SIGNAL.replace("anchoring: lrs", "anchoring: world").replace("top_of_rail", "absolute")
    await ok(session, "catalogue.import", {"text": text})
    placed = await ok(session, "object.place", {"ref": "lamp", "placement": placement})
    before = (await ok(session, "object.get", {"id": placed["object_id"]}))["mesh_keys"]
    await ok(session, "object.set", {"id": placed["object_id"], "parameters": {"aspect": "off"}})
    after = (await ok(session, "object.get", {"id": placed["object_id"]}))["mesh_keys"]
    assert before != after
    mesh = await ok(session, "object.mesh", {"key": after[0]})
    assert mesh["materials"] == ("lamp_off",)
    error = await refused(
        session, "object.set", {"id": placed["object_id"], "parameters": {"aspect": "blue"}}
    )
    assert error.key == errors.ASPECT

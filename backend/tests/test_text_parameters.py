"""T-273, contract 2: a text parameter of an item. A placement overrides it like a number; it names another
mesh; it goes through an assembly, the wire, an undo and the project file; and a value of the wrong kind, a
text that is too long and a name the item lacks are refused with their keys."""

from __future__ import annotations

import pytest

from coypu_design.placement import assembly_text, errors
from coypu_design.placement.assembly import flatten_full, load_assembly
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.item import Item, load_item
from coypu_design.placement.primitives import item_mesh
from coypu_document import placement_rows
from coypu_server.placement_cache import local_bounds, mesh_arrays, mesh_key
from fixtures.synthetic.placement import bend_session, ok, refused, saved

BOARD = """schema: coypu/item/1
name: name_board
kind: furniture
modes: [heavy_rail]
parameters:
  letter_height: 0.2 m
  station_name: {text: "Praha", max_length: 12}
  board_width: 8 * letter_height
geometry:
  - plate:
      outline: {rectangle: {width: board_width, height: 2 * letter_height}}
      thickness: 20 mm
      corner: 30 mm
    material: paint_blue
  - text:
      value: station_name
      height: letter_height
      depth: 4 mm
      max_width: 0.9 * board_width
    translation: [0, 0, -0.5 * letter_height]
    material: paint_white
anchoring: world
height_ref: ground
follows: level
licence: CC0-1.0
attribution: COYPU Builder project
"""
PAIR = """schema: coypu/assembly/1
name: board_pair
parameters:
  place: {text: "Kolín"}
parts:
  - name: near
    item: name_board
    parameters: {station_name: place}
  - name: far
    item: name_board
    parameters: {station_name: {text: "Brno"}, letter_height: 0.1 m}
licence: CC0-1.0
attribution: COYPU Builder project
"""
HERE = {"kind": "world", "e": 1.0, "n": 2.0, "h": 3.0}


def _board() -> Item:
    return load_item(BOARD, source="board.yaml")


def _pair(text: str = PAIR):
    board = _board()
    return flatten_full(
        load_assembly(text, source="pair.yaml"), {}, lambda _kind, _ref: (board.sha256, board)
    )


def test_a_text_overrides_its_default_and_drives_the_letters():
    board = _board()
    assert board.defaults()["station_name"] == "Praha"
    short = board.resolve()
    long = board.resolve({"station_name": "Neratovice", "letter_height": 0.3})
    assert dict(short.parameters) == {"board_width": 1.6, "letter_height": 0.2, "station_name": "Praha"}
    assert dict(long.parameters)["station_name"] == "Neratovice"
    assert long.primitives[1].value == "Neratovice"
    assert len(item_mesh(long).triangles) > len(item_mesh(short).triangles)


def test_an_empty_text_draws_no_letters():
    mesh = item_mesh(_board().resolve({"station_name": ""}))
    assert mesh.materials == ("paint_blue",)


def test_a_text_names_the_mesh_and_a_number_keeps_the_key_it_had():
    board = _board()
    praha, brno = (board.resolve({"station_name": name}).parameters for name in ("Praha", "Brno"))
    assert mesh_key(board.sha256, praha) != mesh_key(board.sha256, brno)
    # The key of numbers only is the one a project has always had for them.
    assert mesh_key("a" * 64, (("height", 5.0),)) == (
        "309b5ef4b2297dc64bc4122895a8f611021e01738b6bf86cd12b916e37bf170f"
    )


def test_the_bounds_hold_the_mesh():
    """The boxes the checks read hold every vertex of the board and of its letters."""
    board = _board()
    parameters = board.resolve({"station_name": "Žďár"}).parameters
    boxes = local_bounds(board, parameters)
    positions = mesh_arrays(board, parameters).positions
    assert len(boxes) == 2
    low = [min(box.lo[axis] for box in boxes) for axis in (1, 2)]
    high = [max(box.hi[axis] for box in boxes) for axis in (1, 2)]
    assert positions[:, 1].min() == pytest.approx(low[0], abs=1e-6)
    assert positions[:, 1].max() == pytest.approx(high[0], abs=1e-6)


@pytest.mark.parametrize(
    ("overrides", "key"),
    [
        ({"station_name": 5.0}, errors.PARAMETER),
        ({"station_name": "a" * 13}, errors.PARAMETER),
        ({"letter_height": "Praha"}, errors.PARAMETER),
        ({"town": "Praha"}, errors.UNKNOWN_PARAMETER),
        ({"station_name": "東京"}, errors.GLYPH),
    ],
)
def test_a_wrong_value_is_refused_with_its_key(overrides, key):
    with pytest.raises(PlacementError) as caught:
        _board().resolve(overrides)
    assert caught.value.key == key


@pytest.mark.parametrize(
    ("old", "new", "key"),
    [
        ("max_length: 12", "max_length: 3", errors.PARAMETER),  # the default is longer than it may be
        ("max_length: 12", "max_length: 201", errors.DEFINITION),
        ("8 * letter_height", "8 * station_name", errors.PARAMETER),  # a text is not a quantity
        ("height: letter_height", "height: station_name", errors.EXPRESSION),
    ],
)
def test_a_wrong_definition_is_refused_with_its_key(old, new, key):
    assert old in BOARD
    with pytest.raises(PlacementError) as caught:
        load_item(BOARD.replace(old, new), source="board.yaml")
    assert caught.value.key == key


def test_an_assembly_passes_its_own_text_and_a_literal_one():
    near, far = (dict(instance.parameters) for instance in _pair().instances)
    assert (near["station_name"], near["letter_height"]) == ("Kolín", 0.2)
    assert (far["station_name"], far["letter_height"]) == ("Brno", 0.1)


@pytest.mark.parametrize(
    "wrong", ["{letter_height: place}", '{letter_height: {text: "A"}}', "{station_name: 3}"]
)
def test_an_assembly_that_mixes_a_text_and_a_number_is_refused(wrong):
    with pytest.raises(PlacementError) as caught:
        _pair(PAIR.replace("{station_name: place}", wrong))
    assert caught.value.key == errors.PARAMETER


def test_the_assembly_editor_shows_a_text_in_quotes_and_writes_it_back():
    parsed = assembly_text.parse(PAIR)
    assert parsed.parameters == (("place", '"Kolín"'),)
    assert parsed.parts[0].parameters == (("station_name", "place"),)
    assert dict(parsed.parts[1].parameters)["station_name"] == '"Brno"'
    edited = assembly_text.edit_text(PAIR, assembly_text.SetParameter("near", "station_name", '"Tábor"'))
    edited = assembly_text.edit_text(edited, assembly_text.SetParameter("far", "station_name", '"Písek"'))
    edited = assembly_text.edit_text(edited, assembly_text.SetParameter("", "place", '"Most 2"'))
    again = assembly_text.parse(edited)
    assert again.parameters == (("place", '"Most 2"'),)
    assert [dict(i.parameters)["station_name"] for i in _pair(edited).instances] == ["Tábor", "Písek"]


def test_an_object_rows_text_parameter_survives_the_row():
    text = placement_rows.object_text(
        placement_rows.ObjectRecord(
            guid="g",
            ref="r",
            ref_kind="item",
            name="n",
            placement=placement_rows.WorldAnchor(1.0, 2.0, 3.0, 0.0),
            parameters=(("letter_height", 0.3), ("station_name", "Žďár")),
        )
    )
    assert placement_rows.object_of(text).parameters == (("letter_height", 0.3), ("station_name", "Žďár"))


async def test_a_placed_text_goes_over_the_wire_undoes_and_reopens(tmp_path):
    session, _design = await bend_session()
    path = tmp_path / "texts.coypub"
    await ok(session, "project.save", {"path": str(path)})
    await ok(session, "catalogue.import", {"text": BOARD})
    entries = (await ok(session, "catalogue.list", {}))["entries"]
    shown = next(e for e in entries if e["name"] == "name_board")["parameters"]
    text = next(p for p in shown if p["name"] == "station_name")
    assert (text["dimension"], text["text"], text["max_length"]) == ("text", "Praha", 12)

    placed = await ok(
        session,
        "object.place",
        {"ref": "name_board", "placement": HERE, "parameters": {"station_name": "Kolín"}},
    )
    object_id = placed["object_id"]
    before = await saved(session, path)
    await ok(session, "object.set", {"id": object_id, "parameters": {"station_name": "Brno"}})
    after = await saved(session, path)
    await ok(session, "history.undo")
    assert await saved(session, path) == before
    await ok(session, "history.redo")
    assert await saved(session, path) == after

    reopened, _other = await bend_session()
    await ok(reopened, "project.open", {"path": str(path)})
    held = (await ok(reopened, "object.get", {"id": object_id}))["object"]
    assert held["parameters"] == {"station_name": "Brno"}

    for wrong, key in (
        ({"town": "Brno"}, errors.UNKNOWN_PARAMETER),
        ({"station_name": 5.0}, errors.PARAMETER),
    ):
        refusal = await refused(session, "object.set", {"id": object_id, "parameters": wrong})
        assert refusal.key == key

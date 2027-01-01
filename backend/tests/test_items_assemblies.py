"""T-191, criterion 2: items and assemblies. Each primitive's volume and bounds against its closed form;
`flatten` puts each attach point exactly on its parent's point (1e-12); cycles, unknown points, missing parts
and hostile files (2 MiB, an alias bomb, 1000 parts) are refused with their keys; the starter catalogue loads,
is CC0-1.0 and closed. Also the mutant 'the attach-point transform order swapped'."""

from __future__ import annotations

import math
from dataclasses import replace
from importlib import resources

import numpy as np
import pytest

from coypu_design.placement import errors
from coypu_design.placement.assembly import Assembly, flatten, flatten_full, load_any, load_assembly
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.item import Item, load_item
from coypu_design.placement.pose import as_matrix, rotation
from coypu_design.placement.primitives import item_mesh, volume
from fixtures.synthetic.closed_mesh import open_edges
from test_equipment_catalogue import EQUIPMENT
from test_sign_items import GENERIC

HEADER = "licence: CC0-1.0\nattribution: COYPU Builder project\n"


def _item(name: str, geometry: str, extra: str = "", anchoring: str = "lrs") -> str:
    return (
        "schema: coypu/item/1\n"
        f"name: {name}\n"
        "kind: equipment\n"
        "modes: [heavy_rail]\n"
        f"{extra}"
        f"geometry:\n{geometry}"
        f"anchoring: {anchoring}\n"
        "height_ref: top_of_rail\n"
        "follows: level\n" + HEADER
    )


def _mesh(text: str, **parameters: float):
    item = load_item(text, source="test.yaml")
    mesh = item_mesh(item.resolve(parameters))
    return mesh, volume(mesh.positions, mesh.triangles)


def _bounds(mesh) -> tuple[np.ndarray, np.ndarray]:
    return mesh.positions.min(axis=0), mesh.positions.max(axis=0)


# --- primitives ---------------------------------------------------------------------------------------------


def test_a_box_has_its_volume_and_bounds():
    mesh, vol = _mesh(_item("b", "  - box:\n      size: [2 m, 3 m, 4 m]\n"))
    low, high = _bounds(mesh)
    assert vol == pytest.approx(2.0 * 3.0 * 4.0, abs=1e-12)
    assert low == pytest.approx([-1.0, -1.5, 0.0], abs=1e-12)
    assert high == pytest.approx([1.0, 1.5, 4.0], abs=1e-12)


@pytest.mark.parametrize("segments", [3, 8, 16, 256])
def test_a_cylinder_is_the_prism_of_its_segments(segments):
    """Volume `n/2 · r² · sin(2π/n) · h`; the first vertex is at angle 0, so its x reaches r."""
    text = _item("c", f"  - cylinder:\n      radius: 0.5 m\n      height: 2 m\n      segments: {segments}\n")
    mesh, vol = _mesh(text)
    expected = segments / 2.0 * 0.25 * math.sin(2.0 * math.pi / segments) * 2.0
    assert vol == pytest.approx(expected, rel=1e-12)
    low, high = _bounds(mesh)
    assert high[0] == pytest.approx(0.5, abs=1e-12)
    assert low[2] == pytest.approx(0.0, abs=1e-12) and high[2] == pytest.approx(2.0, abs=1e-12)
    radii = np.hypot(mesh.positions[:, 0], mesh.positions[:, 1])
    assert np.max(np.abs(radii[radii > 1e-9] - 0.5)) <= 1e-12


def test_an_extrusion_is_its_profile_area_times_its_length():
    """An L-shaped profile (area 3 m²) extruded 5 m along +x from 0."""
    profile = "[[0, 0], [2, 0], [2, 1], [1, 1], [1, 2], [0, 2]]"
    mesh, vol = _mesh(_item("e", f"  - extrusion:\n      profile: {profile}\n      length: 5 m\n"))
    assert vol == pytest.approx(3.0 * 5.0, abs=1e-12)
    low, high = _bounds(mesh)
    assert low == pytest.approx([0.0, 0.0, 0.0], abs=1e-12)
    assert high == pytest.approx([5.0, 2.0, 2.0], abs=1e-12)


def test_a_sweep_along_a_bent_path_is_its_area_times_the_path_length():
    """A square 0.2 m profile centred on an L-shaped path of 3 m + 4 m, mitred at the corner."""
    profile = "[[-0.1, -0.1], [0.1, -0.1], [0.1, 0.1], [-0.1, 0.1]]"
    path = "[[0, 0, 0], [3, 0, 0], [3, 4, 0]]"
    mesh, vol = _mesh(_item("s", f"  - sweep:\n      profile: {profile}\n      path: {path}\n"))
    assert vol == pytest.approx(0.04 * 7.0, rel=1e-12)
    low, high = _bounds(mesh)
    assert low == pytest.approx([-0.0, -0.1, -0.1], abs=1e-12)
    assert high == pytest.approx([3.1, 4.0, 0.1], abs=1e-12)


def test_a_primitive_takes_its_translation_and_rotation():
    """A 2 x 1 x 1 box turned 90° about z and moved by (10, 20, 30): its x and y extents swap."""
    geometry = (
        "  - box:\n      size: [2 m, 1 m, 1 m]\n    translation: [10, 20, 30]\n    rotation: [0, 0, 90]\n"
    )
    mesh, vol = _mesh(_item("t", geometry))
    low, high = _bounds(mesh)
    assert vol == pytest.approx(2.0, abs=1e-12)
    assert low == pytest.approx([9.5, 19.0, 30.0], abs=1e-12)
    assert high == pytest.approx([10.5, 21.0, 31.0], abs=1e-12)


def test_triangles_are_wound_clockwise_from_outside():
    """Godot's front face: the normal of each triangle, by its winding, points against the outward normal."""
    mesh, _ = _mesh(_item("w", "  - box:\n      size: [1 m, 1 m, 1 m]\n"))
    tri = mesh.positions[mesh.triangles]
    winding = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    outward = mesh.normals[mesh.triangles[:, 0]]
    assert np.all(np.einsum("ij,ij->i", winding, outward) < 0.0)


def test_parameters_drive_the_geometry_and_take_units():
    text = _item("p", "  - box:\n      size: [w, w, h]\n", extra="parameters:\n  w: 50 cm\n  h: 2 * w\n")
    _mesh_default, vol_default = _mesh(text)
    assert vol_default == pytest.approx(0.5 * 0.5 * 1.0, abs=1e-12)
    _mesh_set, vol_set = _mesh(text, w=2.0)
    assert vol_set == pytest.approx(2.0 * 2.0 * 4.0, abs=1e-12)


@pytest.mark.parametrize(
    ("geometry", "key"),
    [
        ("  - box:\n      size: [0 m, 1 m, 1 m]\n", errors.PRIMITIVE_SIZE),
        ("  - box:\n      size: [-1 m, 1 m, 1 m]\n", errors.PRIMITIVE_SIZE),
        (
            "  - cylinder:\n      radius: 1 m\n      height: 1 m\n      segments: 257\n",
            errors.PRIMITIVE_SEGMENTS,
        ),
        (
            "  - cylinder:\n      radius: 1 m\n      height: 1 m\n      segments: 2\n",
            errors.PRIMITIVE_SEGMENTS,
        ),
        ("  - cylinder:\n      radius: 0 m\n      height: 1 m\n", errors.PRIMITIVE_SIZE),
    ],
)
def test_a_bad_primitive_is_refused_with_its_key(geometry, key):
    with pytest.raises(PlacementError) as caught:
        load_item(_item("bad", geometry), source="bad.yaml")
    assert caught.value.key == key


def test_a_parameter_that_makes_a_primitive_bad_is_refused_on_resolve():
    item = load_item(
        _item("p", "  - box:\n      size: [w, 1 m, 1 m]\n", extra="parameters:\n  w: 1 m\n"), source="p"
    )
    with pytest.raises(PlacementError) as caught:
        item.resolve({"w": -1.0})
    assert caught.value.key == errors.PRIMITIVE_SIZE
    with pytest.raises(PlacementError) as unknown:
        item.resolve({"q": 1.0})
    assert unknown.value.key == errors.UNKNOWN_PARAMETER


# --- assemblies ---------------------------------------------------------------------------------------------

POST = _item(
    "post",
    "  - cylinder:\n      radius: 0.1 m\n      height: 3 m\n",
    extra=(
        "attach_points:\n"
        "  socket:\n    translation: [0.5, 0, 2]\n    rotation: [0, 0, 45]\n"
        "  top:\n    translation: [0, 0, 3]\n"
    ),
)
PLATE = _item(
    "plate",
    "  - box:\n      size: [1 m, 0.5 m, 0.1 m]\n",
    extra="attach_points:\n  pin:\n    translation: [1, 2, 3]\n    rotation: [10, 20, 30]\n",
)


def _assembly(name: str, parts: str) -> str:
    return f"schema: coypu/assembly/1\nname: {name}\nparts:\n{parts}" + HEADER


PAIR = _assembly(
    "pair",
    "  - name: post\n    item: post\n"
    "  - name: plate\n    item: plate\n    attach:\n      to: post.socket\n      point: pin\n",
)


def _library(*texts: str):
    loaded = [load_any(text, source=f"{index}.yaml") for index, text in enumerate(texts)]
    by_name = {(("item" if isinstance(d, Item) else "assembly"), d.name): d for d in loaded}

    def resolve(kind: str, ref: str):
        found = by_name.get((kind, ref))
        if found is None:
            raise PlacementError(errors.MISSING_PART, f"no {kind} '{ref}'", ref=ref)
        return found.sha256, found

    return loaded, resolve


def test_flatten_puts_each_attach_point_on_its_parent_point():
    """`T_part = T_parent · P_parent_point · P_own⁻¹`: the plate's pin, rotated about three axes, lands
    exactly on the post's socket, rotated about z (1e-12). Kills the mutant that swaps the order."""
    (_post, _plate, pair), resolve = _library(POST, PLATE, PAIR)
    flat = flatten_full(pair, None, resolve)
    socket = as_matrix(flat.attach_points["post.socket"])
    pin = as_matrix(flat.attach_points["plate.pin"])
    assert np.max(np.abs(pin - socket)) <= 1e-12
    expected_socket = np.eye(4)
    expected_socket[:3, :3] = rotation(0.0, 0.0, math.radians(45.0))
    expected_socket[:3, 3] = [0.5, 0.0, 2.0]
    assert np.max(np.abs(socket - expected_socket)) <= 1e-12
    plate = next(instance for instance in flat.instances if instance.part == "plate")
    own = np.eye(4)
    own[:3, :3] = rotation(*(math.radians(a) for a in (10.0, 20.0, 30.0)))
    own[:3, 3] = [1.0, 2.0, 3.0]
    assert np.max(np.abs(as_matrix(plate.local_transform) @ own - expected_socket)) <= 1e-12
    assert flat.root.name == "post"


def test_the_starter_mast_assembly_stands_on_its_foundation():
    """The catalogue's mast assembly: each part's point is on its parent's (1e-12), the mast's base on the
    foundation's top, and the cantilever at the mast's bracket."""
    folder = resources.files("coypu_design.placement") / "catalogue"
    texts = [path.read_bytes().decode("utf-8") for path in folder.iterdir() if path.name.endswith(".yaml")]
    loaded, resolve = _library(*texts)
    assembly = next(d for d in loaded if d.name == "catenary_mast_assembly")
    flat = flatten_full(assembly, None, resolve)
    pairs = [
        ("mast.base", "foundation.top"),
        ("cantilever.root", "mast.bracket"),
        ("insulator_a.base", "cantilever.a"),
        ("insulator_b.base", "cantilever.b"),
    ]
    for own, parent in pairs:
        gap = as_matrix(flat.attach_points[own]) - as_matrix(flat.attach_points[parent])
        assert np.max(np.abs(gap)) <= 1e-12, (own, parent)
    assert as_matrix(flat.attach_points["mast.top"])[2, 3] == pytest.approx(7.4, abs=1e-12)  # 8 m from -0.6 m
    assert [instance.part for instance in flat.instances] == [
        "foundation",
        "mast",
        "cantilever",
        "insulator_a",
        "insulator_b",
    ]
    taller = flatten(assembly, {"mast_height": 10.0}, resolve)
    mast = next(instance for instance in taller if instance.part == "mast")
    assert dict(mast.parameters)["height"] == pytest.approx(10.0, abs=0.0)


def test_a_cycle_is_refused():
    a = _assembly("a", "  - name: p1\n    item: post\n  - name: p2\n    assembly: b\n")
    b = _assembly("b", "  - name: p3\n    assembly: a\n")
    (_, _, a_def, _), resolve = _library(POST, PLATE, a, b)
    with pytest.raises(PlacementError) as caught:
        flatten(a_def, None, resolve)
    assert caught.value.key == errors.CYCLE


def test_a_self_reference_is_refused():
    selfish = _assembly("selfish", "  - name: x\n    assembly: selfish\n")
    (definition,), resolve = _library(selfish)
    with pytest.raises(PlacementError) as caught:
        flatten(definition, None, resolve)
    assert caught.value.key == errors.CYCLE


ROOT = "  - name: post\n    item: post\n  - name: p\n    item: plate\n"


@pytest.mark.parametrize(
    ("parts", "key"),
    [
        (
            ROOT + "    attach: {to: post.nothing, point: pin}\n",
            errors.UNKNOWN_POINT,
        ),
        (
            ROOT + "    attach: {to: post.socket, point: nope}\n",
            errors.UNKNOWN_POINT,
        ),
        (
            ROOT + "    attach: {to: ghost.socket, point: pin}\n",
            errors.UNKNOWN_POINT,
        ),
        ("  - name: post\n    item: missing\n", errors.MISSING_PART),
    ],
)
def test_unknown_points_and_missing_parts_are_refused(parts, key):
    def flat() -> None:
        (_, _, definition), resolve = _library(POST, PLATE, _assembly("x", parts))
        flatten(definition, None, resolve)

    with pytest.raises(PlacementError) as caught:
        flat()
    assert caught.value.key == key


def test_a_root_that_attaches_and_a_duplicate_part_are_refused():
    rooted = _assembly("r", "  - name: post\n    item: post\n    attach: {to: post.top, point: top}\n")
    with pytest.raises(PlacementError) as caught:
        load_assembly(rooted, source="r")
    assert caught.value.key == errors.UNKNOWN_POINT
    twice = _assembly("t", "  - name: post\n    item: post\n  - name: post\n    item: post\n")
    with pytest.raises(PlacementError) as duplicate:
        load_assembly(twice, source="t")
    assert duplicate.value.key == errors.DUPLICATE_PART


def test_hostile_files_are_refused_with_keys():
    """A file over the 1 MiB cap (2 MiB), an alias bomb and an assembly of 1000 parts."""
    big = _item("big", "  - box:\n      size: [1 m, 1 m, 1 m]\n") + "#" + "x" * (2 * 1024 * 1024) + "\n"
    with pytest.raises(PlacementError) as large:
        load_any(big, source="big.yaml")
    assert large.value.key == errors.TOO_LARGE
    bomb = (
        "a: &a [x, x, x, x, x, x, x, x, x]\nb: &b [*a, *a, *a, *a, *a, *a, *a, *a, *a]\nc: [*b, *b, *b, *b]\n"
    )
    with pytest.raises(PlacementError) as alias:
        load_any(_item("bomb", "  - box:\n      size: [1 m, 1 m, 1 m]\n") + bomb, source="bomb.yaml")
    assert alias.value.key == errors.DEFINITION
    many = _assembly("many", "".join(f"  - name: p{i}\n    item: post\n" for i in range(1000)))
    with pytest.raises(PlacementError) as parts:
        load_any(many, source="many.yaml")
    assert parts.value.key == errors.TOO_MANY_PARTS


def test_a_wrong_schema_kind_is_refused():
    with pytest.raises(PlacementError) as caught:
        load_item(PAIR, source="pair")
    assert caught.value.key == errors.WRONG_KIND


# --- the starter catalogue ----------------------------------------------------------------------------------

STARTER = {
    "catenary_mast_h",
    "foundation_block",
    "cantilever_simple",
    "insulator_simple",
    "signal_post",
    "platform_edge_block",
    "catenary_mast_assembly",
    "catenary_messenger_wire",
    "tram_pole_assembly",
    "fence_panel",
    "bollard",
    "bench",
    "tree_simple",
    "trolleybus_pole",
    "tram_pole_bracket",
    "contact_wire",  # T-197: the items the example layout rules place
    "platform_section",
    "crossing_deck",
    "barrier_arm",
    # T-281: the generic signs and light signals (test_sign_items.py)
    *GENERIC,
    "cable_chamber",  # T-282: what cables start and end at
    "cable_marker_post",
    "feeding_cabinet",
    "crossing_deck_rubber",  # T-280: the whole level crossing's
    "crossing_deck_concrete",
    "crossing_deck_timber",
    "crossing_deck_asphalt",
    "crossing_infill",
    "crossing_ramp",
    "crossing_warning_cross",
    "crossing_warning_cross_multi",
    "crossing_light",
    "crossing_barrier_machine",
    "crossing_barrier_arm",
    "crossing_gate",
    "crossing_warning_sign",
    "crossing_warning_sign_barriers",
    "crossing_board_far",
    "crossing_board_middle",
    "crossing_board_near",
    "crossing_stop_line",
    "crossing_centre_line",
    "crossing_cabinet",
    "crossing_whistle_board",
    "stop_shelter_set",  # T-286, with the equipment `test_equipment_catalogue` names
    *EQUIPMENT,
}
SIGNS = {  # T-287: the street and tram signs, counterparts of the cz_street pack's
    "direction_board",
    "give_way_sign",
    "no_overtaking_sign",
    "one_way_sign",
    "parking_sign",
    "pedestrian_crossing_sign",
    "priority_road_sign",
    "speed_limit_sign",
    "stop_sign",
    "tram_gradient_sign",
    "tram_section_board",
    "tram_signal",
    "tram_signal_stop",
    "tram_speed_end_sign",
    "tram_speed_sign",
    "tram_speed_warning_sign",
    "tram_stop_name_board",
    "tram_stop_post",
    "tram_switch_signal",
    "tram_warning_sign",
}
MAX_SIGN_TRIANGLES = 2500


def test_the_starter_catalogue_is_complete_original_and_closed():
    """Contract item 7: the names, CC0-1.0 with the project's attribution, the anchoring of the world items,
    the mast's attach points, and every item's mesh closed with a positive volume."""
    folder = resources.files("coypu_design.placement") / "catalogue"
    texts = [path.read_bytes().decode("utf-8") for path in folder.iterdir() if path.name.endswith(".yaml")]
    assert all("\r" not in text for text in texts)
    loaded, _resolve = _library(*texts)
    assert {definition.name for definition in loaded} == STARTER | SIGNS
    for definition in loaded:
        assert definition.licence == "CC0-1.0"
        assert definition.attribution == "COYPU Builder project"
        if isinstance(definition, Item):
            mesh = item_mesh(definition.resolve())
            assert volume(mesh.positions, mesh.triangles) > 0.0, definition.name
    items = {definition.name: definition for definition in loaded if isinstance(definition, Item)}
    assert set(items["catenary_mast_h"].attach_points) >= {"base", "top", "bracket"}
    for name in ("fence_panel", "tree_simple", "bench", "bollard"):
        assert items[name].anchoring == "world"
    assert items["trolleybus_pole"].modes == ("trolleybus",)
    assert items["tram_pole_bracket"].modes == ("light_rail_tram",)


@pytest.mark.parametrize("name", sorted(SIGNS))
def test_every_sign_is_closed_light_and_has_an_ifc_class(name):
    """T-287, criterion 1. The boards that mirror are read on both sides, and every text at its longest."""
    text = (resources.files("coypu_design.placement") / "catalogue" / f"{name}.yaml").read_bytes().decode()
    item = load_item(text, source=name)
    assert item.ifc_class in ("IfcSign", "IfcSignal")
    mirrors = any(parameter.name == "side" for parameter in item.parameters)
    for values in ({}, {"side": -1.0}) if mirrors else ({},):
        mesh = item_mesh(item.resolve(values))
        assert len(mesh.triangles) < MAX_SIGN_TRIANGLES
        assert open_edges(mesh) == 0
        assert volume(mesh.positions, mesh.triangles) > 0.0


def test_open_edges_counts_the_edges_of_a_missing_face():
    text = _item("box", "  - box: {size: [1 m, 2 m, 3 m]}\n    material: concrete\n")
    mesh = item_mesh(load_item(text, source="test.yaml").resolve())
    assert open_edges(mesh) == 0
    assert open_edges(replace(mesh, triangles=mesh.triangles[1:])) == 3

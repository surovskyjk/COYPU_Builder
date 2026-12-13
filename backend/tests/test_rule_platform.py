"""T-197, criterion 2 (the P3.M2 exit for platforms) and the platform mutant of criterion 9.

A 200 m platform on a canted curve of Kralupy's design keeps its edge `edge_offset_m` from the track centre
and `height_above_rail_m` above the top of rail, both measured in the canted track plane, through a PI drag of
its curve: at 50 stations to 1e-9, with its GUID kept, and one undo restores the file byte for byte."""

from __future__ import annotations

import math
from importlib import resources

import numpy as np
import pytest

from coypu_design.systems import RuleInputs, RuleSpec, TrackRange, load_layout, platform, run_rule
from coypu_design.systems.layout import INPUTS, RuleError
from coypu_kernel.lrs import frames
from coypu_model.anchor import LrsAnchor
from coypu_server import placement_scene
from fixtures.synthetic.placement import bend_design, kralupy, ok, saved
from fixtures.synthetic.systems import activate, example_pack_text, objects, rule_params

EDITED_PI = 4  # a Kralupy curve of R about 364 m: its arc runs from about 3521 to 3751 m
CANT_MM = 100.0
RANGE = (3540.0, 3740.0)
PI_SHIFT_M = -40.0
TEXT = example_pack_text("example_heavy_rail.yaml")
EDGE = 1.7  # platform.edge_offset_m of the example heavy-rail pack
HEIGHT = 0.5  # platform.height_above_rail_m


def _layout():
    text = (resources.files("coypu_design.systems") / "catalogue" / "example_platform.yaml").read_bytes()
    return load_layout(text.decode(), source="example_platform")


def _measured(alignment, anchor: LrsAnchor, length: float, count: int = 50) -> tuple[np.ndarray, np.ndarray]:
    """The platform's edge at `count` stations, measured from the track centre along the canted `left` and
    `up` axes of each station's frame."""
    low, high = platform.extent(anchor, length)
    stations = np.linspace(low, high, count)
    points = platform.edge(alignment, anchor, length, stations)
    fr = frames(alignment, stations)
    across = np.einsum("ij,ij->i", points - fr.origin, fr.left)
    up = np.einsum("ij,ij->i", points - fr.origin, fr.up)
    return across, up


def test_the_example_pack_holds_the_platform_values_these_tests_use():
    assert f"platform.edge_offset_m: {EDGE} m" in TEXT
    assert f"platform.height_above_rail_m: {HEIGHT} m" in TEXT


async def test_a_platform_keeps_its_edge_in_the_track_plane_through_a_pi_drag(tmp_path):
    """Criterion 2: after a PI drag through the platform's range, its edge at 50 stations lies edge_offset_m
    across and height_above_rail_m up in the canted track plane (1e-9); its GUID is kept; one undo restores
    the file byte for byte."""
    path = tmp_path / "platform.coypub"
    session, design_id = await kralupy(path)
    await activate(session, "heavy_rail")
    await ok(
        session,
        "design.edit",
        {"design_id": design_id, "edit": {"kind": "set_cant", "pi_index": EDITED_PI, "cant_mm": CANT_MM}},
    )
    created = await ok(session, "generator.create", rule_params("example_platform", [(design_id, *RANGE)]))
    generator_id = created["generator_id"]
    ((key, section),) = objects(session, generator_id).items()
    assert key == f"platform@{design_id}"
    assert section["parameters"]["length"] == pytest.approx(RANGE[1] - RANGE[0], abs=1e-12)

    before = await saved(session, path)
    design = await ok(session, "design.get", {"design_id": design_id})
    pi = design["pis"][EDITED_PI]
    edit = {"kind": "move_pi", "index": EDITED_PI, "e": pi["e"] + PI_SHIFT_M, "n": pi["n"]}
    span = (await ok(session, "design.edit", {"design_id": design_id, "edit": edit}))["span"]
    assert span["before_start"] < RANGE[0] and RANGE[1] < span["before_end"]

    alignment = placement_scene.alignment_of(session.project, design_id)
    ((_key, moved),) = objects(session, generator_id).items()
    assert moved["guid"] == section["guid"] and moved["id"] == section["id"]
    assert moved["placement"]["s"] != section["placement"]["s"]  # the range followed the edit
    place = moved["placement"]
    anchor = LrsAnchor(design_id, place["s"], place["y"], place["z"], place["heading_offset"])
    length = moved["parameters"]["length"]
    low, high = platform.extent(anchor, length)
    cant = frames(alignment, np.linspace(low, high, 50)).cant_mm
    assert cant.min() > 50.0 and cant.max() == pytest.approx(CANT_MM)  # the platform stands on cant
    across, up = _measured(alignment, anchor, length)
    assert np.max(np.abs(across - EDGE)) <= 1e-9
    assert np.max(np.abs(up - HEIGHT)) <= 1e-9

    # the pose the scene gives the section (its item's `follows`), repeated at each station of its sweep
    project = session.project
    (posed,) = [pair for pair in placement_scene.objects_of(project) if pair[0].id == moved["id"]]
    shown = placement_scene.scene(project, [posed])
    follows = shown.flats[0].root.follows
    stations = np.linspace(low, high, 50)
    swept = [(LrsAnchor(design_id, s, anchor.y, anchor.z, anchor.heading_offset), follows) for s in stations]
    world, okay = placement_scene.poses(project, swept)
    assert okay.all()
    assert low == anchor.s  # on the left the section starts at its anchor
    assert np.max(np.abs(world[0] - shown.worlds[0])) <= 1e-9
    fr = frames(alignment, stations)
    offset = world[:, :3, 3] - fr.origin
    assert np.max(np.abs(np.einsum("ij,ij->i", offset, fr.left) - EDGE)) <= 1e-9
    assert np.max(np.abs(np.einsum("ij,ij->i", offset, fr.up) - HEIGHT)) <= 1e-9
    assert np.max(np.abs(world[:, :3, 3] - platform.edge(alignment, anchor, length, stations))) <= 1e-9

    await ok(session, "history.undo")
    assert await saved(session, path) == before


def test_on_the_right_the_section_is_anchored_at_the_range_end_and_turned():
    """On the right side the section starts at the range's last station turned by π, so it covers the same
    range, its edge offset to the right."""
    _design, evaluation = bend_design()
    alignment = evaluation.alignment
    limits = {"platform.edge_offset_m": EDGE, "platform.height_above_rail_m": HEIGHT}
    spec = RuleSpec("r", (TrackRange("d", 1000.0, 1250.0),), side=-1)
    run = run_rule(_layout(), RuleInputs(spec, {"d": alignment}, {"d": "heavy_rail"}, limits))
    (only,) = run.slots.values()
    assert only.placement == LrsAnchor("d", 1250.0, -EDGE, HEIGHT, math.pi)
    assert platform.extent(only.placement, dict(only.parameters)["length"]) == (1000.0, 1250.0)
    across, up = _measured(alignment, only.placement, 250.0)
    assert np.max(np.abs(across + EDGE)) <= 1e-9 and np.max(np.abs(up - HEIGHT)) <= 1e-9


def test_one_range_per_design():
    _design, evaluation = bend_design()
    limits = {"platform.edge_offset_m": EDGE, "platform.height_above_rail_m": HEIGHT}
    spec = RuleSpec("r", (TrackRange("d", 100.0, 200.0), TrackRange("d", 300.0, 400.0)))
    with pytest.raises(RuleError) as caught:
        run_rule(_layout(), RuleInputs(spec, {"d": evaluation.alignment}, {"d": "heavy_rail"}, limits))
    assert caught.value.key == INPUTS

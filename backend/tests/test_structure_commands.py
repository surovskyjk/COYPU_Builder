"""T-195 criteria 1 and 3 through the protocol: a bridge on the Kralupy design over 300 m, the follow of a
structure through design edits, and the structure methods' refusals, previews and meshes.

The references are the corridor built without the structure (criterion 1), the span the design edit reports
(criterion 3, ADR 0022 §6) and the closed form of equal spans.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from coypu_design.earthworks import FLAG_STRUCTURE
from coypu_design.sections.sweep import swept_areas
from coypu_design.sections.volumes import average_end_area
from coypu_document import structure_rows
from coypu_document.structure_rows import StructureRecord
from coypu_server import handlers, structure_commands
from coypu_server.commands import SpanChange
from fixtures.synthetic.placement import bend_session, call, dump, ok, refused, saved
from test_corridor_sweep import KRALUPY_XML, rolling, use_ground
from test_document_edits import Wire

VOLUME_REL = 1e-6  # criterion 1
SPAN_TOL = 1e-9  # criterion 2
BRIDGE = "bridge_beam_spans_max30"
ABUTMENT_M = 10.0
BELOW_RAIL_M = 0.8 + 2.0  # the family's formation depth and its deck's depth


async def kralupy_with_corridor(wire: Wire) -> tuple[str, float, float]:
    """Kralupy derived into a design with the single-track section over all of it: the design's id and
    its stations."""
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    imported = await wire.ok("import.landxml", {"path": str(KRALUPY_XML)})
    alignment_id = imported["alignments"][0]["alignment_id"]
    design_id = (await wire.ok("design.derive", {"alignment_id": alignment_id}))["design_id"]
    info = {a["alignment_id"]: a for a in (await wire.ok("project.get"))["alignments"]}[design_id]
    listed = (await wire.ok("section.list"))["sections"]
    single = next(s["section_ref"] for s in listed if s["name"] == "heavy_rail_ballasted_single")
    region = {"station_from": info["station_start"], "station_to": info["station_end"], "section_ref": single}
    await wire.ok("section.assign", {"design_id": design_id, "regions": [region]})
    return design_id, info["station_start"], info["station_end"]


def inside_volume(corridor, lo: float, hi: float) -> float:
    s = corridor.stations
    keep = (s >= lo) & (s <= hi)
    sections = [x for x, k in zip(corridor.sections, keep, strict=True) if k]
    valid = np.array([(x.flags & 1) == 0 for x in sections])
    cut = swept_areas(sections, "cut_area")
    fill = swept_areas(sections, "fill_area")
    return average_end_area(s[keep], cut, valid) + average_end_area(s[keep], fill, valid)


async def test_a_bridge_on_kralupy_takes_out_its_cleared_volume_and_an_undo_restores_every_byte(
    monkeypatch, tmp_path
):
    use_ground(monkeypatch, rolling)
    wire = Wire()
    design_id, start, end = await kralupy_with_corridor(wire)
    build = {"design_id": design_id, "spacing_m": 5.0, "uniform": True}
    await wire.ok("corridor.build", build)
    plain = wire.project.corridors[design_id].corridor
    before = await wire.ok("corridor.volumes", {"design_id": design_id})
    path = tmp_path / "kralupy.coypub"
    await wire.ok("project.save", {"path": str(path)})
    rows_before = dump(path)

    s_from = math.ceil(start / 10.0) * 10.0 + 1000.0
    s_to = s_from + 300.0
    placed = await wire.ok(
        "structure.place", {"alignment_id": design_id, "s_from": s_from, "s_to": s_to, "family": BRIDGE}
    )
    assert (await wire.ok("corridor.volumes", {"design_id": design_id}))["stale"] is True
    rebuilt = await wire.ok("corridor.build", build)
    assert rebuilt["recomputed"] < rebuilt["section_count"] / 4  # only the bridge's range was swept again
    after = await wire.ok("corridor.volumes", {"design_id": design_id})
    c0, c1 = s_from + ABUTMENT_M, s_to - ABUTMENT_M
    expected = inside_volume(plain, c0, c1)
    total = lambda v: v["volumes"]["cut_m3"] + v["volumes"]["fill_m3"]  # noqa: E731
    assert expected > 100.0
    removed = total(before) - total(after)
    print(f"\nKralupy bridge: removed {removed:.6f} m3, the sweep without it gives {expected:.6f} m3 inside")
    print(f"rebuild after the placement: {rebuilt['recomputed']} of {rebuilt['section_count']} sections")
    assert abs(removed - expected) <= VOLUME_REL * expected
    assert after["volumes"]["structure_spans"] == [[c0 + 5.0, c1 - 5.0]]

    inside = await wire.ok("corridor.section", {"design_id": design_id, "station": c0 + 100.0})
    assert inside["flags"] & FLAG_STRUCTURE
    on_abutment = await wire.ok("corridor.section", {"design_id": design_id, "station": s_from + 5.0})
    assert on_abutment["flags"] & FLAG_STRUCTURE == 0

    bands = await wire.ok("alignment.bands", {"alignment_id": design_id})
    (row,) = bands["structures"]
    assert (row["kind"], row["s0"], row["s1"], row["id"]) == ("bridge", s_from, s_to, placed["structure_id"])

    got = await wire.ok("structure.get", {"id": placed["structure_id"]})
    spans = got["layout"]["spans"]
    assert len(spans) == math.ceil((c1 - c0) / 30.0) and max(spans) - min(spans) <= SPAN_TOL
    reply, blobs = await call(
        wire.session, "alignment.ground_profile", {"alignment_id": design_id, "spacing_m": 10.0}
    )
    (drawn,) = reply["structures"]
    assert [p["station"] for p in drawn["piers"]] == [p["station"] for p in got["layout"]["piers"]]
    assert drawn["cleared"] == (c0, c1) and drawn["abutments"] == ((s_from, c0), (c1, s_to))
    station, flags = blobs["station"], blobs["flags"]
    assert np.array_equal((flags & FLAG_STRUCTURE) != 0, (station > c0) & (station < c1))

    await wire.ok("history.undo")
    assert (await wire.ok("structure.list"))["structures"] == []
    await wire.ok("corridor.build", build)
    restored = await wire.ok("corridor.volumes", {"design_id": design_id})
    assert restored["volumes"] == before["volumes"]  # every volume, bit for bit
    await wire.ok("project.save", {"path": str(path)})
    assert dump(path) == rows_before


async def test_the_bridge_in_the_corridor_build_reply_and_ground_profile_template_basis(monkeypatch):
    use_ground(monkeypatch, rolling)
    session, design_id = await bend_session()
    placed = await ok(
        session,
        "structure.place",
        {"alignment_id": design_id, "s_from": 500.0, "s_to": 800.0, "family": BRIDGE},
    )
    reply, blobs = await call(
        session, "alignment.ground_profile", {"alignment_id": design_id, "spacing_m": 10.0}
    )
    assert reply["basis"] == "template"
    inside = (blobs["station"] > 510.0) & (blobs["station"] < 790.0)
    assert np.array_equal((blobs["flags"] & FLAG_STRUCTURE) != 0, inside)
    assert np.all(blobs["cut_area"][inside] == 0.0) and np.all(blobs["fill_area"][inside] == 0.0)
    (drawn,) = reply["structures"]
    assert drawn["id"] == placed["structure_id"] and drawn["kind"] == "bridge"
    soffit = dict(drawn["soffit"])
    assert soffit[510.0] == pytest.approx(200.0 - BELOW_RAIL_M, abs=1e-9)


# --- criterion 3: follow ------------------------------------------------------------------------------------


async def test_a_pi_edit_upstream_shifts_a_structure_by_its_delta_and_its_piers_stand_on_the_new_track():
    session, design_id = await bend_session()
    placed = await ok(
        session,
        "structure.place",
        {"alignment_id": design_id, "s_from": 3500.0, "s_to": 3800.0, "family": BRIDGE},
    )
    edit = {"kind": "move_pi", "index": 1, "e": -740000.0 + 1000.0, "n": -1040000.0 + 30.0}
    span = (await ok(session, "design.edit", {"design_id": design_id, "edit": edit}))["span"]
    assert span["before_end"] < 3500.0 and span["delta"] != 0.0
    (moved,) = (await ok(session, "structure.list"))["structures"]
    assert moved["s_from"] == 3500.0 + span["delta"] and moved["s_to"] == 3800.0 + span["delta"]
    assert moved["flags"] == ()
    got = await ok(session, "structure.get", {"id": placed["structure_id"]})
    c0 = moved["s_from"] + ABUTMENT_M
    count = len(got["layout"]["spans"])
    for k, pier in enumerate(got["layout"]["piers"], start=1):
        assert (
            abs(pier["station"] - (c0 + k * (moved["s_to"] - moved["s_from"] - 2 * ABUTMENT_M) / count))
            <= 1e-9
        )
        assert pier["top_h"] == pytest.approx(200.0 - BELOW_RAIL_M, abs=1e-9)  # the design is level at 200 m
    await ok(session, "history.undo")
    (back,) = (await ok(session, "structure.list"))["structures"]
    assert (back["s_from"], back["s_to"]) == (3500.0, 3800.0)


async def test_a_structure_whose_range_is_pushed_off_the_track_is_flagged_and_kept(tmp_path):
    """The remap of ADR 0015 §6 keeps a range that was on its track on it through every edit the designs make
    today (a span maps onto its new span, the rest shifts by its Δ). A span whose Δ is larger than the room
    beyond the range, as a change of the start or of the stationing can give, pushes it off: here the follow
    is given such a span directly."""
    session, design_id = await bend_session()
    placed = await ok(
        session,
        "structure.place",
        {"alignment_id": design_id, "s_from": 3600.0, "s_to": 3900.0, "family": BRIDGE},
    )
    project = session.project
    push = SpanChange(design_id, (100.0, 200.0), (100.0, 500.0), 300.0)
    keys, ranges = structure_commands.follow_spans(project, (push,))
    assert keys == {("entity", placed["structure_id"])}
    assert ranges == (SpanChange(design_id, (3900.0, 4200.0), (3900.0, 4200.0), 0.0),)
    (flagged,) = (await ok(session, "structure.list"))["structures"]
    assert (flagged["s_from"], flagged["s_to"]) == (3900.0, 4200.0)
    assert flagged["id"] == placed["structure_id"] and "structure.station_outside" in flagged["flags"]
    bands = await ok(session, "alignment.bands", {"alignment_id": design_id})
    assert "structure.station_outside" in bands["structures"][0]["flags"]
    reply, _blobs = await call(
        session, "alignment.ground_profile", {"alignment_id": design_id, "spacing_m": 10.0}
    )
    assert reply["structures"] == ()  # not laid out while it is off the track
    mesh, blobs = await call(session, "structure.mesh", {"id": placed["structure_id"]})
    assert mesh["mesh"] is None and blobs == {}
    await ok(session, "structure.set", {"id": placed["structure_id"], "s_from": 3600.0, "s_to": 3900.0})
    (back,) = (await ok(session, "structure.list"))["structures"]
    assert back["flags"] == ()  # moved back onto the track, the flag is cleared


async def test_deleting_its_design_flags_a_structure_and_an_undo_brings_both_back():
    session, design_id = await bend_session()
    await ok(
        session,
        "structure.place",
        {"alignment_id": design_id, "s_from": 500.0, "s_to": 800.0, "family": BRIDGE},
    )
    await ok(session, "design.delete", {"design_id": design_id})
    (kept,) = (await ok(session, "structure.list"))["structures"]
    assert "structure.alignment_missing" in kept["flags"]
    await ok(session, "history.undo")
    (back,) = (await ok(session, "structure.list"))["structures"]
    assert back["flags"] == ()


def test_the_follow_hook_runs_in_every_design_command_that_reports_spans():
    import inspect

    from coypu_server import design_commands, design_start, junction_commands

    # Integration 8: the hooks run in one place (integration 7's order): `follow_changes` solves the junctions
    # again, then `follow_solved` makes the placed objects follow every span, reruns the signals, then the
    # structures follow. The junction commands solve their junctions, then call the same `follow_solved`.
    changes = inspect.getsource(design_commands.follow_changes)
    assert changes.index("junction_follow().propagate") < changes.index("follow_solved(")
    hooks = inspect.getsource(design_commands.follow_solved)
    placement = hooks.index("placement_commands.follow_spans")
    assert placement < hooks.index("rerun_signals") < hooks.index("structure_commands.follow_spans")
    followed = inspect.getsource(junction_commands._followed)
    assert followed.index("junction_follow.propagate") < followed.index("design_commands.follow_solved(")
    for function in (
        junction_commands._junction_place,
        junction_commands._junction_set,
        junction_commands._junction_delete,
    ):
        source = inspect.getsource(function)
        assert "_followed" in source and "_with_spans(reply, applied, corridor)" in source
    store = inspect.getsource(design_commands.store_and_follow)
    assert store.index("store_updates") < store.index("follow_changes(")  # after the designs are stored
    # the rebuild both derived-track commands share (T-244)
    spacing = inspect.getsource(design_commands._respace_track)
    assert spacing.index("store_updates") < spacing.index("follow_changes(")
    for function in (design_commands._design_edit, design_start._import_into):
        assert "store_and_follow(" in inspect.getsource(function)
    for function in (
        design_commands._design_edit,
        design_commands._respace_track,  # the rebuild of the two derived-track commands (T-244)
        design_start._import_into,
    ):
        assert "CORRIDOR_SPANS_KEY: corridor" in inspect.getsource(function)  # the ranges reach `run`


# --- the methods --------------------------------------------------------------------------------------------


async def test_place_refuses_a_model_an_unknown_family_and_a_range_too_short():
    session, design_id = await bend_session()
    base = {"alignment_id": design_id, "s_from": 500.0, "s_to": 800.0}
    model = await refused(session, "structure.place", {**base, "model": "ab" * 32})
    assert model.key == "structure.model_not_available"
    unknown = await refused(session, "structure.place", {**base, "family": "no_such_family"})
    assert (unknown.code, unknown.key) == ("E_NOT_FOUND", "structure.unknown_family")
    short = await refused(session, "structure.place", {**base, "s_to": 515.0, "family": BRIDGE})
    assert short.key == "structure.too_short"
    off = await refused(session, "structure.place", {**base, "s_to": 9000.0, "family": BRIDGE})
    assert off.key == "structure.station_range"
    long = await refused(session, "structure.place", {**base, "family": "bridge_frame_single_span"})
    assert long.key == "structure.too_long"
    override = await refused(session, "structure.place", {**base, "family": BRIDGE, "parameters": {"x": 1.0}})
    assert override.key == "structure.unknown_parameter"
    assert len((await ok(session, "structure.list"))["structures"]) == 0


async def test_set_moves_a_structure_and_delete_removes_it_each_in_one_history_entry(tmp_path):
    session, design_id = await bend_session()
    path = tmp_path / "bend.coypub"
    empty = await saved(session, path)
    placed = await ok(
        session,
        "structure.place",
        {"alignment_id": design_id, "s_from": 500.0, "s_to": 800.0, "family": BRIDGE},
    )
    with_one = await saved(session, path)
    assert any(row[1] == "structure" for row in with_one["definition"])
    await ok(
        session,
        "structure.set",
        {"id": placed["structure_id"], "s_to": 860.0, "parameters": {"max_span_m": 25.0}},
    )
    got = await ok(session, "structure.get", {"id": placed["structure_id"]})
    assert got["structure"]["s_to"] == 860.0 and got["structure"]["parameters"] == {"max_span_m": 25.0}
    assert len(got["layout"]["spans"]) == math.ceil((860.0 - 500.0 - 20.0) / 25.0)
    await ok(session, "structure.delete", {"ids": [placed["structure_id"]]})
    assert len((await ok(session, "structure.list"))["structures"]) == 0
    await ok(session, "history.undo")
    await ok(session, "history.undo")
    assert await saved(session, path) == with_one
    await ok(session, "history.undo")
    assert await saved(session, path) == empty


async def test_a_saved_structure_opens_again_with_its_family_and_a_model_reference_reads_back(tmp_path):
    session, design_id = await bend_session()
    placed = await ok(
        session,
        "structure.place",
        {"alignment_id": design_id, "s_from": 1000.0, "s_to": 1100.0, "family": "tunnel_single_track"},
    )
    path = tmp_path / "tunnel.coypub"
    await ok(session, "project.save", {"path": str(path)})
    listed = (await ok(session, "structure.list"))["structures"]
    await ok(session, "project.open", {"path": str(path)})
    assert (await ok(session, "structure.list"))["structures"] == listed
    assert listed[0]["id"] == placed["structure_id"] and listed[0]["kind"] == "tunnel"
    record = StructureRecord("g", "n", "a", 1.0, 2.0, model="cd" * 32)
    assert structure_rows.structure_of(structure_rows.structure_text(record)) == record
    assert structure_rows.named_hashes(record) == frozenset()


async def test_previews_are_coalesced_and_a_short_range_is_answered_with_its_key():
    session, design_id = await bend_session()
    base = {"alignment_id": design_id, "s_from": 500.0, "s_to": 800.0, "family": BRIDGE}
    project = session.project
    async with project.structure_preview.lock:  # a preview in progress: the next two queue behind it
        first = handlers.DISPATCH["structure.preview"](session, {**base, "seq": 1})
        second = handlers.DISPATCH["structure.preview"](session, {**base, "seq": 2})
        import asyncio

        tasks = [asyncio.ensure_future(first), asyncio.ensure_future(second)]
        await asyncio.sleep(0)
        await asyncio.sleep(0)
    (one, _b1), (two, blobs) = await asyncio.gather(*tasks)
    assert one["superseded"] is True and one["layout"] is None
    assert two["superseded"] is False and len(two["layout"]["spans"]) == 10
    assert blobs["vertices"].dtype == np.float32 and len(blobs["vertices"]) == two["mesh"]["vertex_count"]
    short, _ = await call(session, "structure.preview", {**base, "s_to": 510.0, "seq": 3})
    assert short["key"] == "structure.too_short" and short["layout"] is None


async def test_structure_mesh_is_tile_local_float32_in_godot_axes_wound_clockwise():
    session, design_id = await bend_session()
    placed = await ok(
        session,
        "structure.place",
        {"alignment_id": design_id, "s_from": 500.0, "s_to": 800.0, "family": BRIDGE},
    )
    reply, blobs = await call(session, "structure.mesh", {"id": placed["structure_id"]})
    vertices = blobs["vertices"]
    assert vertices.dtype == np.float32 and blobs["indices"].dtype == np.int32
    assert np.all(np.abs(vertices) < 1024.0)  # relative to an origin near it
    origin = np.array(reply["mesh"]["origin"])
    world = vertices.astype(np.float64) + origin
    assert world[:, 1].min() > -5.0 - 10.0 and world[:, 1].max() < 1.0  # heights about the 200 m base point
    tri = world[blobs["indices"]].reshape(-1, 3, 3)
    normal = blobs["normals"][blobs["indices"]].reshape(-1, 3, 3)[:, 0]
    cross = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    assert np.all(
        np.sum(cross * normal, axis=1) < 0.0
    )  # clockwise seen from outside, as Godot draws front faces

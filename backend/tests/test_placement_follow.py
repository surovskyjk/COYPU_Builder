"""T-191, criterion 1 (the P3.M1 exit) and the follow budget: a catenary mast array along Kralupy's curves
with a spacing table follows a PI edit in the same command. Every mast lies on the new track at its re-marched
station, every surviving slot keeps its GUID, a world-anchored fence is untouched, and one undo restores the
file byte for byte. Also the pure follow rule (ADR 0015 §6) and its mutants."""

from __future__ import annotations

import math
import statistics
import time

import numpy as np
import pytest

from coypu_design.placement import follow
from coypu_design.placement.generators import ArraySpec
from coypu_kernel.lrs import frames
from coypu_model.anchor import LrsAnchor, WorldAnchor
from coypu_server import placement_scene
from fixtures.synthetic.placement import call, instance_rows, kralupy, ok, saved

SPACING_TABLE = [{"radius_min_m": 0.0, "spacing_m": 40.0}, {"radius_min_m": 1000.0, "spacing_m": 60.0}]
OFFSET_Y = 3.5
GROUND_DROP = 0.6  # m, the default of `catenary_mast_assembly`
FOLLOW_BUDGET_MS = 300.0
START_OFFSET = 1000.5  # the array starts inside the edit's span, so the follow moves every station
EDITED_PI = 4  # a curve PI of the Kralupy design; moving it 40 m west changes the length by about -2.7 m
PI_SHIFT_M = -40.0


async def _pi_edit(session, design_id: str) -> dict:
    design = await ok(session, "design.get", {"design_id": design_id})
    pi = design["pis"][EDITED_PI]
    edit = {"kind": "move_pi", "index": EDITED_PI, "e": pi["e"] + PI_SHIFT_M, "n": pi["n"]}
    return await ok(session, "design.edit", {"design_id": design_id, "edit": edit})


def _remapped(s: float, span: dict) -> float:
    """ADR 0015 §6 by its closed form, from the span the edit reported."""
    a, b, delta = span["before_start"], span["before_end"], span["delta"]
    if s <= a:
        return s
    if s <= b:
        return a + (s - a) * (b + delta - a) / (b - a)
    return s + delta


def _march(alignment, s_from: float, s_to: float) -> list[float]:
    """The stations of the table above, marched independently: |R| from the frames' curvature."""
    stations: list[float] = []
    s = s_from
    while s <= s_to:
        stations.append(s)
        kappa = float(frames(alignment, np.array([s])).curvature[0])
        radius = math.inf if kappa == 0.0 else 1.0 / abs(kappa)
        s = s + (60.0 if radius >= 1000.0 else 40.0)
    return stations


def _expected_poses(alignment, stations: list[float], y: float) -> np.ndarray:
    """Where a level LRS object stands: the track-plane centre moved `y` across in plan, at the rail
    height."""
    fr = frames(alignment, np.asarray(stations))
    out = fr.origin.copy()
    out[:, 0] += -y * np.sin(fr.heading)
    out[:, 1] += y * np.cos(fr.heading)
    return out


def _masts(session, generator_id: str) -> dict[str, dict]:
    listed = [o for o in session_objects(session) if o["generator"] == generator_id]
    return {o["slot"]: o for o in listed}


def session_objects(session) -> list[dict]:
    from coypu_server import placement_views

    reply, _ = placement_views.handle_object_list(session, {})
    return reply["objects"]


def _index(slot: str) -> int:
    return int(slot.split(":")[1])


async def _scene(tmp_path):
    """Kralupy's design with a mast array from `START_OFFSET` past its start to its end, and three fences."""
    path = tmp_path / "follow.coypub"
    session, design_id = await kralupy(path)
    project = session.project
    alignment = placement_scene.alignment_of(project, design_id)
    created = await ok(
        session,
        "generator.create",
        {
            "kind": "array",
            "ref": "catenary_mast_assembly",
            "spec": {
                "kind": "array",
                "alignment": design_id,
                "s_from": alignment.station_start + START_OFFSET,
                "s_to": alignment.station_end,
                "spacing": SPACING_TABLE,
                "side": 1,
                "offset_y": OFFSET_Y,
            },
        },
    )
    origin = frames(alignment, np.array([alignment.station_start + 500.0])).origin[0]
    fences = []
    for index in range(3):
        placed = await ok(
            session,
            "object.place",
            {
                "ref": "fence_panel",
                "placement": {
                    "kind": "world",
                    "e": float(origin[0]) + 15.0 + 2.0 * index,
                    "n": float(origin[1]) + 15.0,
                    "h": float(origin[2]),
                    "yaw": 0.25,
                },
            },
        )
        fences.append(placed["object_id"])
    return session, path, design_id, created["generator_id"], fences


async def test_masts_follow_a_pi_edit_keep_their_guids_and_undo_restores_the_file(tmp_path):
    """Criterion 1: the masts on the curves are 40 m apart and on the straights 60 m (1e-9). After a PI edit
    every mast stands on the new track at its re-marched station (1e-9), each surviving slot keeps its object
    and GUID, the fences are bit-identical, and one undo restores the file byte for byte (redo repeats it)."""
    session, path, design_id, generator_id, fences = await _scene(tmp_path)
    project = session.project
    alignment = placement_scene.alignment_of(project, design_id)
    masts = _masts(session, generator_id)
    stations = [masts[f"array:{i}"]["placement"]["s"] for i in range(len(masts))]
    expected = _march(alignment, alignment.station_start + START_OFFSET, alignment.station_end)
    assert stations == pytest.approx(expected, abs=1e-9, rel=0.0)
    kappa = frames(alignment, np.asarray(stations[:-1])).curvature
    steps = np.diff(stations)
    on_curve = np.abs(kappa) > 1.0 / 1000.0
    assert on_curve.sum() >= 50 and (~on_curve).sum() >= 50
    assert np.max(np.abs(steps[on_curve] - 40.0)) <= 1e-9
    assert np.max(np.abs(steps[~on_curve] - 60.0)) <= 1e-9

    before = await saved(session, path)
    fence_rows = {fence: project.design[fence] for fence in fences}
    span = (await _pi_edit(session, design_id))["span"]
    assert span["delta"] != 0.0
    assert span["before_start"] < alignment.station_start + START_OFFSET < span["before_end"]

    moved = placement_scene.alignment_of(project, design_id)
    assert moved.station_end == pytest.approx(alignment.station_end + span["delta"], abs=1e-6)
    after = _masts(session, generator_id)
    s_from = _remapped(alignment.station_start + START_OFFSET, span)
    s_to = min(_remapped(alignment.station_end, span), moved.station_end)
    remarched = _march(moved, s_from, s_to)
    new_stations = [after[f"array:{i}"]["placement"]["s"] for i in range(len(after))]
    assert new_stations == pytest.approx(remarched, abs=1e-9, rel=0.0)
    assert all(new != old for new, old in zip(new_stations, stations, strict=False))  # every mast moved

    placements = [(LrsAnchor(design_id, s, OFFSET_Y), "level") for s in new_stations]
    world, okay = placement_scene.poses(project, placements)
    assert okay.all()
    assert np.max(np.abs(world[:, :3, 3] - _expected_poses(moved, new_stations, OFFSET_Y))) <= 1e-9

    surviving = set(masts) & set(after)
    assert len(surviving) == min(len(masts), len(after))
    for slot in surviving:
        assert after[slot]["guid"] == masts[slot]["guid"]
        assert after[slot]["id"] == masts[slot]["id"]
    for fence, row in fence_rows.items():
        assert project.design[fence] == row
        assert project.design[fence].data.encode("utf-8") == row.data.encode("utf-8")

    after_edit = await saved(session, path)
    await ok(session, "history.undo")
    assert await saved(session, path) == before
    await ok(session, "history.redo")
    assert await saved(session, path) == after_edit


async def test_the_wire_transforms_put_each_mast_where_the_frames_say(tmp_path):
    """The instance transforms on the wire (float32, Godot axes, relative to the base point) put the
    foundation of each mast where the frames put its station, at the mast's `ground_drop` below the rail, to
    float32's resolution."""
    session, _path, design_id, generator_id, _fences = await _scene(tmp_path)
    project = session.project
    alignment = placement_scene.alignment_of(project, design_id)
    reply, blobs = await call(session, "object.instances", {})
    rows = instance_rows(reply, blobs)
    masts = _masts(session, generator_id)
    by_object = {o["id"]: o["placement"]["s"] for o in masts.values()}
    base = project.base_point.as_array()
    # The masts of one mesh key, in every tile they fall in (a group is one mesh in one 512 m tile).
    members: dict[str, list[tuple[str, np.ndarray]]] = {}
    for group in reply["groups"]:
        for offset, object_id in enumerate(group["object_ids"]):
            if object_id in by_object:
                members.setdefault(group["mesh_key"], []).append((object_id, rows[group["first"] + offset]))
    foundation = None
    for pairs in members.values():
        if len(pairs) == len(by_object):
            heights = np.array([row[1, 3] for _, row in pairs])
            if foundation is None or heights.mean() < foundation[1][:, 1, 3].mean():
                ids = [object_id for object_id, _ in pairs]
                foundation = (ids, np.stack([row for _, row in pairs]))
    assert foundation is not None
    ids, block = foundation
    expected = _expected_poses(alignment, [by_object[i] for i in ids], OFFSET_Y) - base
    godot = np.column_stack([expected[:, 0], expected[:, 2] - GROUND_DROP, -expected[:, 1]])
    assert np.max(np.abs(block[:, :, 3] - godot)) <= 5e-3


async def test_a_suppressed_slot_stays_deleted_through_the_follow(tmp_path):
    """A deleted mast's slot is suppressed: the follow runs the array again and the slot makes no object,
    while the others keep their GUIDs."""
    session, path, design_id, generator_id, _fences = await _scene(tmp_path)
    masts = _masts(session, generator_id)
    victim = masts["array:10"]
    deleted = await ok(session, "object.delete", {"ids": [victim["id"]]})
    assert list(deleted["suppressed"]) == [f"{generator_id}:array:10"]
    await _pi_edit(session, design_id)
    after = _masts(session, generator_id)
    assert "array:10" not in after
    for slot in ("array:9", "array:11"):
        assert after[slot]["guid"] == masts[slot]["guid"]


async def test_an_object_at_the_track_end_stays_at_the_new_end(tmp_path):
    """A single LRS object at the end of its track follows an edit that shortens the track: the end maps to
    the new end (ADR 0015 §6), so it stays on the track and is not flagged."""
    session, _path, design_id, _generator_id, _fences = await _scene(tmp_path)
    project = session.project
    alignment = placement_scene.alignment_of(project, design_id)
    placed = await ok(
        session,
        "object.place",
        {
            "ref": "signal_post",
            "placement": {"kind": "lrs", "alignment_id": design_id, "s": alignment.station_end, "y": -4.0},
        },
    )
    design = await ok(session, "design.get", {"design_id": design_id})
    pis = design["pis"]
    end, previous = pis[-1], pis[-2]
    dx, dy = end["e"] - previous["e"], end["n"] - previous["n"]
    length = math.hypot(dx, dy)
    shorten = {"kind": "move_pi", "index": len(pis) - 1, "e": end["e"] - 20.0 * dx / length}
    shorten["n"] = end["n"] - 20.0 * dy / length
    await ok(session, "design.edit", {"design_id": design_id, "edit": shorten})
    got = await ok(session, "object.get", {"id": placed["object_id"]})
    moved = placement_scene.alignment_of(project, design_id)
    assert moved.station_end == pytest.approx(alignment.station_end - 20.0, abs=1e-6)
    assert got["object"]["placement"]["s"] == pytest.approx(moved.station_end, abs=1e-9)
    assert not got["object"]["flags"]


async def test_objects_on_a_deleted_design_are_kept_flagged_and_undo_restores_them(tmp_path):
    """A design that is deleted leaves its objects and arrays in place, flagged `placement.alignment_missing`,
    and skipped by `object.instances`; undo restores the file byte for byte."""
    session, path, design_id, generator_id, fences = await _scene(tmp_path)
    before = await saved(session, path)
    await ok(session, "design.delete", {"design_id": design_id})
    masts = _masts(session, generator_id)
    assert all("placement.alignment_missing" in mast["flags"] for mast in masts.values())
    reply, _blobs = await call(session, "object.instances", {})
    assert set(reply["skipped"]) == {mast["id"] for mast in masts.values()}
    shown = {object_id for group in reply["groups"] for object_id in group["object_ids"]}
    assert shown == set(fences)
    await ok(session, "history.undo")
    assert await saved(session, path) == before


async def test_follow_of_a_400_mast_array_is_within_its_budget(tmp_path):
    """Criterion 7, follow: a PI edit of Kralupy's design carrying a 400-mast array takes at most 300 ms in
    process, the array's run and match included (median of 10 edits)."""
    path = tmp_path / "budget.coypub"
    session, design_id = await kralupy(path)
    alignment = placement_scene.alignment_of(session.project, design_id)
    spacing = (alignment.station_end - alignment.station_start) / 399.0
    created = await ok(
        session,
        "generator.create",
        {
            "kind": "array",
            "ref": "catenary_mast_assembly",
            "spec": {
                "kind": "array",
                "alignment": design_id,
                "s_from": alignment.station_start,
                "s_to": alignment.station_end,
                "spacing": spacing,
                "offset_y": OFFSET_Y,
            },
        },
    )
    assert created["created"] >= 399
    design = await ok(session, "design.get", {"design_id": design_id})
    pi = design["pis"][1]
    timings: list[float] = []
    for step in range(10):
        edit = {"kind": "move_pi", "index": 1, "e": pi["e"] - (5.0 if step % 2 == 0 else 4.0), "n": pi["n"]}
        started = time.perf_counter()
        await ok(session, "design.edit", {"design_id": design_id, "edit": edit})
        timings.append((time.perf_counter() - started) * 1000.0)
    print(f"design.edit with a {created['created']}-mast array: median {statistics.median(timings):.1f} ms")
    assert statistics.median(timings) <= FOLLOW_BUDGET_MS


# --- the pure rule ------------------------------------------------------------------------------------------


def test_remap_keeps_the_head_scales_the_span_and_shifts_the_tail():
    """ADR 0015 §6, by its closed form: s ≤ a stays, a < s ≤ b maps in proportion onto (a, b + Δ], s > b
    moves by Δ."""
    span = follow.Span("d", (100.0, 300.0), 50.0)
    assert follow.remap(50.0, span) == 50.0
    assert follow.remap(100.0, span) == 100.0
    assert follow.remap(200.0, span) == pytest.approx(100.0 + 100.0 * 250.0 / 200.0, abs=1e-12)
    assert follow.remap(300.0, span) == pytest.approx(350.0, abs=1e-12)
    assert follow.remap(400.0, span) == 450.0


def test_a_world_anchor_and_another_track_are_never_remapped():
    """Mutant 'a world-anchored object remapped': follow leaves a world anchor, and an anchor on another
    track, exactly as they are."""
    span = follow.Span("d", (0.0, 100.0), 10.0)
    world = WorldAnchor(-745000.0, -1025000.0, 200.0, 0.5)
    other = LrsAnchor("e", 50.0, 1.0)
    assert follow.follow_placement(world, span) is world
    assert follow.follow_placement(other, span) is other
    assert follow.follow_placement(LrsAnchor("d", 150.0), span) == LrsAnchor("d", 160.0)
    array = ArraySpec("d", 50.0, 150.0)
    assert follow.follow_spec(array, span) == ArraySpec("d", 55.0, 160.0)

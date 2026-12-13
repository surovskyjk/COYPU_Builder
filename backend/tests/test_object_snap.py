"""T-191, criterion 4: snapping. The track snap's (s, y) against `project_stations` (1e-9), the station and
offset steps, each height reference against an independent reference (top of rail from `lrs.frames`,
formation from a section or "not available", ground from the terrain sampler, absolute from the pointer),
attach-point snapping, and the preview over the commands with its budget."""

from __future__ import annotations

import itertools
import math
import statistics
import time

import numpy as np
import pytest

from coypu_design.alignment.parallel import project_stations
from coypu_design.placement import errors
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.snap import AttachTarget, SnapRequest, Track, rounded, seed_of, snap
from coypu_kernel.lrs import frames
from coypu_model.anchor import LrsAnchor, WorldAnchor
from coypu_server import placement_scene, placement_views
from fixtures.synthetic.placement import bend_design, bend_session, call, kralupy, ok, rows_of

PREVIEW_BUDGET_MS = 10.0


def _track() -> Track:
    _design, evaluation = bend_design()
    return Track("bend", evaluation.alignment)


def _pointer(track: Track, s: float, y: float, h: float = 0.0) -> tuple[float, float, float]:
    fr = frames(track.alignment, np.array([s]))
    heading = float(fr.heading[0])
    origin = fr.origin[0]
    return (float(origin[0]) - y * math.sin(heading), float(origin[1]) + y * math.cos(heading), h)


def _rail_height(track: Track, s: float) -> float:
    return float(frames(track.alignment, np.array([s])).origin[0, 2])


NO_STEPS = SnapRequest()


def _lrs(pointer, track, request=NO_STEPS, height_ref="top_of_rail", **kwargs):
    return snap(
        pointer,
        anchoring="lrs",
        follows="level",
        height_ref=height_ref,
        request=request,
        tracks=[track],
        **kwargs,
    )


def test_the_track_snap_matches_project_stations():
    """(s, y) of a free snap are `project_stations` of the pointer (1e-9), on a curve and on a straight, with
    the track's samples taken per snap and kept between snaps (`seed_of`)."""
    plain = _track()
    seeded = Track(plain.id, plain.alignment, seed_of(plain.alignment))
    for (s, y), track in itertools.product(
        ((1234.567, 3.21), (400.0, -7.5), (2600.25, 12.0)), (plain, seeded)
    ):
        pointer = _pointer(track, s, y)
        snapped = _lrs(pointer, track)
        expected_s, expected_y = project_stations(track.alignment.horizontal, np.array([pointer[:2]]))
        assert snapped.kind == "track"
        assert snapped.s == pytest.approx(float(expected_s[0]), abs=1e-9)
        assert snapped.y == pytest.approx(float(expected_y[0]), abs=1e-9)
        assert snapped.placement == LrsAnchor("bend", snapped.s, snapped.y, 0.0, 0.0)


def test_the_station_and_offset_steps_round_the_projection():
    track = _track()
    pointer = _pointer(track, 1234.567, 3.21)
    snapped = _lrs(pointer, track, SnapRequest(station_step=5.0, offset_step=0.5))
    expected_s, expected_y = project_stations(track.alignment.horizontal, np.array([pointer[:2]]))
    assert snapped.s == 1235.0
    assert snapped.y == 3.0
    assert snapped.s == round(float(expected_s[0]) / 5.0) * 5.0
    assert snapped.y == round(float(expected_y[0]) / 0.5) * 0.5
    assert rounded(-2.25, 0.5) == -2.5 and rounded(2.25, 0.5) == 2.5 and rounded(2.2, 0.0) == 2.2


def test_a_bad_step_and_a_bad_height_reference_are_refused():
    track = _track()
    with pytest.raises(PlacementError) as step:
        _lrs(_pointer(track, 100.0, 0.0), track, SnapRequest(station_step=-1.0))
    assert step.value.key == errors.SNAP_STEP
    with pytest.raises(PlacementError) as reference:
        _lrs(_pointer(track, 100.0, 0.0), track, SnapRequest(height_ref="sky"))
    assert reference.value.key == errors.HEIGHT_REF


def test_top_of_rail_is_the_track_plane_from_the_frames():
    """An LRS item takes z = 0; a world item snapped to the track takes the frames' rail height there."""
    track = _track()
    pointer = _pointer(track, 800.0, 0.0, h=999.0)
    assert _lrs(pointer, track).placement.z == 0.0
    world = snap(
        pointer,
        anchoring="world",
        follows="level",
        height_ref="top_of_rail",
        request=SnapRequest(),
        tracks=[track],
    )
    assert isinstance(world.placement, WorldAnchor)
    assert world.placement.h == pytest.approx(_rail_height(track, world.s), abs=1e-9)
    assert world.placement.e == pytest.approx(pointer[0], abs=1e-6)
    heading = float(frames(track.alignment, np.array([world.s])).heading[0])
    assert world.placement.yaw == pytest.approx(heading, abs=1e-12)


def test_formation_comes_from_the_section_or_is_not_available():
    track = _track()
    pointer = _pointer(track, 800.0, 1.0)
    missing = _lrs(pointer, track, height_ref="formation")
    assert not missing.height_available
    assert missing.key == errors.FORMATION_NOT_AVAILABLE
    assert missing.placement.z == 0.0
    sectioned = _lrs(pointer, track, height_ref="formation", formation=lambda track_id, s, y: -0.85)
    assert sectioned.height_available
    assert sectioned.placement.z == -0.85


def test_ground_comes_from_the_terrain_sampler():
    """A tilted plane as the sampler: an LRS item's z puts it on the ground at its own plan point."""
    track = _track()
    plane = lambda e, n: 150.0 + 0.01 * e - 0.02 * n  # noqa: E731
    pointer = _pointer(track, 2100.0, 6.0)
    snapped = _lrs(pointer, track, height_ref="ground", ground=plane)
    world, _ok = _poses(track, snapped.placement)
    e, n, h = world
    assert h == pytest.approx(plane(e, n), abs=1e-9)
    bare = _lrs(pointer, track, height_ref="ground", ground=lambda e, n: None)
    assert not bare.height_available and bare.key == errors.GROUND_NOT_AVAILABLE
    free = snap(
        (5000.0, 5000.0, 7.0),
        anchoring="world",
        follows="level",
        height_ref="ground",
        request=SnapRequest(),
        tracks=[track],
        ground=plane,
    )
    assert free.kind == "free"
    assert free.placement == WorldAnchor(5000.0, 5000.0, plane(5000.0, 5000.0))


def _poses(track: Track, anchor: LrsAnchor):
    from coypu_design.placement.pose import lrs_pose

    pose = lrs_pose(track.alignment, anchor, "level")
    return tuple(float(v) for v in pose[:3, 3]), True


def test_absolute_takes_the_pointer_height():
    track = _track()
    pointer = _pointer(track, 1500.0, 2.0, h=231.5)
    snapped = _lrs(pointer, track, height_ref="absolute")
    (_e, _n, h), _ok = _poses(track, snapped.placement)
    assert h == pytest.approx(231.5, abs=1e-9)


def test_attach_snaps_within_half_a_metre_and_not_beyond():
    track = _track()
    target = AttachTarget("mast", "bracket", _pointer(track, 1000.0, 3.0, 208.0))
    near = (target.position[0] + 0.3, target.position[1] + 0.2, target.position[2] - 0.1)
    snapped = snap(
        near,
        anchoring="world",
        follows="level",
        height_ref="ground",
        request=SnapRequest(attach=True),
        tracks=[track],
        targets=[target],
    )
    assert snapped.kind == "attach" and snapped.target == "mast.bracket"
    assert snapped.placement == WorldAnchor(*target.position, 0.0)
    far = (target.position[0] + 0.45, target.position[1] + 0.3, target.position[2])
    missed = snap(
        far,
        anchoring="world",
        follows="level",
        height_ref="absolute",
        request=SnapRequest(attach=True),
        tracks=[track],
        targets=[target],
    )
    assert missed.kind != "attach"


def test_an_lrs_item_far_from_any_track_has_no_placement():
    track = _track()
    snapped = _lrs((50000.0, 50000.0, 0.0), track)
    assert snapped.placement is None and snapped.kind == "none" and snapped.key == errors.NO_TRACK
    off = _lrs(_pointer(track, 900.0, 25.0), track)
    assert off.placement is None
    seeded = Track(track.id, track.alignment, seed_of(track.alignment))
    assert _lrs(_pointer(track, 900.0, 25.0), seeded).placement is None
    assert _lrs(_pointer(track, 900.0, 19.5), seeded).y == pytest.approx(19.5, abs=1e-9)


# --- through the commands -----------------------------------------------------------------------------------


async def test_the_preview_snaps_to_the_design_and_sends_the_ghost():
    """`object.preview` of a mast near the design: an LRS placement on the rounded station, a transform per
    instance (one for an item) at the frames' position, and mesh keys `object.mesh` serves."""
    session, design_id = await bend_session()
    alignment = placement_scene.alignment_of(session.project, design_id)
    track = Track(design_id, alignment)
    pointer = _pointer(track, 1234.4, 3.3)
    reply, blobs = await call(
        session,
        "object.preview",
        {
            "ref": "catenary_mast_h",
            "pointer": {"e": pointer[0], "n": pointer[1], "h": 0.0},
            "snap": {"station_step": 1.0, "offset_step": 0.5},
            "seq": 1,
        },
    )
    assert reply["snap_kind"] == "track"
    assert reply["placement"]["s"] == 1234.0 and reply["placement"]["y"] == 3.5
    rows = rows_of(blobs)
    assert rows.shape == (1, 3, 4) and len(reply["mesh_keys"]) == 1
    expected = _pointer(track, 1234.0, 3.5, _rail_height(track, 1234.0))
    base = placement_views.base_of(session.project).as_array()
    local = np.array(expected) - base
    assert rows[0, :, 3] == pytest.approx([local[0], local[2], -local[1]], abs=2e-3)
    mesh, mesh_blobs = await call(session, "object.mesh", {"key": reply["mesh_keys"][0]})
    assert mesh["vertex_count"] == len(mesh_blobs["positions"]) > 0
    assert mesh_blobs["indices"].dtype == np.dtype("<u4")
    assert len(mesh_blobs["material"]) * 3 == mesh["index_count"]


async def test_a_superseded_preview_is_answered_without_work():
    session, _design_id = await bend_session()
    session.project.placement.preview_seq = 5
    reply, blobs = await call(
        session, "object.preview", {"ref": "bollard", "pointer": {"e": 0.0, "n": 0.0, "h": 0.0}, "seq": 3}
    )
    assert reply["superseded"] is True and not blobs


async def test_the_preview_snaps_a_cantilever_to_a_mast_bracket():
    """Attach snapping over the commands: a cantilever previewed near a placed mast's bracket goes exactly
    there."""
    session, design_id = await bend_session()
    placed = await ok(
        session,
        "object.place",
        {
            "ref": "catenary_mast_h",
            "placement": {"kind": "lrs", "alignment_id": design_id, "s": 900.0, "y": 3.0},
        },
    )
    got = await ok(session, "object.get", {"id": placed["object_id"]})
    bracket = next(point for point in got["attach_points"] if point["name"] == "bracket")
    reply, _blobs = await call(
        session,
        "object.preview",
        {
            "ref": "cantilever_simple",
            "pointer": {"e": bracket["e"] + 0.2, "n": bracket["n"] - 0.1, "h": bracket["h"] + 0.1},
            "snap": {"attach": True},
            "seq": 1,
        },
    )
    assert reply["snap_kind"] == "attach"
    assert reply["target"] == f"{placed['object_id']}.bracket"
    world, okay = placement_scene.poses(
        session.project,
        [(LrsAnchor(**{k: v for k, v in reply["placement"].items() if k != "kind"}), "level")],
    )
    assert okay[0]
    assert world[0, :3, 3] == pytest.approx([bracket["e"], bracket["n"], bracket["h"]], abs=1e-9)


async def test_the_preview_is_within_its_budget_on_kralupy(tmp_path):
    """Criterion 7: `object.preview` on Kralupy's design, in process, median of 40 at most 10 ms."""
    session, design_id = await kralupy(tmp_path / "preview.coypub")
    alignment = placement_scene.alignment_of(session.project, design_id)
    track = Track(design_id, alignment)
    timings: list[float] = []
    for step in range(40):
        pointer = _pointer(track, 1000.0 + 400.0 * step, 4.0)
        started = time.perf_counter()
        reply, _blobs = await call(
            session,
            "object.preview",
            {
                "ref": "catenary_mast_assembly",
                "pointer": {"e": pointer[0], "n": pointer[1], "h": 0.0},
                "snap": {"station_step": 1.0},
                "seq": step,
            },
        )
        timings.append((time.perf_counter() - started) * 1000.0)
        assert reply["snap_kind"] == "track"
    print(f"object.preview on Kralupy: median {statistics.median(timings):.2f} ms, max {max(timings):.2f} ms")
    assert statistics.median(timings) <= PREVIEW_BUDGET_MS

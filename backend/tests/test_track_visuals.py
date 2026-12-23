"""T-290: the track as its section builds it: the ballast bed's width, a street track with no bed, the second
track of a double section, and the fastenings on a junction's bearers."""

from __future__ import annotations

import numpy as np
import pytest

from coypu_design.junctions.components import Bearer, JunctionComponents, RailLine
from coypu_design.sections.schema import resolve
from coypu_design.track.types import (
    DEFAULT_SHOULDER_M,
    SLEEPER_TYPES,
    TYPE_VALUES,
    default_range,
    section_range,
    track_ranges,
)
from coypu_io_mesh.junction_mesh import FASTENING_REACH_M, fastening_seats, junction_mesh, rail_foot_width_m
from coypu_io_mesh.track import BALLAST_BELOW_SEAT_M, bake_track_mesh, track_mesh_layout
from coypu_kernel.lrs import frames, project_xy
from coypu_server import junction_core, junction_views
from coypu_server import sections as corridor_sections
from fixtures.synthetic.junctions import STRAIGHT_STATION, crossing_design, kralupy_tracks, place, point_on
from fixtures.synthetic.placement import call, ok
from test_junction_street_crossing import FAMILY as STREET_CROSSING
from test_junction_street_crossing import STATION, TRAM, _project
from test_track_mesh_chunks import clothoid_alignment

HEAVY = "heavy_rail"
DOUBLE = "heavy_rail_ballasted_double"
TURNOUT = "heavy_rail_turnout_r300_1in9"
STREET = {"sleeper_type": 0.0, "rail_profile": TYPE_VALUES["rail_grooved"]}


# --- the bed ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("parameters", "half_width", "run"),
    [
        ({"sleeper_length": 2.4, "ballast_shoulder": 0.35, "ballast_run": 1.25}, 1.55, 1.25),
        ({"sleeper_length": 2.4, "ballast_crown": 1.7, "ballast_slope": 0.8}, 1.7, 1.25),
        ({"sleeper_length": 2.6, "ballast_crown": 1.0}, 1.3, 1.5),  # never narrower than the sleeper
        ({"ballast_shoulder": 0.5}, 1.8, 1.5),  # a section that names no type still names its bed
        ({}, 1.3 + DEFAULT_SHOULDER_M, 1.5),
    ],
)
def test_the_bed_is_half_the_sleeper_and_the_sections_shoulder(parameters, half_width, run):
    item = section_range(0.0, 100.0, HEAVY, parameters)
    assert item.ballast_half_width_m == pytest.approx(half_width)
    assert item.ballast_run == pytest.approx(run)


def test_a_section_that_names_only_its_bed_keeps_the_default_sleepers_and_exports():
    item = section_range(0.0, 100.0, HEAVY, {"ballast_shoulder": 0.5})
    plain = default_range(0.0, 100.0, HEAVY)
    assert not item.explicit and item.sleeper_drop_m == plain.sleeper_drop_m


def _ballast_top(chunks, alignment, depth_m: float) -> np.ndarray:
    """The lateral offsets of the ballast's top vertices, measured in the frames the mesh was swept on."""
    offsets = []
    for chunk in chunks:
        if chunk.surface != "ballast":
            continue
        fr = frames(alignment, chunk.uvs[:, 1].astype(np.float64))
        x, y, z = chunk.vertices.astype(np.float64).T
        points = np.column_stack([x, -z, y]) + chunk.tile_origin - fr.origin
        height = np.einsum("ij,ij->i", points, fr.up)
        lateral = np.einsum("ij,ij->i", points, fr.left)
        offsets.append(lateral[np.abs(height + depth_m) < 2e-3])
    return np.concatenate(offsets)


@pytest.mark.parametrize("mode", [HEAVY, TRAM])
@pytest.mark.parametrize("sleeper", [None, *(name for name in SLEEPER_TYPES if name != "none")])
def test_no_sleeper_end_stands_outside_the_drawn_ballasts_top(sleeper, mode):
    alignment = clothoid_alignment()
    start, end = alignment.station_start, alignment.station_end
    regions = [] if sleeper is None else [(start, end, {"sleeper_type": TYPE_VALUES[sleeper]})]
    (item,) = track_ranges(start, end, mode, regions)
    top = _ballast_top(
        bake_track_mesh(alignment, ranges=[item]), alignment, item.seat_depth_m + BALLAST_BELOW_SEAT_M
    )
    assert len(top) > 100
    assert np.min(np.abs(top)) >= item.sleeper_length_m / 2.0 + DEFAULT_SHOULDER_M - 2e-3


def test_every_shipped_section_with_sleepers_carries_them_on_its_own_crown():
    checked = 0
    for listed in corridor_sections.builtin_sections():
        parameters = resolve(listed.section, {}).parameters
        item = section_range(0.0, 10.0, listed.section.mode, parameters)
        if "ballast_shoulder" in parameters:
            wanted = parameters["sleeper_half_length"] + parameters["ballast_shoulder"]
            assert item.ballast_half_width_m == pytest.approx(wanted)
            checked += 1
        assert item.has_ballast == (parameters.get("rail_profile") != TYPE_VALUES["rail_grooved"])
    assert checked == 2


def test_a_street_track_draws_no_ballast_and_a_mixed_chunk_only_its_own_part():
    alignment = clothoid_alignment()
    start, end = alignment.station_start, alignment.station_end
    middle = start + 130.0
    street = bake_track_mesh(alignment, ranges=track_ranges(start, end, TRAM, [(start, end, STREET)]))
    assert {len(c.vertices) for c in street if c.surface == "ballast"} == {0}
    assert all(len(c.vertices) for c in street if c.surface != "ballast")

    ranges = track_ranges(start, end, TRAM, [(middle, end, STREET)])
    layout = track_mesh_layout(alignment, ranges=ranges)
    mixed = [c for c in bake_track_mesh(alignment, ranges=ranges) if c.surface == "ballast"]
    stations = np.concatenate([c.uvs[:, 1] for c in mixed if len(c.uvs)])
    assert stations.max() == pytest.approx(middle, abs=1e-3)
    for chunk in mixed:
        counts = {name: (n, m) for name, n, m in layout.surface_counts(chunk.chunk_index)}
        assert counts["ballast"] == (len(chunk.vertices), len(chunk.indices))


# --- the second track of a double section -------------------------------------------------------------------


async def _assign(session, design: str, lo: float, hi: float, overrides=None, **bindings) -> None:
    listed = await ok(session, "section.list")
    ref = next(item["section_ref"] for item in listed["sections"] if item["name"] == DOUBLE)
    region = {"station_from": lo, "station_to": hi, "section_ref": ref, "bindings": bindings}
    region["parameter_overrides"] = overrides or {}
    await ok(session, "section.assign", {"design_id": design, "regions": [region]})


async def _ranges(session, design: str) -> list[dict]:
    reply = await ok(session, "alignment.track_mesh", {"alignment_id": design, "metadata_only": True})
    return reply["ranges"]


async def test_the_second_track_takes_the_types_of_the_double_section_that_carries_it(tmp_path):
    session, main, second = await kralupy_tracks(tmp_path / "k.coypub")
    lo, hi = STRAIGHT_STATION, STRAIGHT_STATION + 500.0  # on the long straight, so the tracks run abreast
    point = np.array([point_on(session, main, lo)[:2]])
    entry = session.project.design_entry(second)
    offset = project_xy(junction_core.evaluation(session.project, entry).alignment, point)[0][0] - lo
    await _assign(session, main, lo, hi, {"sleeper_type": "timber"}, other_track=second)
    before, carried, after = await _ranges(session, second)
    assert carried["sleeper_type"] == "timber"
    assert carried["station_from"] == pytest.approx(lo + offset, abs=1e-6)
    assert carried["station_to"] == pytest.approx(hi + offset, abs=1e-6)
    assert before["sleeper_type"] == after["sleeper_type"] == "concrete_mono"
    # its own region comes first, and the section's types fill the rest
    await _assign(session, second, lo + 100.0, lo + 200.0, {"sleeper_type": "steel_trough"}, other_track=main)
    types = [item["sleeper_type"] for item in await _ranges(session, second)]
    assert types == ["concrete_mono", "timber", "steel_trough", "timber", "concrete_mono"]
    await ok(session, "history.undo")
    await ok(session, "history.undo")
    assert len(await _ranges(session, second)) == 1


# --- the fastenings of a junction's bearers -----------------------------------------------------------------


def _line(y: float, role: str = "through", lo: float = 10.0, hi: float = 20.0) -> RailLine:
    return RailLine(role, "main", np.array([[lo, y], [hi, y]]))


def _seats(rails, sides, bearers=None):
    bearers = bearers or [Bearer(10.3 + 0.6 * k, 0.0, 3.0, 0.26) for k in range(16)]
    components = JunctionComponents(tuple(rails), tuple(bearers), (), ())
    return fastening_seats(clothoid_alignment(), components, sides, head_width_m=0.072, seat_depth_m=0.182)


def test_each_bearer_holds_each_rail_once_on_both_sides():
    seats = _seats([_line(0.7175), _line(-0.7175)], [1, -1])
    assert len(seats.both) == 2 * 16 and seats.both.all()
    fr = frames(clothoid_alignment(), np.repeat([10.3 + 0.6 * k for k in range(16)], 2))
    offset = seats.origin - fr.origin
    assert np.einsum("ij,ij->i", offset, fr.up) == pytest.approx(-0.182)
    lateral = np.einsum("ij,ij->i", offset, fr.left)
    assert np.sort(np.unique(np.round(lateral, 6))) == pytest.approx([-0.7535, 0.7535])


def test_a_rail_beside_another_is_held_on_its_free_side_only_and_a_check_rail_not_at_all():
    room = rail_foot_width_m(0.072) + 2.0 * FASTENING_REACH_M
    near = _seats([_line(0.0), _line(room - 0.01)], [1, 1])
    assert len(near.both) == 32 and not near.both.any()
    left = frames(clothoid_alignment(), np.array([10.3])).left[0]
    assert np.sign(near.across[:2] @ left).tolist() == [-1.0, 1.0]  # away from each other
    assert _seats([_line(0.0), _line(room + 0.01)], [1, 1]).both.all()
    # three abreast: the middle rail has no room; a check rail takes a side and has no seat
    assert len(_seats([_line(0.0), _line(0.2), _line(0.4)], [1, 1, 1]).both) == 32
    beside = _seats([_line(0.0), _line(0.2, "check")], [1, 1])
    assert len(beside.both) == 16 and not beside.both.any()


def test_a_rail_off_a_bearer_or_along_it_is_not_held():
    short = [Bearer(12.0, 0.0, 1.0, 0.26)]
    assert len(_seats([_line(0.7175)], [1], short).both) == 0
    along = RailLine("through", "other", np.array([[12.0, -2.0], [12.0, 2.0]]))
    assert len(_seats([along], [1], [Bearer(12.0, 0.0, 3.0, 0.26)]).both) == 0


def test_the_bearers_lie_under_the_fastening():
    components = JunctionComponents((_line(0.7175),), (Bearer(12.0, 0.0, 3.0, 0.26),), (), ())
    alignment = clothoid_alignment()
    tops = []
    for height in (0.0, 0.01):
        mesh = junction_mesh(alignment, components, [1], head_width_m=0.072, fastening_height_m=height)
        fr = frames(alignment, np.array([12.0]))
        tops.append(np.max((mesh.vertices[-24:] - fr.origin[0]) @ fr.up[0]))
    assert tops == pytest.approx([-0.172, -0.182], abs=1e-3)


async def test_a_turnouts_bearers_carry_the_sections_fastening_and_follow_it(tmp_path):
    session, main, second = await kralupy_tracks(tmp_path / "k.coypub")
    placed = await place(session, TURNOUT, second, STRAIGHT_STATION + 100.0, hand="left")
    params = {"id": placed["junction_id"]}
    reply, blobs = await call(session, "junction.mesh", params)
    seats = np.asarray(blobs["seats_0"]).reshape(-1, 10)
    assert reply["track"]["fastening_type"] == "tension_clamp"
    solved = _solved(session, placed["junction_id"])
    stations = {bearer.s for bearer in solved.solution.components.bearers}
    assert 2 * len(stations) <= len(seats) <= 4 * len(stations)
    assert np.linalg.norm(seats[:, 3:6], axis=1) == pytest.approx(1.0, abs=1e-5)
    assert set(np.unique(seats[:, 9])) == {0.0, 1.0}

    overrides = {"sleeper_type": "timber", "fastening_type": "rigid_plate", "rail_profile": "rail_medium"}
    lo, hi = STRAIGHT_STATION, STRAIGHT_STATION + 500.0
    await _assign(session, main, lo, hi, overrides, other_track=second)
    reply, blobs = await call(session, "junction.mesh", params)
    assert (reply["sleeper_type"], reply["track"]["fastening_type"]) == ("timber", "rigid_plate")
    lower = np.asarray(blobs["seats_0"]).reshape(-1, 10)
    assert len(lower) == len(seats)
    # the rail is 22 mm lower and its plate 20 mm higher than before
    assert np.mean(lower[:, 1] - seats[:, 1]) == pytest.approx(0.182 - 0.18, abs=1e-3)

    await _assign(session, main, lo, hi, {"fastening_type": "none"}, other_track=second)
    _reply, blobs = await call(session, "junction.mesh", params)
    assert len(np.asarray(blobs["seats_0"]).reshape(-1, 10)) == 0


async def test_a_crossing_in_paving_draws_no_bearers_and_one_on_sleepers_does():
    session, tram = await _project()
    street = await crossing_design(session, tram, STATION, 60.0, mode="trolleybus")
    placed = await place(session, STREET_CROSSING, tram, STATION, second=street)
    bearer = junction_views.MATERIALS.index("bearer")
    _reply, blobs = await call(session, "junction.mesh", {"id": placed["junction_id"]})
    assert np.any(blobs["material_0"] == bearer)

    listed = await ok(session, "section.list")
    ref = next(item["section_ref"] for item in listed["sections"] if item["name"] == "tram_embedded")
    region = {"station_from": 0.0, "station_to": 2000.0, "section_ref": ref}
    await ok(session, "section.assign", {"design_id": tram, "regions": [region]})
    reply, blobs = await call(session, "junction.mesh", {"id": placed["junction_id"]})
    assert reply["sleeper_type"] == "none"
    assert len(blobs["material_0"]) and not np.any(blobs["material_0"] == bearer)
    assert len(blobs["seats_0"]) == 0


def _solved(session, junction_id: str):
    record = junction_core.row_of(session.project, junction_id)[1]
    return junction_core.solve_record(session.project, junction_id, record)

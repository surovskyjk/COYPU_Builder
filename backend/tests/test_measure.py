"""T-202, the measure tool's backend: `measure.points` and `coypu_design.analysis.measure`.

The references are independent of the code under test: a straight's points are built from its end points
and its unit vectors, a rail-plane point from `lrs.to_xyz` (the definition of the canted track plane) and
checked to stand off the level plane, a rectangle's area and a path's length are closed forms, a snapped
station is a multiple of the step, and a formation's height comes from the section's own dimensions.

Criteria 1 to 3 and the four mutants of criterion 6 (no cant, area not closed, the snap step ignored and the
coalescing removed) are each killed by a test named in the report.
"""

from __future__ import annotations

import math
import time
from types import SimpleNamespace

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, CurveCant, evaluate_full
from coypu_design.analysis import measure
from coypu_design.analysis.measure import MeasureError, MeasureSnap, StructureEnd
from coypu_design.placement.snap import AttachTarget, Track, seed_of
from coypu_kernel.lrs import frames, to_xyz
from coypu_kernel.modes import Mode
from coypu_server import measure_views
from coypu_server.session import Session
from coypu_server.structure_scene import STATION_OUTSIDE
from fixtures.synthetic.placement import BEND_PIS, kralupy, ok, refused
from timing_budget import assert_within_budget, measuring

E0, N0, H0 = -740000.0, -1040000.0, 200.0
EXACT = 1e-9
CANT_MM = 150.0
BRIDGE = "bridge_beam_spans_max30"
LEG = (800.0, 600.0)  # the straight's run: 1000 m long, its unit vector (0.8, 0.6)
GHOST_BUDGET_MS = 1000.0 / 30.0


# --- fixtures -----------------------------------------------------------------------------------------------


async def straight_session() -> tuple[Session, str]:
    """A project with one straight design from (E0, N0) to (E0 + 800, N0 + 600), level at H0."""
    session = Session(session_id="measure", expected_token=None, hello_received=True)
    await ok(
        session,
        "project.new",
        {"crs": "EPSG:5514", "base_point": {"easting": E0, "northing": N0, "height": H0}},
    )
    created = await ok(
        session,
        "design.create",
        {
            "name": "Straight",
            "pis": [{"e": E0, "n": N0}, {"e": E0 + LEG[0], "n": N0 + LEG[1]}],
            "vpis": [{"station": 0.0, "height": H0}, {"station": 1000.0, "height": H0}],
        },
    )
    return session, created["design_id"]


async def canted_session() -> tuple[Session, str]:
    """The bend of the placement tests with 150 mm of cant on its R 500 curve, level at H0."""
    session = Session(session_id="measure-cant", expected_token=None, hello_received=True)
    await ok(
        session,
        "project.new",
        {"crs": "EPSG:5514", "base_point": {"easting": E0, "northing": N0, "height": H0}},
    )
    created = await ok(
        session,
        "design.create",
        {
            "name": "Bend",
            "pis": [{"e": E0 + e, "n": N0 + n, "radius": radius} for e, n, radius in BEND_PIS],
            "vpis": [{"station": 0.0, "height": H0}, {"station": 3000.0, "height": H0}],
            "cant": [{"pi_index": 3, "cant_mm": CANT_MM}],
        },
    )
    return session, created["design_id"]


def canted_track() -> Track:
    design = AlignmentDesign(
        id="bend",
        name="Bend",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=tuple(PI(e, n, radius) for e, n, radius in BEND_PIS),
        vpis=(VPI(0.0, H0), VPI(3000.0, H0)),
        cant=(CurveCant(3, CANT_MM),),
    )
    alignment = evaluate_full(design).alignment
    return Track("bend", alignment, seed_of(alignment))


def full_cant_station(alignment) -> float:
    """A station on the R 500 curve where the full cant applies."""
    s = np.linspace(alignment.station_start, alignment.station_end, 4001)
    fr = frames(alignment, s)
    full = s[np.abs(fr.cant_mm - CANT_MM) < 1e-9]
    assert full.size > 10
    return float(full[full.size // 2])


def point(e: float, n: float, h: float, snap: bool = False) -> dict:
    return {"e": e, "n": n, "h": h, "snap": snap}


async def revision(session: Session) -> int:
    return int((await ok(session, "project.get"))["revision"])


# --- criterion 1: exact values on a straight ----------------------------------------------------------------


async def test_a_point_3_m_beside_a_straight_has_offset_3_and_its_exact_station():
    session, design_id = await straight_session()
    ux, uy = LEG[0] / 1000.0, LEG[1] / 1000.0
    for along, side in ((400.0, 3.0), (123.456, -3.0), (999.0, 3.0)):
        e = E0 + along * ux - side * uy
        n = N0 + along * uy + side * ux
        reply = await ok(session, "measure.points", {"points": [point(e, n, H0)], "design_id": design_id})
        (at,) = reply["points"]
        assert at["design_id"] == design_id
        assert at["s"] == pytest.approx(along, abs=EXACT)
        assert at["y"] == pytest.approx(side, abs=EXACT)
        assert at["z"] == pytest.approx(0.0, abs=EXACT)
        assert at["cant_mm"] == 0.0 and at["outside"] is False
        assert (at["e"], at["n"], at["h"]) == (e, n, H0)  # a point given as it is comes back unchanged


async def test_without_a_design_a_point_is_related_to_the_nearest_within_20_m_only():
    session, design_id = await straight_session()
    near = await ok(session, "measure.points", {"points": [point(E0 + 400.0, N0 + 300.0 + 5.0, H0 + 2.0)]})
    assert near["points"][0]["design_id"] == design_id
    assert near["points"][0]["z"] == pytest.approx(2.0, abs=EXACT)
    far = await ok(session, "measure.points", {"points": [point(E0 - 500.0, N0 + 900.0, H0)]})
    assert far["points"][0]["design_id"] is None and far["points"][0]["s"] is None


# --- criterion 2: cant --------------------------------------------------------------------------------------


def test_a_point_on_the_canted_rail_plane_is_0_above_the_top_of_rail():
    """Mutant "no cant" (z read as the vertical rise, or along the level normal) fails here."""
    track = canted_track()
    s = full_cant_station(track.alignment)
    for y in (0.7175, -0.7175, 1.5, -2.6):
        on_plane = to_xyz(track.alignment, np.array([s]), y, 0.0)[0]
        level = frames(track.alignment, np.array([s])).origin[0]
        assert abs(on_plane[2] - level[2]) > 1e-3  # the rail plane is not level here
        related = measure.relate(
            "bend", track.alignment, on_plane, measure.plan_station(track.alignment, *on_plane[:2])
        )
        assert related.z == pytest.approx(0.0, abs=1e-6)
        assert related.y == pytest.approx(y, abs=1e-6)
        assert related.s == pytest.approx(s, abs=1e-6)
        assert related.cant_mm == pytest.approx(CANT_MM, abs=1e-9)
        above = to_xyz(track.alignment, np.array([s]), y, 2.5)[0]
        assert measure.relate("bend", track.alignment, above, s).z == pytest.approx(2.5, abs=1e-6)


async def test_measure_points_reads_the_height_above_the_canted_top_of_rail():
    session, design_id = await canted_session()
    track = canted_track()  # the same plan, about the origin: moved to the project's coordinates below
    s = full_cant_station(track.alignment)
    local = to_xyz(track.alignment, np.array([s]), 0.7175, 0.0)[0]
    at = (E0 + float(local[0]), N0 + float(local[1]), float(local[2]))
    reply = await ok(session, "measure.points", {"points": [point(*at)], "design_id": design_id})
    (got,) = reply["points"]
    assert got["z"] == pytest.approx(0.0, abs=1e-6)
    assert got["y"] == pytest.approx(0.7175, abs=1e-6)
    assert got["cant_mm"] == pytest.approx(CANT_MM, abs=1e-9)


def test_lrs_coordinates_round_trip_on_a_graded_canted_curve():
    design = AlignmentDesign(
        id="graded",
        name="Graded",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=tuple(PI(e, n, radius) for e, n, radius in BEND_PIS),
        vpis=(VPI(0.0, H0), VPI(3000.0, H0 + 45.0)),
        cant=(CurveCant(3, CANT_MM),),
    )
    alignment = evaluate_full(design).alignment
    s = full_cant_station(alignment)
    for y, z in ((3.0, 1.2), (-4.5, 6.0), (0.0, -0.8)):
        p = to_xyz(alignment, np.array([s]), y, z)[0]
        related = measure.relate("graded", alignment, p, measure.plan_station(alignment, *p[:2]))
        assert (related.s, related.y, related.z) == pytest.approx((s, y, z), abs=1e-9)
        assert related.outside is False


# --- criterion 3: area and length ---------------------------------------------------------------------------


RECTANGLE = ((E0, N0), (E0 + 10.0, N0), (E0 + 10.0, N0 + 20.0), (E0, N0 + 20.0))


def test_a_10_by_20_rectangle_measures_200_square_metres():
    """Mutant "area not closed" (the edge from the last vertex to the first left out) fails here."""
    e = np.array([corner[0] for corner in RECTANGLE])
    n = np.array([corner[1] for corner in RECTANGLE])
    assert measure.polygon_area(e, n) == pytest.approx(200.0, abs=EXACT)
    assert measure.polygon_area(e[::-1], n[::-1]) == pytest.approx(200.0, abs=EXACT)


async def test_measure_points_gives_a_closed_polygon_its_area_and_its_closing_side():
    session, _design_id = await straight_session()
    corners = [point(e, n, H0) for e, n in RECTANGLE]
    closed = await ok(session, "measure.points", {"points": corners, "closed": True})
    assert closed["area"] == pytest.approx(200.0, abs=EXACT)
    assert closed["closed"] is True
    assert [segment["horizontal"] for segment in closed["segments"]] == pytest.approx(
        [10.0, 20.0, 10.0, 20.0], abs=EXACT
    )
    assert closed["length"] == pytest.approx(60.0, abs=EXACT)
    open_path = await ok(session, "measure.points", {"points": corners})
    assert open_path["area"] is None and len(open_path["segments"]) == 3


async def test_a_paths_length_is_the_sum_of_its_segments():
    session, _design_id = await straight_session()
    path = [
        point(E0, N0, H0),
        point(E0 + 3.0, N0 + 4.0, H0),
        point(E0 + 3.0, N0 + 4.0, H0 + 12.0),
        point(E0 + 6.0, N0 + 8.0, H0),
    ]
    reply = await ok(session, "measure.points", {"points": path})
    lengths = [segment["length"] for segment in reply["segments"]]
    assert lengths == pytest.approx([5.0, 12.0, 13.0], abs=EXACT)
    assert reply["length"] == pytest.approx(math.fsum(lengths), abs=1e-12)
    assert reply["horizontal_length"] == pytest.approx(10.0, abs=EXACT)
    first, vertical, last = reply["segments"]
    assert (first["vertical"], first["grade"]) == (0.0, 0.0)
    assert (
        vertical["horizontal"] == 0.0
        and vertical["vertical"] == pytest.approx(12.0)
        and vertical["grade"] is None
    )
    assert last["grade"] == pytest.approx(-12.0 / 5.0, abs=EXACT)


# --- snapping -----------------------------------------------------------------------------------------------


def test_the_station_snaps_to_the_step_on_the_axis_at_the_top_of_rail():
    """Mutant "the snap step ignored" fails here."""
    track = canted_track()
    s = full_cant_station(track.alignment) + 2.345
    beside = to_xyz(track.alignment, np.array([s]), 4.2, 1.7)[0]
    request = MeasureSnap(station_step=5.0, axis=True, height_ref="top_of_rail")
    snapped = measure.snap_point(beside, request, [track])
    assert snapped.kind == measure.AXIS and snapped.track_id == "bend"
    related = measure.relate(
        "bend", track.alignment, snapped.point, measure.plan_station(track.alignment, *snapped.point[:2])
    )
    assert related.s == pytest.approx(5.0 * round(s / 5.0), abs=EXACT)
    assert abs(related.s - s) > 0.1  # the step moved it
    assert (related.y, related.z) == pytest.approx((0.0, 0.0), abs=1e-9)


def test_a_track_snap_keeps_the_offset_rounded_and_the_canted_top_of_rail():
    track = canted_track()
    s = full_cant_station(track.alignment)
    beside = to_xyz(track.alignment, np.array([s]), 2.26, 3.0)[0]
    snapped = measure.snap_point(beside, MeasureSnap(offset_step=0.5, height_ref="top_of_rail"), [track])
    assert snapped.kind == measure.TRACK
    related = measure.relate("bend", track.alignment, snapped.point, s)
    assert related.y == pytest.approx(2.5, abs=1e-9)
    assert related.z == pytest.approx(0.0, abs=1e-9)
    kept = measure.snap_point(beside, MeasureSnap(), [track])
    assert kept.point[2] == beside[2]  # no reference: the pointer's height


def test_attach_points_and_structure_ends_come_before_the_track():
    track = canted_track()
    s = 1500.0
    on_axis = to_xyz(track.alignment, np.array([s]))[0]
    target = AttachTarget(
        "mast_1", "bracket", (float(on_axis[0]) + 0.2, float(on_axis[1]), float(on_axis[2]) + 0.1)
    )
    request = MeasureSnap(attach=True, structure_ends=True)
    ends = [StructureEnd("bridge_1", "start", "bend", s), StructureEnd("bridge_1", "end", "bend", s + 300.0)]
    attached = measure.snap_point(on_axis, request, [track], [target], ends)
    assert (attached.kind, attached.target, attached.point) == (
        measure.ATTACH,
        "mast_1.bracket",
        target.position,
    )
    pointer = (float(on_axis[0]) + 1.5, float(on_axis[1]) - 1.0, float(on_axis[2]) + 4.0)
    ended = measure.snap_point(pointer, request, [track], [], ends)
    assert (ended.kind, ended.target, ended.track_id) == (measure.STRUCTURE_END, "bridge_1.start", "bend")
    assert ended.point == pytest.approx(tuple(on_axis), abs=1e-9)
    off = measure.snap_point(pointer, MeasureSnap(attach=True), [track], [], ends)
    assert off.kind == measure.TRACK


def test_a_height_that_is_not_available_keeps_the_pointer_and_says_why():
    track = canted_track()
    beside = to_xyz(track.alignment, np.array([1000.0]), 3.0, 2.0)[0]
    for reference, key in (
        ("ground", measure.GROUND_NOT_AVAILABLE),
        ("formation", measure.FORMATION_NOT_AVAILABLE),
    ):
        snapped = measure.snap_point(beside, MeasureSnap(height_ref=reference), [track])
        assert (snapped.key, snapped.point[2]) == (key, beside[2])
    grounded = measure.snap_point(
        beside, MeasureSnap(height_ref="ground"), [track], ground=lambda e, n: 187.25
    )
    assert grounded.point[2] == 187.25 and grounded.key == ""
    free = measure.snap_point((0.0, 5000.0, 9.0), MeasureSnap(height_ref="top_of_rail"), [track])
    assert (free.kind, free.key, free.point) == (measure.FREE, measure.NO_TRACK, (0.0, 5000.0, 9.0))


def test_a_bad_snap_is_refused():
    for request in (
        MeasureSnap(station_step=-1.0),
        MeasureSnap(offset_step=math.nan),
        MeasureSnap(height_ref="roof"),
    ):
        with pytest.raises(MeasureError) as refusal:
            measure.check_snap(request)
        assert refusal.value.key == measure.BAD_SNAP


async def test_the_formation_comes_from_the_designs_section():
    session, design_id = await straight_session()
    listed = (await ok(session, "section.list"))["sections"]
    single = next(s["section_ref"] for s in listed if s["name"] == "heavy_rail_ballasted_single")
    region = {"station_from": 0.0, "station_to": 1000.0, "section_ref": single}
    await ok(session, "section.assign", {"design_id": design_id, "regions": [region]})
    ux, uy = LEG[0] / 1000.0, LEG[1] / 1000.0
    pointer = point(E0 + 500.0 * ux - 2.0 * uy, N0 + 500.0 * uy + 2.0 * ux, H0 + 5.0, snap=True)
    snap = {"station_step": 1.0, "offset_step": 0.5, "height_ref": "formation"}
    reply = await ok(session, "measure.points", {"points": [pointer], "snap": snap})
    (got,) = reply["points"]
    # The section's own dimensions: 0.8 m below the rail at the axis, falling 4 % outward.
    assert got["h"] == pytest.approx(H0 - 0.8 - 2.0 * 0.04, abs=1e-9)
    assert (
        got["key"] == ""
        and got["s"] == pytest.approx(500.0, abs=EXACT)
        and got["y"] == pytest.approx(2.0, abs=EXACT)
    )


async def test_a_pointer_snaps_to_the_end_of_a_placed_structure():
    session, design_id = await canted_session()
    placed = await ok(
        session,
        "structure.place",
        {"alignment_id": design_id, "s_from": 500.0, "s_to": 800.0, "family": BRIDGE},
    )
    structure_id = placed["structure_id"]
    probe = await ok(session, "measure.points", {"points": [point(E0, N0, H0)], "design_id": design_id})
    assert probe["points"][0]["s"] == pytest.approx(0.0, abs=EXACT)
    track = canted_track()
    end = to_xyz(track.alignment, np.array([800.0]))[0]
    pointer = point(E0 + float(end[0]) + 1.2, N0 + float(end[1]) - 0.9, float(end[2]) + 6.0, snap=True)
    reply = await ok(session, "measure.points", {"points": [pointer], "snap": {"structure_ends": True}})
    (got,) = reply["points"]
    assert (got["snap_kind"], got["target"], got["design_id"]) == (
        "structure_end",
        f"{structure_id}.end",
        design_id,
    )
    assert got["s"] == pytest.approx(800.0, abs=EXACT)
    assert (got["y"], got["z"]) == pytest.approx((0.0, 0.0), abs=1e-9)
    without = await ok(session, "measure.points", {"points": [pointer]})
    assert without["points"][0]["snap_kind"] == "track"


# --- the method ---------------------------------------------------------------------------------------------


async def test_measure_points_changes_nothing_in_the_document():
    session, design_id = await straight_session()
    before = await revision(session)
    history = await ok(session, "history.list")
    for closed in (False, True):
        await ok(
            session,
            "measure.points",
            {"points": [point(*corner, H0, True) for corner in RECTANGLE], "closed": closed},
        )
    await ok(session, "measure.points", {"points": [point(E0, N0, H0)], "design_id": design_id, "seq": 7})
    assert await revision(session) == before
    assert await ok(session, "history.list") == history


async def test_a_ghost_request_a_newer_one_superseded_is_answered_superseded():
    """Mutant "the coalescing removed" fails here."""
    session, _design_id = await straight_session()
    session.project.measure_preview.seq = 100
    stale = await ok(session, "measure.points", {"points": [point(E0, N0, H0)], "seq": 99})
    assert (stale["seq"], stale["superseded"], len(stale["points"])) == (99, True, 0)
    newest = await ok(session, "measure.points", {"points": [point(E0, N0, H0)], "seq": 101})
    assert newest["superseded"] is False and len(newest["points"]) == 1
    final = await ok(session, "measure.points", {"points": [point(E0, N0, H0)]})
    assert final["superseded"] is False and final["seq"] == 0  # a request without a seq is never coalesced
    assert session.project.measure_preview.seq == 101


async def test_bad_requests_are_refused_with_their_keys():
    session, _design_id = await straight_session()
    cases = (
        ({"points": []}, "E_BAD_PARAMS", measure.BAD_POINT),
        ({"points": [point(math.inf, N0, H0)]}, "E_BAD_PARAMS", measure.BAD_POINT),
        ({"points": [point(E0, N0, H0)] * (measure.MAX_POINTS + 1)}, "E_BAD_PARAMS", measure.TOO_MANY_POINTS),
        ({"points": [point(E0, N0, H0)], "snap": {"height_ref": "roof"}}, "E_BAD_PARAMS", measure.BAD_SNAP),
        ({"points": [point(E0, N0, H0)], "design_id": "nope"}, "E_NOT_FOUND", measure.UNKNOWN_DESIGN),
    )
    for params, code, key in cases:
        error = await refused(session, "measure.points", params)
        assert (error.code.value, error.key) == (code, key), params


def test_structure_ends_skip_a_structure_that_is_not_laid_out(monkeypatch):
    row = SimpleNamespace(id="s1")
    shown = SimpleNamespace(flags=(), alignment_id="a", s_from=1.0, s_to=2.0)
    outside = SimpleNamespace(flags=(STATION_OUTSIDE,), alignment_id="a", s_from=3.0, s_to=4.0)
    monkeypatch.setattr(measure_views, "structures_of", lambda project: [(row, shown), (row, outside)])
    ends = measure_views.structure_ends(None)
    assert [(end.end, end.s) for end in ends] == [("start", 1.0), ("end", 2.0)]


async def test_a_ghost_request_on_kralupy_answers_within_a_thirtieth_of_a_second(tmp_path):
    session, design_id = await kralupy(tmp_path / "kralupy.coypub")
    (track,) = [track for track in measure_views.tracks(session.project) if track.id == design_id]
    start = float(track.alignment.station_start)
    # The client's default snaps: the structure ends among them, with a bridge to snap to.
    await ok(
        session,
        "structure.place",
        {"alignment_id": design_id, "s_from": start + 1000.0, "s_to": start + 1300.0, "family": BRIDGE},
    )
    snap = {"station_step": 1.0, "axis": True, "height_ref": "top_of_rail", "structure_ends": True}
    times: list[float] = []
    with measuring():
        for step in range(60):
            whole = math.ceil(start) + 500.0 + 7.0 * step
            s = whole + 0.3
            first = to_xyz(track.alignment, np.array([start + 400.0]))[0]
            pointer = to_xyz(track.alignment, np.array([s]), 3.1, 1.0)[0]
            params = {
                "points": [point(*map(float, first)), point(*map(float, pointer), True)],
                "snap": snap,
                "seq": step + 1,
            }
            began = time.perf_counter()
            reply = await ok(session, "measure.points", params)
            times.append((time.perf_counter() - began) * 1000.0)
            assert reply["points"][1]["s"] == pytest.approx(whole, abs=1e-9)
            assert reply["points"][0]["s"] is None  # a ghost relates its last point only
    assert_within_budget(times, GHOST_BUDGET_MS, "a ghost measure.points on Kralupy")
    final = await ok(session, "measure.points", {"points": params["points"], "snap": snap})
    assert final["points"][0]["s"] == pytest.approx(start + 400.0, abs=1e-6)

"""T-179: the corridor sweep: its stations, region transitions, span rebuilds, the budget and the surfaces.

References are closed forms (a level corridor on flat ground has areas linear in the formation width) or a
full rebuild of the same corridor, never the code under test.
"""

from __future__ import annotations

import asyncio
import itertools
import math
import sqlite3
import threading
import time
from dataclasses import replace

import numpy as np
import pytest
from websockets.asyncio.client import connect

from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    ChainageBreak,
    CurveCant,
    TransitionSpec,
    evaluate_full,
)
from coypu_design.alignment.derive import derive
from coypu_design.alignment.edits import move_pi
from coypu_design.alignment.parallel import LEFT, SpacingRule, derive_parallel_full
from coypu_design.earthworks import station_grid
from coypu_design.sections.evaluate import CorridorDesign, SectionRegion, parameters_at, section_at
from coypu_design.sections.schema import SectionError
from coypu_design.sections.surfaces import chunk_count, surface_chunks, surface_codes
from coypu_design.sections.sweep import Rebuild, displayed_grid, key_stations, sweep
from coypu_kernel.cancel import Cancelled, CancelToken
from coypu_kernel.crs import BasePoint
from coypu_kernel.modes import Mode
from coypu_protocol.codec import decode_frame
from coypu_protocol.messages import ErrorCode
from coypu_server import commands, handlers
from coypu_server.app import serve
from coypu_server.session import TerrainCache
from fixtures.synthetic.project_wire import FIXTURES
from test_document_edits import Wire
from test_job_cancel import _reply, _send
from test_parallel_tracks import _create_params
from test_sections import builtin, line_design, load, straight, user_section, whole
from timing_budget import assert_median_within_budget, assert_within_budget, measuring

ELEVATION = 200.0
GROUND = 195.0
DEPTH = 0.8
FILL = ELEVATION - DEPTH - GROUND  # 4.2 m of fill under a level formation
SLOPE = 1.5  # horizontal per vertical
TRANSITION_M = 50.0
BUDGET_MS = 13_000.0  # criterion 6, twice what T-320 asks of the machine it was measured on
BUILDS = 3
CANCEL_MS = 100.0
EARLY_CANCEL_MS = 200.0
CANCELS = 10


def flat_section(name: str, half_width: str, extra: str = "") -> str:
    """A level formation of the given half-width with plain 1:1.5 slopes: on flat ground its fill area is
    `2 * half_width * h + 1.5 * h**2` exactly."""
    return f"""\
schema: coypu/section/1
name: {name}
mode: heavy_rail
parameters:
  half_width: {half_width}
  depth: {DEPTH} m
components:
  - id: formation
    side: both
    plane: level
    points:
      - {{dx: 0 m, dy: -depth}}
      - {{code: formation_edge, dx: half_width, dy: -depth}}
    links:
      - {{from: 0, to: 1, code: formation}}
      - {{from: 0, to: 1, code: top}}
{extra}daylight:
  from: formation_edge
  max_reach_m: 60
  sample_spacing_m: 0.5
  topsoil_depth: 0.2 m
  cut: {{slope: "1:1.5"}}
  fill: {{slope: "1:1.5"}}
"""


CESS = """\
  - id: cess
    side: both
    attach: formation_edge
    plane: level
    points:
      - {dx: 0.5 m, dy: 0 m}
"""


def fill_area(half_width: float) -> float:
    return 2.0 * half_width * FILL + SLOPE * FILL**2


def flat_ground(e, n):
    return np.full(len(e), GROUND), np.zeros(len(e), dtype=np.int16)


# --- stations ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("start", "end", "spacing"), [(0.0, 1000.0, 1.0), (13.25, 18184.97, 10.0), (5.0, 7.5, 2.0)]
)
def test_round_stations_without_breaks_are_phase_ones_bit_for_bit(start, end, spacing):
    assert np.array_equal(displayed_grid(start, end, spacing), station_grid(start, end, spacing))


def test_round_stations_follow_the_displayed_chainage_after_a_break():
    breaks = (ChainageBreak(400.3, 400.3, 1000.0),)  # from 400.3 the km read 1000.0 onwards
    grid = displayed_grid(0.0, 900.0, 10.0, breaks)
    shown = np.where(grid >= 400.3, 1000.0 + grid - 400.3, grid)
    inner = grid[(grid > 0.0) & (grid < 900.0) & (grid != 400.3)]
    inner_shown = shown[(grid > 0.0) & (grid < 900.0) & (grid != 400.3)]
    assert np.allclose(inner_shown / 10.0, np.round(inner_shown / 10.0), atol=1e-9, rtol=0.0)
    assert 400.3 in grid and 0.0 in grid and 900.0 in grid
    assert np.all(np.diff(grid) <= 10.0 + 1e-9)
    assert len(inner) == 40 + 49


def test_the_sweep_never_skips_a_key_station():
    alignment = canted_profile()
    a = builtin("heavy_rail_ballasted_single")
    b = builtin("heavy_rail_ballasted_single")
    regions = (
        SectionRegion(alignment.station_start, 640.3, a),
        SectionRegion(640.3, alignment.station_end, b, transition_m=TRANSITION_M),
    )
    design = CorridorDesign(alignment, regions)
    corridor = sweep(design, spacing_m=10.0)
    stations = corridor.stations
    expected = np.concatenate(
        [
            alignment.horizontal.stations,
            alignment.vertical.key_stations(),
            alignment.cant.key_stations(),
            [640.3, 640.3 + TRANSITION_M],
        ]
    )
    expected = expected[(expected >= alignment.station_start) & (expected <= alignment.station_end)]
    assert len(alignment.cant.key_stations()) >= 4 and len(alignment.vertical.key_stations()) >= 3
    for s in expected:
        assert np.min(np.abs(stations - s)) <= 1e-9, s
    assert set(key_stations(design)) >= {640.3, 640.3 + TRANSITION_M}
    at_boundary = [x for x in corridor.sections if x.station == 640.3]
    assert [x.region for x in at_boundary] == [0, 1]  # each region has its own section at the boundary


def canted_profile():
    design = AlignmentDesign(
        id="profiled",
        name="Profiled",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=(
            PI(0.0, 0.0, None),
            PI(1000.0, 0.0, 500.0, TransitionSpec("clothoid", 100.0), TransitionSpec("clothoid", 100.0)),
            PI(1600.0, 700.0, None),
        ),
        vpis=(VPI(0.0, 200.0), VPI(700.0, 204.0, 8000.0), VPI(1500.0, 201.0)),
        cant=(CurveCant(1, 120.0),),
    )
    return evaluate_full(design).alignment


def test_explicit_stations_give_exactly_those_sections_and_progress_is_reported():
    alignment = straight()
    design = CorridorDesign(
        alignment, (whole(alignment, load(flat_section("a", "3 m"))),), heights=flat_ground
    )
    seen: list[tuple[int, int]] = []
    stations = np.array([0.0, 12.5, 500.0, 999.0])
    corridor = sweep(design, stations=stations, progress=lambda done, total: seen.append((done, total)))
    assert np.array_equal(corridor.stations, stations)
    assert seen[-1] == (4, 4)
    many = sweep(design, spacing_m=1.0, progress=lambda done, total: seen.append((done, total)))
    assert seen[-1] == (len(many.sections), len(many.sections))
    with pytest.raises(SectionError, match="spacing_m"):
        sweep(design, spacing_m=0.01)


# --- criterion 4: region transitions -----------------------------------------------------------------------


def transition_design(transition_m: float = TRANSITION_M):
    alignment = straight(1000.0, ELEVATION)
    a = load(flat_section("narrow", "3.5 m"))
    b = load(flat_section("wide", "4.5 m"))
    regions = (SectionRegion(0.0, 500.0, a), SectionRegion(500.0, 1000.0, b, transition_m=transition_m))
    return CorridorDesign(alignment, regions, heights=flat_ground)


def test_parameters_and_points_vary_linearly_over_a_transition():
    design = transition_design()
    for s in np.linspace(500.0, 560.0, 25):
        expected = 3.5 + min(1.0, (s - 500.0) / TRANSITION_M)
        assert abs(parameters_at(design, s)["half_width"] - expected) <= 1e-12
        assert abs(section_at(design, s).point("formation.L.1")[0] - expected) <= 1e-12


def test_areas_and_volumes_are_continuous_over_a_transition():
    corridor = sweep(transition_design(), spacing_m=1.0)
    for x in corridor.sections:
        width = 3.5 if x.region == 0 else 3.5 + min(1.0, (x.station - 500.0) / TRANSITION_M)
        assert abs(x.fill_area - fill_area(width)) <= 1e-9 * fill_area(width)
        assert x.cut_area == 0.0
    boundary = [x for x in corridor.sections if x.station == 500.0]
    assert len(boundary) == 2
    assert abs(boundary[0].fill_area - boundary[1].fill_area) <= 1e-9 * boundary[0].fill_area  # no step
    expected = 500.0 * fill_area(3.5) + TRANSITION_M * (fill_area(3.5) + fill_area(4.5)) / 2.0
    expected += (500.0 - TRANSITION_M) * fill_area(4.5)
    assert abs(corridor.volumes.fill_m3 - expected) <= 1e-9 * expected
    abrupt = sweep(transition_design(0.0), spacing_m=1.0)
    step = [x.fill_area for x in abrupt.sections if x.station == 500.0]
    assert step[1] - step[0] == pytest.approx(fill_area(4.5) - fill_area(3.5), rel=1e-9)
    expected = 500.0 * fill_area(3.5) + 500.0 * fill_area(4.5)
    assert abs(abrupt.volumes.fill_m3 - expected) <= 1e-9 * expected


def test_a_component_in_only_one_section_is_refused_for_a_transition_naming_it():
    alignment = straight(1000.0, ELEVATION)
    a = load(flat_section("plain", "3.5 m"))
    b = load(flat_section("with_cess", "3.5 m", CESS))
    regions = (SectionRegion(0.0, 500.0, a), SectionRegion(500.0, 1000.0, b, transition_m=TRANSITION_M))
    with pytest.raises(SectionError, match="component 'cess'") as caught:
        sweep(CorridorDesign(alignment, regions), spacing_m=10.0)
    assert "insert a region" in str(caught.value)
    abrupt = (SectionRegion(0.0, 500.0, a), SectionRegion(500.0, 1000.0, b))
    assert sweep(CorridorDesign(alignment, abrupt), spacing_m=10.0).sections


# --- criterion 5: span rebuilds ----------------------------------------------------------------------------


def long_design() -> AlignmentDesign:
    """About 10 km: a PI every 500 m, alternating 50 m to either side, R = 800 m between 60 m clothoids, on a
    profile whose VPIs lie just outside the curves PI 10 changes, so a drag of PI 10 has a span (ADR 0015 §6)
    of about 2 km."""
    pis = [PI(0.0, 0.0, None)]
    for k in range(1, 20):
        pis.append(
            PI(
                500.0 * k,
                50.0 * (k % 2),
                800.0,
                TransitionSpec("clothoid", 60.0),
                TransitionSpec("clothoid", 60.0),
            )
        )
    pis.append(PI(10000.0, 0.0, None))
    vpis = (
        VPI(0.0, 200.0),
        VPI(2000.0, 205.0, 20000.0),
        VPI(4300.0, 210.0, 20000.0),
        VPI(6300.0, 206.0, 20000.0),
        VPI(8000.0, 212.0, 20000.0),
        VPI(9950.0, 212.0),
    )
    return AlignmentDesign(
        id="long", name="Long", mode=Mode.HEAVY_RAIL, station_start=0.0, pis=tuple(pis), vpis=vpis
    )


def rolling_ground(e, n):
    return 205.0 + 6.0 * np.sin(np.asarray(e) / 700.0) + 3.0 * np.cos(np.asarray(n) / 90.0), np.zeros(
        len(e), dtype=np.int16
    )


def keep_chainage(before: AlignmentDesign, result) -> tuple[ChainageBreak, ...]:
    """The break the server adds on an edit that keeps the downstream km (ADR 0015 §6), independently: at the
    span's new end the km read what the old end read."""
    span = result.span
    return (ChainageBreak(span.after[1], span.after[1], span.before[1]),) if span.delta else ()


def test_a_pi_drag_rebuilds_only_the_sections_in_its_span():
    design = long_design()
    base = evaluate_full(design)
    section = builtin("heavy_rail_ballasted_single")
    old = CorridorDesign(base.alignment, (whole(base.alignment, section),), heights=rolling_ground)
    previous = sweep(old, spacing_m=2.0)
    result = move_pi(design, 10, 5000.0, 30.0, base)
    span = result.span
    assert 1500.0 <= span.after[1] - span.after[0] <= 2600.0  # a span of about 2 km
    assert span.delta != 0.0
    alignment = result.evaluation.alignment
    new = CorridorDesign(
        alignment,
        (whole(alignment, section),),
        heights=rolling_ground,
        chainage_breaks=keep_chainage(design, result),
    )
    incremental = sweep(new, spacing_m=2.0, rebuild=Rebuild(previous, span.after, span.delta))
    full = sweep(new, spacing_m=2.0)
    stations = incremental.stations
    in_span = int(np.count_nonzero((stations >= span.after[0] - 1e-6) & (stations <= span.after[1] + 1e-6)))
    print(
        f"span rebuild: {incremental.recomputed} of {len(stations)} sections recomputed, span "
        f"{span.after[0]:.1f}..{span.after[1]:.1f}"
    )
    assert incremental.recomputed == in_span
    assert in_span < len(stations) / 3
    assert np.array_equal(stations, full.stations)
    for name in ("cut_m3", "fill_m3", "topsoil_m3"):
        a, b = getattr(incremental.volumes, name), getattr(full.volumes, name)
        assert abs(a - b) <= 1e-9 * abs(b), name
    for x, y in zip(incremental.sections, full.sections, strict=True):
        assert abs(x.cut_area - y.cut_area) <= 1e-6 * max(1.0, y.cut_area)
        assert abs(x.fill_area - y.fill_area) <= 1e-6 * max(1.0, y.fill_area)


def test_a_rebuild_recomputes_a_section_whose_frames_changed_outside_the_span():
    alignment = straight(1000.0)
    section = load(flat_section("a", "3 m"))
    previous = sweep(
        CorridorDesign(alignment, (whole(alignment, section),), heights=flat_ground), spacing_m=10.0
    )
    lower = straight(1000.0, ELEVATION - 1.0)
    design = CorridorDesign(lower, (whole(lower, section),), heights=flat_ground)
    rebuilt = sweep(design, spacing_m=10.0, rebuild=Rebuild(previous, (400.0, 600.0), 0.0))
    assert rebuilt.recomputed == len(rebuilt.sections)


# --- criterion 6: the budget -------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def kralupy_double(kralupy):
    reference = derive(kralupy.alignment).design
    target = derive_parallel_full(reference, SpacingRule(4.0), LEFT).alignment
    alignment = evaluate_full(reference).alignment
    e0, n0 = alignment.horizontal.point(np.array([alignment.station_start]))[0]

    def heights(e, n):
        de, dn = np.asarray(e) - e0, np.asarray(n) - n0
        return 170.0 + 8.0 * np.sin(de / 400.0) + 6.0 * np.cos(dn / 300.0), np.zeros(len(de), dtype=np.int16)

    region = whole(alignment, builtin("heavy_rail_ballasted_double"), bindings={"other_track": "t2"})
    return CorridorDesign(alignment, (region,), targets={"t2": target}, heights=heights)


def _in_thread(fn):
    out: dict = {}

    def run():
        try:
            out["result"] = fn()
        except BaseException as error:  # noqa: BLE001 -- the test reads what the worker raised
            out["error"] = error

    thread = threading.Thread(target=run)
    thread.start()
    return thread, out


def test_kralupy_double_track_at_1_m_builds_within_budget_in_a_worker_thread(kralupy_double):
    times_ms: list[float] = []
    with measuring():
        for _ in range(BUILDS):
            token = CancelToken()
            started = time.perf_counter()
            thread, out = _in_thread(lambda token=token: sweep(kralupy_double, spacing_m=1.0, token=token))
            thread.join()
            times_ms.append((time.perf_counter() - started) * 1000.0)
            assert "error" not in out, out.get("error")
            corridor = out["result"]
            assert len(corridor.sections) > 18_000
            assert corridor.volumes.cut_m3 > 0.0 and corridor.volumes.fill_m3 > 0.0
    assert_median_within_budget(times_ms, BUDGET_MS, "sweep of Kralupy's double track at 1 m")


def test_kralupy_double_track_is_cancellable_within_a_tenth_of_a_second(kralupy_double):
    waits_ms: list[float] = []
    with measuring():
        for _ in range(CANCELS):
            token = CancelToken()
            seen: list[int] = []
            thread, out = _in_thread(
                lambda token=token, seen=seen: sweep(
                    kralupy_double, spacing_m=1.0, token=token, progress=lambda d, t: seen.append(d)
                )
            )
            deadline = time.perf_counter() + 10.0
            while not seen and time.perf_counter() < deadline:
                time.sleep(0.01)
            assert seen, "the sweep reported no progress"
            cancelled_at = time.perf_counter()
            token.cancel()
            thread.join()
            waits_ms.append((time.perf_counter() - cancelled_at) * 1000.0)
            assert isinstance(out.get("error"), Cancelled)
            assert "result" not in out
    assert_within_budget(waits_ms, CANCEL_MS, "a cancelled sweep's end", inclusive=True)


@pytest.mark.parametrize("uniform", [True, False], ids=["uniform", "adaptive"])
def test_a_cancel_soon_after_the_start_of_a_build_is_answered_at_once(kralupy_double, uniform):
    """Before the first progress report a build lays out its stations: it reads the second track, finds the
    ramps and, spacing them adaptively, sets sections of its own (T-320). A cancel 20 ms after the start waits
    for none of it."""
    waits_ms: list[float] = []
    with measuring():
        for _ in range(CANCELS):
            token = CancelToken()
            design = replace(kralupy_double, pivot=None, alignment=replace(kralupy_double.alignment))
            thread, out = _in_thread(
                lambda token=token, design=design: sweep(design, spacing_m=1.0, token=token, uniform=uniform)
            )
            time.sleep(0.02)
            cancelled_at = time.perf_counter()
            token.cancel()
            thread.join()
            waits_ms.append((time.perf_counter() - cancelled_at) * 1000.0)
            assert isinstance(out.get("error"), Cancelled)
    assert_within_budget(waits_ms, EARLY_CANCEL_MS, "an early cancelled sweep's end", inclusive=True)


def test_a_cancel_is_looked_for_between_the_groups_of_a_chunk(kralupy_double):
    """A chunk of 512 stations is looked at several times while its groups are laid and its sections put
    together (T-320): checked only between chunks, a cancel waited for all of them."""

    class Counting(CancelToken):
        checks = 0

        def check(self) -> None:
            Counting.checks += 1
            super().check()

    done: list[int] = []
    sweep(kralupy_double, spacing_m=1.0, token=Counting(), progress=lambda d, t: done.append(d))
    assert Counting.checks > 8 * len(done), f"{Counting.checks} checks in {len(done)} chunks"


# --- surfaces ----------------------------------------------------------------------------------------------


def test_the_top_surface_covers_the_finished_ground_between_sections():
    alignment = straight(1000.0, ELEVATION)
    section = load(flat_section("a", "3 m"))
    corridor = sweep(
        CorridorDesign(alignment, (whole(alignment, section),), heights=flat_ground), spacing_m=5.0
    )
    assert surface_codes(corridor.sections) == ("formation", "slope", "top")
    count = chunk_count(corridor.sections, 250.0)
    assert count == 4
    chunks = surface_chunks(corridor.sections, "top", 250.0)
    assert [c.chunk_index for c in chunks] == list(range(count))
    run = 3.0 + SLOPE * FILL  # each slope's horizontal run to the ground
    plan_area = 0.0
    for chunk in chunks:
        tri = chunk.vertices[chunk.indices].reshape(-1, 3, 3)
        cross = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        assert np.all(cross[:, 2] >= 0.0)  # counter-clockwise from above, facing up
        plan_area += float(np.sum(cross[:, 2]) / 2.0)
        assert np.allclose(np.linalg.norm(chunk.normals, axis=1), 1.0)
        assert np.all(np.abs(chunk.vertices[:, :2]) < 260.0)  # tile-local
        assert np.array_equal(chunk.tile_origin, np.round(chunk.tile_origin))
    assert abs(plan_area - 1000.0 * 2.0 * run) <= 1e-6 * plan_area
    one = surface_chunks(corridor.sections, "top", 250.0, chunk_index=2)
    assert len(one) == 1 and np.array_equal(one[0].vertices, chunks[2].vertices)
    formation = surface_chunks(corridor.sections, "formation", 250.0)
    area = 0.0
    for chunk in formation:
        tri = chunk.vertices[chunk.indices].reshape(-1, 3, 3)
        area += float(np.sum(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])[:, 2]) / 2.0)
    assert abs(area - 1000.0 * 6.0) <= 1e-6 * 6000.0
    with pytest.raises(ValueError, match="chunk_index"):
        surface_chunks(corridor.sections, "top", 250.0, chunk_index=4)
    assert math.isfinite(plan_area)


# --- over the wire (Part B): corridor.build as a job, staleness, the reads --------------------------------

KRALUPY_XML = FIXTURES / "kralupy" / "kralupy_neratovice_092.xml"
HELLO = {"client": "pytest", "client_version": "0"}
FLAT = flat_section("flat", "3 m")


@pytest.fixture
async def server_url():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


class Ground:
    """An analytic bare ground in place of the terrain stack."""

    surface_model = ()

    def __init__(self, fn) -> None:
        self.fn = fn

    def heights_and_source(self, e, n, *, bare_ground: bool = False):
        e = np.asarray(e, dtype=np.float64)
        n = np.asarray(n, dtype=np.float64)
        return np.broadcast_to(self.fn(e, n), e.shape).astype(np.float64), np.zeros(e.shape, dtype=np.int16)


def use_ground(monkeypatch, fn) -> None:
    """The project's own terrain cache (of no sources) takes `fn` as its stack, so the terrain revision a read
    compares is the one the build was given."""

    async def ensure(session, project):
        cache = project.terrain_cache()
        cache.stack = Ground(fn)
        return cache

    monkeypatch.setattr(handlers, "_ensure_terrain", ensure)


def rolling(e, n):
    return 170.0 + 8.0 * np.sin(e / 400.0) + 6.0 * np.cos(n / 300.0)


def flat(e, n):
    return np.full(e.shape, GROUND)


async def kralupy_double_track(ok) -> str:
    """Kralupy's alignment derived into a design, a parallel track 4 m to its left, and the double-track
    section over the whole reference, bound to it. `ok(method, params)` answers a call."""
    await ok("project.new", {"crs": "EPSG:5514"})
    imported = await ok("import.landxml", {"path": str(KRALUPY_XML)})
    alignment_id = imported["alignments"][0]["alignment_id"]
    reference = (await ok("design.derive", {"alignment_id": alignment_id}))["design_id"]
    parallel = {"reference_id": reference, "side": 1, "rule": {"d": 4.0}}
    other = (await ok("design.add_parallel", parallel))["design_id"]
    listed = (await ok("section.list"))["sections"]
    double = next(s["section_ref"] for s in listed if s["name"] == "heavy_rail_ballasted_double")
    info = {a["alignment_id"]: a for a in (await ok("project.get"))["alignments"]}[reference]
    region = {
        "station_from": info["station_start"],
        "station_to": info["station_end"],
        "section_ref": double,
        "bindings": {"other_track": other},
    }
    await ok("section.assign", {"design_id": reference, "regions": [region]})
    return reference


def _journal(wire) -> list:
    conn = sqlite3.connect(wire.project.working.path)
    try:
        return conn.execute("SELECT seq, command FROM history ORDER BY seq").fetchall()
    finally:
        conn.close()


async def test_corridor_build_of_kralupys_double_track_at_1_m_is_a_job_within_budget(monkeypatch):
    """Each build is in a project of its own: a second one in the same project recomputes nothing."""
    use_ground(monkeypatch, rolling)
    times_ms: list[float] = []
    params = {"spacing_m": 1.0, "uniform": True, "job_id": "build-1"}
    for _ in range(BUILDS):
        wire = Wire()
        reference = await kralupy_double_track(wire.ok)
        started, journal = wire.project.revision, _journal(wire)
        with measuring():
            began = time.perf_counter()
            reply, _blobs, _events = await wire.call("corridor.build", {"design_id": reference, **params})
            times_ms.append((time.perf_counter() - began) * 1000.0)
        assert reply.type == "res", reply.error
        built = reply.result
        assert built["started_revision"] == started and built["revision"] == started
        assert built["section_count"] > 18_000 and built["recomputed"] == built["section_count"]
        assert built["volumes"]["cut_m3"] > 0.0 and built["volumes"]["fill_m3"] > 0.0
        assert "top" in built["codes"] and built["chunk_count"] > 70
        assert wire.project.revision == started and _journal(wire) == journal  # a build records nothing
    assert_median_within_budget(times_ms, BUDGET_MS, "corridor.build of Kralupy's double track at 1 m")


async def test_job_cancel_stops_kralupys_corridor_build_within_a_tenth_of_a_second_and_it_keeps_nothing(
    server_url, monkeypatch
):
    use_ground(monkeypatch, rolling)
    ids = itertools.count(1)
    async with connect(server_url) as ws:

        async def ok(method, params=None):
            request_id = f"r{next(ids)}"
            await _send(ws, request_id, method, params)
            reply = await _reply(ws, request_id)
            assert reply.type == "res", reply.error
            return reply.result

        await ok("session.hello", HELLO)
        reference = await kralupy_double_track(ok)
        project, journal = await ok("project.get"), await ok("history.list")
        waits_ms: list[float] = []
        for job_id in (f"b-{number}" for number in range(CANCELS)):
            params = {"design_id": reference, "spacing_m": 1.0, "job_id": job_id}
            await _send(ws, job_id, "corridor.build", params)
            async with asyncio.timeout(30):
                while True:
                    envelope, _tail = decode_frame(await ws.recv_unfiltered())
                    if envelope.type == "evt" and envelope.method == "job.progress":
                        assert envelope.result["job_id"] == job_id and envelope.result["phase"] == "sections"
                        break
                    assert envelope.id != job_id, "the build ended before it reported any progress"
            cancelled_at = time.perf_counter()
            await _send(ws, f"cancel-{job_id}", "job.cancel", {"job_id": job_id})
            cancel = await _reply(ws, f"cancel-{job_id}")
            build = await _reply(ws, job_id)
            waits_ms.append((time.perf_counter() - cancelled_at) * 1000.0)
            assert cancel.type == "res" and cancel.result == {"cancelled": True}
            assert (build.type, build.error.code) == ("err", ErrorCode.CANCELLED)
            assert build.error.message == "'corridor.build' was cancelled"
        assert await ok("project.get") == project and await ok("history.list") == journal
        await _send(ws, "v", "corridor.volumes", {"design_id": reference})
        kept = await _reply(ws, "v")
        assert (kept.type, kept.error.code) == ("err", ErrorCode.NOT_FOUND)  # nothing was kept
    assert_within_budget(waits_ms, CANCEL_MS, "a cancelled corridor.build's reply", inclusive=True)


async def _line_with_flat_section(wire, monkeypatch, tmp_path) -> tuple[str, float, float, str]:
    ref = user_section(monkeypatch, tmp_path, FLAT, "flat.yaml")
    design_id, start, end = await line_design(wire)
    region = {"station_from": start, "station_to": end, "section_ref": ref}
    await wire.ok("section.assign", {"design_id": design_id, "regions": [region]})
    return design_id, start, end, ref


async def test_a_built_corridor_is_stale_once_the_design_its_sections_or_the_terrain_move(
    monkeypatch, tmp_path
):
    use_ground(monkeypatch, flat)
    wire = Wire()
    design_id, start, end, ref = await _line_with_flat_section(wire, monkeypatch, tmp_path)
    missing = await wire.refused("corridor.volumes", {"design_id": design_id}, "E_NOT_FOUND")
    assert "corridor.build" in missing
    build = {"design_id": design_id, "spacing_m": 5.0}
    first = await wire.ok("corridor.build", build)
    volumes = await wire.ok("corridor.volumes", {"design_id": design_id})
    assert volumes["stale"] is False and volumes["revision"] == wire.project.revision == first["revision"]
    exact = fill_area(3.0) * (end - start)  # one area all along: average end area is exact
    assert abs(volumes["volumes"]["fill_m3"] - exact) <= 1e-9 * exact
    assert volumes["volumes"]["cut_m3"] == 0.0

    edit = {"kind": "move_pi", "index": 1, "e": 1500.0, "n": 8.0}
    first_span = (await wire.ok("design.edit", {"design_id": design_id, "edit": edit}))["span"]
    assert (await wire.ok("corridor.volumes", {"design_id": design_id}))["stale"] is True
    mesh = await wire.ok("corridor.surface_mesh", {"design_id": design_id, "code": "top", "chunk_index": 0})
    assert mesh["stale"] is True
    rebuilt = await wire.ok("corridor.build", build)
    assert rebuilt["revision"] == wire.project.revision
    assert (await wire.ok("corridor.volumes", {"design_id": design_id}))["stale"] is False

    await wire.ok("history.undo")  # the design goes back: no longer the design this corridor was built on
    assert (await wire.ok("corridor.volumes", {"design_id": design_id}))["stale"] is True
    await wire.ok("history.redo")
    assert (await wire.ok("corridor.volumes", {"design_id": design_id}))["stale"] is False
    (now,) = wire.project.design_entry(design_id).section_regions
    assert now.station_to == end + first_span["delta"]  # the region followed the edit to the new end
    region = {"station_from": start, "station_to": now.station_to, "section_ref": ref}
    region["parameter_overrides"] = {"half_width": "4 m"}
    await wire.ok("section.assign", {"design_id": design_id, "regions": [region]})
    assert (await wire.ok("corridor.volumes", {"design_id": design_id}))["stale"] is True
    await wire.ok("history.undo")
    assert (await wire.ok("corridor.volumes", {"design_id": design_id}))["stale"] is False
    wire.project.terrain = TerrainCache(fingerprint=wire.project.terrain.fingerprint)  # a new revision
    assert (await wire.ok("corridor.volumes", {"design_id": design_id}))["stale"] is True


async def test_a_build_after_a_pi_drag_recomputes_only_the_sections_in_its_span(monkeypatch, tmp_path):
    use_ground(monkeypatch, flat)
    ref = user_section(monkeypatch, tmp_path, FLAT, "flat.yaml")
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    design_id = (await wire.ok("design.create", _create_params(long_design())))["design_id"]
    info = {a["alignment_id"]: a for a in (await wire.ok("project.get"))["alignments"]}[design_id]
    region = {"station_from": info["station_start"], "station_to": info["station_end"], "section_ref": ref}
    await wire.ok("section.assign", {"design_id": design_id, "regions": [region]})
    build = {"design_id": design_id, "spacing_m": 5.0, "uniform": True}
    await wire.ok("corridor.build", build)
    edit = {"kind": "move_pi", "index": 10, "e": 5000.0, "n": 30.0}
    reply = await wire.ok("design.edit", {"design_id": design_id, "edit": edit, "keep_chainage": True})
    span = reply["span"]
    assert span["delta"] != 0.0 and span["after_end"] - span["after_start"] <= 2600.0
    rebuilt = await wire.ok("corridor.build", build)
    stations = wire.project.corridors[design_id].corridor.stations
    lo, hi = span["after_start"] - 1e-6, span["after_end"] + 1e-6
    in_span = int(np.count_nonzero((stations >= lo) & (stations <= hi)))
    print(f"\nserver span rebuild: {rebuilt['recomputed']} of {rebuilt['section_count']} sections recomputed")
    assert rebuilt["recomputed"] == in_span < rebuilt["section_count"] / 3
    wire.project.corridors.clear()
    full = await wire.ok("corridor.build", build)
    assert full["recomputed"] == full["section_count"] == rebuilt["section_count"]
    for name in ("cut_m3", "fill_m3", "topsoil_m3"):
        assert rebuilt["volumes"][name] == pytest.approx(full["volumes"][name], rel=1e-9, abs=1e-9)
    again = await wire.ok("corridor.build", build)
    assert again["recomputed"] == 0  # nothing moved since


async def test_a_group_of_two_design_edits_appends_both_spans_to_the_corridor_build(monkeypatch, tmp_path):
    """T-200 item 1: the edits of a `group` block commit as one entry when the block ends, and their spans go
    to the design's corridor build then, through the path a single commit takes, so the next build recomputes
    the sections in both spans."""
    use_ground(monkeypatch, flat)
    ref = user_section(monkeypatch, tmp_path, FLAT, "flat.yaml")
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    design_id = (await wire.ok("design.create", _create_params(long_design())))["design_id"]
    info = {a["alignment_id"]: a for a in (await wire.ok("project.get"))["alignments"]}[design_id]
    region = {"station_from": info["station_start"], "station_to": info["station_end"], "section_ref": ref}
    await wire.ok("section.assign", {"design_id": design_id, "regions": [region]})
    build = {"design_id": design_id, "spacing_m": 5.0}
    await wire.ok("corridor.build", build)
    entries = len(_journal(wire))
    replies = []
    async with commands.group("two drags"):
        for index, offset in ((4, 20.0), (14, 30.0)):
            edit = {"kind": "move_pi", "index": index, "e": 500.0 * index, "n": offset}
            replies.append(await wire.ok("design.edit", {"design_id": design_id, "edit": edit}))
        assert wire.project.corridors[design_id].spans == []  # nothing is committed inside the block
    assert len(_journal(wire)) == entries + 1
    got = [(span.after, span.delta) for span in wire.project.corridors[design_id].spans]
    want = [((r["span"]["after_start"], r["span"]["after_end"]), r["span"]["delta"]) for r in replies]
    assert got == want and len(got) == 2
    assert wire.session.pending_change is not None
    assert [(span.after, span.delta) for span in wire.session.pending_change.spans] == want


async def test_corridor_surface_mesh_is_tile_local_float32_in_godot_axes_wound_clockwise(
    monkeypatch, tmp_path
):
    use_ground(monkeypatch, flat)
    wire = Wire()
    design_id, _start, _end, _ref = await _line_with_flat_section(wire, monkeypatch, tmp_path)
    built = await wire.ok("corridor.build", {"design_id": design_id, "spacing_m": 5.0})
    assert built["codes"] == ["formation", "slope", "top"]
    sections = wire.project.corridors[design_id].corridor.sections
    domain = surface_chunks(sections, "top")
    base = wire.project.base_point or BasePoint(0.0, 0.0, 0.0)
    reply, blobs, _events = await wire.call("corridor.surface_mesh", {"design_id": design_id, "code": "top"})
    assert reply.type == "res", reply.error
    chunks = reply.result["chunks"]
    assert len(chunks) == reply.result["chunk_count"] == built["chunk_count"] == len(domain)
    for info, chunk in zip(chunks, domain, strict=True):
        i = info["chunk_index"]
        e0, n0, h0 = chunk.tile_origin
        assert info["tile_origin"] == [e0 - base.easting, h0 - base.height, -(n0 - base.northing)]
        vertices, normals = blobs[f"vertices_{i}"], blobs[f"normals_{i}"]
        indices = blobs[f"indices_{i}"]
        assert vertices.dtype == np.float32 and normals.dtype == np.float32 and indices.dtype == np.int32
        de, dn, dh = chunk.vertices.T
        assert np.array_equal(vertices, np.column_stack([de, dh, -dn]).astype(np.float32))
        assert np.all(np.abs(vertices[:, [0, 2]]) < 260.0)  # tile-local
        tri = vertices[indices].reshape(-1, 3, 3).astype(np.float64)
        winding = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        facing = np.einsum("ij,ij->i", winding, normals[indices[0::3]].astype(np.float64))
        assert np.all(facing < 0.0)  # clockwise seen from the normal's side: Godot's front face
    params = {"design_id": design_id, "code": "x"}
    unknown = await wire.refused("corridor.surface_mesh", params, "E_NOT_FOUND")
    assert "no surface 'x'" in unknown
    params = {"design_id": design_id, "code": "top", "chunk_index": len(domain)}
    await wire.refused("corridor.surface_mesh", params, "E_NOT_FOUND")


async def test_corridor_section_is_the_section_at_a_station_on_the_current_design(monkeypatch, tmp_path):
    use_ground(monkeypatch, flat)
    wire = Wire()
    design_id, start, end, ref = await _line_with_flat_section(wire, monkeypatch, tmp_path)
    x = await wire.ok("corridor.section", {"design_id": design_id, "station": start + 200.0})
    run = 3.0 + SLOPE * FILL  # the straight before the curve: each slope reaches the ground at this offset
    assert x["section_ref"] == ref and x["region"] == 0 and x["flags"] == 0
    assert x["daylight_kind"] == ["fill", "fill"]
    assert abs(x["daylight_offset"][0] - run) <= 1e-9 and abs(x["daylight_offset"][1] + run) <= 1e-9
    assert abs(x["fill_area"] - fill_area(3.0)) <= 1e-9 * fill_area(3.0) and x["cut_area"] == 0.0
    assert x["ground_h"] == GROUND and all(h == GROUND for h in x["ground_height"])
    assert x["parameters"] == {"half_width": 3.0, "depth": DEPTH}
    assert len(x["links"]) == len(x["link_code"]) and len(x["offset"]) == len(x["code"])
    outside = {"design_id": design_id, "station": end + 10.0}
    assert "no section is assigned" in await wire.refused("corridor.section", outside)

"""T-205 C: adaptive section spacing. The corridor sweep puts a section at each key station and region
boundary, at most 1 m apart at a change and at most 5 m apart where nothing changes. Its volumes per 100 m bin
agree with the 1 m build within 0.5 % of the bin (of the largest bin for a small one), and its daylight lines
agree within 0.05 m in plan. The 1 m build stays available as `uniform: True`.
"""

from __future__ import annotations

import statistics
import time

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import evaluate_full
from coypu_design.alignment.derive import derive
from coypu_design.alignment.parallel import LEFT, SpacingRule, derive_parallel_full
from coypu_design.sections.evaluate import CorridorDesign, SectionRegion
from coypu_design.sections.sweep import COARSE_SPACING_M, key_stations, sweep
from coypu_design.sections.volumes import binned_volumes
from test_corridor_sweep import (
    ELEVATION,
    FLAT,
    TRANSITION_M,
    canted_profile,
    flat,
    flat_ground,
    flat_section,
    kralupy_double_track,
    long_design,
    rolling,
    rolling_ground,
    transition_design,
    use_ground,
)
from test_document_edits import Wire
from test_parallel_tracks import _create_params
from test_sections import builtin, load, straight, user_section, whole
from timing_budget import assert_median_within_budget, measuring

BIN_M = 100.0
BIN_TOLERANCE = 0.005  # of the bin, or of the largest bin for a bin that is small (below 1 %)
SMALL_BIN_SHARE = 0.01
DAYLIGHT_TOLERANCE_M = 0.05
SEVEN_SECONDS_MS = 7000.0  # twice what T-320 asks of the machine it was measured on
TIMING_REPEATS = 3
ONE_METRE = 1.0


def _bound_text(worst: tuple[float, float, float]) -> str:
    bin_error, significant, daylight = worst
    return (
        f"worst bin {bin_error:.4%}, worst significant bin {significant:.4%}, worst daylight {daylight:.4f} m"
    )


def _bins(corridor):
    stations = corridor.stations
    regions = corridor.regions
    cut = np.array([s.cut_area for s in corridor.sections])
    fill = np.array([s.fill_area for s in corridor.sections])
    flags = np.array([s.flags for s in corridor.sections])
    return binned_volumes(stations, regions, cut, fill, flags, BIN_M)


def _daylight_points(corridor, side: int) -> np.ndarray:
    return np.array(
        [
            [
                s.centre[0] + s.daylight_offset[side] * s.across[0],
                s.centre[1] + s.daylight_offset[side] * s.across[1],
            ]
            for s in corridor.sections
        ]
    )


def assert_error_bound(uniform, adaptive, label: str) -> tuple[float, float, float]:
    """The volumes per bin and the daylight lines of `adaptive` agree with `uniform` within the bound. Returns
    the worst bin error (against the bin, or the largest bin's 1 % for a small one), the worst plain
    relative error over the bins holding at least 1 % of the largest bin, and the worst daylight deviation."""
    ub, ab = _bins(uniform), _bins(adaptive)
    assert len(ub) == len(ab), label
    worst_bin = 0.0
    worst_significant = 0.0
    for quantity in ("cut_m3", "fill_m3"):
        biggest = max(abs(getattr(b, quantity)) for b in ub)
        for u, a in zip(ub, ab, strict=True):
            reference = abs(getattr(u, quantity))
            scale = max(reference, SMALL_BIN_SHARE * biggest)
            if scale <= 1e-9:
                continue
            difference = abs(getattr(a, quantity) - getattr(u, quantity))
            worst_bin = max(worst_bin, difference / scale)
            if reference >= SMALL_BIN_SHARE * biggest:
                worst_significant = max(worst_significant, difference / reference)
    assert worst_bin <= BIN_TOLERANCE, f"{label}: a bin differs by {worst_bin:.4%} of its bin"
    u_st = uniform.stations
    a_st = adaptive.stations
    worst_day = 0.0
    for side in range(2):
        pu = _daylight_points(uniform, side)
        pa = _daylight_points(adaptive, side)
        ok_u = np.all(np.isfinite(pu), axis=1)
        ok_a = np.all(np.isfinite(pa), axis=1)
        if not ok_u.any() or not ok_a.any():
            continue
        for comp in range(2):
            # the adaptive line is drawn straight between its sections, as the surface mesh is
            drawn = np.interp(u_st[ok_u], a_st[ok_a], pa[ok_a, comp])
            worst_day = max(worst_day, float(np.max(np.abs(drawn - pu[ok_u, comp]))))
    assert worst_day <= DAYLIGHT_TOLERANCE_M, (
        f"{label}: a daylight line is {worst_day:.4f} m from the 1 m build"
    )
    return worst_bin, worst_significant, worst_day


def _straight_two_regions() -> CorridorDesign:
    alignment = straight(1000.0, ELEVATION)
    narrow = load(flat_section("narrow", "3.5 m"))
    wide = load(flat_section("wide", "4.5 m"))
    regions = (
        SectionRegion(0.0, 640.3, narrow),
        SectionRegion(640.3, 1000.0, wide, transition_m=TRANSITION_M),
    )
    return CorridorDesign(alignment, regions, heights=flat_ground)


def _two_regions():
    alignment = canted_profile()
    a = builtin("heavy_rail_ballasted_single")
    b = builtin("heavy_rail_ballasted_single")
    regions = (
        SectionRegion(alignment.station_start, 640.3, a),
        SectionRegion(640.3, alignment.station_end, b, transition_m=TRANSITION_M),
    )
    return CorridorDesign(alignment, regions)


def test_the_spacing_skips_no_section_boundary():
    """Mutant "the spacing skips a section boundary": every key station of the design (the horizontal and
    vertical key stations, the cant's, each region boundary and the end of its transition) has a section at
    its exact station. On a quiet straight with the same boundary the adaptive sweep is coarser than the 1 m
    build, so the check is not vacuous."""
    design = _two_regions()
    adaptive = sweep(design, spacing_m=1.0, uniform=False)
    stations = adaptive.stations
    keys = key_stations(design)
    assert {640.3, 640.3 + TRANSITION_M} <= set(np.round(keys, 9))
    for s in keys[(keys >= design.alignment.station_start) & (keys <= design.alignment.station_end)]:
        assert np.min(np.abs(stations - s)) <= 1e-9, s
    at_boundary = [x for x in adaptive.sections if x.station == 640.3]
    assert [x.region for x in at_boundary] == [0, 1]
    quiet = _straight_two_regions()
    quiet_adaptive = sweep(quiet, spacing_m=1.0, uniform=False)
    quiet_uniform = sweep(quiet, spacing_m=1.0)
    assert len(quiet_adaptive.sections) < len(quiet_uniform.sections) / 2
    for s in (640.3, 640.3 + TRANSITION_M):
        assert np.min(np.abs(quiet_adaptive.stations - s)) <= 1e-9, s


def test_the_spacing_is_at_most_five_metres_on_straights_and_one_metre_at_a_transition():
    design = transition_design()
    corridor = sweep(design, spacing_m=10.0, uniform=False)
    stations = corridor.stations
    gaps = np.diff(stations)
    straight = gaps[stations[1:] <= 500.0 - 1e-9]
    assert straight.max() <= COARSE_SPACING_M + 1e-9
    near = gaps[(stations[:-1] >= 500.0 - 1e-9) & (stations[1:] <= 500.0 + TRANSITION_M + 1e-9)]
    assert near.max() <= ONE_METRE + 1e-9
    for s in (500.0, 500.0 + TRANSITION_M):
        assert np.min(np.abs(stations - s)) <= 1e-9, s


def test_the_adaptive_build_meets_the_error_bound_on_the_synthetic_fixtures():
    """The error bound against the 1 m build on each synthetic fixture: a 10 km line on rolling ground, and a
    straight with a transition between two sections."""
    long = long_design()
    base = evaluate_full(long)
    section = builtin("heavy_rail_ballasted_single")
    rolling = CorridorDesign(base.alignment, (whole(base.alignment, section),), heights=rolling_ground)
    worst = assert_error_bound(
        sweep(rolling, spacing_m=1.0),
        sweep(rolling, spacing_m=1.0, uniform=False),
        "long design, rolling ground",
    )
    print(f"\nlong design: {_bound_text(worst)}")
    straight_design = transition_design()
    worst = assert_error_bound(
        sweep(straight_design, spacing_m=1.0),
        sweep(straight_design, spacing_m=1.0, uniform=False),
        "straight with a transition",
    )
    print(f"straight with a transition: {_bound_text(worst)}")


def _kralupy_double(kralupy):
    reference = derive(kralupy.alignment).design
    target = derive_parallel_full(reference, SpacingRule(4.0), LEFT).alignment
    alignment = evaluate_full(reference).alignment
    e0, n0 = alignment.horizontal.point(np.array([alignment.station_start]))[0]

    def heights(e, n):
        de, dn = np.asarray(e) - e0, np.asarray(n) - n0
        return 170.0 + 8.0 * np.sin(de / 400.0) + 6.0 * np.cos(dn / 300.0), np.zeros(len(de), dtype=np.int16)

    region = whole(alignment, builtin("heavy_rail_ballasted_double"), bindings={"other_track": "t2"})
    return CorridorDesign(alignment, (region,), targets={"t2": target}, heights=heights)


def test_the_kralupy_adaptive_build_meets_the_error_bound(kralupy):
    """AC 5, the bound on the Kralupy fixture: the double track's cut and fill per 100 m bin, and its daylight
    lines, against `corridor.build {uniform: true}`, which is the 1 m build."""
    design = _kralupy_double(kralupy)
    uniform = sweep(design, spacing_m=1.0)
    adaptive = sweep(design, spacing_m=1.0, uniform=False)
    worst = assert_error_bound(uniform, adaptive, "Kralupy double track")
    print(
        f"\nKralupy double track: {len(uniform.sections)} sections at 1 m, "
        f"{len(adaptive.sections)} adaptive; "
        f"{_bound_text(worst)}"
    )


async def _timed_kralupy_builds(monkeypatch, uniform: bool) -> list[float]:
    """Three full `corridor.build` requests of the Kralupy double track through the wire (the handler, the
    sweep, the surfaces and the volumes), each on a cleared corridor, in milliseconds."""
    use_ground(monkeypatch, rolling)
    wire = Wire()
    reference = await kralupy_double_track(wire.ok)
    times_ms: list[float] = []
    with measuring():
        for index in range(TIMING_REPEATS):
            wire.project.corridors.clear()
            began = time.perf_counter()
            reply, _blobs, _events = await wire.call(
                "corridor.build",
                {"design_id": reference, "spacing_m": 1.0, "uniform": uniform, "job_id": f"timing-{index}"},
            )
            times_ms.append((time.perf_counter() - began) * 1000.0)
            assert reply.type == "res", reply.error
    return times_ms


async def test_the_kralupy_corridor_build_takes_at_most_seven_seconds_median_of_three(monkeypatch):
    """AC 5, the time: the full `corridor.build` of the Kralupy double track with adaptive spacing takes at
    most seven seconds, its median of three samples as one series. The series runs under the machine lock."""
    times_ms = await _timed_kralupy_builds(monkeypatch, uniform=False)
    print(f"\nadaptive corridor.build samples (ms): {[round(t) for t in times_ms]}")
    assert_median_within_budget(times_ms, SEVEN_SECONDS_MS, "adaptive Kralupy corridor.build")


async def test_the_kralupy_corridor_build_at_one_metre_is_timed_for_the_comparison(monkeypatch):
    """The 1 m build (`uniform: true`), the before figure of AC 5: its three samples are reported, not
    judged."""
    times_ms = await _timed_kralupy_builds(monkeypatch, uniform=True)
    print(
        f"\nuniform 1 m corridor.build samples (ms): {[round(t) for t in times_ms]}, median "
        f"{statistics.median(times_ms):.0f}"
    )


@pytest.mark.parametrize("uniform", [False, True])
async def test_the_server_builds_adaptively_unless_uniform_is_asked(monkeypatch, tmp_path, uniform):
    use_ground(monkeypatch, flat)
    ref = user_section(monkeypatch, tmp_path, FLAT, "flat.yaml")
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    design_id = (await wire.ok("design.create", _create_params(long_design())))["design_id"]
    info = {a["alignment_id"]: a for a in (await wire.ok("project.get"))["alignments"]}[design_id]
    region = {"station_from": info["station_start"], "station_to": info["station_end"], "section_ref": ref}
    await wire.ok("section.assign", {"design_id": design_id, "regions": [region]})
    built = await wire.ok("corridor.build", {"design_id": design_id, "spacing_m": 1.0, "uniform": uniform})
    spacing = np.diff(wire.project.corridors[design_id].corridor.stations)
    if uniform:
        assert spacing.max() <= ONE_METRE + 1e-9
        assert built["section_count"] >= 10001
    else:
        assert spacing.max() <= COARSE_SPACING_M + 1e-9
        assert built["section_count"] < 10001
    assert len(built["chunk_keys"]) == built["chunk_count"]

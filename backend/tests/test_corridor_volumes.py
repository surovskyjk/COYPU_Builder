"""T-179: corridor volumes by average end area, Phase 1 equivalence on Kralupy, and open sides.

References: Phase 1's `alignment.ground_profile` computation (`earthworks.ground_profile`) for criterion 1;
closed forms for the rest (a linear area integrates exactly, a planar ground meets a slope at a solvable
offset, a fill that never reaches the ground has a closed-form area to the reach).
"""

from __future__ import annotations

import numpy as np
import pytest

from coypu_design.earthworks import (
    BASIS_CORRIDOR,
    FLAG_NO_GROUND,
    FLAG_OPEN_SIDE,
    FormationTemplate,
    GroundProfile,
    end_area_volume,
    ground_profile,
    station_grid,
    with_corridor_areas,
)
from coypu_design.sections.evaluate import CorridorDesign, section_at
from coypu_design.sections.sweep import sweep
from coypu_design.sections.volumes import average_end_area, corridor_volumes
from coypu_kernel.lrs import frames
from test_corridor_sweep import FILL, FLAT, fill_area, flat, use_ground
from test_document_edits import Wire
from test_sections import PHASE_ONE, line_design, load, straight, user_section, whole

AREA_REL = 1e-6  # criterion 1
DAYLIGHT_TOL_M = 1e-9  # criterion 1
SLOPE = 1.5


def test_average_end_area_is_exact_for_an_area_linear_in_station():
    stations = np.array([0.0, 1.3, 7.0, 10.0, 25.5])
    areas = 3.0 + 0.5 * stations
    exact = 3.0 * 25.5 + 0.25 * 25.5**2
    assert abs(average_end_area(stations, areas, np.ones(5, dtype=bool)) - exact) <= 1e-12 * exact


def test_average_end_area_is_phase_ones():
    rng = np.random.default_rng(179)
    stations = np.cumsum(rng.uniform(0.5, 3.0, 400))
    areas = rng.uniform(0.0, 80.0, 400)
    valid = rng.uniform(size=400) > 0.1
    assert average_end_area(stations, areas, valid) == pytest.approx(
        end_area_volume(stations, areas, valid), rel=1e-12
    )


def test_a_section_without_ground_is_never_bridged():
    stations = np.array([0.0, 10.0, 20.0, 30.0, 40.0, 50.0])
    area = np.full(6, 10.0)
    flags = np.array([0, 0, 0, FLAG_NO_GROUND, 0, 0])
    volumes = corridor_volumes(stations, np.zeros(6, dtype=int), area, area, np.zeros(6), flags)
    assert volumes.cut_m3 == 10.0 * 30.0  # 0-10, 10-20, 40-50: the pairs at 30 are left out
    assert volumes.no_ground_spans == ((30.0, 30.0),)


def test_volumes_are_per_region_and_an_abrupt_change_counts_each_side_with_its_own_area():
    stations = np.array([0.0, 50.0, 100.0, 100.0, 150.0, 200.0])
    regions = np.array([0, 0, 0, 1, 1, 1])
    cut = np.array([10.0, 10.0, 10.0, 30.0, 30.0, 30.0])
    volumes = corridor_volumes(stations, regions, cut, np.zeros(6), np.zeros(6), np.zeros(6, dtype=int))
    assert [(r.region, r.station_from, r.station_to, r.cut_m3) for r in volumes.regions] == [
        (0, 0.0, 100.0, 1000.0),
        (1, 100.0, 200.0, 3000.0),
    ]
    assert volumes.cut_m3 == 4000.0
    assert volumes.no_ground_spans == ()


# --- criterion 1: Phase 1 equivalence ----------------------------------------------------------------------


@pytest.fixture(scope="module")
def kralupy_ground(kralupy):
    alignment = kralupy.alignment
    e0, n0 = alignment.horizontal.point(np.array([alignment.station_start]))[0]

    def heights(e, n):
        de, dn = np.asarray(e) - e0, np.asarray(n) - n0
        h = 170.0 + 8.0 * np.sin(de / 400.0) + 6.0 * np.cos(dn / 300.0) + 0.02 * de
        h = np.where((np.abs(de) > 3000.0) & (np.abs(de) < 3100.0), np.nan, h)  # a gap: flags 1 and 4
        return h, np.zeros(len(de), dtype=np.int16)

    return alignment, heights


def test_a_section_reproducing_phase_ones_template_gives_its_areas_and_volumes_on_kralupy(kralupy_ground):
    alignment, heights = kralupy_ground
    stations = station_grid(alignment.station_start, alignment.station_end, 10.0)
    phase_one = ground_profile(alignment, heights, stations, FormationTemplate())
    design = CorridorDesign(alignment, (whole(alignment, load(PHASE_ONE)),), heights=heights)
    corridor = sweep(design, stations=stations)
    assert np.array_equal(corridor.stations, stations)
    cut = np.array([x.cut_area for x in corridor.sections])
    fill = np.array([x.fill_area for x in corridor.sections])
    flags = np.array([x.flags for x in corridor.sections])
    assert np.array_equal(flags, phase_one.flags)
    assert np.any(flags & FLAG_NO_GROUND) and np.any(flags & FLAG_OPEN_SIDE) and np.any(flags & 4)
    for ours, theirs in ((cut, phase_one.cut_area), (fill, phase_one.fill_area)):
        assert np.all(np.abs(ours - theirs) <= AREA_REL * np.maximum(np.abs(theirs), 1.0))
    assert abs(corridor.volumes.cut_m3 - phase_one.cut_volume_m3) <= AREA_REL * phase_one.cut_volume_m3
    assert abs(corridor.volumes.fill_m3 - phase_one.fill_volume_m3) <= AREA_REL * phase_one.fill_volume_m3
    assert corridor.volumes.no_ground_spans == phase_one.no_ground_spans


def _planar_daylight(f: float, g_c: float, k: float, side: int) -> tuple[float, float, str]:
    """Where Phase 1's template (formation level at `f` out to 3 m, slopes 1:1.5) meets the planar ground
    `g(x) = g_c + k x` on one side: (offset, height, cut or fill)."""
    edge = 3.0 * side
    g_edge = g_c + k * edge
    kind = "cut" if g_edge >= f else "fill"
    rise = 1.0 / SLOPE if kind == "cut" else -1.0 / SLOPE
    # f + rise * side * (x - edge) = g_c + k x
    x = (f - rise * side * edge - g_c) / (k - rise * side)
    return x, g_c + k * x, kind


def test_daylight_points_meet_a_planar_ground_in_closed_form_on_kralupy(kralupy):
    alignment = kralupy.alignment
    stations = np.arange(2900.0, 3100.0, 2.0)
    fr = frames(alignment, stations)
    middle = len(stations) // 2
    e_mid, n_mid = fr.origin[middle, :2]
    h_mid = float(fr.elevation[middle])
    ge, gn = 0.02, -0.015

    def plane(e, n):
        h = h_mid - 0.8 + 0.3 + ge * (np.asarray(e) - e_mid) + gn * (np.asarray(n) - n_mid)
        return h, np.zeros(len(h), dtype=np.int16)

    design = CorridorDesign(alignment, (whole(alignment, load(PHASE_ONE)),), heights=plane)
    corridor = sweep(design, stations=stations)
    kinds = set()
    worst = 0.0
    for k, x in enumerate(corridor.sections):
        assert x.flags == 0
        heading = float(fr.heading[k])
        across = np.array([-np.sin(heading), np.cos(heading)])
        g_c = float(plane(np.array([fr.origin[k, 0]]), np.array([fr.origin[k, 1]]))[0][0])
        slope_across = ge * across[0] + gn * across[1]
        f = float(fr.elevation[k]) - 0.8
        for slot, side in ((0, 1), (1, -1)):
            offset, height, kind = _planar_daylight(f, g_c, slope_across, side)
            kinds.add(kind)
            assert x.daylight_kind[slot] == kind
            worst = max(worst, abs(x.daylight_offset[slot] - offset), abs(x.daylight_height[slot] - height))
    assert kinds == {"cut", "fill"}
    assert worst <= DAYLIGHT_TOL_M


# --- criterion 7: a daylight that never reaches the ground -------------------------------------------------


def test_a_side_that_never_reaches_the_ground_is_open_and_its_volume_runs_to_the_reach():
    alignment = straight(1000.0, 200.0)

    def deep(e, n):
        return np.full(len(e), 100.0), np.zeros(len(e), dtype=np.int16)

    design = CorridorDesign(alignment, (whole(alignment, load(PHASE_ONE)),), heights=deep)
    depth = 200.0 - 0.8 - 100.0  # 99.2 m of fill under the formation
    reach = 60.0 - 3.0  # from the formation edge to max_reach_m
    area = 6.0 * depth + 2.0 * (depth * reach - reach**2 / (2.0 * SLOPE))
    x = section_at(design, 500.0)
    assert x.flags == FLAG_OPEN_SIDE
    assert x.daylight_kind == ("fill", "fill")
    assert list(x.daylight_offset) == [60.0, -60.0]
    assert abs(x.fill_area - area) <= 1e-9 * area and x.cut_area == 0.0
    corridor = sweep(design, spacing_m=10.0)
    assert abs(corridor.volumes.fill_m3 - 1000.0 * area) <= 1e-9 * 1000.0 * area


# --- a ground that crosses the formation between two samples ------------------------------------------------


def test_a_ground_crossing_the_formation_between_samples_splits_the_piece_at_the_crossing():
    """The ground rises across the line at `s` and meets the level formation at x0, inside a sample piece, so
    that piece is part cut and part fill. In closed form: the left side is cut, a triangle from x0 to the edge
    and one from the edge to the daylight on the 1:1.5 slope; the right side is fill, the same mirrored."""
    rail = 200.0
    alignment = straight(400.0, rail)
    formation = rail - 0.8
    s, x0, half = 0.3, 0.237, 3.0  # x0 lies inside a 0.5 m sample piece, not on a sample
    n = SLOPE

    def crossfall(e, north):
        return formation + s * (np.asarray(north) - x0), np.zeros(len(e), dtype=np.int16)

    design = CorridorDesign(alignment, (whole(alignment, load(PHASE_ONE)),), heights=crossfall)
    x = section_at(design, 200.0)
    assert np.allclose(x.across, (0.0, 1.0), atol=1e-12)  # the line runs east: left is north
    left_edge = s * (half - x0)  # ground above the formation at the left edge
    left_reach = (half / n - s * x0) / (1.0 / n - s)  # where s (x - x0) = (x - half) / n
    right_edge = s * (half + x0)  # ground below the formation at the right edge
    right_reach = (half / n + s * x0) / (1.0 / n - s)  # where -s (x - x0) = (-x - half) / n, as a distance
    cut = 0.5 * (half - x0) * left_edge + 0.5 * (left_reach - half) * left_edge
    fill = 0.5 * (half + x0) * right_edge + 0.5 * (right_reach - half) * right_edge
    assert x.daylight_kind == ("cut", "fill")
    assert abs(x.daylight_offset[0] - left_reach) <= DAYLIGHT_TOL_M
    assert abs(x.daylight_offset[1] + right_reach) <= DAYLIGHT_TOL_M
    assert abs(x.cut_area - cut) <= 1e-9 * cut
    assert abs(x.fill_area - fill) <= 1e-9 * fill


# --- contract 7: the ground profile's basis -----------------------------------------------------------------


def _blank_profile(stations) -> GroundProfile:
    s = np.asarray(stations, dtype=np.float64)
    zeros = np.zeros(len(s))
    return GroundProfile(
        s,
        zeros + 200.0,
        zeros + 195.0,
        np.zeros(len(s), np.int16),
        zeros,
        zeros,
        np.zeros(len(s), np.uint8),
        0.0,
        0.0,
        (),
    )


def test_corridor_areas_are_linear_between_sections_and_the_later_one_counts_at_a_region_boundary():
    """The corridor's fill is 1 + s / 2 at 0, 4, 8 and 12 m, with a second section at 4 m (a region boundary)
    whose 99 m² the later one, 3 m², replaces. So the profile reads 1 + s / 2 anywhere, and its volume over
    0..12 m is the integral, 12 + 36 m³, exactly."""
    corridor = (np.array([0.0, 4.0, 4.0, 8.0, 12.0]), np.array([1.0, 99.0, 3.0, 5.0, 7.0]))
    profile = with_corridor_areas(
        _blank_profile([0.0, 2.0, 6.0, 12.0]), corridor[0], corridor[1] * 0.0, corridor[1], np.zeros(5, bool)
    )
    assert profile.basis == BASIS_CORRIDOR
    assert profile.fill_area.tolist() == [1.0, 2.0, 4.0, 7.0]
    assert profile.fill_volume_m3 == 48.0 and profile.cut_volume_m3 == 0.0
    # the section at 8 m has no ground: 6 m (between 4 and 8) and 8 m have none either, while 12 m stands on a
    # section that has, so it keeps its area; no pair is integrated across the gap
    missing = np.array([False, False, False, True, False])
    gap = with_corridor_areas(
        _blank_profile([0.0, 2.0, 6.0, 8.0, 12.0]), corridor[0], corridor[1] * 0.0, corridor[1], missing
    )
    assert gap.flags.tolist() == [0, 0, FLAG_NO_GROUND, FLAG_NO_GROUND, 0]
    assert gap.fill_area.tolist() == [1.0, 2.0, 0.0, 0.0, 7.0]
    assert gap.fill_volume_m3 == (1.0 + 2.0) / 2.0 * 2.0 and gap.no_ground_spans == ((6.0, 8.0),)
    with pytest.raises(ValueError, match="does not cover"):
        with_corridor_areas(_blank_profile([0.0, 13.0]), corridor[0], corridor[1], corridor[1], missing)


async def test_the_ground_profile_of_a_design_takes_its_built_corridors_cut_and_fill_and_says_so(
    monkeypatch, tmp_path
):
    """On flat ground 4.2 m below a level formation, Phase 1's 6 m template fills 6 h + 1.5 h² and the 8 m
    section 8 h + 1.5 h², everywhere: both are closed forms, and the volume is that area times the length."""
    use_ground(monkeypatch, flat)
    ref = user_section(monkeypatch, tmp_path, FLAT, "flat.yaml")
    wire = Wire()
    design_id, start, end = await line_design(wire)
    region = {"station_from": start, "station_to": end, "section_ref": ref}
    region["parameter_overrides"] = {"half_width": "4 m"}
    await wire.ok("section.assign", {"design_id": design_id, "regions": [region]})
    params = {"alignment_id": design_id, "spacing_m": 10.0}

    async def profile():
        reply, blobs, _events = await wire.call("alignment.ground_profile", params)
        assert reply.type == "res", reply.error
        return reply.result, blobs

    template, blobs = await profile()
    assert template["basis"] == "template"
    assert np.allclose(blobs["fill_area"], 6.0 * FILL + SLOPE * FILL**2, rtol=1e-12, atol=0.0)
    await wire.ok("corridor.build", {"design_id": design_id, "spacing_m": 1.0, "uniform": True})
    corridor, blobs = await profile()
    assert corridor["basis"] == "corridor"
    area = fill_area(4.0)
    assert np.allclose(blobs["fill_area"], area, rtol=1e-12, atol=0.0)
    assert np.all(blobs["cut_area"] == 0.0) and np.all(blobs["flags"] == 0)
    length = corridor["station_end"] - corridor["station_start"]
    assert abs(corridor["fill_volume_m3"] - area * length) <= 1e-9 * area * length
    assert corridor["row_count"] == template["row_count"]
    edit = {"kind": "move_pi", "index": 1, "e": 1500.0, "n": 8.0}
    await wire.ok("design.edit", {"design_id": design_id, "edit": edit})
    stale, _blobs = await profile()
    assert stale["basis"] == "template"  # the corridor no longer matches the design

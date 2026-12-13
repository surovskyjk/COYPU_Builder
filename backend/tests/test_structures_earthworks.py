"""T-195 contract 3: what structures do to the corridor's earthworks, in the domain.

The reference is the same sweep without the structure: a bridge or a tunnel takes out exactly the average end
area volume of the pairs of sections inside its cleared range, its abutments or portals keep theirs, a culvert
changes nothing, and a wall's side has a vertical face in place of its slope.
"""

from __future__ import annotations

import numpy as np
import pytest

from coypu_design.earthworks import (
    FLAG_NO_GROUND,
    FLAG_STRUCTURE,
    FormationTemplate,
    ground_profile,
    station_grid,
    with_structures,
)
from coypu_design.sections.evaluate import CLEAR, WALL, Clearance, CorridorDesign, section_at, structure_state
from coypu_design.sections.sweep import Rebuild, sweep
from coypu_design.sections.volumes import average_end_area
from coypu_design.structures import earthworks as structure_earthworks
from coypu_design.structures.family import StructureError, load_family, resolve
from test_sections import PHASE_ONE, load, straight, whole
from test_structures_layout import family

VOLUME_REL = 1e-6  # criterion 1


def rolling(e, n):
    e = np.asarray(e, dtype=np.float64)
    h = 196.0 + 6.0 * np.sin(e / 90.0) + 0.002 * np.asarray(n)
    return h, np.zeros(len(e), dtype=np.int16)


def flat_190(e, n):
    return np.full(len(np.asarray(e)), 190.0), np.zeros(len(np.asarray(e)), dtype=np.int16)


def corridor(structures=(), heights=rolling, stations=None, alignment=None):
    alignment = alignment or straight(1000.0)
    design = CorridorDesign(
        alignment, (whole(alignment, load(PHASE_ONE)),), heights=heights, structures=structures
    )
    grid = station_grid(alignment.station_start, alignment.station_end, 5.0) if stations is None else stations
    return design, sweep(design, stations=grid)


def inside_volume(result, lo: float, hi: float) -> float:
    """The cut and fill of the pairs of sections that lie within `[lo, hi]`, as the volumes count them."""
    s = result.stations
    keep = (s >= lo) & (s <= hi)
    cut = np.array([x.cut_area for x in result.sections])[keep]
    fill = np.array([x.fill_area for x in result.sections])[keep]
    valid = np.array([(x.flags & FLAG_NO_GROUND) == 0 for x in result.sections])[keep]
    return average_end_area(s[keep], cut, valid) + average_end_area(s[keep], fill, valid)


@pytest.mark.parametrize("name", ["bridge_beam_spans_max30.yaml", "tunnel_single_track.yaml"])
def test_a_bridge_or_tunnel_takes_out_exactly_the_volume_inside_its_cleared_range(name):
    item = family(name)
    params = resolve(item)
    s0, s1 = 300.0, 600.0
    clear = structure_earthworks.clearances(item, params, s0, s1)
    ((c0, c1),) = [(c.station_from, c.station_to) for c in clear]
    _design, plain = corridor()
    _design, cleared = corridor(clear)
    assert np.array_equal(plain.stations, cleared.stations)  # the ends are on the grid
    removed = (plain.volumes.cut_m3 + plain.volumes.fill_m3) - (
        cleared.volumes.cut_m3 + cleared.volumes.fill_m3
    )
    expected = inside_volume(plain, c0, c1)
    assert expected > 1000.0
    assert abs(removed - expected) <= VOLUME_REL * expected
    for before, after in zip(plain.sections, cleared.sections, strict=True):
        inside = c0 < after.station < c1
        assert bool(after.flags & FLAG_STRUCTURE) == inside
        if inside:
            assert (after.cut_area, after.fill_area, after.topsoil_area) == (0.0, 0.0, 0.0)
            assert after.structure == (CLEAR,)
        else:  # the abutments or portals, and the rest, keep their earthworks
            assert (after.cut_area, after.fill_area) == (before.cut_area, before.fill_area)
            assert after.flags == before.flags
    assert cleared.volumes.structure_spans == ((c0 + 5.0, c1 - 5.0),)
    assert plain.volumes.structure_spans == ()


def test_the_abutments_keep_their_earthworks():
    bridge = family("bridge_beam_spans_max30.yaml")
    clear = structure_earthworks.clearances(bridge, resolve(bridge), 300.0, 600.0)
    _design, plain = corridor()
    _design, cleared = corridor(clear)
    for at in (300.0, 305.0, 310.0, 590.0, 595.0, 600.0):  # on the two abutments, 10 m each
        before, after = (section_at_station(c, at) for c in (plain, cleared))
        assert after.flags & FLAG_STRUCTURE == 0
        assert after.cut_area + after.fill_area == before.cut_area + before.fill_area > 0.0


def section_at_station(result, station: float):
    (index,) = np.nonzero(result.stations == station)[0]
    return result.sections[index]


def test_a_culvert_leaves_the_earthworks_as_they_are():
    culvert = family("culvert_box_2x2.yaml")
    assert structure_earthworks.clearances(culvert, resolve(culvert), 500.0, 510.0) == ()
    assert structure_earthworks.cleared_range(culvert, resolve(culvert), 500.0, 510.0) is None


def test_a_wall_replaces_its_sides_slope_by_a_vertical_face_and_the_volume_uses_it():
    wall = family("retaining_wall_l.yaml")
    params = resolve(wall)
    clear = structure_earthworks.clearances(wall, params, 200.0, 400.0)
    assert clear == (Clearance(200.0, 400.0, WALL, 1),)
    _design, plain = corridor(heights=flat_190)
    design, walled = corridor(clear, heights=flat_190)
    fill = 200.0 - 0.8 - 190.0  # a level formation 9.2 m above a flat ground
    slope_triangle = 0.5 * fill * (1.5 * fill)
    for before, after in zip(plain.sections, walled.sections, strict=True):
        if 200.0 <= after.station <= 400.0:
            assert after.structure == ((WALL, 1),)
            assert after.daylight_kind[0] == "wall" and after.daylight_kind[1] == "fill"
            assert after.daylight_offset[0] == 3.0 and after.daylight_height[0] == 190.0
            assert abs(after.fill_area - (before.fill_area - slope_triangle)) <= 1e-9 * before.fill_area
            assert after.flags & FLAG_STRUCTURE == 0
        else:
            assert after.fill_area == before.fill_area
    assert walled.volumes.fill_m3 < plain.volumes.fill_m3
    # the walled sections from 200 to 400 m, and half a pair of 5 m at each end, towards the sloped neighbour
    removed = slope_triangle * (200.0 + 5.0)
    assert abs((plain.volumes.fill_m3 - walled.volumes.fill_m3) - removed) <= 1e-9 * removed
    walled_section = section_at(design, 300.0)
    assert walled_section.point("daylight.L.1") == (3.0, 190.0)


def test_the_sweep_keeps_a_structures_ends_as_key_stations():
    bridge = family("bridge_beam_spans_max30.yaml")
    clear = structure_earthworks.clearances(bridge, resolve(bridge), 301.3, 607.9)
    design, _result = corridor(clear, stations=np.array([0.0, 1000.0]))
    s = sweep(design, spacing_m=5.0).stations
    assert 311.3 in s and 597.9 in s


def test_a_span_rebuild_recomputes_a_section_whose_structure_changed():
    bridge = family("bridge_beam_spans_max30.yaml")
    clear = structure_earthworks.clearances(bridge, resolve(bridge), 300.0, 600.0)
    _design, plain = corridor()
    design, _ = corridor(clear)
    grid = plain.stations
    rebuilt = sweep(design, stations=grid, rebuild=Rebuild(plain, changed=(-1.0, -1.0), delta=0.0))
    for section in rebuilt.sections:
        assert bool(section.flags & FLAG_STRUCTURE) == (310.0 < section.station < 590.0)


def test_structure_state_is_clear_strictly_inside_and_a_wall_on_its_closed_range():
    clear = (Clearance(10.0, 20.0, CLEAR), Clearance(30.0, 40.0, WALL, -1))
    assert structure_state(clear, 10.0) == ()
    assert structure_state(clear, 15.0) == (CLEAR,)
    assert structure_state(clear, 20.0) == ()
    assert structure_state(clear, 30.0) == ((WALL, -1),)
    assert structure_state(clear, 40.0) == ((WALL, -1),)
    assert structure_state(clear, 41.0) == ()


def test_the_ground_profile_with_structures_flags_32_and_leaves_them_out_of_the_volumes():
    alignment = straight(1000.0)
    stations = station_grid(alignment.station_start, alignment.station_end, 10.0)
    profile = ground_profile(alignment, rolling, stations, FormationTemplate())
    cleared = with_structures(profile, ((300.0, 600.0),))
    inside = (stations > 300.0) & (stations < 600.0)
    assert np.array_equal((cleared.flags & FLAG_STRUCTURE) != 0, inside)
    assert np.all(cleared.cut_area[inside] == 0.0) and np.all(cleared.fill_area[inside] == 0.0)
    assert np.array_equal(cleared.ground_h, profile.ground_h)
    keep = (stations >= 300.0) & (stations <= 600.0)
    pairs = average_end_area(stations[keep], profile.cut_area[keep], np.ones(int(keep.sum()), dtype=bool))
    assert abs((profile.cut_volume_m3 - cleared.cut_volume_m3) - pairs) <= 1e-9 * max(pairs, 1.0)
    assert with_structures(profile, ()) is profile


def test_a_family_from_text_must_name_known_kinds():
    text = (
        "schema: coypu/structure/1\nname: odd\nkind: viaduct\nmodes: [heavy_rail]\n"
        "parameters: {max_span_m: 30}\n"
    )
    with pytest.raises(StructureError) as refused:
        load_family(text)
    assert refused.value.key == "structure.definition"
    assert "viaduct" in refused.value.args_map["detail"]

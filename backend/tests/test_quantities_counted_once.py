"""Nothing is measured twice (T-297, the audit of 2026-12-23): a sub-ballast is its own layer and not fill as
well, the cut reaches the subgrade and leaves out the stripped topsoil, and the plain track stops where a
junction's own rails, bearers and ballast begin. The numbers are the audit's own calculations."""

from __future__ import annotations

from importlib import resources

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    CurveCant,
    TransitionSpec,
    evaluate_full,
)
from coypu_design.quantities.engine import compute
from coypu_design.quantities.junction_ranges import is_plain_track, merged, without_ranges
from coypu_design.quantities.records import Pairs
from coypu_design.quantities.split import split
from coypu_design.quantities.view import CorridorFact, EntityFact, TrackFact
from coypu_design.sections.evaluate import CorridorDesign, SectionRegion, earthwork_surface, section_at
from coypu_design.sections.sweep import sweep
from coypu_drafting.views.cross_section import earthwork_lobes
from coypu_io_mesh.corridor_solids import lobe_boundaries
from coypu_kernel.modes import Mode
from quantity_support import SyntheticView
from test_sections import LOADER, builtin, straight, whole

SINGLE = "cz_hr_single_60e2_b91s1"
SUBGRADE_WIDTH_M, SUB_BALLAST_M = 6.2, 0.3
TOPSOIL_M = 0.15
JUNCTION = (100.0, 133.23)
JUNCTION_M = JUNCTION[1] - JUNCTION[0]


def pack_section(name: str):
    text = (
        resources.files("coypu_design")
        .joinpath("packs", "cz_rail", "sections", f"{name}.yaml")
        .read_text(encoding="utf-8")
    )
    return LOADER.load(text, source=f"{name}.yaml")


def flat(height: float):
    return lambda e, n: (np.full(len(e), height), np.zeros(len(e), dtype=np.int16))


def area_of(points) -> float:
    x, y = np.asarray(points, dtype=np.float64).T
    return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


def view_of(*tracks) -> SyntheticView:
    """A view of tracks, each (its id, its corridor design, its junction ranges)."""
    return SyntheticView(
        entity_facts=tuple(
            EntityFact(key, "alignment_design", "base", None, None, None, False) for key, _, _ in tracks
        ),
        track_facts=tuple(
            TrackFact(key, "heavy_rail", design.alignment.station_start, design.alignment.station_end, ranges)
            for key, design, ranges in tracks
        ),
        corridor_facts={
            key: CorridorFact(key, design, sweep(design, spacing_m=10.0))
            for key, design, _ in tracks
            if design.regions
        },
    )


def values_of(view: SyntheticView, track: str) -> dict[str, float]:
    records = compute(view, "base", measures=("corridor",)).records
    return {record.code: record.value for record in records if record.entity_id == track}


# --- the earthworks -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cant", "fill", "sub_ballast"), [(0.0, 36_538.9, 1_891.7), (100.0, 36_802.8, 1_911.3)]
)
def test_a_fill_stops_at_the_subgrade_and_its_sub_ballast_is_a_layer_alone(cant, fill, sub_ballast):
    """1 074.6 m on flat ground, with a curve and a vertical curve: 36 538.9 m³ of fill and 1 891.7 m³ of
    sub-ballast, which the fill held as well before T-303, and the sub-ballast the cable trough's 107 m³
    before T-317. With 100 mm of cant the formation is wider in the curve (T-317): 264 m³ more of fill,
    and the fill on the outside of the curve is longer than the axis (T-309). It was 408 m³ while the bed's
    slope turned with the track; at 1:1.25 against the level its toe lies 0.13 m less far out (T-320)."""
    clothoid = TransitionSpec("clothoid", 100.0)
    alignment = evaluate_full(
        AlignmentDesign(
            id="curve",
            name="Curve",
            mode=Mode.HEAVY_RAIL,
            station_start=0.0,
            pis=(PI(0.0, 0.0, None), PI(500.0, 0.0, 600.0, clothoid, clothoid), PI(1000.0, 300.0, None)),
            vpis=(VPI(0.0, 203.0), VPI(400.0, 205.0, 5000.0), VPI(1074.6046708384367, 203.0)),
            cant=(CurveCant(1, cant),) if cant else (),
        )
    ).alignment
    design = CorridorDesign(alignment, (whole(alignment, pack_section(SINGLE)),), heights=flat(200.0))
    fact = CorridorFact("t", design, sweep(design, spacing_m=1.0))
    view = SyntheticView(
        entity_facts=(EntityFact("t", "alignment_design", "base", None, None, None, False),),
        track_facts=(TrackFact("t", "heavy_rail", alignment.station_start, alignment.station_end),),
        corridor_facts={"t": fact},
    )
    values = values_of(view, "t")
    assert alignment.length == pytest.approx(1074.6, abs=0.05)
    assert values["earthworks.fill"] == pytest.approx(fill, abs=1.0)
    assert values["layer.sub_ballast.volume"] == pytest.approx(sub_ballast, abs=0.1)
    assert values["earthworks.cut"] == 0.0


def test_a_cut_reaches_the_subgrade_and_leaves_out_the_topsoil():
    """Ground 3 m above the rail: 61.208 m² from the ground to the subgrade, less the topsoil strip."""
    alignment = straight(400.0, 201.0)
    design = CorridorDesign(alignment, (whole(alignment, pack_section(SINGLE)),), heights=flat(204.0))
    section = section_at(design, 200.0)
    x, h = earthwork_surface(section)
    dug = area_of([*zip(x, h, strict=True)])
    assert dug == pytest.approx(61.208, abs=5e-4)
    # the strip stops 1.5 times its depth short of each daylight, where the slope meets the ground
    strip = TOPSOIL_M * (x[-1] - x[0]) - 1.5 * TOPSOIL_M**2
    assert section.cut_area == pytest.approx(dug - strip, abs=1e-9)
    assert section.topsoil_area == pytest.approx(TOPSOIL_M * (x[-1] - x[0]), abs=1e-9)
    assert section.fill_area == 0.0


def test_ground_between_the_subgrade_and_the_formation_is_cut_not_fill():
    alignment = straight(400.0, 201.0)
    region = whole(alignment, pack_section(SINGLE), parameter_overrides={"topsoil": "0 m"})
    axis = section_at(CorridorDesign(alignment, (region,), heights=flat(190.0)), 200.0)
    formation = axis.point("formation_l.L.0")[1]
    ground = formation - SUB_BALLAST_M / 2.0
    section = section_at(CorridorDesign(alignment, (region,), heights=flat(ground)), 200.0)
    # 5 % of cross-fall over 6.2 m: the ground crosses the subgrade 3 m out, at its high edge
    assert section.cut_area >= SUBGRADE_WIDTH_M * SUB_BALLAST_M / 2.0 * 0.9
    raised = section_at(CorridorDesign(alignment, (region,), heights=flat(formation - 0.01)), 200.0)
    assert raised.cut_area > section.cut_area


@pytest.mark.parametrize("ground", [204.0, 199.0, 200.0])
def test_the_drawn_and_exported_lobes_have_the_areas_of_the_section(ground):
    alignment = straight(400.0, 201.0)
    design = CorridorDesign(alignment, (whole(alignment, pack_section(SINGLE)),), heights=flat(ground))
    section = section_at(design, 200.0)
    for cut, fill in (earthwork_lobes(section), lobe_boundaries(section)):
        assert sum(map(area_of, cut)) == pytest.approx(section.cut_area, abs=1e-9)
        assert sum(map(area_of, fill)) == pytest.approx(section.fill_area, abs=1e-9)


# --- the plain track ------------------------------------------------------------------------------------


def test_a_junctions_range_is_left_out_of_the_plain_track_and_of_nothing_else():
    """400 m with a turnout over 33.23 m of it: 800 m of rail, 667 sleepers and 1 018.664 m³ of ballast
    without it."""
    alignment = straight(400.0, 201.0)
    design = CorridorDesign(alignment, (whole(alignment, pack_section(SINGLE)),), heights=flat(200.0))
    plain = values_of(view_of(("t", design, ())), "t")
    held = values_of(view_of(("t", design, (JUNCTION,))), "t")
    assert plain["section.rail_length"] == pytest.approx(800.0, abs=1e-9)
    assert plain["layer.ballast.volume"] == pytest.approx(1_018.664, abs=1e-3)
    left = 400.0 - JUNCTION_M
    assert held["section.rail_length"] == pytest.approx(2.0 * left, abs=1e-9)
    assert plain["section.sleepers"] == 667.0
    assert held["section.sleepers"] == np.ceil(left / 0.6) == 612.0
    changed = {code for code, value in plain.items() if held[code] != pytest.approx(value, rel=1e-12)}
    assert changed == {
        "section.rail_length",
        "section.rail_mass",
        "section.sleepers",
        "section.sleeper_mass",
        "layer.ballast.volume",
    }
    for code in changed:
        if code != "section.sleepers":
            assert held[code] == pytest.approx(plain[code] * left / 400.0, rel=1e-9), code


def test_a_split_gives_the_junctions_range_none_of_the_plain_track():
    alignment = straight(400.0, 201.0)
    design = CorridorDesign(alignment, (whole(alignment, pack_section(SINGLE)),), heights=flat(200.0))
    records = compute(view_of(("t", design, (JUNCTION,))), "base", measures=("corridor",)).records
    for code, per_m in (("section.rail_length", 2.0), ("layer.ballast.volume", 1_018.664 / 400.0)):
        parts = split([record for record in records if record.code == code], "t", [*JUNCTION, 300.0])
        found = {part.s_from: part.value for part in parts}
        assert found[0.0] == pytest.approx(per_m * 100.0, rel=1e-5)
        assert found.get(JUNCTION[0], 0.0) == pytest.approx(0.0, abs=1e-9)
        assert found[300.0] == pytest.approx(per_m * 100.0, rel=1e-5)


def test_a_two_track_section_loses_the_junctions_of_each_track_on_that_track():
    """The other track starts 50 m later, so its stations are 50 m less: its junction at 100 to 120 lies at
    150 to 170 here."""
    main = straight(400.0, 201.0)
    other = evaluate_full(
        AlignmentDesign(
            id="other",
            name="Other",
            mode=Mode.HEAVY_RAIL,
            station_start=-50.0,
            pis=(PI(0.0, 4.0, None), PI(400.0, 4.0, None)),
            vpis=(VPI(-50.0, 201.0), VPI(350.0, 201.0)),
        )
    ).alignment
    region = SectionRegion(0.0, 400.0, builtin("heavy_rail_ballasted_double"), {"other_track": "o"})
    design = CorridorDesign(main, (region,), targets={"o": other}, heights=flat(190.0))
    bare = CorridorDesign(other, (), heights=flat(190.0))
    plain = values_of(view_of(("t", design, ()), ("o", bare, ())), "t")
    held = values_of(view_of(("t", design, ()), ("o", bare, ((100.0, 120.0),))), "t")
    assert held["section.rail_length"] == pytest.approx(plain["section.rail_length"] - 2.0 * 20.0, abs=1e-6)
    assert held["layer.ballast.volume"] == pytest.approx(plain["layer.ballast.volume"], rel=1e-12)
    assert held["layer.ballast_2.volume"] == pytest.approx(
        plain["layer.ballast_2.volume"] * 380.0 / 400.0, rel=1e-9
    )


def test_the_plain_track_is_named_by_the_first_word_of_a_code():
    assert all(map(is_plain_track, ("rail_length", "sleepers", "sleeper_mass", "ballast", "ballast_2")))
    assert not any(map(is_plain_track, ("sub_ballast", "cable_trough_length", "kerb_count", "slab_panels")))


def test_ranges_are_joined_and_clipped_and_a_pair_is_divided_at_their_ends():
    assert merged([(5.0, 8.0), (-3.0, 2.0), (7.0, 12.0)], 0.0, 10.0) == ((0.0, 2.0), (5.0, 10.0))
    pairs = Pairs(np.array([0.0, 10.0, 20.0]), np.array([0.0, 10.0, 10.0]), np.array([True, False]))
    cut = without_ranges(pairs, ((4.0, 6.0),))
    assert cut.stations.tolist() == [0.0, 4.0, 6.0, 10.0, 20.0]
    assert cut.areas.tolist() == [0.0, 4.0, 6.0, 10.0, 10.0]
    assert cut.used.tolist() == [True, False, True, False]

"""The drawn bed is read between a few evaluated sections (T-320): it lies where every section evaluated by
itself has it, on both tracks, and it costs few of them. What needs the whole track is not looked for on the
event loop."""

from __future__ import annotations

import threading
from dataclasses import replace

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
from coypu_design.alignment.parallel import SpacingRule, derive_parallel_full
from coypu_design.quantities.measures_track import laid_slots
from coypu_design.sections import evaluate
from coypu_design.sections.evaluate import CorridorDesign, SectionRegion, Work, place_sections, transition_at
from coypu_design.track import bed_shapes
from coypu_design.track.beds import TrackBed, bare, bed_of
from coypu_design.track.types import track_ranges
from coypu_io_mesh.track import BedSpan, track_mesh_layout
from coypu_kernel.lrs import project_xy
from coypu_kernel.modes import Mode
from test_bed_shapes import DOUBLE, SINGLE, laid
from test_document_edits import Wire
from test_section_extend import section_named
from test_sections_along import with_a_table

NEAR_M = 5e-4
EXAMPLE_DOUBLE = "heavy_rail_ballasted_double"
CHANGING = {
    SINGLE: {"ballast_crown": (1.6, 2.1, " m"), "ballast_min_depth": (0.3, 0.6, " m")},
    DOUBLE: {"bed_split": (0.0, 1.0, ""), "ballast_min_depth": (0.3, 0.6, " m")},
    "heavy_rail_ballasted_single": {"ballast_depth": (0.6, 0.9, " m"), "ballast_shoulder": (0.35, 0.7, " m")},
    EXAMPLE_DOUBLE: {"ballast_depth": (0.6, 0.9, " m"), "ballast_shoulder": (0.35, 0.7, " m")},
}


def curved(name: str, radius: float, hand: float, cant_mm: float, spacing: float) -> CorridorDesign:
    """`name` on two curves with transitions, the second the other way, over a crest: the cant, the radius
    and the gradient all change along the track, and the second track's curves are its own."""
    pis = (
        PI(0.0, 0.0, None),
        PI(350.0, 0.0, radius, TransitionSpec("clothoid", 60.0), TransitionSpec("clothoid", 80.0)),
        PI(
            850.0,
            hand * 220.0,
            radius + 90.0,
            TransitionSpec("clothoid", 70.0),
            TransitionSpec("clothoid", 50.0),
        ),
        PI(1250.0, hand * 220.0, None),
    )
    main = AlignmentDesign(
        id="a",
        name="A",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=pis,
        vpis=(VPI(0.0, 200.0), VPI(500.0, 206.0, 200.0), VPI(1150.0, 200.0)),
        cant=(CurveCant(1, cant_mm), CurveCant(2, cant_mm / 2.0)),
    )
    line = evaluate_full(main).alignment
    other = derive_parallel_full(main, SpacingRule(abs(spacing)), 1 if spacing > 0.0 else -1).alignment
    section = section_named(name)
    bindings, targets = ({"other_track": "o"}, {"o": other}) if section.roles else ({}, {})
    region = SectionRegion(line.station_start, line.station_end, section, bindings)
    return CorridorDesign(line, (region,), targets=targets)


def evaluated(bed: TrackBed, stations: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The bed's outline of the section evaluated at each of `stations`, corner by corner."""
    region = bed.design.regions[bed.region]
    share = np.array([transition_at(region, float(s)) for s in stations])
    work = Work(stations, np.full(len(stations), bed.region), share)
    offset, height = np.full((2, len(stations), bed.size), np.nan)
    for group in place_sections(bed.design, work)[2]:
        slots = laid_slots(group.code, group.missing, bed.area.points, bed.area.code)
        if slots:
            slots += [slots[-1]] * (bed.size - len(slots))
            offset[group.rows], height[group.rows] = group.points[:, slots, 0], group.points[:, slots, 1]
    return offset, height


def off(design: CorridorDesign, rng: np.random.Generator, count: int = 400) -> float:
    """The furthest a corner of a drawn outline lies from its section's, on every bed of the design: at
    random stations, at the places where the sections change and close beside them."""
    plain = bare(design)
    line = design.alignment.horizontal
    worst = 0.0
    for index, region in enumerate(plain.regions):
        lo, hi = region.station_from, region.station_to
        keys = np.concatenate([evaluate.region_reach(plain, index), line.stations])
        close = [keys + d for d in (-0.4, -0.01, 0.0, 0.01, 0.4)]
        at = np.concatenate([rng.uniform(lo, hi, count), *close])
        at = np.unique(at[(at >= lo) & (at <= hi)])
        for role in (None, "other_track") if design.targets else (None,):
            bed = bed_of(plain, index, {role})
            assert bed is not None
            own, stations, places = at, at, line.point(at)
            if role is not None:
                track = design.targets["o"].horizontal
                stations = project_xy(design.targets["o"], places)[0]
                places = track.point(stations)
                own = np.clip(project_xy(design.alignment, places)[0], lo, hi)
            drawn = bed.outlines(stations, places)
            offset, height = evaluated(bed, own)
            if np.nanmean(np.abs(offset[:, ::-1] - drawn.offset)) < np.nanmean(np.abs(offset - drawn.offset)):
                offset, height = offset[:, ::-1], height[:, ::-1]
            assert np.array_equal(np.isfinite(offset), np.isfinite(drawn.offset))
            centre = line.point(own)
            assert np.abs(drawn.centre - centre).max() < 1e-6
            worst = max(worst, float(np.nanmax(np.hypot(offset - drawn.offset, height - drawn.height))))
    return worst


def tables(name: str, rng: np.random.Generator) -> dict[str, tuple[tuple[float, str], ...]]:
    found = {}
    for parameter, (low, high, unit) in CHANGING[name].items():
        at = np.sort(rng.uniform(50.0, 1100.0, 4))
        found[parameter] = tuple(
            (float(s), f"{v:.3f}{unit}") for s, v in zip(at, rng.uniform(low, high, 4), strict=True)
        )
    return found


@pytest.mark.parametrize("seed", range(4))
@pytest.mark.parametrize("name", CHANGING)
def test_the_drawn_bed_is_the_evaluated_sections_at_any_ring(name, seed, monkeypatch):
    rng = np.random.default_rng(1000 + seed)
    design = curved(
        name,
        float(rng.uniform(280.0, 500.0)),
        float(rng.choice([-1.0, 1.0])),
        float(rng.uniform(20.0, 140.0)),
        float(rng.choice([-1.0, 1.0]) * rng.uniform(4.0, 6.5)),
    )
    region = design.regions[0]
    if seed == 2:  # the nodes in blocks, the last of which ends with the region
        monkeypatch.setattr(bed_shapes, "BLOCK_M", 200.0)
        region = replace(region, station_from=100.0, station_to=900.0)
    if seed:
        region = replace(region, parameter_profiles=tables(name, rng))
    assert off(replace(design, regions=(region,)), rng) <= NEAR_M


@pytest.mark.parametrize("hand", [1.0, -1.0])
def test_a_jump_and_a_blend_are_drawn_where_they_are(hand):
    """A parameter that no `ease` spreads jumps inside a transition curve, not at a key station, and one
    section blends into the next over 40 m."""
    rng = np.random.default_rng(7)
    design = curved(DOUBLE, 300.0, hand, 90.0, 4.6 * hand)
    end = design.regions[0].station_to
    depth = {"ballast_min_depth": "if curve_radius > 0 m and curve_radius < 420 m then 0.5 m else 0.35 m"}
    jumps = replace(design, regions=(replace(design.regions[0], parameter_overrides=depth),))
    assert off(jumps, rng, 1500) <= NEAR_M
    first = replace(design.regions[0], station_to=300.0)
    then = SectionRegion(300.0, end, section_named(DOUBLE), {"other_track": "o"}, depth, transition_m=40.0)
    assert off(replace(design, regions=(first, then)), rng) <= NEAR_M


def test_the_beds_of_a_double_track_evaluate_few_sections_and_share_them(monkeypatch):
    counted: list[int] = []
    real = bed_shapes.place_sections

    def counting(design, work):
        counted.append(len(work.stations))
        return real(design, work)

    monkeypatch.setattr(bed_shapes, "place_sections", counting)
    design = laid(DOUBLE, 320.0, 1.0, 100.0, 4.4)
    rings = np.linspace(design.alignment.station_start, design.alignment.station_end, 1300)
    bed_of(bare(design), 0, {None}).outlines(rings, design.alignment.horizontal.point(rings))
    assert 1 <= len(counted) <= 3  # the nodes, the finer ones, and rings beside a jump
    assert sum(counted) < 600
    counted.clear()
    track = design.targets["o"]
    rings = np.linspace(track.station_start, track.station_end, 1300)
    # another design object of the same regions and tracks, as the second track's own request makes one
    bed_of(bare(replace(design)), 0, {"other_track"}).outlines(rings, track.horizontal.point(rings))
    assert counted == []
    assert bare(design).ramps is design.ramps  # and a build does not look for them again


@pytest.mark.parametrize("hand", [1.0, -1.0])
def test_both_tracks_have_a_ring_where_a_value_along_the_track_breaks(hand):
    design = laid(DOUBLE, 400.0, hand, 80.0, 5.0)
    points = (500.3, 502.3, 640.7)
    table = {"bed_split": tuple(zip(points, ("0", "1", "0.2"), strict=True))}
    design = replace(design, regions=(replace(design.regions[0], parameter_profiles=table),))
    for role in (None, "other_track"):
        track = design.alignment if role is None else design.targets["o"]
        bed = bed_of(bare(design), 0, {role})
        span = BedSpan(track.station_start, track.station_end, bed)
        ranges = track_ranges(track.station_start, track.station_end, "heavy_rail")
        rings = track_mesh_layout(track, ranges=ranges, beds=(span,)).stations
        beside = project_xy(design.alignment, track.horizontal.point(rings))[0]
        for point in points:
            assert np.abs(beside - point).min() < 1e-6


async def test_the_event_loop_never_looks_for_the_ramps_of_the_whole_track(monkeypatch):
    """Neither to give a section nor to draw a track; both tracks take the ramps found once."""
    wire = Wire()
    design, _start, _end, held = await with_a_table(wire)
    found: list[int] = []
    real = evaluate._region_ramps

    def noting(design, index, check, around=None):
        if around is None and design.prepared[index].eased:
            found.append(threading.get_ident())
        return real(design, index, check, around)

    monkeypatch.setattr(evaluate, "_region_ramps", noting)
    evaluate._KEPT.clear()
    rows = (await wire.ok("section.list", {}))["sections"]
    double = next(row["section_ref"] for row in rows if row["name"] == EXAMPLE_DOUBLE)
    other = await wire.ok("design.add_parallel", {"reference_id": design, "side": 1, "rule": {"d": 4.75}})
    region = {**held, "section_ref": double, "bindings": {"other_track": other["design_id"]}}
    region["parameter_profiles"] = {}
    await wire.ok("section.assign", {"design_id": design, "regions": [region]})
    assert found == []
    for track in (design, other["design_id"]):
        reply = await wire.ok("alignment.track_mesh", {"alignment_id": track, "chunk_indices": [0]})
        assert reply["ranges"][0]["beds_key"]
    assert len(found) == 1
    assert found[0] != threading.get_ident()

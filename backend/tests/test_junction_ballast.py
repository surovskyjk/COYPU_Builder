"""The ballast a junction measures (T-303): what its range takes from its plain tracks, and the bed under its
bearers beyond them. The expected volumes are written out here from the solver's bearers and the section's own
dimensions."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest

from coypu_design.junctions import JunctionPlacement, solve
from coypu_design.quantities.engine import compute
from coypu_design.quantities.junction_ballast import bed_area
from coypu_design.quantities.view import CorridorFact, EntityFact, JunctionFact, TrackFact
from coypu_design.sections.evaluate import CorridorDesign, SectionRegion
from coypu_design.sections.sweep import sweep
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from quantity_support import SyntheticView
from test_junction_solve import family
from test_sections import builtin, whole

LENGTH_M = 400.0
SHOULDER_M, SLEEPER_M = 0.4, 2.6
CROWN_M = SLEEPER_M / 2.0 + SHOULDER_M  # the half width of heavy_rail_ballasted_single's bed at its top
DEPTH_M, RUN, CROSSFALL = 0.8 - 0.2, 1.5, 0.04
SIDE_M2 = RUN * DEPTH_M**2 / 2.0
FLAT_M2 = 2.0 * CROWN_M * DEPTH_M + 2.0 * SIDE_M2
"""A bed on a flat formation; the plain one's falls outward to its toes."""
EDGE_M = DEPTH_M + CROSSFALL * CROWN_M  # the bed's depth at its shoulder
TOE_M = CROWN_M + EDGE_M / (1.0 / RUN - CROSSFALL)
PLAIN_M2 = (DEPTH_M + EDGE_M) * CROWN_M + EDGE_M * (TOE_M - CROWN_M)
TURNOUT, CROSSOVER = "heavy_rail_turnout_r300_1in9", "heavy_rail_crossover_r300_1in9"


def line(y: float = 0.0, heading: float = 0.0, x: float = 0.0, length: float = LENGTH_M) -> Alignment:
    return Alignment.flat(HorizontalAlignment((Line(x, y, heading, length),), station_start=0.0))


def deep(e, n):
    return np.full(len(e), -5.0), np.zeros(len(e), dtype=np.int16)


def solved(name: str, tracks: dict[str, Alignment], placement: JunctionPlacement, key: str = "j"):
    turnout = family(TURNOUT) if "crossover" in name else None
    solution = solve(family(name), placement, tracks, turnout_family=turnout)
    return JunctionFact(
        key,
        name,
        str(placement.kind),
        "heavy_rail",
        placement.main,
        placement.station,
        tracks[placement.main],
        solution.components,
        solution.extent,
    )


def view_of(
    tracks: dict[str, Alignment], *junctions: JunctionFact, section="heavy_rail_ballasted_single", **along
):
    taken = {
        key: tuple(sorted((lo, hi) for j in junctions for track, lo, hi in j.extent if track == key))
        for key in tracks
    }
    corridors = {}
    for key, alignment in tracks.items():
        region = replace(whole(alignment, builtin(section)), **along)
        design = CorridorDesign(alignment, (region,), heights=deep)
        corridors[key] = CorridorFact(key, design, sweep(design, spacing_m=10.0))
    return SyntheticView(
        entity_facts=(
            *(EntityFact(key, "alignment_design", "base", None, None, None, False) for key in tracks),
            *(EntityFact(j.entity_id, "junction", "base", None, None, None, False) for j in junctions),
        ),
        track_facts=tuple(
            TrackFact(key, "heavy_rail", 0.0, a.station_end, taken[key]) for key, a in tracks.items()
        ),
        corridor_facts=corridors,
        junction_facts=junctions,
    )


def ballast(view: SyntheticView) -> dict[str, float]:
    records = compute(view, "base", measures=("corridor", "junctions")).records
    return {r.entity_id: r.value for r in records if r.code == "layer.ballast.volume"}


def rows_of(fact: JunctionFact) -> dict[float, list[tuple[float, float]]]:
    """The beds' crowns under the bearers of each row: a shoulder past each bearer's ends."""
    rows: dict[float, list[tuple[float, float]]] = {}
    for b in fact.components.bearers:
        ends = (b.y_centre - b.length / 2.0 - SHOULDER_M, b.y_centre + b.length / 2.0 + SHOULDER_M)
        rows.setdefault(b.s, []).append(ends)
    return rows


def test_a_turnout_measures_the_plain_bed_it_took_and_the_bed_its_bearers_add():
    tracks = {"t": line()}
    fact = solved(TURNOUT, tracks, JunctionPlacement("turnout", "t", 100.0))
    ((_, lo, hi),) = fact.extent
    plain = ballast(view_of(tracks))["t"]
    assert plain == pytest.approx(PLAIN_M2 * LENGTH_M, rel=1e-9)
    held = ballast(view_of(tracks, fact))
    assert held["t"] == pytest.approx(PLAIN_M2 * (LENGTH_M - (hi - lo)), rel=1e-9)

    # every bearer lies over the main track, so a row widens its bed: 0.6 m each, the last one to the end
    rows = rows_of(fact)
    lengths = [0.6] * (len(rows) - 1) + [hi - lo - 0.6 * (len(rows) - 1)]
    added = 0.0
    for ((low, high),), length in zip(rows.values(), lengths, strict=True):
        added += (max(high, CROWN_M) - min(low, -CROWN_M) - 2.0 * CROWN_M) * DEPTH_M * length
    assert added > 5.0
    assert held["j"] == pytest.approx(PLAIN_M2 * (hi - lo) + added, rel=1e-9)

    leg = fact.components  # the leg's own bed: a plain track's over the junction's length
    assert leg.bearers and plain < held["t"] + held["j"] < plain + PLAIN_M2 * (hi - lo)


def test_the_bed_under_the_bearers_follows_a_table_along_the_track():
    """T-320: a shoulder that grows from 0.3 m to 0.5 m through the junction gives what the bearers add at the
    shoulder each row has there."""
    tracks = {"t": line()}
    fact = solved(TURNOUT, tracks, JunctionPlacement("turnout", "t", 100.0))
    ((_, lo, hi),) = fact.extent

    def added(**along) -> float:
        held, plain = ballast(view_of(tracks, fact, **along)), ballast(view_of(tracks, **along))
        return held["j"] + held["t"] - plain["t"]

    flat = [added(parameter_overrides={"ballast_shoulder": f"{width} m"}) for width in (0.3, 0.5)]
    constant = added(parameter_profiles={"ballast_shoulder": ((lo, "0.5 m"),)})
    assert constant == pytest.approx(flat[1], rel=1e-9)
    grows = added(parameter_profiles={"ballast_shoulder": ((lo, "0.3 m"), (hi, "0.5 m"))})
    wanted = 0.0
    crown = CROWN_M - 0.4  # half the sleeper: the section's own shoulder is 0.4 m
    rows = rows_of(fact)
    ends = [lo + 0.6 * k for k in range(len(rows))] + [hi]
    for ((low, high),), a, b in zip(rows.values(), ends, ends[1:], strict=False):
        shoulder = 0.3 + 0.2 * ((a + b) / 2.0 - lo) / (hi - lo)
        half = crown + shoulder
        low, high = low + 0.4 - shoulder, high - 0.4 + shoulder  # `rows_of` lays 0.4 m on both ends
        wanted += (max(high, half) - min(low, -half) - 2.0 * half) * DEPTH_M * (b - a)
    assert grows == pytest.approx(wanted, rel=2e-3)


@pytest.mark.parametrize("spacing", [4.5, 9.0])
def test_a_crossover_measures_the_beds_of_both_tracks_and_its_leg(spacing):
    tracks = {"t": line(), "u": line(y=spacing)}
    placement = JunctionPlacement("crossover", "t", 100.0, "left", 1, "u")
    fact = solved(CROSSOVER, tracks, placement)
    extent = {track: hi - lo for track, lo, hi in fact.extent}
    plain = ballast(view_of(tracks))
    held = ballast(view_of(tracks, fact))
    for track in tracks:
        assert held[track] == pytest.approx(plain[track] - PLAIN_M2 * extent[track], rel=1e-9)
    before, after = sum(plain.values()), sum(held.values())
    assert before + 5.0 < after < before + PLAIN_M2 * extent["t"]

    # the middle of the leg, half way between two tracks 9 m apart, has a bed of its own with both its sides
    if spacing == 9.0:
        crowns = [(y - CROWN_M, y + CROWN_M) for y in (0.0, 4.5, 9.0)]
        assert bed_area(crowns, DEPTH_M, RUN) - bed_area(crowns[::2], DEPTH_M, RUN) == pytest.approx(
            FLAT_M2 - 2.0 * (2.0 * RUN * DEPTH_M - 1.1) ** 2 / (4.0 * RUN), rel=1e-9
        )
        assert max(np.diff(list(rows_of(fact)))) < 1.0, "the leg has bearers all the way (T-300)"
        # where a range has rails and no bearer at all, every track and leg keeps a plain bed
        middle = [b.s for b in fact.components.bearers if 3.0 < b.y_centre < 6.0]
        kept = [b for b in fact.components.bearers if not min(middle) <= b.s <= max(middle)]
        assert max(middle) - min(middle) > 10.0
        bearers = type(fact.components.bearers)(kept)
        bare = replace(fact, components=replace(fact.components, bearers=bearers))
        assert ballast(view_of(tracks, bare))["j"] == pytest.approx(held["j"], rel=0.01)


def test_a_neighbours_bed_under_a_bearer_is_not_counted_again():
    """The leg of a turnout runs into the bed of a track 3.4 m beside it, their crowns touching."""
    fact = solved(TURNOUT, {"t": line()}, JunctionPlacement("turnout", "t", 100.0))
    free = ballast(view_of({"t": line()}, fact))["j"]
    beside = ballast(view_of({"t": line(), "u": line(y=2.0 * CROWN_M)}, fact))
    assert beside["u"] == pytest.approx(PLAIN_M2 * LENGTH_M, rel=1e-9)
    ((_, lo, hi),) = fact.extent
    left = sum((-CROWN_M - min(-CROWN_M, low)) * DEPTH_M * 0.6 for ((low, _),) in rows_of(fact).values())
    assert beside["j"] == pytest.approx(PLAIN_M2 * (hi - lo) + left, abs=0.02)
    assert beside["j"] < free - 5.0


def test_two_tracks_that_cross_share_one_bed():
    angle = math.atan(1.0 / 9.0)
    x, y = 200.0 - 200.0 * math.cos(angle), -200.0 * math.sin(angle)
    tracks = {"t": line(), "u": line(y, angle, x)}
    fact = solved("heavy_rail_diamond_1in9", tracks, JunctionPlacement("diamond", "t", 200.0, second="u"))
    ((_, lo, hi), (_, lo2, hi2)) = fact.extent
    held = ballast(view_of(tracks, fact))["j"]
    # one bed under both tracks: their crowns' width together, and one side at each edge
    crossed = 0.0
    n = 2000
    for s in lo + (np.arange(n) + 0.5) * (hi - lo) / n:
        off, half = (s - 200.0) * math.tan(angle), CROWN_M / math.cos(angle)
        width = max(off + half, CROWN_M) - min(off - half, -CROWN_M)
        crossed += (min(width, 2.0 * CROWN_M + 2.0 * half) * DEPTH_M + 2.0 * SIDE_M2) * (hi - lo) / n
    apart = PLAIN_M2 * (hi - lo + hi2 - lo2)
    crossed += (PLAIN_M2 - FLAT_M2) * (hi - lo + hi2 - lo2)  # the fall of each track's own formation
    assert held < apart * 0.8
    assert held == pytest.approx(crossed, rel=0.02)


def test_a_range_two_junctions_share_is_measured_once():
    tracks = {"t": line()}
    first = solved(TURNOUT, tracks, JunctionPlacement("turnout", "t", 100.0))
    again = replace(first, entity_id="k")
    one, both = ballast(view_of(tracks, first)), ballast(view_of(tracks, first, again))
    ((_, lo, hi),) = first.extent
    assert both["t"] == pytest.approx(one["t"], rel=1e-12)
    assert both["j"] == pytest.approx(one["j"], rel=1e-12)
    assert both["k"] == pytest.approx(one["j"] - PLAIN_M2 * (hi - lo), rel=1e-9)


def test_a_track_with_no_ballast_gives_the_junction_none():
    fact = solved(TURNOUT, {"t": line()}, JunctionPlacement("turnout", "t", 100.0))
    view = view_of({"t": line()}, fact)
    assert "j" not in ballast(replace(view, corridor_facts={}))


def test_a_junction_on_the_other_track_of_a_section_measures_that_tracks_bed():
    main, other = line(), line(y=4.0)
    fact = solved(TURNOUT, {"u": other}, JunctionPlacement("turnout", "u", 100.0))
    ((_, lo, hi),) = fact.extent
    region = SectionRegion(0.0, LENGTH_M, builtin("heavy_rail_ballasted_double"), {"other_track": "u"})
    design = CorridorDesign(main, (region,), targets={"u": other}, heights=deep)
    base = view_of({"t": main, "u": other}, fact)
    view = replace(
        base,
        corridor_facts={"t": CorridorFact("t", design, sweep(design, spacing_m=10.0))},
    )
    records = compute(view, "base", measures=("corridor", "junctions")).records
    found = {(r.entity_id, r.code): r.value for r in records if ".ballast" in r.code}
    whole_bed = found["t", "layer.ballast.volume"] / LENGTH_M
    assert found["t", "layer.ballast_2.volume"] == pytest.approx(whole_bed * (LENGTH_M - hi + lo), rel=1e-6)
    assert found["j", "layer.ballast.volume"] > whole_bed * (hi - lo) + 5.0

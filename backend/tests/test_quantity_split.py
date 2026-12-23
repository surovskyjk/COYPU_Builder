"""Station-range splits (T-211 Part B, contract 6, acceptance criterion 6 and the split mutants of criterion
9).

The seeded test runs 200 random breakpoint sets over Kralupy's corridor: the parts of every volume sum to the
unsplit volume within 1e-9 relative, and every per-length and point quantity keeps its total within 1e-12. The
other tests pin the rules on written-down records: the average end area is interpolated at a breakpoint, a
station on a breakpoint goes to the range that starts there, and a record on another track is kept whole.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterator

import numpy as np
import pytest

from coypu_design.quantities.engine import compute
from coypu_design.quantities.records import Pairs, Quantity, whole_count
from coypu_design.quantities.split import split
from quantity_support import Model, build_kralupy

TRACK = "track-a"
SEEDS = 200
VOLUME_REL = 1e-9
PER_LENGTH_REL = 1e-12
VOLUME_CODES = ("earthworks.cut", "earthworks.fill", "earthworks.topsoil")


@pytest.fixture(scope="module")
def kralupy(tmp_path_factory) -> Iterator[Model]:
    model = build_kralupy(tmp_path_factory.mktemp("split"))
    yield model
    model.close()


def quantity(code: str, value: float, s_from: float | None, s_to: float | None, track: str = TRACK, **kw):
    return Quantity(
        entity_id=kw.pop("entity_id", "e-1"),
        lineage="base",
        code=code,
        dimension=kw.pop("dimension", "length"),
        value=value,
        track_id=track,
        s_from=s_from,
        s_to=s_to,
        **kw,
    )


def totals(records) -> dict[str, float]:
    by_code: dict[str, list[float]] = defaultdict(list)
    for record in records:
        by_code[record.code].append(record.value)
    return {code: math.fsum(values) for code, values in by_code.items()}


def test_seeded_breakpoint_sets_on_kralupy_keep_every_volume_and_every_length_total(kralupy):
    """Criterion 6: for 200 seeded random sets of breakpoints, the parts of each volume sum to the unsplit
    volume within 1e-9 relative, and the per-length and point quantities keep their totals within 1e-12
    relative."""
    view = kralupy.view()
    variant = kralupy.project.active_variant_id()
    records = compute(view, variant).records
    track = kralupy.design_id
    extent = [r for r in records if r.code == "track.length" and r.track_id == track]
    assert extent, "the design's track has a length record"
    lo, hi = extent[0].s_from, extent[0].s_to
    original = totals(records)
    assert any(code in original for code in VOLUME_CODES)
    for seed in range(SEEDS):
        rng = np.random.default_rng(seed)
        count = int(rng.integers(1, 7))
        breakpoints = sorted(float(x) for x in rng.uniform(lo, hi, size=count))
        parts = split(records, track, breakpoints)
        split_totals = totals(parts)
        assert split_totals.keys() == original.keys(), f"seed {seed}"
        for code, value in original.items():
            if code in VOLUME_CODES or code.startswith("layer."):
                assert split_totals[code] == pytest.approx(value, rel=VOLUME_REL, abs=1e-12), (seed, code)
            else:
                assert split_totals[code] == pytest.approx(value, rel=PER_LENGTH_REL, abs=1e-12), (seed, code)


def test_a_volume_pair_split_at_a_breakpoint_interpolates_the_area_in_station():
    """Mutant B: a split that takes the nearer section's area. The area at station 3 of a pair from station 0
    (area 2) to station 10 (area 4) is 2.6, and the parts 6.9 and 23.1 sum to the pair's 30."""
    pairs = Pairs(
        stations=np.array([0.0, 10.0]),
        areas=np.array([2.0, 4.0]),
        used=np.array([True]),
    )
    volume = quantity("earthworks.cut", 30.0, 0.0, 10.0, dimension="volume", pairs=pairs)
    parts = sorted(split((volume,), TRACK, [3.0]), key=lambda r: r.s_from)
    assert [(p.s_from, p.s_to) for p in parts] == [(0.0, 3.0), (3.0, 10.0)]
    assert parts[0].value == pytest.approx(6.9, rel=1e-12)
    assert parts[1].value == pytest.approx(23.1, rel=1e-12)
    assert parts[0].value + parts[1].value == pytest.approx(30.0, rel=VOLUME_REL)
    assert all(p.pairs is None for p in parts)


def test_a_point_on_a_breakpoint_goes_to_the_range_that_starts_there():
    """Mutant B: a point quantity on a breakpoint put in the range that ends there. A turnout (a point record)
    at station 2000 with breakpoints at 1000, 2000 and 3000 is in [2000, 3000), and in no other range."""
    turnout = quantity("junction.count", 1.0, 2000.0, 2000.0, dimension="count", entity_id="junction-1")
    parts = split((turnout,), TRACK, [1000.0, 2000.0, 3000.0])
    assert [(p.s_from, p.s_to, p.value) for p in parts] == [(2000.0, 3000.0, 1.0)]


def test_a_point_strictly_inside_a_range_goes_to_that_range():
    pier = quantity("structure.bridge.pier.count", 1.0, 2500.0, 2500.0, dimension="count")
    parts = split((pier,), TRACK, [1000.0, 2000.0, 3000.0])
    assert [(p.s_from, p.s_to) for p in parts] == [(2000.0, 3000.0)]


def test_a_per_length_quantity_is_split_in_proportion_to_each_range_length():
    length = quantity("track.length", 1000.0, 0.0, 1000.0)
    parts = sorted(split((length,), TRACK, [250.0, 600.0]), key=lambda r: r.s_from)
    assert [(p.s_from, p.s_to) for p in parts] == [(0.0, 250.0), (250.0, 600.0), (600.0, 1000.0)]
    assert [p.value for p in parts] == pytest.approx([250.0, 350.0, 400.0], rel=PER_LENGTH_REL)


def test_a_record_on_another_track_or_with_no_station_is_kept_whole_with_no_range():
    other = quantity("track.length", 500.0, 0.0, 500.0, track="track-b")
    unplaced = quantity("item.mast.count", 1.0, None, None, dimension="count")
    parts = split((other, unplaced), TRACK, [100.0])
    assert [(p.track_id, p.s_from, p.s_to, p.value) for p in parts] == [
        ("track-b", None, None, 500.0),
        (TRACK, None, None, 1.0),
    ]


def test_no_breakpoints_leave_the_records_unchanged():
    records = (quantity("track.length", 1000.0, 0.0, 1000.0), quantity("junction.count", 1.0, 5.0, 5.0))
    assert split(records, TRACK, []) == records


def test_a_breakpoint_that_is_not_finite_is_refused_with_its_key():
    from coypu_kernel.messages import MessageError

    with pytest.raises(MessageError) as caught:
        split((quantity("track.length", 1.0, 0.0, 1.0),), TRACK, [float("nan")])
    assert caught.value.key == "quantities.breakpoint"


@pytest.mark.parametrize(
    ("value", "whole"), [(666.6667, 667.0), (148.7776, 149.0), (46.00004, 46.0), (46.01, 47.0)]
)
def test_a_count_a_length_gives_is_rounded_up_to_whole_things(value, whole):
    assert whole_count(value) == whole


def test_a_whole_count_is_split_into_whole_counts_that_sum_to_it():
    """667 sleepers over 400 m with a junction's 100 to 133.23 m left out of them."""
    record = Quantity(
        "t", "base", "section.sleepers", "count", 667.0, "t", 0.0, 400.0, without=((100.0, 133.23, 1.0),)
    )
    parts = split([record], "t", [100.0, 133.23, 210.0, 211.0])
    assert [part.value for part in parts] == [182.0, 0.0, 139.0, 2.0, 344.0]
    assert sum(part.value for part in parts) == 667.0
    exact = 667.0 / 366.77
    ends = np.cumsum([part.value for part in parts])
    assert ends == pytest.approx([exact * 100, exact * 100, exact * 176.77, exact * 177.77, 667.0], abs=0.5)

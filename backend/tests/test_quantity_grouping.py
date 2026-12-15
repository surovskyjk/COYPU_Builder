"""Grouping quantity records into exact partitions (T-211 Part A, contract 3, acceptance criterion 1)."""

from __future__ import annotations

import itertools
import math
from collections import Counter

import pytest

from coypu_design.quantities.engine import compute
from coypu_design.quantities.group import KEYS, NO_STATION, UNASSIGNED, group
from coypu_design.quantities.records import Quantity
from coypu_kernel.messages import MessageError
from quantity_support import build_kralupy


def record(
    code, value, *, track=None, s=None, wbs=None, status=None, stage=None, mode=None, dimension="length"
):
    s_from, s_to = s if s is not None else (None, None)
    return Quantity(
        entity_id="e1",
        lineage="base",
        code=code,
        dimension=dimension,
        value=value,
        track_id=track,
        s_from=s_from,
        s_to=s_to,
        status=status,
        stage_id=stage,
        wbs_code=wbs,
        mode=mode,
        source="test",
    )


def sums_of(sums):
    return {(item.code, item.dimension): item.value for item in sums}


def test_a_total_is_the_fsum_of_all_its_records_and_never_a_sum_of_subtotals():
    records = [
        record("x", 1e16, track="a"),
        record("x", 1.0, track="a"),
        record("x", -1e16, track="b"),
        record("x", 1.0, track="b"),
    ]
    grouping = group(records, ("track",))
    total = sums_of(grouping.total)[("x", "length")]
    assert total == math.fsum(r.value for r in records) == 2.0
    subtotals = [sums_of(g.sums)[("x", "length")] for g in grouping.groups]
    assert math.fsum(subtotals) == 0.0
    assert total != sum(subtotals)


def test_the_groups_of_a_key_sum_to_the_total_per_code_within_1e_12():
    records = [record("a", 0.1, track="t1"), record("a", 0.2, track="t1"), record("a", 0.3, track="t2")]
    grouping = group(records, ("track",))
    for key, total in sums_of(grouping.total).items():
        parts = [sums_of(g.sums)[key] for g in grouping.groups]
        assert math.fsum(parts) == pytest.approx(total, rel=1e-12)


def test_groups_are_sorted_and_a_missing_track_sorts_last_as_no_station():
    records = [record("a", 1.0, track="b"), record("a", 1.0, track=None), record("a", 1.0, track="a")]
    grouping = group(records, ("track",))
    assert [g.labels for g in grouping.groups] == [("a",), ("b",), (NO_STATION,)]


def test_a_missing_status_or_stage_or_mode_is_unassigned_and_sorts_last():
    records = [
        record("a", 1.0, status="done"),
        record("a", 1.0, status=None),
        record("a", 1.0, status="draft"),
    ]
    grouping = group(records, ("status",))
    assert [g.labels for g in grouping.groups] == [("done",), ("draft",), (UNASSIGNED,)]


def test_a_range_key_is_labelled_by_its_bounds_and_sorted_by_them():
    records = [record("a", 1.0, s=(500.0, 900.0)), record("a", 1.0, s=(0.0, 500.0)), record("a", 1.0)]
    grouping = group(records, ("range",))
    assert [g.labels for g in grouping.groups] == [("0 to 500",), ("500 to 900",), (NO_STATION,)]


def test_a_wbs_depth_key_cuts_the_code_and_natural_order_is_kept():
    records = [
        record("a", 1.0, wbs="1.10"),
        record("a", 1.0, wbs="1.2.3"),
        record("a", 1.0, wbs="2"),
        record("a", 1.0, wbs=None),
    ]
    grouping = group(records, (("wbs", 1),))
    assert [g.labels for g in grouping.groups] == [("1",), ("2",), (UNASSIGNED,)]
    assert grouping.groups[0].count == 2


def test_a_wbs_filter_matches_a_code_and_its_descendants_only():
    records = [
        record("a", 1.0, wbs="1"),
        record("a", 1.0, wbs="1.2"),
        record("a", 1.0, wbs="10"),
    ]
    grouping = group(records, ("code",), {"wbs": "1"})
    assert grouping.count == 2


def test_a_code_filter_ending_in_a_star_matches_the_prefix():
    records = [record("earthworks.cut", 1.0), record("earthworks.fill", 1.0), record("track.length", 1.0)]
    assert group(records, ("code",), {"code": "earthworks.*"}).count == 2


def test_a_list_filter_selects_any_of_its_values():
    records = [record("a", 1.0, mode="heavy_rail"), record("a", 1.0, mode="tram"), record("a", 1.0)]
    assert group(records, ("mode",), {"mode": ["heavy_rail", "tram"]}).count == 2


def test_a_range_filter_keeps_only_records_within_it():
    records = [record("a", 1.0, s=(10.0, 20.0)), record("a", 1.0, s=(10.0, 40.0)), record("a", 1.0)]
    assert group(records, ("code",), {"range": (0.0, 30.0)}).count == 1


def test_the_variant_key_reads_the_variant_id():
    records = [record("a", 1.0)]
    grouping = group(records, ("variant",), variant_id="v9")
    assert grouping.groups[0].labels == ("v9",)


def test_an_unknown_key_is_refused_with_its_key():
    with pytest.raises(MessageError) as caught:
        group([record("a", 1.0)], ("colour",))
    assert caught.value.key == "quantities.unknown_key"
    assert caught.value.message_args["name"] == "colour"


def test_a_wbs_depth_below_one_is_refused_with_its_key():
    with pytest.raises(MessageError) as caught:
        group([record("a", 1.0)], (("wbs", 0),))
    assert caught.value.key == "quantities.key_depth"


def test_every_record_is_in_exactly_one_group_for_every_key_tuple():
    records = [
        record("a", 1.0, track="t1", s=(0.0, 10.0), status="done", mode="heavy_rail", wbs="1.1"),
        record("b", 2.0, track="t1", s=(10.0, 20.0), status="done", mode="heavy_rail", wbs="1.2"),
        record("a", 3.0, track="t2", s=None, status=None, mode="tram", wbs=None),
        record("b", 4.0, track=None, s=None, status="draft", mode=None, wbs="2"),
    ]
    for keys in (("track",), (("wbs", 1),), ("range", "mode"), tuple(KEYS)):
        grouping = group(records, keys)
        assert sum(g.count for g in grouping.groups) == len(records) == grouping.count


def oracle_value(item: Quantity, key, variant: str) -> object:
    name = key if isinstance(key, str) else key[0]
    if name == "wbs":
        return item.wbs_code
    if name == "track":
        return item.track_id
    if name == "range":
        return None if item.s_from is None or item.s_to is None else (item.s_from, item.s_to)
    if name == "variant":
        return variant
    if name == "status":
        return item.status
    if name == "stage":
        return item.stage_id
    if name == "mode":
        return item.mode
    return item.code


@pytest.fixture(scope="module")
def kralupy(tmp_path_factory):
    model = build_kralupy(
        tmp_path_factory.mktemp("kralupy_groups"),
        catenary="catenary_mast_assembly",
        catenary_to=6350.0,
    )
    try:
        yield model
    finally:
        model.close()


def test_the_partitions_of_kralupy_are_exact_for_every_single_key_and_every_pair(kralupy):
    """Acceptance criterion 1: on Kralupy's derived track with its section change and a catenary array, every
    single key and every pair of keys partitions the records exactly: each record is in exactly one group
    (checked against an independent key oracle), and each total is the fsum of the group sums."""
    variant = kralupy.project.active_variant_id()
    records = compute(kralupy.view(), variant).records
    assert len(records) > 100
    assert {item.track_id for item in records if item.track_id is not None} == {
        kralupy.design_id,
        kralupy.parallel_id,
    }
    key_tuples = [(key,) for key in KEYS] + list(itertools.combinations(KEYS, 2))
    assert len(key_tuples) == 36
    for keys in key_tuples:
        grouping = group(records, keys, variant_id=variant)
        expected = Counter(tuple(oracle_value(item, key, variant) for key in keys) for item in records)
        got = {group_.keys: group_.count for group_ in grouping.groups}
        assert len(got) == len(grouping.groups), keys
        assert got == dict(expected), keys
        assert grouping.count == len(records)
        assert sum(group_.count for group_ in grouping.groups) == len(records)
        for pair, total in sums_of(grouping.total).items():
            parts = [sums_of(group_.sums)[pair] for group_ in grouping.groups if pair in sums_of(group_.sums)]
            assert math.fsum(parts) == pytest.approx(total, rel=1e-12, abs=1e-12), (keys, pair)


def test_the_kralupy_corridor_records_lie_on_their_track_in_the_section_regions(kralupy):
    view = kralupy.view()
    records = compute(view, kralupy.project.active_variant_id()).records
    earthworks = [item for item in records if item.code.startswith("earthworks.")]
    parallel = next(track for track in view.tracks() if track.entity_id == kralupy.parallel_id)
    assert {(item.track_id, item.s_from, item.s_to) for item in earthworks} == {
        (kralupy.design_id, 1000.0, 9000.0),
        (kralupy.design_id, 9000.0, 17000.0),
        (kralupy.parallel_id, parallel.station_from, parallel.station_to),
    }


def test_every_track_of_the_kralupy_model_has_its_track_length_and_its_corridor_records(kralupy):
    view = kralupy.view()
    records = compute(view, kralupy.project.active_variant_id()).records
    for track in view.tracks():
        lengths = [
            item for item in records if item.code == "track.length" and item.track_id == track.entity_id
        ]
        assert len(lengths) == 1
        assert lengths[0].value == pytest.approx(track.station_to - track.station_from, rel=1e-12)
        corridor = [
            item
            for item in records
            if item.code.startswith(("earthworks.", "layer.", "surface."))
            and item.track_id == track.entity_id
        ]
        assert corridor, track.entity_id

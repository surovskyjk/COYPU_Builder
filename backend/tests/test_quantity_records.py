"""The quantity records and the result of a run (T-211 Part A, contract 1, ADR 0027 §1)."""

from __future__ import annotations

import dataclasses

import pytest

from coypu_design.message_keys import MESSAGES
from coypu_design.quantities.context import dimension_name
from coypu_design.quantities.engine import ALL_MEASURES, compute
from coypu_design.quantities.records import DIMENSIONS, NotMeasured, Quantity, QuantityResult
from coypu_design.quantities.view import EntityFact
from coypu_kernel.messages import MessageError
from coypu_params.units import AREA, DIMENSIONLESS, LENGTH, MASS, TIME, VOLUME
from quantity_support import slab_view


def test_a_quantity_is_frozen_and_holds_the_contract_fields():
    names = [field.name for field in dataclasses.fields(Quantity)]
    assert names == [
        "entity_id",
        "lineage",
        "code",
        "dimension",
        "value",
        "track_id",
        "s_from",
        "s_to",
        "status",
        "stage_id",
        "wbs_code",
        "mode",
        "source",
        "facts",
        "basis",  # T-322: the measuring rule's value, the other value, and whose sleepers a bed gives up
        "other",
        "sleepers",
        "without",  # T-297: the ranges of a per-length quantity a junction counts instead, for a split
        "pairs",  # T-211 B: a volume's per-pair areas, for a split; not compared and never on the wire
        "course",  # T-320: how one that changes along the track runs, for a split; as `pairs`
    ]
    record = Quantity("e", "base", "track.length", "length", 1.0)
    with pytest.raises(dataclasses.FrozenInstanceError):
        record.value = 2.0  # type: ignore[misc]


def test_a_quantity_result_is_frozen_and_holds_the_contract_fields():
    names = [field.name for field in dataclasses.fields(QuantityResult)]
    assert names == [
        "variant_id",
        "history_position",
        "records",
        "not_measured",
        "wbs_template_hash",
        "section_hashes",
        "rules",  # T-322: the measuring rules the values follow
    ]
    names = [field.name for field in dataclasses.fields(NotMeasured)]
    assert names == ["key", "entity_id", "kind", "reason", "length_m"]  # T-322: a stretch's length
    result = compute(slab_view(), "v1")
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.variant_id = "other"  # type: ignore[misc]


def test_the_dimensions_are_the_five_of_adr_0027():
    assert DIMENSIONS == ("length", "area", "volume", "mass", "count")


@pytest.mark.parametrize(
    ("dimension", "name"),
    [(LENGTH, "length"), (AREA, "area"), (VOLUME, "volume"), (MASS, "mass"), (DIMENSIONLESS, "count")],
)
def test_a_dimension_maps_to_its_record_name(dimension, name):
    assert dimension_name(dimension, "owner", "name") == name


def test_a_time_is_no_record_dimension_and_is_refused_with_its_key():
    with pytest.raises(MessageError) as caught:
        dimension_name(TIME, "owner", "speed")
    assert caught.value.key == "quantities.dimension"
    assert caught.value.message_args["name"] == "speed"
    assert caught.value.key in MESSAGES


def test_a_value_is_a_float_and_a_record_carries_its_source():
    result = compute(slab_view(), "v1")
    assert result.records
    for record in result.records:
        assert isinstance(record.value, float)
        assert record.source


def test_the_result_is_keyed_by_the_variant_and_the_history_position():
    view = slab_view()
    view.position = 42
    result = compute(view, "v1")
    assert result.variant_id == "v1"
    assert result.history_position == 42


def test_the_records_are_sorted_by_entity_code_and_station():
    result = compute(slab_view(), "v1")

    def key(record: Quantity):
        return (
            record.entity_id,
            record.code,
            record.s_from is None,
            0.0 if record.s_from is None else record.s_from,
        )

    keys = [key(record) for record in result.records]
    assert keys == sorted(keys)


def test_a_plain_design_and_an_object_and_a_generator_are_not_listed_as_unmeasured():
    view = slab_view()
    view.entity_facts = view.entity_facts + (
        EntityFact("obj-1", "object", "base", None, None, None, False),
        EntityFact("gen-1", "generator", "base", None, None, None, False),
    )
    assert compute(view, "v1").not_measured == ()


def test_a_generated_design_is_listed_as_not_measured_and_a_junction_is_not_because_it_has_measures():
    view = slab_view()
    view.entity_facts = view.entity_facts + (
        EntityFact("leg-1", "alignment_design", "base", None, None, None, True),
        EntityFact("junction-1", "junction", "base", None, None, None, False),
    )
    listed = compute(view, "v1").not_measured
    assert listed == (NotMeasured("leg-1", "leg-1", "alignment_design", "no_measure"),)


def test_a_subset_of_the_measures_computes_only_those():
    records = compute(slab_view(), "v1", measures=("track",)).records
    assert {record.code for record in records} == {"track.length"}


def test_all_the_measures_are_the_five_families_of_parts_a_and_b():
    assert ALL_MEASURES == frozenset({"track", "corridor", "items", "junctions", "structures", "cables"})


def test_an_unknown_measure_is_refused_with_its_key():
    with pytest.raises(MessageError) as caught:
        compute(slab_view(), "v1", measures=("track", "roads"))
    assert caught.value.key == "quantities.unknown_measure"
    assert caught.value.message_args["name"] == "roads"

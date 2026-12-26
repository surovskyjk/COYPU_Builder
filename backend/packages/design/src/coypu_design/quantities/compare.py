"""The variant comparison (ADR 0027 §7, contract 6 of T-212): the quantities of two variants side by side.

`compare(a, b, keys, filters)` reads two quantity results. Each side's selected records are grouped by `keys`
(the keys and filters of `group`), and within a group they are paired by `(lineage, code)` rather than by
entity id, so that an object copied into a variant compares with its original (ADR 0014). The records of one
pair within one variant are summed with `math.fsum`. A pair, or a whole group, found on one side only shows
zero for the other side: nothing is dropped.

A track is keyed by its entity id, which differs between two variants of the same track; so before grouping,
each record of `a` that lies along a track of `a` whose lineage `b` holds takes `b`'s id for it. The two sides
then share the track's groups and labels.

A group's sums per `(code, dimension)` are `math.fsum` over that side's records, as `quantities.get` sums
them, and the total over all the selected records of each side; the difference is `b − a`. So the total's
difference is the difference of the two variants' totals.

Both sides are read by one set of measuring rules (T-322), `b`'s: a result measured by others gives its other
values, which its records hold, so a difference is never one of the rules.

With a price list, each side is priced by `cost.estimate` over the same records and groups, and its lines are
paired by group and item code: an amount difference is exactly `b`'s line amount less `a`'s.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal

from coypu_design.cost.estimate import QUANTITY_PLACES, Estimate, EstimateLine, estimate
from coypu_design.cost.pricelist import PriceList
from coypu_design.quantities.group import Key, order_of, partition, select
from coypu_design.quantities.records import Quantity, QuantityResult, with_rules


@dataclass(frozen=True)
class CompareSum:
    """One `(code, dimension)` on both sides: the `fsum` of each side's records and `b − a`."""

    code: str
    dimension: str
    a: float
    b: float
    difference: float


@dataclass(frozen=True)
class PairRow:
    """One pair `(lineage, code)` of a group: each side's records summed, and `b − a`."""

    lineage: str
    code: str
    dimension: str
    a: float
    b: float
    difference: float


@dataclass(frozen=True)
class CompareGroup:
    """One group of the keys on either side: its labels, its sums by code and its pairs."""

    labels: tuple[str, ...]
    sums: tuple[CompareSum, ...]
    rows: tuple[PairRow, ...]


@dataclass(frozen=True)
class AmountRow:
    """One price item in one group on either side: each side's quantity and amount (zero on a side without
    the line), and the amount's difference `b − a`, exact."""

    labels: tuple[str, ...]
    code: str
    name: str
    unit: str
    quantity_a: Decimal
    quantity_b: Decimal
    amount_a: Decimal
    amount_b: Decimal
    difference: Decimal


@dataclass(frozen=True)
class Comparison:
    """Two variants compared. `amounts`, `estimate_a` and `estimate_b` are set only with a price list."""

    variant_a: str
    variant_b: str
    keys: tuple[Key, ...]
    groups: tuple[CompareGroup, ...]
    total: tuple[CompareSum, ...]
    amounts: tuple[AmountRow, ...] = ()
    estimate_a: Estimate | None = None
    estimate_b: Estimate | None = None


def _tracks_as_b(a: Sequence[Quantity], b: Sequence[Quantity]) -> tuple[Quantity, ...]:
    """`a`'s records, each along a track whose lineage `b` holds taking `b`'s id for that track."""
    lineage_in_a = {record.entity_id: record.lineage for record in a}
    id_in_b = {record.lineage: record.entity_id for record in b}
    found: list[Quantity] = []
    for record in a:
        track = record.track_id
        lineage = None if track is None else lineage_in_a.get(track)
        twin = None if lineage is None else id_in_b.get(lineage)
        found.append(record if twin is None or twin == track else replace(record, track_id=twin))
    return tuple(found)


def _by_code(records: Sequence[Quantity]) -> dict[tuple[str, str], float]:
    values: dict[tuple[str, str], list[float]] = {}
    for record in records:
        values.setdefault((record.code, record.dimension), []).append(record.value)
    return {key: math.fsum(items) for key, items in values.items()}


def _by_pair(records: Sequence[Quantity]) -> dict[tuple[str, str, str], float]:
    values: dict[tuple[str, str, str], list[float]] = {}
    for record in records:
        values.setdefault((record.code, record.lineage, record.dimension), []).append(record.value)
    return {key: math.fsum(items) for key, items in values.items()}


def _sums(a: Sequence[Quantity], b: Sequence[Quantity]) -> tuple[CompareSum, ...]:
    side_a, side_b = _by_code(a), _by_code(b)
    sums: list[CompareSum] = []
    for key in sorted(side_a.keys() | side_b.keys()):
        code, dimension = key
        value_a, value_b = side_a.get(key, 0.0), side_b.get(key, 0.0)
        sums.append(CompareSum(code, dimension, value_a, value_b, value_b - value_a))
    return tuple(sums)


def _rows(a: Sequence[Quantity], b: Sequence[Quantity]) -> tuple[PairRow, ...]:
    side_a, side_b = _by_pair(a), _by_pair(b)
    rows: list[PairRow] = []
    for key in sorted(side_a.keys() | side_b.keys()):
        code, lineage, dimension = key
        value_a, value_b = side_a.get(key, 0.0), side_b.get(key, 0.0)
        rows.append(PairRow(lineage, code, dimension, value_a, value_b, value_b - value_a))
    return tuple(rows)


def _amounts(
    a: Estimate, b: Estimate, pricelist: PriceList, groups: Sequence[tuple[str, ...]]
) -> tuple[AmountRow, ...]:
    """The lines of two estimates of the same groups, paired by labels and item code: by the comparison's
    groups, then by the list's item order within a group."""
    lines_a = {(line.labels, line.code): line for line in a.lines}
    lines_b = {(line.labels, line.code): line for line in b.lines}
    order = {item.code: index for index, item in enumerate(pricelist.items)}
    no_amount = Decimal(0).scaleb(-pricelist.decimals)
    no_quantity = Decimal(0).scaleb(-QUANTITY_PLACES)
    rows: list[AmountRow] = []
    for labels in groups:
        codes = {code for held, code in lines_a.keys() | lines_b.keys() if held == labels}
        for code in sorted(codes, key=order.__getitem__):
            line_a: EstimateLine | None = lines_a.get((labels, code))
            line_b: EstimateLine | None = lines_b.get((labels, code))
            shown = line_b if line_b is not None else line_a
            assert shown is not None
            amount_a = no_amount if line_a is None else line_a.amount
            amount_b = no_amount if line_b is None else line_b.amount
            rows.append(
                AmountRow(
                    labels=labels,
                    code=code,
                    name=shown.name,
                    unit=shown.unit,
                    quantity_a=no_quantity if line_a is None else line_a.quantity,
                    quantity_b=no_quantity if line_b is None else line_b.quantity,
                    amount_a=amount_a,
                    amount_b=amount_b,
                    difference=amount_b - amount_a,
                )
            )
    return tuple(rows)


def compare(
    a: QuantityResult,
    b: QuantityResult,
    keys: Sequence[Key] = (),
    filters: Mapping[Key, object] | None = None,
    *,
    pricelist: PriceList | None = None,
) -> Comparison:
    """`a` and `b` side by side, by the groups of `keys` (see the module). Raises a keyed `MessageError` for a
    key that is not a grouping key."""
    keys = tuple(keys)
    a = with_rules(a, b.rules)
    records_a = select(_tracks_as_b(a.records, b.records), filters, variant_id=a.variant_id)
    records_b = select(b.records, filters, variant_id=b.variant_id)
    parts_a = {part.keys: part for part in partition(records_a, keys, variant_id=a.variant_id)}
    parts_b = {part.keys: part for part in partition(records_b, keys, variant_id=b.variant_id)}
    groups: list[CompareGroup] = []
    for values in sorted(parts_a.keys() | parts_b.keys(), key=lambda values: order_of(keys, values)):
        part_a, part_b = parts_a.get(values), parts_b.get(values)
        on_a = () if part_a is None else part_a.records
        on_b = () if part_b is None else part_b.records
        shown = part_b if part_b is not None else part_a
        assert shown is not None
        groups.append(CompareGroup(shown.labels, _sums(on_a, on_b), _rows(on_a, on_b)))
    total = _sums(records_a, records_b)
    if pricelist is None:
        return Comparison(a.variant_id, b.variant_id, keys, tuple(groups), total)
    priced_a = estimate(replace(a, records=records_a), pricelist, group_by=keys)
    priced_b = estimate(replace(b, records=records_b), pricelist, group_by=keys)
    amounts = _amounts(priced_a, priced_b, pricelist, [group.labels for group in groups])
    return Comparison(a.variant_id, b.variant_id, keys, tuple(groups), total, amounts, priced_a, priced_b)

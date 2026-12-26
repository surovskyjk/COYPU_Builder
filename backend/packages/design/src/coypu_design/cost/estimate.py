"""The estimate (ADR 0027 §5, contracts 3 and 4 of T-212): a variant's quantity records priced by a price
list.

For each selected record, the status rule of its status decides whether it is priced at all:
- `skip` counts it as skipped, by status;
- `price` prices it with the first item, in file order, whose match holds for the record's facts (its
  `quantity` fact is the record's code) and whose unit has the record's dimension;
- `item` prices it with the named item alone, when that item's match holds.

A zone of a fill (T-322) with no price of its own takes the fill's, and its line says so (`as_fill`).

A record that should be priced and that no item prices is unpriced: it is listed by code and dimension with
its value, and counted by status, never dropped and never priced at zero.

Money is decimal. A line is one item in one group of `group_by`. The records of a line are summed with
`math.fsum` in SI units, converted to the item's unit, and rounded once to 6 decimals as a `Decimal` made from
the float's `repr`. The line's amount is that quantity times the unit price, rounded half-even to the list's
decimals. A group's subtotal, the priced total and the total are exact `Decimal` sums of the rounded amounts,
so each equals the sum of the lines it shows. The adjustments follow in file order: each is its percent of the
priced total (`subtotal`), or of the priced total and the adjustments before it (`running`), rounded as a line
is. No float is held in an `Estimate`.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from typing import Final

from coypu_design.cost.pricelist import PriceItem, PriceList
from coypu_design.cost.schema import ITEM, SKIP
from coypu_design.quantities.group import UNASSIGNED, Key, partition, select
from coypu_design.quantities.records import Quantity, QuantityResult
from coypu_design.wbs.match import matches

QUANTITY_PLACES: Final = 6
"""The decimals a line's quantity is rounded to, once (ADR 0027 §5)."""
_QUANTITY_STEP: Final = Decimal(1).scaleb(-QUANTITY_PLACES)
_HUNDRED: Final = Decimal(100)
_CONTEXT: Final = Context(prec=60, rounding=ROUND_HALF_EVEN)
"""Wide enough that no sum or product of amounts and quantities is rounded before it is quantized."""

FILL: Final = "earthworks.fill"
ZONE_PREFIX: Final = "earthworks.fill."
"""The code of a fill's zone is the fill's and its own (T-322)."""
PRICED: Final = "priced"
SKIPPED: Final = "skipped"
UNPRICED: Final = "unpriced"
SUBTOTAL: Final = "subtotal"


@dataclass(frozen=True)
class EstimateLine:
    """One item in one group: the group's labels per key, the item's code, name and unit, the quantity in that
    unit, the unit price, the amount, and how many records the line sums. `as_fill` holds the codes of the
    fill's zones among them that have no price of their own and take the fill's (T-322), and `measured` the
    values of the measuring rules the records follow, sorted."""

    labels: tuple[str, ...]
    code: str
    name: str
    unit: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal
    count: int
    as_fill: tuple[str, ...] = ()
    measured: tuple[str, ...] = ()


@dataclass(frozen=True)
class Subtotal:
    """The sum of the amounts of one group's lines."""

    labels: tuple[str, ...]
    amount: Decimal


@dataclass(frozen=True)
class AdjustmentLine:
    """An adjustment as applied: its code, name and percent, what it applies to, the amount it was taken of,
    and its own amount."""

    code: str
    name: str
    percent: Decimal
    applies_to: str
    base: Decimal
    amount: Decimal


@dataclass(frozen=True)
class Unpriced:
    """The records of one code and dimension that should be priced and that no item prices: their value in SI
    units, summed and rounded to 6 decimals, and their count."""

    code: str
    dimension: str
    value: Decimal
    count: int


@dataclass(frozen=True)
class StatusCount:
    """How many records of one status (`unassigned` for a record with none)."""

    status: str
    count: int


@dataclass(frozen=True)
class Estimate:
    """A priced variant (contract 4). `priced_total` is the sum of the lines; `total` adds the adjustments.
    `unpriced_counts` and `skipped` count the records by status."""

    currency: str
    decimals: int
    pricelist_hash: str
    keys: tuple[Key, ...]
    lines: tuple[EstimateLine, ...]
    subtotals: tuple[Subtotal, ...]
    priced_total: Decimal
    adjustments: tuple[AdjustmentLine, ...]
    total: Decimal
    unpriced: tuple[Unpriced, ...]
    unpriced_counts: tuple[StatusCount, ...]
    skipped: tuple[StatusCount, ...]


def _facts(record: Quantity) -> Mapping[str, object]:
    facts: dict[str, object] = dict(record.facts)
    facts["quantity"] = record.code
    if record.status is not None:
        facts.setdefault("status", record.status)
    if record.mode is not None:
        facts.setdefault("mode", record.mode)
    return facts


def _fits(item: PriceItem, record: Quantity, facts: Mapping[str, object]) -> bool:
    return item.dimension == record.dimension and matches(item.match, facts)


def classify(pricelist: PriceList, record: Quantity) -> tuple[str, PriceItem | None]:
    """What the price list does with one record: `(PRICED, item)`, `(SKIPPED, None)` or `(UNPRICED, None)`.

    A zone of a fill (T-322) that no item names apart from the fill takes the item of the fill, so cutting a
    fill into zones never changes what it costs (`priced_as_fill`)."""
    rule = pricelist.rule_for(record.status)
    if rule.action == SKIP:
        return SKIPPED, None
    facts = _facts(record)
    items = pricelist.items
    if rule.action == ITEM:
        assert rule.item is not None
        items = (pricelist.item(rule.item),)
    if record.code.startswith(ZONE_PREFIX):
        fill = {**facts, "quantity": FILL}
        for item in items:
            if _fits(item, record, facts) and not matches(item.match, fill):
                return PRICED, item
        facts = fill
    for item in items:
        if _fits(item, record, facts):
            return PRICED, item
    return UNPRICED, None


def priced_as_fill(item: PriceItem, record: Quantity) -> bool:
    """Whether `item`, which prices `record`, is a price of the fill that does not name the record's zone."""
    return record.code.startswith(ZONE_PREFIX) and not matches(item.match, _facts(record))


def _rounded(value: float, step: Decimal) -> Decimal:
    """A float as a `Decimal` from its `repr`, rounded half-even to `step`; a zero has no sign."""
    with localcontext(_CONTEXT):
        rounded = Decimal(repr(value)).quantize(step)
    return rounded.copy_abs() if rounded.is_zero() else rounded


def line_quantity(item: PriceItem, si_values: Sequence[float]) -> Decimal:
    """The quantity of a line: the records' SI values summed with `math.fsum`, in the item's unit, rounded
    once to 6 decimals."""
    return _rounded(item.to_unit(math.fsum(si_values)), _QUANTITY_STEP)


def amount_of(quantity: Decimal, unit_price: Decimal, decimals: int) -> Decimal:
    """`quantity × unit_price`, rounded half-even to `decimals` places."""
    with localcontext(_CONTEXT):
        return (quantity * unit_price).quantize(Decimal(1).scaleb(-decimals))


def _sum(amounts: Sequence[Decimal], decimals: int) -> Decimal:
    with localcontext(_CONTEXT):
        return sum(amounts, Decimal(0).quantize(Decimal(1).scaleb(-decimals)))


def _counts(counter: Counter[str]) -> tuple[StatusCount, ...]:
    return tuple(StatusCount(status, count) for status, count in sorted(counter.items()))


def _adjustments(pricelist: PriceList, priced_total: Decimal) -> tuple[tuple[AdjustmentLine, ...], Decimal]:
    step = Decimal(1).scaleb(-pricelist.decimals)
    applied: list[AdjustmentLine] = []
    running = priced_total
    with localcontext(_CONTEXT):
        for adjustment in pricelist.adjustments:
            base = priced_total if adjustment.applies_to == SUBTOTAL else running
            amount = (base * adjustment.percent / _HUNDRED).quantize(step)
            applied.append(
                AdjustmentLine(
                    adjustment.code, adjustment.name, adjustment.percent, adjustment.applies_to, base, amount
                )
            )
            running += amount
    return tuple(applied), running


def estimate(
    result: QuantityResult,
    pricelist: PriceList,
    *,
    group_by: Sequence[Key] = (),
    filters: Mapping[Key, object] | None = None,
) -> Estimate:
    """The estimate of `result`'s records that pass `filters`, by the groups of `group_by` (the keys and the
    filters of `quantities.group`), priced by `pricelist` (see the module). Raises a keyed `MessageError` for
    a key that is not a grouping key."""
    keys = tuple(group_by)
    chosen = select(result.records, filters, variant_id=result.variant_id)
    order = {item.code: index for index, item in enumerate(pricelist.items)}
    lines: list[EstimateLine] = []
    subtotals: list[Subtotal] = []
    skipped: Counter[str] = Counter()
    unpriced_counts: Counter[str] = Counter()
    unpriced: dict[tuple[str, str], list[float]] = {}
    for part in partition(chosen, keys, variant_id=result.variant_id):
        priced: dict[str, list[Quantity]] = {}
        for record in part.records:
            outcome, item = classify(pricelist, record)
            status = UNASSIGNED if record.status is None else record.status
            if outcome == SKIPPED:
                skipped[status] += 1
            elif outcome == UNPRICED:
                unpriced_counts[status] += 1
                unpriced.setdefault((record.code, record.dimension), []).append(record.value)
            else:
                assert item is not None
                priced.setdefault(item.code, []).append(record)
        group_lines: list[EstimateLine] = []
        for code in sorted(priced, key=order.__getitem__):
            item = pricelist.item(code)
            records = priced[code]
            quantity = line_quantity(item, [record.value for record in records])
            amount = amount_of(quantity, item.unit_price, pricelist.decimals)
            group_lines.append(
                EstimateLine(
                    part.labels,
                    item.code,
                    item.name,
                    item.unit,
                    quantity,
                    item.unit_price,
                    amount,
                    len(records),
                    tuple(sorted({record.code for record in records if priced_as_fill(item, record)})),
                    tuple(sorted({record.basis for record in records if record.basis})),
                )
            )
        if group_lines:
            lines.extend(group_lines)
            subtotals.append(
                Subtotal(part.labels, _sum([line.amount for line in group_lines], pricelist.decimals))
            )
    priced_total = _sum([line.amount for line in lines], pricelist.decimals)
    adjustments, total = _adjustments(pricelist, priced_total)
    return Estimate(
        currency=pricelist.currency,
        decimals=pricelist.decimals,
        pricelist_hash=pricelist.hash,
        keys=keys,
        lines=tuple(lines),
        subtotals=tuple(subtotals),
        priced_total=priced_total,
        adjustments=adjustments,
        total=total,
        unpriced=tuple(
            Unpriced(code, dimension, _rounded(math.fsum(values), _QUANTITY_STEP), len(values))
            for (code, dimension), values in sorted(unpriced.items())
        ),
        unpriced_counts=_counts(unpriced_counts),
        skipped=_counts(skipped),
    )

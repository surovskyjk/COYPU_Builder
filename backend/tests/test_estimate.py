"""T-212 Part A (ADR 0027 §5, contracts 3 and 4, acceptance criteria 2 to 4): the estimate.

Money is exact: an amount rounds half-even as `Decimal` does, a line is rounded once (not per record), a total
is the `Decimal` sum of the lines shown, and no float is held anywhere in an estimate. The status rules skip
existing and to-be-removed work by default, and a list prices removal when it says so. The first item that
matches prices a record. An adjustment on `running` takes the priced total and the adjustments before it.

On the Kralupy model at the size of scenario 1, with the example list and the design made new, every code but
the two left unpriced on purpose is priced, the unpriced section lists exactly those, and `estimate.get` is
within 100 ms, half its 200 ms budget, so it stays on the event loop (ADR 0003's addendum; measured with
`tests/timing_budget.py`, so `COYPU_TIMING_SCALE` scales it).
"""

from __future__ import annotations

import dataclasses
import random
import time
from collections.abc import Iterator
from decimal import ROUND_HALF_EVEN, Decimal

import pytest

from coypu_design.cost.estimate import Estimate, amount_of, estimate, line_quantity
from coypu_design.cost.pricelist import PriceList, load_pricelist
from coypu_design.quantities.records import Quantity, QuantityResult
from quantity_support import build_kralupy
from timing_budget import assert_within_budget, measuring

LEFT_UNPRICED = ("surface.ditch.area", "surface.slope.area")
GET_BUDGET_MS = 100.0  # the spec's budget is 200 ms; 100 ms keeps the read on the event loop (ADR 0003)
GET_SAMPLES = 25


def pricelist(items: str, *, extra: str = "", decimals: int = 2) -> PriceList:
    """A list of the given item block (YAML, indented under `items:`) and any further top-level text."""
    text = (
        f"schema: coypu/pricelist/1\nname: Test\ncurrency: EUR\ndecimals: {decimals}\nitems:\n{items}{extra}"
    )
    return load_pricelist(text, source="test")


def item(code: str, quantity: str, unit: str, price: str, **match: str) -> str:
    lines = [
        f"  - code: {code}",
        f"    name: Item {code}",
        f"    unit: {unit}",
        f'    unit_price: "{price}"',
        "    match:",
        f'      quantity: "{quantity}"',
    ]
    lines += [f"      {key}: {value}" for key, value in match.items()]
    return "\n".join(lines) + "\n"


def record(
    code: str,
    value: float,
    *,
    dimension: str = "length",
    status: str | None = "new",
    entity: str = "e-1",
    lineage: str | None = None,
    track: str | None = None,
) -> Quantity:
    facts = {} if status is None else {"status": status}
    return Quantity(
        entity,
        lineage or f"l-{entity}",
        code,
        dimension,
        value,
        track_id=track,
        status=status,
        facts=facts,
    )


def result(*records: Quantity, variant: str = "v-1") -> QuantityResult:
    return QuantityResult(variant, 1, tuple(records), (), None, ())


# --- money is exact (acceptance 2) --------------------------------------------------------------------------


def test_an_amount_on_a_half_even_boundary_rounds_as_decimal_does():
    assert amount_of(Decimal("2.665"), Decimal("1.00"), 2) == Decimal("2.66")
    assert amount_of(Decimal("2.675"), Decimal("1.00"), 2) == Decimal("2.68")
    assert amount_of(Decimal("533"), Decimal("0.005"), 2) == Decimal("2.66")  # 2.665
    assert amount_of(Decimal("535"), Decimal("0.005"), 2) == Decimal("2.68")  # 2.675
    assert amount_of(Decimal("2.5"), Decimal("1"), 0) == Decimal("2")
    assert amount_of(Decimal("3.5"), Decimal("1"), 0) == Decimal("4")


def test_the_estimate_rounds_a_boundary_line_half_even():
    prices = pricelist(item("A", "x.a", "m", "1.00") + item("B", "x.b", "m", "0.005"))
    found = estimate(result(record("x.a", 2.665), record("x.b", 533.0)), prices)
    assert [(line.code, line.quantity, line.amount) for line in found.lines] == [
        ("A", Decimal("2.665000"), Decimal("2.66")),
        ("B", Decimal("533.000000"), Decimal("2.66")),
    ]
    assert found.priced_total == Decimal("5.32")


def test_a_line_is_rounded_once_and_not_per_record():
    """Two records of 0.4 m at 0.01 per metre: per record each rounds to 0.00; the line of 0.8 m is 0.01.
    Three records of 4e-7 m: per record each quantity rounds to 0; the line of 1.2e-6 m rounds to 0.000001."""
    prices = pricelist(item("A", "x.a", "m", "0.01") + item("B", "x.b", "m", "1000000"))
    found = estimate(
        result(
            record("x.a", 0.4),
            record("x.a", 0.4, entity="e-2"),
            *(record("x.b", 4e-7, entity=f"e-{i}") for i in range(3, 6)),
        ),
        prices,
    )
    lines = {line.code: line for line in found.lines}
    assert lines["A"].quantity == Decimal("0.800000") and lines["A"].count == 2
    assert lines["A"].amount == Decimal("0.01")
    assert lines["B"].quantity == Decimal("0.000001") and lines["B"].count == 3
    assert lines["B"].amount == Decimal("1.00")


def test_a_quantity_is_converted_to_the_item_unit_and_rounded_from_its_repr():
    metres = pricelist(item("A", "x.a", "m", "1")).items[0]
    assert line_quantity(metres, [0.1, 0.2]) == Decimal("0.300000")  # fsum: 0.30000000000000004 -> 0.3
    prices = pricelist(item("T", "x.mass", "t", "10"))
    found = estimate(result(record("x.mass", 2500.0, dimension="mass")), prices)
    assert (found.lines[0].quantity, found.lines[0].amount) == (Decimal("2.500000"), Decimal("25.00"))


def _seeded_list(count: int, seed: int) -> tuple[PriceList, QuantityResult]:
    rng = random.Random(seed)
    blocks = []
    records = []
    for index in range(count):
        places = rng.choice((0, 1, 2, 3, 4))
        price = Decimal(rng.randrange(1, 10**7)).scaleb(-places)
        blocks.append(item(f"I{index:04d}", f"x.c{index}", "m", format(price, "f")))
        for part in range(rng.randrange(1, 4)):
            records.append(record(f"x.c{index}", rng.uniform(0.0, 5000.0), entity=f"e-{index}-{part}"))
    adjustments = (
        "adjustments:\n"
        '  - {code: ADJ-A, name: A, percent: "7.5", applies_to: subtotal}\n'
        "  - {code: ADJ-B, name: B, percent: 12, applies_to: running}\n"
    )
    return pricelist("".join(blocks), extra=adjustments), result(*records)


def test_a_seeded_set_of_a_thousand_lines_totals_exactly_the_decimal_sum_of_its_lines():
    prices, quantities = _seeded_list(1000, seed=212)
    found = estimate(quantities, prices)
    assert len(found.lines) == 1000
    exact = sum((line.amount for line in found.lines), Decimal(0))
    assert found.priced_total == exact
    assert found.subtotals[0].amount == exact
    for line in found.lines:
        product = line.quantity * line.unit_price
        assert line.amount == product.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN), line.code
    assert found.total == exact + sum((adjustment.amount for adjustment in found.adjustments), Decimal(0))
    assert found.adjustments[0].amount == (exact * Decimal("0.075")).quantize(
        Decimal("0.01"), ROUND_HALF_EVEN
    )


def _walk(value: object, path: str = "estimate") -> Iterator[tuple[str, object]]:
    yield path, value
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        for field in dataclasses.fields(value):
            yield from _walk(getattr(value, field.name), f"{path}.{field.name}")
    elif isinstance(value, (tuple, list)):
        for index, member in enumerate(value):
            yield from _walk(member, f"{path}[{index}]")
    elif isinstance(value, dict):
        for key, member in value.items():
            yield from _walk(member, f"{path}[{key!r}]")


def test_no_float_appears_anywhere_in_an_estimate():
    prices, quantities = _seeded_list(50, seed=7)
    unpriced = record("y.unknown", 1.25)
    found = estimate(result(*quantities.records, unpriced), prices, group_by=("status",))
    visited = list(_walk(found))
    assert len(visited) > 500
    floats = [path for path, value in visited if isinstance(value, float)]
    assert floats == []
    assert isinstance(found.unpriced[0].value, Decimal)
    assert isinstance(found, Estimate)


# --- matching (contract 3) ----------------------------------------------------------------------------------


def test_the_first_item_in_file_order_whose_match_holds_prices_a_record():
    prices = pricelist(
        item("FIRST", "x.*", "m", "1")
        + item("SECOND", "x.a", "m", "2")
        + item("THIRD", "x.a", "m", "3", mode="light_rail_tram")
    )
    found = estimate(result(record("x.a", 10.0)), prices)
    assert [(line.code, line.amount) for line in found.lines] == [("FIRST", Decimal("10.00"))]


def test_an_item_of_another_dimension_does_not_price_a_record():
    prices = pricelist(item("AREA", "x.*", "m2", "1") + item("LENGTH", "x.*", "m", "2"))
    found = estimate(result(record("x.a", 3.0), record("x.b", 4.0, dimension="area")), prices)
    assert [(line.code, line.quantity) for line in found.lines] == [
        ("AREA", Decimal("4.000000")),
        ("LENGTH", Decimal("3.000000")),
    ]


def test_what_no_item_prices_is_listed_unpriced_with_its_value_and_never_priced_at_zero():
    prices = pricelist(item("A", "x.a", "m", "1"))
    found = estimate(
        result(
            record("x.a", 1.0),
            record("y.b", 2.5, dimension="area"),
            record("y.b", 0.5, dimension="area", entity="e-2", status="modified"),
        ),
        prices,
    )
    assert [line.code for line in found.lines] == ["A"]
    assert [(u.code, u.dimension, u.value, u.count) for u in found.unpriced] == [
        ("y.b", "area", Decimal("3.000000"), 2)
    ]
    assert {c.status: c.count for c in found.unpriced_counts} == {"new": 1, "modified": 1}


# --- status rules (acceptance 3) ----------------------------------------------------------------------------

TRACKS = (
    record("track.length", 100.0, status="existing", entity="t-existing", track="t-existing"),
    record("track.length", 200.0, status="new", entity="t-new", track="t-new"),
    record("track.length", 300.0, status="modified", entity="t-modified", track="t-modified"),
    record("track.length", 400.0, status="to_be_removed", entity="t-removed", track="t-removed"),
)
TRACK_ITEMS = item("REMOVE", "track.length", "m", "5", status="to_be_removed") + item(
    "BUILD", "track.length", "m", "20"
)


def test_by_default_existing_and_to_be_removed_work_is_skipped_and_new_and_modified_work_is_priced():
    found = estimate(result(*TRACKS), pricelist(TRACK_ITEMS), group_by=("status",))
    assert [(line.labels, line.code, line.quantity) for line in found.lines] == [
        (("modified",), "BUILD", Decimal("300.000000")),
        (("new",), "BUILD", Decimal("200.000000")),
    ]
    assert {c.status: c.count for c in found.skipped} == {"existing": 1, "to_be_removed": 1}
    assert found.unpriced == () and found.unpriced_counts == ()
    assert found.priced_total == Decimal("10000.00")


def test_a_list_that_prices_removal_prices_to_be_removed_work_with_its_removal_item():
    for rule in ("price", "{item: REMOVE}"):
        prices = pricelist(TRACK_ITEMS, extra=f"status_rules:\n  to_be_removed: {rule}\n")
        found = estimate(result(*TRACKS), prices)
        assert [(line.code, line.quantity) for line in found.lines] == [
            ("REMOVE", Decimal("400.000000")),
            ("BUILD", Decimal("500.000000")),
        ], rule
        assert {c.status: c.count for c in found.skipped} == {"existing": 1}


def test_an_item_rule_prices_with_that_item_alone_and_leaves_the_rest_unpriced():
    prices = pricelist(TRACK_ITEMS, extra="status_rules:\n  new: {item: REMOVE}\n  existing: skip\n")
    found = estimate(result(*TRACKS), prices)
    assert [(line.code, line.quantity) for line in found.lines] == [("BUILD", Decimal("300.000000"))]
    assert {c.status: c.count for c in found.unpriced_counts} == {"new": 1}


def test_a_list_may_price_existing_work_and_a_record_with_no_status_follows_new():
    prices = pricelist(TRACK_ITEMS, extra="status_rules:\n  existing: price\n  new: skip\n")
    found = estimate(result(*TRACKS, record("track.length", 7.0, status=None, entity="t-none")), prices)
    assert {c.status: c.count for c in found.skipped} == {"new": 1, "to_be_removed": 1, "unassigned": 1}
    assert [(line.code, line.quantity) for line in found.lines] == [("BUILD", Decimal("400.000000"))]


# --- adjustments --------------------------------------------------------------------------------------------


def test_an_adjustment_on_the_subtotal_then_one_on_the_running_sum():
    prices = pricelist(
        item("A", "x.a", "m", "10"),
        extra=(
            "adjustments:\n"
            "  - {code: SITE, name: Site, percent: 10, applies_to: subtotal}\n"
            "  - {code: RISK, name: Risk, percent: 15, applies_to: running}\n"
            '  - {code: FEE, name: Fee, percent: "2.5", applies_to: subtotal}\n'
        ),
    )
    found = estimate(result(record("x.a", 100.0)), prices)
    assert found.priced_total == Decimal("1000.00")
    assert [(a.code, a.base, a.amount) for a in found.adjustments] == [
        ("SITE", Decimal("1000.00"), Decimal("100.00")),
        ("RISK", Decimal("1100.00"), Decimal("165.00")),
        ("FEE", Decimal("1000.00"), Decimal("25.00")),
    ]
    assert found.total == Decimal("1290.00")


def test_group_subtotals_are_the_sums_of_their_lines_and_the_total_their_sum():
    prices = pricelist(item("A", "track.length", "m", "1.11"))
    found = estimate(result(*TRACKS), prices, group_by=("status",))
    assert [(s.labels, s.amount) for s in found.subtotals] == [
        (("modified",), Decimal("333.00")),
        (("new",), Decimal("222.00")),
    ]
    assert found.priced_total == Decimal("555.00") == found.total


# --- the scenario-1-sized model (acceptance 4) --------------------------------------------------------------


@pytest.fixture(scope="module")
def kralupy(tmp_path_factory):
    model = build_kralupy(tmp_path_factory.mktemp("kralupy_estimate"))
    model.call("entity.set_status", {"ids": [model.design_id], "status": "new"})
    builtin = model.call("pricelist.list", {})["builtin"]
    model.call("pricelist.set_active", {"hash": builtin[0]["hash"]})
    model.call("quantities.compute", {"job_id": "q-estimate"})
    yield model
    model.close()


def test_on_kralupy_every_code_but_the_two_left_unpriced_is_priced(kralupy):
    got = kralupy.call("estimate.get", {"group_by": ["code"]})
    assert got["stale"] is False and got["currency"] == "EUR"
    assert [entry["code"] for entry in got["unpriced"]] == list(LEFT_UNPRICED)
    assert got["skipped"] == []
    unpriced_records = sum(entry["count"] for entry in got["unpriced"])
    assert got["unpriced_counts"] == [{"status": "new", "count": unpriced_records}]
    priced_codes = {line["labels"][0] for line in got["lines"]}
    quantities = kralupy.call("quantities.get", {"group_by": ["code"]})
    all_codes = {group["labels"][0] for group in quantities["groups"]}
    assert len(all_codes) > 10
    assert priced_codes == all_codes - set(LEFT_UNPRICED)
    lines = [Decimal(line["amount"]) for line in got["lines"]]
    assert Decimal(got["priced_total"]) == sum(lines, Decimal(0))
    subtotals = [Decimal(subtotal["amount"]) for subtotal in got["subtotals"]]
    assert len(subtotals) == len(priced_codes)
    assert Decimal(got["priced_total"]) == sum(subtotals, Decimal(0))  # the grand total, to the cent
    for subtotal in got["subtotals"]:
        shown = [Decimal(line["amount"]) for line in got["lines"] if line["labels"] == subtotal["labels"]]
        assert Decimal(subtotal["amount"]) == sum(shown, Decimal(0))


def test_on_kralupy_the_adjustments_are_ten_percent_then_fifteen_percent_of_the_running_sum(kralupy):
    got = kralupy.call("estimate.get", {"group_by": []})
    priced = Decimal(got["priced_total"])
    site, contingency = got["adjustments"]
    assert (site["code"], site["applies_to"], Decimal(site["base"])) == ("ADJ-SITE", "subtotal", priced)
    assert Decimal(site["amount"]) == (priced / 10).quantize(Decimal("0.01"), ROUND_HALF_EVEN)
    running = priced + Decimal(site["amount"])
    assert (contingency["applies_to"], Decimal(contingency["base"])) == ("running", running)
    assert Decimal(contingency["amount"]) == (running * Decimal("0.15")).quantize(
        Decimal("0.01"), ROUND_HALF_EVEN
    )
    assert Decimal(got["total"]) == running + Decimal(contingency["amount"])


def test_on_kralupy_estimate_get_is_within_its_budget(kralupy):
    samples: list[float] = []
    with measuring():
        for _ in range(GET_SAMPLES):
            started = time.perf_counter()
            kralupy.call("estimate.get", {"group_by": ["track", "status"]})
            samples.append((time.perf_counter() - started) * 1000.0)
    assert_within_budget(samples, GET_BUDGET_MS, "estimate.get on Kralupy", inclusive=True)


# --- the zones of a fill (T-322) ----------------------------------------------------------------------------


def _fills(*parts: tuple[str, float]) -> QuantityResult:
    return result(*(record(code, value, dimension="volume") for code, value in parts))


FILL_ITEM = item("F", "earthworks.fill", "m3", "310.00")
ANY_ITEM = item("ANY", "earthworks.*", "m3", "1.00")
WHOLE = 1234.5678912


@pytest.mark.parametrize("items", [FILL_ITEM, FILL_ITEM + ANY_ITEM, ANY_ITEM + FILL_ITEM])
def test_cutting_a_fill_into_zones_never_changes_what_it_costs(items):
    prices = pricelist(items)
    plain = estimate(_fills(("earthworks.fill", WHOLE)), prices)
    zoned = estimate(
        _fills(("earthworks.fill.capping", 234.5), ("earthworks.fill.core", WHOLE - 234.5)), prices
    )
    assert zoned.total == plain.total > 0
    assert zoned.unpriced == ()
    (line,) = zoned.lines
    named = line.code == "F"
    assert line.as_fill == (("earthworks.fill.capping", "earthworks.fill.core") if named else ())
    assert plain.lines[0].as_fill == ()


def test_a_zones_own_price_wins_wherever_it_stands():
    own = item("C", "earthworks.fill.capping", "m3", "650.00")
    records = _fills(
        ("earthworks.fill", 5.0), ("earthworks.fill.capping", 10.0), ("earthworks.fill.core", 20.0)
    )
    for items in (FILL_ITEM + own, own + FILL_ITEM, ANY_ITEM + FILL_ITEM + own):
        found = {line.code: line for line in estimate(records, pricelist(items)).lines}
        assert found["C"].quantity == Decimal("10.000000") and found["C"].as_fill == ()
        rest = found["ANY" if items.startswith(ANY_ITEM) else "F"]
        assert rest.quantity == Decimal("25.000000")


def test_a_zone_stays_unpriced_without_a_price_of_the_fill():
    found = estimate(_fills(("earthworks.fill.core", 20.0)), pricelist(item("A", "x.a", "m", "1")))
    assert [line.code for line in found.unpriced] == ["earthworks.fill.core"]

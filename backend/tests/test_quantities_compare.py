"""T-212 Part B (ADR 0027 §7, contract 6, acceptance criteria 5 and 6): the variant comparison.

Records pair by `(lineage, code)`, so an object copied into a variant compares with its original although its
entity id differs. A pair or a group found on one side only shows zero for the other. A track's records take
`b`'s id for the track, so the two sides share its groups.

On the Kralupy model, variant B differs from A by one moved catenary array, one added turnout and one raised
VPI: the turnout is only in B, the mast counts are equal, the earthworks differences are the differences of
the two variants' totals, and the amount differences are the differences of the two estimates' lines,
exactly. A variant compared with itself differs by zero everywhere. `quantities.compare` with two grouping
keys is within 100 ms, a tenth of its 1 s budget, so it stays on the event loop (ADR 0003's addendum; measured
with `tests/timing_budget.py`, so `COYPU_TIMING_SCALE` scales it).
"""

from __future__ import annotations

import time
from decimal import Decimal

import pytest

from coypu_design.cost.pricelist import load_pricelist
from coypu_design.quantities.compare import compare
from coypu_design.quantities.records import Quantity, QuantityResult
from coypu_server.inproc import InProcessError
from quantity_support import build_kralupy
from timing_budget import assert_within_budget, measuring

COMPARE_BUDGET_MS = 100.0  # the spec's budget is 1 s; 100 ms keeps the read on the event loop (ADR 0003)
COMPARE_SAMPLES = 10
MAST_COUNT = "item.catenary_mast_h.count"
SHIFT_M = 25.0
VPI_RAISE_M = 0.5
TURNOUT_STATION_M = 2000.0


def _record(entity: str, lineage: str, code: str, value: float, *, track: str | None = None) -> Quantity:
    return Quantity(
        entity, lineage, code, "length", value, track_id=track, status="new", facts={"status": "new"}
    )


def _result(variant: str, *records: Quantity) -> QuantityResult:
    return QuantityResult(variant, 1, tuple(records), (), None, ())


# --- the comparison itself (contract 6) ---------------------------------------------------------------------


def test_records_pair_by_lineage_and_code_and_not_by_entity_id():
    a = _result("A", _record("a-1", "L1", "x.len", 10.0), _record("a-1b", "L1", "x.len", 5.0))
    b = _result("B", _record("b-1", "L1", "x.len", 18.0))
    found = compare(a, b)
    (group,) = found.groups
    assert [(row.lineage, row.code, row.a, row.b, row.difference) for row in group.rows] == [
        ("L1", "x.len", 15.0, 18.0, 3.0)
    ]
    assert [(item.code, item.a, item.b, item.difference) for item in found.total] == [
        ("x.len", 15.0, 18.0, 3.0)
    ]


def test_a_pair_on_one_side_only_shows_zero_for_the_other_and_nothing_is_dropped():
    a = _result("A", _record("a-1", "L1", "x.len", 10.0), _record("a-2", "L2", "x.len", 4.0))
    b = _result("B", _record("b-1", "L1", "x.len", 10.0), _record("b-3", "L3", "y.len", 7.0))
    (group,) = compare(a, b).groups
    assert [(row.lineage, row.code, row.a, row.b, row.difference) for row in group.rows] == [
        ("L1", "x.len", 10.0, 10.0, 0.0),
        ("L2", "x.len", 4.0, 0.0, -4.0),
        ("L3", "y.len", 0.0, 7.0, 7.0),
    ]
    assert [(item.code, item.a, item.b) for item in group.sums] == [
        ("x.len", 14.0, 10.0),
        ("y.len", 0.0, 7.0),
    ]


def test_a_track_of_a_takes_the_id_its_lineage_has_in_b_so_the_groups_are_shared():
    a = _result(
        "A",
        _record("ta", "LT", "track.length", 100.0, track="ta"),
        _record("oa", "LO", "x.len", 3.0, track="ta"),
        _record("ua", "LU", "x.len", 1.0, track="only-a"),
    )
    b = _result(
        "B",
        _record("tb", "LT", "track.length", 120.0, track="tb"),
        _record("ob", "LO", "x.len", 3.0, track="tb"),
    )
    found = compare(a, b, ("track",))
    assert [group.labels for group in found.groups] == [("only-a",), ("tb",)]
    shared = found.groups[1]
    assert [(row.code, row.lineage, row.a, row.b) for row in shared.rows] == [  # by code, then lineage
        ("track.length", "LT", 100.0, 120.0),
        ("x.len", "LO", 3.0, 3.0),
    ]
    assert [(row.lineage, row.a, row.b) for row in found.groups[0].rows] == [("LU", 1.0, 0.0)]


def test_with_a_price_list_the_amounts_pair_by_group_and_item_and_differ_exactly():
    prices = load_pricelist(
        "schema: coypu/pricelist/1\nname: T\ncurrency: EUR\nitems:\n"
        '  - {code: PX, name: PX, unit: m, unit_price: "0.33", match: {quantity: x.len}}\n'
        '  - {code: PY, name: PY, unit: m, unit_price: "1.10", match: {quantity: y.len}}\n'
    )
    a = _result("A", _record("a-1", "L1", "x.len", 10.0), _record("a-2", "L2", "y.len", 2.0))
    b = _result("B", _record("b-1", "L1", "x.len", 11.0))
    found = compare(a, b, pricelist=prices)
    assert [(row.code, row.amount_a, row.amount_b, row.difference) for row in found.amounts] == [
        ("PX", Decimal("3.30"), Decimal("3.63"), Decimal("0.33")),
        ("PY", Decimal("2.20"), Decimal("0.00"), Decimal("-2.20")),
    ]
    assert found.estimate_a is not None and found.estimate_b is not None
    assert found.estimate_b.total - found.estimate_a.total == Decimal("-1.87")


# --- the Kralupy scenario (acceptance 5 and 6) --------------------------------------------------------------


def _b_design(model) -> str:
    alignments = model.call("alignment.list", {})["alignments"]
    (design,) = [a for a in alignments if a["design"] and a["source_alignment_id"] == model.track_id]
    return design["alignment_id"]


@pytest.fixture(scope="module")
def scenario(tmp_path_factory):
    model = build_kralupy(tmp_path_factory.mktemp("kralupy_compare"))
    project = model.project
    example = model.call("pricelist.list", {})["builtin"][0]["hash"]
    model.call("pricelist.set_active", {"hash": example})
    variant_a = project.active_variant_id()
    model.call("variant.create", {"name": "Option B"})
    variant_b = project.variants[-1].id
    model.call("quantities.compute", {"job_id": "q-a"})  # A is still the active variant
    model.call("variant.activate", {"id": variant_b})
    design_b = _b_design(model)
    assert design_b != model.design_id

    (generator,) = model.call("object.list", {})["generators"]
    spec = dict(generator["spec"])
    spec["s_from"] += SHIFT_M
    spec["s_to"] += SHIFT_M
    model.call("generator.set", {"id": generator["id"], "spec": spec})
    placed = None
    for family in model.call("junction.families", {})["families"]:
        try:
            placed = model.call(
                "junction.place",
                {"family": family["name"], "placement": {"main": design_b, "station": TURNOUT_STATION_M}},
            )
            break
        except InProcessError:
            continue
    assert placed is not None, "no junction family could be placed on Kralupy's design"
    raised = None
    vpis = model.call("design.get", {"design_id": design_b})["vpis"]
    for index in range(1, len(vpis) - 1):  # the first VPI the profile lets rise without an overlap
        edit = {"kind": "move_vpi", "index": index, "height": vpis[index]["height"] + VPI_RAISE_M}
        try:
            model.call("design.edit", {"design_id": design_b, "edit": edit})
        except InProcessError:
            continue
        raised = index
        break
    assert raised is not None, "no VPI of Kralupy's design could be raised"
    for alignment in model.call("alignment.list", {})["alignments"]:
        if alignment["design"] and alignment["alignment_id"] in (design_b, *placed["legs"].values()):
            try:
                model.call("corridor.build", {"design_id": alignment["alignment_id"], "spacing_m": 5.0})
            except InProcessError:
                continue  # a leg with no section has no corridor
    model.session.settle()
    model.call("quantities.compute", {"job_id": "q-b"})
    yield model, variant_a, variant_b
    model.close()


def _total(model, variant: str) -> dict[tuple[str, str], float]:
    got = model.call("quantities.get", {"variant": variant, "group_by": []})
    return {(item["code"], item["dimension"]): item["value"] for item in got["total"]}


def test_on_kralupy_the_turnout_is_only_in_b_and_the_mast_counts_are_equal(scenario):
    model, variant_a, variant_b = scenario
    got = model.call(
        "quantities.compare", {"variant_a": variant_a, "variant_b": variant_b, "group_by": ["code"]}
    )
    assert got["stale"] is True  # A's result is of an earlier position: variant.create and B's edits followed
    total = {item["code"]: item for item in got["total"]}
    assert (total["junction.count"]["a"], total["junction.count"]["b"]) == (0.0, 1.0)
    (junction_group,) = [group for group in got["groups"] if group["labels"] == ["junction.count"]]
    assert [(row["a"], row["b"]) for row in junction_group["rows"]] == [(0.0, 1.0)]
    masts = total[MAST_COUNT]
    assert masts["a"] == masts["b"] == 47.0 and masts["difference"] == 0.0
    (mast_group,) = [group for group in got["groups"] if group["labels"] == [MAST_COUNT]]
    assert sum(row["a"] for row in mast_group["rows"]) == sum(row["b"] for row in mast_group["rows"]) == 47.0


def test_on_kralupy_the_earthworks_differences_are_the_differences_of_the_totals(scenario):
    model, variant_a, variant_b = scenario
    got = model.call("quantities.compare", {"variant_a": variant_a, "variant_b": variant_b, "group_by": []})
    total_a, total_b = _total(model, variant_a), _total(model, variant_b)
    compared = {(item["code"], item["dimension"]): item for item in got["total"]}
    assert compared.keys() == total_a.keys() | total_b.keys()
    for code in ("earthworks.cut", "earthworks.fill", "earthworks.topsoil"):
        key = (code, "volume")
        expected = total_b[key] - total_a[key]
        assert compared[key]["difference"] == pytest.approx(expected, rel=1e-9, abs=1e-9), code
    cut = compared[("earthworks.cut", "volume")]
    assert cut["difference"] != 0.0  # the raised VPI moved earth


def test_on_kralupy_the_unchanged_track_pairs_across_variants_by_lineage(scenario):
    model, variant_a, variant_b = scenario
    got = model.call(
        "quantities.compare", {"variant_a": variant_a, "variant_b": variant_b, "group_by": ["code"]}
    )
    (rails,) = [group for group in got["groups"] if group["labels"] == ["track.length"]]
    both = [row for row in rails["rows"] if row["a"] > 0.0 and row["b"] > 0.0]
    assert len(both) >= 2  # the design and its parallel track, each one row with both sides
    assert all(row["difference"] == pytest.approx(0.0, abs=1e-6) for row in both)


def test_on_kralupy_the_amount_differences_are_the_differences_of_the_estimate_lines(scenario):
    model, variant_a, variant_b = scenario
    got = model.call(
        "quantities.compare",
        {"variant_a": variant_a, "variant_b": variant_b, "group_by": ["code"], "with_amounts": True},
    )
    assert got["currency"] == "EUR" and got["amounts"]
    lines = {}
    for variant in (variant_a, variant_b):
        estimate = model.call("estimate.get", {"variant": variant, "group_by": ["code"]})
        lines[variant] = {
            (tuple(line["labels"]), line["code"]): Decimal(line["amount"]) for line in estimate["lines"]
        }
        assert estimate["pricelist_hash"] == got["pricelist_hash"]
    zero = Decimal("0.00")
    for row in got["amounts"]:
        key = (tuple(row["labels"]), row["code"])
        amount_a, amount_b = lines[variant_a].get(key, zero), lines[variant_b].get(key, zero)
        assert (Decimal(row["amount_a"]), Decimal(row["amount_b"])) == (amount_a, amount_b), key
        assert Decimal(row["difference"]) == amount_b - amount_a, key
    shown = {(tuple(row["labels"]), row["code"]) for row in got["amounts"]}
    assert shown == lines[variant_a].keys() | lines[variant_b].keys()
    totals = [  # a total is the sum of the lines of its grouping, so the estimates are grouped alike
        Decimal(model.call("estimate.get", {"variant": v, "group_by": ["code"]})["total"])
        for v in (variant_a, variant_b)
    ]
    assert Decimal(got["amount_total_difference"]) == totals[1] - totals[0]
    assert Decimal(got["amount_total_a"]) == totals[0]


def test_on_kralupy_a_variant_against_itself_differs_by_zero_everywhere(scenario):
    model, _variant_a, variant_b = scenario
    got = model.call(
        "quantities.compare",
        {"variant_a": variant_b, "variant_b": variant_b, "group_by": ["track", "code"], "with_amounts": True},
    )
    assert got["stale"] is False
    rows = [row for group in got["groups"] for row in group["rows"]]
    assert len(rows) > 50
    assert all(row["difference"] == 0.0 and row["a"] == row["b"] for row in rows)
    assert all(item["difference"] == 0.0 for group in got["groups"] for item in group["sums"])
    assert all(Decimal(row["difference"]) == 0 for row in got["amounts"])
    assert Decimal(got["amount_total_difference"]) == 0


def test_a_variant_with_no_result_is_refused_by_key(scenario):
    model, variant_a, _variant_b = scenario
    model.call("variant.create", {"name": "Option C"})
    variant_c = model.project.variants[-1].id
    with pytest.raises(InProcessError) as refused:
        model.call("quantities.compare", {"variant_a": variant_a, "variant_b": variant_c})
    assert (refused.value.code, refused.value.key) == ("E_NOT_FOUND", "quantities.compare_missing")
    assert refused.value.message_args == {"variant": variant_c}
    with pytest.raises(InProcessError) as unknown:
        model.call("quantities.compare", {"variant_a": "no-such-variant", "variant_b": variant_a})
    assert unknown.value.code == "E_NOT_FOUND"


def test_on_kralupy_compare_with_two_keys_is_within_its_budget(scenario):
    model, variant_a, variant_b = scenario
    params = {
        "variant_a": variant_a,
        "variant_b": variant_b,
        "group_by": ["track", "code"],
        "with_amounts": True,
    }
    samples: list[float] = []
    with measuring():
        for _ in range(COMPARE_SAMPLES):
            started = time.perf_counter()
            model.call("quantities.compare", params)
            samples.append((time.perf_counter() - started) * 1000.0)
    assert_within_budget(samples, COMPARE_BUDGET_MS, "quantities.compare on Kralupy", inclusive=True)

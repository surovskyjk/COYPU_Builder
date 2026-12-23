"""T-212 Part A (ADR 0027 §5, contracts 1 and 2, acceptance criterion 1): the `coypu/pricelist/1` file.

The shipped example loads, says in its opening comment that it is synthetic, and prices every code the
built-in measures and the starter items produce but the two it leaves unpriced on purpose. Its schema file is
the schema the code holds. Each refusal of a value carries its key and its line: a numeric price, a unit of
the wrong dimension, a duplicate code, a match with no quantity, a status rule naming an unknown item, and a
currency of two letters.
"""

from __future__ import annotations

import json
from decimal import Decimal
from importlib import resources
from pathlib import Path

import pytest

from coypu_design.cost import schema as cost_schema
from coypu_design.cost.estimate import PRICED, UNPRICED, classify
from coypu_design.cost.pricelist import (
    PriceListDefinitionError,
    implied_dimensions,
    load_pricelist,
    pricelist_hash,
)
from coypu_design.junctions.components import RAIL_ROLES
from coypu_design.placement.assembly import load_any
from coypu_design.placement.item import Item
from coypu_design.quantities.context import dimension_name
from coypu_design.quantities.records import Quantity
from coypu_design.sections.evaluate import DAYLIGHT_CODES, TOP_CODE
from coypu_design.sections.schema import quantities_of
from coypu_design.wbs.schema import STRUCTURE_KINDS
from coypu_params.errors import DefinitionError
from test_sections import BUILT_IN, LOADER

FOLDER = Path(cost_schema.__file__).parent
EXAMPLE = FOLDER / "catalogue" / "example_prices_eur.yaml"
SCHEMA_FILE = FOLDER / "pricelist_1.schema.json"
LEFT_UNPRICED = frozenset({"surface.slope.area", "surface.ditch.area"})

BASE = """schema: coypu/pricelist/1
name: Test list
currency: EUR
items:
  - code: A-1
    name: Excavation
    unit: m3
    unit_price: "12.50"
    match:
      quantity: earthworks.cut
  - code: A-2
    name: Rail
    unit: m
    unit_price: "100.00"
    match:
      quantity: section.rail_length
adjustments:
  - code: ADJ-1
    name: Contingency
    percent: 15
    applies_to: running
status_rules:
  to_be_removed:
    item: A-2
"""


def _with(old: str, new: str) -> str:
    assert BASE.count(old) == 1, old
    return BASE.replace(old, new)


def _line_of(text: str, needle: str) -> int:
    """The 1-based line of the one line of `text` that holds `needle`."""
    found = [number for number, line in enumerate(text.splitlines(), start=1) if needle in line]
    assert len(found) == 1, (needle, found)
    return found[0]


def test_the_example_loads_with_its_items_adjustments_and_hash():
    text = EXAMPLE.read_text(encoding="utf-8")
    pricelist = load_pricelist(text, source="example")
    assert pricelist.name == "Example prices (synthetic, EUR)"
    assert (pricelist.currency, pricelist.decimals) == ("EUR", 2)
    assert len(pricelist.items) >= 40
    assert [(a.code, a.percent, a.applies_to) for a in pricelist.adjustments] == [
        ("ADJ-SITE", Decimal(10), "subtotal"),
        ("ADJ-CONTINGENCY", Decimal(15), "running"),
    ]
    assert pricelist.hash == pricelist_hash(text) and len(pricelist.hash) == 64
    assert all(isinstance(item.unit_price, Decimal) for item in pricelist.items)


def test_the_example_opens_with_a_comment_that_it_is_synthetic():
    text = EXAMPLE.read_text(encoding="utf-8")
    opening = []
    for line in text.splitlines():
        if not line.startswith("#"):
            break
        opening.append(line)
    comment = " ".join(line.lstrip("# ") for line in opening)
    assert "synthetic" in comment
    assert "made up for testing and demonstration" in comment
    assert "not taken from any published price list" in comment


def test_the_example_has_round_prices_and_no_carriage_return():
    assert b"\r" not in EXAMPLE.read_bytes()
    pricelist = load_pricelist(EXAMPLE.read_text(encoding="utf-8"))
    for item in pricelist.items:
        assert item.unit_price == item.unit_price.to_integral_value(), item.code
        assert item.unit_price > 0, item.code


def test_the_example_is_listed_with_the_package_data():
    names = [entry.name for entry in (resources.files("coypu_design.cost") / "catalogue").iterdir()]
    assert "example_prices_eur.yaml" in names


def test_the_schema_file_is_the_schema_the_code_holds():
    assert json.loads(SCHEMA_FILE.read_text(encoding="utf-8")) == json.loads(
        json.dumps(cost_schema.PRICELIST_SCHEMA_1)
    )


def test_the_base_list_loads_its_rules_and_its_defaults():
    pricelist = load_pricelist(BASE)
    assert pricelist.decimals == 2  # the default
    assert pricelist.rule_for("to_be_removed").item == "A-2"
    assert pricelist.rule_for("existing").action == "skip"
    assert pricelist.rule_for("new").action == "price"
    assert pricelist.rule_for("modified").action == "price"
    assert pricelist.rule_for(None).action == "price"


REFUSALS = {
    "a numeric price": (
        _with('unit_price: "12.50"', "unit_price: 12.50"),
        "pricelist.price_not_string",
        "unit_price: 12.50",
    ),
    "a unit of the wrong dimension": (
        _with("unit: m3", "unit: m2"),
        "pricelist.unit_dimension",
        "unit: m2",
    ),
    "a duplicate code": (
        _with("code: A-2", "code: A-1\n    # the second A-1"),
        "pricelist.duplicate_code",
        "# the second A-1",
    ),
    "a match without a quantity": (
        _with("      quantity: earthworks.cut", "      kind: alignment_design"),
        "pricelist.match_quantity",
        "kind: alignment_design",
    ),
    "a status rule naming an unknown item": (
        _with("    item: A-2", "    item: NOPE"),
        "pricelist.unknown_item",
        "item: NOPE",
    ),
    "a currency of two letters": (
        _with("currency: EUR", "currency: EU"),
        "pricelist.currency",
        "currency: EU",
    ),
}


@pytest.mark.parametrize("case", REFUSALS, ids=list(REFUSALS))
def test_each_refusal_carries_its_key_and_its_line(case):
    text, key, needle = REFUSALS[case]
    with pytest.raises(PriceListDefinitionError) as refused:
        load_pricelist(text, source="test.yaml")
    error = refused.value
    assert error.key == key
    expected_line = _line_of(text, needle)
    if case == "a duplicate code":
        expected_line -= 1  # the code is on the line before the marker comment
    assert error.line == expected_line, (error.line, expected_line)
    assert str(error).startswith(f"test.yaml:{expected_line}:")


def test_a_price_that_is_not_a_decimal_text_is_refused_with_its_value():
    with pytest.raises(PriceListDefinitionError) as refused:
        load_pricelist(_with('unit_price: "12.50"', 'unit_price: "12,50"'))
    assert refused.value.key == "pricelist.price_value"
    assert refused.value.message_args == {"code": "A-1", "value": "12,50"}


def test_a_percent_may_be_a_decimal_text_or_a_number_but_nothing_else():
    assert load_pricelist(_with("percent: 15", 'percent: "7.5"')).adjustments[0].percent == Decimal("7.5")
    assert load_pricelist(_with("percent: 15", "percent: 7.5")).adjustments[0].percent == Decimal("7.5")
    with pytest.raises(PriceListDefinitionError) as refused:
        load_pricelist(_with("percent: 15", 'percent: "15 %"'))
    assert refused.value.key == "pricelist.percent_value"


def test_another_schema_is_refused_with_its_key():
    with pytest.raises(PriceListDefinitionError) as refused:
        load_pricelist(BASE.replace("coypu/pricelist/1", "coypu/wbs/1"))
    assert refused.value.key == "pricelist.not_a_pricelist"


def test_an_unknown_unit_is_refused_by_the_schema():
    with pytest.raises(DefinitionError):
        load_pricelist(_with("unit: m3", "unit: kg"))


def test_the_dimension_a_quantity_code_implies():
    assert implied_dimensions("earthworks.cut") == {"volume"}
    assert implied_dimensions("earthworks.*") == {"volume"}
    assert implied_dimensions("layer.*") == {"volume"}
    assert implied_dimensions("surface.top.area") == {"area"}
    assert implied_dimensions("junction.rail.*") == {"length"}
    assert implied_dimensions("junction.*") == {"count", "length"}
    assert implied_dimensions("item.bench.count") == {"count"}
    assert implied_dimensions("item.catenary_mast_h.steel_length") is None  # as the item declares it
    assert implied_dimensions("item.*") is None
    assert implied_dimensions("section.rail_length") is None
    assert implied_dimensions("my.own.code") is None
    assert implied_dimensions("structure.bridge.*") == {"area", "count", "length"}


def test_a_wildcard_unit_check_accepts_a_unit_one_of_its_dimensions_has():
    text = _with("quantity: section.rail_length", 'quantity: "junction.*"')
    assert load_pricelist(text).items[1].dimension == "length"
    with pytest.raises(PriceListDefinitionError) as refused:
        load_pricelist(text.replace("unit: m\n", "unit: m2\n"))
    assert refused.value.key == "pricelist.unit_dimension"


# --- the example covers the built-in codes ---------------------------------------------------------------


def _item_codes() -> dict[str, str]:
    codes: dict[str, str] = {}
    folder = resources.files("coypu_design.placement") / "catalogue"
    for entry in sorted(folder.iterdir(), key=lambda item: item.name):
        definition = load_any(entry.read_text(encoding="utf-8"), source=entry.name)
        if not isinstance(definition, Item):
            continue  # an assembly reports its parts, each an item of the catalogue
        codes[f"item.{definition.name}.count"] = "count"
        scope = definition.scope({})
        for name, expression in definition.quantities.items():
            value = expression.evaluate(scope)
            codes[f"item.{definition.name}.{name}"] = dimension_name(value.dimension, definition.name, name)
    return codes


def _section_codes() -> dict[str, str]:
    codes: dict[str, str] = {}
    folder = resources.files("coypu_design.sections") / "catalogue"
    for name in BUILT_IN:
        section = LOADER.load(folder.joinpath(f"{name}.yaml").read_text(encoding="utf-8"), source=name)
        for area in section.areas:
            codes[f"layer.{area.code}.volume"] = "volume"
        for quantity_name, value in quantities_of(section, None, 1.0).items():
            codes[f"section.{quantity_name}"] = dimension_name(value.dimension, name, quantity_name)
        for component in section.components:
            for link in component.links:
                codes[f"surface.{link.code}.area"] = "area"
        if section.daylight is not None:  # the daylight's links, and the finished surface they join
            for code in (*DAYLIGHT_CODES, TOP_CODE):
                codes[f"surface.{code}.area"] = "area"
    return codes


def _builtin_codes() -> dict[str, str]:
    codes = {
        "track.length": "length",
        "earthworks.cut": "volume",
        "earthworks.fill": "volume",
        "earthworks.topsoil": "volume",
        "junction.count": "count",
        "junction.bearer.count": "count",
        "junction.bearer.length": "length",
        "structure.bridge.deck_area": "area",
        "structure.bridge.pier.count": "count",
        "structure.bridge.pier.height": "length",
        "structure.tunnel.portal.count": "count",
        "structure.wall.face_area": "area",
        "cable.trench.excavation": "volume",
        "cable.trench.sand": "volume",
        "cable.trench.tiles": "length",
        "cable.trench.tape": "length",
        "cable.pipe": "length",
        "cable.trough": "length",
        "cable.trough.excavation": "volume",
        "cable.pole": "count",
        "cable.laid.signalling.length": "length",
    }
    codes.update({f"junction.rail.{role}.length": "length" for role in RAIL_ROLES})
    codes.update({f"structure.{kind}.length": "length" for kind in STRUCTURE_KINDS})
    codes.update(_section_codes())
    codes.update(_item_codes())
    return codes


def _record(code: str, dimension: str, status: str = "new") -> Quantity:
    return Quantity("e-1", "l-1", code, dimension, 1.0, status=status, facts={"status": status})


def test_the_example_prices_every_built_in_code_but_the_two_left_unpriced():
    pricelist = load_pricelist(EXAMPLE.read_text(encoding="utf-8"))
    codes = _builtin_codes()
    assert len(codes) > 50
    assert LEFT_UNPRICED <= codes.keys()
    unpriced = {
        code
        for code, dimension in codes.items()
        if classify(pricelist, _record(code, dimension))[0] == UNPRICED
    }
    assert unpriced == LEFT_UNPRICED
    for code, dimension in codes.items():
        outcome, item = classify(pricelist, _record(code, dimension, "modified"))
        if code not in LEFT_UNPRICED:
            assert outcome == PRICED and item is not None and item.dimension == dimension, code

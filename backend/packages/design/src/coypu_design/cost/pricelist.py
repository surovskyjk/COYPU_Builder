"""A `coypu/pricelist/1` price list (ADR 0027 §5, contract 1 of T-212): its items, its adjustments and its
status rules.

`load_pricelist` reads a list through the definition language (`coypu_params`), so its caps, its banned
constructs and its schema hold. Then it checks what a schema cannot, each refusal a `PriceListDefinitionError`
with its key (ADR 0019), its line and its column:

- `currency` is three upper-case letters (`pricelist.currency`);
- a `unit_price` is a decimal text, never a YAML number (`pricelist.price_not_string`), of at least zero
  (`pricelist.price_value`); a `percent` is a decimal, as a text or a number (`pricelist.percent_value`);
- the codes of the items and the adjustments are unique together (`pricelist.duplicate_code`);
- an item's `match` is T-210's `Match` and names a `quantity` (`pricelist.match_quantity`);
- an item's `unit` has the dimension of the records its quantity matches (`pricelist.unit_dimension`), where
  the built-in measures fix it (`implied_dimensions`);
- a status rule's `item` is one of the list's items (`pricelist.unknown_item`).

Money is decimal (ADR 0027 §5): a unit price and a percent are `Decimal` values read from their text, and no
float enters them. The list's hash is the SHA-256 of its text, the key the project stores it under.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final

from coypu_design.cost.schema import (
    DEFAULT_DECIMALS,
    ITEM,
    KIND,
    MAJOR,
    PRICE,
    SKIP,
    registry,
)
from coypu_design.message_keys import MESSAGES
from coypu_design.wbs.match import WILDCARD, Match, parse_match
from coypu_design.wbs.schema import STATUSES, STRUCTURE_KINDS
from coypu_kernel.messages import MessageError, keyed
from coypu_params.errors import DefinitionError
from coypu_params.loader import Definition, load, locate
from coypu_params.schema import LazySchema
from coypu_params.units import UNITS

_REGISTRY: Final = LazySchema(registry)
_CURRENCY: Final = re.compile(r"[A-Z]{3}")
_PRICE: Final = re.compile(r"[0-9]{1,15}(\.[0-9]{1,8})?")
_PERCENT: Final = re.compile(r"-?[0-9]{1,6}(\.[0-9]{1,8})?")

UNIT_DIMENSIONS: Final[Mapping[str, str]] = {
    "m": "length",
    "m2": "area",
    "m3": "volume",
    "t": "mass",
    "pcs": "count",
}
"""The record dimension (`quantities.records.DIMENSIONS`) of each unit a price item takes."""

DEFAULT_RULES: Final[Mapping[str, str]] = {
    "new": PRICE,
    "modified": PRICE,
    "existing": SKIP,
    "to_be_removed": SKIP,
}
"""The rule of each status a list does not name (ADR 0027 §5): an estimate is for what is built or removed,
and a removal is priced only when the list says so. A record with no status follows the rule of `new`."""
NO_STATUS_RULE: Final = "new"


@dataclass(frozen=True)
class _Family:
    """The codes of one built-in measure (ADR 0027 §2) and their dimension: exactly `prefix` when `exact`,
    else `prefix`, then at least one character, then `suffix`. A dimension of None is declared by the
    definition that makes the record (a section's or an item's quantity), so it is not known here."""

    prefix: str
    suffix: str
    dimension: str | None
    exact: bool = False

    def holds(self, code: str) -> bool:
        if self.exact:
            return code == self.prefix
        return (
            code.startswith(self.prefix)
            and code.endswith(self.suffix)
            and len(code) > len(self.prefix) + len(self.suffix)
        )

    def meets(self, prefix: str) -> bool:
        """Whether a code that starts with `prefix` may be one of the family's."""
        if self.exact:
            return self.prefix.startswith(prefix)
        return prefix.startswith(self.prefix) or self.prefix.startswith(prefix)


def _exact(code: str, dimension: str) -> _Family:
    return _Family(code, "", dimension, exact=True)


FAMILIES: Final[tuple[_Family, ...]] = (
    _exact("track.length", "length"),
    _exact("earthworks.cut", "volume"),
    _exact("earthworks.fill", "volume"),
    _Family("earthworks.fill.", "", "volume"),  # T-322: a zone of the fill
    _exact("earthworks.topsoil", "volume"),
    _Family("layer.", ".volume", "volume"),
    _Family("surface.", ".area", "area"),
    _Family("section.", "", None),
    _exact("junction.count", "count"),
    _Family("junction.rail.", ".length", "length"),
    _exact("junction.bearer.count", "count"),
    _exact("junction.bearer.length", "length"),
    *(_exact(f"structure.{kind}.length", "length") for kind in STRUCTURE_KINDS),
    _exact("structure.bridge.deck_area", "area"),
    _exact("structure.bridge.pier.count", "count"),
    _exact("structure.bridge.pier.height", "length"),
    _exact("structure.tunnel.portal.count", "count"),
    _exact("structure.tunnel.backfill", "volume"),
    _exact("structure.tunnel.lining", "volume"),  # T-269
    _exact("structure.wall.face_area", "area"),
    _exact("cable.trench.excavation", "volume"),  # T-282
    _exact("cable.trench.sand", "volume"),
    _exact("cable.trench.tiles", "length"),
    _exact("cable.trench.tape", "length"),
    _exact("cable.pipe", "length"),
    _exact("cable.trough", "length"),
    _exact("cable.trough.excavation", "volume"),
    _exact("cable.pole", "count"),
    _Family("cable.laid.", ".length", "length"),
    _Family("item.", ".count", "count"),
    _Family("item.", "", None),
)
"""The built-in measures' codes and dimensions (ADR 0027 §2), in the order a code is looked up: an item's
`count` is its count, any other item quantity is as the item declares it."""


def implied_dimensions(quantity: str) -> frozenset[str] | None:
    """The dimensions of the records a match's `quantity` (a code, or a prefix ending in `*`) can select, as
    the built-in measures fix them. None when a selected record's dimension is not known here: a section's or
    an item's own quantity, or a code no built-in measure makes."""
    if not quantity.endswith(WILDCARD):
        family = next((family for family in FAMILIES if family.holds(quantity)), None)
        if family is None or family.dimension is None:
            return None
        return frozenset({family.dimension})
    prefix = quantity[: -len(WILDCARD)]
    met = [family for family in FAMILIES if family.meets(prefix)]
    if not met or any(family.dimension is None for family in met):
        return None
    return frozenset(family.dimension for family in met if family.dimension is not None)


class PriceListDefinitionError(DefinitionError):
    """A price list refused for a reason with a key. `key` names the sentence and `message_args` are its raw
    named values; the message is the English of that key, with the position in front
    (`source:line:column: message`)."""

    def __init__(self, source: str, line: int, column: int, error: MessageError) -> None:
        super().__init__(source, line, column, error.message)
        self.key = error.key
        self.message_args = dict(error.message_args)


@dataclass(frozen=True)
class PriceItem:
    """One item: its code and name, its unit (`m`, `m2`, `m3`, `t` or `pcs`) and that unit's record dimension,
    its unit price, and the match that selects the records it prices."""

    code: str
    name: str
    unit: str
    unit_price: Decimal
    match: Match
    dimension: str

    def to_unit(self, si_value: float) -> float:
        """A record value in SI units, as a number of the item's unit."""
        suffix = UNITS[self.unit]
        if suffix.numerator == suffix.denominator:
            return si_value
        return si_value * suffix.denominator / suffix.numerator


@dataclass(frozen=True)
class Adjustment:
    """One adjustment, applied after the priced lines in file order: `percent` of the priced lines
    (`subtotal`), or of the lines and the adjustments before it (`running`)."""

    code: str
    name: str
    percent: Decimal
    applies_to: str


@dataclass(frozen=True)
class StatusRule:
    """What a status's records get: `price` (the first matching item prices them), `skip`, or `item` (the
    named item alone may price them)."""

    action: str
    item: str | None = None


@dataclass(frozen=True)
class PriceList:
    """A loaded and checked `coypu/pricelist/1`. `hash` is the SHA-256 of `text`, the key the project stores
    it under; `rules` holds the status rules the file names."""

    name: str
    currency: str
    decimals: int
    items: tuple[PriceItem, ...]
    adjustments: tuple[Adjustment, ...]
    rules: tuple[tuple[str, StatusRule], ...]
    hash: str
    text: str
    source: str = "pricelist"
    description: str = ""

    def rule_for(self, status: str | None) -> StatusRule:
        """The rule of a status: the file's own, else the default (`DEFAULT_RULES`)."""
        name = NO_STATUS_RULE if status is None else status
        for listed, rule in self.rules:
            if listed == name:
                return rule
        return StatusRule(DEFAULT_RULES.get(name, PRICE))

    def item(self, code: str) -> PriceItem:
        """The item with `code`; a `KeyError` when the list holds none."""
        for item in self.items:
            if item.code == code:
                return item
        raise KeyError(code)


def pricelist_hash(text: str) -> str:
    """The SHA-256 of a price list's text, as its UTF-8 bytes."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class _Reader:
    """Reads one definition's values, each refusal at its line and column."""

    def __init__(self, definition: Definition) -> None:
        self.definition = definition

    def refuse(self, path: tuple[str | int, ...], key: str, **args: Any) -> PriceListDefinitionError:
        line, column = locate(self.definition.document, path)
        return PriceListDefinitionError(self.definition.source, line, column, keyed(MESSAGES, key, **args))

    def currency(self, value: str) -> str:
        if not _CURRENCY.fullmatch(value):
            raise self.refuse(("currency",), "pricelist.currency", currency=value)
        return value

    def price(self, index: int, code: str, value: Any) -> Decimal:
        path = ("items", index, "unit_price")
        if not isinstance(value, str):
            raise self.refuse(path, "pricelist.price_not_string", code=code)
        if not _PRICE.fullmatch(value):
            raise self.refuse(path, "pricelist.price_value", code=code, value=value)
        return Decimal(value)

    def percent(self, index: int, code: str, value: Any) -> Decimal:
        text = value if isinstance(value, str) else repr(value)
        if isinstance(value, bool) or not _PERCENT.fullmatch(text):
            raise self.refuse(
                ("adjustments", index, "percent"), "pricelist.percent_value", code=code, value=text
            )
        return Decimal(text)

    def match(self, index: int, code: str, value: Mapping[str, Any]) -> Match:
        path = ("items", index, "match")
        try:
            match = parse_match(value)
        except MessageError as error:
            line, column = locate(self.definition.document, path)
            raise PriceListDefinitionError(self.definition.source, line, column, error) from error
        if match.quantity is None:
            raise self.refuse(path, "pricelist.match_quantity", code=code)
        return match

    def dimension(self, index: int, code: str, unit: str, quantity: str) -> str:
        dimension = UNIT_DIMENSIONS[unit]
        implied = implied_dimensions(quantity)
        if implied is not None and dimension not in implied:
            raise self.refuse(
                ("items", index, "unit"),
                "pricelist.unit_dimension",
                code=code,
                unit=unit,
                unit_dimension=dimension,
                quantity=quantity,
                dimension=" or ".join(sorted(implied)),
            )
        return dimension


def _unique(reader: _Reader, entries: Iterable[tuple[tuple[str | int, ...], str]]) -> None:
    seen: set[str] = set()
    for path, code in entries:
        if code in seen:
            raise reader.refuse((*path, "code"), "pricelist.duplicate_code", code=code)
        seen.add(code)


def _rules(reader: _Reader, data: Mapping[str, Any], codes: set[str]) -> tuple[tuple[str, StatusRule], ...]:
    rules: list[tuple[str, StatusRule]] = []
    for status in STATUSES:
        if status not in data:
            continue
        value = data[status]
        if isinstance(value, str):
            rules.append((status, StatusRule(value)))
            continue
        code = value[ITEM]
        if code not in codes:
            raise reader.refuse(
                ("status_rules", status, ITEM), "pricelist.unknown_item", status=status, code=code
            )
        rules.append((status, StatusRule(ITEM, code)))
    return tuple(rules)


def load_pricelist(text: str, *, source: str = "pricelist") -> PriceList:
    """Read a price list from `text`. Every refusal is a `DefinitionError`: the language's caps and banned
    constructs and the schema, unchanged; a refusal of a value is a `PriceListDefinitionError` with its key
    and position (see the module)."""
    definition = load(text, source=source)
    if definition.schema.kind != KIND or definition.schema.major != MAJOR:
        line, column = locate(definition.document, ("schema",))
        error = keyed(MESSAGES, "pricelist.not_a_pricelist", schema=str(definition.schema))
        raise PriceListDefinitionError(source, line, column, error)
    data = _REGISTRY.validate(definition)
    reader = _Reader(definition)
    currency = reader.currency(data["currency"])
    raw_items = data["items"]
    raw_adjustments = data.get("adjustments", [])
    _unique(
        reader,
        [(("items", index), item["code"]) for index, item in enumerate(raw_items)]
        + [(("adjustments", index), item["code"]) for index, item in enumerate(raw_adjustments)],
    )
    items: list[PriceItem] = []
    for index, raw in enumerate(raw_items):
        code = raw["code"]
        unit_price = reader.price(index, code, raw["unit_price"])
        match = reader.match(index, code, raw["match"])
        assert match.quantity is not None
        dimension = reader.dimension(index, code, raw["unit"], match.quantity)
        items.append(PriceItem(code, raw["name"], raw["unit"], unit_price, match, dimension))
    adjustments = tuple(
        Adjustment(
            raw["code"], raw["name"], reader.percent(index, raw["code"], raw["percent"]), raw["applies_to"]
        )
        for index, raw in enumerate(raw_adjustments)
    )
    rules = _rules(reader, data.get("status_rules", {}), {item.code for item in items})
    return PriceList(
        name=data["name"],
        currency=currency,
        decimals=int(data.get("decimals", DEFAULT_DECIMALS)),
        items=tuple(items),
        adjustments=adjustments,
        rules=rules,
        hash=pricelist_hash(text),
        text=text,
        source=source,
        description=data.get("description", ""),
    )

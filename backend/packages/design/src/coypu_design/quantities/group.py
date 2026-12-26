"""Grouping quantity records into partitions with exact sums (T-211 contract 3, ADR 0027 §4).

`group(records, keys, filters)` puts every selected record in exactly one group of each key tuple. The
keys are `wbs` (optionally `("wbs", depth)`, the code cut to its first `depth` parts), `track`, `range`,
`variant`, `status`, `stage`, `mode` and `code`. A group's sum per `(code, dimension)` is `math.fsum`
over its records. A grouping's total is `math.fsum` over all the selected records, never over the
subtotals, so the total of any grouping equals the sum of its groups to rounding, and two groupings of
the same records share their total exactly. Groups are sorted by their keys; a missing value sorts last
and is labelled `unassigned`, or `no station` for a track or a range."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from coypu_design.message_keys import MESSAGES
from coypu_design.quantities.records import Other, Quantity, junction_beds
from coypu_design.wbs.template import natural_key
from coypu_kernel.messages import keyed

KEYS: Final = ("wbs", "track", "range", "variant", "status", "stage", "mode", "code")
UNASSIGNED: Final = "unassigned"
NO_STATION: Final = "no station"
WILDCARD: Final = "*"

Key = str | tuple[str, int]
"""A grouping key: one of `KEYS`, or `("wbs", depth)` for a WBS code cut to `depth` parts."""


@dataclass(frozen=True)
class GroupSum:
    """The sum of the records of one `(code, dimension)` in a group: their `fsum` and how many were summed.
    `basis` is the measuring rule's value they follow, empty where none of them depends on one, and `other`
    holds the same sum by the rule's other values (T-322)."""

    code: str
    dimension: str
    value: float
    count: int
    basis: str = ""
    other: tuple[Other, ...] = ()
    junction_beds: float = 0.0


@dataclass(frozen=True)
class Group:
    """One group: a label and a raw value per key (None for a missing value), its sums and its record
    count."""

    labels: tuple[str, ...]
    keys: tuple[object, ...]
    sums: tuple[GroupSum, ...]
    count: int


@dataclass(frozen=True)
class Grouping:
    """The partition of the selected records by one key tuple, with the total of all of them."""

    keys: tuple[Key, ...]
    groups: tuple[Group, ...]
    total: tuple[GroupSum, ...]
    count: int


def _key_name(key: Key) -> str:
    return key if isinstance(key, str) else key[0]


def _check_keys(keys: Sequence[Key]) -> None:
    for key in keys:
        name = _key_name(key)
        if name not in KEYS:
            raise keyed(MESSAGES, "quantities.unknown_key", name=name)
        if not isinstance(key, str) and (key[0] != "wbs" or key[1] < 1):
            raise keyed(MESSAGES, "quantities.key_depth", name=name)


def _wbs_at(code: str | None, depth: int | None) -> str | None:
    if code is None or depth is None:
        return code
    parts = code.split(".")
    return code if len(parts) <= depth else ".".join(parts[:depth])


def _value(record: Quantity, key: Key, variant_id: str | None) -> object:
    name = _key_name(key)
    if name == "wbs":
        return _wbs_at(record.wbs_code, None if isinstance(key, str) else key[1])
    if name == "track":
        return record.track_id
    if name == "range":
        return None if record.s_from is None or record.s_to is None else (record.s_from, record.s_to)
    if name == "variant":
        return variant_id
    if name == "status":
        return record.status
    if name == "stage":
        return record.stage_id
    if name == "mode":
        return record.mode
    return record.code


def _order(key: Key, value: object) -> tuple:
    if value is None:
        return (1,)
    if _key_name(key) == "wbs":
        return (0, natural_key(str(value)))
    return (0, value)


def _label(key: Key, value: object) -> str:
    name = _key_name(key)
    if value is None:
        return NO_STATION if name in ("track", "range") else UNASSIGNED
    if name == "range":
        lo, hi = value  # type: ignore[misc]
        return f"{lo:g} to {hi:g}"
    return str(value)


def _matches(record: Quantity, key: Key, wanted: object, variant_id: str | None) -> bool:
    name = _key_name(key)
    options: Iterable[object] = wanted if isinstance(wanted, (list, tuple, set, frozenset)) else (wanted,)
    if name == "range":
        lo, hi = wanted  # type: ignore[misc]
        return (
            record.s_from is not None
            and record.s_to is not None
            and lo <= record.s_from
            and record.s_to <= hi
        )
    actual = _value(record, key, variant_id)
    for option in options:
        if name == "wbs":
            code = record.wbs_code
            if code is not None and (code == option or code.startswith(f"{option}.")):
                return True
        elif name == "code" and isinstance(option, str) and option.endswith(WILDCARD):
            if isinstance(actual, str) and actual.startswith(option[:-1]):
                return True
        elif actual == option:
            return True
    return False


def _selected(
    records: Sequence[Quantity],
    filters: Mapping[Key, object],
    variant_id: str | None,
) -> list[Quantity]:
    return [
        record
        for record in records
        if all(_matches(record, key, wanted, variant_id) for key, wanted in filters.items())
    ]


def _sums(records: Sequence[Quantity]) -> tuple[GroupSum, ...]:
    held: dict[tuple[str, str], list[Quantity]] = {}
    for record in records:
        held.setdefault((record.code, record.dimension), []).append(record)
    return tuple(
        GroupSum(
            code,
            dimension,
            math.fsum(item.value for item in items),
            len(items),
            *_by_rule(items),
            junction_beds(items),
        )
        for (code, dimension), items in sorted(held.items())
    )


def _by_rule(records: Sequence[Quantity]) -> tuple[str, tuple[Other, ...]]:
    """The rule's value the records follow and their sum by its other values: a record that depends on no
    rule, such as a junction's own ballast, counts the same in each."""
    basis = next((record.basis for record in records if record.basis), "")
    names = dict.fromkeys(item.basis for record in records for item in record.other)
    return basis, tuple(
        Other(
            name,
            math.fsum(
                next((item.value for item in record.other if item.basis == name), record.value)
                for record in records
            ),
        )
        for name in names
    )


def group(
    records: Sequence[Quantity],
    keys: Sequence[Key],
    filters: Mapping[Key, object] | None = None,
    *,
    variant_id: str | None = None,
) -> Grouping:
    """The records that pass `filters`, partitioned by `keys`. A filter maps a key to one value or a list
    of values, with the rules of the key: a WBS code matches itself and its descendants, a code may end
    with `*`, and a range `(from, to)` keeps the records lying within it. `variant_id` is the variant
    the records belong to, which the `variant` key and filter read. Raises a keyed `MessageError` for a
    key that is not one of `KEYS`."""
    _check_keys(keys)
    chosen = select(records, filters, variant_id=variant_id)
    groups = tuple(
        Group(labels=part.labels, keys=part.keys, sums=_sums(part.records), count=len(part.records))
        for part in partition(chosen, keys, variant_id=variant_id)
    )
    return Grouping(tuple(keys), groups, _sums(chosen), len(chosen))


@dataclass(frozen=True)
class Part:
    """The records of one group, before they are summed: the group's raw values and labels per key, and its
    records in the order they were given. The estimate and the comparison (T-212) group records this way."""

    keys: tuple[object, ...]
    labels: tuple[str, ...]
    records: tuple[Quantity, ...]


def order_of(keys: Sequence[Key], values: Sequence[object]) -> tuple:
    """The sort key of a group's raw values, in the order of `group`: a missing value last."""
    return tuple(_order(key, value) for key, value in zip(keys, values, strict=True))


def select(
    records: Sequence[Quantity],
    filters: Mapping[Key, object] | None = None,
    *,
    variant_id: str | None = None,
) -> list[Quantity]:
    """The records that pass `filters`, with the rules of `group`."""
    return _selected(records, dict(filters or {}), variant_id)


def partition(
    records: Sequence[Quantity],
    keys: Sequence[Key],
    *,
    variant_id: str | None = None,
) -> tuple[Part, ...]:
    """`records` split by `keys` into the groups of `group`, in its order and with its labels. Raises a keyed
    `MessageError` for a key that is not one of `KEYS`."""
    _check_keys(keys)
    buckets: dict[tuple[object, ...], list[Quantity]] = {}
    for record in records:
        values = tuple(_value(record, key, variant_id) for key in keys)
        buckets.setdefault(values, []).append(record)
    ordered = sorted(buckets, key=lambda values: order_of(keys, values))
    return tuple(
        Part(
            keys=values,
            labels=tuple(_label(key, value) for key, value in zip(keys, values, strict=True)),
            records=tuple(buckets[values]),
        )
        for values in ordered
    )

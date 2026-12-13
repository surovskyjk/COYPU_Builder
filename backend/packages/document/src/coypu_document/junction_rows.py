"""The `junction` design rows (T-187, ADR 0020 §3 and §5, ADR 0014 §5).

A placed junction is a design row: an `entity` row of kind `junction` that names a variant, with a lineage and
a status. Its `data` is canonical JSON (sorted keys, no NaN), so the same record always gives the same bytes
and an undo restores a row byte for byte. It holds:

- `family_hash`: the SHA-256 of the family's text, which the project keeps in its `definition` table (kind
  `junction`), so a reopen solves the junction with no catalogue installed; `turnout_hash` likewise names the
  turnout family of a crossover or a scissors, and is null for any other kind;
- `placement`: T-186's `JunctionPlacement` as plain fields (`kind`, `main`, `station`, `hand`, `direction`,
  `second`), the tracks named by their design ids;
- `status`: `ok`, or `flagged` when the last solve failed and the junction kept its last good legs;
- `reason`: the message key of that failure and its arguments, or null;
- `legs`: each leg's key (its role, with `_2` for a second leg of the same role) mapped to the id of its
  generated alignment design;
- `node_ids`: the ids of its topology nodes, `<junction id>/<node role>`;
- `extent`: `[track id, lo, hi]` for each track it occupies, in stations.

The rows are registered as the design table `junction`, so a variant copy, list, compare and delete sees them.
A copy names the copies of its tracks and legs, which the same variant copy makes with the same derived ids.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from typing import Any, Final

from coypu_design.junctions import JunctionPlacement
from coypu_design.junctions.schema import KIND as FAMILY_SCHEMA_KIND
from coypu_document import design_tables
from coypu_document.design_tables import DesignRow, DesignTable

JUNCTION_KIND: Final = "junction"
FAMILY_KIND: Final = FAMILY_SCHEMA_KIND
"""The `definition` kind of a junction family's text."""
OK: Final = "ok"
FLAGGED: Final = "flagged"
STATUSES: Final = (OK, FLAGGED)


class JunctionRowError(ValueError):
    """A row's data is not a junction record."""


@dataclass(frozen=True)
class JunctionRecord:
    family_hash: str
    placement: JunctionPlacement
    status: str = OK
    reason: tuple[str, tuple] | None = None
    legs: tuple[tuple[str, str], ...] = ()
    node_ids: tuple[str, ...] = ()
    extent: tuple[tuple[str, float, float], ...] = ()
    turnout_hash: str | None = None

    def leg_map(self) -> dict[str, str]:
        return dict(self.legs)

    def tracks(self) -> tuple[str, ...]:
        """The designs the junction is placed on: its main track, and its second track when it has one."""
        second = self.placement.second
        return (self.placement.main,) if second is None else (self.placement.main, second)


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _plain(value: Any) -> Any:
    """A reason's argument as JSON: tuples become lists, numbers stay numbers."""
    if isinstance(value, tuple | list):
        return [_plain(item) for item in value]
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, int | float):
        return float(value) if isinstance(value, float) else int(value)
    return str(value)


def _frozen(value: Any) -> Any:
    if isinstance(value, list):
        return tuple(_frozen(item) for item in value)
    return value


def placement_value(placement: JunctionPlacement) -> dict[str, Any]:
    return {
        "kind": placement.kind,
        "main": placement.main,
        "station": float(placement.station),
        "hand": placement.hand,
        "direction": int(placement.direction),
        "second": placement.second,
    }


def junction_text(record: JunctionRecord) -> str:
    reason = None if record.reason is None else {"key": record.reason[0], "args": _plain(record.reason[1])}
    return canonical(
        {
            "family_hash": record.family_hash,
            "turnout_hash": record.turnout_hash,
            "placement": placement_value(record.placement),
            "status": record.status,
            "reason": reason,
            "legs": dict(record.legs),
            "node_ids": list(record.node_ids),
            "extent": [[track, float(lo), float(hi)] for track, lo, hi in record.extent],
        }
    )


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str):
        raise JunctionRowError(f"'{name}' is not text")
    return value


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise JunctionRowError(f"'{name}' is not a finite number")
    return float(value)


def _placement(value: Any) -> JunctionPlacement:
    if not isinstance(value, dict):
        raise JunctionRowError("the placement is not a record")
    direction = value.get("direction")
    if direction not in (1, -1) or isinstance(direction, bool):
        raise JunctionRowError("the direction is 1 or -1")
    second = value.get("second")
    return JunctionPlacement(
        kind=_text(value.get("kind"), "kind"),
        main=_text(value.get("main"), "main"),
        station=_number(value.get("station"), "station"),
        hand=_text(value.get("hand"), "hand"),
        direction=int(direction),
        second=None if second is None else _text(second, "second"),
    )


def junction_of(text: str) -> JunctionRecord:
    try:
        value = json.loads(text)
    except ValueError as exc:
        raise JunctionRowError("the junction row is not JSON") from exc
    if not isinstance(value, dict):
        raise JunctionRowError("the junction row is not a record")
    status = value.get("status")
    if status not in STATUSES:
        raise JunctionRowError("the status is 'ok' or 'flagged'")
    raw_reason = value.get("reason")
    reason = None
    if raw_reason is not None:
        if not isinstance(raw_reason, dict) or not isinstance(raw_reason.get("args"), list):
            raise JunctionRowError("the reason is a key and its arguments")
        reason = (_text(raw_reason.get("key"), "reason key"), _frozen(raw_reason["args"]))
    legs = value.get("legs")
    if not isinstance(legs, dict):
        raise JunctionRowError("the legs are not a record")
    nodes = value.get("node_ids")
    extent = value.get("extent")
    if not isinstance(nodes, list) or not isinstance(extent, list):
        raise JunctionRowError("the node ids and the extent are lists")
    turnout = value.get("turnout_hash")
    return JunctionRecord(
        family_hash=_text(value.get("family_hash"), "family_hash"),
        placement=_placement(value.get("placement")),
        status=status,
        reason=reason,
        legs=tuple(sorted((_text(k, "leg"), _text(v, k)) for k, v in legs.items())),
        node_ids=tuple(_text(item, "node id") for item in nodes),
        extent=tuple(
            (_text(item[0], "track"), _number(item[1], "lo"), _number(item[2], "hi"))
            for item in extent
            if isinstance(item, list) and len(item) == 3
        ),
        turnout_hash=None if turnout is None else _text(turnout, "turnout_hash"),
    )


def named_hashes(record: JunctionRecord) -> frozenset[str]:
    """The family definitions a junction needs: its family, and the turnout family of a crossover."""
    return frozenset(sha for sha in (record.family_hash, record.turnout_hash) if sha is not None)


def copy_junction_row(row: DesignRow, new_id: str, variant_id: str) -> DesignRow:
    """The copy of a junction in another variant: its tracks and legs are the copies the same variant copy
    makes (`design_tables.copy_id`), and its node ids name the copy."""

    def moved(identity: str) -> str:
        return design_tables.copy_id(variant_id, identity)

    record = junction_of(row.data)
    placement = record.placement
    second = None if placement.second is None else moved(placement.second)
    copied = replace(
        record,
        placement=replace(placement, main=moved(placement.main), second=second),
        legs=tuple((key, moved(design_id)) for key, design_id in record.legs),
        node_ids=tuple(
            f"{new_id}/{node.split('/', 1)[1]}" if "/" in node else node for node in record.node_ids
        ),
        extent=tuple((moved(track), lo, hi) for track, lo, hi in record.extent),
    )
    return replace(row, id=new_id, variant_id=variant_id, data=junction_text(copied))


JUNCTION_TABLE = DesignTable(
    name="junction",
    kinds=frozenset({JUNCTION_KIND}),
    copy_row=copy_junction_row,
    rows_of_variant=design_tables.entity_rows_of_kinds(frozenset({JUNCTION_KIND})),
)

if all(table.name != JUNCTION_TABLE.name for table in design_tables.registered()):
    design_tables.register(JUNCTION_TABLE)

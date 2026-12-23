"""The `cable_route` and `cable` design rows (T-282, ADR 0031, ADR 0014 §5).

Both are `entity` rows that name a variant, with a lineage and a status. Their `data` is canonical
JSON (sorted keys, no NaN), so the same record always gives the same bytes and an undo restores a row
byte for byte.

- A route holds its GUID, its name and its pieces (`coypu_design.cables.path.Piece`), each with the SHA-256 of
  its type's text, kept in the `definition` table under the kind `cable_route`.
- A cable holds its GUID and the fields of `coypu_design.cables.cable.Cable`: the route it runs in and the
  placed objects at its two ends, by id. Its chainages and its length are not stored: they come from the route
  and the objects as they are now, so a cable follows both.

A variant copy names the copies the same copy makes, by `design_tables.copy_id`: a piece its design, a cable
its route and its ends.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from typing import Any, Final

from coypu_design.cables.cable import SYSTEMS, Cable
from coypu_design.cables.path import LEVELS, PIECE_KINDS, POINTS, Piece
from coypu_document import design_tables
from coypu_document.design_tables import DesignRow, DesignTable
from coypu_document.message_keys import MESSAGES
from coypu_kernel.messages import MessageError, keyed

ROUTE_KIND: Final = "cable_route"
CABLE_KIND: Final = "cable"
CABLE_KINDS: Final = frozenset({ROUTE_KIND, CABLE_KIND})
DEFINITION_KINDS: Final = frozenset({"cable_route"})
"""The `definition` kind of a route type's text (`coypu_design.cables.schema.KIND`)."""


@dataclass(frozen=True)
class RouteRecord:
    guid: str
    name: str
    pieces: tuple[Piece, ...]


@dataclass(frozen=True)
class CableRecord:
    guid: str
    cable: Cable


def _bad(name: str) -> MessageError:
    return keyed(MESSAGES, "cable.row_shape", name=name)


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _number(raw: dict[str, Any], name: str) -> float:
    value = raw.get(name, 0.0)
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise _bad(name)
    return float(value)


def _text(raw: dict[str, Any], name: str) -> str:
    value = raw.get(name, "")
    if not isinstance(value, str):
        raise _bad(name)
    return value


def _optional(raw: dict[str, Any], name: str) -> float | None:
    return None if raw.get(name) is None else _number(raw, name)


def _record(text: str) -> dict[str, Any]:
    try:
        value = json.loads(text)
    except ValueError as exc:
        raise _bad("data") from exc
    if not isinstance(value, dict):
        raise _bad("data")
    return value


def _piece_value(piece: Piece) -> dict[str, Any]:
    value: dict[str, Any] = {"kind": piece.kind, "type": piece.type}
    if piece.parameters:
        value["parameters"] = {name: float(number) for name, number in piece.parameters}
    if piece.kind == POINTS:
        return value | {"points": [[float(e), float(n)] for e, n in piece.points]}
    numbers = ("s_from", "s_to", "offset", "y_from", "y_to", "surface_z")
    return value | {
        "alignment_id": piece.alignment_id,
        "level": piece.level,
        **{name: float(getattr(piece, name)) for name in numbers},
    }


def _piece_of(raw: Any) -> Piece:
    if not isinstance(raw, dict) or raw.get("kind") not in PIECE_KINDS:
        raise _bad("pieces")
    parameters = raw.get("parameters", {})
    if not isinstance(parameters, dict):
        raise _bad("parameters")
    values = tuple(sorted((str(name), _number(parameters, name)) for name in parameters))
    kind, sha = str(raw["kind"]), _text(raw, "type")
    if kind == POINTS:
        points = raw.get("points")
        if not isinstance(points, list) or len(points) < 2:
            raise _bad("points")
        pairs = [dict(enumerate(point)) if isinstance(point, list) else {} for point in points]
        if any(len(pair) != 2 for pair in pairs):
            raise _bad("points")
        found = tuple(
            (_number({"points": p[0]}, "points"), _number({"points": p[1]}, "points")) for p in pairs
        )
        return Piece(kind, sha, points=found, parameters=values)
    level = _text(raw, "level")
    if level not in LEVELS:
        raise _bad("level")
    return Piece(
        kind,
        sha,
        alignment_id=_text(raw, "alignment_id"),
        s_from=_number(raw, "s_from"),
        s_to=_number(raw, "s_to"),
        offset=_number(raw, "offset"),
        y_from=_number(raw, "y_from"),
        y_to=_number(raw, "y_to"),
        level=level,
        surface_z=_number(raw, "surface_z"),
        parameters=values,
    )


def route_text(record: RouteRecord) -> str:
    return canonical(
        {"guid": record.guid, "name": record.name, "pieces": [_piece_value(piece) for piece in record.pieces]}
    )


def route_of(text: str) -> RouteRecord:
    raw = _record(text)
    pieces = raw.get("pieces")
    if not isinstance(pieces, list) or not pieces:
        raise _bad("pieces")
    return RouteRecord(_text(raw, "guid"), _text(raw, "name"), tuple(_piece_of(piece) for piece in pieces))


def cable_text(record: CableRecord) -> str:
    cable = record.cable
    return canonical(
        {
            "guid": record.guid,
            "name": cable.name,
            "system": cable.system,
            "route_id": cable.route_id,
            "type": cable.type,
            "cores": int(cable.cores),
            "from_id": cable.from_id,
            "to_id": cable.to_id,
            "from_m": None if cable.from_m is None else float(cable.from_m),
            "to_m": None if cable.to_m is None else float(cable.to_m),
            "slack_m": float(cable.slack_m),
            "extra_pct": float(cable.extra_pct),
            "current_a": float(cable.current_a),
        }
    )


def cable_of(text: str) -> CableRecord:
    raw = _record(text)
    system, cores = _text(raw, "system"), raw.get("cores")
    if system not in SYSTEMS:
        raise _bad("system")
    if isinstance(cores, bool) or not isinstance(cores, int):
        raise _bad("cores")
    cable = Cable(
        name=_text(raw, "name"),
        system=system,
        route_id=_text(raw, "route_id"),
        type=_text(raw, "type"),
        cores=cores,
        from_id=_text(raw, "from_id"),
        to_id=_text(raw, "to_id"),
        from_m=_optional(raw, "from_m"),
        to_m=_optional(raw, "to_m"),
        slack_m=_number(raw, "slack_m"),
        extra_pct=_number(raw, "extra_pct"),
        current_a=_number(raw, "current_a"),
    )
    return CableRecord(_text(raw, "guid"), cable)


def record_of(row: DesignRow) -> RouteRecord | CableRecord:
    """The record of a `cable_route` or a `cable` row; a keyed `MessageError` (a `ValueError`) otherwise."""
    return route_of(row.data) if row.kind == ROUTE_KIND else cable_of(row.data)


def named_hashes(row: DesignRow) -> frozenset[str]:
    """The definitions a row names in the `definition` table: the types of a route's pieces."""
    record = record_of(row)
    if isinstance(record, CableRecord):
        return frozenset()
    return frozenset(piece.type for piece in record.pieces)


def copy_cable_row(row: DesignRow, new_id: str, variant_id: str) -> DesignRow:
    """The copy of a route or a cable in another variant, on the copies the same variant copy makes."""

    def moved(held: str) -> str:
        return design_tables.copy_id(variant_id, held) if held else held

    record = record_of(row)
    if isinstance(record, RouteRecord):
        pieces = tuple(replace(piece, alignment_id=moved(piece.alignment_id)) for piece in record.pieces)
        data = route_text(replace(record, pieces=pieces))
    else:
        cable = record.cable
        ends = {"from_id": moved(cable.from_id), "to_id": moved(cable.to_id)}
        data = cable_text(replace(record, cable=replace(cable, route_id=moved(cable.route_id), **ends)))
    return replace(row, id=new_id, variant_id=variant_id, data=data)


CABLE_TABLE: Final = DesignTable(
    name="cable",
    kinds=CABLE_KINDS,
    copy_row=copy_cable_row,
    rows_of_variant=design_tables.entity_rows_of_kinds(CABLE_KINDS),
)

if all(table.name != CABLE_TABLE.name for table in design_tables.registered()):
    design_tables.register(CABLE_TABLE)

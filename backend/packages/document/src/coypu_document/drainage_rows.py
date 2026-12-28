"""The `drainage_node` and `drainage_link` design rows (T-330, contract 2; ADR 0033 §1, ADR 0014 §5).

Both are `entity` rows that name a variant, with a lineage and a status. Their `data` is canonical JSON, so
the same record always gives the same bytes and an undo restores a row byte for byte. A node holds its GUID
and the fields of `coypu_design.drainage.network.Node`, a link those of `Link`; a level is `{"from": basis,
"value": m}`. No height, length or gradient is stored: they come from the designs, the corridors and the
ground as they are.

A part is named by the SHA-256 of its text, kept in the `definition` table under the kind `drainage_part`. A
variant copy names the copies the same copy makes, by `design_tables.copy_id`: a node its design, a link its
two nodes and its structure.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from typing import Any, Final

from coypu_design.drainage.network import (
    COURSES,
    INVERT_BASES,
    LINK_KINDS,
    NODE_KINDS,
    SIDES,
    TOP_BASES,
    Level,
    Link,
    Node,
)
from coypu_document import design_tables
from coypu_document.cable_rows import canonical
from coypu_document.design_tables import DesignRow, DesignTable
from coypu_document.message_keys import MESSAGES
from coypu_kernel.messages import MessageError, keyed

NODE_KIND: Final = "drainage_node"
LINK_KIND: Final = "drainage_link"
DRAINAGE_KINDS: Final = frozenset({NODE_KIND, LINK_KIND})
DEFINITION_KINDS: Final = frozenset({"drainage_part"})
"""The `definition` kind of a part's text (`coypu_design.drainage.schema.KIND`)."""


@dataclass(frozen=True)
class NodeRecord:
    guid: str
    node: Node


@dataclass(frozen=True)
class LinkRecord:
    guid: str
    link: Link


def _bad(name: str) -> MessageError:
    return keyed(MESSAGES, "drainage.row_shape", name=name)


def _number(raw: Any, name: str) -> float:
    if isinstance(raw, bool) or not isinstance(raw, int | float) or not math.isfinite(raw):
        raise _bad(name)
    return float(raw)


def _text(raw: dict[str, Any], name: str, known: tuple[str, ...] | None = None) -> str:
    value = raw.get(name, "")
    if not isinstance(value, str) or (known is not None and value not in known):
        raise _bad(name)
    return value


def _record(text: str) -> dict[str, Any]:
    try:
        value = json.loads(text)
    except ValueError as exc:
        raise _bad("data") from exc
    if not isinstance(value, dict):
        raise _bad("data")
    return value


def _parameters(raw: dict[str, Any]) -> tuple[tuple[str, float], ...]:
    held = raw.get("parameters", {})
    if not isinstance(held, dict):
        raise _bad("parameters")
    return tuple(sorted((str(name), _number(value, "parameters")) for name, value in held.items()))


def _level(raw: dict[str, Any], name: str, known: tuple[str, ...]) -> Level:
    held = raw.get(name)
    if not isinstance(held, dict):
        raise _bad(name)
    return Level(_text(held, "from", known), _number(held.get("value", 0.0), name))


def _level_value(level: Level) -> dict[str, Any]:
    return {"from": level.basis, "value": float(level.value)}


def node_text(record: NodeRecord) -> str:
    node = record.node
    return canonical(
        {
            "guid": record.guid,
            "name": node.name,
            "kind": node.kind,
            "part": node.part,
            "parameters": {name: float(value) for name, value in node.parameters},
            "alignment_id": node.alignment_id,
            **{name: float(getattr(node, name)) for name in ("s", "y", "e", "n")},
            "invert": _level_value(node.invert),
            "top": _level_value(node.top),
            "receives": node.receives,
        }
    )


def node_of(text: str) -> NodeRecord:
    raw = _record(text)
    node = Node(
        name=_text(raw, "name"),
        kind=_text(raw, "kind", NODE_KINDS),
        part=_text(raw, "part"),
        parameters=_parameters(raw),
        alignment_id=_text(raw, "alignment_id"),
        **{name: _number(raw.get(name, 0.0), name) for name in ("s", "y", "e", "n")},
        invert=_level(raw, "invert", INVERT_BASES),
        top=_level(raw, "top", TOP_BASES),
        receives=_text(raw, "receives"),
    )
    return NodeRecord(_text(raw, "guid"), node)


def link_text(record: LinkRecord) -> str:
    link = record.link
    return canonical(
        {
            "guid": record.guid,
            "name": link.name,
            "kind": link.kind,
            "part": link.part,
            "parameters": {name: float(value) for name, value in link.parameters},
            "from_id": link.from_id,
            "to_id": link.to_id,
            "course": link.course,
            "points": [[float(e), float(n)] for e, n in link.points],
            "drop_from_m": float(link.drop_from_m),
            "drop_to_m": float(link.drop_to_m),
            "side": link.side,
            "structure_id": link.structure_id,
        }
    )


def link_of(text: str) -> LinkRecord:
    raw = _record(text)
    points = raw.get("points", [])
    if not isinstance(points, list) or any(not isinstance(p, list) or len(p) != 2 for p in points):
        raise _bad("points")
    link = Link(
        name=_text(raw, "name"),
        kind=_text(raw, "kind", LINK_KINDS),
        from_id=_text(raw, "from_id"),
        to_id=_text(raw, "to_id"),
        part=_text(raw, "part"),
        parameters=_parameters(raw),
        course=_text(raw, "course", COURSES),
        points=tuple((_number(e, "points"), _number(n, "points")) for e, n in points),
        drop_from_m=_number(raw.get("drop_from_m", 0.0), "drop_from_m"),
        drop_to_m=_number(raw.get("drop_to_m", 0.0), "drop_to_m"),
        side=_text(raw, "side", (*SIDES, "")),
        structure_id=_text(raw, "structure_id"),
    )
    return LinkRecord(_text(raw, "guid"), link)


def record_of(row: DesignRow) -> NodeRecord | LinkRecord:
    """The record of a node's or a link's row; a keyed `MessageError` (a `ValueError`) otherwise."""
    return node_of(row.data) if row.kind == NODE_KIND else link_of(row.data)


def named_hashes(row: DesignRow) -> frozenset[str]:
    """The definition a row names in the `definition` table: its part."""
    record = record_of(row)
    part = record.node.part if isinstance(record, NodeRecord) else record.link.part
    return frozenset({part} if part else ())


def copy_drainage_row(row: DesignRow, new_id: str, variant_id: str) -> DesignRow:
    """The copy of a node or a link in another variant, on the copies the same variant copy makes."""

    def moved(held: str) -> str:
        return design_tables.copy_id(variant_id, held) if held else held

    record = record_of(row)
    if isinstance(record, NodeRecord):
        node = replace(record.node, alignment_id=moved(record.node.alignment_id))
        data = node_text(replace(record, node=node))
    else:
        named = {name: moved(getattr(record.link, name)) for name in ("from_id", "to_id", "structure_id")}
        data = link_text(replace(record, link=replace(record.link, **named)))
    return replace(row, id=new_id, variant_id=variant_id, data=data)


DRAINAGE_TABLE: Final = DesignTable(
    name="drainage",
    kinds=DRAINAGE_KINDS,
    copy_row=copy_drainage_row,
    rows_of_variant=design_tables.entity_rows_of_kinds(DRAINAGE_KINDS),
)

if all(table.name != DRAINAGE_TABLE.name for table in design_tables.registered()):
    design_tables.register(DRAINAGE_TABLE)

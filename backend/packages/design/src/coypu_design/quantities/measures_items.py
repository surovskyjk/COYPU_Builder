"""The measures of placed objects (T-211 contract 2, ADR 0027 §2).

- `item.<name>.count`: one per placed object of that item; for an assembly, one per flattened part, with
  the part's own item name.

- `item.<name>.<quantity>`: the item's `quantities` expressions, evaluated with the object's parameters
  in scope; for an assembly, each part is evaluated with its own parameters.

A record carries the object's station along its track (`s_from == s_to`), or none for a world-anchored
object."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from coypu_design.placement.assembly import Assembly, flatten_full
from coypu_design.placement.item import Item
from coypu_design.quantities.context import Context, dimension_name
from coypu_design.quantities.records import Quantity
from coypu_design.quantities.view import KIND_OBJECT, ObjectFact

COUNT_DIMENSION: Final = "count"


def _facts(item: Item, status: str | None) -> dict[str, object]:
    facts: dict[str, object] = {"kind": KIND_OBJECT, "item": item.name}
    if item.ifc_class is not None:
        facts["ifc_class"] = item.ifc_class
    if len(item.modes) == 1:
        facts["mode"] = item.modes[0]
    if status is not None:
        facts["status"] = status
    return facts


def _mode(item: Item) -> str | None:
    return item.modes[0] if len(item.modes) == 1 else None


def _parts(ctx: Context, fact: ObjectFact) -> list[tuple[Item, dict[str, float]]]:
    """The items an object places, each with its parameters (SI): the item itself, or every part of an
    assembly, flattened with its parameters."""
    definition = ctx.view.definition(fact.ref)
    if isinstance(definition, Item):
        return [(definition, dict(fact.parameters))]
    assert isinstance(definition, Assembly)
    flat = flatten_full(definition, dict(fact.parameters), ctx.view.resolve)
    found: list[tuple[Item, dict[str, float]]] = []
    for instance in flat.instances:
        part = ctx.view.definition(instance.item_hash)
        assert isinstance(part, Item)
        found.append((part, dict(instance.parameters)))
    return found


def item_records(ctx: Context, objects: Sequence[ObjectFact]) -> list[Quantity]:
    """The count and the quantities of every placed object of the variant."""
    records: list[Quantity] = []
    for fact in objects:
        entity = ctx.entities[fact.entity_id]
        span: dict[str, object] = {}
        if fact.track_id is not None and fact.station is not None:
            span = {"track_id": fact.track_id, "s_from": fact.station, "s_to": fact.station}
        for item, parameters in _parts(ctx, fact):
            facts = _facts(item, entity.status)
            mode = _mode(item)
            records.append(
                ctx.record(
                    entity,
                    f"item.{item.name}.count",
                    COUNT_DIMENSION,
                    1.0,
                    facts,
                    source=f"item:{item.name}.count",
                    mode=mode,
                    **span,
                )
            )
            scope = item.scope(parameters)
            for name, expression in item.quantities.items():
                value = expression.evaluate(scope)
                records.append(
                    ctx.record(
                        entity,
                        f"item.{item.name}.{name}",
                        dimension_name(value.dimension, item.name, name),
                        value.value,
                        facts,
                        source=f"item:{item.name}.{name}",
                        mode=mode,
                        **span,
                    )
                )
    return records

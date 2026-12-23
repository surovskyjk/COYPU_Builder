"""The measures of the cable routes and the cables (T-282, contract 7), from the routes as they are laid out.

- of each piece of a route (`cables.measures`): `cable.trench.excavation`, `cable.trench.sand`,
  `cable.trench.tiles`, `cable.trench.tape`, `cable.pipe`, `cable.trough`, `cable.trough.excavation` and
  `cable.pole`, over the piece's range when it lies along a design;
- `cable.laid.<system>.length`: a cable's whole length, its slack and its percentage included, with its type
  and its cores in the record's facts.

The chambers, the cabinets and the marker posts are placed objects, which their items measure.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from coypu_design.quantities.context import Context
from coypu_design.quantities.records import Quantity
from coypu_design.quantities.view import CableFact

PREFIX: Final = "cable."


def cable_records(ctx: Context, cables: Sequence[CableFact]) -> list[Quantity]:
    records: list[Quantity] = []
    for fact in cables:
        entity = ctx.entities[fact.entity_id]
        facts: dict[str, object] = {"kind": entity.kind, **fact.attributes}
        if entity.status is not None:
            facts["status"] = entity.status
        for measure in fact.measures:
            records.append(
                ctx.record(
                    entity,
                    PREFIX + measure.code,
                    measure.dimension,
                    measure.value,
                    facts,
                    source=f"{entity.kind}:{fact.source}",
                    track_id=fact.track_id,
                    s_from=fact.s_from,
                    s_to=fact.s_to,
                )
            )
    return records

"""The measures of structures (T-211 B, contract 5, ADR 0027 §2), from each structure's layout (T-195).

- `structure.<kind>.length`: a bridge, tunnel or wall over its range; a culvert at its crossing station.
- `structure.bridge.deck_area`: the range's length times the deck's width (the deck polygon's across extent).
- `structure.bridge.pier.count` and `structure.bridge.pier.height`: per pier, at its station, a count of one
  and the pier's height (no height where the layout has no ground under the pier).
- `structure.tunnel.portal.count`: one per portal, at the tunnel's end.
- `structure.tunnel.backfill`: a cut-and-cover box's backfill above its roof, over its range (T-257).
- `structure.tunnel.lining`: a bored tunnel's lining with a `lining_thickness_m`, its ring's area across the
  track times the lining's length (the crown's stations, from headwall to headwall where it has them), over
  that length (T-269). A lining without a thickness has no volume and no record.
- `structure.wall.face_area`: the wall's face, the height integrated along its range.

Records over a range carry the range; a pier, a portal or a culvert is a point at its station.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Final

from coypu_design.quantities.context import Context
from coypu_design.quantities.records import REASON_NO_GROUND, NotMeasured, Quantity
from coypu_design.quantities.view import KIND_STRUCTURE, StructureFact
from coypu_design.structures.family import deck_extent, deck_of, lining_area
from coypu_design.structures.schema import BRIDGE, CULVERT, TUNNEL, WALL

COUNT_DIMENSION: Final = "count"


def deck_width(fact: StructureFact) -> float:
    """The across extent of a placed bridge's deck polygon (`structures.deck_of`); 0 without a deck."""
    deck = deck_of(fact.family, fact.params)
    if not deck:
        return 0.0
    right, left = deck_extent(deck)
    return left - right


def wall_face_area(rows: Sequence) -> float:
    """The area of a wall's face: the height (top less bottom) integrated by the trapezoid rule over the rows
    in station order."""
    heights = [(row.station, row.top_h - row.bottom_h) for row in rows]
    return math.fsum(
        0.5 * (h0 + h1) * (s1 - s0) for (s0, h0), (s1, h1) in zip(heights, heights[1:], strict=False)
    )


def pier_key(entity_id: str, index: int) -> str:
    """The key of a pier of a structure: the structure's id and the pier's index in its layout."""
    return f"{entity_id}/pier/{index}"


def unmeasured_piers(structures: Sequence[StructureFact]) -> list[NotMeasured]:
    """The piers with no ground under them, which have no height to measure (no `pier.height` record): each is
    listed with its key, its structure and the reason."""
    found: list[NotMeasured] = []
    for fact in structures:
        if fact.layout.kind != BRIDGE:
            continue
        for index, pier in enumerate(fact.layout.piers):
            if not math.isfinite(pier.height):
                key = pier_key(fact.entity_id, index)
                found.append(NotMeasured(key, fact.entity_id, KIND_STRUCTURE, REASON_NO_GROUND))
    return found


def structure_records(ctx: Context, structures: Sequence[StructureFact]) -> list[Quantity]:
    """The measures of every laid-out structure of the variant."""
    records: list[Quantity] = []
    for fact in structures:
        entity = ctx.entities[fact.entity_id]
        layout = fact.layout
        kind = layout.kind
        facts: dict[str, object] = {
            "kind": KIND_STRUCTURE,
            "structure_kind": kind,
            "structure": fact.family.name,
        }
        if entity.status is not None:
            facts["status"] = entity.status
        base = {"track_id": fact.track_id, "mode": fact.mode}
        if kind == CULVERT:
            if layout.culvert is not None:
                station = layout.culvert.station
                records.append(
                    ctx.record(
                        entity,
                        "structure.culvert.length",
                        "length",
                        layout.culvert.length_m,
                        facts,
                        source=f"structure:{fact.family.name}.length",
                        s_from=station,
                        s_to=station,
                        **base,
                    )
                )
            continue
        span = {"s_from": fact.s_from, "s_to": fact.s_to, **base}
        records.append(
            ctx.record(
                entity,
                f"structure.{kind}.length",
                "length",
                fact.s_to - fact.s_from,
                facts,
                source=f"structure:{fact.family.name}.length",
                **span,
            )
        )
        if kind == BRIDGE:
            records.append(
                ctx.record(
                    entity,
                    "structure.bridge.deck_area",
                    "area",
                    (fact.s_to - fact.s_from) * deck_width(fact),
                    facts,
                    source=f"structure:{fact.family.name}.deck",
                    **span,
                )
            )
            for pier in layout.piers:
                point = {
                    "track_id": fact.track_id,
                    "s_from": pier.station,
                    "s_to": pier.station,
                    "mode": fact.mode,
                }
                records.append(
                    ctx.record(
                        entity,
                        "structure.bridge.pier.count",
                        COUNT_DIMENSION,
                        1.0,
                        facts,
                        source=f"structure:{fact.family.name}.pier",
                        **point,
                    )
                )
                if not math.isfinite(pier.height):  # no ground under the pier: its height is not known
                    continue
                records.append(
                    ctx.record(
                        entity,
                        "structure.bridge.pier.height",
                        "length",
                        pier.height,
                        facts,
                        source=f"structure:{fact.family.name}.pier",
                        **point,
                    )
                )
        elif kind == TUNNEL:
            if layout.backfill_m3 is not None:
                records.append(
                    ctx.record(
                        entity,
                        "structure.tunnel.backfill",
                        "volume",
                        layout.backfill_m3,
                        facts,
                        source=f"structure:{fact.family.name}.backfill",
                        **span,
                    )
                )
            ring = lining_area(fact.family, fact.params)
            if ring > 0.0 and len(layout.crown) >= 2:
                lo, hi = layout.crown[0][0], layout.crown[-1][0]
                records.append(
                    ctx.record(
                        entity,
                        "structure.tunnel.lining",
                        "volume",
                        ring * (hi - lo),
                        facts,
                        source=f"structure:{fact.family.name}.lining",
                        s_from=lo,
                        s_to=hi,
                        **base,
                    )
                )
            for station in (fact.s_from, fact.s_to)[: len(layout.portals)]:
                point = {"track_id": fact.track_id, "s_from": station, "s_to": station, "mode": fact.mode}
                records.append(
                    ctx.record(
                        entity,
                        "structure.tunnel.portal.count",
                        COUNT_DIMENSION,
                        1.0,
                        facts,
                        source=f"structure:{fact.family.name}.portal",
                        **point,
                    )
                )
        elif kind == WALL:
            records.append(
                ctx.record(
                    entity,
                    "structure.wall.face_area",
                    "area",
                    wall_face_area(layout.wall),
                    facts,
                    source=f"structure:{fact.family.name}.face",
                    **span,
                )
            )
    return records

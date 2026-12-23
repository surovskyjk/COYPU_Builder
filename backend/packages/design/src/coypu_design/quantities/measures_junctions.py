"""The measures of junctions (T-211 B, contract 5, ADR 0027 §2).

Per junction, at its station on its main track (a point record):

- `junction.count`: one per junction;
- `junction.rail.<role>.length`: the length of its rail lines of each role;
- `junction.bearer.count` and `junction.bearer.length`: its bearers;
- `layer.ballast.volume`: its ballast, by the code and unit of the plain track's, which stops at its range
  (T-303, `junction_ballast`).

A rail line is a polyline of (s, y) points in the main track's LRS (`junctions.components`). Its length is the
length of that polyline in plan: each point is put on the plan by the main track as solved, and the chords
between consecutive points are added. That is the solver's own rail length, the one its components define. The
arc between two points 0.25 m apart differs from its chord by about 1e-8 m on a 190 m radius, so the chord sum
is the rail's arc length to micrometres, not to the 1e-9 m of the criterion; the reference is the polyline.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np

from coypu_design.junctions.components import RailLine
from coypu_design.quantities.context import Context
from coypu_design.quantities.junction_ballast import BALLAST
from coypu_design.quantities.records import Quantity
from coypu_design.quantities.view import KIND_JUNCTION, JunctionFact
from coypu_kernel.geometry.alignment import Alignment

COUNT_DIMENSION: Final = "count"
BALLAST_CODE: Final = f"layer.{BALLAST}.volume"


def rail_length(line: RailLine, main: Alignment) -> float:
    """The plan length of a rail line: its (s, y) points put on the plan by `main`, summed chord by chord."""
    if len(line.points) < 2:
        return 0.0
    s = np.asarray(line.points[:, 0], dtype=np.float64)
    y = np.asarray(line.points[:, 1], dtype=np.float64)
    horizontal = main.horizontal
    heading = np.asarray(horizontal.heading(s), dtype=np.float64)
    xy = np.asarray(horizontal.point(s), dtype=np.float64)
    xy = xy + y[:, None] * np.column_stack([-np.sin(heading), np.cos(heading)])
    return float(math.fsum(np.hypot(*np.diff(xy, axis=0).T)))


def _facts(fact: JunctionFact, status: str | None) -> dict[str, object]:
    facts: dict[str, object] = {"kind": KIND_JUNCTION, "junction": fact.family_name}
    facts["junction_kind"] = fact.junction_kind
    if status is not None:
        facts["status"] = status
    return facts


def junction_records(
    ctx: Context, junctions: Sequence[JunctionFact], ballast: Mapping[str, float] | None = None
) -> list[Quantity]:
    """The count, rail, bearer and ballast measures of every junction of the variant. `ballast` holds the
    volumes of `junction_ballast` by the junction's id."""
    records: list[Quantity] = []
    for fact in junctions:
        entity = ctx.entities[fact.entity_id]
        facts = _facts(fact, entity.status)
        span = {"track_id": fact.track_id, "s_from": fact.station, "s_to": fact.station, "mode": fact.mode}
        records.append(
            ctx.record(entity, "junction.count", COUNT_DIMENSION, 1.0, facts, source="junction.count", **span)
        )
        rails: dict[str, list[float]] = defaultdict(list)
        for line in fact.components.rails:
            rails[line.role].append(rail_length(line, fact.main))
        for role in sorted(rails):
            records.append(
                ctx.record(
                    entity,
                    f"junction.rail.{role}.length",
                    "length",
                    math.fsum(rails[role]),
                    facts,
                    source=f"junction:{fact.family_name}.rail.{role}",
                    **span,
                )
            )
        bearers = fact.components.bearers
        records.append(
            ctx.record(
                entity,
                "junction.bearer.count",
                COUNT_DIMENSION,
                float(len(bearers)),
                facts,
                source="junction.bearer",
                **span,
            )
        )
        records.append(
            ctx.record(
                entity,
                "junction.bearer.length",
                "length",
                math.fsum(bearer.length for bearer in bearers),
                facts,
                source="junction.bearer",
                **span,
            )
        )
        volume = (ballast or {}).get(fact.entity_id)
        if volume is not None:
            source = f"junction:{fact.family_name}.{BALLAST}"
            records.append(ctx.record(entity, BALLAST_CODE, "volume", volume, facts, source=source, **span))
    return records

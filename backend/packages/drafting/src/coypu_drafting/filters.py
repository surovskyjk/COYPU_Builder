"""The layer, status and stage filters of a viewport, for every view kind (ADR 0023 §2, D51, D52; T-216 A,
contract A5).

- Layers: a glob per name (`fnmatch`, case sensitive); an empty filter shows every layer.
- Statuses: the viewport's listed statuses; an entity with no status passes.
- Stages: `only` keeps the entities of that stage; `up_to` keeps that stage and every earlier one in the
  variant's stage order. An entity with no stage passes `up_to` and fails `only`.
"""

from __future__ import annotations

import fnmatch
from collections.abc import Sequence

from coypu_drafting.model import StageFilter


def layer_selected(layer: str, patterns: Sequence[str]) -> bool:
    return not patterns or any(fnmatch.fnmatchcase(layer, pattern) for pattern in patterns)


def status_selected(status: str | None, statuses: Sequence[str]) -> bool:
    return not statuses or status is None or status in statuses


def stage_selected(stage: str | None, stage_filter: StageFilter | None, order: Sequence[str]) -> bool:
    """Whether an entity of `stage` passes the filter. `order` is the variant's stage order, earliest
    first."""
    if stage_filter is None:
        return True
    if stage is None:
        return stage_filter.mode == "up_to"
    if stage_filter.mode == "only":
        return stage == stage_filter.stage_id
    if stage not in order or stage_filter.stage_id not in order:
        return stage == stage_filter.stage_id
    return order.index(stage) <= order.index(stage_filter.stage_id)

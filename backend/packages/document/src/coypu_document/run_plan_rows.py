"""The `run_plan` design rows (T-295, ADR 0014 §5).

A service plan is a design row of a variant: an `entity` row of the kind `run_plan` with a variant, a lineage
and the status `new`. Its `data` is the plan as canonical JSON (`coypu_design.run_plan.plan_data`, sorted
keys, no NaN), so an undo restores its row byte for byte.

A variant copy moves the services that run on a design onto the copy of that design (`design_tables.copy_id`)
and leaves those on an imported alignment as they are. The runs of a copied design are computed anew, and a
service finds its own by what identifies it.
"""

from __future__ import annotations

import json
from dataclasses import replace
from functools import lru_cache
from typing import Final

from coypu_design.run_plan import KIND, PlanService, RunPlan, plan_data, plan_of
from coypu_document import design_tables
from coypu_document.design_tables import DesignRow, DesignTable

KINDS: Final = frozenset({KIND})


def plan_text(plan: RunPlan) -> str:
    return json.dumps(
        plan_data(plan), sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )


@lru_cache(maxsize=256)
def plan_in(data: str) -> RunPlan:
    """The plan a row's `data` holds; a row that holds none raises a `ValueError` (keyed, except for a text
    that is not JSON)."""
    return plan_of(json.loads(data))


def copy_run_plan_row(row: DesignRow, new_id: str, variant_id: str) -> DesignRow:
    """The copy of a plan in another variant, whose designs the same variant copy makes."""

    def moved(service: PlanService) -> PlanService:
        if not service.run.on_design:
            return service
        design = design_tables.copy_id(variant_id, service.run.alignment_id)
        return replace(service, run=replace(service.run, alignment_id=design))

    plan = plan_in(row.data)
    data = plan_text(replace(plan, services=tuple(moved(service) for service in plan.services)))
    return replace(row, id=new_id, variant_id=variant_id, data=data)


RUN_PLAN_TABLE: Final = DesignTable(
    name=KIND,
    kinds=KINDS,
    copy_row=copy_run_plan_row,
    rows_of_variant=design_tables.entity_rows_of_kinds(KINDS),
)

if all(table.name != RUN_PLAN_TABLE.name for table in design_tables.registered()):
    design_tables.register(RUN_PLAN_TABLE)

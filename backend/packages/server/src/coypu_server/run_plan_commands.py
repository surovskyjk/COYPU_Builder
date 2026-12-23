"""The service plans' commands (T-295): `run_plan.set` and `run_plan.remove`, each one history entry.

A plan is a design row of the active variant (`coypu_document.run_plan_rows`), checked by
`coypu_design.run_plan.plan_of`. A service names a run the project serves on an alignment of that variant; a
service of the stored plan is also kept when its run is gone, so that a plan whose runs wait for a compute can
still be changed.

A plan is no input of the engines, so the computed runs stay current through these commands: they are
published again at the history position a command makes (`ComputedRuns.carry`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, replace
from typing import Any

import msgspec

from coypu_design.run_plan import KIND, PlanRun, RunPlan, plan_of
from coypu_document import run_plan_rows
from coypu_document.design_tables import DesignRow
from coypu_document.recorder import ENTITY
from coypu_kernel.ids import new_id
from coypu_kernel.messages import MessageError, keyed
from coypu_protocol import messages_run_plan as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import computed_runs, handlers
from coypu_server.commands import CommandOutcome, command
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.run_plan_views import plan_row, plan_run_of, runs_of
from coypu_server.session import ProjectState, Session

HandlerResult = tuple[dict[str, Any], dict[str, Any]]


def _checked(project: ProjectState, raw: wire.RunPlanDTO, stored: RunPlan | None) -> RunPlan:
    """The checked plan, each service with the identity of its run."""
    held = {service.run.run_id: service.run for service in stored.services} if stored is not None else {}
    runs = runs_of(project)

    def run_named(run_id: str) -> PlanRun:
        summary = runs.get(run_id)
        found = None if summary is None else plan_run_of(project, summary)
        if found is None:
            found = held.get(run_id)
        if found is not None:
            return found
        if summary is None:
            raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "run_plan.unknown_run", id=run_id))
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "run_plan.unusable_run", id=run_id))

    record = msgspec.to_builtins(raw)
    for service in record["services"]:
        service["run"] = asdict(run_named(service.pop("run_id")))
    try:
        return plan_of(record)
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc


@command("run_plan.set", wire.RunPlanSetParams, lambda req: f"Set the service plan '{req.plan.name.strip()}'")
def _run_plan_set(session: Session, project: ProjectState, req: wire.RunPlanSetParams) -> CommandOutcome:
    row, stored = (None, None) if req.id is None else plan_row(project, req.id)
    data = run_plan_rows.plan_text(_checked(project, req.plan, stored))
    if row is None:
        row = DesignRow(
            id=str(new_id()),
            kind=KIND,
            parent=None,
            data=data,
            variant_id=project.active_variant_id(),
            lineage=str(new_id()),
            status="new",
        )
    elif data == row.data:
        return _result(row.id, project), frozenset()
    project.design[row.id] = replace(row, data=data)
    return _result(row.id, project), frozenset({(ENTITY, row.id)})


@command("run_plan.remove", wire.RunPlanIdParams, lambda req: "Delete a service plan")
def _run_plan_remove(session: Session, project: ProjectState, req: wire.RunPlanIdParams) -> CommandOutcome:
    row, _plan = plan_row(project, req.id)
    project.design.pop(row.id, None)
    return _result(row.id, project), frozenset({(ENTITY, row.id)})


def _result(row_id: str, project: ProjectState) -> dict[str, Any]:
    return msgspec.to_builtins(wire.RunPlanRevisionResult(id=row_id, revision=project.revision))


def _keeping_runs(method: str) -> Callable[[Session, dict[str, Any] | None], HandlerResult]:
    """The handler of a command whose computed runs stay current."""

    def handle(session: Session, params: dict[str, Any] | None) -> HandlerResult:
        project = handlers._require_project(session)
        before = computed_runs.position_of(project)
        reply = handlers.command_handler(method)(session, params)
        project.computed.carry(before, computed_runs.position_of(project))
        return reply

    return handle


handle_run_plan_set = _keeping_runs("run_plan.set")
handle_run_plan_remove = _keeping_runs("run_plan.remove")

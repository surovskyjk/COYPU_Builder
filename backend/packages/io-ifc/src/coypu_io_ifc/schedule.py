"""The IFC 4.3 work schedule of a variant (ADR 0024 §8, T-225 contracts 1 to 4).

The project declares one `IfcWorkPlan` (`work/plan`), which aggregates one `IfcWorkSchedule` (`work/schedule`,
PLANNED). The schedule controls one summary `IfcTask` (`work/summary`, named after the variant), which nests
one
`IfcTask` per stage in stage order. Each stage task has its planned dates, and the consecutive tasks are
linked by
finish-to-start sequences.

The elements of a stage are the `IfcElement` products whose `COYPU_Identity` names an entity of the variant
with
that stage (`stage_works`). An element the stage builds or keeps is an output of its task: one
`IfcRelAssignsToProduct` per element (`rel/output/<element>`), whose `RelatedObjects` is its task. An element
the
stage removes is an input of its task: one `IfcRelAssignsToProcess` per task (`rel/process/<task>`), whose
`RelatedObjects` are the removed elements.

The stage task's GlobalId is the stage's id (`guid.global_id`), so a reordered stage keeps its GlobalId; every
other object takes a path (`guid.global_id_for_path`). ifcopenshell is passed in, after the caller imports
it."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Final

from coypu_io_ifc import spatial
from coypu_io_ifc.guid import global_id
from coypu_io_ifc.psets import COYPU_IDENTITY
from coypu_io_ifc.view import EntityInfo, StageInfo

WORK_PLAN_PATH: Final = "work/plan"
WORK_SCHEDULE_PATH: Final = "work/schedule"
SUMMARY_PATH: Final = "work/summary"
PLAN_NAME: Final = "Work plan"
SCHEDULE_NAME: Final = "Planned schedule"
SEQUENCE_TYPE: Final = "FINISH_START"
DURATION_TYPE: Final = "ELAPSEDTIME"
DEMOLITION: Final = "DEMOLITION"
CONSTRUCTION: Final = "CONSTRUCTION"
TOBEREMOVED_STATUS: Final = "to_be_removed"
ENTITY_ID_PROPERTY: Final = "EntityId"
START_CLOCK: Final = "T00:00:00"
FINISH_CLOCK: Final = "T23:59:59"


@dataclass(frozen=True)
class StageWork:
    """One stage and its elements: `outputs` are built or kept by the stage, `removed` are to be removed by
    it.
    `demolition` is True when the stage removes elements and builds none."""

    stage: StageInfo
    outputs: tuple[Any, ...]
    removed: tuple[Any, ...]
    demolition: bool


def entity_of_element(element: Any) -> str | None:
    """The entity id a product carries in its `COYPU_Identity` set, or None when it carries none."""
    for relation in element.IsDefinedBy or ():
        if not relation.is_a("IfcRelDefinesByProperties"):
            continue
        definition = relation.RelatingPropertyDefinition
        if not definition.is_a("IfcPropertySet") or definition.Name != COYPU_IDENTITY:
            continue
        for single in definition.HasProperties or ():
            if single.Name == ENTITY_ID_PROPERTY and single.NominalValue is not None:
                return str(single.NominalValue.wrappedValue)
    return None


def stage_works(
    file: Any, stages: Sequence[StageInfo], entities: Sequence[EntityInfo]
) -> tuple[StageWork, ...]:
    """The work of each stage, in the order of `stages`: its element products, sorted by GlobalId, split into
    the
    outputs and the removed elements by their entity's status. Only products whose entity is in `entities`
    (the
    exported variant) are assigned; an entity without a stage assigns to none."""
    stage_of = {entity.id: entity.stage_id for entity in entities if entity.stage_id is not None}
    status_of = {entity.id: entity.status for entity in entities}
    members: dict[str, list[tuple[Any, str]]] = {stage.id: [] for stage in stages}
    for element in file.by_type("IfcElement"):
        entity_id = entity_of_element(element)
        stage_id = stage_of.get(entity_id) if entity_id is not None else None
        if stage_id in members:
            members[stage_id].append((element, entity_id))
    works = []
    for stage in stages:
        found = sorted(members[stage.id], key=lambda pair: pair[0].GlobalId)
        removed = tuple(e for e, entity in found if status_of.get(entity) == TOBEREMOVED_STATUS)
        outputs = tuple(e for e, entity in found if status_of.get(entity) != TOBEREMOVED_STATUS)
        works.append(StageWork(stage, outputs, removed, bool(removed) and not outputs))
    return tuple(works)


def task_type(work: StageWork) -> str:
    """DEMOLITION when every element of the stage is to be removed, otherwise CONSTRUCTION (contract 2)."""
    return DEMOLITION if work.demolition else CONSTRUCTION


def _task_time(file: Any, stage: StageInfo) -> Any | None:
    if stage.planned_start is None and stage.planned_end is None:
        return None
    values: dict[str, Any] = {"DurationType": DURATION_TYPE}
    if stage.planned_start is not None:
        values["ScheduleStart"] = f"{stage.planned_start}{START_CLOCK}"
    if stage.planned_end is not None:
        values["ScheduleFinish"] = f"{stage.planned_end}{FINISH_CLOCK}"
    if stage.planned_start is not None and stage.planned_end is not None:
        values["ScheduleDuration"] = f"P{_days_inclusive(stage.planned_start, stage.planned_end)}D"
    return file.create_entity("IfcTaskTime", **values)


def _days_inclusive(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days + 1


def _span(works: Sequence[StageWork], header_date: str) -> tuple[str, str | None]:
    """The plan's StartTime (the earliest planned start, else the header's date) and its FinishTime (the
    latest
    planned end, or None)."""
    starts = [w.stage.planned_start for w in works if w.stage.planned_start is not None]
    ends = [w.stage.planned_end for w in works if w.stage.planned_end is not None]
    start = f"{min(starts)}{START_CLOCK}" if starts else f"{header_date}{START_CLOCK}"
    finish = f"{max(ends)}{FINISH_CLOCK}" if ends else None
    return start, finish


def write(skeleton: Any, works: Sequence[StageWork], time_text: str, variant_name: str) -> None:
    """Writes the plan, the schedule, the summary task, the stage tasks, their sequences and their assignments
    into the file of `skeleton`. `works` is in any order; the stages are sorted by their `order`."""
    file = skeleton.file
    ordered = sorted(works, key=lambda w: (w.stage.order, w.stage.id))
    start, finish = _span(ordered, time_text[:10])
    plan = file.create_entity(
        "IfcWorkPlan",
        GlobalId=skeleton.gid(WORK_PLAN_PATH),
        Name=PLAN_NAME,
        CreationDate=time_text,
        StartTime=start,
        FinishTime=finish,
    )
    file.create_entity(
        "IfcRelDeclares",
        GlobalId=skeleton.gid(f"rel/declares/{plan.GlobalId}"),
        RelatingContext=skeleton.project,
        RelatedDefinitions=[plan],
    )
    schedule = file.create_entity(
        "IfcWorkSchedule",
        GlobalId=skeleton.gid(WORK_SCHEDULE_PATH),
        Name=SCHEDULE_NAME,
        CreationDate=time_text,
        StartTime=start,
        FinishTime=finish,
        PredefinedType="PLANNED",
    )
    spatial.aggregate(skeleton, plan, schedule)
    summary = file.create_entity(
        "IfcTask",
        GlobalId=skeleton.gid(SUMMARY_PATH),
        Name=variant_name,
        IsMilestone=False,
    )
    file.create_entity(
        "IfcRelAssignsToControl",
        GlobalId=skeleton.gid(f"rel/control/{summary.GlobalId}"),
        RelatingControl=schedule,
        RelatedObjects=[summary],
    )
    tasks = [_stage_task(file, work) for work in ordered]
    if tasks:
        file.create_entity(
            "IfcRelNests",
            GlobalId=skeleton.gid(f"rel/nests/{summary.GlobalId}"),
            RelatingObject=summary,
            RelatedObjects=tasks,
        )
    for predecessor, successor in zip(tasks, tasks[1:], strict=False):
        file.create_entity(
            "IfcRelSequence",
            GlobalId=skeleton.gid(f"rel/sequence/{predecessor.GlobalId}"),
            RelatingProcess=predecessor,
            RelatedProcess=successor,
            SequenceType=SEQUENCE_TYPE,
        )
    for work, task in zip(ordered, tasks, strict=True):
        for element in work.outputs:
            file.create_entity(
                "IfcRelAssignsToProduct",
                GlobalId=skeleton.gid(f"rel/output/{element.GlobalId}"),
                RelatingProduct=element,
                RelatedObjects=[task],
            )
        if work.removed:
            file.create_entity(
                "IfcRelAssignsToProcess",
                GlobalId=skeleton.gid(f"rel/process/{task.GlobalId}"),
                RelatingProcess=task,
                RelatedObjects=list(work.removed),
            )


def _stage_task(file: Any, work: StageWork) -> Any:
    stage = work.stage
    return file.create_entity(
        "IfcTask",
        GlobalId=global_id(stage.id),
        Name=stage.name,
        Description=stage.note or None,
        Identification=str(stage.order),
        IsMilestone=False,
        PredefinedType=task_type(work),
        TaskTime=_task_time(file, stage),
    )

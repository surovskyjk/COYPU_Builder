"""The IFC work schedule (ADR 0024 §8, T-225 acceptance 1 to 4 and contract 5): the plan, the schedule, the
summary
and the stage tasks with their times, the finish-to-start sequences, the assignments of the elements of each
stage,
the reorder and the variants of an export, and the three schedule rules of the validation.

The unit tests build the file in memory from `StageWork`s, with stand-in `IfcElement` products (the products
of
T-224 A are not in this base), so they prove the logic on the products that exist: the spatial structure of
T-222
and the alignments of T-223. The full assignment test on the T-224 fixture waits for T-224 A's module.
"""

from __future__ import annotations

import statistics
import time
from dataclasses import replace
from typing import Any

import pytest

from coypu_io_ifc import schedule, spatial
from coypu_io_ifc.export import ExportOptions, export
from coypu_io_ifc.guid import global_id
from coypu_io_ifc.psets import COYPU_IDENTITY, PropertyWriter
from coypu_io_ifc.validate import validate
from coypu_io_ifc.view import EntityInfo, ProjectInfo, StageInfo
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import MessageError
from coypu_server.ifc_view import snapshot_of
from test_document_edits import Wire
from test_ifc_server import TIME, _error_key, _kralupy, _open
from timing_budget import measuring, timing_scale

ifcopenshell = pytest.importorskip("ifcopenshell")

PROJECT_ID = "0a1b2c3d-0000-4000-8000-000000000001"
STAGE_IDS = tuple(f"0a1b2c3d-0000-4000-8000-0000000000{n:02x}" for n in range(0xC1, 0xC5))
ENTITY_IDS = tuple(f"0a1b2c3d-0000-4000-8000-0000000000{n:02x}" for n in range(0xD1, 0xD6))
VARIANT_NAME = "Base"
SCHEDULE_BUDGET_MS = 1000.0


def _project() -> ProjectInfo:
    return ProjectInfo(PROJECT_ID, "Fixture", "EPSG:5514", "Bpv", (-745000.0, -1036000.0, 180.0))


def _skeleton() -> Any:
    file = spatial.new_file(ifcopenshell, "COYPU Builder", TIME, "fixture.ifc")
    return spatial.build(file, _project(), {"heavy_rail"})


def _four_stages() -> tuple[StageInfo, ...]:
    """Stage 1 has no dates, stage 2 only a start, stage 3 is 2027-03-01 to 2027-03-31, stage 4 has 10
    days."""
    return (
        StageInfo(STAGE_IDS[0], "Piers", 0, None, None, ""),
        StageInfo(STAGE_IDS[1], "Deck", 1, "2027-02-01", None, "Before the deck"),
        StageInfo(STAGE_IDS[2], "Track", 2, "2027-03-01", "2027-03-31", ""),
        StageInfo(STAGE_IDS[3], "Demolition", 3, "2027-04-01", "2027-04-10", ""),
    )


def _works(stages: tuple[StageInfo, ...]) -> tuple[schedule.StageWork, ...]:
    return tuple(schedule.StageWork(stage, (), (), False) for stage in stages)


def _nested(file: Any) -> list[Any]:
    """The stage tasks the summary task nests, in their nesting order."""
    summary = next(task for task in file.by_type("IfcTask") if task.Name == VARIANT_NAME)
    relation = next(rel for rel in file.by_type("IfcRelNests") if rel.RelatingObject == summary)
    return list(relation.RelatedObjects)


def _sequences(file: Any) -> list[tuple[str, str, str]]:
    return [
        (rel.RelatingProcess.Name, rel.RelatedProcess.Name, rel.SequenceType)
        for rel in file.by_type("IfcRelSequence")
    ]


def _save(file: Any, tmp_path: Any, name: str = "schedule.ifc") -> Any:
    path = tmp_path / name
    file.write(str(path))
    return path


def _entity(entity_id: str, status: str, stage_id: str | None) -> EntityInfo:
    return EntityInfo(entity_id, "rail", "rail", f"Rail {entity_id[-2:]}", status=status, stage_id=stage_id)


def _stand_ins(skeleton: Any, rows: list[tuple[str, str | None]]) -> None:
    """One stand-in `IfcBuildingElementProxy` per row (entity id, stage id, unused), contained in the railway
    with
    its `COYPU_Identity`, named `Stand-in <row>`."""
    file = skeleton.file
    writer = PropertyWriter(file, skeleton.project_id)
    for number, (entity_id, _stage) in enumerate(rows):
        element = file.create_entity(
            "IfcBuildingElementProxy",
            GlobalId=skeleton.gid(f"stand-in/{number}"),
            Name=f"Stand-in {number}",
        )
        file.create_entity(
            "IfcRelContainedInSpatialStructure",
            GlobalId=skeleton.gid(f"rel/contains/stand-in/{number}"),
            RelatingStructure=skeleton.railway,
            RelatedElements=[element],
        )
        writer.add_set(element, element.GlobalId, COYPU_IDENTITY, {"EntityId": entity_id})


def _assigned_names(file: Any) -> dict[str, list[str]]:
    """Each element's name, with the names of the tasks it is assigned to: an output names its task through
    `IfcRelAssignsToProduct`, a removed element through `IfcRelAssignsToProcess`."""
    found: dict[str, list[str]] = {}
    for relation in file.by_type("IfcRelAssignsToProduct"):
        for task in relation.RelatedObjects:
            found.setdefault(relation.RelatingProduct.Name, []).append(task.Name)
    for relation in file.by_type("IfcRelAssignsToProcess"):
        for element in relation.RelatedObjects:
            found.setdefault(element.Name, []).append(relation.RelatingProcess.Name)
    return found


def test_the_plan_the_schedule_and_the_summary_are_written_once():
    skeleton = _skeleton()
    schedule.write(skeleton, _works(_four_stages()), TIME, VARIANT_NAME)
    file = skeleton.file
    assert len(file.by_type("IfcWorkPlan")) == 1
    assert len(file.by_type("IfcWorkSchedule")) == 1
    assert len(file.by_type("IfcTask")) == 5
    plan = file.by_type("IfcWorkPlan")[0]
    work_schedule = file.by_type("IfcWorkSchedule")[0]
    assert plan.GlobalId == skeleton.gid("work/plan")
    assert work_schedule.GlobalId == skeleton.gid("work/schedule")
    assert work_schedule.PredefinedType == "PLANNED"
    declared = [rel for rel in file.by_type("IfcRelDeclares") if plan in rel.RelatedDefinitions]
    assert len(declared) == 1
    assert declared[0].RelatingContext == skeleton.project
    assert plan.CreationDate == TIME
    assert work_schedule.CreationDate == TIME


def test_the_stage_tasks_are_nested_in_stage_order_with_three_sequences():
    skeleton = _skeleton()
    stages = _four_stages()
    schedule.write(skeleton, _works(stages), TIME, VARIANT_NAME)
    file = skeleton.file
    nested = _nested(file)
    assert [task.GlobalId for task in nested] == [global_id(stage.id) for stage in stages]
    assert [task.Name for task in nested] == ["Piers", "Deck", "Track", "Demolition"]
    assert [task.Identification for task in nested] == ["0", "1", "2", "3"]
    assert _sequences(file) == [
        ("Piers", "Deck", "FINISH_START"),
        ("Deck", "Track", "FINISH_START"),
        ("Track", "Demolition", "FINISH_START"),
    ]


def test_the_task_times_follow_the_stage_dates():
    skeleton = _skeleton()
    schedule.write(skeleton, _works(_four_stages()), TIME, VARIANT_NAME)
    nested = _nested(skeleton.file)
    assert nested[0].TaskTime is None
    assert nested[1].TaskTime.ScheduleStart == "2027-02-01T00:00:00"
    assert nested[1].TaskTime.ScheduleFinish is None
    track = nested[2].TaskTime
    assert track.ScheduleStart == "2027-03-01T00:00:00"
    assert track.ScheduleFinish == "2027-03-31T23:59:59"
    assert track.ScheduleDuration == "P31D"
    assert track.DurationType == "ELAPSEDTIME"
    assert nested[3].TaskTime.ScheduleDuration == "P10D"


def test_the_plan_spans_the_earliest_start_and_the_latest_end():
    skeleton = _skeleton()
    schedule.write(skeleton, _works(_four_stages()), TIME, VARIANT_NAME)
    plan = skeleton.file.by_type("IfcWorkPlan")[0]
    assert plan.StartTime == "2027-02-01T00:00:00"
    assert plan.FinishTime == "2027-04-10T23:59:59"


def test_a_plan_with_no_dated_stage_starts_on_the_header_date():
    skeleton = _skeleton()
    undated = (StageInfo(STAGE_IDS[0], "Piers", 0, None, None, ""),)
    schedule.write(skeleton, _works(undated), TIME, VARIANT_NAME)
    plan = skeleton.file.by_type("IfcWorkPlan")[0]
    assert plan.StartTime == "2026-12-15T00:00:00"
    assert plan.FinishTime is None


def test_the_written_schedule_passes_the_schema_and_the_structural_rules(tmp_path):
    skeleton = _skeleton()
    schedule.write(skeleton, _works(_four_stages()), TIME, VARIANT_NAME)
    report = validate(_save(skeleton.file, tmp_path))
    assert [(finding.key, finding.message) for finding in report.findings] == []


def test_reordering_changes_the_nesting_and_the_sequences_but_no_task_gid():
    stages = _four_stages()
    first = _skeleton()
    schedule.write(first, _works(stages), TIME, VARIANT_NAME)
    order = (stages[2], stages[0], stages[3], stages[1])
    reordered = tuple(
        StageInfo(stage.id, stage.name, index, stage.planned_start, stage.planned_end, stage.note)
        for index, stage in enumerate(order)
    )
    second = _skeleton()
    schedule.write(second, _works(reordered), TIME, VARIANT_NAME)
    assert [task.Name for task in _nested(second.file)] == ["Track", "Piers", "Demolition", "Deck"]
    assert _sequences(second.file) == [
        ("Track", "Piers", "FINISH_START"),
        ("Piers", "Demolition", "FINISH_START"),
        ("Demolition", "Deck", "FINISH_START"),
    ]
    before = {task.Name: task.GlobalId for task in _nested(first.file)}
    after = {task.Name: task.GlobalId for task in _nested(second.file)}
    assert before == after


def test_the_sequence_follows_the_order_not_the_id():
    """Mutant: the sequence is built in the order of the stage ids. These ids sort against the stage
    orders."""
    stages = (
        StageInfo(STAGE_IDS[3], "Late id, first", 0, None, None, ""),
        StageInfo(STAGE_IDS[0], "Early id, second", 1, None, None, ""),
        StageInfo(STAGE_IDS[2], "Middle id, third", 2, None, None, ""),
    )
    skeleton = _skeleton()
    schedule.write(skeleton, _works(stages), TIME, VARIANT_NAME)
    assert [(a, b) for a, b, _kind in _sequences(skeleton.file)] == [
        ("Late id, first", "Early id, second"),
        ("Early id, second", "Middle id, third"),
    ]


def test_a_finish_is_never_the_planned_start():
    """Mutant: `ScheduleFinish` is taken from the planned start."""
    skeleton = _skeleton()
    schedule.write(skeleton, _works(_four_stages()), TIME, VARIANT_NAME)
    track = _nested(skeleton.file)[2].TaskTime
    assert track.ScheduleFinish == "2027-03-31T23:59:59"
    assert track.ScheduleFinish != track.ScheduleStart


def test_each_element_of_a_staged_entity_is_assigned_to_its_task_and_no_other(tmp_path):
    skeleton = _skeleton()
    entities = [
        _entity(ENTITY_IDS[0], "new", STAGE_IDS[0]),
        _entity(ENTITY_IDS[1], "new", STAGE_IDS[0]),
        _entity(ENTITY_IDS[2], "existing", STAGE_IDS[1]),
        _entity(ENTITY_IDS[3], "new", None),
    ]
    _stand_ins(
        skeleton,
        [
            (ENTITY_IDS[0], STAGE_IDS[0]),
            (ENTITY_IDS[0], STAGE_IDS[0]),
            (ENTITY_IDS[1], STAGE_IDS[0]),
            (ENTITY_IDS[2], STAGE_IDS[1]),
            (ENTITY_IDS[3], None),
        ],
    )
    works = schedule.stage_works(skeleton.file, _four_stages(), entities)
    schedule.write(skeleton, works, TIME, VARIANT_NAME)
    assigned = _assigned_names(skeleton.file)
    assert assigned == {
        "Stand-in 0": ["Piers"],
        "Stand-in 1": ["Piers"],
        "Stand-in 2": ["Piers"],
        "Stand-in 3": ["Deck"],
    }
    assert "Stand-in 4" not in assigned


def test_a_spatial_part_and_an_alignment_are_never_assigned():
    skeleton = _skeleton()
    entities = [_entity(ENTITY_IDS[0], "new", STAGE_IDS[0])]
    works = schedule.stage_works(skeleton.file, _four_stages(), entities)
    schedule.write(skeleton, works, TIME, VARIANT_NAME)
    assert _assigned_names(skeleton.file) == {}


def test_a_stage_holding_only_elements_to_be_removed_is_a_demolition():
    """Mutant: a demolition-only stage typed CONSTRUCTION."""
    skeleton = _skeleton()
    entities = [
        _entity(ENTITY_IDS[0], "to_be_removed", STAGE_IDS[3]),
        _entity(ENTITY_IDS[1], "to_be_removed", STAGE_IDS[3]),
    ]
    _stand_ins(skeleton, [(ENTITY_IDS[0], STAGE_IDS[3]), (ENTITY_IDS[1], STAGE_IDS[3])])
    works = schedule.stage_works(skeleton.file, _four_stages(), entities)
    schedule.write(skeleton, works, TIME, VARIANT_NAME)
    types = {task.Name: task.PredefinedType for task in _nested(skeleton.file)}
    assert types == {
        "Piers": "CONSTRUCTION",
        "Deck": "CONSTRUCTION",
        "Track": "CONSTRUCTION",
        "Demolition": "DEMOLITION",
    }


def test_a_mixed_stage_is_a_construction():
    skeleton = _skeleton()
    entities = [
        _entity(ENTITY_IDS[0], "to_be_removed", STAGE_IDS[3]),
        _entity(ENTITY_IDS[1], "new", STAGE_IDS[3]),
    ]
    _stand_ins(skeleton, [(ENTITY_IDS[0], STAGE_IDS[3]), (ENTITY_IDS[1], STAGE_IDS[3])])
    works = schedule.stage_works(skeleton.file, _four_stages(), entities)
    schedule.write(skeleton, works, TIME, VARIANT_NAME)
    assert {task.Name: task.PredefinedType for task in _nested(skeleton.file)}["Demolition"] == "CONSTRUCTION"


def test_a_rule_finds_a_sequence_that_disagrees_with_the_nesting(tmp_path):
    skeleton = _skeleton()
    schedule.write(skeleton, _works(_four_stages()), TIME, VARIANT_NAME)
    file = skeleton.file
    for relation in list(file.by_type("IfcRelSequence")):
        file.remove(relation)
    tasks = _nested(file)
    file.create_entity(
        "IfcRelSequence",
        GlobalId=skeleton.gid("rel/sequence/swapped"),
        RelatingProcess=tasks[0],
        RelatedProcess=tasks[2],
        SequenceType="FINISH_START",
    )
    report = validate(_save(file, tmp_path))
    assert report.counts.get("ifc.schedule_order") == 1


def test_a_rule_finds_a_task_that_finishes_before_it_starts(tmp_path):
    skeleton = _skeleton()
    schedule.write(skeleton, _works(_four_stages()), TIME, VARIANT_NAME)
    _nested(skeleton.file)[2].TaskTime.ScheduleFinish = "2027-02-28T23:59:59"
    report = validate(_save(skeleton.file, tmp_path))
    assert report.counts.get("ifc.task_dates") == 1


def test_a_rule_finds_an_assignment_to_a_product_outside_the_structure(tmp_path):
    skeleton = _skeleton()
    schedule.write(skeleton, _works(_four_stages()), TIME, VARIANT_NAME)
    file = skeleton.file
    loose = file.create_entity("IfcBuildingElementProxy", GlobalId=skeleton.gid("loose"), Name="Loose")
    file.create_entity(
        "IfcRelAssignsToProcess",
        GlobalId=skeleton.gid("rel/process/loose"),
        RelatingProcess=_nested(file)[0],
        RelatedObjects=[loose],
    )
    report = validate(_save(file, tmp_path))
    assert report.counts.get("ifc.task_foreign_element") == 1


async def test_the_kralupy_export_has_one_plan_and_four_stage_tasks(tmp_path):
    wire = Wire()
    await _kralupy(wire)
    stage_ids = []
    for name, params in (
        ("Piers", {}),
        ("Deck", {"planned_start": "2027-02-01"}),
        ("Track", {"planned_start": "2027-03-01", "planned_end": "2027-03-31"}),
        ("Demolition", {"planned_end": "2027-04-10"}),
    ):
        stage_ids.append((await wire.ok("stage.create", {"name": name, **params}))["id"])
    out = tmp_path / "out" / "schedule.ifc"
    out.parent.mkdir()
    await wire.ok("ifc.export", {"path": str(out), "options": {"time": TIME}})
    file = _open(out)
    assert len(file.by_type("IfcWorkPlan")) == 1
    nested = [
        list(rel.RelatedObjects) for rel in file.by_type("IfcRelNests") if rel.RelatingObject.is_a("IfcTask")
    ]
    assert len(nested) == 1
    assert [task.GlobalId for task in nested[0]] == [global_id(stage_id) for stage_id in stage_ids]
    assert len(file.by_type("IfcRelSequence")) == 3
    report = await wire.ok("ifc.validate", {"path": str(out)})
    assert report["findings"] == []


async def test_reorder_and_a_second_variant_keep_the_stage_task_gids(tmp_path):
    wire = Wire()
    await _kralupy(wire)
    ids = [(await wire.ok("stage.create", {"name": name}))["id"] for name in ("Piers", "Deck", "Track")]
    first = tmp_path / "out" / "first.ifc"
    first.parent.mkdir()
    await wire.ok("ifc.export", {"path": str(first), "options": {"time": TIME}})
    await wire.ok("stage.reorder", {"ids": [ids[2], ids[0], ids[1]]})
    second = tmp_path / "out" / "second.ifc"
    await wire.ok("ifc.export", {"path": str(second), "options": {"time": TIME}})
    file = _open(second)
    nested = [
        list(rel.RelatedObjects) for rel in file.by_type("IfcRelNests") if rel.RelatingObject.is_a("IfcTask")
    ][0]
    assert [task.Name for task in nested] == ["Track", "Piers", "Deck"]
    assert [task.GlobalId for task in nested] == [global_id(i) for i in (ids[2], ids[0], ids[1])]
    variant = (await wire.ok("variant.create", {"name": "Option B"}))["id"]
    third = tmp_path / "out" / "variant.ifc"
    await wire.ok("ifc.export", {"path": str(third), "variant": variant, "options": {"time": TIME}})
    written = _open(third)
    assert {task.GlobalId for task in written.by_type("IfcTask") if task.Name != "Option B"} == {
        global_id(i) for i in ids
    }


async def test_a_non_positive_terrain_buffer_is_refused_with_its_key(tmp_path):
    wire = Wire()
    await _kralupy(wire)
    code, key = await _error_key(
        wire,
        "ifc.export",
        {"path": str(tmp_path / "x.ifc"), "options": {"terrain_buffer_m": 0}},
    )
    assert (code, key) == ("E_BAD_PARAMS", "ifc.bad_option")


def test_the_export_options_refuse_a_buffer_out_of_range():
    with pytest.raises(MessageError):
        ExportOptions(terrain_buffer_m=0.0)
    with pytest.raises(MessageError):
        ExportOptions(terrain_buffer_m=5001.0)
    assert ExportOptions(terrain_buffer_m=50.0).terrain_buffer_m == 50.0


async def test_on_the_t224_fixture_every_element_of_a_staged_entity_is_assigned_once(tmp_path):
    """Acceptance 2 on the T-224 fixture: with stages set on the designs, every element product of a staged
    entity is assigned exactly once. A built or kept element is the output of its task
    (IfcRelAssignsToProduct);
    a removed element is an input of its task (IfcRelAssignsToProcess). A stage holding only removed objects
    is
    typed DEMOLITION. Waits for T-224 A's element module."""
    pytest.importorskip("coypu_io_ifc.elements_track", reason="T-224 A")
    wire = Wire()
    await _kralupy(wire)
    rows = [row.id for row in wire.project.design.values()]
    build = (await wire.ok("stage.create", {"name": "Build"}))["id"]
    strip = (await wire.ok("stage.create", {"name": "Strip"}))["id"]
    await wire.ok("entity.set_stage", {"ids": rows[:2], "stage_id": build})
    await wire.ok("entity.set_stage", {"ids": rows[2:], "stage_id": strip})
    await wire.ok("entity.set_status", {"ids": rows[2:], "status": "to_be_removed"})
    out = tmp_path / "out" / "t224.ifc"
    out.parent.mkdir()
    await wire.ok("ifc.export", {"path": str(out), "options": {"time": TIME}})
    file = _open(out)
    staged = {row: stage for row, stage in zip(rows, (build, build, strip, strip), strict=False)}
    removed = set(rows[2:])
    output_of: dict[int, int] = {}
    for relation in file.by_type("IfcRelAssignsToProduct"):
        output_of[relation.RelatingProduct.id()] = output_of.get(relation.RelatingProduct.id(), 0) + 1
    input_of: dict[int, int] = {}
    for relation in file.by_type("IfcRelAssignsToProcess"):
        for element in relation.RelatedObjects:
            input_of[element.id()] = input_of.get(element.id(), 0) + 1
    for element in file.by_type("IfcElement"):
        entity = schedule.entity_of_element(element)
        if entity is None or entity not in staged:
            assert element.id() not in output_of and element.id() not in input_of
        elif entity in removed:
            assert output_of.get(element.id(), 0) == 0
            assert input_of.get(element.id(), 0) == 1
        else:
            assert output_of.get(element.id(), 0) == 1
            assert input_of.get(element.id(), 0) == 0
    types = {task.GlobalId: task.PredefinedType for task in file.by_type("IfcTask")}
    assert types[global_id(strip)] == "DEMOLITION"
    assert types[global_id(build)] == "CONSTRUCTION"


async def test_the_schedule_adds_at_most_one_second_to_the_kralupy_export(tmp_path):
    """Budget (acceptance 6): the work schedule adds at most 1 s to the Kralupy export. The export with
    four stages and the same export with none are timed, and the difference of their medians is judged."""
    wire = Wire()
    await _kralupy(wire)
    for name in ("Piers", "Deck", "Track", "Demolition"):
        await wire.ok("stage.create", {"name": name})
    staged = snapshot_of(wire.project, None)
    bare = replace(staged, stage_infos=())
    out = tmp_path / "out"
    out.mkdir()

    def timed(view, name: str) -> float:
        started = time.perf_counter()
        export(view, out / name, ExportOptions(time=TIME, overwrite=True), CancelToken())
        return (time.perf_counter() - started) * 1000.0

    with_stages: list[float] = []
    without: list[float] = []
    with measuring():
        for number in range(3):
            without.append(timed(bare, f"bare{number}.ifc"))
            with_stages.append(timed(staged, f"staged{number}.ifc"))
    added = statistics.median(with_stages) - statistics.median(without)
    print(f"budget the schedule's addition: {added:.2f} ms")
    assert added < SCHEDULE_BUDGET_MS * timing_scale()


def test_an_element_of_another_variant_is_not_assigned():
    """Mutant: an element whose entity is not in the exported variant is assigned to the first stage.
    The stand-in carries an entity id that the variant does not hold."""
    skeleton = _skeleton()
    entities = [_entity(ENTITY_IDS[0], "new", STAGE_IDS[0])]
    _stand_ins(skeleton, [(ENTITY_IDS[0], STAGE_IDS[0]), (ENTITY_IDS[4], STAGE_IDS[0])])
    works = schedule.stage_works(skeleton.file, _four_stages(), entities)
    schedule.write(skeleton, works, TIME, VARIANT_NAME)
    assigned = _assigned_names(skeleton.file)
    assert assigned == {"Stand-in 0": ["Piers"]}


def test_an_output_element_has_one_product_relation_naming_its_stage_task():
    """An element the stage builds or keeps is an output: exactly one IfcRelAssignsToProduct, whose
    RelatedObjects is its own stage's task, and no process relation."""
    skeleton = _skeleton()
    entities = [_entity(ENTITY_IDS[0], "new", STAGE_IDS[0]), _entity(ENTITY_IDS[1], "existing", STAGE_IDS[1])]
    _stand_ins(skeleton, [(ENTITY_IDS[0], STAGE_IDS[0]), (ENTITY_IDS[1], STAGE_IDS[1])])
    works = schedule.stage_works(skeleton.file, _four_stages(), entities)
    schedule.write(skeleton, works, TIME, VARIANT_NAME)
    file = skeleton.file
    tasks = {task.Name: task for task in _nested(file)}
    products = file.by_type("IfcRelAssignsToProduct")
    assert not file.by_type("IfcRelAssignsToProcess")
    for name, stage in (("Stand-in 0", "Piers"), ("Stand-in 1", "Deck")):
        element = next(e for e in file.by_type("IfcElement") if e.Name == name)
        owned = [rel for rel in products if rel.RelatingProduct == element]
        assert len(owned) == 1
        assert len(owned[0].RelatedObjects) == 1
        assert owned[0].RelatedObjects[0] == tasks[stage]


def test_a_removed_element_is_an_input_of_its_task_and_of_no_output():
    """A removed element is in its task's IfcRelAssignsToProcess and in no IfcRelAssignsToProduct; the built
    element of the same stage is the output of that task."""
    skeleton = _skeleton()
    entities = [
        _entity(ENTITY_IDS[0], "to_be_removed", STAGE_IDS[3]),
        _entity(ENTITY_IDS[1], "new", STAGE_IDS[3]),
    ]
    _stand_ins(skeleton, [(ENTITY_IDS[0], STAGE_IDS[3]), (ENTITY_IDS[1], STAGE_IDS[3])])
    works = schedule.stage_works(skeleton.file, _four_stages(), entities)
    schedule.write(skeleton, works, TIME, VARIANT_NAME)
    file = skeleton.file
    demolition = _nested(file)[3]
    removed = next(e for e in file.by_type("IfcElement") if e.Name == "Stand-in 0")
    built = next(e for e in file.by_type("IfcElement") if e.Name == "Stand-in 1")
    inputs = file.by_type("IfcRelAssignsToProcess")
    assert len(inputs) == 1
    assert inputs[0].RelatingProcess == demolition
    assert len(inputs[0].RelatedObjects) == 1
    assert inputs[0].RelatedObjects[0] == removed
    outputs = file.by_type("IfcRelAssignsToProduct")
    assert len(outputs) == 1
    assert outputs[0].RelatingProduct == built
    assert outputs[0].RelatedObjects[0] == demolition
    assert all(rel.RelatingProduct != removed for rel in outputs)


def test_a_rule_finds_an_output_assignment_to_a_product_outside_the_structure(tmp_path):
    skeleton = _skeleton()
    schedule.write(skeleton, _works(_four_stages()), TIME, VARIANT_NAME)
    file = skeleton.file
    loose = file.create_entity("IfcBuildingElementProxy", GlobalId=skeleton.gid("loose-output"), Name="Loose")
    file.create_entity(
        "IfcRelAssignsToProduct",
        GlobalId=skeleton.gid("rel/output/loose"),
        RelatingProduct=loose,
        RelatedObjects=[_nested(file)[0]],
    )
    report = validate(_save(file, tmp_path))
    assert report.counts.get("ifc.task_foreign_element") == 1

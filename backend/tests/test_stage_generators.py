"""T-265 contract 2: a generator's stage reaches the objects it makes.

- `entity.set_stage` on a generator stages its 12 objects with it: `stage.list` counts them and the staged
  quantities group their records under the generator's stage. One undo restores both.
- A run of the generator gives the objects it makes then the generator's stage, and keeps the stage of the
  objects it keeps: a mast staged on its own keeps its own.
"""

from __future__ import annotations

from typing import Any

from fixtures.synthetic.placement import bend_session, ok

COUNT = 12
SPACING_M = 50.0
S_FROM = 100.0


def _array(design_id: str, s_to: float) -> dict[str, Any]:
    spec = {"kind": "array", "alignment": design_id, "s_from": S_FROM, "s_to": s_to, "spacing": SPACING_M}
    return {"kind": "array", "ref": "signal_post", "spec": spec, "name": "Masts"}


async def _staged_project() -> tuple[Any, str, str, dict[str, str]]:
    session, design_id = await bend_session()
    stages = {}
    for name in ("Stage 1", "Stage 2"):
        stages[name] = (await ok(session, "stage.create", {"name": name}))["id"]
    created = await ok(session, "generator.create", _array(design_id, S_FROM + (COUNT - 1) * SPACING_M))
    return session, design_id, created["generator_id"], stages


async def _outputs(session, generator_id: str) -> list[str]:
    objects = (await ok(session, "object.list"))["objects"]
    return sorted(item["id"] for item in objects if item["generator"] == generator_id)


async def _stage_of(session, entity_id: str) -> str | None:
    return (await ok(session, "entity.get", {"id": entity_id}))["stage_id"]


async def _counts(session) -> dict[str, int]:
    return {item["name"]: item["objects"] for item in (await ok(session, "stage.list"))["stages"]}


async def _record_stages(session, ids: list[str]) -> set[str | None]:
    await ok(session, "quantities.compute", {"job_id": "q-stage"})
    result = await ok(session, "quantities.get", {"group_by": ["stage"], "include_records": True})
    wanted = set(ids)
    stages = {record["stage_id"] for record in result["records"] if record["entity_id"] in wanted}
    assert {record["entity_id"] for record in result["records"] if record["entity_id"] in wanted} == wanted
    return stages


async def test_a_generator_staged_puts_its_objects_in_its_stage_and_one_undo_takes_them_out():
    session, _design_id, generator_id, stages = await _staged_project()
    masts = await _outputs(session, generator_id)
    assert len(masts) == COUNT
    await ok(session, "entity.set_stage", {"ids": [generator_id], "stage_id": stages["Stage 2"]})
    assert {await _stage_of(session, mast) for mast in masts} == {stages["Stage 2"]}
    assert await _counts(session) == {"Stage 1": 0, "Stage 2": COUNT + 1}
    assert await _record_stages(session, masts) == {stages["Stage 2"]}

    await ok(session, "history.undo")
    assert {await _stage_of(session, mast) for mast in masts} == {None}
    assert await _stage_of(session, generator_id) is None
    assert await _counts(session) == {"Stage 1": 0, "Stage 2": 0}
    assert await _record_stages(session, masts) == {None}


async def test_a_run_stages_its_new_objects_and_a_mast_staged_on_its_own_keeps_its_stage():
    session, design_id, generator_id, stages = await _staged_project()
    await ok(session, "entity.set_stage", {"ids": [generator_id], "stage_id": stages["Stage 2"]})
    first, *others = await _outputs(session, generator_id)
    await ok(session, "entity.set_stage", {"ids": [first], "stage_id": stages["Stage 1"]})
    longer = _array(design_id, S_FROM + (COUNT + 1) * SPACING_M)["spec"]
    await ok(session, "generator.set", {"id": generator_id, "spec": longer})
    masts = await _outputs(session, generator_id)
    assert len(masts) == COUNT + 2 and first in masts
    assert await _stage_of(session, first) == stages["Stage 1"]
    assert {await _stage_of(session, mast) for mast in masts if mast != first} == {stages["Stage 2"]}
    assert set(others) < set(masts)
    assert await _record_stages(session, [first]) == {stages["Stage 1"]}

    # staged again, the generator's stage reaches every object, the one staged on its own too
    await ok(session, "entity.set_stage", {"ids": [generator_id], "stage_id": stages["Stage 1"]})
    assert {await _stage_of(session, mast) for mast in masts} == {stages["Stage 1"]}

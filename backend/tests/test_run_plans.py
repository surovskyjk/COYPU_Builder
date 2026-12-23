"""T-295, criterion 1: the service plans through the feature map. A plan undoes and redoes byte for byte and
survives a save and a reopen; its spec refuses with keys; a service finds its run again after a new compute,
and a plan command leaves the computed runs current. A new variant copies its plans onto its own designs.
`run_plan.tracks` puts a derived track beside its reference where the kernel projects it.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from coypu_design.run_plan import MAX_SERVICES, MAX_TRAINS, PALETTE, plan_data, plan_of
from coypu_document.design_tables import copy_id
from coypu_kernel.lrs import frames
from coypu_kernel.messages import MessageError
from coypu_protocol.messages import METHODS
from coypu_server import placement_scene
from coypu_server.session import ComputedRuns
from fixtures.synthetic.placement import kralupy
from test_document_edits import Wire
from test_kinematics_compute import _synthetic_wire

METHODS_OF_PLANS = {
    "run_plan.set": True,
    "run_plan.remove": True,
    "run_plan.list": False,
    "run_plan.tracks": False,
}


async def _wire(tmp_path) -> tuple[Wire, str, list[str]]:
    """The Kralupy project with a derived design, and the ids of its imported runs."""
    session, design_id = await kralupy(tmp_path / "plans.coypub")
    wire = Wire(session.project)
    return wire, design_id, [run["run_id"] for run in (await wire.ok("run.list"))["runs"]]


def _plan(*run_ids: str, name: str = "Peak hour", **fields: Any) -> dict[str, Any]:
    services = [{"run_id": run_id, "departure_s": 90.0 * index} for index, run_id in enumerate(run_ids)]
    return {"name": name, "services": services, **fields}


def _state(wire: Wire) -> dict:
    return dict(wire.project.design)


async def _undone(wire: Wire, method: str, params: dict[str, Any]) -> dict:
    before = _state(wire)
    reply = await wire.ok(method, params)
    assert reply["revision"] == wire.project.revision
    after = _state(wire)
    assert after != before, f"{method} changed nothing"
    await wire.ok("history.undo")
    assert _state(wire) == before, f"undo of {method} did not restore the rows"
    await wire.ok("history.redo")
    assert _state(wire) == after, f"redo of {method} did not restore its result"
    return reply


async def _refusal(wire: Wire, method: str, params: dict[str, Any]):
    reply, _blobs, _events = await wire.call(method, params)
    assert reply.type == "err", reply
    return reply.error


async def _plans(wire: Wire) -> list[dict[str, Any]]:
    return (await wire.ok("run_plan.list"))["plans"]


def test_the_commands_change_the_document_and_the_reads_do_not():
    specs = {spec.name: spec.mutates for spec in METHODS if spec.name.startswith("run_plan.")}
    assert specs == METHODS_OF_PLANS


async def test_each_command_undoes_and_redoes_byte_for_byte(tmp_path):
    wire, _design, runs = await _wire(tmp_path)
    created = await _undone(wire, "run_plan.set", {"plan": _plan(runs[0], runs[0])})
    renamed = _plan(runs[0], name="Evening", headway_s=300.0)
    renamed["services"][0] |= {"repeat_s": 600.0, "trains": 4, "colour": "#AA5500", "name": "Local"}
    assert (await _undone(wire, "run_plan.set", {"id": created["id"], "plan": renamed}))["id"] == created[
        "id"
    ]
    (entry,) = await _plans(wire)
    assert entry["plan"]["name"] == "Evening" and entry["plan"]["headway_s"] == 300.0
    (service,) = entry["plan"]["services"]
    assert service == renamed["services"][0] | {"colour": "#aa5500"}
    revision = wire.project.revision
    await wire.ok("run_plan.set", {"id": created["id"], "plan": renamed})
    assert wire.project.revision == revision, "the same plan again makes no history entry"
    await _undone(wire, "run_plan.remove", {"id": created["id"]})
    assert await _plans(wire) == []
    labels = [entry["label"] for entry in (await wire.ok("history.list", {}))["entries"]]
    assert "Set the service plan 'Evening'" in labels and "Delete a service plan" in labels


async def test_a_plan_survives_a_save_and_a_reopen(tmp_path):
    wire, _design, runs = await _wire(tmp_path)
    await wire.ok("run_plan.set", {"plan": _plan(runs[0], runs[-1], name="Příměstské vlaky")})
    before, rows = await _plans(wire), _state(wire)
    assert [service["colour"] for service in before[0]["plan"]["services"]] == list(PALETTE[:2])
    path = str(tmp_path / "reopened.coypub")
    await wire.ok("project.save", {"path": path})
    await wire.ok("project.open", {"path": path})
    assert await _plans(wire) == before
    assert before[0]["runs"][0]["run_id"] == runs[0] and before[0]["runs"][0]["duration_s"] > 0.0
    assert _state(wire) == rows


async def test_the_refusals_name_their_keys(tmp_path):
    wire, _design, runs = await _wire(tmp_path)
    good = _plan(runs[0])
    service = good["services"][0]

    def with_service(**fields: Any) -> dict[str, Any]:
        return good | {"services": [service | fields]}

    cases = [
        (good | {"name": "  "}, "run_plan.no_name"),
        (good | {"name": "two\nlines"}, "run_plan.bad_line"),
        (good | {"services": []}, "run_plan.bad_services"),
        (good | {"services": [service] * (MAX_SERVICES + 1)}, "run_plan.bad_services"),
        (good | {"headway_s": -1.0}, "run_plan.out_of_range"),
        (with_service(departure_s=-1.0), "run_plan.out_of_range"),
        (with_service(trains=2), "run_plan.no_repeat"),
        (with_service(trains=0), "run_plan.bad_trains"),
        (with_service(trains=MAX_TRAINS + 1, repeat_s=60.0), "run_plan.bad_trains"),
        (with_service(trains=2, repeat_s=0.0), "run_plan.out_of_range"),
        (with_service(colour="red"), "run_plan.bad_colour"),
        (with_service(run_id="no-such-run"), "run_plan.unknown_run"),
    ]
    before = _state(wire)
    for plan, key in cases:
        assert (await _refusal(wire, "run_plan.set", {"plan": plan})).key == key, plan
    many = [service | {"trains": MAX_TRAINS // 2, "repeat_s": 60.0}] * 3
    assert (
        await _refusal(wire, "run_plan.set", {"plan": good | {"services": many}})
    ).key == "run_plan.bad_trains"
    for method, params in (
        ("run_plan.set", {"id": "gone", "plan": good}),
        ("run_plan.remove", {"id": "gone"}),
        ("run_plan.tracks", {"id": "gone"}),
    ):
        assert (await _refusal(wire, method, params)).key == "run_plan.unknown"
    assert _state(wire) == before


def test_the_spec_reads_its_own_data_back_and_refuses_a_number_that_is_not_one():
    run = {"run_id": "r", "alignment_id": "a", "trainset_id": "t", "direction": -1, "tier": "I100"}
    plan = plan_of(
        {"name": "One", "services": [{"run": run, "repeat_s": 30.0, "trains": 3, "departure_s": 5.0}]}
    )
    assert plan_of(plan_data(plan)) == plan
    assert plan.services[0].departures() == (5.0, 35.0, 65.0)
    with pytest.raises(MessageError) as refused:
        plan_of({"name": "One", "services": [{"run": run, "departure_s": float("nan")}]})
    assert refused.value.key == "run_plan.not_number"
    with pytest.raises(MessageError) as refused:
        plan_of({"name": "One", "services": [{"run": run | {"direction": 0}}]})
    assert refused.value.key == "run_plan.not_record"


async def test_computed_runs_stay_current_and_are_found_again_after_an_edit(tmp_path):
    wire, alignment_id, trainsets = await _synthetic_wire(tmp_path)
    ask = {"alignment_id": alignment_id, "vehicle_ids": trainsets[:1]}
    first = (await wire.ok("kinematics.compute", ask))["runs"]
    by_direction = {run["direction"]: run["run_id"] for run in first}
    plan_id = (await wire.ok("run_plan.set", {"plan": _plan(by_direction[1], by_direction[-1])}))["id"]
    assert not any(run["stale"] for run in (await wire.ok("run.list"))["runs"]), "a plan changes no input"
    await wire.ok("history.undo")
    assert not any(run["stale"] for run in (await wire.ok("run.list"))["runs"])
    await wire.ok("history.redo")
    (entry,) = await _plans(wire)
    assert [run["run_id"] for run in entry["runs"]] == [by_direction[1], by_direction[-1]]
    assert [run["stale"] for run in entry["runs"]] == [False, False]
    assert entry["runs"][0]["duration_s"] == pytest.approx(first[0]["duration_s"])

    await wire.ok("alignment.update", {"alignment_id": alignment_id, "name": "renamed"})
    (entry,) = await _plans(wire)
    assert [run["stale"] for run in entry["runs"]] == [True, True]
    # the same vehicle beside another one is another compute, so its runs have other ids
    ask["vehicle_ids"] = trainsets
    again = {
        run["direction"]: run["run_id"]
        for run in (await wire.ok("kinematics.compute", ask))["runs"]
        if run["trainset_id"] == trainsets[0]
    }
    assert again[1] != by_direction[1]
    (entry,) = await _plans(wire)
    assert [run["run_id"] for run in entry["runs"]] == [again[1], again[-1]]
    assert [run["stale"] for run in entry["runs"]] == [False, False]

    # as after a reopen: the runs are gone, and the plan is still there and can still be changed
    wire.project.computed = ComputedRuns()
    (entry,) = await _plans(wire)
    assert [run["run_id"] for run in entry["runs"]] == [None, None]
    await wire.ok("run_plan.set", {"id": plan_id, "plan": entry["plan"] | {"name": "Renamed"}})
    refused = await _refusal(wire, "run_plan.set", {"plan": entry["plan"]})
    assert refused.key == "run_plan.unknown_run", "a new plan needs runs that are there"


async def test_a_new_variant_copies_its_plans_onto_its_own_designs(tmp_path):
    wire, design_id, runs = await _wire(tmp_path)
    await wire.ok("kinematics.compute", {"alignment_id": design_id, "tiers": ["I100"], "directions": [1]})
    computed = [run for run in (await wire.ok("run.list"))["runs"] if run["origin"] == "computed"]
    plan_id = (await wire.ok("run_plan.set", {"plan": _plan(computed[0]["run_id"], runs[0])}))["id"]
    source = (await wire.ok("variant.list"))["active"]
    copy = (await wire.ok("variant.create", {"name": "Copy"}))["id"]
    await wire.ok("variant.activate", {"id": copy})
    (entry,) = await _plans(wire)
    assert entry["id"] == copy_id(copy, plan_id)
    imported = (await wire.ok("project.get"))["alignments"][0]["alignment_id"]
    assert [run["alignment_id"] for run in entry["runs"]] == [copy_id(copy, design_id), imported]
    assert [run["run_id"] for run in entry["runs"]] == [None, runs[0]]
    assert (await _refusal(wire, "run_plan.remove", {"id": plan_id})).key == "run_plan.unknown"
    await wire.ok("run_plan.remove", {"id": entry["id"]})
    compared = await wire.ok("variant.compare", {"a": source, "b": copy})
    assert (compared["changed"], compared["added"], compared["removed"]) == (0, 0, 0)


async def test_the_tracks_of_a_diagram_lie_beside_their_reference(tmp_path):
    wire, design_id, _runs = await _wire(tmp_path)
    ask = {"alignment_id": design_id, "tiers": ["I100"], "directions": [1]}
    parallel = {"reference_id": design_id, "side": 1, "rule": {"d": 4.0}}
    whole = (await wire.ok("design.add_parallel", parallel))["design_id"]
    run_id = (await wire.ok("kinematics.compute", ask | {"alignment_id": whole}))["runs"][0]["run_id"]
    plan_id = (await wire.ok("run_plan.set", {"plan": _plan(run_id)}))["id"]
    (diagram,) = (await wire.ok("run_plan.tracks", {"id": plan_id}))["diagrams"]
    assert diagram["root_id"] == design_id, "a derived track's run is drawn over its reference"
    assert [track["alignment_id"] for track in diagram["tracks"]] == [design_id, whole]
    root = placement_scene.alignment_of(wire.project, design_id)
    track = placement_scene.alignment_of(wire.project, whole)
    assert diagram["tracks"][0]["stations"] == [root.station_start, root.station_end]
    stations = np.array(diagram["tracks"][1]["stations"])
    beside = np.array(diagram["tracks"][1]["root_stations"])
    assert np.all(np.diff(stations) > 0.0) and np.all(np.diff(beside) >= 0.0)
    picked = slice(None, None, 40)
    here, there = frames(track, stations[picked]), frames(root, beside[picked])
    away = (here.origin - there.origin)[:, :2]
    along = np.sum(away * there.tangent[:, :2], axis=1)
    assert np.max(np.abs(along[1:-1])) < 0.01, "the reference's station is the foot of the perpendicular"
    assert np.min(np.hypot(*away.T)) > 3.9


async def test_an_imported_alignment_has_a_diagram_of_its_own(tmp_path):
    wire, _design, runs = await _wire(tmp_path)
    plan_id = (await wire.ok("run_plan.set", {"plan": _plan(runs[0], runs[0])}))["id"]
    (diagram,) = (await wire.ok("run_plan.tracks", {"id": plan_id}))["diagrams"]
    alignment_id = (await wire.ok("project.get"))["alignments"][0]["alignment_id"]
    assert (diagram["root_id"], len(diagram["tracks"])) == (alignment_id, 1)

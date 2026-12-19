"""T-235 Part B (contracts 5, 6 and 7; criterion 8): the camera path commands and reads, through the feature
map, on the Kralupy project with a derived design.

Each command undoes and redoes byte for byte and survives a save and a reopen; a new variant copies its paths;
`variant.compare` leaves them out; a path whose alignment was deleted is listed, and its bake is refused with
`camera_path.missing_source`.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from coypu_document.design_tables import copy_id
from fixtures.synthetic.placement import kralupy
from test_document_edits import Wire


async def _wire(tmp_path) -> tuple[Wire, str, str]:
    session, design_id = await kralupy(tmp_path / "paths.coypub")
    wire = Wire(session.project)
    alignment_id = (await wire.ok("project.get"))["alignments"][0]["alignment_id"]
    return wire, design_id, alignment_id


def _keyframes(name: str = "Fly-over") -> dict[str, Any]:
    return {
        "name": name,
        "kind": "keyframes",
        "keyframes": [
            {"t": 0.0, "position": [-732990.0, -1024790.0, 260.0], "heading_deg": 30.0},
            {"t": 4.0, "position": [-732800.0, -1024600.0, 280.0], "heading_deg": 60.0, "roll_deg": 5.0},
            {
                "t": 10.0,
                "position": [-732500.0, -1024400.0, 300.0],
                "look_at": [-732000.0, -1024000.0, 200.0],
            },
        ],
    }


def _along(alignment_id: str, name: str = "Ride") -> dict[str, Any]:
    return {
        "name": name,
        "kind": "along_track",
        "along_track": {"alignment_id": alignment_id, "s_from": 1000.0, "s_to": 1600.0, "speed_mps": 20.0},
    }


def _state(wire: Wire) -> dict:
    return dict(wire.project.design)


async def _undone(wire: Wire, method: str, params: dict[str, Any]) -> dict:
    before = _state(wire)
    reply = await wire.ok(method, params)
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


async def test_each_command_undoes_and_redoes_byte_for_byte(tmp_path):
    wire, design_id, _alignment = await _wire(tmp_path)
    created = await _undone(wire, "camera_path.create", {"spec": _keyframes()})
    assert set(created) == {"id", "revision"}
    path_id = created["id"]
    await _undone(wire, "camera_path.set", {"id": path_id, "spec": _keyframes("Renamed")})
    await _undone(wire, "camera_path.create", {"spec": _along(design_id)})
    await _undone(wire, "camera_path.delete", {"id": path_id})
    history = await wire.ok("history.list", {})
    assert "Add a camera path 'Fly-over'" in [entry["label"] for entry in history["entries"]]


async def test_a_create_names_its_revision_and_a_set_with_the_same_spec_writes_no_entry(tmp_path):
    wire, _design, _alignment = await _wire(tmp_path)
    created = await wire.ok("camera_path.create", {"spec": _keyframes()})
    path_id = created["id"]
    revision = wire.project.revision
    assert created["revision"] == revision  # the revision the command made
    await wire.ok("camera_path.set", {"id": path_id, "spec": _keyframes()})
    assert wire.project.revision == revision


async def test_the_list_names_each_path_with_its_kind_duration_and_spec(tmp_path):
    wire, design_id, alignment_id = await _wire(tmp_path)
    await wire.ok("camera_path.create", {"spec": _keyframes("B")})
    await wire.ok("camera_path.create", {"spec": _along(alignment_id, "A")})
    listing = await wire.ok("camera_path.list")
    assert [(item["name"], item["kind"]) for item in listing["paths"]] == [
        ("A", "along_track"),
        ("B", "keyframes"),
    ]
    assert listing["paths"][0]["duration_s"] == pytest.approx(30.0)
    assert listing["paths"][1]["duration_s"] == pytest.approx(10.0)
    assert listing["paths"][0]["spec"]["along_track"]["alignment_id"] == alignment_id
    assert listing["paths"][1]["spec"]["keyframes"][2]["look_at"] == [-732000.0, -1024000.0, 200.0]


async def test_the_bake_returns_its_table_as_contract_7_says(tmp_path):
    wire, _design, alignment_id = await _wire(tmp_path)
    path_id = (await wire.ok("camera_path.create", {"spec": _along(alignment_id)}))["id"]
    reply, blobs, _events = await wire.call("camera_path.bake", {"id": path_id, "fps": 25})
    assert reply.type == "res", reply.error
    result = reply.result
    assert result == {
        "id": path_id,
        "revision": wire.project.revision,
        "fps": 25,
        "frame_count": 751,
        "duration_s": pytest.approx(30.0),
    }
    assert blobs["position"].dtype == np.dtype("<f8") and blobs["position"].shape == (751, 3)
    assert blobs["rotation"].dtype == np.dtype("<f4") and blobs["rotation"].shape == (751, 4)
    assert blobs["fov_deg"].dtype == np.dtype("<f4") and blobs["fov_deg"].shape == (751,)
    assert np.allclose(np.linalg.norm(blobs["rotation"], axis=1), 1.0, atol=1e-6)
    error = await _refusal(wire, "camera_path.bake", {"id": path_id, "fps": 29})
    assert error.key == "camera_path.bad_fps"


async def test_a_path_that_follows_an_imported_run_bakes_along_it(tmp_path):
    wire, _design, _alignment = await _wire(tmp_path)
    runs = (await wire.ok("run.list"))["runs"]
    run = next(item for item in runs if item["trainset_id"] and item["alignment_id"])
    spec = {
        "name": "Cab",
        "kind": "follow_run",
        "follow_run": {"run_id": run["run_id"], "t_from": 60.0, "t_to": 70.0},
    }
    path_id = (await wire.ok("camera_path.create", {"spec": spec}))["id"]
    reply, blobs, _events = await wire.call("camera_path.bake", {"id": path_id, "fps": 30})
    assert reply.type == "res", reply.error
    assert reply.result["frame_count"] == 301
    steps = np.linalg.norm(np.diff(blobs["position"], axis=0), axis=1)
    assert np.all(steps < 2.0)  # the cab moves smoothly with the train
    chase = {**spec, "name": "Chase", "follow_run": {**spec["follow_run"], "view": "chase"}}
    chase_id = (await wire.ok("camera_path.create", {"spec": chase}))["id"]
    assert (await wire.ok("camera_path.bake", {"id": chase_id, "fps": 24}))["frame_count"] == 241


async def test_the_paths_survive_a_save_and_a_reopen(tmp_path):
    wire, design_id, alignment_id = await _wire(tmp_path)
    ids = [
        (await wire.ok("camera_path.create", {"spec": _keyframes()}))["id"],
        (await wire.ok("camera_path.create", {"spec": _along(design_id, "On the design")}))["id"],
        (await wire.ok("camera_path.create", {"spec": _along(alignment_id, "On the alignment")}))["id"],
    ]
    before = await wire.ok("camera_path.list")
    rows = {path_id: wire.project.design[path_id] for path_id in ids}
    tables = [(await wire.call("camera_path.bake", {"id": path_id, "fps": 30}))[1] for path_id in ids]
    path = tmp_path / "reopened.coypub"
    await wire.ok("project.save", {"path": str(path)})
    await wire.ok("project.open", {"path": str(path)})
    assert await wire.ok("camera_path.list") == before
    assert {path_id: wire.project.design[path_id] for path_id in ids} == rows
    for path_id, table in zip(ids, tables, strict=True):
        _reply, again, _events = await wire.call("camera_path.bake", {"id": path_id, "fps": 30})
        for name in ("position", "rotation", "fov_deg"):
            assert np.array_equal(again[name], table[name]), (path_id, name)


async def test_a_new_variant_copies_its_paths_and_compare_leaves_them_out(tmp_path):
    wire, design_id, alignment_id = await _wire(tmp_path)
    on_design = (await wire.ok("camera_path.create", {"spec": _along(design_id, "On the design")}))["id"]
    await wire.ok("camera_path.create", {"spec": _along(alignment_id, "On the alignment")})
    await wire.ok("camera_path.create", {"spec": _keyframes()})
    source = (await wire.ok("variant.list"))["active"]
    copy = (await wire.ok("variant.create", {"name": "Copy"}))["id"]
    await wire.ok("variant.activate", {"id": copy})
    listing = {item["name"]: item for item in (await wire.ok("camera_path.list"))["paths"]}
    assert set(listing) == {"On the design", "On the alignment", "Fly-over"}
    assert listing["On the design"]["id"] == copy_id(copy, on_design)
    assert listing["On the design"]["spec"]["along_track"]["alignment_id"] == copy_id(copy, design_id)
    assert listing["On the alignment"]["spec"]["along_track"]["alignment_id"] == alignment_id
    for item in listing.values():
        assert (await wire.ok("camera_path.bake", {"id": item["id"], "fps": 24}))["frame_count"] > 1
    changed = {**_keyframes("Changed in the copy")}
    await wire.ok("camera_path.set", {"id": listing["Fly-over"]["id"], "spec": changed})
    compared = await wire.ok("variant.compare", {"a": source, "b": copy})
    assert all(row["kind"] != "camera_path" for row in compared["rows"])
    assert compared["changed"] == 0 and compared["added"] == 0 and compared["removed"] == 0


async def test_a_path_whose_alignment_was_deleted_is_listed_and_its_bake_is_refused(tmp_path):
    wire, design_id, _alignment = await _wire(tmp_path)
    path_id = (await wire.ok("camera_path.create", {"spec": _along(design_id)}))["id"]
    await wire.ok("design.delete", {"design_id": design_id})
    listing = await wire.ok("camera_path.list")
    assert [item["id"] for item in listing["paths"]] == [path_id]
    error = await _refusal(wire, "camera_path.bake", {"id": path_id, "fps": 30})
    assert error.code == "E_NOT_FOUND"
    assert error.key == "camera_path.missing_source"
    assert error.args == {"id": path_id}


async def test_refusals_name_their_keys_and_change_nothing(tmp_path):
    wire, _design, _alignment = await _wire(tmp_path)
    before = _state(wire)
    assert (await _refusal(wire, "camera_path.create", {"spec": _along("not-an-id")})).key == (
        "camera_path.unknown_alignment"
    )
    bad = {
        **_keyframes(),
        "keyframes": [{"t": 1.0, "position": [0, 0, 0]}, {"t": 2.0, "position": [1, 0, 0]}],
    }
    assert (await _refusal(wire, "camera_path.create", {"spec": bad})).key == "camera_path.first_time"
    run = {"name": "R", "kind": "follow_run", "follow_run": {"run_id": "no-run", "t_to": 5.0}}
    assert (await _refusal(wire, "camera_path.create", {"spec": run})).key == "camera_path.unknown_run"
    assert (await _refusal(wire, "camera_path.delete", {"id": "no-path"})).key == "camera_path.unknown"
    assert (await _refusal(wire, "camera_path.bake", {"id": "no-path"})).key == "camera_path.unknown"
    assert _state(wire) == before

"""T-275, criterion 1: the place labels' commands and reads, through the feature map. Each command undoes and
redoes byte for byte and survives a save and a reopen; a label on a design follows its edits and is kept,
flagged, when the design goes; a new variant copies its labels onto its own designs. `label.model` gives the
kilometre marks and the named places of the model where the kernel puts them, and `label.names` the named
context features on the ground.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import laspy
import numpy as np
import pytest

from coypu_design.place_label import CATEGORIES, label_data, label_of
from coypu_document.design_tables import copy_id
from coypu_io_gis.sources import registry
from coypu_io_gis.terrain import register_builtin_readers
from coypu_io_gis.vector import register_vector_readers
from coypu_kernel.lrs import frames
from coypu_kernel.messages import MessageError
from coypu_server import placement_scene
from fixtures.synthetic.junctions import place
from fixtures.synthetic.placement import bend_session, kralupy
from fixtures.synthetic.systems import activate, rule_params
from fixtures.synthetic.vector import write_geojson
from test_document_edits import Wire

E0, N0 = 512.0 * -1458, 512.0 * -2004


async def _wire(tmp_path) -> tuple[Wire, str]:
    session, design_id = await kralupy(tmp_path / "labels.coypub")
    return Wire(session.project), design_id


def _world(text: str = "Viewpoint", **fields: Any) -> dict[str, Any]:
    anchor = {"kind": "world", "e": -732990.25, "n": -1024790.5, "h": 260.0}
    return {"text": text, "anchor": anchor, **fields}


def _on(design_id: str, s: float, text: str = "Halt", y: float = 0.0, **fields: Any) -> dict[str, Any]:
    return {"text": text, "anchor": {"kind": "lrs", "alignment_id": design_id, "s": s, "y": y}, **fields}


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


async def _labels(wire: Wire) -> dict[str, dict[str, Any]]:
    return {entry["id"]: entry for entry in (await wire.ok("label.list"))["labels"]}


def _expected(wire: Wire, design_id: str, s: float, y: float = 0.0, z: float = 0.0) -> list[float]:
    """The place by its definition: the track centre moved `y` across in plan and `z` up, in Godot axes
    relative to the base point."""
    alignment = placement_scene.alignment_of(wire.project, design_id)
    fr = frames(alignment, np.array([s]))
    e, n, h = fr.origin[0]
    heading = float(fr.heading[0])
    base = wire.project.base_point
    e, n = e - y * np.sin(heading), n + y * np.cos(heading)
    return [e - base.easting, h + z - base.height, -(n - base.northing)]


async def test_each_command_undoes_and_redoes_byte_for_byte(tmp_path):
    wire, design_id = await _wire(tmp_path)
    created = await _undone(wire, "label.add", {"label": _world(detail="north side", layer="Survey")})
    assert set(created) == {"id", "revision"}
    label_id = created["id"]
    assert wire.project.design[label_id].layer == "Survey"
    await _undone(wire, "label.set", {"id": label_id, "label": _world("Renamed", colour="#AA5500")})
    entry = (await _labels(wire))[label_id]
    assert entry["label"]["text"] == "Renamed" and entry["label"]["colour"] == "#aa5500"
    assert wire.project.design[label_id].layer is None
    await _undone(wire, "label.add", {"label": _on(design_id, 1500.0)})
    await _undone(wire, "label.delete", {"id": label_id})
    history = await wire.ok("history.list", {})
    assert "Add the label 'Viewpoint'" in [entry["label"] for entry in history["entries"]]


async def test_the_list_places_a_label_in_the_world_and_on_a_design_in_float64(tmp_path):
    wire, design_id = await _wire(tmp_path)
    world = (await wire.ok("label.add", {"label": _world()}))["id"]
    on = (await wire.ok("label.add", {"label": _on(design_id, 1500.0, y=4.5)}))["id"]
    listed = await _labels(wire)
    base = wire.project.base_point
    assert listed[world]["position"] == pytest.approx(
        [-732990.25 - base.easting, 260.0 - base.height, 1024790.5 + base.northing], abs=1e-9
    )
    assert listed[on]["position"] == pytest.approx(_expected(wire, design_id, 1500.0, 4.5), abs=1e-9)
    assert listed[on]["flags"] == []


async def test_a_label_follows_its_design_and_one_undo_takes_both_back(tmp_path):
    wire, design_id = await _wire(tmp_path)
    beyond = placement_scene.alignment_of(wire.project, design_id).station_end - 200.0
    label_id = (await wire.ok("label.add", {"label": _on(design_id, beyond)}))["id"]
    before = _state(wire)
    design = await wire.ok("design.get", {"design_id": design_id})
    pi = design["pis"][4]
    edit = {"kind": "move_pi", "index": 4, "e": pi["e"] - 40.0, "n": pi["n"]}
    span = (await wire.ok("design.edit", {"design_id": design_id, "edit": edit}))["span"]
    a, b, delta = span["before_start"], span["before_end"], span["delta"]
    assert a < b < beyond and abs(delta) > 0.1  # the label stands beyond the edit, so it moves by Δ
    entry = (await _labels(wire))[label_id]
    assert entry["label"]["anchor"]["s"] == pytest.approx(beyond + delta, abs=1e-9)
    assert entry["position"] == pytest.approx(_expected(wire, design_id, beyond + delta), abs=1e-9)
    await wire.ok("history.undo")
    assert _state(wire) == before


async def test_a_deleted_design_keeps_its_label_flagged_with_no_place(tmp_path):
    wire, design_id = await _wire(tmp_path)
    label_id = (await wire.ok("label.add", {"label": _on(design_id, 1500.0)}))["id"]
    await wire.ok("design.delete", {"design_id": design_id})
    entry = (await _labels(wire))[label_id]
    assert entry["position"] is None and entry["flags"] == ["placement.alignment_missing"]
    await wire.ok("history.undo")
    entry = (await _labels(wire))[label_id]
    assert entry["position"] is not None and entry["flags"] == []


async def test_the_labels_survive_a_save_and_a_reopen(tmp_path):
    wire, design_id = await _wire(tmp_path)
    await wire.ok("label.add", {"label": _world("Zámek Žďár", detail="Příliš žluťoučký kůň")})
    await wire.ok("label.add", {"label": _on(design_id, 1500.0, category="station", importance=3)})
    before = (await wire.ok("label.list"))["labels"]
    rows = _state(wire)
    path = str(tmp_path / "reopened.coypub")
    await wire.ok("project.save", {"path": path})
    await wire.ok("project.open", {"path": path})
    assert (await wire.ok("label.list"))["labels"] == before
    assert _state(wire) == rows


async def test_a_new_variant_copies_its_labels_onto_its_own_designs(tmp_path):
    wire, design_id = await _wire(tmp_path)
    world = (await wire.ok("label.add", {"label": _world()}))["id"]
    on = (await wire.ok("label.add", {"label": _on(design_id, 1500.0)}))["id"]
    source = (await wire.ok("variant.list"))["active"]
    copy = (await wire.ok("variant.create", {"name": "Copy"}))["id"]
    await wire.ok("variant.activate", {"id": copy})
    listed = await _labels(wire)
    assert set(listed) == {copy_id(copy, world), copy_id(copy, on)}
    moved = listed[copy_id(copy, on)]
    assert moved["label"]["anchor"]["alignment_id"] == copy_id(copy, design_id)
    assert moved["position"] is not None
    assert (await _refusal(wire, "label.delete", {"id": world})).key == "place_label.unknown"
    await wire.ok("label.delete", {"id": copy_id(copy, world)})
    compared = await wire.ok("variant.compare", {"a": source, "b": copy})
    assert (compared["changed"], compared["added"], compared["removed"]) == (0, 0, 0)


async def test_refusals_name_their_keys_and_change_nothing(tmp_path):
    wire, design_id = await _wire(tmp_path)
    before = _state(wire)
    end = placement_scene.alignment_of(wire.project, design_id).station_end
    cases = (
        (_world("   "), "place_label.no_text"),
        (_world("x" * 81), "place_label.bad_line"),
        (_world("two\nlines"), "place_label.bad_line"),
        (_world(detail="x" * 81), "place_label.bad_line"),
        (_world(category="castle"), "place_label.bad_category"),
        (_world(importance=4), "place_label.bad_importance"),
        (_world(height_m=-1.0), "place_label.bad_height"),
        (_world(colour="red"), "place_label.bad_colour"),
        (_world(anchor={"kind": "world", "e": 0, "n": 0, "height_ref": "sea"}), "place_label.bad_height_ref"),
        (_on("no-design", 0.0), "place_label.unknown_design"),
        (_on(design_id, end + 1.0), "place_label.station_outside"),
    )
    for label, key in cases:
        assert (await _refusal(wire, "label.add", {"label": label})).key == key, label
    assert (await _refusal(wire, "label.set", {"id": "none", "label": _world()})).key == "place_label.unknown"
    assert _state(wire) == before


def test_a_label_reads_back_as_it_was_written():
    for category in CATEGORIES:
        label = label_of(_world("Text", category=category, colour="#0a0b0c", importance=1, layer="L"))
        assert label_of(label_data(label)) == label
    assert label_of(label_data(replace(label, detail="x" * 80))).detail == "x" * 80
    with pytest.raises(MessageError):
        label_of({"text": "Text"})


async def test_the_model_names_its_kilometres_structures_junctions_platforms_and_crossings(tmp_path):
    session, design_id = await bend_session()
    wire = Wire(session.project)
    await activate(wire.session, "heavy_rail")
    e0, n0 = -740000.0, -1040000.0
    road = await wire.ok(
        "design.create",
        {
            "name": "Mill Street",
            "mode": "road_service",
            "pis": [{"e": e0 + 500.0, "n": n0 - 100.0}, {"e": e0 + 500.0, "n": n0 + 100.0}],
            "vpis": [{"station": 0.0, "height": 200.0}, {"station": 200.0, "height": 200.0}],
        },
    )
    bridge = await wire.ok(
        "structure.place",
        {"alignment_id": design_id, "s_from": 100.0, "s_to": 200.0, "family": "bridge_beam_spans_max30"},
    )
    await wire.ok("generator.create", rule_params("example_platform", [(design_id, 300.0, 400.0)]))
    await wire.ok(
        "generator.create",
        rule_params("example_crossing", [(design_id, 450.0, 550.0)], road=road["design_id"]),
    )
    families = (await wire.ok("junction.families"))["families"]
    turnout = next(f for f in families if f["kind"] == "turnout" and not f["name"].startswith("tram"))
    switch = await place(wire.session, turnout["name"], design_id, 650.0, hand="left", direction=1)

    reply, blobs, _events = await wire.call("label.model")
    assert reply.type == "res", reply.error
    tracks = {track["name"]: track for track in reply.result["tracks"]}
    assert set(tracks) == {"Bend", "Mill Street"}  # the junction's leg names no track of its own
    bend = tracks["Bend"]
    alignment = placement_scene.alignment_of(wire.project, design_id)
    assert bend["count"] == int(alignment.station_end // 100.0) + 1
    rows = slice(bend["first"], bend["first"] + bend["count"])
    assert blobs["station"].dtype == np.dtype("<f8") and blobs["point"].dtype == np.dtype("<f8")
    assert blobs["station"][rows].tolist() == [100.0 * i for i in range(bend["count"])]
    assert blobs["point"][rows][7] == pytest.approx(_expected(wire, design_id, 700.0), abs=1e-9)

    places = {item["kind"]: item for item in reply.result["places"]}
    assert set(places) == {"structure", "platform", "crossing", "junction"}
    assert places["structure"]["id"] == bridge["structure_id"]
    assert places["structure"]["station"] == pytest.approx(150.0)
    assert (places["structure"]["name"], places["structure"]["structure_kind"]) == ("", "bridge")
    assert places["junction"]["id"] == switch["junction_id"]
    assert places["platform"]["station"] == pytest.approx(350.0)
    assert places["crossing"]["name"] == "Mill Street"
    assert places["crossing"]["station"] == pytest.approx(500.0, abs=1e-6)
    crossing = _expected(wire, design_id, places["crossing"]["station"])
    assert places["crossing"]["position"] == pytest.approx(crossing, abs=1e-9)


def _ground(tmp_path) -> str:
    """A LAS ground of one tile, 20 m apart, rising 1 cm per metre eastwards from 200 m."""
    grid = np.arange(-20.0, 540.0, 20.0)
    east, north = np.meshgrid(E0 + grid, N0 + grid)
    header = laspy.LasHeader(point_format=6, version="1.4")
    header.scales = [1e-3] * 3
    header.offsets = [E0 - 100.0, N0 - 100.0, 150.0]
    data = laspy.LasData(header)
    data.x, data.y = east.ravel(), north.ravel()
    data.z = 200.0 + 0.01 * (east.ravel() - E0)
    path = tmp_path / "ground.las"
    data.write(path)
    return str(path)


def _feature(key: str, geometry: str, coordinates: list, **properties: str) -> dict[str, Any]:
    return {
        "type": "Feature",
        "id": key,
        "geometry": {"type": geometry, "coordinates": coordinates},
        "properties": properties,
    }


async def test_the_ground_height_and_the_context_names(monkeypatch, tmp_path):
    monkeypatch.setattr(registry, "_READERS", {})
    register_builtin_readers()
    register_vector_readers()
    features = [
        _feature("a", "LineString", [[E0 + 100, N0 + 100], [E0 + 200, N0 + 100]], name="Long Brook"),
        _feature("b", "LineString", [[E0 + 200, N0 + 100], [E0 + 300, N0 + 100]], name="Long Brook"),
        _feature("c", "LineString", [[E0 + 100, N0 + 300], [E0 + 200, N0 + 300]]),
    ]
    water = write_geojson(tmp_path / "water.geojson", {"type": "FeatureCollection", "features": features})
    wire = Wire()
    base = {"easting": E0, "northing": N0, "height": 190.0}
    await wire.ok("project.new", {"crs": "EPSG:5514", "base_point": base})
    settings = {"horizontal_crs": "EPSG:5514"}
    outside = {"kind": "world", "e": E0 + 200.0, "n": N0 + 200.0, "h": 7.0, "height_ref": "ground"}
    bare = (await wire.ok("label.add", {"label": _world("No terrain yet", anchor=outside)}))["id"]
    assert (await _labels(wire))[bare]["label"]["anchor"]["h"] == 7.0  # no terrain: the given height stays
    for kind, path in (("terrain", _ground(tmp_path)), ("water", str(water))):
        await wire.ok("import.run", {"paths": [path], "kind": kind, "settings": settings, "name": kind})
    on_ground = (await wire.ok("label.add", {"label": _world("Ground", anchor=outside)}))["id"]
    entry = (await _labels(wire))[on_ground]
    assert entry["label"]["anchor"]["h"] == pytest.approx(202.0, abs=0.05)
    assert entry["position"] == pytest.approx([200.0, 12.0, -200.0], abs=0.05)
    named = await wire.ok("label.names")
    assert [(item["kind"], item["name"]) for item in named["names"]] == [("water", "Long Brook")]
    east, height, _south = named["names"][0]["position"]
    assert height == pytest.approx(10.0 + 0.01 * east, abs=0.05)
    assert named["truncated"] is False

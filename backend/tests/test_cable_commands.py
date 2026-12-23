"""T-282 criteria 1 to 3 in the session: a route that follows its edited design, the connect rule on a range
with four signals and two lamps, the section, the scene's meshes and the refusals. The design is the
synthetic bend of `bend_session`: straight to the east over its first 700 m, flat at 200 m."""

from __future__ import annotations

import math

import numpy as np
import pytest

from coypu_design.cables import checks
from coypu_design.quantities.engine import compute
from coypu_server import quantity_view
from coypu_server.cable_scene import ROLES, builtin_types, network_of
from coypu_server.placement_scene import alignment_of
from fixtures.synthetic.placement import bend_session, call, ok, refused, saved
from test_corridor_sweep import use_ground

E0, N0 = -740000.0, -1040000.0
TOL = 1e-3


def lrs(design_id: str, s: float, y: float) -> dict:
    return {"kind": "lrs", "alignment_id": design_id, "s": s, "y": y}


def trench(design_id: str, s_from: float, s_to: float, **rest) -> dict:
    piece = {"kind": "along", "type": "trench_cable", "alignment_id": design_id}
    return {**piece, "s_from": s_from, "s_to": s_to, "offset": 4.0, **rest}


async def place(session, design_id: str, ref: str, s: float, y: float = 6.0) -> str:
    params = {"ref": ref, "placement": lrs(design_id, s, y), "name": f"{ref} {s:.0f}"}
    return (await ok(session, "object.place", params))["object_id"]


async def fed_session():
    """The bend with a trench over 100 m to 600 m, a cabinet at 100 m, four signals and two lamps."""
    session, design_id = await bend_session((E0, N0))
    route = await ok(session, "cable.add_route", {"pieces": [trench(design_id, 100.0, 600.0)]})
    cabinet = await place(session, design_id, "feeding_cabinet", 100.0)
    signals = [await place(session, design_id, "signal_post", s) for s in (200.0, 300.0, 400.0, 500.0)]
    lamps = [await place(session, design_id, "street_lamp", s) for s in (250.0, 450.0)]
    return session, design_id, route["id"], cabinet, signals, lamps


async def test_the_connect_rule_makes_each_cable_once_in_one_step():
    session, design_id, route, cabinet, signals, lamps = await fed_session()
    rule = {"cabinet_id": cabinet, "route_id": route, "system": "signalling", "role": "signal"}
    rule |= {"alignment_id": design_id, "s_from": 150.0, "s_to": 450.0, "cores": 12, "type": "12 x 1.5"}
    before = (await ok(session, "project.get"))["revision"]
    made = await ok(session, "cable.connect", rule)
    assert len(made["ids"]) == 3
    assert made["revision"] >= before
    listed = await ok(session, "cable.list")
    cables = {c["id"]: c["cable"] for c in listed["cables"]}
    assert [cables[i]["to_id"] for i in made["ids"]] == signals[:3]
    assert {cables[i]["from_id"] for i in made["ids"]} == {cabinet}
    assert [cables[i]["name"] for i in made["ids"]] == ["W1", "W2", "W3"]
    assert {(cables[i]["cores"], cables[i]["type"]) for i in made["ids"]} == {(12, "12 x 1.5")}
    lengths = {c["id"]: c["length_m"] for c in listed["cables"]}
    assert lengths[made["ids"][1]] == pytest.approx((200.0 + 4.0) * 1.05, abs=TOL)

    entries = (await ok(session, "history.list"))["total"]
    assert (await ok(session, "cable.connect", rule))["ids"] == ()
    assert (await ok(session, "history.list"))["total"] == entries

    wider = await ok(session, "cable.connect", {**rule, "s_to": 600.0})
    assert len(wider["ids"]) == 1  # only the fourth signal
    loop = {"cabinet_id": cabinet, "route_id": route, "system": "lighting", "mode": "loop"}
    ring = await ok(session, "cable.connect", {**loop, "object_ids": lamps[::-1]})
    cables = {c["id"]: c["cable"] for c in (await ok(session, "cable.list"))["cables"]}
    pairs = [(cables[i]["from_id"], cables[i]["to_id"]) for i in ring["ids"]]
    assert pairs == [(cabinet, lamps[0]), (lamps[0], lamps[1]), (lamps[1], cabinet)]

    await ok(session, "history.undo")
    assert len((await ok(session, "cable.list"))["cables"]) == 4
    await ok(session, "history.redo")
    assert len((await ok(session, "cable.list"))["cables"]) == 7


async def test_a_route_follows_its_design_and_an_undo_restores_every_byte(tmp_path):
    session, design_id = await bend_session((E0, N0))
    piece = trench(design_id, 100.0, 1500.0)
    route = (await ok(session, "cable.add_route", {"pieces": [piece], "name": "Main"}))["id"]
    before = (await ok(session, "cable.list"))["routes"][0]
    rows = await saved(session, tmp_path / "a.coypub")
    edit = {"kind": "move_pi", "index": 1, "e": E0 + 900.0, "n": N0 + 60.0}
    await ok(session, "design.edit", {"design_id": design_id, "edit": edit})
    after = (await ok(session, "cable.list"))["routes"][0]
    assert after["id"] == route
    assert abs(after["length_m"] - before["length_m"]) > 0.1
    # the length is that of the offset curve of the edited design over the remapped stations
    path = network_of(session.project, None).paths[route]
    alignment = alignment_of(session.project, design_id)
    s = np.linspace(after["pieces"][0]["s_from"], after["pieces"][0]["s_to"], 200_001)
    middle = (s[1:] + s[:-1]) / 2.0
    k = np.asarray(alignment.horizontal.curvature(middle))
    assert path.length == pytest.approx(float(np.sum((1.0 - k * 4.0) * np.diff(s))), abs=TOL)
    await ok(session, "history.undo")
    assert await saved(session, tmp_path / "b.coypub") == rows


async def test_the_section_shows_the_trench_and_its_cables_and_the_scene_their_meshes():
    session, design_id, route, cabinet, signals, _lamps = await fed_session()
    sections = (await ok(session, "section.list"))["sections"]
    ref = next(s["section_ref"] for s in sections if s["name"] == "heavy_rail_ballasted_single")
    region = {"station_from": 0.0, "station_to": 1000.0, "section_ref": ref}
    await ok(session, "section.assign", {"design_id": design_id, "regions": [region]})
    rule = {"cabinet_id": cabinet, "route_id": route, "system": "signalling", "role": "signal"}
    await ok(session, "cable.connect", rule)
    section = await ok(session, "corridor.section", {"design_id": design_id, "station": 350.0})
    parts = [part["part"] for part in section["cables"]]
    assert parts == ["trench", "sand", "tiles", "tape", "cable", "cable"]  # to the third and fourth signal
    assert {part["system"] for part in section["cables"][4:]} == {"signalling"}
    ring = np.array(section["cables"][0]["polygon"])
    assert ring[:, 0].mean() == pytest.approx(4.0)
    assert ring[:, 1].max() == pytest.approx(199.3)
    outside = await ok(session, "corridor.section", {"design_id": design_id, "station": 650.0})
    assert outside["cables"] == ()

    reply, blobs = await call(session, "cable.scene")
    groups = reply["groups"]
    # the trench runs on over the next tile's edge, 512 m from the base point; the cables end before it
    assert [group["kind"] for group in groups] == ["trench", "trench", "cable", "cable_lines"]
    assert groups[0]["origin"] == (256.0, 0.0, -256.0) and groups[1]["origin"] == (768.0, 0.0, -256.0)
    points = blobs["vertices_3"] + np.array(groups[3]["origin"])
    assert groups[3]["index_count"] == 0 and blobs["vertices_3"].dtype == np.float32
    first = points[0]  # the cabinet: 100 m along, 6 m left, in Godot axes from the base point
    assert first == pytest.approx([100.0, first[1], -6.0], abs=1e-3)
    for index, group in enumerate(groups[:3]):
        assert np.abs(blobs[f"vertices_{index}"][:, [0, 2]]).max() <= 256.0 + 5.0
        corners = blobs[f"vertices_{index}"][blobs[f"indices_{index}"].reshape(-1, 3)].astype(np.float64)
        normals = blobs[f"normals_{index}"][blobs[f"indices_{index}"].reshape(-1, 3)].sum(axis=1)
        turned = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        assert (np.einsum("ij,ij->i", turned, normals) < 0.0).mean() > 0.99, group["kind"]  # clockwise


async def test_a_free_route_lies_on_the_ground_and_its_length_is_in_space(monkeypatch):
    use_ground(monkeypatch, lambda e, n: 200.0 + 0.1 * (np.asarray(e) - E0))
    session, _design_id = await bend_session((E0, N0))
    points = [[E0 + 10.0, N0 + 50.0], [E0 + 40.0, N0 + 90.0]]
    piece = {"kind": "points", "type": "trench_deep", "points": points}
    await ok(session, "cable.add_route", {"pieces": [piece]})
    route = (await ok(session, "cable.list"))["routes"][0]
    assert route["name"] == "R1"
    assert route["length_m"] == pytest.approx(math.hypot(50.0, 3.0), abs=TOL)
    assert route["stretches"][0]["no_ground"] is False


async def test_the_list_reports_a_missing_end_and_the_limits_no_pack_gives():
    session, _design_id, route, cabinet, signals, _lamps = await fed_session()
    spec = {"route_id": route, "system": "signalling", "from_id": cabinet, "to_id": signals[0]}
    cable = (await ok(session, "cable.add", {"cable": spec}))["id"]
    listed = await ok(session, "cable.list")
    assert [i["message"]["key"] for i in listed["issues"]] == []
    assert listed["not_checked"] == checks.LIMITS
    await ok(session, "object.delete", {"ids": [signals[0]]})
    issues = (await ok(session, "cable.list"))["issues"]
    assert [(i["message"]["key"], i["cable_id"]) for i in issues] == [("cable.missing_end", cable)]
    assert "W1" in issues[0]["message"]["message"]


async def test_a_route_is_deleted_with_its_cables_in_one_step():
    session, _design_id, route, cabinet, signals, _lamps = await fed_session()
    spec = {"route_id": route, "system": "signalling", "from_id": cabinet, "to_id": signals[0]}
    cable = (await ok(session, "cable.add", {"cable": spec}))["id"]
    assert set((await ok(session, "cable.delete", {"ids": [route]}))["ids"]) == {route, cable}
    listed = await ok(session, "cable.list")
    assert listed["routes"] == () and listed["cables"] == ()
    await ok(session, "history.undo")
    assert len((await ok(session, "cable.list"))["cables"]) == 1


async def test_the_commands_refuse_what_they_cannot_keep():
    session, design_id, route, cabinet, signals, _lamps = await fed_session()

    async def key(method: str, params: dict) -> str:
        return (await refused(session, method, params)).key

    async def piece(**rest) -> str:
        return await key("cable.add_route", {"pieces": [trench(design_id, 100.0, 200.0) | rest]})

    assert await piece(type="none") == "cable.unknown_type"
    assert await piece(alignment_id="none") == "cable.no_track"
    assert await piece(s_to=99_999.0) == "cable.station_outside"
    assert await piece(s_to=100.0) == "cable.too_short"
    assert await piece(kind="spiral") == "cable.bad_piece"
    assert await piece(level="sky") == "cable.bad_level"
    assert await piece(parameters={"depth": 1.0}) == "cable.parameter_unknown"
    assert await key("cable.add_route", {"pieces": []}) == "cable.piece_count"
    spec = {"route_id": route, "system": "signalling", "from_id": cabinet, "to_id": signals[0]}

    async def cable(**rest) -> str:
        return await key("cable.add", {"cable": spec | rest})

    assert await cable(route_id="none") == "cable.unknown"
    assert await cable(system="water") == "cable.bad_system"
    assert await cable(cores=0) == "cable.bad_cores"
    assert await cable(to_id="none") == "cable.unknown_end"
    assert await cable(to_id=cabinet) == "cable.same_ends"
    assert await cable(slack_m=-1.0) == "cable.bad_number"
    rule = {"cabinet_id": cabinet, "route_id": route, "system": "signalling"}
    assert await key("cable.connect", rule) == "cable.nothing_to_connect"
    assert await key("cable.connect", {**rule, "role": "boat"}) == "cable.bad_role"
    assert await key("cable.connect", {**rule, "role": "signal", "mode": "star"}) == "cable.bad_mode"
    assert await key("cable.delete", {"ids": []}) == "cable.nothing_to_delete"


async def test_every_new_library_item_has_its_role():
    session, design_id = await bend_session((E0, N0))
    roles = {
        "cable_chamber": "chamber",
        "feeding_cabinet": "cabinet",
        "signalling_cabinet": "cabinet",
        "point_heating_cabinet": "cabinet",
        "street_lamp": "lamp",
        "rail_lubricator": "lubricator",
        "cable_marker_post": "object",
        "signal_post": "signal",
        "catenary_mast_assembly": "mast",
    }
    for index, ref in enumerate(roles):
        if ref in ("signalling_cabinet", "point_heating_cabinet"):  # these stand free of the track (T-286)
            placement = {"kind": "world", "e": E0 + 10.0 * index, "n": N0 + 8.0, "h": 200.0, "yaw": 0.0}
            await ok(session, "object.place", {"ref": ref, "placement": placement})
        else:
            await place(session, design_id, ref, 100.0 + 10.0 * index)
    listed = await ok(session, "cable.list")
    found = {item["name"].split()[0]: item["role"] for item in listed["objects"]}
    assert found == roles
    assert set(roles.values()) <= set(ROLES)
    assert {item["name"] for item in listed["types"]} == {entry.type.name for entry in builtin_types()}


async def test_the_quantities_count_what_the_routes_and_the_cables_take(monkeypatch):
    use_ground(monkeypatch, lambda e, n: np.full(np.shape(e), 199.3))
    session, design_id, route, cabinet, _signals, _lamps = await fed_session()
    before = quantity_view.snapshot(session.project, None)
    assert before.cables() and all(fact.entity_id == route for fact in before.cables())
    rule = {"cabinet_id": cabinet, "route_id": route, "system": "signalling", "role": "signal"}
    await ok(session, "cable.connect", {**rule, "type": "4 x 1", "cores": 4})
    listed = await ok(session, "cable.list")
    result = compute(quantity_view.snapshot(session.project, None), session.project.active_variant_id())
    records = {}
    for record in result.records:
        records.setdefault(record.code, []).append(record)
    length = listed["routes"][0]["length_m"]
    assert sum(r.value for r in records["cable.trench.tape"]) == pytest.approx(length)
    assert records["cable.trench.excavation"][0].dimension == "volume"
    assert records["cable.trench.excavation"][0].track_id == design_id
    laid = records["cable.laid.signalling.length"]
    assert sorted(r.value for r in laid) == pytest.approx(sorted(c["length_m"] for c in listed["cables"]))
    assert laid[0].facts["cable_type"] == "4 x 1" and laid[0].facts["cores"] == 4
    assert not [item for item in result.not_measured if item.kind in ("cable", "cable_route")]

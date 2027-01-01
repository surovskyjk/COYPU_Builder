"""T-330 criteria 2 to 5 and 7 in the session: the sections' ditches with a table of depths, every command
with its undo and redo, the follow, a variant's copy, the full check run, the section, the meshes, the
preview's time and the refusals. The design is the synthetic bend of `bend_session`, flat at 200 m, in a cut
of 5 m."""

from __future__ import annotations

import asyncio
import time
from dataclasses import replace

import numpy as np
import pytest

from coypu_design.drainage import checks
from coypu_design.drainage.levels import MAX_STEPS
from coypu_design.drainage.network import Level
from coypu_design.placement import follow
from coypu_document import drainage_rows
from coypu_server import drainage_views
from coypu_server.drainage_scene import builtin_parts, network_of
from fixtures.synthetic.placement import bend_session, call, ok, refused, saved
from test_corridor_sweep import use_ground
from timing_budget import assert_within_budget

E0, N0 = -740000.0, -1040000.0
LEVEL = 200.0
CUT = 5.0


@pytest.fixture(autouse=True)
def cut(monkeypatch):
    use_ground(monkeypatch, lambda e, n: np.full(np.asarray(e).shape, LEVEL + CUT))


def at(design_id: str, s: float, y: float = 4.0, kind: str = "manhole", **rest) -> dict:
    part = {"manhole": "manhole_1000", "inlet": "inlet_500", "outfall": "outfall_headwall", "joint": ""}
    node = {"kind": kind, "part": part[kind], "alignment_id": design_id, "s": s, "y": y}
    return {**node, "invert": {"from": "track", "value": -2.0}, **rest}


def pipe(a: str, b: str, **rest) -> dict:
    return {"kind": "pipe", "part": "pipe_300", "from_id": a, "to_id": b, **rest}


async def corridor(session, design_id: str, depths: list[tuple[float, float]] | None = None) -> None:
    listed = (await ok(session, "section.list"))["sections"]
    ref = next(s["section_ref"] for s in listed if s["name"] == "heavy_rail_ballasted_single")
    region = {"station_from": 0.0, "station_to": 600.0, "section_ref": ref}
    if depths:
        points = [{"station": s, "value": f"{v} m"} for s, v in depths]
        region["parameter_profiles"] = {"ditch_depth": points}
    await ok(session, "section.assign", {"design_id": design_id, "regions": [region]})
    await ok(session, "corridor.build", {"design_id": design_id})


V_SHAPED = [(0.0, 0.4), (300.0, 1.2), (600.0, 0.4)]


async def cut_session(depths=V_SHAPED):
    session, design_id = await bend_session((E0, N0))
    await corridor(session, design_id, depths)
    return session, design_id


async def network(session, design_id: str) -> dict:
    """Three manholes 60 m apart and an outfall, the water running to the outfall at 60 m."""
    nodes = [
        at(design_id, s, id=name, invert={"from": "track", "value": level}, kind=kind)
        for name, s, level, kind in (
            ("a", 240.0, -2.0, "manhole"),
            ("b", 180.0, -2.3, "manhole"),
            ("c", 120.0, -2.6, "manhole"),
            ("o", 60.0, -2.9, "outfall"),
        )
    ]
    links = [pipe("a", "b"), pipe("b", "c"), pipe("c", "o")]
    return await ok(session, "drainage.add_path", {"nodes": nodes, "links": links})


async def keys_of(session) -> list[str]:
    return [issue["message"]["key"] for issue in (await ok(session, "drainage.list"))["issues"]]


# --- criterion 2 and 3 --------------------------------------------------------------------------------------


async def test_a_sections_ditch_has_the_corridors_own_levels_and_none_without_a_corridor():
    session, design_id = await cut_session()
    made = await ok(session, "drainage.from_sections", {"alignment_id": design_id, "side": "L"})
    listed = await ok(session, "drainage.list")
    links, nodes = listed["links"], {node["id"]: node for node in listed["nodes"]}
    assert len(links) == 2 and len(nodes) == 3 and len(made["ids"]) == 5
    low = next(node for node in nodes.values() if node["node"]["s"] == pytest.approx(300.0))
    assert {link["link"]["to_id"] for link in links} == {low["id"]}  # both halves run to the low point
    build = session.project.corridors[design_id].corridor
    levels = {}
    for section in build.sections:
        own = [k for k, key in enumerate(section.link_key) if key.startswith("daylight.L.cut")]
        ids = np.unique([section.links[k] for k in own if section.link_code[k] == "ditch"])
        levels[section.station] = float(section.height[ids].min())
    for node in nodes.values():
        assert node["invert"] == pytest.approx(levels[node["node"]["s"]], abs=1e-9)
    for laid in network_of(session.project, None).layout.links.values():
        assert len(laid.station) > 10
        for s, h in zip(laid.station, laid.line[:, 2], strict=True):
            assert h == pytest.approx(levels[s], abs=1e-9)

    await ok(session, "section.assign", {"design_id": design_id, "regions": []})
    bare = await ok(session, "drainage.list")
    assert {link["reason"] for link in bare["links"]} == {"no_corridor"}
    assert all(link["invert_from"] is None and link["gradient"] is None for link in bare["links"])
    keys = await keys_of(session)
    assert keys.count(checks.NO_CORRIDOR) == 1


async def test_a_v_shaped_ditch_has_a_low_point_until_an_inlet_or_an_outfall_stands_there():
    session, design_id = await cut_session()
    await ok(session, "drainage.from_sections", {"alignment_id": design_id, "side": "L"})
    assert sorted(await keys_of(session)) == [checks.LOW_POINT, checks.NO_OUTLET]
    listed = await ok(session, "drainage.list")
    low = next(n for n in listed["nodes"] if n["node"]["s"] == pytest.approx(300.0))
    for kind, part in (("inlet", "inlet_500"), ("outfall", "outfall_open")):
        await ok(
            session,
            "drainage.set_node",
            {"id": low["id"], "node": low["node"] | {"kind": kind, "part": part}},
        )
        assert checks.LOW_POINT not in await keys_of(session)
    assert await keys_of(session) == []


async def test_from_sections_run_again_adds_nothing_and_fills_only_the_gap():
    session, design_id = await cut_session()
    half = {"alignment_id": design_id, "s_to": 200.0}
    assert len((await ok(session, "drainage.from_sections", half))["ids"]) == 6  # both sides
    whole = {"alignment_id": design_id}
    assert len((await ok(session, "drainage.from_sections", whole))["ids"]) == 2 * 4
    entries = (await ok(session, "history.list"))["total"]
    assert (await ok(session, "drainage.from_sections", whole))["ids"] == ()
    assert (await ok(session, "history.list"))["total"] == entries


# --- criterion 4 -------------------------------------------------------------------------------------------


async def test_every_command_is_undone_and_redone_to_the_byte(tmp_path):
    session, design_id = await cut_session()
    made = await network(session, design_id)
    a, b, c, _o = made["node_ids"]
    ab, bc, _co = made["link_ids"]
    listed = await ok(session, "drainage.list")
    node = next(n for n in listed["nodes"] if n["id"] == a)["node"]
    link = next(k for k in listed["links"] if k["id"] == ab)["link"]
    extra = {"nodes": [at(design_id, 280.0, id="x")], "links": [pipe("x", a)]}
    steps = [
        ("drainage.add_path", extra),
        ("drainage.set_node", {"id": a, "node": node | {"y": 5.0, "part": "inspection_chamber_600"}}),
        ("drainage.set_link", {"id": ab, "link": link | {"part": "pipe_500", "drop_to_m": 0.1}}),
        ("drainage.insert_node", {"link_id": bc, "at_m": 20.0, "node": at(design_id, 0.0)}),
        ("drainage.from_sections", {"alignment_id": design_id}),
        ("drainage.delete", {"ids": [c], "join": True}),
        ("drainage.delete", {"ids": [ab, bc]}),
    ]
    states = [await saved(session, tmp_path / "s0.coypub")]
    for index, (method, params) in enumerate(steps, start=1):
        await ok(session, method, params)
        states.append(await saved(session, tmp_path / f"s{index}.coypub"))
        assert states[-1] != states[-2], method
    for index in range(len(steps) - 1, -1, -1):
        await ok(session, "history.undo")
        assert await saved(session, tmp_path / f"u{index}.coypub") == states[index], steps[index][0]
    for index in range(1, len(states)):
        await ok(session, "history.redo")
        assert await saved(session, tmp_path / f"r{index}.coypub") == states[index], steps[index - 1][0]


async def test_a_node_put_into_a_link_and_taken_out_again_changes_no_level():
    session, design_id = await cut_session()
    made = await network(session, design_id)
    link = made["link_ids"][1]

    async def row(link_id):
        return next(k for k in (await ok(session, "drainage.list"))["links"] if k["id"] == link_id)

    before = await row(link)
    split = await ok(
        session,
        "drainage.insert_node",
        {"link_id": link, "at_m": 25.0, "node": {"kind": "manhole", "part": "manhole_1000"}},
    )
    up, down = await row(link), await row(split["link_id"])
    assert up["length_m"] == pytest.approx(25.0, abs=1e-6)
    assert up["length_m"] + down["length_m"] == pytest.approx(before["length_m"], abs=1e-6)
    assert up["gradient"] == pytest.approx(before["gradient"], abs=1e-6)
    assert down["gradient"] == pytest.approx(before["gradient"], abs=1e-6)
    assert up["invert_to"] == down["invert_from"]
    await ok(session, "drainage.delete", {"ids": [split["node_id"]], "join": True})
    after = await row(link)
    assert {**after, "status": ""} == {**before, "status": ""}


async def test_a_corner_of_a_free_ditch_stays_a_corner_when_its_node_goes():
    session, _design_id = await cut_session()
    nodes = [
        {"kind": "joint", "id": name, "e": E0 + e, "n": N0 + n, "invert": {"from": "absolute", "value": h}}
        for name, e, n, h in (("a", 0.0, -80.0, 200.0), ("b", 40.0, -80.0, 199.0), ("c", 40.0, -120.0, 198.0))
    ]
    ditch = {"kind": "ditch", "part": "ditch_trapezoid"}
    links = [ditch | {"from_id": "a", "to_id": "b"}, ditch | {"from_id": "b", "to_id": "c"}]
    made = await ok(session, "drainage.add_path", {"nodes": nodes, "links": links})
    assert (await ok(session, "drainage.list"))["links"][0]["link"]["course"] == "straight"
    await ok(session, "drainage.delete", {"ids": [made["node_ids"][1]], "join": True})
    (row,) = (await ok(session, "drainage.list"))["links"]
    assert row["length_m"] == pytest.approx(80.0, abs=1e-6)
    split = {"link_id": row["id"], "at_m": 60.0, "node": {"kind": "joint"}}
    await ok(session, "drainage.insert_node", split)
    rows = (await ok(session, "drainage.list"))["links"]
    assert sorted(round(r["length_m"], 6) for r in rows) == [20.0, 60.0]


# --- criterion 5 -------------------------------------------------------------------------------------------


async def test_the_nodes_follow_a_longer_design_and_a_copy_of_the_variant_is_closed():
    session, design_id = await cut_session()
    made = await network(session, design_id)
    far = at(design_id, 2500.0, id="far")
    await ok(
        session,
        "drainage.add_path",
        {"nodes": [far, at(design_id, 2450.0, id="near")], "links": [pipe("far", "near")]},
    )
    before = {n["id"]: n for n in (await ok(session, "drainage.list"))["nodes"]}
    edit = {"kind": "move_pi", "index": 0, "e": E0 - 100.0, "n": N0}
    span = (await ok(session, "design.edit", {"design_id": design_id, "edit": edit}))["span"]
    listed = await ok(session, "drainage.list")
    changed = follow.Span(design_id, (span["before_start"], span["before_end"]), span["delta"])
    assert changed.delta > 50.0
    for node in listed["nodes"]:
        s = before[node["id"]]["node"]["s"]
        assert (
            node["node"]["s"] == pytest.approx(follow.remap(s, changed), abs=1e-9) and s != node["node"]["s"]
        )
    assert not [k for k in await keys_of(session) if k == checks.LOST_TRACK]

    variant = await ok(session, "variant.create", {"name": "Second"})
    await ok(session, "variant.activate", {"id": variant["id"]})
    copy = await ok(session, "drainage.list")
    ids = {n["id"] for n in copy["nodes"]}
    assert len(ids) == len(listed["nodes"]) and not ids & set(before)
    assert all({k["link"]["from_id"], k["link"]["to_id"]} <= ids for k in copy["links"])
    assert {n["node"]["alignment_id"] for n in copy["nodes"]} != {design_id}
    assert len(copy["links"]) == len(listed["links"]) and made["link_ids"][0] in {
        k["id"] for k in listed["links"]
    }
    assert not {k["id"] for k in copy["links"]} & {k["id"] for k in listed["links"]}


async def test_the_moves_of_the_nodes_after_an_edit_are_undone_and_redone_with_it(tmp_path):
    session, design_id = await cut_session()
    await network(session, design_id)
    far = [at(design_id, 2500.0, id="far"), at(design_id, 2450.0, id="near")]
    await ok(session, "drainage.add_path", {"nodes": far, "links": [pipe("far", "near")]})

    async def places() -> dict[str, float]:
        return {n["id"]: n["node"]["s"] for n in (await ok(session, "drainage.list"))["nodes"]}

    before, stations = await saved(session, tmp_path / "before.coypub"), await places()
    edit = {"kind": "move_pi", "index": 0, "e": E0 - 100.0, "n": N0}
    await ok(session, "design.edit", {"design_id": design_id, "edit": edit})
    after, moved = await saved(session, tmp_path / "after.coypub"), await places()
    assert all(moved[key] > stations[key] + 1.0 for key in stations)
    await ok(session, "history.undo")
    assert await places() == stations
    assert await saved(session, tmp_path / "undone.coypub") == before
    await ok(session, "history.redo")
    assert await places() == moved
    assert await saved(session, tmp_path / "redone.coypub") == after


async def test_the_drainage_stays_when_its_design_is_deleted_and_says_that_it_lost_its_track(tmp_path):
    session, design_id = await cut_session()
    made = await network(session, design_id)
    await ok(session, "drainage.from_sections", {"alignment_id": design_id, "side": "L"})
    stream = {"kind": "outfall", "part": "outfall_open", "id": "x", "e": E0, "n": N0 - 60.0}
    stream["invert"] = {"from": "absolute", "value": 190.0}
    leaving = pipe(made["node_ids"][0], "x", id="free")
    await ok(session, "drainage.add_path", {"nodes": [stream], "links": [leaving]})
    before = await saved(session, tmp_path / "before.coypub")
    first = await ok(session, "drainage.list")
    await ok(session, "design.delete", {"design_id": design_id})
    listed = await ok(session, "drainage.list")
    assert [n["node"] for n in listed["nodes"]] == [n["node"] for n in first["nodes"]]
    lost = [n for n in listed["nodes"] if n["node"]["alignment_id"]]
    assert len(lost) == 7 and {n["reason"] for n in lost} == {"lost_track"}
    assert all(n["invert"] is None and n["e"] is None for n in lost)
    assert len(listed["links"]) == 6 and {k["reason"] for k in listed["links"]} == {"lost_track"}
    assert (await keys_of(session)).count(checks.LOST_TRACK) == 7
    reply, _blobs = await call(session, "drainage.scene")
    assert {e["id"] for g in reply["groups"] for e in g["elements"]} <= {n["id"] for n in listed["nodes"]}
    await ok(session, "checks.run")
    await ok(session, "history.undo")
    assert await saved(session, tmp_path / "undone.coypub") == before
    assert {n["reason"] for n in (await ok(session, "drainage.list"))["nodes"]} <= {"", "no_corridor"}
    ids = [k["id"] for k in first["links"]] + [n["id"] for n in first["nodes"]]
    await ok(session, "history.redo")
    await ok(session, "drainage.delete", {"ids": ids})  # what lost its track can still be taken away
    assert (await ok(session, "drainage.list"))["nodes"] == ()


# --- reads -------------------------------------------------------------------------------------------------


async def test_the_list_has_levels_gradients_depths_and_the_systems():
    session, design_id = await cut_session()
    made = await network(session, design_id)
    listed = await ok(session, "drainage.list")
    rows = {k["id"]: k for k in listed["links"]}
    first = rows[made["link_ids"][0]]
    assert first["length_m"] == pytest.approx(60.0, abs=1e-3)
    assert (first["invert_from"], first["invert_to"]) == pytest.approx((198.0, 197.7))
    assert first["gradient"] == pytest.approx(5.0, abs=1e-3)
    assert first["depth_min"] < first["depth_max"]
    nodes = {n["id"]: n for n in listed["nodes"]}
    manhole = nodes[made["node_ids"][0]]
    assert manhole["top"] == manhole["surface"] and manhole["depth"] == manhole["top"] - 198.0
    (system,) = listed["systems"]
    assert system["outlets"] == (made["node_ids"][3],) and len(system["links"]) == 3
    assert {k["name"] for k in (r["link"] for r in rows.values())} == {"P1", "P2", "P3"}
    assert len(listed["parts"]) == len(builtin_parts())
    ends = [(d["side"], round(d["s"])) for d in listed["ditch_ends"]]
    assert ends == [("L", 0), ("L", 300), ("L", 600), ("R", 0), ("R", 300), ("R", 600)]


async def test_the_surface_is_the_finished_ground_where_the_corridor_has_it_and_the_bare_ground_beside_it():
    session, design_id = await cut_session()
    made = await ok(session, "drainage.from_sections", {"alignment_id": design_id})
    far = at("", 0.0, 0.0, e=E0 + 100.0, n=N0 + 300.0, invert={"from": "absolute", "value": 199.0})
    drain = [at(design_id, s, 1.0, id=f"n{s:.0f}") for s in (200.0, 100.0)]
    path = {"nodes": [far, *drain], "links": [pipe("n200", "n100")]}
    added = await ok(session, "drainage.add_path", path)
    listed = await ok(session, "drainage.list")
    nodes = {n["id"]: n for n in listed["nodes"]}
    joints = [n for n in nodes.values() if n["id"] in made["ids"]]
    assert joints and all(n["surface"] == pytest.approx(n["invert"], abs=1e-6) for n in joints)
    assert nodes[added["node_ids"][0]]["surface"] == pytest.approx(LEVEL + CUT)
    assert all(LEVEL - 1.0 < nodes[key]["surface"] < LEVEL + 0.1 for key in added["node_ids"][1:])
    row = next(k for k in listed["links"] if k["id"] == added["link_ids"][0])
    assert 1.0 < row["depth_min"] <= row["depth_max"] < 2.1


@pytest.mark.parametrize("radius", [30.0, 100.0])
async def test_a_node_put_on_a_link_beside_a_tight_curve_stays_on_the_design(radius):
    session, _bend = await bend_session((E0, N0))
    plan = [(0.0, 0.0, None), (0.0, 200.0, radius), (200.0, 200.0, None)]
    design = {
        "name": "Loop",
        "pis": [{"e": E0 + e, "n": N0 + n, "radius": r} for e, n, r in plan],
        "vpis": [{"station": 0.0, "height": 200.0}, {"station": 300.0, "height": 200.0}],
    }
    design_id = (await ok(session, "design.create", design))["design_id"]
    ends = [at(design_id, s, id=f"n{s:.0f}") for s in (60.0, 300.0)]
    drain = pipe("n60", "n300", kind="drain", part="drain_150", course="along")
    made = await ok(session, "drainage.add_path", {"nodes": ends, "links": [drain]})
    whole = (await ok(session, "drainage.list"))["links"][0]
    for share in np.linspace(0.05, 0.95, 19):
        cut = {"link_id": made["link_ids"][0], "at_m": float(share) * whole["length_m"]}
        new = await ok(session, "drainage.insert_node", cut | {"node": {"kind": "joint"}})
        listed = await ok(session, "drainage.list")
        node = next(n for n in listed["nodes"] if n["id"] == new["node_id"])["node"]
        assert node["alignment_id"] == design_id and node["y"] == pytest.approx(4.0)
        assert sum(k["length_m"] for k in listed["links"]) == pytest.approx(whole["length_m"], abs=2e-3)
        assert all(k["gradient"] == pytest.approx(whole["gradient"], abs=0.05) for k in listed["links"])
        await ok(session, "history.undo")


async def test_a_preview_lays_a_node_over_the_ground_and_an_outfall_keeps_its_height():
    session, design_id = await cut_session()
    over = {"from": "surface", "value": -1.5}
    beside = at("", 0.0, 0.0, id="x", e=E0 + 100.0, n=N0 + 300.0, invert=over)
    reply, _blobs = await call(session, "drainage.preview", {"nodes": [beside], "seq": 1})
    assert reply["nodes"][0]["node"]["invert"] == {"from": "absolute", "value": LEVEL + CUT - 1.5}
    assert (await refused(session, "drainage.add_path", {"nodes": [beside]})).key == "drainage.bad_level"
    end = at(design_id, 100.0, kind="outfall")
    await ok(session, "drainage.add_path", {"nodes": [end]})
    node = (await ok(session, "drainage.list"))["nodes"][0]
    assert node["node"]["invert"] == {"from": "absolute", "value": pytest.approx(LEVEL - 2.0)}


async def test_a_depth_from_the_ground_needs_ground(monkeypatch):
    session, _design_id = await bend_session((E0, N0))
    use_ground(monkeypatch, lambda e, n: np.full(np.asarray(e).shape, np.nan))
    beside = at("", 0.0, 0.0, id="x", e=E0, n=N0, invert={"from": "surface", "value": -1.5})
    reply, _blobs = await call(session, "drainage.preview", {"nodes": [beside], "seq": 1})
    assert reply["error"]["key"] == "drainage.no_ground"


async def test_the_full_check_run_has_the_familys_rows_and_issues():
    session, design_id = await cut_session()
    await ok(session, "drainage.add_path", {"nodes": [at(design_id, 100.0)]})
    await ok(session, "drainage.from_sections", {"alignment_id": design_id, "side": "L"})
    await ok(session, "checks.run")
    issues = [i for i in (await ok(session, "checks.issues"))["issues"] if i["family"] == "drainage"]
    assert sorted(i["check"] for i in issues) == [checks.LOW_POINT, checks.NO_OUTLET]
    low = next(i for i in issues if i["check"] == checks.LOW_POINT)
    assert low["s_from"] == pytest.approx(300.0) and "water stands" in low["message"]
    ran = {rule.check for rule in session.project.check_result.result.rules}
    assert set(checks.KEYS) <= ran


async def test_a_section_cuts_the_drainage_and_the_scene_names_its_elements():
    session, design_id = await cut_session()
    made = await network(session, design_id)
    ditch = {"kind": "ditch", "part": "ditch_lined", "from_id": made["node_ids"][0], "to_id": "x"}
    joint = at(design_id, 280.0, id="x", kind="joint", invert={"from": "track", "value": -1.5})
    await ok(session, "drainage.add_path", {"nodes": [joint], "links": [ditch]})
    section = await ok(session, "corridor.section", {"design_id": design_id, "station": 200.0})
    parts = {part["part"]: np.array(part["polygon"]) for part in section["drainage"]}
    assert set(parts) == {"trench", "surround", "pipe", "bore"}
    assert parts["bore"][:, 0].mean() == pytest.approx(4.0, abs=1e-3)
    shaft = await ok(session, "corridor.section", {"design_id": design_id, "station": 180.0})
    assert {"shaft", "cover"} <= {part["part"] for part in shaft["drainage"]}

    reply, blobs = await call(session, "drainage.scene")
    kinds = [group["kind"] for group in reply["groups"]]
    assert {"lining", "flow", "trench", "pipe", "manhole", "outfall", "arrow"} <= set(kinds)
    owners = set()
    for index, group in enumerate(reply["groups"]):
        assert blobs[f"vertices_{index}"].dtype == np.float32
        assert np.abs(blobs[f"vertices_{index}"][:, [0, 2]]).max() <= 256.0 + 70.0
        faces = blobs[f"indices_{index}"].reshape(-1, 3)
        corners = blobs[f"vertices_{index}"][faces].astype(np.float64)
        normals = blobs[f"normals_{index}"][faces].sum(axis=1)
        turned = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        assert (np.einsum("ij,ij->i", turned, normals) < 0.0).mean() > 0.99, group["kind"]  # clockwise
        at_index = 0
        for element in group["elements"]:
            assert element["first_index"] == at_index
            at_index += element["index_count"]
            owners.add(element["id"])
        assert at_index == group["index_count"]
    assert owners >= {*made["link_ids"], *made["node_ids"]}


# --- the preview -------------------------------------------------------------------------------------------


async def test_a_preview_answers_the_node_and_its_links_and_a_newer_one_supersedes_it():
    session, design_id = await cut_session()
    made = await network(session, design_id)
    listed = await ok(session, "drainage.list")
    b = next(n for n in listed["nodes"] if n["id"] == made["node_ids"][1])["node"]
    ghost = {"nodes": [b | {"y": 6.0}], "seq": 5}
    reply, blobs = await call(session, "drainage.preview", ghost)
    assert [n["id"] for n in reply["nodes"]] == [made["node_ids"][1]]
    assert {k["id"] for k in reply["links"]} == set(made["link_ids"][:2])
    assert reply["links"][0]["length_m"] > 60.0 and reply["groups"] and blobs
    assert (await ok(session, "drainage.list"))["nodes"] == listed["nodes"]  # nothing is stored
    old, _blobs = await call(session, "drainage.preview", ghost | {"seq": 4})
    assert old["superseded"] is True
    fresh = {"nodes": [at(design_id, 300.0, id="new")], "links": [pipe("new", made["node_ids"][0], id="k")]}
    reply, _blobs = await call(session, "drainage.preview", fresh | {"seq": 6})
    assert [k["id"] for k in reply["links"]] == ["k"] and reply["links"][0]["gradient"] is not None
    tied = {"id": "k2", "course": "along", "kind": "drain", "part": "drain_150"}
    path = {"nodes": [at(design_id, 300.0, id="p"), at(design_id, 280.0, id="q")]}
    kept = await ok(session, "drainage.add_path", path | {"links": [pipe("p", "q") | tied]})
    off = {"alignment_id": "", "e": E0, "n": N0, "invert": {"from": "absolute", "value": 198.0}}
    apart = {"nodes": [at(design_id, 0.0) | off | {"id": kept["node_ids"][0]}], "seq": 7}
    reply, _blobs = await call(session, "drainage.preview", apart)
    assert reply["links"][0]["reason"] == "lost_track" and reply["links"][0]["gradient"] is None
    wrong = {"nodes": [at(design_id, 9e4, id="new")], "seq": 8}
    reply, _blobs = await call(session, "drainage.preview", wrong)
    assert reply["error"]["key"] == "drainage.station_outside"


async def test_a_drag_of_one_node_among_200_links_is_previewed_within_a_frame():
    session, design_id = await cut_session()
    nodes = [
        at(
            design_id,
            20.0 + 2.8 * k,
            y=6.0 if k % 2 else 4.0,
            id=f"n{k}",
            kind="outfall" if k == 0 else "manhole",
        )
        for k in range(201)
    ]
    links = [pipe(f"n{k + 1}", f"n{k}") for k in range(200)]
    made = await ok(session, "drainage.add_path", {"nodes": nodes, "links": links})
    held = nodes[100] | {"id": made["node_ids"][100]}
    samples = []
    for k in range(60):
        params = {"nodes": [held | {"y": 4.0 + 0.05 * k}], "seq": k + 1}
        start = time.perf_counter()
        reply, _blobs = await call(session, "drainage.preview", params)
        samples.append((time.perf_counter() - start) * 1000.0)
        assert len(reply["links"]) == 2
        await asyncio.sleep(0)
    print(f"preview median {np.median(samples):.2f} ms, max {max(samples):.2f} ms")
    assert_within_budget(samples[5:], 16.0, "drainage preview")


# --- refusals ----------------------------------------------------------------------------------------------


async def test_the_commands_refuse_what_they_cannot_keep():
    session, design_id = await bend_session((E0, N0))
    made = await network(session, design_id)
    a, b, _c, _o = made["node_ids"]

    async def add(nodes=(), links=()) -> str:
        params = {"nodes": list(nodes), "links": list(links)}
        return (await refused(session, "drainage.add_path", params)).key

    async def one(**rest) -> str:
        return await add([at(design_id, 100.0) | rest])

    assert await add() == "drainage.element_count"
    assert await one(kind="well") == "drainage.bad_kind"
    assert await one(part="") == "drainage.part_needed"
    assert await one(part="none") == "drainage.unknown_part"
    assert await one(part="pipe_300") == "drainage.wrong_part"
    assert await one(parameters={"depth": 1.0}) == "drainage.parameter_unknown"
    assert await one(alignment_id="none") == "drainage.no_track"
    assert await one(s=99_999.0) == "drainage.station_outside"
    assert await one(invert={"from": "sky"}) == "drainage.bad_level"
    assert await one(alignment_id="", invert={"from": "track"}) == "drainage.level_needs_track"
    assert await one(name="x" * 300) == "drainage.bad_name"
    assert await add([at(design_id, 1.0, id="x"), at(design_id, 2.0, id="x")]) == "drainage.id_taken"

    async def joined(**rest) -> str:
        return await add(links=[pipe(a, b) | rest])

    assert await joined(to_id="none") == "drainage.unknown_node"
    assert await joined(to_id=a) == "drainage.same_ends"
    assert await joined(course="loop") == "drainage.bad_course"
    assert await joined(points=[[0.0, 0.0]]) == "drainage.no_points"
    assert await joined(drop_to_m=-1.0) == "drainage.bad_number"
    assert await joined(kind="section_ditch", part="") == "drainage.bad_side"
    assert await joined(kind="culvert", part="", structure_id="none") == "drainage.unknown_culvert"
    free = at("", 0.0, id="f", e=E0, n=N0, invert={"from": "absolute", "value": 1.0})
    assert await add([free], [pipe("f", a, course="along")]) == "drainage.not_on_one_track"

    async def key(method: str, params: dict) -> str:
        return (await refused(session, method, params)).key

    assert await key("drainage.delete", {"ids": []}) == "drainage.nothing_to_delete"
    assert await key("drainage.delete", {"ids": [b]}) == "drainage.node_in_use"
    assert await key("drainage.delete", {"ids": [a], "join": True}) == "drainage.cannot_join"
    assert await key("drainage.delete", {"ids": ["none"]}) == "drainage.unknown"
    where = {"link_id": made["link_ids"][0], "node": at(design_id, 0.0)}
    assert await key("drainage.insert_node", where | {"at_m": 60.0}) == "drainage.off_the_link"
    ditches = {"alignment_id": design_id}
    assert await key("drainage.from_sections", ditches) == "drainage.build_corridor"
    assert await key("drainage.from_sections", {"alignment_id": "none"}) == "drainage.no_track"
    await ok(session, "drainage.delete", {"ids": [a, made["link_ids"][0]]})


# --- the repairs of the review ------------------------------------------------------------------------------


def free(name: str, e: float, n: float, level: float, kind: str = "manhole", **rest) -> dict:
    return at("", 0.0, 0.0, kind, id=name, e=E0 + e, n=N0 + n, invert=ABSOLUTE | {"value": level}, **rest)


ABSOLUTE = {"from": "absolute"}


async def test_a_free_node_without_a_place_and_a_link_that_is_too_long_are_refused():
    session, design_id = await cut_session()
    made = await network(session, design_id)
    a = made["node_ids"][0]
    nowhere = {k: v for k, v in free("x", 0.0, 0.0, 198.0).items() if k not in ("e", "n")}
    for lacking in (nowhere, nowhere | {"e": E0}):
        params = {"nodes": [lacking], "links": [pipe("x", a)]}
        assert (await refused(session, "drainage.add_path", params)).key == "drainage.no_place"
        assert (await call(session, "drainage.preview", params | {"seq": 1}))[0]["error"]["key"] == (
            "drainage.no_place"
        )
    origin = {"nodes": [nowhere | {"e": 0.0, "n": 0.0}], "links": [pipe("x", a)]}
    error = await refused(session, "drainage.add_path", origin)
    assert error.key == "drainage.link_too_long" and error.message_args["length"] > 1e6
    assert (await call(session, "drainage.preview", origin | {"seq": 2}))[0]["error"]["key"] == error.key
    bent = {"kind": "ditch", "part": "ditch_trapezoid", "from_id": "x", "to_id": "y"}
    path = {"nodes": [free("x", 0, 0, 199.0), free("y", 9.0, 0, 198.0)]}
    path["links"] = [bent | {"points": [[E0, N0 + 6000.0]]}]
    assert (await refused(session, "drainage.add_path", path)).key == "drainage.link_too_long"
    aside = {"nodes": [at(design_id, 0.0, 1e7, id="x"), at(design_id, 900.0, 4.0, id="y")]}
    aside["links"] = [pipe("x", "y", kind="drain", part="drain_150")]
    assert (await refused(session, "drainage.add_path", aside)).key == "drainage.link_too_long"
    moved = nowhere | {"e": 0.0, "n": 0.0, "id": a}
    assert (await refused(session, "drainage.set_node", {"id": a, "node": moved})).key == (
        "drainage.link_too_long"
    )
    drag, _blobs = await call(session, "drainage.preview", {"nodes": [moved], "seq": 3})
    assert drag["error"]["key"] == "drainage.link_too_long"
    ends = [free(k, e, 0.0, 190.0) for k, e in (("p", 0.0), ("q", 7000.0), ("r", 14000.0))]
    long = await ok(session, "drainage.add_path", {"nodes": ends, "links": [pipe("p", "q"), pipe("q", "r")]})
    join = {"ids": [long["node_ids"][1]], "join": True}
    assert (await refused(session, "drainage.delete", join)).key == "drainage.link_too_long"


async def test_a_link_across_the_country_in_a_file_is_listed_and_drawn_in_bounded_steps(tmp_path):
    session, design_id = await cut_session()
    made = await network(session, design_id)
    row = session.project.design[made["node_ids"][0]]
    far = drainage_rows.node_of(row.data)
    far = replace(far, node=replace(far.node, alignment_id="", invert=Level("absolute", 198.0)))
    session.project.design[row.id] = replace(row, data=drainage_rows.node_text(far))
    network_now = network_of(session.project, None)
    assert max(len(laid.line) for laid in network_now.layout.links.values()) <= MAX_STEPS + 2
    listed = await ok(session, "drainage.list")
    assert max(k["length_m"] for k in listed["links"]) > 1e6
    reply, _blobs = await call(session, "drainage.scene")
    assert sum(g["vertex_count"] for g in reply["groups"]) < 2_000_000
    assert sum(g["vertex_count"] for g in reply["groups"] if g["kind"] == "arrow") <= 4 * (500 + 10)
    assert (await ok(session, "corridor.section", {"design_id": design_id, "station": 150.0}))["drainage"]


async def test_a_project_without_drainage_is_answered_before_any_corridor_is_read(monkeypatch):
    session, design_id = await cut_session()
    read = []
    own = drainage_views.corridor_reads
    monkeypatch.setattr(drainage_views, "corridor_reads", lambda *a: read.append("ends") or own(*a))
    monkeypatch.setattr(drainage_views, "network_of", lambda *a, **k: read.append("network"))
    listed = await ok(session, "drainage.list")
    assert read == [] and listed["ditch_ends"] == () and listed["nodes"] == ()
    assert listed["revision"] == session.project.revision and len(listed["parts"]) == len(builtin_parts())
    assert listed["not_checked"] == () and listed["issues"] == ()
    drawing = await ok(session, "drainage.list", {"ditch_ends": True})
    assert read == ["ends"] and len(drawing["ditch_ends"]) == 6


@pytest.mark.parametrize("course", ["along", "straight"])
async def test_a_node_is_put_where_the_link_was_clicked_also_on_a_tight_curve(course):
    session, _bend = await bend_session((E0, N0))
    plan = [(0.0, 0.0, None), (0.0, 200.0, 60.0), (200.0, 200.0, None)]
    design = {
        "name": "Loop",
        "pis": [{"e": E0 + e, "n": N0 + n, "radius": r} for e, n, r in plan],
        "vpis": [{"station": 0.0, "height": 200.0}, {"station": 300.0, "height": 200.0}],
    }
    design_id = (await ok(session, "design.create", design))["design_id"]
    ends = [at(design_id, 60.0, 2.0, id="a"), at(design_id, 300.0, 40.0, id="b")]
    drain = pipe("a", "b", kind="drain", part="drain_150", course=course)
    made = await ok(session, "drainage.add_path", {"nodes": ends, "links": [drain]})
    laid = network_of(session.project, None).layout.links[made["link_ids"][0]]
    for share in (0.1, 0.35, 0.5, 0.8):
        clicked = laid.at(share * laid.length)[0]
        beside = {"e": float(clicked[0]) + 0.02, "n": float(clicked[1]) - 0.02, "node": {"kind": "joint"}}
        new = await ok(session, "drainage.insert_node", {"link_id": made["link_ids"][0], **beside})
        node = next(n for n in (await ok(session, "drainage.list"))["nodes"] if n["id"] == new["node_id"])
        assert np.hypot(node["e"] - clicked[0], node["n"] - clicked[1]) < 0.05
        assert node["invert"] == pytest.approx(clicked[2], abs=1e-3)
        await ok(session, "history.undo")
    end = {"e": ends_of(laid)[0], "n": ends_of(laid)[1], "node": {"kind": "joint"}}
    new = await ok(session, "drainage.insert_node", {"link_id": made["link_ids"][0], **end})
    rows = (await ok(session, "drainage.list"))["links"]
    assert min(k["length_m"] for k in rows) == pytest.approx(0.5, abs=0.02)  # not on the end itself
    lacking = {"link_id": made["link_ids"][0], "node": {"kind": "joint"}}
    assert (await refused(session, "drainage.insert_node", lacking)).key == "drainage.where_on_link"
    half = lacking | {"e": E0}
    assert (await refused(session, "drainage.insert_node", half)).key == "drainage.where_on_link"


def ends_of(laid) -> tuple[float, float]:
    return float(laid.line[-1, 0]), float(laid.line[-1, 1])


async def test_a_joined_link_says_that_it_lost_a_corner():
    session, design_id = await cut_session()
    nodes = [free("a", 0, -80, 200.0), free("b", 40, -80, 199.0), free("c", 40, -120, 198.0)]
    nodes += [free("d", 40, -160, 197.0), free("e", 90, -160, 196.0)]
    links = [pipe(x, y) for x, y in ("ab", "bc", "cd", "de")]
    made = await ok(session, "drainage.add_path", {"nodes": nodes, "links": links})
    _a, b, c, d, _e = made["node_ids"]
    first = made["link_ids"][0]
    straight = await ok(session, "drainage.delete", {"ids": [c], "join": True})
    assert straight["straightened"] == ()
    corner = await ok(session, "drainage.delete", {"ids": [d, b], "join": True})
    assert corner["straightened"] == (first,) and set(corner["ids"]) > {b, d}
    (row,) = (await ok(session, "drainage.list"))["links"]
    assert row["id"] == first and row["length_m"] == pytest.approx(np.hypot(90.0, 80.0))
    beside = [at(design_id, s, y, id=f"s{s:.0f}") for s, y in ((50.0, 4.0), (100.0, 9.0), (150.0, 4.0))]
    drains = [pipe(x, y, kind="drain", part="drain_150") for x, y in (("s150", "s100"), ("s100", "s50"))]
    path = await ok(session, "drainage.add_path", {"nodes": beside, "links": drains})
    reply = await ok(session, "drainage.delete", {"ids": [path["node_ids"][1]], "join": True})
    assert reply["straightened"] == (path["link_ids"][0],)


@pytest.mark.parametrize(
    ("first", "last", "expected"),
    [("absolute", "absolute", "absolute"), ("track", "track", "track"), ("ditch", "ditch", "ditch")]
    + [("track", "absolute", "track")],
)
async def test_a_node_between_two_takes_the_kind_of_level_they_have(first, last, expected):
    session, design_id = await cut_session()
    value = {"absolute": 197.5, "track": -2.0, "ditch": 0.0}
    nodes = [
        at(design_id, s, 5.0, id=name, invert={"from": basis, "value": value[basis]})
        for name, s, basis in (("a", 240.0, first), ("b", 180.0, last))
    ]
    made = await ok(session, "drainage.add_path", {"nodes": nodes, "links": [pipe("a", "b")]})
    link = made["link_ids"][0]

    async def levels() -> dict[str, float]:
        return {n["id"]: n["invert"] for n in (await ok(session, "drainage.list"))["nodes"]}

    held = await levels()
    middle = (held[made["node_ids"][0]] + held[made["node_ids"][1]]) / 2.0
    half = (await ok(session, "drainage.list"))["links"][0]["length_m"] / 2.0
    new = await ok(
        session, "drainage.insert_node", {"link_id": link, "at_m": half, "node": {"kind": "joint"}}
    )
    node = next(n for n in (await ok(session, "drainage.list"))["nodes"] if n["id"] == new["node_id"])
    assert node["node"]["alignment_id"] == design_id
    assert node["node"]["invert"]["from"] == expected
    assert node["invert"] == pytest.approx(middle, abs=1e-6)
    if expected == "absolute":
        edit = {"kind": "move_vpi", "index": 0, "height": 210.0}
        await ok(session, "design.edit", {"design_id": design_id, "edit": edit})
        assert (await levels())[new["node_id"]] == pytest.approx(middle, abs=1e-6)

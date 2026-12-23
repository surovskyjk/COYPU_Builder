"""T-203 in the server: the objects the gauge and clash checks read, built from the document, and their live
checks in the reply of every placement, generator and structure command.

- **The objects.** A placed object's boxes come from its item's bounds, kept by mesh key beside the mesh; a
  generator's outputs share its id as their group and never clash with each other; a platform is its section
  swept over its stations; a bridge its deck below the formation.
- **Live checks.** `object.place`, `object.move`, `object.delete`, `generator.create` and `structure.place`
  reply with the issues of the span they touched, and that span (`checks.ranges`): the reply equals the full
  run restricted to it.
- **Criterion 9, in the backend.** A pack loaded from a file gives a radius issue, a gauge infringement and a
  clash, each linked to its object or design.
- **Criterion 10.** On Kralupy with the example systems, a live gauge and clash check of a 2 km span, the full
  run and an `object.move` commit stay within their budgets.
"""

from __future__ import annotations

import time
from importlib import resources
from typing import Any

import numpy as np
import pytest

from coypu_design.checks import registry, restrict, run
from coypu_design.checks.clash import CLASH
from coypu_design.checks.clearance import GAUGE
from coypu_design.checks.junctions import IN_TRANSITION, SPACING
from coypu_design.checks.objects import GENERATED, PLACED, PLATFORM, STRUCTURE, CheckObject, world_boxes
from coypu_design.placement.pose import as_matrix
from coypu_server import check_objects, check_view, placement_cache, placement_scene
from coypu_server.session import Session
from fixtures.synthetic.placement import bend_session, ok
from fixtures.synthetic.project_wire import KRALUPY_COYPU
from fixtures.synthetic.systems import activate, rule_params
from timing_budget import assert_median_within_budget, assert_within_budget, measuring

GAUGE_CHECK = GAUGE.id
CLASH_CHECK = CLASH.id
MAST = "catenary_mast_h"  # 0.3 m square, 8 m tall, standing on its base
ASSEMBLY = "catenary_mast_assembly"  # a mast with its arm and fittings: several items in one definition
STRAIGHT_S = 300.0  # the bend's first straight runs to about 1000 m
LIVE_BUDGET_MS = 30.0  # contract item 6: a live gauge and clash check of a 2 km span
FULL_BUDGET_MS = 2000.0  # contract item 6: the full run
COMMIT_BUDGET_MS = 300.0  # ADR 0021: the commit with its live checks
SPAN_M = 2000.0
SAMPLES = 10


def _example_text() -> str:
    path = resources.files("coypu_design.rules") / "catalogue" / "example_heavy_rail.yaml"
    return path.read_bytes().decode("utf-8")


def _lrs(design_id: str, s: float, y: float) -> dict[str, Any]:
    return {"kind": "lrs", "alignment_id": design_id, "s": s, "y": y}


def _of(reply: dict[str, Any], check: str) -> list[dict[str, Any]]:
    return [issue for issue in reply["checks"]["issues_in_span"] if issue["check"] == check]


def _span(reply: dict[str, Any]) -> list[tuple[str, float, float]]:
    return [(item["design_id"], item["s_from"], item["s_to"]) for item in reply["checks"]["ranges"]]


def _restricted(session: Session, reply: dict[str, Any]) -> list:
    """The full run of the document now, restricted to the reply's span."""
    project = session.project
    view = check_view.session_view(project)
    return list(restrict(run(view, check_view.active_packs(project)), view, _span(reply)))


async def _bend() -> tuple[Session, str]:
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    return session, design_id


# --- the objects ------------------------------------------------------------------------------------------


async def test_a_placed_masts_box_comes_from_its_items_bounds_cached_by_mesh_key(monkeypatch):
    session, design_id = await _bend()
    calls: list[str] = []
    original = placement_cache.item_bounds

    def counted(*args, **kwargs):
        calls.append("bounds")
        return original(*args, **kwargs)

    monkeypatch.setattr(placement_cache, "item_bounds", counted)
    first = await ok(session, "object.place", {"ref": MAST, "placement": _lrs(design_id, STRAIGHT_S, 3.0)})
    await ok(session, "object.place", {"ref": MAST, "placement": _lrs(design_id, STRAIGHT_S + 60.0, 3.0)})
    objects = {obj.id: obj for obj in check_view.session_view(session.project).objects()}
    assert len(calls) == 1  # two masts of one mesh key: their bounds are worked out once
    mast = objects[first["object_id"]]
    assert mast.kind == PLACED and mast.group is None and mast.category == "structure_part"
    (box,) = mast.boxes
    assert sorted(box.half) == pytest.approx([0.15, 0.15, 4.0], abs=1e-6)
    s_from, s_to = mast.stations[design_id]
    assert s_from == pytest.approx(STRAIGHT_S - 0.15, abs=1e-3) and s_to == pytest.approx(
        STRAIGHT_S + 0.15, abs=1e-3
    )


async def test_each_box_of_an_assemblys_array_is_its_instances_bounds_placed_by_its_pose():
    session, design_id = await _bend()
    spec = {"kind": "array", "alignment": design_id, "s_from": 50.0, "s_to": 450.0, "spacing": 50.0}
    await ok(
        session, "generator.create", {"kind": "array", "ref": ASSEMBLY, "spec": {**spec, "offset_y": 3.5}}
    )
    project = session.project
    built = {obj.id: obj for obj in check_view.session_view(project).objects()}
    library = placement_scene.Library(project)
    rows = placement_scene.objects_of(project)
    flats = [library.flattened(record.ref, record.refs, record.parameter_map()) for _row, record in rows]
    world, placed = placement_scene.poses(
        project,
        [(record.placement, flat.root.follows) for (_row, record), flat in zip(rows, flats, strict=True)],
    )
    assert len(rows) == 9 and placed.all()
    for (row, _record), flat, pose in zip(rows, flats, world, strict=True):
        expected = []
        for instance in flat.instances:
            item = library.parsed(library.record(instance.item_hash))
            bounds = placement_cache.local_bounds(item, instance.parameters)
            expected.extend(world_boxes(pose @ as_matrix(instance.local_transform), bounds))
        boxes = built[row.id].boxes
        assert len(expected) > 1 and len(boxes) == len(expected)
        for box, want in zip(boxes, expected, strict=True):
            assert box.centre == pytest.approx(want.centre, abs=1e-9)
            assert np.asarray(box.axes) == pytest.approx(np.asarray(want.axes), abs=1e-12)
            assert box.half == pytest.approx(want.half, abs=1e-12)
        assert built[row.id].arrays.centres == pytest.approx(np.array([b.centre for b in expected]), abs=1e-9)


def test_an_object_whose_origin_lies_on_anothers_attach_point_is_in_contact_with_it_both_ways():
    def built(name: str, origin: tuple[float, float, float], points: list[tuple[float, float, float]]):
        obj = CheckObject(name, name, PLACED, "structure_part")
        return check_objects.Built(obj, np.array(origin), np.array(points, dtype=np.float64).reshape(-1, 3))

    foundation = built("foundation", (100.0, 200.0, 0.0), [(100.0, 200.0, 1.2), (500.0, 0.0, 0.0)])
    on_it = built("mast", (100.0, 199.9996, 1.2), [])  # in the next 1 mm cell
    beside = built("signal", (100.0015, 200.0, 1.2), [])  # in a cell next to it, 1.5 mm off
    contacts = check_objects.contacts_of({"foundation": foundation, "mast": on_it, "signal": beside})
    assert contacts == {"foundation": frozenset({"mast"}), "mast": frozenset({"foundation"})}


async def test_a_generators_outputs_share_its_group_and_do_not_clash_with_each_other():
    session, design_id = await _bend()
    made = await ok(session, "generator.create", rule_params("example_catenary", [(design_id, 0.0, 900.0)]))
    generator_id = made["generator_id"]
    objects = check_view.session_view(session.project).objects()
    generated = [obj for obj in objects if obj.kind == GENERATED]
    assert len(generated) > 20
    assert {obj.group for obj in generated} == {generator_id}
    full = run(check_view.session_view(session.project), check_view.active_packs(session.project))
    assert [issue for issue in full.issues if issue.check == CLASH_CHECK] == []


async def test_a_platform_is_its_section_swept_and_a_bridge_its_deck_below_the_formation():
    session, design_id = await _bend()
    await ok(session, "generator.create", rule_params("example_platform", [(design_id, 200.0, 400.0)]))
    placed = await ok(
        session,
        "structure.place",
        {"alignment_id": design_id, "s_from": 600.0, "s_to": 700.0, "family": "bridge_beam_spans_max30"},
    )
    objects = check_view.session_view(session.project).objects()
    (platform,) = [obj for obj in objects if obj.kind == PLATFORM]
    assert platform.profile is not None and platform.profile.design_id == design_id
    assert (platform.profile.s_from, platform.profile.s_to) == pytest.approx((200.0, 400.0), abs=1.0)
    (bridge,) = [obj for obj in objects if obj.kind == STRUCTURE]
    assert bridge.id == placed["structure_id"] and bridge.category == "bridge"
    assert bridge.profile is not None
    assert (bridge.profile.s_from, bridge.profile.s_to) == (600.0, 700.0)
    assert max(z for _y, z in bridge.profile.polygon) < 0.0  # the deck lies below the top of rail


async def test_the_full_run_reads_objects_detached_from_the_live_ones():
    session, design_id = await _bend()
    await ok(session, "object.place", {"ref": MAST, "placement": _lrs(design_id, STRAIGHT_S, 3.0)})
    live = check_view.session_view(session.project).objects()
    detached = check_view.session_view(session.project, detached=True).objects()
    assert [obj.id for obj in live] == [obj.id for obj in detached]
    for a, b in zip(live, detached, strict=True):
        assert a.stations is not b.stations
        assert a.stations[design_id] == pytest.approx(b.stations[design_id], abs=1e-12)


# --- live checks ------------------------------------------------------------------------------------------


async def test_a_mast_inside_the_gauge_is_an_issue_in_its_place_reply_and_moving_it_out_clears_it():
    session, design_id = await _bend()
    placed = await ok(session, "object.place", {"ref": MAST, "placement": _lrs(design_id, STRAIGHT_S, 1.8)})
    mast = placed["object_id"]
    (issue,) = _of(placed, GAUGE_CHECK)
    assert list(issue["objects"]) == [mast, design_id]
    assert issue["key"] == "checks.gauge_infringement" and issue["family"] == "clearance"
    assert issue["value"] == pytest.approx(
        -0.05, abs=1e-3
    )  # its face at 1.65 m, 0.05 m inside the 1.7 m outline
    assert issue["args"]["design"] == design_id and issue["args"]["object"] == mast
    ((span_design, s_from, s_to),) = _span(placed)
    assert span_design == design_id and s_from <= STRAIGHT_S <= s_to
    assert [item["id"] for item in placed["checks"]["issues_in_span"]] == [
        item.id for item in _restricted(session, placed)
    ]

    moved = await ok(session, "object.move", {"ids": [mast], "delta": {"dy": 1.5}})
    assert _of(moved, GAUGE_CHECK) == []
    assert any(design == design_id and a <= STRAIGHT_S <= b for design, a, b in _span(moved))
    assert [item["id"] for item in moved["checks"]["issues_in_span"]] == [
        item.id for item in _restricted(session, moved)
    ]
    deleted = await ok(session, "object.delete", {"ids": [mast]})
    assert list(deleted["checks"]["issues_in_span"]) == []
    assert any(design == design_id and a <= STRAIGHT_S <= b for design, a, b in _span(deleted))


async def test_a_second_mast_0_2_m_from_the_first_is_a_clash_in_its_place_reply():
    session, design_id = await _bend()
    first = await ok(session, "object.place", {"ref": MAST, "placement": _lrs(design_id, STRAIGHT_S, 3.0)})
    assert list(first["checks"]["issues_in_span"]) == []
    second = await ok(
        session, "object.place", {"ref": MAST, "placement": _lrs(design_id, STRAIGHT_S + 0.2, 3.0)}
    )
    (issue,) = _of(second, CLASH_CHECK)
    assert sorted(issue["objects"]) == sorted([first["object_id"], second["object_id"]])
    assert issue["key"] == "checks.clash" and issue["family"] == "clashes"
    assert issue["value"] == pytest.approx(0.1, abs=1e-6)
    assert "overlap by 0.100 m" in issue["message"]


async def test_generator_and_structure_commands_reply_with_their_live_checks():
    session, design_id = await _bend()
    await ok(session, "object.place", {"ref": MAST, "placement": _lrs(design_id, 650.0, -1.8)})
    made = await ok(session, "generator.create", rule_params("example_platform", [(design_id, 200.0, 400.0)]))
    assert any(design == design_id and a <= 300.0 <= b for design, a, b in _span(made))
    bridge = await ok(
        session,
        "structure.place",
        {"alignment_id": design_id, "s_from": 600.0, "s_to": 700.0, "family": "bridge_beam_spans_max30"},
    )
    assert any(design == design_id and a <= 600.0 and b >= 700.0 for design, a, b in _span(bridge))
    assert [item["id"] for item in bridge["checks"]["issues_in_span"]] == [
        item.id for item in _restricted(session, bridge)
    ]
    assert {issue["check"] for issue in bridge["checks"]["issues_in_span"]} >= {GAUGE_CHECK}


async def test_without_a_widening_the_gauge_issue_says_the_outline_is_not_widened():
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    text = _example_text()
    plain = "\n".join(line for line in text.split("\n") if "gauge.widening" not in line)
    assert plain != text
    imported = await ok(
        session, "rules.import", {"text": plain.replace("name: example heavy rail", "name: plain")}
    )
    await ok(session, "rules.set_active", {"mode": "heavy_rail", "hash": imported["hash"]})
    placed = await ok(session, "object.place", {"ref": MAST, "placement": _lrs(design_id, STRAIGHT_S, 1.8)})
    (issue,) = _of(placed, GAUGE_CHECK)
    assert issue["args"]["widened"] == 0
    assert issue["message"].endswith(check_view.UNWIDENED)


# --- criterion 9: a pack from a file ----------------------------------------------------------------------


async def test_a_pack_loaded_from_a_file_gives_a_radius_issue_a_gauge_infringement_and_a_clash(tmp_path):
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    text = _example_text()
    raised = text.replace("name: example heavy rail", "name: file pack")
    for radius in ("radius.min: 250 m", "radius.min: 500 m", "radius.min: 1000 m"):
        raised = raised.replace(radius, "radius.min: 600 m")  # the bend's last curve is R 500
    path = tmp_path / "file_pack.yaml"
    path.write_bytes(raised.encode("utf-8"))
    imported = await ok(session, "rules.import", {"text": path.read_bytes().decode("utf-8")})
    await ok(session, "rules.set_active", {"mode": "heavy_rail", "hash": imported["hash"]})
    gauge = await ok(session, "object.place", {"ref": MAST, "placement": _lrs(design_id, STRAIGHT_S, 1.8)})
    a = await ok(session, "object.place", {"ref": MAST, "placement": _lrs(design_id, 500.0, 3.0)})
    b = await ok(session, "object.place", {"ref": MAST, "placement": _lrs(design_id, 500.2, 3.0)})
    await ok(session, "checks.run")
    issues = (await ok(session, "checks.issues"))["issues"]
    radius = [issue for issue in issues if issue["check"] == "radius.min"]
    assert radius and all(list(issue["objects"]) == [design_id] for issue in radius)
    (infringement,) = [issue for issue in issues if issue["check"] == GAUGE_CHECK]
    assert list(infringement["objects"]) == [gauge["object_id"], design_id]
    (clash,) = [issue for issue in issues if issue["check"] == CLASH_CHECK]
    assert sorted(clash["objects"]) == sorted([a["object_id"], b["object_id"]])


# --- criterion 10: Kralupy with the example systems ------------------------------------------------------


async def _kralupy_systems() -> tuple[Session, str, str]:
    """Kralupy derived, a parallel track 4 m to its left, the heavy-rail example pack, catenary and signals on
    both tracks, a platform on each at 5000 to 5300 m and a bridge at 8000 to 8200 m on the first."""
    session = Session(session_id="kralupy systems", expected_token=None, hello_received=True)
    await ok(session, "project.new", {"crs": "EPSG:5514"})
    await ok(session, "import.coypu", {"path": str(KRALUPY_COYPU), "profile_idealised": False})
    alignment_id = (await ok(session, "project.get"))["alignments"][0]["alignment_id"]
    d1 = (await ok(session, "design.derive", {"alignment_id": alignment_id}))["design_id"]
    d2 = (await ok(session, "design.add_parallel", {"reference_id": d1, "side": 1, "rule": {"d": 4.0}}))[
        "design_id"
    ]
    await activate(session, "heavy_rail")
    for design_id, side in ((d1, -1), (d2, 1)):
        end = check_view.session_view(session.project).evaluation(design_id).alignment.station_end
        for rule in ("example_catenary", "example_signals"):
            params = rule_params(rule, [(design_id, 0.0, end - 50.0)], side=side)
            if rule == "example_catenary":  # masts left inside the platform by hand: the clashes to find
                offsets = [{"design": design_id, "s_from": 5000.0, "s_to": 5300.0, "offset": 3.0}]
                params["spec"]["inputs"]["offsets"] = offsets
            await ok(session, "generator.create", params)
        await ok(
            session,
            "generator.create",
            rule_params("example_platform", [(design_id, 5000.0, 5300.0)], side=side),
        )
    await ok(
        session,
        "structure.place",
        {"alignment_id": d1, "s_from": 8000.0, "s_to": 8200.0, "family": "bridge_beam_spans_max30"},
    )
    return session, d1, d2


@pytest.fixture(scope="module")
def kralupy_systems():
    """Kralupy derived, a parallel track 4 m to its left, the heavy-rail example pack, catenary and signals on
    both tracks, a platform on each at 5000 to 5300 m and a bridge at 8000 to 8200 m on the first."""
    import asyncio

    return asyncio.run(_kralupy_systems())


def test_kralupy_with_systems_finds_its_clashes_and_meets_the_live_and_full_budgets(
    kralupy_systems, monkeypatch
):
    session, d1, _d2 = kralupy_systems
    project = session.project
    packs = check_view.active_packs(project)
    objects = check_view.session_view(project).objects()
    kinds = {obj.kind for obj in objects}
    assert {GENERATED, PLATFORM, STRUCTURE} <= kinds and len(objects) > 1000
    full_ms: list[float] = []
    with measuring():
        for _ in range(3):
            started = time.perf_counter()
            full = run(check_view.session_view(project, detached=True), packs, None, memo=project.check_memo)
            full_ms.append((time.perf_counter() - started) * 1000.0)
    clashes = [issue for issue in full.issues if issue.check == CLASH_CHECK]
    by_id = {obj.id: obj for obj in objects}
    # the masts of each track stand inside its platform, and the bridge's deck meets the mast foundations
    assert {frozenset(by_id[i].kind for i in issue.objects) for issue in clashes} >= {
        frozenset({GENERATED, PLATFORM}),
        frozenset({GENERATED, STRUCTURE}),
    }
    assert_median_within_budget(full_ms, FULL_BUDGET_MS, "full run of Kralupy with the example systems")

    monkeypatch.setattr(registry, "checks", lambda: (GAUGE, CLASH))
    end = check_view.session_view(project).evaluation(d1).alignment.station_end
    starts = np.linspace(0.0, end - SPAN_M, SAMPLES + 1)
    run(check_view.session_view(project), packs, [(d1, 0.0, SPAN_M)], memo=project.check_memo)
    live_ms: list[float] = []
    with measuring():
        for start in starts[1:]:
            started = time.perf_counter()
            span = [(d1, float(start), float(start) + SPAN_M)]
            live = run(check_view.session_view(project), packs, span, memo=project.check_memo)
            live_ms.append((time.perf_counter() - started) * 1000.0)
            expected = restrict(full, check_view.session_view(project), span)
            assert [issue.id for issue in live.issues] == [
                issue.id for issue in expected if issue.check in (GAUGE_CHECK, CLASH_CHECK)
            ]
    assert_within_budget(live_ms, LIVE_BUDGET_MS, "live gauge and clash check of a 2 km span", inclusive=True)


JUNCTION_FAMILY = "heavy_rail_turnout_r300_1in9"
# a kilometre apart, short of the platform at 5000 m and the bridge at 8000 m
JUNCTION_STATIONS = (2000.0, 3000.0)
JUNCTION_CHECKS = (GAUGE, CLASH, SPACING, IN_TRANSITION)


@pytest.fixture(scope="module")
def kralupy_junctions():
    """Kralupy with its systems and two turnouts on the first track, placed through `junction.place`."""
    import asyncio

    async def build() -> tuple[Session, str, str]:
        session, d1, d2 = await _kralupy_systems()
        for station in JUNCTION_STATIONS:
            placement = {"main": d1, "station": station}
            await ok(session, "junction.place", {"family": JUNCTION_FAMILY, "placement": placement})
        return session, d1, d2

    return asyncio.run(build())


def test_kralupy_live_gauge_clash_and_junction_checks_meet_the_live_budget(kralupy_junctions, monkeypatch):
    session, d1, _d2 = kralupy_junctions
    project = session.project
    packs = check_view.active_packs(project)
    assert len(check_view.junction_extents(project)) >= len(JUNCTION_STATIONS)
    full = run(check_view.session_view(project, detached=True), packs, None, memo=project.check_memo)
    monkeypatch.setattr(registry, "checks", lambda: JUNCTION_CHECKS)
    end = check_view.session_view(project).evaluation(d1).alignment.station_end
    starts = np.linspace(0.0, end - SPAN_M, SAMPLES + 1)
    run(check_view.session_view(project), packs, [(d1, 0.0, SPAN_M)], memo=project.check_memo)
    live_ms: list[float] = []
    kept = {check.id for check in JUNCTION_CHECKS}
    with measuring():
        for start in starts[1:]:
            started = time.perf_counter()
            span = [(d1, float(start), float(start) + SPAN_M)]
            live = run(check_view.session_view(project), packs, span, memo=project.check_memo)
            live_ms.append((time.perf_counter() - started) * 1000.0)
            expected = restrict(full, check_view.session_view(project), span)
            assert [issue.id for issue in live.issues] == [
                issue.id for issue in expected if issue.check in kept
            ]
    assert_within_budget(
        live_ms, LIVE_BUDGET_MS, "live gauge, clash and junction checks of a 2 km span", inclusive=True
    )


def test_an_object_move_on_kralupy_with_systems_commits_within_its_budget(kralupy_systems):
    import asyncio

    session, d1, _d2 = kralupy_systems
    mast = next(
        obj
        for obj in check_view.session_view(session.project).objects()
        if obj.kind == GENERATED and obj.category == "structure_part" and d1 in obj.stations
    )

    async def moves() -> list[float]:
        times: list[float] = []
        for step in range(SAMPLES + 1):
            started = time.perf_counter()
            reply = await ok(
                session, "object.move", {"ids": [mast.id], "delta": {"dy": 0.5 if step % 2 else -0.5}}
            )
            elapsed = (time.perf_counter() - started) * 1000.0
            assert reply["checks"] is not None and reply["checks"]["ranges"]
            if step:  # the first move fills the caches
                times.append(elapsed)
        return times

    with measuring():
        times = asyncio.run(moves())
    assert_within_budget(
        times, COMMIT_BUDGET_MS, "object.move with its live checks on Kralupy", inclusive=True
    )
    assert check_objects.cache_of(session.project).built is not None

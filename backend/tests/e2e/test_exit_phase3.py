"""T-204, the Phase 3 exit rehearsal: a station, objects, rules, a bridge, live checks and one saved project
(P3-1 to P3-8), over the wire.

P3-1 to P3-5, P3-7 and P3-8 share one Kralupy station project, built by `_ready` and saved and reopened in new
backend processes as the steps say. P3-6 is a blank project of its own. Default selection: P3-6 (about two
backend starts). The rest is `slow`.
"""

from __future__ import annotations

import math
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio

from e2e.steps import (
    BENCH_OFFSET_M,
    BENCH_STATION,
    FENCE_OFFSET_M,
    FENCE_STATION,
    GROUND_MARGIN_M,
    MEASURE_TOL_M,
    SECTION_SINGLE,
    SIGNAL_OFFSET_M,
    SIGNAL_STATION,
    TRAM_ORIGIN,
    TRAM_SPACING_M,
    Station,
    Wire,
    _activate_example_packs,
    _assert_mesh_leaves_out,
    _build_tram_blank,
    _place,
    _ready,
    _station_of,
    _topology_passes,
    _wire,
    alignment_span,
    build_corridor,
    commit_edit,
    create_crossing,
    dump_tables,
    get_design,
    heading_of_straight,
    height_on,
    import_synthetic_ground,
    move_pi_edit,
    redo,
    reopen,
    save_to,
    section_ref,
    start_backend,
    straight_point,
    undo,
    write_synthetic_ground,
)

pytestmark = pytest.mark.asyncio(loop_scope="module")

CURVE_PI = 4  # the curve on Kralupy's alignment, 3.6 km along, with straights on both sides
MOVE_NORTH_M = 3.0
PLATFORM_RANGE = (3900.0, 4100.0)
SIGNAL_RANGE = (3000.0, 5000.0)
CROSSING_STATION = 5600.0
CROSSING_RANGE = (5500.0, 5700.0)
BRIDGE_RANGE = (6000.0, 6300.0)
BIN_M = 100.0
CORRIDOR_SPACING_M = 50.0
CATENARY_RANGE = (3900.0, 6200.0)
GAUGE_INFRINGING_OFFSET_M = 1.2  # inside the clearance envelope of the track (a signal post in the gauge)
CLASH_OFFSET_M = -1.5  # a mast through the bridge's deck, where it clashes
RADIUS_UNDER_LIMIT_M = (
    70.0  # under the heavy-rail example pack's radius limit, and feasible at PI 4 (transitions)
)


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def station(tmp_path_factory) -> AsyncIterator[Station]:
    workdir = tmp_path_factory.mktemp("phase3")
    state = Station(workdir=workdir, path=workdir / "station.coypub")
    yield state
    if state.wire is not None:
        await state.wire.close()
    if state.backend is not None:
        await state.backend.stop()


async def _reopen(state: Station) -> None:
    """Save-free reopen: close the session and open the saved file in a new backend process (criterion 2)."""
    assert state.backend is not None and state.wire is not None
    state.backend, state.wire = await reopen(state.wire, state.backend, state.path)


async def _statuses(wire: Wire) -> dict[str, tuple[str, Any]]:
    listed = (await wire.ok("junction.list"))["junctions"]
    return {junction["id"]: (junction["status"], junction.get("reason")) for junction in listed}


def _bounds(design: dict[str, Any]) -> tuple[float, float, float, float]:
    es = [pi["e"] for pi in design["pis"]]
    ns = [pi["n"] for pi in design["pis"]]
    return (
        min(es) - GROUND_MARGIN_M,
        min(ns) - GROUND_MARGIN_M,
        max(es) + GROUND_MARGIN_M,
        max(ns) + GROUND_MARGIN_M,
    )


async def _object_placements(wire: Wire, generator: str | None = None) -> dict[str, Any]:
    listed = (await wire.ok("object.list", {"generator": generator}))["objects"]
    return {obj["id"]: obj for obj in listed}


async def _checked_issues(wire: Wire) -> list[dict[str, Any]]:
    """The issues of a full check run of the current document (the list is stale until a run finishes)."""
    await wire.ok("checks.run", {})
    return (await wire.ok("checks.issues", {}))["issues"]


# --- P3-1
# -----------------------------------------------------------------------------------------------------------


@pytest.mark.slow
async def test_p3_1_a_station_places_its_junctions_and_the_main_mesh_leaves_out_their_rails(station: Station):
    await _ready(station)
    wire = _wire(station)
    main = station.main
    design = await get_design(wire, main)
    for junction_id in station.junctions.values():
        await _assert_mesh_leaves_out(wire, main, junction_id)
    await _topology_passes(wire, "heavy_rail")
    before = sorted(station.junctions.values())
    await commit_edit(wire, "P3-1 move the main PI", main, move_pi_edit(design, CURVE_PI, 0.0, MOVE_NORTH_M))
    statuses = await _statuses(wire)
    assert sorted(statuses) == before, "no junction may be lost by the edit"
    for junction_id, (status, reason) in statuses.items():
        assert status in ("ok", "flagged"), (junction_id, status)
        assert status == "ok" or reason is not None, junction_id
        await _assert_mesh_leaves_out(wire, main, junction_id)
    station.statuses = statuses
    await save_to(wire, station.path)
    await _reopen(station)
    wire = _wire(station)
    assert await _statuses(wire) == station.statuses
    await _topology_passes(wire, "heavy_rail")


# --- P3-2
# -----------------------------------------------------------------------------------------------------------


@pytest.mark.slow
async def test_p3_2_a_signal_by_station_and_a_fence_and_a_bench_by_world_coordinates_when_the_track_moves(
    station: Station,
):
    await _ready(station)
    wire = _wire(station)
    main = station.main
    design = await get_design(wire, main)
    signal = await wire.timed(
        "P3-2 signal",
        "object.place",
        "object.place",
        {
            "ref": "signal_post",
            "placement": {
                "kind": "lrs",
                "alignment_id": main,
                "s": SIGNAL_STATION,
                "y": SIGNAL_OFFSET_M,
                "z": 0.0,
            },
        },
    )
    fence_e, fence_n = straight_point(design, FENCE_STATION, FENCE_OFFSET_M)
    fence = await wire.ok(
        "object.place",
        {
            "ref": "fence_panel",
            "placement": {
                "kind": "world",
                "e": fence_e,
                "n": fence_n,
                "h": height_on(design, FENCE_STATION),
                "yaw": heading_of_straight(design, FENCE_STATION),
            },
        },
    )
    bench_e, bench_n = straight_point(design, BENCH_STATION, BENCH_OFFSET_M)
    bench = await wire.ok(
        "object.place",
        {
            "ref": "bench",
            "placement": {
                "kind": "world",
                "e": bench_e,
                "n": bench_n,
                "h": height_on(design, BENCH_STATION),
                "yaw": heading_of_straight(design, BENCH_STATION),
            },
        },
    )
    station.objects["signal"] = signal.result["object_id"]
    station.objects["fence"] = fence["object_id"]
    station.objects["bench"] = bench["object_id"]
    before_signal = (await wire.ok("object.get", {"id": station.objects["signal"]}))["attach_points"][0]
    before_fence = (await wire.ok("object.get", {"id": station.objects["fence"]}))["object"]["placement"]
    before_bench = (await wire.ok("object.get", {"id": station.objects["bench"]}))["object"]["placement"]
    await commit_edit(wire, "P3-2 move the track", main, move_pi_edit(design, CURVE_PI, 0.0, MOVE_NORTH_M))
    await save_to(wire, station.path)
    await _reopen(station)
    wire = _wire(station)
    after_signal = await wire.ok("object.get", {"id": station.objects["signal"]})
    after_fence = (await wire.ok("object.get", {"id": station.objects["fence"]}))["object"]["placement"]
    after_bench = (await wire.ok("object.get", {"id": station.objects["bench"]}))["object"]["placement"]
    assert after_signal["object"]["placement"]["kind"] == "lrs"
    assert abs(after_signal["object"]["placement"]["s"] - SIGNAL_STATION) < 2.5, "remapped along its track"
    assert after_signal["object"]["placement"]["y"] == SIGNAL_OFFSET_M
    moved = math.hypot(
        after_signal["attach_points"][0]["e"] - before_signal["e"],
        after_signal["attach_points"][0]["n"] - before_signal["n"],
    )
    assert moved > 0.5, "the signal post must follow its track"
    assert after_fence == before_fence, "the fence is placed in the world and must not move"
    assert before_bench["kind"] == "world", (
        "the bench is world-anchored (ADR 0022), so it is placed in the world"
    )
    assert after_bench == before_bench, "the bench is placed in the world and must not move with the track"


# --- P3-3
# -----------------------------------------------------------------------------------------------------------


@pytest.mark.slow
async def test_p3_3_masts_arrayed_along_the_curve_follow_the_track_and_keep_their_slots(station: Station):
    await _ready(station)
    wire = _wire(station)
    main = station.main
    design = await get_design(wire, main)
    info = design["pi_info"][CURVE_PI]
    spec = {
        "kind": "array",
        "alignment": main,
        "s_from": info["ts_m"],
        "s_to": info["st_m"],
        "spacing": [
            {"radius_min_m": 0.0, "spacing_m": 60.0},
            {"radius_min_m": 500.0, "spacing_m": 40.0},
        ],
        "side": 1,
    }
    created = await wire.timed(
        "P3-3 array",
        "generator.create",
        "generator.create",
        {"kind": "array", "ref": "catenary_mast_assembly", "spec": spec},
    )
    generator = created.result["generator_id"]
    station.generators["masts"] = generator
    assert created.result["not_placed"] == []
    masts = sorted((await _object_placements(wire, generator)).values(), key=lambda o: o["placement"]["s"])
    assert len(masts) > 2
    on_curve = [m["placement"]["s"] for m in masts if info["sc_m"] <= m["placement"]["s"] < info["cs_m"]]
    gaps = [b - a for a, b in zip(on_curve, on_curve[1:], strict=False) if b - a < 61.0]
    assert gaps, "the curve must hold at least two masts"
    assert all(abs(gap - 60.0) <= MEASURE_TOL_M for gap in gaps), gaps
    slots_before = {m["slot"]: m["guid"] for m in masts}
    attach_before = (await wire.ok("object.get", {"id": masts[0]["id"]}))["attach_points"][0]
    await commit_edit(wire, "P3-3 move the curve PI", main, move_pi_edit(design, CURVE_PI, 0.0, MOVE_NORTH_M))
    after = {m["slot"]: m for m in (await _object_placements(wire, generator)).values()}
    shared = [slot for slot in slots_before if slot in after]
    assert shared, "the array still reaches some of its slots"
    assert all(after[slot]["guid"] == slots_before[slot] for slot in shared)
    attach_after = (await wire.ok("object.get", {"id": after[masts[0]["slot"]]["id"]}))["attach_points"][0]
    assert math.hypot(attach_after["e"] - attach_before["e"], attach_after["n"] - attach_before["n"]) > 0.5
    await save_to(wire, station.path)
    await _reopen(station)
    wire = _wire(station)
    reopened = {m["slot"]: m["guid"] for m in (await _object_placements(wire, generator)).values()}
    assert {slot: reopened[slot] for slot in shared} == {slot: slots_before[slot] for slot in shared}


# --- P3-4
# -----------------------------------------------------------------------------------------------------------


@pytest.mark.slow
async def test_p3_4_the_example_rule_packs_generate_catenary_platforms_signals_and_barriers(station: Station):
    await _ready(station)
    wire = _wire(station)
    main = station.main
    active = await _activate_example_packs(wire)
    assert "heavy_rail" in active and "trolleybus" in active and "light_rail_tram" in active

    def rule(name: str, tracks: list[dict[str, Any]], road: str | None = None) -> dict[str, Any]:
        return {"kind": "rule", "rule": name, "inputs": {"tracks": tracks, "side": 1, "road": road}}

    def track(lo: float, hi: float) -> list[dict[str, Any]]:
        return [{"design": main, "s_from": lo, "s_to": hi}]

    catenary = await wire.timed(
        "P3-4 catenary",
        "generator.create",
        "generator.create",
        {
            "kind": "rule",
            "ref": "example_catenary",
            "spec": rule("example_catenary", track(*CATENARY_RANGE)),
        },
    )
    platform = await wire.timed(
        "P3-4 platform",
        "generator.create",
        "generator.create",
        {"kind": "rule", "ref": "example_platform", "spec": rule("example_platform", track(*PLATFORM_RANGE))},
    )
    signals = await wire.timed(
        "P3-4 signals",
        "generator.create",
        "generator.create",
        {"kind": "rule", "ref": "example_signals", "spec": rule("example_signals", track(*SIGNAL_RANGE))},
    )
    road = await create_crossing(
        wire,
        await get_design(wire, main),
        CROSSING_STATION,
        90.0,
        mode="road_service",
        half_m=40.0,
    )
    barriers = await wire.timed(
        "P3-4 barriers",
        "generator.create",
        "generator.create",
        {
            "kind": "rule",
            "ref": "example_crossing",
            "spec": rule("example_crossing", track(*CROSSING_RANGE), road=road),
        },
    )
    for name, created in (
        ("catenary", catenary),
        ("platform", platform),
        ("signals", signals),
        ("barriers", barriers),
    ):
        assert created.result["created"] > 0, (name, created.result.get("not_placed"), created.result)
        station.generators[name] = created.result["generator_id"]
    platform_before = {
        o["id"]: o["placement"]["y"]
        for o in (await _object_placements(wire, station.generators["platform"])).values()
    }
    await commit_edit(
        wire, "P3-4 move the track", main, move_pi_edit(await get_design(wire, main), CURVE_PI, 0.0, 1.0)
    )
    platform_after = {
        o["id"]: o["placement"]["y"]
        for o in (await _object_placements(wire, station.generators["platform"])).values()
    }
    assert platform_before and platform_after == platform_before, "the platform edge keeps its offset"
    await save_to(wire, station.path)
    await _reopen(station)
    wire = _wire(station)
    reopened = {row["mode"]: row["hash"] for row in (await wire.ok("rules.list"))["active"]}
    assert reopened == active
    generator_ids = {g["id"] for g in (await wire.ok("object.list", {}))["generators"]}
    assert set(station.generators.values()) <= generator_ids


# --- P3-5
# -----------------------------------------------------------------------------------------------------------


@pytest.mark.slow
async def test_p3_5_a_bridge_clears_its_earthworks_and_shows_in_the_structures_band(
    station: Station, tmp_path
):
    await _ready(station)
    wire = _wire(station)
    main = station.main
    design = await get_design(wire, main)
    ground = write_synthetic_ground(tmp_path / "ground.xml", _bounds(design))
    await import_synthetic_ground(wire, ground)
    lo, hi = await alignment_span(wire, main)
    await wire.ok(
        "section.assign",
        {
            "design_id": main,
            "regions": [
                {"station_from": lo, "station_to": hi, "section_ref": await section_ref(wire, SECTION_SINGLE)}
            ],
        },
    )
    await build_corridor(wire, "P3-5 corridor before the bridge", main, spacing_m=CORRIDOR_SPACING_M)
    before = await wire.ok("corridor.volumes", {"design_id": main, "bin_m": BIN_M})
    inside = [
        b
        for b in before["bins"]
        if BRIDGE_RANGE[0] <= b["station_from"] and b["station_to"] <= BRIDGE_RANGE[1]
    ]
    assert inside and sum(b["cut_m3"] + b["fill_m3"] for b in inside) > 0.0
    placed = await wire.ok(
        "structure.place",
        {
            "alignment_id": main,
            "s_from": BRIDGE_RANGE[0],
            "s_to": BRIDGE_RANGE[1],
            "family": "bridge_beam_spans_max30",
        },
    )
    station.structure_id = placed["structure_id"]
    await build_corridor(wire, "P3-5 corridor after the bridge", main, spacing_m=CORRIDOR_SPACING_M)
    record = next(
        s for s in (await wire.ok("structure.list", {}))["structures"] if s["id"] == station.structure_id
    )
    after = await wire.ok("corridor.volumes", {"design_id": main, "bin_m": BIN_M})
    lo_c, hi_c = record["cleared"]
    cleared = [b for b in after["bins"] if lo_c <= b["station_from"] and b["station_to"] <= hi_c]
    assert cleared, "the cleared range must hold whole bins"
    assert all(abs(b["cut_m3"]) < 1e-9 and abs(b["fill_m3"]) < 1e-9 for b in cleared), cleared
    lo_c, hi_c = record["cleared"]
    assert any(a < hi_c and b > lo_c for a, b in after["volumes"]["structure_spans"]), after["volumes"][
        "structure_spans"
    ]
    bands = await wire.ok(
        "alignment.bands",
        {
            "alignment_id": main,
            "station_from": record["s_from"] - 100.0,
            "station_to": record["s_to"] + 100.0,
        },
    )
    rows = [row for row in bands["structures"] if row["id"] == station.structure_id]
    assert rows and rows[0]["kind"] == "bridge"
    assert rows[0]["s0"] == record["s_from"] and rows[0]["s1"] == record["s_to"]
    await save_to(wire, station.path)
    await _reopen(station)
    wire = _wire(station)
    kept = (await wire.ok("structure.list", {}))["structures"]
    assert [s for s in kept if s["id"] == station.structure_id] == [record]


# --- P3-7
# -----------------------------------------------------------------------------------------------------------


@pytest.mark.slow
async def test_p3_7_three_issues_show_live_then_in_the_list_and_clear_after_their_fixes(station: Station):
    await _ready(station)
    wire = _wire(station)
    main = station.main
    await _activate_example_packs(wire)
    design = await get_design(wire, main)
    # Kralupy's curves are under the speed band's radius limit already, so an issue is new when its (id,
    # value)
    # is not in the baseline: the 70 m curve's issue shares its id with the original curve's, not its value
    baseline = {(i["id"], i["value"]) for i in await _checked_issues(wire)}
    original_radius = design["pis"][CURVE_PI]["radius"]
    radius_reply = await commit_edit(
        wire, "P3-7 radius", main, {"kind": "set_radius", "index": CURVE_PI, "radius": RADIUS_UNDER_LIMIT_M}
    )
    assert radius_reply["checks"]["issues_in_span"], "a radius under its limit must show in the live checks"
    signal = await wire.ok(
        "object.place",
        {
            "ref": "signal_post",
            "placement": {
                "kind": "lrs",
                "alignment_id": main,
                "s": 5500.0,
                "y": GAUGE_INFRINGING_OFFSET_M,
                "z": 0.0,
            },
        },
    )
    assert signal["checks"]["issues_in_span"], "a signal post in the gauge must show in the live checks"
    mast = await wire.ok(
        "object.place",
        {
            "ref": "catenary_mast_assembly",
            "placement": {"kind": "lrs", "alignment_id": main, "s": 6150.0, "y": CLASH_OFFSET_M, "z": 0.0},
        },
    )
    assert mast["checks"]["issues_in_span"], "a mast through the bridge must show in the live checks"
    station.objects["gauge_signal"] = signal["object_id"]
    station.objects["clash_mast"] = mast["object_id"]
    run = await wire.timed("P3-7 check job", "checks.run", "checks.run", {})
    issues = (await wire.ok("checks.issues", {}))["issues"]
    assert run.result["issue_count"] == len(issues)
    signal_issues = [i for i in issues if signal["object_id"] in i["objects"]]
    mast_issues = [i for i in issues if mast["object_id"] in i["objects"]]
    radius_issues = [i for i in issues if "radius" in i["key"] and (i["id"], i["value"]) not in baseline]
    assert signal_issues and mast_issues and radius_issues, sorted({i["key"] for i in issues})
    station.radius_issue = radius_issues[0]["id"]
    await commit_edit(
        wire,
        "P3-7 fix the radius",
        main,
        {"kind": "set_radius", "index": CURVE_PI, "radius": original_radius},
    )
    await wire.ok(
        "object.move",
        {
            "ids": [signal["object_id"]],
            "placement": {"kind": "lrs", "alignment_id": main, "s": 5500.0, "y": SIGNAL_OFFSET_M, "z": 0.0},
        },
    )
    await wire.ok(
        "object.move",
        {
            "ids": [mast["object_id"]],
            "placement": {"kind": "lrs", "alignment_id": main, "s": 5800.0, "y": CLASH_OFFSET_M, "z": 0.0},
        },
    )
    await wire.timed("P3-7 check job after fixes", "checks.run", "checks.run", {})
    left = (await wire.ok("checks.issues", {}))["issues"]
    left_pairs = {(i["id"], i["value"]) for i in left}
    left_ids = {i["id"] for i in left}
    assert (station.radius_issue, RADIUS_UNDER_LIMIT_M) not in left_pairs, "the 70 m issue must clear"
    assert not {i["id"] for i in signal_issues} & left_ids
    assert not {i["id"] for i in mast_issues} & left_ids
    station.final["issues"] = sorted(left_ids)
    await save_to(wire, station.path)
    await _reopen(station)
    wire = _wire(station)
    await wire.ok("checks.run", {})
    assert sorted(i["id"] for i in (await wire.ok("checks.issues", {}))["issues"]) == station.final["issues"]


# --- P3-8
# -----------------------------------------------------------------------------------------------------------


async def _state(wire: Wire, main: str) -> dict[str, Any]:
    """The whole state the step compares: the junctions, objects, generators, structures and their flags, the
    corridor's structure spans (the corridor is built again here: it is not stored in the file), the active
    packs and the issue list."""
    await build_corridor(wire, "P3-8 corridor", main, spacing_m=CORRIDOR_SPACING_M)
    junctions = await _statuses(wire)
    objects = {
        o["id"]: (o["guid"], o["ref"], o["generator"], o["slot"], o["placement"])
        for o in (await wire.ok("object.list", {}))["objects"]
    }
    generators = sorted(g["id"] for g in (await wire.ok("object.list", {}))["generators"])
    structures = sorted(
        (s["id"], tuple(s["flags"]), s["s_from"], s["s_to"])
        for s in (await wire.ok("structure.list", {}))["structures"]
    )
    packs = sorted((row["mode"], row["hash"]) for row in (await wire.ok("rules.list"))["active"])
    await wire.ok("checks.run", {})
    issues = sorted(i["id"] for i in (await wire.ok("checks.issues", {}))["issues"])
    volumes = await wire.ok("corridor.volumes", {"design_id": main, "bin_m": BIN_M})
    return {
        "junctions": junctions,
        "objects": objects,
        "generators": generators,
        "structures": structures,
        "corridor_spans": volumes["volumes"]["structure_spans"],
        "packs": packs,
        "issues": issues,
    }


@pytest.mark.slow
async def test_p3_8_the_whole_station_project_reads_the_same_after_a_save_and_a_reopen(station: Station):
    await _ready(station)
    wire = _wire(station)
    before = await _state(wire, station.main)
    assert len(before["junctions"]) == 4
    assert before["structures"], "the bridge must be in the project"
    assert before["generators"], "the generators must be in the project"
    assert before["packs"], "the active rule packs must be in the project"
    await save_to(wire, station.path)
    await _reopen(station)
    wire = _wire(station)
    assert await _state(wire, station.main) == before


# --- P3-9 to P3-11: the work breakdown structure on the station (T-210)
# -----------------------------------------------------------------------------------------------------------

EXAMPLE_WBS = (
    Path(__file__).resolve().parents[2] / "packages/design/src/coypu_design/wbs/catalogue/example_wbs.yaml"
)
EXPLICIT_CODE = "9"  # the example's "Other" node: no rule of the example names it
MOVED_CODE = "1"  # the example's "Earthworks" node: the node a deleted explicit node's entities move to


async def _nodes_by_code(wire: Wire) -> dict[str, str]:
    return {node["code"]: node["id"] for node in (await wire.ok("wbs.list"))["nodes"]}


async def _effective(wire: Wire, ids: list[str]) -> dict[str, tuple[str | None, str]]:
    items = (await wire.ok("wbs.effective", {"ids": ids}))["items"]
    return {item["id"]: (item["code"], item["why"]) for item in items}


async def _legs_of(wire: Wire, junction_id: str) -> list[str]:
    listed = (await wire.ok("junction.list"))["junctions"]
    return [leg for item in listed if item["id"] == junction_id for leg in item["legs"].values()]


async def _every_entity(wire: Wire, station: Station) -> list[str]:
    """The design rows the station holds: its two tracks, its junctions and their legs, every object, every
    generator and every structure."""
    junctions = list(station.junctions.values())
    legs = [leg for junction_id in junctions for leg in await _legs_of(wire, junction_id)]
    listing = await wire.ok("object.list", {})
    objects = [item["id"] for item in listing["objects"]]
    generators = [item["id"] for item in listing["generators"]]
    structures = [item["id"] for item in (await wire.ok("structure.list"))["structures"]]
    return sorted({station.main, station.parallel, *junctions, *legs, *objects, *generators, *structures})


async def _save_dump(wire: Wire, station: Station, name: str) -> dict[str, list]:
    """The document's tables as a save writes them. The project row (its name, its counters) and the history
    journal change with every undo and redo by design (ADR 0013), so they are left out of the comparison."""
    path = station.workdir / f"{name}.coypub"
    await save_to(wire, path)
    return {table: rows for table, rows in dump_tables(path).items() if table not in ("project", "history")}


@pytest.mark.slow
async def test_p3_9_the_example_template_gives_every_entity_a_code_and_the_explicit_node_wins(
    station: Station,
):
    await _ready(station)
    wire = _wire(station)
    assert station.generators.get("masts"), "P3-3 must have placed the masts before the WBS step"
    applied = await wire.ok("wbs.apply_template", {"text": EXAMPLE_WBS.read_text(encoding="utf-8")})
    assert applied["created"] == 13
    entities = await _every_entity(wire, station)
    effective = await _effective(wire, entities)
    assert sorted(effective) == entities
    assert [entity for entity, (code, _why) in effective.items() if code is None] == []

    nodes = await _nodes_by_code(wire)
    turnout = station.junctions["turnout"]
    await wire.ok("entity.set_wbs", {"ids": [turnout], "wbs_id": nodes[EXPLICIT_CODE]})
    assert (await _effective(wire, [turnout]))[turnout] == (EXPLICIT_CODE, "explicit")
    for leg in await _legs_of(wire, turnout):
        assert (await _effective(wire, [leg]))[leg] == (EXPLICIT_CODE, "explicit"), (
            "a leg takes its junction's node"
        )

    generator = station.generators["masts"]
    await wire.ok("entity.set_wbs", {"ids": [generator], "wbs_id": nodes[EXPLICIT_CODE]})
    masts = list((await _object_placements(wire, generator)).keys())
    assert masts, "the masts array must hold masts"
    for mast, (code, why) in (await _effective(wire, masts)).items():
        assert (code, why) == (EXPLICIT_CODE, "explicit"), mast


@pytest.mark.slow
async def test_p3_10_a_wbs_edit_undoes_and_redoes_and_a_delete_reassigns_then_undo_restores_both(
    station: Station,
):
    await _ready(station)
    wire = _wire(station)
    nodes = await _nodes_by_code(wire)
    turnout = station.junctions["turnout"]
    generator = station.generators["masts"]
    masts = list((await _object_placements(wire, generator)).keys())
    entities = [turnout, generator, *masts, *(await _legs_of(wire, turnout))]

    await wire.ok("entity.set_wbs", {"ids": [turnout, generator], "wbs_id": nodes[EXPLICIT_CODE]})
    before_set = await _save_dump(wire, station, "p3_10_before_set")
    await wire.ok("entity.set_wbs", {"ids": [turnout], "wbs_id": nodes[MOVED_CODE]})
    after_set = await _save_dump(wire, station, "p3_10_after_set")
    assert after_set != before_set
    await undo(wire)
    assert await _save_dump(wire, station, "p3_10_undo_set") == before_set
    await redo(wire)
    assert await _save_dump(wire, station, "p3_10_redo_set") == after_set

    await wire.ok("entity.set_wbs", {"ids": [turnout], "wbs_id": nodes[EXPLICIT_CODE]})
    held = await _effective(wire, entities)
    tree_before = await wire.ok("wbs.list")
    before_delete = await _save_dump(wire, station, "p3_10_before_delete")
    deleted = await wire.ok("wbs.delete", {"id": nodes[EXPLICIT_CODE], "reassign_to": nodes[MOVED_CODE]})
    assert deleted["reassigned"] == 2, "the turnout and the masts' generator hold the node"
    moved = await _effective(wire, entities)
    assert {entity: why for entity, (_code, why) in moved.items()} == {
        entity: "explicit" for entity in entities
    }
    assert {code for code, _why in moved.values()} == {MOVED_CODE}
    await undo(wire)
    assert await _save_dump(wire, station, "p3_10_undo_delete") == before_delete
    assert await _effective(wire, entities) == held
    await redo(wire)
    assert {code for code, _why in (await _effective(wire, entities)).values()} == {MOVED_CODE}
    await undo(wire)

    await save_to(wire, station.path)
    await _reopen(station)
    wire = _wire(station)
    assert await wire.ok("wbs.list") == tree_before, "the tree reads back as it was saved"
    assert await _effective(wire, entities) == held, "the explicit nodes read back as they were saved"


@pytest.mark.slow
async def test_p3_11_the_tree_is_shared_a_copy_keeps_its_node_and_compare_leaves_the_tree_out(
    station: Station,
):
    await _ready(station)
    wire = _wire(station)
    nodes = await _nodes_by_code(wire)
    base = (await wire.ok("variant.list"))["active"]
    generator = station.generators["masts"]
    await wire.ok("entity.set_wbs", {"ids": [generator], "wbs_id": nodes[EXPLICIT_CODE]})
    mast = next(iter(await _object_placements(wire, generator)))
    tree_before = await wire.ok("wbs.list")

    await wire.ok("variant.create", {"name": "WBS copy"})
    listed = (await wire.ok("variant.list"))["variants"]
    copy = next(item["id"] for item in listed if item["name"] == "WBS copy")
    assert await wire.ok("wbs.list") == tree_before, "the tree is shared: the new variant sees the same nodes"
    compare_before_edit = await wire.ok("variant.compare", {"a": base, "b": copy})
    await wire.ok("variant.activate", {"id": copy})
    assert await wire.ok("wbs.list") == tree_before

    copied = {item["a_id"]: item["b_id"] for item in compare_before_edit["objects"]}
    assert mast in copied and copied[mast] is not None, "the mast is held by both variants"
    assert (await _effective(wire, [copied[mast]]))[copied[mast]] == (EXPLICIT_CODE, "explicit")

    await wire.ok("wbs.update", {"id": nodes["5"], "name": "Overhead line (renamed)"})
    await wire.ok("wbs.create", {"code": "9.9", "name": "Spare", "parent_id": nodes[EXPLICIT_CODE]})
    assert await wire.ok("variant.compare", {"a": base, "b": copy}) == compare_before_edit, (
        "a WBS edit is not in the comparison"
    )

    turnout = station.junctions["turnout"]
    await wire.ok("variant.activate", {"id": base})
    await wire.ok("entity.set_wbs", {"ids": [turnout], "wbs_id": nodes[MOVED_CODE]})
    diff = await wire.ok("variant.compare", {"a": base, "b": copy})
    lineage = next(item["lineage"] for item in diff["objects"] if item["a_id"] == turnout)

    def fields(compare: dict[str, Any]) -> set[str]:
        return {name for row in compare["rows"] if row["lineage"] == lineage for name in row["fields"]}

    assert "wbs_id" in fields(diff), "the row's own column names the new node"
    assert fields(diff) - fields(compare_before_edit) == {"wbs_id"}, "the edit adds only its own column"


# --- P3-6 (default selection: a blank project of its own)
# -----------------------------------------------------------

TRAM_CROSSING = "tram_street_crossing"
TRAM_BRANCH_CROSSING = "tram_branch_crossing"
CROSSING_PROBE_M = 5.5  # a far-track station beside the branch's start, where the crossing is tried


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def tram_blank() -> AsyncIterator[dict[str, Any]]:
    """The blank tram project: a double tram track, a turnout, its branch, a cross street and the trolleybus
    link."""
    backend = await start_backend("P3-6 start")
    wire = await backend.connect()
    state: dict[str, Any] = {"wire": wire}
    try:
        await _build_tram_blank(wire, state)
        yield state
    finally:
        await wire.close()
        await backend.stop()


async def test_p3_6_a_tram_turnout_with_its_branch_and_a_trolleybus_link_on_a_blank_project(
    tram_blank: dict[str, Any],
):
    wire: Wire = tram_blank["wire"]
    modes = {
        tram_blank["near"]: "light_rail_tram",
        tram_blank["far"]: "light_rail_tram",
        tram_blank["branch"]: "light_rail_tram",
        tram_blank["street"]: "trolleybus",
        tram_blank["link"]: "trolleybus",
    }
    for design_id, mode in modes.items():
        assert (await get_design(wire, design_id))["mode"] == mode
    assert tram_blank["turnout"]["status"] == "ok"
    branch = await get_design(wire, tram_blank["branch"])
    assert branch["continues"]["leg"] == tram_blank["leg"] and branch["continues"]["end"] == "end"
    first = branch["pis"][0]
    assert math.hypot(first["e"] - tram_blank["leg_end"]["e"], first["n"] - tram_blank["leg_end"]["n"]) < 1e-3
    await _topology_passes(wire, "trolleybus")


async def test_p3_6_the_tram_street_crossing_refuses_the_branch_at_the_far_track(tram_blank: dict[str, Any]):
    wire: Wire = tram_blank["wire"]
    far = await get_design(wire, tram_blank["far"])
    station = _station_of(far, tram_blank["leg_end"]["e"] + CROSSING_PROBE_M, TRAM_ORIGIN[1] + TRAM_SPACING_M)
    refusal = await wire.refused(
        "junction.place",
        {
            "family": TRAM_CROSSING,
            "placement": {"main": tram_blank["far"], "station": station, "second": tram_blank["branch"]},
        },
    )
    assert refusal.code == "E_BAD_PARAMS", refusal.code
    # the branch crosses the far track at 17 degrees, under the family's 30 degree minimum
    assert "degrees" in refusal.message, refusal.message


async def test_p3_6_the_tram_branch_crossing_places_where_the_branch_meets_the_far_track(
    tram_blank: dict[str, Any],
):
    """T-206 part C: the branch continues from the turnout's leg, and the crossing's extent runs from the leg
    onto the continuation. The junction holds both designs over that extent."""
    wire: Wire = tram_blank["wire"]
    far = await get_design(wire, tram_blank["far"])
    station = _station_of(far, tram_blank["leg_end"]["e"] + CROSSING_PROBE_M, TRAM_ORIGIN[1] + TRAM_SPACING_M)
    crossing = await _place(
        wire,
        "P3-6 branch crossing",
        TRAM_BRANCH_CROSSING,
        {"main": tram_blank["far"], "station": station, "second": tram_blank["branch"]},
    )
    assert crossing["status"] == "ok"
    junction = await wire.ok("junction.get", {"id": crossing["junction_id"]})
    tracks = {extent["track"] for extent in junction["junction"]["extent"]}
    assert {tram_blank["leg"], tram_blank["branch"]} <= tracks, tracks


async def test_p3_6_topology_validates_the_tram_mode_with_the_turnout_and_its_branch(
    tram_blank: dict[str, Any],
):
    await _topology_passes(tram_blank["wire"], "light_rail_tram")

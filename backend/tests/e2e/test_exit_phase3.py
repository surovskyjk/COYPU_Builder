"""T-204, the Phase 3 exit rehearsal: a station, objects, rules, a bridge, live checks and one saved project
(P3-1 to P3-8), over the wire.

P3-1 to P3-5, P3-7 and P3-8 share one Kralupy station project, built by `_ready` and saved and reopened in new
backend processes as the steps say. P3-6 is a blank project of its own. Default selection: P3-6 (about two
backend starts). The rest is `slow`.
"""

from __future__ import annotations

import math
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio

from e2e.steps import (
    GROUND_MARGIN_M,
    SECTION_SINGLE,
    Backend,
    Wire,
    add_parallel,
    alignment_span,
    build_corridor,
    commit_edit,
    create_crossing,
    derive_design,
    get_design,
    heading_of_straight,
    height_on,
    import_synthetic_ground,
    move_pi_edit,
    reopen,
    save_to,
    section_ref,
    start_backend,
    start_from_coypu,
    start_template,
    straight_point,
    write_synthetic_ground,
)

pytestmark = pytest.mark.asyncio(loop_scope="module")

RULE_PACKS = Path(__file__).resolve().parents[2] / "packages/design/src/coypu_design/rules/catalogue"
TURNOUT = "heavy_rail_turnout_r500_1in12"
CROSSOVER = "heavy_rail_crossover_r300_1in9"
SLIP = "heavy_rail_single_slip_1in9_r190"
DIAMOND = "heavy_rail_diamond_1in9"
TURNOUT_STATION = 4300.0
CROSSOVER_STATION = 4500.0
SLIP_STATION = 4700.0
DIAMOND_STATION = 4900.0
CROSSING_DEG = math.degrees(math.atan(1.0 / 9.0))  # the 1:9 crossing of a slip or a diamond
SHORT_CROSSING_HALF_M = 60.0  # the third track of a slip or a diamond: a short design
MEASURE_TOL_M = 1e-6
CURVE_PI = 4  # the curve on Kralupy's alignment, 3.6 km along, with straights on both sides
MOVE_NORTH_M = 3.0
SIGNAL_STATION = 5038.0
SIGNAL_OFFSET_M = 2.5
FENCE_STATION = 5038.0
FENCE_OFFSET_M = -3.0
BENCH_STATION = 5044.0
BENCH_OFFSET_M = -4.5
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
TRAM_ORIGIN = (-737000.0, -1023500.0)  # the Kralupy area, in EPSG:5514 (negative Křovák values)
TRAM_LENGTH_M = 1000.0
TRAM_SPACING_M = 3.0
CROSS_HALF_M = 300.0  # the cross street is 600 m, crossing the tram line at 75 degrees
CROSS_ANGLE_DEG = 75.0
LINK_LENGTH_M = 600.0
RADIUS_UNDER_LIMIT_M = (
    70.0  # under the heavy-rail example pack's radius limit, and feasible at PI 4 (transitions)
)


@dataclass
class Station:
    workdir: Path
    path: Path
    backend: Backend | None = None
    wire: Wire | None = None
    built: bool = False
    main: str = ""
    parallel: str = ""
    junctions: dict[str, str] = field(default_factory=dict)  # the step's name -> junction id
    statuses: dict[str, tuple[str, Any]] = field(default_factory=dict)  # junction id -> (status, reason)
    objects: dict[str, str] = field(default_factory=dict)
    generators: dict[str, str] = field(default_factory=dict)
    structure_id: str = ""
    radius_issue: str = ""
    final: dict[str, Any] = field(default_factory=dict)


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def station(tmp_path_factory) -> AsyncIterator[Station]:
    workdir = tmp_path_factory.mktemp("phase3")
    state = Station(workdir=workdir, path=workdir / "station.coypub")
    yield state
    if state.wire is not None:
        await state.wire.close()
    if state.backend is not None:
        await state.backend.stop()


def _wire(state: Station) -> Wire:
    assert state.wire is not None
    return state.wire


async def _reopen(state: Station) -> None:
    """Save-free reopen: close the session and open the saved file in a new backend process (criterion 2)."""
    assert state.backend is not None and state.wire is not None
    state.backend, state.wire = await reopen(state.wire, state.backend, state.path)


async def _ready(state: Station) -> None:
    """The Kralupy project with its derived main track and a parallel track 4 m to the left, saved."""
    if state.built:
        return
    state.backend = await start_backend("P3 start")
    state.wire = await state.backend.connect()
    imported = await start_from_coypu(state.wire)
    state.main = await derive_design(state.wire, imported["alignments"][0]["alignment_id"])
    state.parallel = (await add_parallel(state.wire, state.main, 1, 4.0))["design_id"]
    await _place_junctions(state)
    await save_to(state.wire, state.path)
    state.built = True


async def _place_junctions(state: Station) -> None:
    """The station's junctions on the main track: a turnout, a crossover to the parallel track, and a single
    slip and a diamond, each with a short third track that crosses the main track at 1:9."""
    wire = _wire(state)
    main = state.main
    design = await get_design(wire, main)
    state.junctions["turnout"] = (
        await _place(
            wire, "P3-1 turnout", TURNOUT, {"main": main, "station": TURNOUT_STATION, "hand": "left"}
        )
    )["junction_id"]
    await _assert_mesh_leaves_out(wire, main, state.junctions["turnout"])
    crossover = await _place(
        wire,
        "P3-1 crossover",
        CROSSOVER,
        {"main": main, "station": CROSSOVER_STATION, "hand": "left", "second": state.parallel},
    )
    state.junctions["crossover"] = crossover["junction_id"]
    await _assert_mesh_leaves_out(wire, main, state.junctions["crossover"])

    for name, family, at in (("slip", SLIP, SLIP_STATION), ("diamond", DIAMOND, DIAMOND_STATION)):
        third = await create_crossing(wire, design, at, CROSSING_DEG, half_m=SHORT_CROSSING_HALF_M)
        placed = await _place(wire, f"P3-1 {name}", family, {"main": main, "station": at, "second": third})
        state.junctions[name] = placed["junction_id"]
        await _assert_mesh_leaves_out(wire, main, state.junctions[name])
    await _topology_passes(wire, "heavy_rail")


async def _place(wire: Wire, step: str, family: str, placement: dict[str, Any]) -> dict[str, Any]:
    reply = await wire.timed(
        step, "junction.place", "junction.place", {"family": family, "placement": placement}
    )
    result = reply.result
    assert result["status"] == "ok", result.get("warnings")
    assert "spans" in result and "checks" in result, sorted(result)
    return result


async def _assert_mesh_leaves_out(wire: Wire, main: str, junction_id: str) -> None:
    """The main track's mesh has no rails in the junction's extent: `alignment.track_mesh` names the range as
    excluded (the reply names no changed span of the main track, so the step checks the mesh itself)."""
    junction = (await wire.ok("junction.get", {"id": junction_id}))["junction"]
    excluded = (await wire.ok("alignment.track_mesh", {"alignment_id": main, "metadata_only": True}))[
        "excluded"
    ]
    for extent in junction["extent"]:
        if extent["track"] != main:
            continue
        covered = any(
            lo - MEASURE_TOL_M <= extent["station_start"] and extent["station_end"] <= hi + MEASURE_TOL_M
            for lo, hi in excluded
        )
        assert covered, (extent, excluded)


async def _statuses(wire: Wire) -> dict[str, tuple[str, Any]]:
    listed = (await wire.ok("junction.list"))["junctions"]
    return {junction["id"]: (junction["status"], junction.get("reason")) for junction in listed}


async def _topology_passes(wire: Wire, mode: str) -> None:
    result = await wire.ok("topology.validate", {"mode": mode})
    assert result["warnings"] == [], result["warning_refs"]


def _station_of(design: dict[str, Any], east: float, north: float) -> float:
    """The absolute station of a point on the design's first straight, along its line."""
    s0 = design["pi_info"][0]["st_m"]
    e0, n0 = straight_point(design, s0)
    heading = heading_of_straight(design, s0)
    return s0 + (east - e0) * math.cos(heading) + (north - n0) * math.sin(heading)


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


async def _activate_example_packs(wire: Wire) -> dict[str, str]:
    """The example rule packs of the repository, imported from their files and made the active pack of each
    mode (idempotent: an import of a pack already held answers its hash). Returns the active hash by mode."""
    for pack in sorted(RULE_PACKS.glob("example_*.yaml")):
        imported = await wire.ok("rules.import", {"text": pack.read_text(encoding="utf-8")})
        await wire.ok("rules.set_active", {"mode": imported["modes"][0], "hash": imported["hash"]})
    return {row["mode"]: row["hash"] for row in (await wire.ok("rules.list"))["active"]}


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


# --- P3-6 (default selection: a blank project of its own)
# -----------------------------------------------------------

TRAM_TURNOUT = "tram_turnout_r50_1in5"
TRAM_CROSSING = "tram_street_crossing"
TRAM_BRANCH_CROSSING = "tram_branch_crossing"
TURNOUT_OFFSET_M = 500.0  # the turnout's toe, on the near track
STREET_OFFSET_M = 600.0  # the cross street's crossing of the tram tracks, clear of the turnout
BRANCH_PI1_M = 4.0  # the branch's first PI, along the leg's end heading
BRANCH_RADIUS_M = 25.0  # the example tram pack's radius.min for a 40 km/h band
BRANCH_HEADING_DEG = 20.0  # the branch's heading after its curve
BRANCH_LENGTH_M = 80.0
BRANCH_VPI_M = 60.0
CROSSING_PROBE_M = 5.5  # a far-track station beside the branch's start, where the crossing is tried


def _line(
    origin: tuple[float, float], heading_deg: float, length: float
) -> tuple[dict[str, float], dict[str, float]]:
    e, n = origin
    ca, sa = math.cos(math.radians(heading_deg)), math.sin(math.radians(heading_deg))
    return {"e": e, "n": n}, {"e": e + length * ca, "n": n + length * sa}


def _vpis(length: float) -> list[dict[str, float]]:
    return [{"station": 0.0, "height": 200.0}, {"station": length, "height": 200.0}]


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


async def _build_tram_blank(wire: Wire, state: dict[str, Any]) -> None:
    await start_template(wire, "tram")
    ox, oy = TRAM_ORIGIN
    near_from, near_to = _line((ox, oy), 0.0, TRAM_LENGTH_M)
    near = (
        await wire.timed(
            "P3-6 tram track",
            "design.create",
            "design.create",
            {
                "name": "Tram near",
                "mode": "light_rail_tram",
                "pis": [near_from, near_to],
                "vpis": _vpis(TRAM_LENGTH_M),
            },
        )
    ).result["design_id"]
    far = (await add_parallel(wire, near, 1, TRAM_SPACING_M))["design_id"]
    tram_section = await section_ref(wire, "tram_embedded")
    for design in (near, far):
        lo, hi = await alignment_span(wire, design)
        assert abs((hi - lo) - TRAM_LENGTH_M) < 0.05 * TRAM_LENGTH_M, (lo, hi)
        await wire.ok(
            "section.assign",
            {
                "design_id": design,
                "regions": [{"station_from": lo, "station_to": hi, "section_ref": tram_section}],
            },
        )
    cross_x, cross_y = ox + STREET_OFFSET_M, oy
    cross_from, cross_to = _line(
        (
            cross_x - CROSS_HALF_M * math.cos(math.radians(CROSS_ANGLE_DEG)),
            cross_y - CROSS_HALF_M * math.sin(math.radians(CROSS_ANGLE_DEG)),
        ),
        CROSS_ANGLE_DEG,
        2.0 * CROSS_HALF_M,
    )
    street = (
        await wire.timed(
            "P3-6 cross street",
            "design.create",
            "design.create",
            {
                "name": "Cross street",
                "mode": "trolleybus",
                "pis": [cross_from, cross_to],
                "vpis": _vpis(2.0 * CROSS_HALF_M),
            },
        )
    ).result["design_id"]
    road_section = await section_ref(wire, "trolleybus_road")
    lo, hi = await alignment_span(wire, street)
    await wire.ok(
        "section.assign",
        {
            "design_id": street,
            "regions": [{"station_from": lo, "station_to": hi, "section_ref": road_section}],
        },
    )
    turnout_station = _station_of(await get_design(wire, near), ox + TURNOUT_OFFSET_M, oy)
    turnout = await _place(
        wire, "P3-6 tram turnout", TRAM_TURNOUT, {"main": near, "station": turnout_station, "hand": "left"}
    )
    leg_id = turnout["legs"]["diverging"]
    assert (await get_design(wire, leg_id))["generated"]["junction"] == turnout["junction_id"]
    leg = await get_design(wire, leg_id)
    leg_end, leg_before = leg["pis"][-1], leg["pis"][-2]
    heading = math.atan2(leg_end["n"] - leg_before["n"], leg_end["e"] - leg_before["e"])
    first = {
        "e": leg_end["e"] + BRANCH_PI1_M * math.cos(heading),
        "n": leg_end["n"] + BRANCH_PI1_M * math.sin(heading),
        "radius": BRANCH_RADIUS_M,
    }
    turned = math.radians(BRANCH_HEADING_DEG)
    second = {
        "e": first["e"] + BRANCH_LENGTH_M * math.cos(turned),
        "n": first["n"] + BRANCH_LENGTH_M * math.sin(turned),
    }
    branch = (
        await wire.timed(
            "P3-6 tram branch",
            "design.create",
            "design.create",
            {
                "name": "Tram branch",
                "mode": "light_rail_tram",
                "pis": [{"e": leg_end["e"], "n": leg_end["n"]}, first, second],
                "vpis": _vpis(BRANCH_VPI_M),
                "continues": {"leg": leg_id, "end": "end"},
            },
        )
    ).result["design_id"]
    link_from, link_to = _line((cross_to["e"], cross_to["n"]), CROSS_ANGLE_DEG, LINK_LENGTH_M)
    link = (
        await wire.timed(
            "P3-6 trolleybus link",
            "design.create",
            "design.create",
            {
                "name": "Trolleybus link",
                "mode": "trolleybus",
                "pis": [link_from, link_to],
                "vpis": _vpis(LINK_LENGTH_M),
            },
        )
    ).result["design_id"]
    lo, hi = await alignment_span(wire, link)
    await wire.ok(
        "section.assign",
        {"design_id": link, "regions": [{"station_from": lo, "station_to": hi, "section_ref": road_section}]},
    )
    imported = await wire.ok(
        "rules.import", {"text": (RULE_PACKS / "example_trolleybus.yaml").read_text(encoding="utf-8")}
    )
    await wire.ok("rules.set_active", {"mode": "trolleybus", "hash": imported["hash"]})
    street_span = await alignment_span(wire, street)
    link_span = await alignment_span(wire, link)
    wires = await wire.timed(
        "P3-6 trolleybus wires",
        "generator.create",
        "generator.create",
        {
            "kind": "rule",
            "ref": "example_trolleybus",
            "spec": {
                "kind": "rule",
                "rule": "example_trolleybus",
                "inputs": {
                    "tracks": [
                        {"design": street, "s_from": street_span[0], "s_to": street_span[1]},
                        {"design": link, "s_from": link_span[0], "s_to": link_span[1]},
                    ],
                    "side": 1,
                    "road": None,
                },
            },
        },
    )
    assert wires.result["created"] > 0
    state.update(
        near=near,
        far=far,
        street=street,
        link=link,
        turnout=turnout,
        leg=leg_id,
        leg_end=leg_end,
        branch=branch,
        wires=wires.result,
    )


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

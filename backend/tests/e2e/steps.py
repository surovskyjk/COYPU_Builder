"""The steps of the exit rehearsal (T-204): the wire path, the starts, the saves and the reopens, and the
design, section and corridor steps the phase tests share.

Every step is a small named coroutine that drives a real backend over the WebSocket, through the Python client
the MCP server uses (`coypu_mcp.link.BackendSession`). A backend is started with a deadline (its startup line,
each request and its stop) and is stopped by `Wire.close`. A step that saves and reopens closes its backend
and starts a new process, so every assertion after a reopen reads the reopened project.

The steps are written so the Phase 4 scenario tasks can move them into build recipes: they take ids and plain
values, and return what the next step needs.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from coypu_mcp.link import (
    BackendError,
    BackendLink,
    LinkOptions,
    Reply,
    SpawnedBackend,
    spawn_backend,
    stop_tree,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
KRALUPY_COYPU = FIXTURES / "kralupy" / "kralupy_neratovice_092.coypu"
KRALUPY_XML = FIXTURES / "kralupy" / "kralupy_neratovice_092.xml"
CRS = "EPSG:5514"
STARTUP_TIMEOUT_S = 60.0  # a backend that prints no startup line in this long fails the step
REQUEST_TIMEOUT_S = 180.0  # a request that takes longer breaks its connection and fails the step
STOP_GRACE_S = 10.0  # a stopped backend gets this long before its process tree is killed
FRAME_SPACING_M = 25.0
# The project fields that a save, an open or an edit changes by itself and that are not the project's content.
VOLATILE_PROJECT_FIELDS = ("dirty", "path", "name", "epoch", "saved_revision", "revision", "holder")
GROUND_CELL_M = (
    100.0  # the synthetic ground's grid cell: coarse enough for a short file, fine for the corridor
)
GROUND_MARGIN_M = 300.0  # the ground reaches this far beyond the design's plan extent
SECTION_DOUBLE = "heavy_rail_ballasted_double"
SECTION_SINGLE = "heavy_rail_ballasted_single"


@dataclass(frozen=True)
class Timing:
    """One recorded time (criterion 6): the step, the kind of operation, and its wall time in milliseconds."""

    step: str
    kind: str
    ms: float
    started_ns: int = 0  # the wall-clock start: matches the backend's profile of the request (T-208, Part A)


TIMINGS: list[Timing] = []


class Wire:
    """One connection to a backend process: a session of its own, one request at a time (the MCP server's
    link)."""

    def __init__(self, link: BackendLink) -> None:
        self.link = link

    async def call(self, method: str, params: dict[str, Any] | None = None) -> Reply:
        return await self.link.request(method, params)

    async def ok(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        return (await self.link.request(method, params)).result

    async def timed(self, step: str, kind: str, method: str, params: dict[str, Any] | None = None) -> Reply:
        """A request whose wall time is recorded (criterion 6). The time is never asserted here."""
        started_ns = time.time_ns()
        started = time.perf_counter()
        reply = await self.link.request(method, params)
        TIMINGS.append(Timing(step, kind, (time.perf_counter() - started) * 1000.0, started_ns))
        return reply

    async def refused(self, method: str, params: dict[str, Any] | None = None) -> BackendError:
        """The refusal of a request that must fail. A request that succeeds fails the step."""
        try:
            await self.link.request(method, params)
        except BackendError as exc:
            return exc
        raise AssertionError(f"{method} was accepted; it must be refused")

    async def close(self) -> None:
        await self.link.close()


class Backend:
    """One backend process, started with a deadline (its startup line) and stopped with one (its stop grace,
    then its process tree is killed). Each `connect` is a session of its own in this process."""

    def __init__(self, spawned: SpawnedBackend) -> None:
        self.spawned = spawned

    @property
    def pid(self) -> int:
        return self.spawned.pid

    async def connect(self) -> Wire:
        link = await BackendLink.open(
            self.spawned.port, self.spawned.token, request_timeout_s=REQUEST_TIMEOUT_S
        )
        return Wire(link)

    async def stop(self) -> None:
        self.spawned.drain.cancel()
        await stop_tree(self.spawned.process, STOP_GRACE_S, self.spawned.pid)


async def start_backend(step: str) -> Backend:
    """A new backend process, and the time its startup took (criterion 6)."""
    options = LinkOptions(startup_timeout_s=STARTUP_TIMEOUT_S, stop_grace_s=STOP_GRACE_S)
    started = time.perf_counter()
    spawned = await spawn_backend(options)
    TIMINGS.append(Timing(step, "backend.start", (time.perf_counter() - started) * 1000.0))
    return Backend(spawned)


# --- starts
# -------------------------------------------------------------------------------------------------------


async def start_blank(wire: Wire) -> None:
    await wire.ok("project.new", {"crs": CRS})


async def start_template(wire: Wire, name: str) -> None:
    await wire.ok("project.new", {"template": name})


async def start_from_coypu(wire: Wire) -> dict[str, Any]:
    """A new project from the Kralupy `.coypu` file (the archive's line, runs and stops)."""
    await wire.ok("project.new", {"crs": CRS})
    return await wire.ok("import.coypu", {"path": str(KRALUPY_COYPU)})


async def start_from_landxml(wire: Wire) -> dict[str, Any]:
    await wire.ok("project.new", {"crs": CRS})
    return await wire.ok("import.landxml", {"path": str(KRALUPY_XML)})


# --- saves, reopens and the state a reopen must bring back
# -------------------------------------------------------


async def save_to(wire: Wire, path: Path) -> None:
    await wire.ok("project.save", {"path": str(path)})


async def reopen(wire: Wire, backend: Backend, path: Path) -> tuple[Backend, Wire]:
    """Close the session and stop its backend process, then open `path` in a new backend process. The
    assertions that follow read that reopened project."""
    await wire.close()
    await backend.stop()
    fresh = await start_backend("project.open")
    assert fresh.pid != backend.pid, "the reopen must run in a new backend process"
    reopened = await fresh.connect()
    await reopened.ok("project.open", {"path": str(path)})
    return fresh, reopened


async def project_state(wire: Wire) -> dict[str, Any]:
    """The project's content as `project.get` gives it, without what a save or an open sets by itself."""
    project = await wire.ok("project.get")
    return {k: v for k, v in project.items() if k not in VOLATILE_PROJECT_FIELDS}


async def alignment_hashes(wire: Wire, alignment_ids: list[str]) -> dict[str, str]:
    """The SHA-256 of each alignment's baked frame table: the same bytes mean the same geometry."""
    hashes: dict[str, str] = {}
    for alignment_id in alignment_ids:
        reply = await wire.call(
            "alignment.frame_table", {"alignment_id": alignment_id, "spacing_m": FRAME_SPACING_M}
        )
        digest = hashlib.sha256(json.dumps(reply.result, sort_keys=True).encode())
        for ref in sorted(reply.blobs, key=lambda r: r.name):
            digest.update(ref.name.encode())
            digest.update(reply.blob(ref.name))
        hashes[alignment_id] = digest.hexdigest()
    return hashes


# A save stamps the time, and an undo or a redo counts as a revision: neither is the project's content.
VOLATILE_COLUMNS = {"project": ("saved_at", "revision")}


def dump_tables(path: Path) -> dict[str, list]:
    """Every table of a saved file, its rows sorted, so two saves compare table by table. The columns that a
    save or a history step changes by itself are left out (`VOLATILE_COLUMNS`)."""
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        names = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        dump: dict[str, list] = {}
        for table in sorted(names):
            columns = [row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')]
            kept = [c for c in columns if c not in VOLATILE_COLUMNS.get(table, ())]
            query = "SELECT " + ", ".join(f'"{c}"' for c in kept) + f' FROM "{table}"'
            dump[table] = sorted(conn.execute(query).fetchall(), key=repr)
        return dump
    finally:
        conn.close()


# --- the design steps (phase 2)
# -----------------------------------------------------------------------------------


async def derive_design(wire: Wire, alignment_id: str) -> str:
    reply = await wire.ok("design.derive", {"alignment_id": alignment_id})
    assert reply["stored"] is True, reply["report"]
    return reply["design_id"]


async def get_design(wire: Wire, design_id: str) -> dict[str, Any]:
    return await wire.ok("design.get", {"design_id": design_id})


def move_pi_edit(design: dict[str, Any], index: int, east_m: float = 0.0, north_m: float = 0.0) -> dict:
    pi = design["pis"][index]
    return {"kind": "move_pi", "index": index, "e": pi["e"] + east_m, "n": pi["n"] + north_m}


def move_vpi_edit(design: dict[str, Any], index: int, height_m: float) -> dict:
    vpi = design["vpis"][index]
    return {"kind": "move_vpi", "index": index, "height": vpi["height"] + height_m}


async def preview_edit(wire: Wire, step: str, design_id: str, edit: dict, seq: int) -> Reply:
    """A ghost preview (criterion 6: its time is recorded). The reply's blobs are the ghost."""
    reply = await wire.timed(
        step, "design.preview", "design.preview", {"design_id": design_id, "edit": edit, "seq": seq}
    )
    return reply


async def commit_edit(wire: Wire, step: str, design_id: str, edit: dict) -> dict[str, Any]:
    reply = await wire.timed(step, "design.edit", "design.edit", {"design_id": design_id, "edit": edit})
    return reply.result


async def add_parallel(wire: Wire, reference_id: str, side: int, spacing_m: float) -> dict[str, Any]:
    return await wire.ok(
        "design.add_parallel",
        {"reference_id": reference_id, "side": side, "rule": {"d": spacing_m, "widening": []}},
    )


async def history_entries(wire: Wire) -> list[dict[str, Any]]:
    return (await wire.ok("history.list", {"limit": 1000}))["entries"]


async def undo(wire: Wire) -> dict[str, Any]:
    return await wire.ok("history.undo")


async def redo(wire: Wire) -> dict[str, Any]:
    return await wire.ok("history.redo")


# --- the section and corridor steps (phase 2)
# ---------------------------------------------------------------------


async def section_ref(wire: Wire, name: str) -> str:
    listed = (await wire.ok("section.list"))["sections"]
    match = next(section for section in listed if section["name"] == name and section["section_ref"])
    return match["section_ref"]


async def assign_double_then_single(
    wire: Wire, design_id: str, parallel_id: str, start_m: float, change_m: float, end_m: float
) -> dict[str, Any]:
    """The ballasted double section from `start_m` to `change_m`, bound to the derived track as its other
    track, then the single section to `end_m`: one change of section partway along (P2-3)."""
    regions = [
        {
            "station_from": start_m,
            "station_to": change_m,
            "section_ref": await section_ref(wire, SECTION_DOUBLE),
            "bindings": {"other_track": parallel_id},
        },
        {
            "station_from": change_m,
            "station_to": end_m,
            "section_ref": await section_ref(wire, SECTION_SINGLE),
        },
    ]
    return await wire.ok("section.assign", {"design_id": design_id, "regions": regions})


async def alignment_span(wire: Wire, alignment_id: str) -> tuple[float, float]:
    """The first and last absolute station of an alignment, from the project's summary."""
    project = await wire.ok("project.get")
    summary = next(a for a in project["alignments"] if a["alignment_id"] == alignment_id)
    return summary["station_start"], summary["station_end"]


async def build_corridor(wire: Wire, step: str, design_id: str, spacing_m: float = 5.0) -> dict[str, Any]:
    reply = await wire.timed(
        step, "corridor.build", "corridor.build", {"design_id": design_id, "spacing_m": spacing_m}
    )
    return reply.result


async def design_snapshot(wire: Wire, design_id: str) -> dict[str, Any]:
    """What an undo must restore for one design: its PIs, VPIs, cant and section regions (revision aside)."""
    design = await get_design(wire, design_id)
    return {
        "pis": design["pis"],
        "vpis": design["vpis"],
        "cant": design["cant"],
        "section_regions": design["section_regions"],
    }


async def history_cursor(wire: Wire) -> int:
    return (await wire.ok("history.list", {"limit": 1}))["cursor"]


# --- the ground (phase 2, P2-3)
# -----------------------------------------------------------------------------------


def write_synthetic_ground(
    path: Path, bbox: tuple[float, float, float, float], *, height: Any = None
) -> Path:
    """The repository's synthetic terrain (`fixtures/synthetic/terrain.py`) as a LandXML TIN surface over
    `bbox` (E0, N0, E1, N1) with a margin. Its heights are the analytic surface, so a cut and a fill are known
    in closed form; the file is written into the test's folder, never the repository. `height(e, n)` replaces
    the surface, as scenario 1's ground with its valley does (T-241)."""
    from fixtures.synthetic.terrain import surface

    e0, n0, e1, n1 = bbox
    es = np.arange(e0 - GROUND_MARGIN_M, e1 + GROUND_MARGIN_M + GROUND_CELL_M, GROUND_CELL_M)
    ns = np.arange(n0 - GROUND_MARGIN_M, n1 + GROUND_MARGIN_M + GROUND_CELL_M, GROUND_CELL_M)
    grid_e, grid_n = np.meshgrid(es, ns)
    heights = (surface if height is None else height)(grid_e, grid_n)
    rows, cols = grid_e.shape
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2" version="1.2">',
        '<Units><Metric linearUnit="meter" areaUnit="squareMeter" volumeUnit="cubicMeter"/></Units>',
        f'<CoordinateSystem name="synthetic" epsgCode="{CRS.split(":")[1]}"/>',
        '<Surfaces><Surface name="synthetic ground"><Definition surfType="TIN"><Pnts>',
    ]
    for row in range(rows):
        for col in range(cols):
            point_id = row * cols + col + 1
            north, east, height = float(grid_n[row, col]), float(grid_e[row, col]), float(heights[row, col])
            lines.append(f'<P id="{point_id}">{north!r} {east!r} {height!r}</P>')
    lines.append("</Pnts><Faces>")
    for row in range(rows - 1):
        for col in range(cols - 1):
            a = row * cols + col + 1
            b, c, d = a + 1, a + cols, a + cols + 1
            lines.append(f"<F>{a} {b} {d}</F>")
            lines.append(f"<F>{a} {d} {c}</F>")
    lines.append("</Faces></Definition></Surface></Surfaces>")
    lines.append("</LandXML>")
    path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    return path


async def import_synthetic_ground(wire: Wire, path: Path) -> dict[str, Any]:
    """The synthetic ground as a terrain source of the project (P2-3): a LandXML surface, read by the ordinary
    reader and recorded like any imported file."""
    return await wire.ok(
        "import.run",
        {
            "path": str(path),
            "kind": "terrain",
            "format_id": "landxml-surface",
            "settings": {"horizontal_crs": CRS},
            "name": "synthetic ground",
            "attribution": "synthetic test terrain",
            "licence": "CC0",
        },
    )


# --- the station geometry (phase 3)
# -------------------------------------------------------------------------------


def straight_point(design: dict[str, Any], station: float, offset_m: float = 0.0) -> tuple[float, float]:
    """The plan point (E, N) of a design on one of its straights, at an absolute station, `offset_m` to the
    left.

    The straight after PI i starts at its exit tangent point, `t2` metres from the PI along the line to PI
    i+1, and ends at the entry tangent point of PI i+1: both stations come from `design.get`'s `pi_info`, so
    the point is float64 on the design's own geometry."""
    pis, infos = design["pis"], design["pi_info"]
    for index in range(len(pis) - 1):
        if infos[index]["st_m"] <= station <= infos[index + 1]["ts_m"]:
            break
    else:
        raise AssertionError(f"station {station} lies on no straight of the design")
    de = pis[index + 1]["e"] - pis[index]["e"]
    dn = pis[index + 1]["n"] - pis[index]["n"]
    length = (de * de + dn * dn) ** 0.5
    ue, un = de / length, dn / length
    tangent_e = pis[index]["e"] + ue * infos[index]["t2_m"]
    tangent_n = pis[index]["n"] + un * infos[index]["t2_m"]
    along = station - infos[index]["st_m"]
    east = tangent_e + ue * along - un * offset_m
    north = tangent_n + un * along + ue * offset_m
    return east, north


def heading_of_straight(design: dict[str, Any], station: float) -> float:
    """The heading [rad, from +E counter-clockwise] of the straight that holds `station`."""
    import math

    origin = straight_point(design, station)
    ahead = straight_point(design, station + 1.0)
    return math.atan2(ahead[1] - origin[1], ahead[0] - origin[0])


def height_on(design: dict[str, Any], station: float) -> float:
    """The design's height at a station, linear between its VPIs (a short track needs no more)."""
    import numpy as np

    stations = [vpi["station"] for vpi in design["vpis"]]
    heights = [vpi["height"] for vpi in design["vpis"]]
    return float(np.interp(station, stations, heights))


async def create_crossing(
    wire: Wire,
    main: dict[str, Any],
    station: float,
    angle_deg: float,
    mode: str = "heavy_rail",
    half_m: float = 300.0,
) -> str:
    """A straight design through the main track's centre at `station`, crossing it at `angle_deg` (1:9 is
    atan(1/9)), `half_m` either side of the crossing: a crossing track for a diamond or a slip."""
    import math

    half = half_m
    e, n = straight_point(main, station)
    heading = heading_of_straight(main, station) + math.radians(angle_deg)
    de, dn = half * math.cos(heading), half * math.sin(heading)
    h = height_on(main, station)
    created = await wire.ok(
        "design.create",
        {
            "name": f"Crossing at {station:.0f}",
            "mode": mode,
            "pis": [{"e": e - de, "n": n - dn}, {"e": e + de, "n": n + dn}],
            "vpis": [{"station": 0.0, "height": h}, {"station": 2.0 * half, "height": h}],
        },
    )
    return created["design_id"]


async def create_short_track(
    wire: Wire, main: dict[str, Any], station_from: float, station_to: float, offset_m: float, name: str
) -> str:
    """A straight design parallel to the main track, `offset_m` to its left, between two stations."""
    start = straight_point(main, station_from, offset_m)
    end = straight_point(main, station_to, offset_m)
    h = height_on(main, station_from)
    created = await wire.ok(
        "design.create",
        {
            "name": name,
            "pis": [{"e": start[0], "n": start[1]}, {"e": end[0], "n": end[1]}],
            "vpis": [
                {"station": 0.0, "height": h},
                {"station": ((end[0] - start[0]) ** 2 + (end[1] - start[1]) ** 2) ** 0.5, "height": h},
            ],
        },
    )
    return created["design_id"]


# --- the exit tour's shared builders (T-207 D): moved from test_exit_phase3.py, unchanged
# ----------------------------------------------------------------------------------------------------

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

SIGNAL_STATION = 5038.0

SIGNAL_OFFSET_M = 2.5

FENCE_STATION = 5038.0

FENCE_OFFSET_M = -3.0

BENCH_STATION = 5044.0

BENCH_OFFSET_M = -4.5

TRAM_ORIGIN = (-737000.0, -1023500.0)  # the Kralupy area, in EPSG:5514 (negative Křovák values)

TRAM_LENGTH_M = 1000.0

TRAM_SPACING_M = 3.0

CROSS_HALF_M = 300.0  # the cross street is 600 m, crossing the tram line at 75 degrees

CROSS_ANGLE_DEG = 75.0

LINK_LENGTH_M = 600.0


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


def _wire(state: Station) -> Wire:
    assert state.wire is not None
    return state.wire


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


async def _topology_passes(wire: Wire, mode: str) -> None:
    result = await wire.ok("topology.validate", {"mode": mode})
    assert result["warnings"] == [], result["warning_refs"]


def _station_of(design: dict[str, Any], east: float, north: float) -> float:
    """The absolute station of a point on the design's first straight, along its line."""
    s0 = design["pi_info"][0]["st_m"]
    e0, n0 = straight_point(design, s0)
    heading = heading_of_straight(design, s0)
    return s0 + (east - e0) * math.cos(heading) + (north - n0) * math.sin(heading)


async def _activate_example_packs(wire: Wire) -> dict[str, str]:
    """The example rule packs of the repository, imported from their files and made the active pack of each
    mode (idempotent: an import of a pack already held answers its hash). Returns the active hash by mode."""
    for pack in sorted(RULE_PACKS.glob("example_*.yaml")):
        imported = await wire.ok("rules.import", {"text": pack.read_text(encoding="utf-8")})
        await wire.ok("rules.set_active", {"mode": imported["modes"][0], "hash": imported["hash"]})
    return {row["mode"]: row["hash"] for row in (await wire.ok("rules.list"))["active"]}


TRAM_TURNOUT = "tram_turnout_r50_1in5"

TURNOUT_OFFSET_M = 500.0  # the turnout's toe, on the near track

STREET_OFFSET_M = 600.0  # the cross street's crossing of the tram tracks, clear of the turnout

BRANCH_PI1_M = 4.0  # the branch's first PI, along the leg's end heading

BRANCH_RADIUS_M = 25.0  # the example tram pack's radius.min for a 40 km/h band

BRANCH_HEADING_DEG = 20.0  # the branch's heading after its curve

BRANCH_LENGTH_M = 80.0

BRANCH_VPI_M = 60.0


def _line(
    origin: tuple[float, float], heading_deg: float, length: float
) -> tuple[dict[str, float], dict[str, float]]:
    e, n = origin
    ca, sa = math.cos(math.radians(heading_deg)), math.sin(math.radians(heading_deg))
    return {"e": e, "n": n}, {"e": e + length * ca, "n": n + length * sa}


def _vpis(length: float) -> list[dict[str, float]]:
    return [{"station": 0.0, "height": 200.0}, {"station": length, "height": 200.0}]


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

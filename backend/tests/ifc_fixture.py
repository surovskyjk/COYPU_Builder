"""The IFC acceptance fixture (T-227 contract 1): a project of scenario 1's size, built through the server's
commands and saved, so that the acceptance and GlobalId stability tests export one known project.

`build(project_dir, seed)` makes it in a fresh in-process session and returns the saved `.coypub`:

- the open Kralupy design over its whole length and a parallel track derived from it (T-244), each with one
  section region and its corridor, on the repository's synthetic terrain (`quantity_support.build_kralupy`);
- a turnout on each track, with its generated legs;
- the catenary on both tracks: the array of masts on the design, and a catenary laid out by rule, masts with
  their contact wires, on each track; a platform laid out by rule; a level crossing of a synthetic service
  road;
- a bridge with three piers, a tunnel, a culvert and a retaining wall;
- `PLACED_OBJECTS` placed objects from `seed`: two thirds anchored to the tracks, a third to the world;
- four stages, the last holding only objects to be removed, every status, the common property sets on
  `COMMON_SET_OBJECTS` objects and `OVERRIDES` class overrides;
- the quantities computed.

Nothing in it comes from a survey: the terrain, the road and every placed object are synthetic, and the
families and rules are the built-in examples. `cached` builds one project per seed for the whole run.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Final

import numpy as np

from coypu_kernel.lrs import frames
from coypu_server.design_commands import active_entry
from coypu_server.inproc import InProcessSession
from coypu_server.sections import design_alignment
from quantity_support import CORRIDOR_SPACING_M, build_kralupy

SEED: Final = 227
TIME: Final = "2026-12-19T12:00:00"
PLACED_OBJECTS: Final = 300
WORLD_SHARE: Final = 3
"""Every third placed object is anchored to the world, the others to a track."""
COMMON_SET_OBJECTS: Final = 20
LEVEL_ITEM: Final = "catenary_mast_h"
PLANE_ITEM: Final = "platform_edge_block"
WORLD_ITEM: Final = "bollard"
SEEDED_FROM: Final = 500.0
SEEDED_TO: Final = 16_000.0
PARALLEL_FROM: Final = 4100.0
PARALLEL_TO: Final = 12_000.0
WORLD_OFFSET_M: Final = (12.0, 30.0)
"""A world-anchored object stands this far from the design's centreline, on either side."""
BRIDGE: Final = ("bridge_beam_spans_max30", 2000.0, 2120.0)
TUNNEL: Final = ("tunnel_single_track", 7000.0, 7600.0)
CULVERT: Final = ("culvert_box_2x2", 8000.0, 8010.0)
WALL: Final = ("retaining_wall_l", 8500.0, 8700.0)
CATENARY_RULE: Final = "example_catenary"
CATENARY_MAIN: Final = (9500.0, 10500.0)
CATENARY_PARALLEL: Final = (9000.0, 10000.0)
PLATFORM_RULE: Final = ("example_platform", 11000.0, 11300.0)
CROSSING_RULE: Final = "example_crossing"
CROSSING_STATION: Final = 13_500.0
CROSSING_ANGLE_DEG: Final = 70.0
ROAD_HALF_LENGTH_M: Final = 200.0
TURNOUT: Final = "heavy_rail_turnout_r500_1in12"
TURNOUT_STATIONS: Final = (2600.0, 6000.0)
"""A turnout on the design, and one on the parallel track."""
STAGES: Final = (
    ("Preparation", "2027-03-01", "2027-05-31"),
    ("Track works", "2027-06-01", "2027-09-30"),
    ("Systems", "2027-10-01", "2027-12-15"),
    ("Removals", "2028-01-10", "2028-02-28"),
)
"""The four stages in order; the last holds only the objects to be removed."""
STATUSES: Final = ("existing", "new", "modified", "to_be_removed")
OVERRIDES: Final = (
    (LEVEL_ITEM, "IfcColumn", "STANDCOLUMN"),
    (WORLD_ITEM, "IfcBuildingElementProxy", "ELEMENT"),
    (PLANE_ITEM, "IfcKerb", "USERDEFINED"),
)
"""One override on the first placed object of each item: the class and the type sent to `entity.set_ifc`."""


@dataclass(frozen=True)
class Placed:
    """The placed objects by their anchor, in the order they were placed."""

    track: tuple[str, ...]
    world: tuple[str, ...]


@dataclass(frozen=True)
class Ids:
    """The ids of what the fixture made, saved beside the project as `<stem>.json` (`ids_of`)."""

    design: str
    parallel: str
    road: str
    structures: tuple[str, ...]
    array: str
    catenary_main: str
    catenary_parallel: str
    platform: str
    crossing: str
    junctions: tuple[str, ...]
    track_objects: tuple[str, ...]
    world_objects: tuple[str, ...]
    overridden: tuple[str, ...]

    @property
    def tracks(self) -> tuple[str, str]:
        return self.design, self.parallel


def _rule(tracks: list[tuple[str, float, float]], rule: str, road: str | None = None) -> dict[str, Any]:
    inputs: dict[str, Any] = {
        "tracks": [{"design": design, "s_from": s_from, "s_to": s_to} for design, s_from, s_to in tracks],
        "side": 1,
    }
    if road is not None:
        inputs["road"] = road
    return {"kind": "rule", "ref": "", "spec": {"kind": "rule", "rule": rule, "inputs": inputs}}


def _alignment(session: InProcessSession, design_id: str) -> Any:
    project = session.project
    assert project is not None
    entry = active_entry(project, design_id)
    assert entry is not None
    return design_alignment(project, entry)


def _road(session: InProcessSession, design_id: str) -> str:
    """A straight synthetic service road crossing the design at `CROSSING_STATION`, at
    `CROSSING_ANGLE_DEG` to it, flat at the rail's height there."""
    alignment = _alignment(session, design_id)
    frame = frames(alignment, np.array([CROSSING_STATION]))
    e, n, h = (float(value) for value in frame.origin[0])
    heading = float(frame.heading[0]) + math.radians(CROSSING_ANGLE_DEG)
    de, dn = ROAD_HALF_LENGTH_M * math.cos(heading), ROAD_HALF_LENGTH_M * math.sin(heading)
    length = 2.0 * ROAD_HALF_LENGTH_M
    created = session.call(
        "design.create",
        {
            "name": "Service road",
            "mode": "road_service",
            "pis": [{"e": e - de, "n": n - dn, "radius": None}, {"e": e + de, "n": n + dn, "radius": None}],
            "vpis": [{"station": 0.0, "height": h}, {"station": 0.5 * length, "height": h}],
        },
    )
    return created["design_id"]


def _place_objects(session: InProcessSession, design: str, parallel: str, seed: int) -> Placed:
    rng = np.random.default_rng(seed)
    main = _alignment(session, design)
    track: list[str] = []
    world: list[str] = []
    for index in range(PLACED_OBJECTS):
        if index % WORLD_SHARE == WORLD_SHARE - 1:
            s = float(rng.uniform(SEEDED_FROM, SEEDED_TO))
            frame = frames(main, np.array([s]))
            e, n, h = (float(value) for value in frame.origin[0])
            heading = float(frame.heading[0])
            side = 1.0 if rng.uniform() < 0.5 else -1.0
            offset = side * float(rng.uniform(*WORLD_OFFSET_M))
            placement = {
                "kind": "world",
                "e": e - offset * math.sin(heading),
                "n": n + offset * math.cos(heading),
                "h": h + float(rng.uniform(0.0, 1.0)),
                "yaw": float(rng.uniform(-math.pi, math.pi)),
            }
            world.append(
                session.call("object.place", {"ref": WORLD_ITEM, "placement": placement})["object_id"]
            )
            continue
        on_parallel = len(track) % 4 == 3
        low, high = (PARALLEL_FROM, PARALLEL_TO) if on_parallel else (SEEDED_FROM, SEEDED_TO)
        placement = {
            "kind": "lrs",
            "alignment_id": parallel if on_parallel else design,
            "s": float(rng.uniform(low, high)),
            "y": float(rng.uniform(-8.0, 8.0)),
            "z": float(rng.uniform(0.0, 1.5)),
            "heading_offset": float(rng.uniform(-0.4, 0.4)),
        }
        ref = LEVEL_ITEM if len(track) % 2 == 0 else PLANE_ITEM
        track.append(session.call("object.place", {"ref": ref, "placement": placement})["object_id"])
    return Placed(tuple(track), tuple(world))


def _stages_and_statuses(session: InProcessSession, placed: Placed, structures: list[str]) -> None:
    """Four stages; every status on the placed objects in turn; the objects to be removed go to the last
    stage, and the others and the structures to the first three."""
    stage_ids = [
        session.call("stage.create", {"name": name, "planned_start": start, "planned_end": end})["id"]
        for name, start, end in STAGES
    ]
    by_status: dict[str, list[str]] = {status: [] for status in STATUSES}
    for index, object_id in enumerate((*placed.track, *placed.world)):
        by_status[STATUSES[index % len(STATUSES)]].append(object_id)
    for status, ids in by_status.items():
        session.call("entity.set_status", {"ids": ids, "status": status})
    staged = [*by_status["existing"], *by_status["new"], *by_status["modified"]]
    for index, stage_id in enumerate(stage_ids[:3]):
        session.call("entity.set_stage", {"ids": staged[index::3], "stage_id": stage_id})
    session.call("entity.set_stage", {"ids": structures, "stage_id": stage_ids[0]})
    session.call("entity.set_stage", {"ids": by_status["to_be_removed"], "stage_id": stage_ids[3]})


def _common_sets(session: InProcessSession, placed: Placed) -> None:
    for index, object_id in enumerate(placed.track[:COMMON_SET_OBJECTS]):
        props = {
            "classification": {"system": "Fixture classes", "code": f"FX-{index:02d}"},
            "material": {"name": "steel" if index % 2 == 0 else "concrete"},
            "manufacturer": {"name": "Fixture works"},
            "product_type": {"name": f"Type {index % 5}"},
        }
        session.call("entity.set_props", {"id": object_id, "props": props})


def _overrides(session: InProcessSession, placed: Placed) -> tuple[str, ...]:
    """The track objects alternate the level and the plane item, from the level one."""
    first = {LEVEL_ITEM: placed.track[0], PLANE_ITEM: placed.track[1], WORLD_ITEM: placed.world[0]}
    chosen = []
    for item, ifc_class, predefined in OVERRIDES:
        object_id = first[item]
        session.call(
            "entity.set_ifc", {"ids": [object_id], "ifc_class": ifc_class, "predefined_type": predefined}
        )
        chosen.append(object_id)
    return tuple(chosen)


def _array_id(session: InProcessSession, known: set[str]) -> str:
    project = session.project
    assert project is not None
    return next(
        row_id for row_id, row in project.design.items() if row.kind == "generator" and row_id not in known
    )


def build(project_dir: Path, seed: int = SEED) -> Path:
    """Builds the acceptance fixture in `project_dir` and returns the saved project file; its ids are saved
    beside it."""
    project_dir.mkdir(parents=True, exist_ok=True)
    model = build_kralupy(project_dir, catenary=LEVEL_ITEM, double=False)
    session = model.session
    try:
        design, parallel = model.design_id, model.parallel_id
        packs = session.call("rules.list", {})["packs"]
        pack = next(p for p in packs if p["source"] == "builtin" and "heavy_rail" in p["modes"])
        session.call("rules.set_active", {"mode": "heavy_rail", "hash": pack["hash"]})
        structures = [
            session.call(
                "structure.place", {"alignment_id": design, "s_from": s_from, "s_to": s_to, "family": family}
            )["structure_id"]
            for family, s_from, s_to in (BRIDGE, TUNNEL, CULVERT, WALL)
        ]
        generators = {}
        generators["catenary_main"] = session.call(
            "generator.create", _rule([(design, *CATENARY_MAIN)], CATENARY_RULE)
        )["generator_id"]
        generators["catenary_parallel"] = session.call(
            "generator.create", _rule([(parallel, *CATENARY_PARALLEL)], CATENARY_RULE)
        )["generator_id"]
        rule, s_from, s_to = PLATFORM_RULE
        generators["platform"] = session.call("generator.create", _rule([(design, s_from, s_to)], rule))[
            "generator_id"
        ]
        road = _road(session, design)
        main = _alignment(session, design)
        crossing_range = (CROSSING_STATION - 500.0, min(CROSSING_STATION + 500.0, float(main.station_end)))
        generators["crossing"] = session.call(
            "generator.create", _rule([(design, *crossing_range)], CROSSING_RULE, road)
        )["generator_id"]
        array = _array_id(session, set(generators.values()))
        junctions = []
        for track, station in zip((design, parallel), TURNOUT_STATIONS, strict=True):
            placement = {"main": track, "station": station, "hand": "left"}
            junctions.append(
                session.call("junction.place", {"family": TURNOUT, "placement": placement})["junction_id"]
            )
        placed = _place_objects(session, design, parallel, seed)
        _stages_and_statuses(session, placed, structures)
        _common_sets(session, placed)
        overridden = _overrides(session, placed)
        build_corridors(session, (design, parallel))
        session.call("quantities.compute", {})
        session.settle()
        path = project_dir / f"ifc_acceptance_{seed}.coypub"
        session.save_as(str(path))
        ids = Ids(
            design=design,
            parallel=parallel,
            road=road,
            structures=tuple(structures),
            array=array,
            junctions=tuple(junctions),
            track_objects=placed.track,
            world_objects=placed.world,
            overridden=overridden,
            **generators,
        )
        path.with_suffix(".json").write_bytes(json.dumps(asdict(ids), indent=1).encode("utf-8"))
    finally:
        model.close()
    return path


def ids_of(path: Path) -> Ids:
    """The ids the fixture saved beside the project file `path`."""
    data = json.loads(path.with_suffix(".json").read_bytes())
    return Ids(**{key: tuple(value) if isinstance(value, list) else value for key, value in data.items()})


def build_corridors(session: InProcessSession, tracks: tuple[str, ...]) -> None:
    """Sweeps the tracks' corridors (`corridor.build` keeps its result in the session, not in the file), so an
    export has their courses and earthworks."""
    for track in tracks:
        session.call("corridor.build", {"design_id": track, "spacing_m": CORRIDOR_SPACING_M})
    session.settle()


def export(session: InProcessSession, ids: Ids, out: Path, **options: Any) -> dict[str, Any]:
    """Builds the corridors as they stand, then exports through `ifc.export` with the fixed header time."""
    build_corridors(session, ids.tracks)
    return session.call(
        "ifc.export", {"path": str(out), "overwrite": True, "options": {"time": TIME, **options}}
    )


_BUILT: dict[int, Path] = {}


def cached(tmp_path_factory: Any, seed: int = SEED) -> Path:
    """The fixture of `seed`, built once for the whole test run."""
    if seed not in _BUILT or not _BUILT[seed].is_file():
        _BUILT[seed] = build(tmp_path_factory.mktemp(f"ifc_acceptance_{seed}"), seed)
    return _BUILT[seed]


def open_copy(path: Path, directory: Path) -> InProcessSession:
    """A session on a copy of the fixture in `directory`, so that a test's edits never reach the cached
    file."""
    directory.mkdir(parents=True, exist_ok=True)
    copy = directory / path.name
    copy.write_bytes(path.read_bytes())
    session = InProcessSession()
    session.open_project(str(copy))
    build_corridors(session, ids_of(path).tracks)
    return session


# --- the export of the fixture and the facts of the snapshot it read (acceptance 1, 4 and 5) ----------------


@dataclass(frozen=True)
class Exported:
    """One export of the fixture through `ifc.export`, and the facts of the snapshot the export read, taken
    while its session was open: `pieces` counts the products of the tracks' pieces, the junctions' rails and
    bearers and the terrain tiles by `(class, predefined type)`; `meshes` maps a product's GlobalId to its
    backend mesh's vertices (E, N, H); `alignments` are the kernel alignments the export wrote, by
    GlobalId."""

    path: Path
    reply: dict[str, Any]
    seconds: float
    pieces: dict[tuple[str, str | None], int]
    meshes: dict[str, np.ndarray]
    alignments: dict[str, Any]
    project_id: str
    bcf_ids: dict[str, str]
    """`review_bcf.component_global_id` of each placed object, by object id (F180)."""


def _world(matrix: np.ndarray, vertices: np.ndarray) -> np.ndarray:
    return vertices @ matrix[:3, :3].T + matrix[:3, 3]


def _piece_facts(
    view: Any, project_id: str, counts: dict[tuple[str, str | None], int], meshes: dict[str, np.ndarray]
) -> None:
    import uuid

    from coypu_io_ifc.elements_track import EARTHWORK_KINDS, RAIL_SIDES, VOIDING_KINDS
    from coypu_io_ifc.guid import global_id_for_path
    from coypu_io_ifc.mapping import JUNCTION_RAIL_TYPES, course_type

    def add(key: tuple[str, str | None], path: str | None, vertices: np.ndarray | None) -> None:
        counts[key] = counts.get(key, 0) + 1
        if path is not None and vertices is not None:
            meshes[global_id_for_path(project_id, path)] = np.asarray(vertices, dtype=np.float64)

    voided = False
    for entity in view.entities():
        if entity.kind == "junction" and entity.junction_part is not None:
            junction = str(uuid.UUID(entity.id))
            part = entity.junction_part()
            for index, rail in enumerate(part.rails):
                predefined, _object_type = JUNCTION_RAIL_TYPES.get(rail.role, ("USERDEFINED", rail.role))
                add(("IfcRail", predefined), f"junction/{junction}/rail/{index}", rail.mesh.vertices)
            if part.bearers:
                add(("IfcTrackElement", "SLEEPER"), None, None)
            continue
        design = str(uuid.UUID(entity.id)) if entity.kind == "alignment_design" else None
        for stream in (entity.track_pieces, entity.corridor_pieces) if design is not None else ():
            if stream is None:
                continue
            for piece in stream():
                rails = dict(piece.rails)
                for surface, side in RAIL_SIDES:
                    if surface in rails:
                        add(("IfcRail", "RAIL"), f"rail/{design}/{piece.key}/{side}", rails[surface].vertices)
                for code, mesh in piece.courses:
                    if mesh.triangles.size:
                        add(
                            ("IfcCourse", course_type(code)[0]),
                            f"course/{design}/{code}/{piece.key}",
                            mesh.vertices,
                        )
                earth = dict(piece.earthworks)
                for kind, ifc_class, predefined in EARTHWORK_KINDS:
                    mesh = earth.get(kind)
                    if mesh is not None and mesh.triangles.size:
                        add((ifc_class, predefined), f"earthworks/{design}/{kind}/{piece.key}", mesh.vertices)
                        voided = voided or kind in VOIDING_KINDS
    if voided:
        add(("IfcGeographicElement", "TERRAIN"), None, None)


def _body_facts(view: Any, project_id: str, meshes: dict[str, np.ndarray]) -> None:
    from coypu_io_ifc.elements_objects import assembly_part_path, object_global_id
    from coypu_io_ifc.elements_structures import (
        _bridge_elements,
        _present,
        bridge_element_path,
        lining_path,
    )
    from coypu_io_ifc.guid import global_id, global_id_for_path

    items = view.item_meshes()
    for entity in view.entities():
        if entity.kind == "object" and entity.pose is not None and entity.parts:
            world = np.asarray(entity.pose.world, dtype=np.float64)
            for part in entity.parts:
                if part.world_mesh is not None:
                    vertices = np.asarray(part.world_mesh.vertices, dtype=np.float64)
                elif part.mesh_key in items:
                    vertices = _world(
                        world @ np.asarray(part.local, dtype=np.float64), items[part.mesh_key].vertices
                    )
                else:
                    continue
                if entity.role == "assembly":
                    meshes[global_id_for_path(project_id, assembly_part_path(entity.id, part.key))] = vertices
                else:
                    meshes[object_global_id(entity)] = vertices
        elif entity.kind == "structure" and entity.structure_bodies is not None:
            bodies = entity.structure_bodies()
            for part_name, found in _bridge_elements(bodies).items():
                for index, mesh in _present(found):
                    path = bridge_element_path(entity.id, part_name, index)
                    meshes[global_id_for_path(project_id, path)] = mesh.vertices
            for key, mesh in bodies.lining:
                if len(mesh.triangles):
                    meshes[global_id_for_path(project_id, lining_path(entity.id, key))] = mesh.vertices
            if bodies.body is not None and len(bodies.body.triangles):
                meshes[global_id(entity.id)] = bodies.body.vertices


_EXPORTED: dict[tuple[int, bool], Exported] = {}


def cached_export(tmp_path_factory: Any, terrain: bool = False, seed: int = SEED) -> Exported:
    """The fixture of `seed` exported once for the whole run through `ifc.export` (its child process, as in
    the app), with the terrain or without, and the facts of the snapshot it read."""
    import time

    from coypu_server import ifc_views
    from coypu_server.ifc_elements import object_guids
    from coypu_server.review_bcf import component_global_id

    key = (seed, terrain)
    if key in _EXPORTED and _EXPORTED[key].path.is_file():
        return _EXPORTED[key]
    project = cached(tmp_path_factory, seed)
    ids = ids_of(project)
    directory = tmp_path_factory.mktemp(f"ifc_export_{seed}_{'terrain' if terrain else 'plain'}")
    session = open_copy(project, directory / "session")
    seen: list[Any] = []
    real = ifc_views.snapshot_of

    def watched(*args: Any) -> Any:
        view = real(*args)
        seen.append(view)
        return view

    try:
        out = directory / f"ifc_acceptance_{seed}.ifc"
        build_corridors(session, ids.tracks)
        options = {"time": TIME, "terrain": terrain}
        ifc_views.snapshot_of = watched
        try:
            started = time.perf_counter()
            reply = session.call("ifc.export", {"path": str(out), "overwrite": True, "options": options})
            seconds = time.perf_counter() - started
        finally:
            ifc_views.snapshot_of = real
        (view,) = seen
        project_id = view.project().id
        pieces: dict[tuple[str, str | None], int] = {}
        meshes: dict[str, np.ndarray] = {}
        _piece_facts(view, project_id, pieces, meshes)
        if terrain:
            from coypu_io_ifc.terrain import DEFAULT_BUFFER_M

            tiles = view.terrain_tiles(DEFAULT_BUFFER_M) or ()
            pieces[("IfcGeographicElement", "TERRAIN")] = pieces.get(
                ("IfcGeographicElement", "TERRAIN"), 0
            ) + len(tiles)
        _body_facts(view, project_id, meshes)
        alignments = ifc_views.exported_alignments(view)
        state = session.project
        guids = object_guids(state)
        bcf_ids = {
            object_id: component_global_id(object_id, guids)
            for object_id in (*ids.track_objects, *ids.world_objects)
        }
    finally:
        session.close()
    _EXPORTED[key] = Exported(out, reply, seconds, pieces, meshes, alignments, project_id, bcf_ids)
    return _EXPORTED[key]

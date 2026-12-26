"""The model as one DXF (T-283, contract 3): `export.model_dxf_layers`, a read, and `export.model_dxf`, a job.

The handler checks the request and the target and reads the plan's own members on the event loop
(`drawing_context.plan_members`, `plan_objects_of`, `plan_structures_of`), so the file holds what the plan
view draws, from the same evaluations. `collect` then turns them on a worker thread into a `ModelDrawing`
(`coypu_io_drawings.model_dxf`), in metres of the project's CRS:

- **alignment**: a straight is a LINE and a curve an ARC in a 2D file; a transition is a polyline whose chords
  stay within the tolerance. In a 3D file the axis is one 3D polyline at the profile's height, its vertices at
  every element's ends and within the tolerance between them, since a DXF arc has one height only;
- **imported**: the axes of the imported alignments, the same way;
- **stationing**: a tick and the displayed chainage every `stationing_m`, through the chainage breaks;
- **track_centre** and **rail**: the track-plane centre and the running edges through the kernel's frames,
  with the cant applied; the rails stop where a junction's own rails run;
- **corridor** and **toe**: the feature lines of the built corridors, each point code on its own layer
  `<name>_<code>`, and the daylight lines;
- **structure**: the plan outlines, on the track's plane; **junction** and **junction_rail**;
- **object**: an INSERT per object, at its height and heading, with its name, type, station, track and id. The
  block is the plan hull of its mesh; objects of one item and one outline share a block;
- **label**: the names of the alignments, structures, junctions and objects;
- **contour**, **contour_index** and **terrain**: the ground over the content's box and a margin.

A station range keeps what stands inside it. What the file does not hold is named with its reason, never
dropped silently.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Final

import msgspec
import numpy as np

from coypu_design.alignment.chainage import displayed_station
from coypu_design.analysis.contours import contours, node_count
from coypu_design.sections.lines import DAYLIGHT, feature_runs, section_frames
from coypu_document import migrations
from coypu_drafting.annotate.chainage import chainage_stations
from coypu_drafting.view import PlanCorridor, PlanJunction, PlanObject, PlanStructure, PlanTerrain, PlanTrack
from coypu_drafting.views.plan import OUTLINED_KINDS
from coypu_drafting.views.plan_layers import convex_hull
from coypu_io_drawings.model_dxf import (
    ModelArc,
    ModelBlock,
    ModelDrawing,
    ModelEntity,
    ModelFace,
    ModelInsert,
    ModelLayer,
    ModelLine,
    ModelPolyline,
    ModelText,
    arc_degrees,
    check_layers,
    write_model_dxf,
)
from coypu_io_mesh.track import merge_ranges
from coypu_kernel.cancel import CancelToken
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames, to_xyz
from coypu_kernel.messages import MessageError, keyed
from coypu_kernel.sampling import bake_stations
from coypu_model.anchor import LrsAnchor
from coypu_protocol import messages_dxf as wire
from coypu_protocol.spec import ErrorCode, ExportObjectDTO
from coypu_server import handlers, junction_core
from coypu_server import sections as corridor_sections
from coypu_server.drawing_context import (
    plan_members,
    plan_objects_of,
    plan_structures_of,
    plan_terrain_of,
)
from coypu_server.export_issues import objects_dto
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.placement_scene import objects_of, scene
from coypu_server.session import ProjectState, Session, current_job, report_progress
from coypu_server.structure_scene import structures_of

SUFFIX: Final = ".dxf"
SPACING_M: Final = 5.0
"""The widest spacing of a sampled line: a vertical curve of 2 000 m stays within 2 mm of its chords."""
TOLERANCE_RANGE_M: Final = (0.0005, 0.1)
STATIONING_MIN_M: Final = 1.0
MARGIN_MAX_M: Final = 2000.0
CONTOUR_MIN_M: Final = 0.05
GROUND_NODES: Final = 1_000_000
"""The most grid nodes the contours are drawn from: above it the step doubles, and the report says so."""
TRIANGLE_NODES: Final = 125_000
"""The same for the ground's triangles, two per cell: at most about 250 000 faces."""
TICK_M: Final = 2.0
TEXT_M: Final = 1.5
LABEL_M: Final = 2.0
BLOCK_CHARACTER: Final = re.compile(r"[^A-Za-z0-9_-]+")
RING_DECIMALS: Final = 3
TAGS: Final = ("NAME", "TYPE", "STATION", "TRACK", "ID")
DIMENSIONS: Final = ("2d", "3d")

# key: (the name in English, the name in Czech, the colour, whether it is on)
LAYERS: Final[Mapping[str, tuple[str, str, str, bool]]] = {
    "alignment": ("ALIGNMENT", "OSA", "#d62728", True),
    "imported": ("IMPORTED_ALIGNMENT", "IMPORTOVANA_OSA", "#e377c2", True),
    "stationing": ("STATIONING", "STANICENI", "#7f7f7f", True),
    "track_centre": ("TRACK_CENTRE", "OSA_KOLEJE", "#ff7f0e", True),
    "rail": ("RAIL", "KOLEJNICE", "#1f77b4", True),
    "corridor": ("BREAKLINE", "HRANA", "#2ca02c", True),
    "toe": ("EARTHWORK_TOE", "PATA_SVAHU", "#8c564b", True),
    "junction": ("JUNCTION", "VYHYBKA", "#9467bd", True),
    "junction_rail": ("JUNCTION_RAIL", "KOLEJNICE_VYHYBKY", "#17becf", True),
    "structure": ("STRUCTURE", "STAVEBNI_OBJEKT", "#bcbd22", True),
    "object": ("OBJECT", "PRVEK", "#3366cc", True),
    "label": ("LABEL", "POPIS", "#444444", True),
    "contour": ("CONTOUR", "VRSTEVNICE", "#c49c6b", False),
    "contour_index": ("CONTOUR_INDEX", "VRSTEVNICE_HLAVNI", "#8b5a2b", False),
    "terrain": ("TERRAIN_TRIANGLES", "TEREN_TROJUHELNIKY", "#a0a0a0", False),
}
GROUND_KEYS: Final = ("contour", "contour_index", "terrain")


def default_layers(language: str) -> tuple[wire.ModelDxfLayerDTO, ...]:
    column = 1 if language == "cs" else 0
    return tuple(
        wire.ModelDxfLayerDTO(key=key, name=str(row[column]), colour=row[2], on=row[3])
        for key, row in LAYERS.items()
    )


@dataclass(frozen=True, eq=False)
class ObjectPlace:
    """An object as the export reads it: the plan's object, its height, and its track and station."""

    plan: PlanObject
    height: float
    track_id: str | None
    station: float | None


@dataclass(frozen=True, eq=False)
class ModelInput:
    """What the collection reads, as values taken on the event loop."""

    tracks: tuple[PlanTrack, ...]
    imported: tuple[tuple[str, str, Alignment], ...]  # id, name, alignment
    corridors: tuple[PlanCorridor, ...]
    junctions: tuple[tuple[str, float, PlanJunction], ...]  # the main track's id and the station there
    structures: tuple[PlanStructure, ...]
    structure_names: Mapping[str, str]
    objects: tuple[ObjectPlace, ...]
    terrain: PlanTerrain | None
    excluded: Mapping[str, tuple[tuple[float, float], ...]]  # each track's ranges with a junction's rails
    left_out: tuple[wire.ModelDxfLeftOutDTO, ...] = ()


@dataclass(frozen=True)
class ModelOptions:
    layers: tuple[wire.ModelDxfLayerDTO, ...]
    three_d: bool = False
    station_range: tuple[float, float] | None = None
    tolerance_m: float = 0.002
    stationing_m: float = 100.0
    contour_interval_m: float = 1.0
    margin_m: float = 50.0
    decimal_sign: str = "."

    def on(self, key: str) -> bool:
        return any(layer.key == key and layer.on for layer in self.layers)


def left_out(
    key: str, name: str = "", count: int = 1, objects: tuple[ExportObjectDTO, ...] = (), **args: Any
) -> wire.ModelDxfLeftOutDTO:
    message = keyed(MESSAGES, key, **args).message
    return wire.ModelDxfLeftOutDTO(
        key=key, message=message, name=name, count=count, args=args, objects=objects
    )


# --- the content ------------------------------------------------------------------------------------------


@dataclass(eq=False)
class _Collector:
    options: ModelOptions
    token: CancelToken
    entities: list[ModelEntity] = field(default_factory=list)
    blocks: dict[tuple[str, bytes], ModelBlock] = field(default_factory=dict)
    corridor_codes: dict[str, str] = field(default_factory=dict)  # layer key -> point code
    left: list[wire.ModelDxfLeftOutDTO] = field(default_factory=list)
    boxes: list[np.ndarray] = field(default_factory=list)

    def add(self, entity: ModelEntity) -> None:
        self.entities.append(entity)
        if len(self.entities) % 1000 == 0:
            self.token.check()

    def line(self, layer: str, points: np.ndarray, closed: bool = False) -> None:
        if len(points) >= 2:
            self.add(ModelPolyline(layer, np.asarray(points, dtype=np.float64), closed))

    def span(self, alignment: Alignment) -> tuple[float, float] | None:
        """The stations of an alignment the export covers, or None when the range misses it."""
        lo, hi = float(alignment.station_start), float(alignment.station_end)
        if self.options.station_range is not None:
            lo, hi = max(lo, self.options.station_range[0]), min(hi, self.options.station_range[1])
        return (lo, hi) if hi - lo > 1e-6 else None

    def inside(self, station: float) -> bool:
        limits = self.options.station_range
        return limits is None or limits[0] - 1e-6 <= station <= limits[1] + 1e-6

    def label(self, at: Sequence[float], text: str) -> None:
        if self.options.on("label") and text:
            self.add(ModelText("label", (float(at[0]), float(at[1]), float(at[2])), text, LABEL_M))

    # the tracks

    def axis(self, layer: str, alignment: Alignment, span: tuple[float, float]) -> None:
        if self.options.three_d:
            stations = _stations(alignment, span, self.options.tolerance_m)
            self.line(layer, _axis_points(alignment, stations))
            return
        horizontal = alignment.horizontal
        bounds = horizontal.stations
        for segment, a, b in zip(horizontal.segments, bounds[:-1], bounds[1:], strict=True):
            lo, hi = max(float(a), span[0]), min(float(b), span[1])
            if hi - lo <= 1e-9:
                continue
            scale = segment.length / (float(b) - float(a))
            u0, u1 = (lo - float(a)) * scale, (hi - float(a)) * scale
            if segment.kind == "line":
                start, end = segment.point([u0, u1])
                self.add(ModelLine(layer, (*map(float, start), 0.0), (*map(float, end), 0.0)))
            elif segment.kind == "arc":
                start, end = segment.point([u0, u1])
                centre = segment.center
                degrees = arc_degrees(centre, start, end, segment.curvature)
                at = (float(centre[0]), float(centre[1]), 0.0)
                self.add(ModelArc(layer, at, float(segment.radius), *degrees))
            else:
                sharpest = max(abs(segment.curvature_start), abs(segment.curvature_end), 1e-9)
                step = min(SPACING_M, math.sqrt(8.0 * self.options.tolerance_m / sharpest))
                count = max(2, math.ceil((u1 - u0) / step))
                points = segment.point(np.linspace(u0, u1, count + 1))
                self.line(layer, np.column_stack([points, np.zeros(len(points))]))

    def stationing(self, track: PlanTrack, span: tuple[float, float]) -> None:
        breaks = track.evaluation.design.chainage_breaks if track.evaluation is not None else ()
        stations = chainage_stations(*span, self.options.stationing_m, breaks)
        if len(stations) == 0:
            return
        fr = frames(track.alignment, stations)
        axis = _axis_points(track.alignment, stations)
        for index, station in enumerate(stations):
            across = np.array([-math.sin(fr.heading[index]), math.cos(fr.heading[index]), 0.0])
            at = axis[index]
            start, end = at - TICK_M * across, at + TICK_M * across
            self.add(ModelLine("stationing", tuple(map(float, start)), tuple(map(float, end))))
            foot = at + (TICK_M + 0.5) * across
            turn = math.degrees(math.atan2(across[1], across[0]))
            align = "left"
            if turn > 90.0 or turn <= -90.0:
                turn, align = turn - math.copysign(180.0, turn), "right"  # the text stays readable
            text = self.chainage(displayed_station(breaks, float(station)))
            self.add(ModelText("stationing", tuple(map(float, foot)), text, TEXT_M, turn, align))

    def chainage(self, metres: float) -> str:
        return f"{metres / 1000.0:.3f}".replace(".", self.options.decimal_sign)

    def track(self, track: PlanTrack, excluded: Sequence[tuple[float, float]]) -> None:
        span = self.span(track.alignment)
        if span is None:
            design = ExportObjectDTO(migrations.ALIGNMENT_DESIGN_KIND, track.id, track.name)
            self.left.append(left_out("dxf_model.outside_range", track.name, objects=(design,)))
            return
        self.boxes.append(_axis_points(track.alignment, _stations(track.alignment, span, 0.1))[:, :2])
        if self.options.on("alignment"):
            self.axis("alignment", track.alignment, span)
        if self.options.on("stationing"):
            self.stationing(track, span)
        if self.options.on("track_centre"):
            stations = _stations(track.alignment, span, self.options.tolerance_m)
            self.line("track_centre", frames(track.alignment, stations).origin)
        if self.options.on("rail"):
            half = track.gauge_mm / 2000.0
            for lo, hi in _outside(merge_ranges(excluded, *span), *span):
                stations = _stations(track.alignment, (lo, hi), self.options.tolerance_m)
                for side in (half, -half):
                    self.line("rail", to_xyz(track.alignment, stations, np.full(len(stations), side)))
        start = _axis_points(track.alignment, np.array([span[0]]))[0]
        self.label(start, track.name)

    # what stands on them

    def corridor(self, corridor: PlanCorridor) -> None:
        sections = [section for section in corridor.sections if self.inside(section.station)]
        if len(sections) < 2:
            return
        codes = sorted({code for section in sections for code in section.code if code})
        wanted = codes if self.options.on("corridor") else []
        toes = [DAYLIGHT] if self.options.on("toe") else []
        runs = feature_runs(sections, section_frames(sections), [*wanted, *toes])
        for code in wanted:
            for points, _along in runs[code]:
                key = f"corridor.{code}"
                self.corridor_codes[key] = code
                self.line(key, points)
        for points, _along in runs[DAYLIGHT] if toes else ():
            self.line("toe", points)

    def junction(self, main_id: str, station: float, junction: PlanJunction) -> None:
        if not self.inside(station):
            return
        at = to_xyz(junction.main, [station])[0]
        if self.options.on("junction"):
            size = 1.0
            for dx, dy in ((size, 0.0), (0.0, size)):
                step = np.array([dx, dy, 0.0])
                self.add(ModelLine("junction", tuple(map(float, at - step)), tuple(map(float, at + step))))
            for bearer in junction.components.crossing_points:
                s, y = bearer
                point = to_xyz(junction.main, [s], [y])[0]
                ring = point + 0.2 * np.array(
                    [[1, 0, 0], [0, 1, 0], [-1, 0, 0], [0, -1, 0]], dtype=np.float64
                )
                self.line("junction", ring, closed=True)
        if self.options.on("junction_rail"):
            for rail in junction.components.rails:
                self.line("junction_rail", to_xyz(junction.main, rail.points[:, 0], rail.points[:, 1]))

    def structure(self, structure: PlanStructure) -> bool:
        """Draws a structure's part and says whether any of it lies in the range."""
        rings: list[tuple[np.ndarray, bool]] = []
        if structure.outline is not None:
            rings.append((np.asarray(structure.outline, dtype=np.float64), True))
        elif structure.kind in OUTLINED_KINDS and len(structure.lines) >= 2:
            right, left = (np.asarray(line, dtype=np.float64) for line in structure.lines[:2])
            rings.append((np.vstack([right, left[::-1]]), True))
        else:
            rings.extend((np.asarray(line, dtype=np.float64), False) for line in structure.lines)
        limits = self.options.station_range
        drawn = False
        for ring, closed in rings:
            if limits is not None:
                if ring[:, 0].max() < limits[0] or ring[:, 0].min() > limits[1]:
                    continue
                ring = np.column_stack([np.clip(ring[:, 0], *limits), ring[:, 1]])
            if len(ring) >= 2:
                self.line("structure", to_xyz(structure.track, ring[:, 0], ring[:, 1]), closed)
                drawn = True
        for part in structure.parts:
            sy = np.asarray(part, dtype=np.float64)
            if not self.inside(float(sy[:, 0].mean())):
                continue
            world = to_xyz(structure.track, sy[:, 0], sy[:, 1])
            hull = convex_hull(world[:, :2])
            if len(hull) >= 3:
                height = np.full(len(hull), float(world[:, 2].mean()))
                self.line("structure", np.column_stack([hull, height]), closed=True)
                drawn = True
        return drawn

    def object(self, place: ObjectPlace, track_names: Mapping[str, str], breaks: Mapping[str, Any]) -> None:
        plan = place.plan
        cos, sin = math.cos(plan.heading), math.sin(plan.heading)
        world = np.asarray(plan.outline, dtype=np.float64).reshape(-1, 2) - np.array(plan.position)
        local = np.round(world @ np.array([[cos, -sin], [sin, cos]]), RING_DECIMALS) + 0.0
        if len(local) >= 3:  # one outline gives one block, whatever vertex its hull starts at
            local = np.roll(local, -int(np.lexsort((local[:, 1], local[:, 0]))[0]), axis=0)
        key = (plan.item, local.tobytes())
        block = self.blocks.get(key)
        if block is None:
            stem = BLOCK_CHARACTER.sub("_", plan.item).strip("_") or "OBJECT"
            number = 1 + sum(1 for item, _ring in self.blocks if item == plan.item)
            rings = (local,) if len(local) >= 3 else (0.25 * np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]]),)
            taken = {held.name for held in self.blocks.values()}
            name = f"{stem}_{number}"
            while name in taken:
                number += 1
                name = f"{stem}_{number}"
            block = ModelBlock(name, rings, TAGS)
            self.blocks[key] = block
        station = ""
        if place.station is not None and place.track_id is not None:
            station = self.chainage(displayed_station(breaks.get(place.track_id, ()), place.station))
        values = (plan.name, plan.item, station, track_names.get(place.track_id or "", ""), plan.id)
        at = (*plan.position, place.height)
        self.add(
            ModelInsert(
                "object", block.name, at, math.degrees(plan.heading), tuple(zip(TAGS, values, strict=True))
            )
        )
        self.label((at[0] + 0.5, at[1] + 0.5, at[2]), plan.name)

    # the ground

    def ground(self, terrain: PlanTerrain | None) -> None:
        wanted = [key for key in GROUND_KEYS if self.options.on(key)]
        if not wanted:
            return
        if terrain is None:
            self.left.append(left_out("dxf_model.no_terrain"))
            return
        if not self.boxes:
            self.left.append(left_out("dxf_model.no_ground_area"))
            return
        points = np.vstack(self.boxes)
        margin = self.options.margin_m
        low, high = points.min(axis=0) - margin, points.max(axis=0) + margin
        box = (float(low[0]), float(low[1]), float(high[0]), float(high[1]))
        if "contour" in wanted or "contour_index" in wanted:
            step = self.step("dxf_model.contours_coarsened", box, terrain.cell_m, GROUND_NODES)
            interval = self.options.contour_interval_m
            for contour in contours(terrain.heights, box, interval, step):
                key = "contour_index" if round(contour.level / interval) % 5 == 0 else "contour"
                if key in wanted:
                    self.line(key, contour.points, contour.closed)
        if "terrain" in wanted:
            if self.options.three_d:
                step = self.step("dxf_model.triangles_coarsened", box, terrain.cell_m, TRIANGLE_NODES)
                self.triangles(terrain, box, step)
            else:
                self.left.append(left_out("dxf_model.triangles_need_3d"))

    def step(self, key: str, box: tuple[float, float, float, float], cell: float, limit: int) -> float:
        step = float(cell)
        while node_count(box, step) > limit:
            step *= 2.0
        if step > cell:
            self.left.append(left_out(key, step=round(step, 3)))
        return step

    def triangles(self, terrain: PlanTerrain, box: tuple[float, float, float, float], step: float) -> None:
        east = np.arange(math.floor(box[0] / step), math.ceil(box[2] / step) + 1) * step
        north = np.arange(math.floor(box[1] / step), math.ceil(box[3] / step) + 1) * step
        grid_e, grid_n = np.meshgrid(east, north)
        heights = np.asarray(terrain.heights(grid_e.ravel(), grid_n.ravel()), dtype=np.float64)
        nodes = np.stack([grid_e, grid_n, heights.reshape(grid_e.shape)], axis=2)
        corners = [nodes[:-1, :-1], nodes[:-1, 1:], nodes[1:, 1:], nodes[1:, :-1]]
        for a, b, c in ((0, 1, 2), (0, 2, 3)):
            faces = np.stack([corners[a], corners[b], corners[c]], axis=2).reshape(-1, 3, 3)
            for face in faces[np.isfinite(faces[:, :, 2]).all(axis=1)]:
                self.add(ModelFace("terrain", face))


def _stations(alignment: Alignment, span: tuple[float, float], tolerance: float) -> np.ndarray:
    grid = bake_stations(alignment, spacing_m=SPACING_M, max_chord_error_m=tolerance)
    inner = grid[(grid > span[0] + 1e-6) & (grid < span[1] - 1e-6)]
    return np.concatenate([[span[0]], inner, [span[1]]])


def _axis_points(alignment: Alignment, stations: np.ndarray) -> np.ndarray:
    plan = np.asarray(alignment.horizontal.point(stations), dtype=np.float64)
    return np.column_stack([plan, np.asarray(alignment.vertical.elevation(stations), dtype=np.float64)])


def _outside(ranges: Iterable[tuple[float, float]], lo: float, hi: float) -> list[tuple[float, float]]:
    """The parts of [lo, hi] that the sorted, separate `ranges` leave free."""
    free, at = [], lo
    for start, end in ranges:
        if start - at > 1e-6:
            free.append((at, start))
        at = max(at, end)
    if hi - at > 1e-6:
        free.append((at, hi))
    return free


def _anchored(source: ModelInput, collector: _Collector, place: ObjectPlace) -> bool:
    """Whether an object belongs to a file limited to a range: by its station, or by the box of the range
    and the margin when it stands free."""
    if collector.options.station_range is None:
        return True
    if place.station is not None:
        return any(track.id == place.track_id for track in source.tracks) and collector.inside(place.station)
    if not collector.boxes:
        return False
    points = np.vstack(collector.boxes)
    e, n = place.plan.position
    margin = collector.options.margin_m
    low, high = points.min(axis=0) - margin, points.max(axis=0) + margin
    return bool(low[0] <= e <= high[0] and low[1] <= n <= high[1])


def collect(
    source: ModelInput, options: ModelOptions, token: CancelToken | None = None
) -> tuple[ModelDrawing, tuple[wire.ModelDxfLeftOutDTO, ...]]:
    """The drawing of `source` under `options`, and what it leaves out."""
    held = _Collector(options, token if token is not None else CancelToken())
    held.left.extend(source.left_out)
    for track in source.tracks:
        held.track(track, source.excluded.get(track.id, ()))
    if options.on("imported"):
        for _alignment_id, name, alignment in source.imported:
            span = (float(alignment.station_start), float(alignment.station_end))
            held.axis("imported", alignment, span)
            points = _axis_points(alignment, _stations(alignment, span, 0.1))
            held.boxes.append(points[:, :2])
            held.label(points[0], name)
    for corridor in source.corridors:
        held.corridor(corridor)
    for main_id, station, junction in source.junctions:
        held.junction(main_id, station, junction)
    if options.on("structure"):
        named: set[str] = set()
        for structure in source.structures:
            before = len(held.entities)
            if held.structure(structure) and structure.id not in named:
                named.add(structure.id)
                first = next(e for e in held.entities[before:] if isinstance(e, ModelPolyline))
                held.label(first.points[0], source.structure_names.get(structure.id, ""))
    if options.on("object"):
        names = {track.id: track.name for track in source.tracks}
        breaks = {
            track.id: track.evaluation.design.chainage_breaks
            for track in source.tracks
            if track.evaluation is not None
        }
        for place in source.objects:
            if _anchored(source, held, place):
                held.object(place, names, breaks)
    held.ground(source.terrain)
    layers: list[ModelLayer] = []
    for layer in options.layers:
        if not layer.on:
            continue
        if layer.key == "corridor":
            layers.extend(
                ModelLayer(key, f"{layer.name.strip()}_{code}", layer.colour)
                for key, code in sorted(held.corridor_codes.items())
            )
        else:
            layers.append(ModelLayer(layer.key, layer.name, layer.colour))
    drawing = ModelDrawing(tuple(layers), tuple(held.entities), tuple(held.blocks.values()))
    return drawing, tuple(held.left)


# --- the input, on the event loop -------------------------------------------------------------------------


def model_input(
    project: ProjectState,
    variant_id: str,
    alignment_id: str | None,
    options: ModelOptions,
    terrain: Any | None,
) -> ModelInput:
    """Reads what the export draws. `alignment_id` keeps one design with what stands on it."""

    def kept(design_id: str | None) -> bool:
        return alignment_id is None or design_id == alignment_id

    left: list[wire.ModelDxfLeftOutDTO] = []
    tracks, corridors, junctions = plan_members(project, variant_id)
    solved = {track.id for track in tracks}
    built = {corridor.id for corridor in corridors}
    for row_id, row in sorted(project.design.items()):
        if row.kind != migrations.ALIGNMENT_DESIGN_KIND or row.variant_id != variant_id or not kept(row_id):
            continue
        entry = project.design_entry(row_id)
        if entry is None:
            continue
        if row_id not in solved:
            design = objects_dto(project, (row_id,))
            left.append(left_out("dxf_model.design_infeasible", entry.design.name, objects=design))
        elif entry.section_regions and row_id not in built and (options.on("corridor") or options.on("toe")):
            design = objects_dto(project, (row_id,))
            left.append(left_out("dxf_model.corridor_not_built", entry.design.name, objects=design))
    records = junction_core.rows(project, variant_id)
    drawn = {junction.id: junction for junction in junctions}
    placed = []
    for junction_id, (_row, record) in sorted(records.items()):
        if alignment_id is not None and alignment_id not in record.tracks():
            continue
        if junction_id not in drawn:
            junction = objects_dto(project, (junction_id,))
            left.append(left_out("dxf_model.junction_unsolved", objects=junction))
        elif kept(record.placement.main):
            placed.append((record.placement.main, float(record.placement.station), drawn[junction_id]))
    stack = getattr(terrain, "stack", None)
    structures: tuple[PlanStructure, ...] = ()
    names: dict[str, str] = {}
    if options.on("structure"):
        heights = corridor_sections.known_ground(project, stack)
        structures = plan_structures_of(project, variant_id, heights)
        shown = {structure.id for structure in structures}
        for row, record in structures_of(project, variant_id=variant_id):
            if not kept(record.alignment_id):
                structures = tuple(item for item in structures if item.id != row.id)
                continue
            names[row.id] = record.name
            if row.id not in shown:
                structure = objects_dto(project, (row.id,))
                left.append(left_out("dxf_model.structure_no_plan", record.name, objects=structure))
    objects = _objects(project, variant_id, left) if options.on("object") else ()
    imported = ()
    if alignment_id is None and options.on("imported"):
        imported = tuple(
            (key, entry.alignment.name, entry.alignment) for key, entry in sorted(project.alignments.items())
        )
    return ModelInput(
        tracks=tuple(track for track in tracks if kept(track.id)),
        imported=imported,
        corridors=tuple(corridor for corridor in corridors if kept(corridor.id)),
        junctions=tuple(placed),
        structures=structures,
        structure_names=names,
        objects=tuple(
            place for place in objects if alignment_id is None or place.track_id in (None, alignment_id)
        ),
        terrain=plan_terrain_of(project, terrain),
        excluded={track.id: junction_core.excluded_on(project, track.id) for track in tracks},
        left_out=tuple(left),
    )


def _objects(
    project: ProjectState, variant_id: str, left: list[wire.ModelDxfLeftOutDTO]
) -> tuple[ObjectPlace, ...]:
    rows = objects_of(project, variant_id)
    if not rows:
        return ()
    posed = scene(project, rows)
    if posed.skipped:
        without = objects_dto(project, tuple(posed.skipped))
        left.append(left_out("dxf_model.object_without_track", count=len(posed.skipped), objects=without))
    height = {row_id: float(world[2, 3]) for row_id, world in zip(posed.ids, posed.worlds, strict=True)}
    anchor = {row.id: record.placement for row, record in rows}
    found = []
    for plan in plan_objects_of(project, variant_id):
        placement = anchor[plan.id]
        lrs = isinstance(placement, LrsAnchor)
        found.append(
            ObjectPlace(
                plan,
                height[plan.id],
                placement.alignment_id if lrs else None,
                float(placement.s) if lrs else None,
            )
        )
    return tuple(found)


# --- the handlers -----------------------------------------------------------------------------------------


def handle_model_dxf_layers(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    req = handlers._convert(params, wire.ModelDxfLayersParams)
    return msgspec.to_builtins(wire.ModelDxfLayersResult(layers=default_layers(req.language))), {}


def _refuse(code: ErrorCode, key: str, **args: Any):
    return refusal(code, keyed(MESSAGES, key, **args))


def _target(raw: str, overwrite: bool) -> Path:
    path = handlers._checked_output_path(raw)
    if path.is_dir():
        raise _refuse(ErrorCode.BAD_PARAMS, "drawing.export_is_folder", path=str(path))
    if path.suffix.lower() != SUFFIX:
        raise _refuse(
            ErrorCode.BAD_PARAMS, "drawing.export_suffix", format="dxf", expected=SUFFIX, path=str(path)
        )
    if not path.parent.is_dir():
        raise _refuse(ErrorCode.BAD_PARAMS, "drawing.export_no_folder", path=str(path.parent))
    if path.exists() and not overwrite:
        raise _refuse(ErrorCode.BAD_PARAMS, "drawing.export_overwrite", path=str(path))
    return path


def _number(name: str, value: float, low: float, high: float) -> float:
    if not (math.isfinite(value) and low <= value <= high):
        raise _refuse(
            ErrorCode.BAD_PARAMS, "dxf_model.number_range", name=name, low=low, high=high, value=value
        )
    return float(value)


def options_of(req: wire.ModelDxfExportParams) -> ModelOptions:
    """The checked options of a request."""
    if req.dimension not in DIMENSIONS:
        raise _refuse(ErrorCode.BAD_PARAMS, "dxf_model.dimension", dimension=req.dimension)
    layers = default_layers(req.language) if req.layers is None else req.layers
    unknown = [layer.key for layer in layers if layer.key not in LAYERS]
    twice = [key for key, count in Counter(layer.key for layer in layers).items() if count > 1]
    if unknown or twice:
        raise _refuse(ErrorCode.BAD_PARAMS, "dxf_model.layer_key", layer=(unknown or twice)[0])
    if not any(layer.on for layer in layers):
        raise _refuse(ErrorCode.BAD_PARAMS, "dxf_model.no_layers")
    try:
        check_layers([ModelLayer(layer.key, layer.name, layer.colour) for layer in layers if layer.on])
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from None
    limits: tuple[float, float] | None = None
    if req.station_from is not None or req.station_to is not None:
        low = -math.inf if req.station_from is None else req.station_from
        high = math.inf if req.station_to is None else req.station_to
        if req.alignment_id is None or not low < high:
            raise _refuse(ErrorCode.BAD_PARAMS, "dxf_model.range")
        limits = (float(low), float(high))
    return ModelOptions(
        layers=tuple(layers),
        three_d=req.dimension == "3d",
        station_range=limits,
        tolerance_m=_number("tolerance_m", req.tolerance_m, *TOLERANCE_RANGE_M),
        stationing_m=_number("stationing_m", req.stationing_m, STATIONING_MIN_M, 10_000.0),
        contour_interval_m=_number("contour_interval_m", req.contour_interval_m, CONTOUR_MIN_M, 100.0),
        margin_m=_number("margin_m", req.margin_m, 0.0, MARGIN_MAX_M),
        decimal_sign="," if req.language == "cs" else ".",
    )


async def handle_export_model_dxf(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.ModelDxfExportParams)
    options = options_of(req)
    when = None
    if req.time is not None:
        try:
            when = datetime.fromisoformat(req.time)
        except ValueError:
            raise _refuse(ErrorCode.BAD_PARAMS, "drawing.export_time", time=req.time) from None
    path = _target(req.path, req.overwrite)
    variant_id = req.variant or project.active_variant_id()
    known = {record.id for record in project.variants} | {migrations.base_variant_id(project.project_id)}
    if variant_id not in known:
        raise _refuse(ErrorCode.NOT_FOUND, "gltf.unknown_variant", id=variant_id)
    if req.alignment_id is not None:
        row = project.design.get(req.alignment_id)
        if row is None or row.kind != migrations.ALIGNMENT_DESIGN_KIND or row.variant_id != variant_id:
            raise _refuse(ErrorCode.NOT_FOUND, "dxf_model.unknown_design", id=req.alignment_id)
    terrain = None
    if options.on("structure") or any(options.on(key) for key in GROUND_KEYS):
        terrain = await handlers._ensure_terrain(session, project)
        project = handlers._require_project(session)
    source = model_input(project, variant_id, req.alignment_id, options, terrain)
    job = current_job()
    token = job.token if job is not None else CancelToken()

    def work():
        report_progress("collect", 0, 1)
        drawing, missing = collect(source, options, token)
        if not drawing.entities:
            raise keyed(MESSAGES, "dxf_model.nothing")
        report_progress("write", 0, 1)
        report = write_model_dxf(drawing, path, three_d=options.three_d, time=when, cancel=token)
        report_progress("write", 1, 1)
        return report, missing, path.stat().st_size

    try:
        report, missing, size = await handlers._offload(session, work)
    except MessageError as exc:
        code = ErrorCode.INTERNAL if exc.key == "drawing.cannot_write" else ErrorCode.BAD_PARAMS
        raise refusal(code, exc) from None
    names = {layer.key: layer.name for layer in options.layers}
    counts: Counter[str] = Counter()
    for key, count in report.by_layer:
        counts["corridor" if key.startswith("corridor.") else key] += count
    result = wire.ModelDxfExportResult(
        path=str(report.path),
        bytes=size,
        entities=report.entities,
        written=tuple(
            wire.ModelDxfWrittenDTO(key=key, name=names[key], entities=counts[key])
            for key in LAYERS
            if counts[key]
        ),
        left_out=missing,
    )
    return msgspec.to_builtins(result), {}

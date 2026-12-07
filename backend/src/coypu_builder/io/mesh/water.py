"""Water bodies as baked meshes (ADR 0009, T-153): lakes and rivers as flat surfaces, watercourses as ribbons.

A polygon feature is one flat surface at its level plus WATER_LIFT_M. The level comes from the bare ground
along its shore (`domain/water.py`). With too few bare samples there, it comes from the whole terrain stack,
surface models included, which the summary's `inputs` records. Failing both, the anchor's height, and failing
that the project base height (rule `none`).

A line feature is a ribbon of its width: each sample is offset to both sides, and each ribbon vertex sits on
the bare ground under it. Where the ground does not cover a sample, the ribbon is cut there: only runs of
samples on the terrain are drawn, and a run of fewer than two samples is dropped.

With no terrain at all, a line is drawn flat at the base height. Points of kind water are not drawn and count
as skipped, as do lines past the tile's ribbon budget, lines with no stretch on the terrain, lines of more
than MAX_LINE_PARTS parts, and areas that cannot be turned into a surface (an invalid one over
MAX_REPAIR_VERTICES, F79). The terrain is sampled in chunks of SAMPLE_CHUNK points, with the deadline checked
between them. The builder registers itself under `SourceKind.WATER`.

Triangles are clockwise seen from above, as the buildings' (`io/mesh/buildings.py`), so that Godot's front
faces point up.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from coypu_builder.domain.context import GeometryType
from coypu_builder.domain.sources import SourceKind
from coypu_builder.domain.water import (
    MIN_SHORE_SAMPLES,
    WATER_LIFT_M,
    LevelRule,
    RibbonLine,
    WaterLevel,
    line_length,
    ribbon_line,
    ribbon_normals,
    ribbon_triangles,
    shore_points,
    triangle_plan_area,
    water_level,
    water_width,
)
from coypu_builder.io.mesh.context_mesh import (
    ContextMesh,
    DrapedFeature,
    MeshContext,
    SurfaceAccumulator,
    area_surface,
    check_deadline,
    feature_polygons,
    register_builder,
)

WATER = "water"
WATERCOURSE = "watercourse"
WATER_MATERIAL = "water"
WATERCOURSE_MATERIAL = "watercourse"
SAMPLE_CHUNK = 1000  # the terrain points of one query; the deadline is checked before each chunk
# The ribbon samples of one tile, in all. The per-line bound alone lets a tile of crafted long lines build
# gigabytes before the frame check; a line past this budget is skipped, and the frame stays under its cap.
MAX_TILE_RIBBON_SAMPLES = 100_000
MAX_LINE_PARTS = 1_000  # the parts of one line feature, at most; a feature with more is skipped and counted


@dataclass
class _Area:
    """A prepared polygon: its vertices and triangles in project coordinates, and its summary."""

    xyz: np.ndarray
    normals: np.ndarray
    triangles: np.ndarray
    summary: dict[str, Any]


@dataclass
class _Course:
    """A prepared line: its ribbon pieces (one per part and run on the terrain), and its summary."""

    parts: list[tuple[np.ndarray, np.ndarray, np.ndarray]]
    samples: int
    summary: dict[str, Any]


def _ground(
    context: MeshContext, points: np.ndarray, fallback_m: float | None, *, bare_ground: bool = True
) -> np.ndarray:
    """The height at each point, NaN where no terrain covers it, or `fallback_m` there when given. With
    `bare_ground` False the surface models count too. The points are queried SAMPLE_CHUNK at a time, and the
    deadline is checked before each chunk."""
    heights = np.empty(len(points), dtype=np.float64)
    for start in range(0, len(points), SAMPLE_CHUNK):
        check_deadline(context)
        block = points[start : start + SAMPLE_CHUNK]
        found, _source = context.stack.heights_and_source(block[:, 0], block[:, 1], bare_ground=bare_ground)
        heights[start : start + len(block)] = found
    if fallback_m is not None:
        heights = np.where(np.isfinite(heights), heights, fallback_m)
    return heights


def _finite(item: DrapedFeature) -> bool:
    return bool(np.all(np.isfinite(item.feature.coords)))


def _level(context: MeshContext, shore: np.ndarray, anchor: tuple[float, float]) -> tuple[WaterLevel, dict]:
    """The level of an area and the evidence of its rule. The shore comes from the bare ground when that
    covers MIN_SHORE_SAMPLES of it. Otherwise, in a project with surface models, it comes from the whole
    stack, and so does the anchor when the shore still has too few samples. Without surface models the anchor
    comes from the bare ground. `inputs` names the terrain that gave the shore or the anchor, and is empty for
    a `none` level."""
    base = context.base.height
    anchor_point = np.asarray([anchor], dtype=np.float64)
    bare = _ground(context, shore, None)
    if np.count_nonzero(np.isfinite(bare)) >= MIN_SHORE_SAMPLES:
        return water_level(bare, np.nan, none_m=base), {"terrain": "bare"}
    if any(context.stack.surface_model):
        surface = _ground(context, shore, None, bare_ground=False)
        if np.count_nonzero(np.isfinite(surface)) >= MIN_SHORE_SAMPLES:
            return water_level(surface, np.nan, none_m=base), {"terrain": "surface"}
        anchor_m = float(_ground(context, anchor_point, None, bare_ground=False)[0])
        level = water_level(surface, anchor_m, none_m=base)
        return level, {"terrain": "surface"} if level.rule is LevelRule.ANCHOR else {}
    anchor_m = float(_ground(context, anchor_point, None)[0])
    level = water_level(bare, anchor_m, none_m=base)
    return level, {"terrain": "bare"} if level.rule is LevelRule.ANCHOR else {}


def _area(item: DrapedFeature, context: MeshContext) -> _Area | None:
    """The flat surface of a polygon feature at its level, or None when no surface can be made of it."""
    feature = item.feature
    rings = feature_polygons(feature)
    if not rings:
        return None
    shell, triangles = area_surface(rings)
    if shell is None or triangles is None or len(triangles) == 0:
        return None
    shore = np.vstack([shore_points(polygon[0]) for polygon in rings])
    level, inputs = _level(context, shore, feature.anchor)
    surface_m = level.level_m + WATER_LIFT_M
    flat = triangles.reshape(-1, 2)
    xyz = np.column_stack([flat, np.full(len(flat), surface_m)])
    normals = np.tile(np.array([0.0, 0.0, 1.0]), (len(flat), 1))
    local = np.arange(len(flat), dtype=np.int64).reshape(-1, 3)
    summary = {
        "id": item.id,
        "source_id": item.source_id,
        "subclass": feature.subclass,
        "level_y": level.level_m - context.base.height,
        "level_rule": level.rule.value,
        "inputs": inputs,
        "area_m2": triangle_plan_area(triangles),
    }
    return _Area(xyz, normals, local, summary)


def _runs(on: np.ndarray) -> list[tuple[int, int]]:
    """The maximal runs of True in `on` as (first, past-the-last) index pairs."""
    padded = np.concatenate([[False], on, [False]]).astype(np.int8)
    edges = np.flatnonzero(np.diff(padded)).tolist()
    return list(zip(edges[0::2], edges[1::2], strict=True))


def _edges(line: RibbonLine) -> np.ndarray:
    """The two edges of each sample of a line: left then right, interleaved."""
    count = line.count
    xy = np.empty((2 * count, 2), dtype=np.float64)
    xy[0::2] = line.centre + line.offsets
    xy[1::2] = line.centre - line.offsets
    return xy


def _line_grounds(context: MeshContext, lines: Sequence[RibbonLine]) -> list[tuple[np.ndarray, np.ndarray]]:
    """The ground under the edges and the centre of each line, all the lines of a feature in one terrain
    query. With no terrain at all the world is flat at the base height, so a project without terrain draws
    its rivers flat (as a `none` lake sits at it)."""
    points = np.vstack([np.vstack([_edges(line), line.centre]) for line in lines])
    if context.stack.surfaces:
        ground = _ground(context, points, None)
    else:
        ground = np.full(len(points), context.base.height, dtype=np.float64)
    grounds: list[tuple[np.ndarray, np.ndarray]] = []
    at = 0
    for line in lines:
        edge = ground[at : at + 2 * line.count]
        at += 2 * line.count
        centre = ground[at : at + line.count]
        at += line.count
        grounds.append((edge, centre))
    return grounds


def _ribbon_pieces(
    line: RibbonLine, edge_ground: np.ndarray, centre_ground: np.ndarray
) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """The ribbon pieces of one line, given the ground under its edges and centre: each run of samples whose
    centre and both edges are on the terrain, as its vertices (left then right of each sample, interleaved,
    each on the ground under it plus WATER_LIFT_M), their normals and its triangles. A run of fewer than two
    samples is dropped."""
    xy = _edges(line)
    on = np.isfinite(centre_ground) & np.isfinite(edge_ground[0::2]) & np.isfinite(edge_ground[1::2])
    pieces: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    for first, past in _runs(on):
        if past - first < 2:
            continue
        height = edge_ground[2 * first : 2 * past] + WATER_LIFT_M
        normals = np.repeat(ribbon_normals(line.centre[first:past], centre_ground[first:past]), 2, axis=0)
        xyz = np.column_stack([xy[2 * first : 2 * past], height])
        pieces.append((xyz, normals, ribbon_triangles(past - first)))
    return pieces


def _course(item: DrapedFeature, context: MeshContext, budget_left: int) -> _Course | None:
    """The ribbon of a line feature, in pieces over its parts and the runs on the terrain, or None when it
    has more than MAX_LINE_PARTS parts, no part has a length, nothing of it is on the terrain, or its samples
    would pass `budget_left`. The budget is checked before any terrain is sampled; the terrain of all the
    parts is then sampled in one query."""
    feature = item.feature
    if len(feature.parts) > MAX_LINE_PARTS:
        return None
    width = water_width(feature.attributes, feature.subclass)
    half = width.width_m / 2.0
    bounds = np.append(feature.parts[1:], len(feature.coords))
    lines: list[RibbonLine] = []
    samples = 0
    length = 0.0
    for first, last in zip(feature.parts, bounds, strict=True):
        check_deadline(context)
        coords = feature.coords[first:last]
        length += line_length(coords)
        line = ribbon_line(coords, half)
        if line is None:
            continue
        samples += line.count
        if samples > budget_left:
            return None
        lines.append(line)
    if not lines:
        return None
    parts: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    for line, (edge_ground, centre_ground) in zip(lines, _line_grounds(context, lines), strict=True):
        parts.extend(_ribbon_pieces(line, edge_ground, centre_ground))
    if not parts:
        return None
    summary = {
        "id": item.id,
        "source_id": item.source_id,
        "subclass": feature.subclass,
        "width_m": width.width_m,
        "width_rule": width.rule.value,
        "length_m": length,
    }
    return _Course(parts, samples, summary)


def build_water(draped: Sequence[DrapedFeature], context: MeshContext) -> ContextMesh:
    """The water surfaces and watercourse ribbons among `draped`, one object each, in the order given. Each
    object begins on both surfaces, so that the ranges of each surface name the objects in the same order; an
    object's range is empty on the surface it is not drawn on. Past the context's deadline the bake stops
    with MeshBakeTimeout."""
    water, courses = SurfaceAccumulator(), SurfaceAccumulator()
    objects: list[dict[str, Any]] = []
    skipped = 0
    ribbon_samples = 0
    for item in draped:
        check_deadline(context)
        geometry = item.feature.geometry
        if geometry is GeometryType.POLYGON and _finite(item):
            area = _area(item, context)
            if area is None:
                skipped += 1
                continue
            water.begin_object()
            courses.begin_object()
            water.add(area.xyz, area.normals, area.triangles)
            objects.append(area.summary)
        elif geometry is GeometryType.LINE and _finite(item):
            course = _course(item, context, MAX_TILE_RIBBON_SAMPLES - ribbon_samples)
            if course is None:
                skipped += 1
                continue
            ribbon_samples += course.samples
            water.begin_object()
            courses.begin_object()
            for xyz, normals, triangles in course.parts:
                courses.add(xyz, normals, triangles)
            objects.append(course.summary)
        else:
            skipped += 1
    check_deadline(context)
    origin = np.asarray(context.origin, dtype=np.float64)
    surfaces = (
        water.build(WATER, WATER_MATERIAL, context.base, origin),
        courses.build(WATERCOURSE, WATERCOURSE_MATERIAL, context.base, origin),
    )
    return ContextMesh(surfaces=surfaces, instances=(), objects=tuple(objects), skipped=skipped)


register_builder(SourceKind.WATER, build_water)

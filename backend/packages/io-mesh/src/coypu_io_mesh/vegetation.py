"""Vegetation as canopy volumes and instanced trees (ADR 0009, T-152).

A woodland is split by the band near the track: the union of the alignments' centrelines, each buffered by
its `near_band_m`, clipped to the woodland's own bounds (a feature is baked whole in the tile that holds
its anchor, so the band is never clipped to the tile). The part outside the band is drawn as a canopy: its
top at the canopy height above the ground under each vertex, and a skirt from the ground to that top. The
part inside the band, less TRACK_CLEARANCE_M either side of every centreline, is filled with trees on the
world grid (`domain/vegetation`). Points are single trees and lines are tree rows. Every tree is an
instance of one model (`domain/vegetation.MODELS`), placed by a transform whose columns carry its height
and its crown radius.

The authored trees (points and rows) are admitted first, nearest to the track first, then by GUID; each is
kept or refused whole. The woodland trees take what is left of the tile's cap: the spacing widens, then the
trees are thinned by a uniform stride. A tile over the cap reports `thinned`.

A woodland also gets an extra set of trees (T-245), which the presentation look draws and the others do not:
the shifted grid of `domain/vegetation` (`extra_cell_trees`), at the woodland's own spacing. It is placed
after today's set, so today's set never changes, and it fills only what the cap leaves: a tile whose trees
were widened or cut to fit holds none, and one where the extra set does not fit whole cuts it by a uniform
stride, as today's (that alone does not report `thinned`, which stays the engineering look's). Every instance
carries its set (`InstanceSet.set_index`), and the extra set's instances come after every one of today's, so
the arrays of today's set are a prefix of each instance set's arrays. Points and rows have no extra set, and
a woodland's `trees` counts today's set.

Triangles are clockwise seen from outside, which is Godot's front face, as in `coypu_io_mesh/buildings.py`.
Shapely is imported when first used. A woodland whose footprint cannot be made is counted in `skipped`
(F79); one whose canopy top cannot be made keeps its skirt and is counted in `roofless`. The builder
registers itself under `SourceKind.VEGETATION`.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from importlib import import_module
from typing import Any

import numpy as np

from coypu_design.corridor import plan_centreline
from coypu_io_mesh.buildings import solid_on_left
from coypu_io_mesh.context_mesh import (
    ContextMesh,
    DrapedFeature,
    InstanceSet,
    MeshContext,
    SurfaceAccumulator,
    area_surface,
    check_deadline,
    feature_polygons,
    footprint_geometry,
    footprint_samples,
    register_builder,
    surface_values,
)
from coypu_kernel.crs import BasePoint, points_to_godot
from coypu_kernel.terrain_surface import TerrainStack
from coypu_model import vegetation as veg
from coypu_model.buildings import attribute_height
from coypu_model.context import ContextFeature, GeometryType
from coypu_model.sources import ImportSettings, SourceKind

CANOPY_TOP = "canopy_top"
CANOPY_EDGE = "canopy_edge"
CANOPY_MATERIAL = "canopy"
EDGE_MATERIAL = "canopy_edge"
DEADLINE_STRIDE = 1000  # the placement loop checks the deadline every this many candidates
BUDGET_STEPS = 8  # the spacing of a tile is widened at most this many times to fit the cap
MAX_CANOPY_PARTS = 1_000  # a woodland's canopy keeps its largest parts; the rest are counted in `roofless`
_EDGE_MIN_M = 1e-9  # an edge shorter than this has no direction, and makes no skirt


@dataclass(eq=False)
class _Woodland:
    """A woodland whose trees are placed once the cap is known."""

    guid: str
    index: int  # the object index of the woodland
    inside: Any  # the part inside the band, less the track clearance: polygonal and valid
    spacing_m: float
    height_m: float  # the canopy height the tree heights scale
    model: str


@dataclass(eq=False)
class _Authored:
    """A point or a row: its trees are admitted whole or refused whole, by its distance to the track."""

    guid: str
    index: int  # the object index
    anchor: tuple[float, float]
    model: str
    attr: float  # the height attribute, NaN where none
    salt: int  # the yaw stream of its trees
    count: int  # the number of trees it holds
    points: np.ndarray | None  # (k, 2) for a point feature
    lines: list[tuple[np.ndarray, np.ndarray]] | None  # for a row: each part's (coords, cumulative distance)


@dataclass(eq=False)
class _Block:
    """A run of trees of one object, in the order they are written to the wire."""

    kind: str  # "point", "row" or "wood"
    owner: int  # the object index
    positions: np.ndarray  # (k, 2) E, N
    attr: np.ndarray  # (k,) the height attribute, NaN where none
    height: np.ndarray  # (k,) the height, NaN where a single tree's rule decides it at finish
    yaw: np.ndarray  # (k,)
    model: str
    set_index: int = veg.SET_TODAY  # T-245: SET_EXTRA for a woodland's extra set


def build_vegetation(draped: Sequence[DrapedFeature], context: MeshContext) -> ContextMesh:
    """The canopy volumes and tree instances of the vegetation features among `draped`. Past the context's
    deadline the bake stops with MeshBakeTimeout."""
    return _Bake(context).run(draped)


class _Bake:
    """One tile's bake. The features are read in order, each one's object gets its index as it is read. The
    authored trees are admitted, then the woodland trees are placed, once every feature is known."""

    def __init__(self, context: MeshContext) -> None:
        self.context = context
        self.stack: TerrainStack = context.stack
        self.base: BasePoint = context.base
        self.origin = np.asarray(context.origin, dtype=np.float64)
        self.objects: list[dict[str, Any]] = []
        self.top = SurfaceAccumulator()
        self.edge = SurfaceAccumulator()
        self.centre: Any | None = None
        self.centre_read = False
        self.chords: Any | None = None
        self.chords_read = False
        self.bands: dict[float, Any] = {}
        self.clearance: Any | None = None
        self.woodlands: list[_Woodland] = []
        self.authored: list[_Authored] = []
        self.blocks: list[_Block] = []
        self.remaining = veg.MAX_TREES_PER_TILE  # the trees the cap leaves for the woodlands
        self.skipped = 0
        self.roofless = 0
        self.thinned = False

    def run(self, draped: Sequence[DrapedFeature]) -> ContextMesh:
        for item in draped:
            check_deadline(self.context)
            setting = self.context.settings.get(item.source_id, ImportSettings())
            geometry = item.feature.geometry
            if geometry is GeometryType.POLYGON:
                self._woodland(item, setting)
            elif geometry is GeometryType.POINT:
                self._point(item, setting)
            else:
                self._row(item, setting)
        self._admit()
        self._place_woodlands()
        return self._finish()

    # --- the objects, read in order ------------------------------------------------------------------------

    def _begin_object(self) -> int:
        """The index of the next object. Both canopy surfaces start an object range for it."""
        self.top.begin_object()
        self.edge.begin_object()
        return len(self.objects)

    def _woodland(self, item: DrapedFeature, setting: ImportSettings) -> None:
        feature = item.feature
        polygons = feature_polygons(feature)
        geometry = footprint_geometry(polygons, self.context.token) if polygons else None
        if geometry is None:
            self.skipped += 1
            return
        inside, outside = self._split(geometry, setting.near_band_m)
        inside = self._clear_of_track(inside)
        samples = self._samples(geometry, feature.anchor)
        attribute = attribute_height(feature.attributes, setting.height_attribute)
        canopy = veg.canopy_height(samples, attribute, feature.subclass)
        index = self._begin_object()
        self.objects.append(
            {
                "id": item.id,
                "source_id": item.source_id,
                "subclass": feature.subclass,
                "height_m": canopy.height_m,
                "height_rule": canopy.rule.value,
                "inputs": dict(canopy.inputs),
                "area_m2": float(geometry.area),
                "trees": 0,
            }
        )
        self._canopy(outside, canopy.height_m, index)
        if inside is not None:
            self.woodlands.append(
                _Woodland(
                    guid=item.id,
                    index=index,
                    inside=inside,
                    spacing_m=setting.tree_spacing_m,
                    height_m=canopy.height_m,
                    model=veg.tree_model(feature.subclass, veg.leaf_type_of(feature.attributes)),
                )
            )

    def _point(self, item: DrapedFeature, setting: ImportSettings) -> None:
        feature = item.feature
        attribute = attribute_height(feature.attributes, setting.height_attribute)
        index = self._begin_object()
        self.objects.append(
            {
                "id": item.id,
                "source_id": item.source_id,
                "subclass": feature.subclass,
                "height_m": 0.0,
                "height_rule": "",
                "crown_m": 0.0,
                "trees": 0,
            }
        )
        self.authored.append(
            _Authored(
                guid=item.id,
                index=index,
                anchor=feature.anchor,
                model=veg.tree_model(feature.subclass, veg.leaf_type_of(feature.attributes)),
                attr=attribute[0] if attribute is not None else math.nan,
                salt=veg.SALT_POINT_YAW,
                count=len(feature.coords),
                points=np.array(feature.coords, dtype=np.float64),
                lines=None,
            )
        )

    def _row(self, item: DrapedFeature, setting: ImportSettings) -> None:
        feature = item.feature
        lines = self._row_lines(feature)
        length = sum(float(cumulative[-1]) for _line, cumulative in lines)
        count = sum(veg.row_count(float(cumulative[-1])) for _line, cumulative in lines)
        attribute = attribute_height(feature.attributes, setting.height_attribute)
        index = self._begin_object()
        self.objects.append(
            {
                "id": item.id,
                "source_id": item.source_id,
                "subclass": feature.subclass,
                "length_m": length,
                "trees": 0,
            }
        )
        self.authored.append(
            _Authored(
                guid=item.id,
                index=index,
                anchor=feature.anchor,
                model=veg.tree_model(feature.subclass, veg.leaf_type_of(feature.attributes)),
                attr=attribute[0] if attribute is not None else math.nan,
                salt=veg.SALT_ROW_YAW,
                count=count,
                points=None,
                lines=lines,
            )
        )

    def _row_lines(self, feature: ContextFeature) -> list[tuple[np.ndarray, np.ndarray]]:
        """Each part of a line feature with a length, as (coords, cumulative distance along it)."""
        coords, parts = feature.coords, feature.parts
        part_ends = np.append(parts[1:], len(coords))
        lines: list[tuple[np.ndarray, np.ndarray]] = []
        for first, last in zip(parts, part_ends, strict=True):
            check_deadline(self.context)
            line = coords[int(first) : int(last)]
            if len(line) < 2:
                continue
            cumulative = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(line, axis=0).T))])
            if cumulative[-1] <= 0.0:
                continue
            lines.append((line, cumulative))
        return lines

    # --- the cap: the authored trees, then the woodland trees --------------------------------------------

    def _admit(self) -> None:
        """The authored trees, nearest to the track first (then by GUID). Each is kept whole or refused whole,
        and a refused one is counted in `skipped`. The trees left over go to the woodlands."""
        if not self.authored:
            return
        distances = self._track_distances([authored.anchor for authored in self.authored])
        order = sorted(range(len(self.authored)), key=lambda k: (float(distances[k]), self.authored[k].guid))
        remaining = veg.MAX_TREES_PER_TILE
        for number in order:
            authored = self.authored[number]
            if authored.count > remaining:
                self.skipped += 1
                self.thinned = True
                continue
            remaining -= authored.count
            self._admit_one(authored)
        self.remaining = remaining

    def _admit_one(self, authored: _Authored) -> None:
        if authored.points is not None:
            positions = authored.points
            kind = "point"
        else:
            positions = self._row_positions(authored.lines or [])
            kind = "row"
        count = len(positions)
        self.objects[authored.index]["trees"] = count
        if count == 0:
            return
        yaw = veg.seeded_yaws(authored.guid, authored.salt, np.arange(count))
        self.blocks.append(
            _Block(
                kind=kind,
                owner=authored.index,
                positions=positions,
                attr=np.full(count, authored.attr),
                height=np.full(count, math.nan),
                yaw=yaw,
                model=authored.model,
            )
        )

    def _row_positions(self, lines: Sequence[tuple[np.ndarray, np.ndarray]]) -> np.ndarray:
        """The tree positions along every part of a row, counted and built only once the row is admitted."""
        chunks = []
        for line, cumulative in lines:
            check_deadline(self.context)
            distances = veg.row_distances(float(cumulative[-1]))
            chunks.append(
                np.column_stack(
                    [
                        np.interp(distances, cumulative, line[:, 0]),
                        np.interp(distances, cumulative, line[:, 1]),
                    ]
                )
            )
        return np.vstack(chunks) if chunks else np.zeros((0, 2), dtype=np.float64)

    def _place_woodlands(self) -> None:
        """Fill the inside-band parts with trees. The candidates of the tile are counted before any is built,
        and their spacing widens to keep them within MAX_CANDIDATES_PER_TILE. Then the trees are counted
        against the cap; the spacing widens again until they fit, and past the last step they are thinned
        by a uniform stride."""
        if not self.woodlands:
            return
        budget = self.remaining
        if budget <= 0:
            self.thinned = True
            return
        scale = self._fit_candidates()
        if scale != 1.0:
            self.thinned = True
        placed = self._place_all(scale)
        total = sum(len(block) for block in placed)
        if total > budget:
            self.thinned = True
        for _ in range(BUDGET_STEPS):
            if total <= budget:
                break
            scale *= math.sqrt(total / budget) * 1.01
            placed = self._place_all(scale)
            total = sum(len(block) for block in placed)
        widened = scale != 1.0
        if total > budget:
            self.thinned = True
            placed = _stride(placed, budget)
        for woodland, block in zip(self.woodlands, placed, strict=True):
            self._add_woodland_trees(woodland, block)
        if not widened and total <= budget:
            self._place_extra(budget - total)

    def _place_extra(self, remaining: int) -> None:
        """The woodlands' extra set (T-245), once today's set is placed whole at its own spacing: the shifted
        grid at the same spacing, cut by a uniform stride to the `remaining` trees the cap leaves."""
        if remaining <= 0:
            return
        placed = [self._place(woodland, 1.0, extra=True) for woodland in self.woodlands]
        total = sum(len(block) for block in placed)
        if total == 0:
            return
        if total > remaining:
            placed = _stride(placed, remaining)
        for woodland, block in zip(self.woodlands, placed, strict=True):
            if len(block):
                self.blocks.append(
                    _Block(
                        kind="wood",
                        owner=woodland.index,
                        positions=block[:, 0:2],
                        attr=np.full(len(block), math.nan),
                        height=woodland.height_m * block[:, 2],
                        yaw=block[:, 3],
                        model=woodland.model,
                        set_index=veg.SET_EXTRA,
                    )
                )

    def _fit_candidates(self) -> float:
        """The spacing multiplier at which the woodlands' grid cells fit MAX_CANDIDATES_PER_TILE."""
        scale = 1.0
        for _ in range(BUDGET_STEPS):
            cells = sum(_cell_count(woodland, scale) for woodland in self.woodlands)
            if cells <= veg.MAX_CANDIDATES_PER_TILE:
                break
            scale *= math.sqrt(cells / veg.MAX_CANDIDATES_PER_TILE) * 1.01
        return scale

    def _place_all(self, scale: float) -> list[np.ndarray]:
        return [self._place(woodland, scale) for woodland in self.woodlands]

    def _place(self, woodland: _Woodland, scale: float, extra: bool = False) -> np.ndarray:
        """The trees of a woodland's inside-band part at spacing times `scale`: (k, 4) of E, N, size factor,
        yaw. With `extra`, the trees of its extra set's grid (T-245)."""
        shapely = import_module("shapely")
        spacing = woodland.spacing_m * scale
        span = veg.extra_grid_span if extra else veg.grid_span
        candidates = veg.extra_cell_trees if extra else veg.cell_trees
        i0, j0, columns, rows = span(*woodland.inside.bounds, spacing)
        total = columns * rows
        kept = []
        for start in range(0, total, DEADLINE_STRIDE):
            check_deadline(self.context)
            flat = np.arange(start, min(start + DEADLINE_STRIDE, total), dtype=np.int64)
            east, north, factor, yaw = candidates(
                woodland.guid, i0 + flat % columns, j0 + flat // columns, spacing
            )
            inside = shapely.contains_xy(woodland.inside, east, north)
            kept.append(np.column_stack([east, north, factor, yaw])[inside])
        return np.vstack(kept) if kept else np.zeros((0, 4), dtype=np.float64)

    def _add_woodland_trees(self, woodland: _Woodland, trees: np.ndarray) -> None:
        count = len(trees)
        self.objects[woodland.index]["trees"] = count
        if count == 0:
            return
        self.blocks.append(
            _Block(
                kind="wood",
                owner=woodland.index,
                positions=trees[:, 0:2],
                attr=np.full(count, math.nan),
                height=woodland.height_m * trees[:, 2],
                yaw=trees[:, 3],
                model=woodland.model,
            )
        )

    # --- the band, the track and the canopy -------------------------------------------------------------

    def _centreline(self) -> Any | None:
        """The union of the alignments' centrelines, or None without an alignment. Read once per bake."""
        if not self.centre_read:
            self.centre_read = True
            if self.context.alignments:
                shapely = import_module("shapely")
                lines = [
                    shapely.LineString(plan_centreline(alignment)) for alignment in self.context.alignments
                ]
                self.centre = shapely.union_all(lines)
        return self.centre

    def _chords(self) -> Any | None:
        """The centrelines cut into chords, one LineString each, or None without an alignment.

        Read once per bake.

        The band and the clearance are unions of the chords' buffers (F6, T-155 Part C). Buffering a whole
        self-overlapping centreline, or the union of the centrelines, takes seconds on a 20 km loop, and the
        union of the chords' buffers is the same band (its symmetric difference is below 1e-6 of its area).
        """
        if not self.chords_read:
            self.chords_read = True
            if self.context.alignments:
                shapely = import_module("shapely")
                chords: list[Any] = []
                for alignment in self.context.alignments:
                    points = np.asarray(plan_centreline(alignment), dtype=np.float64)
                    if len(points) >= 2:
                        chords.append(shapely.linestrings(np.stack([points[:-1], points[1:]], axis=1)))
                self.chords = np.concatenate(chords) if chords else None
        return self.chords

    def _buffered(self, width: float) -> Any:
        """The union of the chords' buffers at `width` metres: the centreline's band, no union of lines."""
        shapely = import_module("shapely")
        # 16 quadrant segments, as Geometry.buffer gives the band it replaces (shapely's default is 8).
        return shapely.union_all(shapely.buffer(self._chords(), width, quad_segs=16))

    def _band(self, near_band_m: float) -> Any | None:
        """The band near the track, or None when there is none (no alignment, or 0 m). The band is never
        narrower than TRACK_CLEARANCE_M, so canopy never starts inside the clearance (T-152, round 2). It is
        clipped per wood in `_split`."""
        if near_band_m <= 0.0 or self._chords() is None:
            return None
        width = max(near_band_m, veg.TRACK_CLEARANCE_M)
        if width not in self.bands:
            self.bands[width] = self._buffered(width)
        return self.bands[width]

    def _split(self, geometry: Any, near_band_m: float) -> tuple[Any | None, Any | None]:
        """The valid footprint split by the band: `(inside, outside)`, each polygonal or None. The band is
        clipped to the footprint's own bounds first, so a wood past the tile's edge keeps its band. Without
        a band, the whole footprint is outside it."""
        band = self._band(near_band_m)
        if band is None:
            return None, geometry
        shapely = import_module("shapely")
        # The clip to the wood's own bounds changes no result: the intersection and the difference with the
        # wood are the same without it. It only makes the overlay cheaper (3.5 s against 4.0 s for 3 000
        # woods).
        local = _polygonal(shapely.clip_by_rect(band, *geometry.bounds))
        if local is None:
            return None, geometry
        return _polygonal(geometry.intersection(local)), _polygonal(geometry.difference(local))

    def _clear_of_track(self, inside: Any | None) -> Any | None:
        """The inside-band part less TRACK_CLEARANCE_M either side of every centreline: no tree stands on the
        track."""
        if inside is None or self._chords() is None:
            return inside
        if self.clearance is None:
            self.clearance = self._buffered(veg.TRACK_CLEARANCE_M)
        return _polygonal(inside.difference(self.clearance))

    def _track_distances(self, anchors: Sequence[tuple[float, float]]) -> np.ndarray:
        """Each anchor's distance (m) to the nearest centreline: +inf for every anchor when there is no
        alignment."""
        centre = self._centreline()
        if centre is None:
            return np.full(len(anchors), np.inf)
        shapely = import_module("shapely")
        return np.asarray(shapely.distance(centre, shapely.points(np.asarray(anchors, dtype=np.float64))))

    def _samples(self, geometry: Any, anchor: tuple[float, float]) -> np.ndarray | None:
        """The surface model's height above the bare ground at the samples of a woodland, or None when the
        project has no surface model (the rule is then skipped at no cost, as for buildings)."""
        if not any(self.stack.surface_model):
            return None
        return surface_values(footprint_samples(geometry, anchor), self.stack)

    def _ground(self, points: np.ndarray) -> np.ndarray:
        """The bare-ground height under each (E, N) point, the base height where no terrain covers it."""
        if len(points) == 0:
            return np.zeros(0, dtype=np.float64)
        found, _source = self.stack.heights_and_source(points[:, 0], points[:, 1], bare_ground=True)
        return np.where(np.isfinite(found), found, self.base.height)

    def _rings(self, parts: Sequence[Any]) -> list[list[np.ndarray]]:
        """Per polygon of a polygonal part list, its rings as open (k, 2) float64 arrays, exterior first."""
        polygons = []
        for polygon in parts:
            check_deadline(self.context)
            rings = [np.asarray(polygon.exterior.coords, dtype=np.float64)[:-1]]
            rings.extend(np.asarray(hole.coords, dtype=np.float64)[:-1] for hole in polygon.interiors)
            polygons.append(rings)
        return polygons

    def _largest_parts(self, geometry: Any) -> list[Any]:
        """The polygons of an outside part, at most MAX_CANOPY_PARTS of them: the largest by area, ties by
        index. The parts left out are counted in `roofless`."""
        shapely = import_module("shapely")
        parts = list(shapely.get_parts(geometry))
        if len(parts) <= MAX_CANOPY_PARTS:
            return parts
        areas = [float(area) for area in shapely.area(parts)]
        order = sorted(range(len(parts)), key=lambda number: (-areas[number], number))
        self.roofless += len(parts) - MAX_CANOPY_PARTS
        return [parts[number] for number in sorted(order[:MAX_CANOPY_PARTS])]

    def _canopy(self, outside: Any | None, height_m: float, index: int) -> None:
        """The canopy top and skirt of the part of a woodland outside the band. The top sits at each vertex's
        ground plus the height, on the thinned shell. A canopy top that cannot be made keeps its skirt:
        then the skirt is drawn on the rings as they came, and the object is counted in `roofless`."""
        if outside is None:
            return
        rings = self._rings(self._largest_parts(outside))
        shell, triangles = area_surface(rings, self.context.token)
        if shell is None:
            skirted = rings
            self.roofless += 1
        else:
            skirted = self._rings(import_module("shapely").get_parts(shell))
            if triangles is None:
                self.roofless += 1
        for polygon in skirted:
            check_deadline(self.context)
            for position, ring in enumerate(polygon):
                oriented = solid_on_left(ring, exterior=position == 0)
                _skirt(oriented, self._ground(oriented), height_m, self.edge)
        if shell is not None and triangles is not None:
            corners = triangles.reshape(-1, 2)
            _top(triangles, self._ground(corners) + height_m, self.top)

    # --- the wire arrays ----------------------------------------------------------------------------------

    def _finish(self) -> ContextMesh:
        check_deadline(self.context)
        if self.blocks:
            positions = np.vstack([block.positions for block in self.blocks])
            attr = np.concatenate([block.attr for block in self.blocks])
            height = np.concatenate([block.height for block in self.blocks])
            yaw = np.concatenate([block.yaw for block in self.blocks])
            model = np.concatenate(
                [np.full(len(block.positions), veg.MODELS.index(block.model)) for block in self.blocks]
            ).astype(np.int64)
            owner = np.concatenate(
                [np.full(len(block.positions), block.owner) for block in self.blocks]
            ).astype(np.int64)
            sets = np.concatenate(
                [np.full(len(block.positions), block.set_index) for block in self.blocks]
            ).astype(np.uint8)
        else:
            positions = np.zeros((0, 2), dtype=np.float64)
            attr = height = yaw = np.zeros(0, dtype=np.float64)
            model = owner = np.zeros(0, dtype=np.int64)
            sets = np.zeros(0, dtype=np.uint8)
        count = len(positions)
        rule = np.full(count, "", dtype=object)
        singles = np.isnan(height)
        if singles.any():
            surface = None
            if any(self.stack.surface_model):
                surface = surface_values(positions[singles], self.stack)
            heights, rules = veg.single_tree_heights(attr[singles], surface)
            height[singles] = heights
            rule[singles] = rules
        self._summarise_points(height, rule)
        ground = self._ground(positions) if count else np.zeros(0)
        instances = []
        if count:
            crown = veg.crown_radius(height)
            shrubs = model == veg.MODELS.index("shrub")
            height[shrubs], crown[shrubs] = veg.shrub_size(height[shrubs])  # as drawn, after the summaries
            transforms = _transforms(
                positions[:, 0], positions[:, 1], ground, (height, crown), yaw, self.base, self.origin
            )
            for code, name in enumerate(veg.MODELS):
                chosen = model == code
                if not chosen.any():
                    continue
                instances.append(
                    InstanceSet(
                        name=name,
                        model=name,
                        transforms=np.ascontiguousarray(transforms[chosen], dtype=np.float32),
                        object_index=np.ascontiguousarray(owner[chosen], dtype=np.int32),
                        set_index=np.ascontiguousarray(sets[chosen], dtype=np.uint8),
                    )
                )
        surfaces = (
            self.top.build(CANOPY_TOP, CANOPY_MATERIAL, self.base, self.origin),
            self.edge.build(CANOPY_EDGE, EDGE_MATERIAL, self.base, self.origin),
        )
        return ContextMesh(
            surfaces=surfaces,
            instances=tuple(instances),
            objects=tuple(self.objects),
            skipped=self.skipped,
            roofless=self.roofless,
            thinned=self.thinned,
        )

    def _summarise_points(self, height: np.ndarray, rule: np.ndarray) -> None:
        """A point object's summary takes its height, rule and crown from its first tree."""
        offset = 0
        for block in self.blocks:
            if block.kind == "point":
                first = offset
                self.objects[block.owner].update(
                    height_m=float(height[first]),
                    height_rule=str(rule[first]),
                    crown_m=float(veg.crown_radius(height[first])),
                )
            offset += len(block.positions)


# --- helpers ------------------------------------------------------------------------------------------------


def _cell_count(woodland: _Woodland, scale: float) -> int:
    _i0, _j0, columns, rows = veg.grid_span(*woodland.inside.bounds, woodland.spacing_m * scale)
    return columns * rows


def _stride(blocks: list[np.ndarray], budget: int) -> list[np.ndarray]:
    """The trees of several woodlands, cut to `budget` by a uniform stride over their concatenation, handed
    back to each woodland in its order. The stride never cuts the tail: the picks are spread across the
    whole tile."""
    counts = [len(block) for block in blocks]
    total = sum(counts)
    everything = np.vstack(blocks)
    chosen = np.linspace(0, total - 1, budget).round().astype(np.int64)
    starts = np.cumsum([0, *counts])
    return [everything[chosen[(chosen >= starts[w]) & (chosen < starts[w + 1])]] for w in range(len(blocks))]


def _polygonal(geometry: Any | None) -> Any | None:
    """The polygonal part of a geometry, or None when it has none (a point or a line that an intersection
    leaves is dropped)."""
    if geometry is None or geometry.is_empty:
        return None
    shapely = import_module("shapely")
    parts = [
        part for part in shapely.get_parts(geometry) if part.geom_type == "Polygon" and not part.is_empty
    ]
    if not parts:
        return None
    return parts[0] if len(parts) == 1 else shapely.MultiPolygon(parts)


def _skirt(ring: np.ndarray, ground: np.ndarray, height_m: float, surface: SurfaceAccumulator) -> None:
    """The skirt of one oriented ring: a quad per edge, from the ground under each end up to the canopy top
    above it, with the flat outward normal of the edge (the winding of a building's walls)."""
    nxt = np.roll(ring, -1, axis=0)
    step = nxt - ring
    length = np.hypot(step[:, 0], step[:, 1])
    keep = length > _EDGE_MIN_M
    start, end = ring[keep], nxt[keep]
    ground_start, ground_end = ground[keep], np.roll(ground, -1)[keep]
    step, length = step[keep], length[keep]
    count = len(start)
    if count == 0:
        return
    normals = np.column_stack([step[:, 1] / length, -step[:, 0] / length, np.zeros(count)])
    corners = np.stack(
        [
            np.column_stack([start, ground_start]),
            np.column_stack([end, ground_end]),
            np.column_stack([end, ground_end + height_m]),
            np.column_stack([start, ground_start + height_m]),
        ],
        axis=1,
    )
    base = 4 * np.arange(count, dtype=np.int64)
    triangles = np.concatenate(
        [np.column_stack([base, base + 2, base + 1]), np.column_stack([base, base + 3, base + 2])]
    )
    surface.add(corners.reshape(-1, 3), np.repeat(normals, 4, axis=0), triangles)


def _top(triangles: np.ndarray, corner_heights: np.ndarray, surface: SurfaceAccumulator) -> None:
    """The canopy top: the footprint's triangles at the heights of their corners, with the upward normal of
    each triangle (for a clockwise triangle seen from +H it is the cross product of its last two edges)."""
    count = len(triangles)
    if count == 0:
        return
    xyz = np.column_stack([triangles.reshape(-1, 2), corner_heights]).reshape(count, 3, 3)
    normal = np.cross(xyz[:, 2] - xyz[:, 0], xyz[:, 1] - xyz[:, 0])
    length = np.linalg.norm(normal, axis=1, keepdims=True)
    normal = np.where(length > 0.0, normal / np.where(length > 0.0, length, 1.0), 0.0)
    normal = np.where(normal[:, 2:3] < 0.0, -normal, normal)
    surface.add(xyz.reshape(-1, 3), np.repeat(normal, 3, axis=0), np.arange(3 * count).reshape(count, 3))


def _transforms(
    east: np.ndarray,
    north: np.ndarray,
    ground: np.ndarray,
    size: tuple[np.ndarray, np.ndarray],
    yaw: np.ndarray,
    base: BasePoint,
    origin: np.ndarray,
) -> np.ndarray:
    """The 3x4 transform of each tree, as 12 floats: its basis columns, then its origin, tile-local in Godot
    axes. The y column is the height; the x and z columns are the crown radius, both in the plane, turned
    by the yaw about the vertical. A unit model (1 m tall, 1 m crown radius) therefore comes out at the
    tree's own size."""
    base_positions = points_to_godot(np.column_stack([east, north, ground]), base, dtype=np.float64) - origin
    height, crown = size
    cos, sin = np.cos(yaw), np.sin(yaw)
    zeros = np.zeros_like(height)
    transforms = np.empty((len(height), 12), dtype=np.float64)
    transforms[:, 0:3] = crown[:, None] * np.column_stack([cos, zeros, -sin])
    transforms[:, 3:6] = height[:, None] * np.column_stack([zeros, np.ones_like(height), zeros])
    transforms[:, 6:9] = crown[:, None] * np.column_stack([sin, zeros, cos])
    transforms[:, 9:12] = base_positions
    return transforms


register_builder(SourceKind.VEGETATION, build_vegetation)

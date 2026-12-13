"""Generators (ADR 0022 §5): the array along a track and the scatter in an area, their slots, and `match`.

An **array** marches stations along a track from `s_from`: each step is `spacing(R(s))` at the station it
leaves, a constant or the row of a table chosen by `|R|` (the row with the largest `radius_min_m` at or below
`|R|`; a straight is an infinite radius). A station is placed only if it lies at or before `s_to`. Each output
is an `LrsAnchor` at `y = side · offset_y` and `z`; on the right side it is turned by π, so an item modelled
for the left side faces the track from the right. Its slot key is `array:<index>`.

A **scatter** throws points into a polygon with a seeded generator and keeps each one that lies inside it and
at least `min_distance_m` from every point kept before it (Poisson-disc sampling by dart throwing), until it
has `round(area_ha · density_per_ha)` points or has thrown thirty times that many. The same seed gives the
same points in the same order. Each output is a `WorldAnchor` with a seeded yaw; its slot key is
`scatter:<index in the seeded order>`.

`match` compares the outputs with the objects a generator made before, by slot key: a slot that is still there
keeps its object (its entity id, GUID and overrides), updated when its placement changed; new slots are
created and the slots that are gone are deleted.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.placement import errors
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.item import is_simple, polygon_area
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_model.anchor import LrsAnchor, Placement, WorldAnchor

LEFT: Final = 1
RIGHT: Final = -1
ARRAY: Final = "array"
SCATTER: Final = "scatter"
MAX_SLOTS: Final = 100_000
MIN_SPACING_M: Final = 0.1
MAX_ROWS: Final = 64
ATTEMPTS_PER_POINT: Final = 30
SQUARE_METRES_PER_HA: Final = 10_000.0

Heights = Callable[[np.ndarray, np.ndarray], np.ndarray]
"""`heights(e, n)`: the height at each point, for a scatter's world anchors."""


@dataclass(frozen=True)
class SpacingRow:
    radius_min_m: float
    spacing_m: float


Spacing = float | tuple[SpacingRow, ...]


@dataclass(frozen=True)
class ArraySpec:
    alignment: str
    s_from: float
    s_to: float
    side: int = LEFT
    offset_y: float = 0.0
    z: float = 0.0
    spacing: Spacing = 50.0


@dataclass(frozen=True)
class ScatterSpec:
    polygon: tuple[tuple[float, float], ...]
    density_per_ha: float
    min_distance_m: float
    seed: int


Spec = ArraySpec | ScatterSpec


@dataclass(frozen=True)
class Slot:
    key: str
    placement: Placement


def check_spacing(spacing: Spacing) -> Spacing:
    """A spacing as a generator keeps it: a positive constant, or a table sorted by its radii, with a row at
    radius 0 so every radius has one. Refused with `errors.SPACING`."""
    if isinstance(spacing, int | float) and not isinstance(spacing, bool):
        value = float(spacing)
        if not (math.isfinite(value) and value >= MIN_SPACING_M):
            raise PlacementError(
                errors.SPACING, f"the spacing must be at least {MIN_SPACING_M} m, got {value!r}", value=value
            )
        return value
    rows = tuple(spacing)
    if not rows or len(rows) > MAX_ROWS:
        raise PlacementError(errors.SPACING, f"a spacing table holds 1 to {MAX_ROWS} rows", limit=MAX_ROWS)
    for row in rows:
        if not (math.isfinite(row.radius_min_m) and row.radius_min_m >= 0.0):
            raise PlacementError(errors.SPACING, "every radius_min_m must be a number of at least 0")
        if not (math.isfinite(row.spacing_m) and row.spacing_m >= MIN_SPACING_M):
            raise PlacementError(
                errors.SPACING, f"every spacing_m must be at least {MIN_SPACING_M} m", value=row.spacing_m
            )
    ordered = tuple(sorted(rows, key=lambda row: row.radius_min_m))
    if ordered[0].radius_min_m != 0.0:
        raise PlacementError(errors.SPACING, "a spacing table needs a row with radius_min_m 0")
    if len({row.radius_min_m for row in ordered}) != len(ordered):
        raise PlacementError(errors.SPACING, "two rows of a spacing table have the same radius_min_m")
    return ordered


def spacing_at(spacing: Spacing, curvature: float) -> float:
    """The step from a station of signed curvature κ: the constant, or the row chosen by |R| = 1 / |κ|."""
    if isinstance(spacing, float | int):
        return float(spacing)
    radius = math.inf if curvature == 0.0 else 1.0 / abs(curvature)
    chosen = spacing[0]
    for row in spacing:
        if row.radius_min_m <= radius:
            chosen = row
    return chosen.spacing_m


def march(horizontal: HorizontalAlignment, s_from: float, s_to: float, spacing: Spacing) -> list[float]:
    """The stations of an array: from `s_from`, each step the spacing at the station it leaves, every station
    at or before `s_to`."""
    stations: list[float] = []
    s = float(s_from)
    while s <= s_to:
        stations.append(s)
        if len(stations) > MAX_SLOTS:
            raise PlacementError(
                errors.TOO_MANY_SLOTS, f"a generator makes at most {MAX_SLOTS} objects", limit=MAX_SLOTS
            )
        s = s + spacing_at(spacing, float(horizontal.curvature(s)[0]))
    return stations


def check_array(spec: ArraySpec, alignment: Alignment) -> ArraySpec:
    if spec.side not in (LEFT, RIGHT):
        raise PlacementError(errors.STATION_RANGE, f"side is 1 (left) or -1 (right), got {spec.side}")
    for name in ("s_from", "s_to", "offset_y", "z"):
        value = getattr(spec, name)
        if not math.isfinite(value):
            raise PlacementError(errors.STATION_RANGE, f"{name} must be a finite number", field=name)
    if spec.offset_y < 0.0:
        raise PlacementError(errors.STATION_RANGE, "offset_y is a distance from the track: at least 0")
    start, end = alignment.station_start, alignment.station_end
    if not (start <= spec.s_from <= spec.s_to <= end):
        raise PlacementError(
            errors.STATION_RANGE,
            f"the stations must run from {start:.3f} to {end:.3f} m with s_from at or before s_to",
            start=start,
            end=end,
        )
    return ArraySpec(
        spec.alignment, spec.s_from, spec.s_to, spec.side, spec.offset_y, spec.z, check_spacing(spec.spacing)
    )


def run_array(spec: ArraySpec, alignment: Alignment) -> tuple[Slot, ...]:
    spec = check_array(spec, alignment)
    turn = 0.0 if spec.side == LEFT else math.pi
    y = spec.side * spec.offset_y
    return tuple(
        Slot(f"{ARRAY}:{index}", LrsAnchor(spec.alignment, s, y, spec.z, turn))
        for index, s in enumerate(march(alignment.horizontal, spec.s_from, spec.s_to, spec.spacing))
    )


def _inside(points: np.ndarray, polygon: np.ndarray) -> np.ndarray:
    """Even-odd point-in-polygon, vectorised over the points."""
    x, y = points[:, 0], points[:, 1]
    inside = np.zeros(len(points), dtype=bool)
    count = len(polygon)
    for i in range(count):
        x1, y1 = polygon[i]
        x2, y2 = polygon[(i + 1) % count]
        crosses = (y1 > y) != (y2 > y)
        with np.errstate(divide="ignore", invalid="ignore"):
            at_x = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
        inside ^= crosses & (x < at_x)
    return inside


def check_scatter(spec: ScatterSpec) -> None:
    if len(spec.polygon) < 3 or len(spec.polygon) > 10_000:
        raise PlacementError(errors.POLYGON, "a scatter polygon has 3 to 10 000 points")
    if not all(math.isfinite(value) for point in spec.polygon for value in point):
        raise PlacementError(errors.POLYGON, "every polygon point must be finite")
    if len(spec.polygon) <= 512 and not is_simple(spec.polygon):
        raise PlacementError(errors.POLYGON, "the scatter polygon crosses itself")
    if abs(polygon_area(spec.polygon)) <= 1e-6:
        raise PlacementError(errors.POLYGON, "the scatter polygon has no area")
    if not (math.isfinite(spec.density_per_ha) and spec.density_per_ha >= 0.0):
        raise PlacementError(errors.SCATTER, "density_per_ha must be a number of at least 0")
    if not (math.isfinite(spec.min_distance_m) and spec.min_distance_m >= 0.0):
        raise PlacementError(errors.SCATTER, "min_distance_m must be a number of at least 0")


def target_count(spec: ScatterSpec) -> int:
    area_ha = abs(polygon_area(spec.polygon)) / SQUARE_METRES_PER_HA
    return int(math.floor(area_ha * spec.density_per_ha + 0.5))


def scatter_points(spec: ScatterSpec) -> tuple[np.ndarray, np.ndarray]:
    """The points (n, 2) of a scatter in their seeded order, and each one's yaw."""
    check_scatter(spec)
    target = target_count(spec)
    if target > MAX_SLOTS:
        raise PlacementError(
            errors.TOO_MANY_SLOTS, f"a generator makes at most {MAX_SLOTS} objects", limit=MAX_SLOTS
        )
    polygon = np.asarray(spec.polygon, dtype=np.float64)
    low, high = polygon.min(axis=0), polygon.max(axis=0)
    rng = np.random.default_rng(spec.seed)
    distance = spec.min_distance_m
    cell = distance / math.sqrt(2.0) if distance > 0.0 else 0.0
    grid: dict[tuple[int, int], list[int]] = {}
    kept: list[tuple[float, float]] = []
    thrown = 0
    budget = max(ATTEMPTS_PER_POINT * target, 0)
    limit2 = distance * distance
    reach = 2
    while len(kept) < target and thrown < budget:
        batch = min(4096, budget - thrown)
        candidates = low + rng.random((batch, 2)) * (high - low)
        thrown += batch
        inside = _inside(candidates, polygon)
        for (x, y), ok in zip(candidates.tolist(), inside.tolist(), strict=True):
            if not ok:
                continue
            if cell > 0.0:
                gx, gy = math.floor((x - low[0]) / cell), math.floor((y - low[1]) / cell)
                near = False
                for ix in range(gx - reach, gx + reach + 1):
                    for iy in range(gy - reach, gy + reach + 1):
                        for index in grid.get((ix, iy), ()):
                            px, py = kept[index]
                            if (px - x) ** 2 + (py - y) ** 2 < limit2:
                                near = True
                                break
                        if near:
                            break
                    if near:
                        break
                if near:
                    continue
                grid.setdefault((gx, gy), []).append(len(kept))
            kept.append((x, y))
            if len(kept) == target:
                break
    points = np.asarray(kept, dtype=np.float64).reshape(-1, 2)
    yaw = np.random.default_rng([spec.seed, 1]).random(len(points)) * 2.0 * math.pi
    return points, yaw


def run_scatter(spec: ScatterSpec, heights: Heights | None = None) -> tuple[Slot, ...]:
    points, yaw = scatter_points(spec)
    if heights is None or len(points) == 0:
        h = np.zeros(len(points))
    else:
        h = np.asarray(heights(points[:, 0], points[:, 1]), dtype=np.float64)
    return tuple(
        Slot(f"{SCATTER}:{index}", WorldAnchor(float(e), float(n), float(z), float(turn)))
        for index, ((e, n), z, turn) in enumerate(zip(points.tolist(), h.tolist(), yaw.tolist(), strict=True))
    )


def run(
    spec: Spec, *, alignment: Alignment | None = None, heights: Heights | None = None
) -> tuple[Slot, ...]:
    """The slots of a generator. An array needs its alignment; a scatter takes its heights from `heights`, or
    0 without one."""
    if isinstance(spec, ArraySpec):
        if alignment is None:
            raise PlacementError(errors.ALIGNMENT_MISSING, f"the array's track '{spec.alignment}' is missing")
        return run_array(spec, alignment)
    return run_scatter(spec, heights)


@dataclass(frozen=True)
class Existing:
    """An object a generator made before: its slot key, its entity id and its placement."""

    key: str
    object_id: str
    placement: Placement


@dataclass(frozen=True)
class Match:
    keep: tuple[Existing, ...] = ()
    update: tuple[tuple[Existing, Slot], ...] = ()
    create: tuple[Slot, ...] = ()
    delete: tuple[Existing, ...] = ()


def match(previous_objects: Sequence[Existing], slots: Sequence[Slot]) -> Match:
    """The objects to keep, update, create and delete, matched by slot key. A kept or updated object keeps its
    entity id, its GUID and its overrides."""
    by_key = {existing.key: existing for existing in previous_objects}
    keep: list[Existing] = []
    update: list[tuple[Existing, Slot]] = []
    create: list[Slot] = []
    seen: set[str] = set()
    for slot in slots:
        seen.add(slot.key)
        existing = by_key.get(slot.key)
        if existing is None:
            create.append(slot)
        elif existing.placement == slot.placement:
            keep.append(existing)
        else:
            update.append((existing, slot))
    delete = [existing for existing in previous_objects if existing.key not in seen]
    return Match(tuple(keep), tuple(update), tuple(create), tuple(delete))

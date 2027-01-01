"""What lies in a trench beside a track, whatever runs in it (T-330, ADR 0033 §10): the points of a line along
a design or over open ground, the ground under it, a profile swept along a line, and the rings a cross-section
draws. The cables (`cables`) and the drainage (`drainage`) build on it; neither knows the other.

Lines are in project coordinates (E, N, H), profiles `(across to the left, up)` in metres. Pure numpy.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_kernel.geometry.alignment import Alignment

STEP_M: Final = 1.0
"""The longest step of a line along a design."""
GROUND_STEP_M: Final = 5.0
"""The longest step at which the ground is sampled, and of a line over open ground."""
JOINT_EPS_M: Final = 1e-6
TUBE_SIDES: Final = 6
MIN_TURN_COS: Final = 0.25
CIRCLE_POINTS: Final = 12

Ground = Callable[[np.ndarray, np.ndarray], np.ndarray]
"""The bare ground's height at plan points: NaN where there is none."""
Ring = tuple[tuple[float, float], ...]


# --- lines -------------------------------------------------------------------------------------------------


def stations_between(alignment: Alignment, lo: float, hi: float, step: float = STEP_M) -> np.ndarray:
    """The steps along a design from `lo` to `hi`: at most `step`, and every element's end between them."""
    steps = max(1, math.ceil((hi - lo) / step))
    elements = np.asarray(alignment.horizontal.stations, dtype=np.float64)
    inside = elements[(elements > lo) & (elements < hi)]
    grid = np.unique(np.concatenate([np.linspace(lo, hi, steps + 1), inside]))
    keep = np.concatenate([[True], np.diff(grid) > JOINT_EPS_M])
    return grid[keep]


def sampled(ground: Ground | None, line: np.ndarray) -> np.ndarray:
    """The ground along a plan line, sampled every `GROUND_STEP_M` and linear between the samples."""
    if ground is None:
        return np.full(len(line), np.nan)
    along = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    count = max(2, math.ceil(along[-1] / GROUND_STEP_M) + 1)
    at = np.linspace(0.0, along[-1], count)
    e, n = np.interp(at, along, line[:, 0]), np.interp(at, along, line[:, 1])
    return np.interp(along, at, np.asarray(ground(e, n), dtype=np.float64))


def dense(points: Sequence[tuple[float, float]], step: float = GROUND_STEP_M) -> np.ndarray:
    """A polyline through plan points with a point at least every `step` metres."""
    corners = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    out = [corners[:1]]
    for a, b in zip(corners[:-1], corners[1:], strict=True):
        steps = max(1, math.ceil(float(np.linalg.norm(b - a)) / step))
        t = np.arange(1, steps + 1)[:, None] / steps
        out.append(a + t * (b - a))
    return np.vstack(out)


def crossings(
    line: np.ndarray, centre: np.ndarray, across: np.ndarray, ahead: np.ndarray
) -> list[tuple[int, float, float, float]]:
    """Where a plan line meets the section line through `centre` along `across`: for each meeting the step's
    index, how far along the step it lies (0 to 1), the offset and the sense (1 when the line runs
    `ahead`)."""
    rel = line[:, :2] - centre
    far, side = rel @ ahead, rel @ across
    out: list[tuple[int, float, float, float]] = []
    for k in range(len(far) - 1):
        a, b = float(far[k]), float(far[k + 1])
        # the first point on the section's line belongs to the step that starts there, once
        if a == b or not (min(a, b) <= 0.0 < max(a, b)):
            continue
        t = a / (a - b)
        out.append((k, t, float(side[k] + t * (side[k + 1] - side[k])), math.copysign(1.0, b - a)))
    return out


# --- meshes ------------------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class Mesh:
    vertices: np.ndarray
    normals: np.ndarray
    indices: np.ndarray


def join(meshes: Sequence[Mesh]) -> Mesh:
    """One mesh of several."""
    if not meshes:
        return Mesh(np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0, dtype=np.int64))
    starts = np.cumsum([0, *(len(m.vertices) for m in meshes[:-1])])
    return Mesh(
        np.vstack([m.vertices for m in meshes]),
        np.vstack([m.normals for m in meshes]),
        np.concatenate([m.indices + start for m, start in zip(meshes, starts, strict=True)]),
    )


def thinned(line: np.ndarray, extra: Sequence[np.ndarray] = ()) -> tuple[np.ndarray, list[np.ndarray]]:
    """A line without its repeated points, and the rows of `extra` that belong to the points kept."""
    keep = np.ones(len(line), dtype=bool)
    if len(line) > 1:
        keep[1:] = np.linalg.norm(np.diff(line, axis=0), axis=1) > 1e-6
    return line[keep], [np.asarray(values)[keep] for values in extra]


def left_of(line: np.ndarray) -> np.ndarray:
    """The horizontal left of a line at each point (n, 2), the mean of the two steps beside it lengthened so
    that an offset line keeps its distance round a bend; a vertical step takes its neighbour's."""
    steps = np.diff(line[:, :2], axis=0)
    long = np.linalg.norm(steps, axis=1)
    ok = long > 1e-9
    if not ok.any():
        return np.tile([0.0, 1.0], (len(line), 1))
    unit = steps / np.where(ok, long, 1.0)[:, None]
    held = np.maximum.accumulate(np.where(ok, np.arange(len(unit)), -1))
    unit = unit[np.where(held < 0, int(np.argmax(ok)), held)]
    before, after = np.vstack([unit[:1], unit]), np.vstack([unit, unit[-1:]])
    mean = before + after
    size = np.linalg.norm(mean, axis=1, keepdims=True)
    mean = np.where(size > 1e-6, mean / np.maximum(size, 1e-9), after)
    turn = np.maximum(np.sum(mean * after, axis=1), MIN_TURN_COS)[:, None]
    return np.column_stack([-mean[:, 1], mean[:, 0]]) / turn


def sweep(
    line: np.ndarray, profile: Sequence[tuple[float, float]], *, smooth: bool = False, capped: bool = False
) -> Mesh:
    """A profile (across to the left, up), clockwise seen along the line's direction from behind with left to
    the left, swept along a line; `smooth` rounds its normals. The ends are open: the app looks along a route.
    `capped` closes them, so that the mesh bounds a volume; the profile must be convex."""
    line, _none = thinned(line)
    if len(line) < 2:
        return join([])
    ring = np.asarray(profile, dtype=np.float64)
    count, n = len(ring), len(line)
    left = left_of(line)
    points = line[:, None, :] + np.concatenate(
        [ring[None, :, :1] * left[:, None, :], np.broadcast_to(ring[None, :, 1:], (n, count, 1))], axis=2
    )
    centre = ring.mean(axis=0)
    faces: list[np.ndarray] = []
    normals: list[np.ndarray] = []
    flat_left = left / np.linalg.norm(left, axis=1, keepdims=True)
    for k in range(count):
        a, b = ring[k], ring[(k + 1) % count]
        edge = b - a
        out = np.array([-edge[1], edge[0]])
        out /= max(float(np.linalg.norm(out)), 1e-12)
        ends = (a - centre, b - centre) if smooth else (out, out)
        for own, at in zip(ends, (k, (k + 1) % count), strict=True):
            own = own / max(float(np.linalg.norm(own)), 1e-12)
            faces.append(points[:, at])
            normals.append(np.column_stack([own[0] * flat_left, np.full(n, own[1])]))
    vertices, normal = np.vstack(faces), np.vstack(normals)
    index = []
    for k in range(count):
        a, b = 2 * k * n, (2 * k + 1) * n
        i = np.arange(n - 1)
        index.append(np.stack([a + i, a + i + 1, b + i, b + i, a + i + 1, b + i + 1], axis=1).reshape(-1))
    if capped:
        fan = np.stack([np.zeros(count - 2), np.arange(1, count - 1), np.arange(2, count)], axis=1)
        for at, side, turn in ((0, -1.0, fan), (n - 1, 1.0, fan[:, ::-1])):
            along = side * np.array([flat_left[at, 1], -flat_left[at, 0], 0.0])
            index.append((turn.astype(np.int64) + len(vertices)).reshape(-1))
            vertices = np.vstack([vertices, points[at]])
            normal = np.vstack([normal, np.tile(along, (count, 1))])
    return Mesh(vertices, normal, np.concatenate(index))


def round_profile(radius: float, across: float = 0.0, sides: int = TUBE_SIDES) -> list[tuple[float, float]]:
    """A profile round the line's own height, clockwise seen from behind with left to the left (`sweep`)."""
    turn = -np.arange(sides) * (2.0 * math.pi / sides)
    return [(across + radius * math.cos(a), radius * math.sin(a)) for a in turn]


def clockwise(profile: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    ring = np.asarray(profile, dtype=np.float64)
    x, y = ring[:, 0], ring[:, 1]
    area = float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))
    return [tuple(point) for point in (ring if area < 0.0 else ring[::-1])]


# --- rings -------------------------------------------------------------------------------------------------


def box_ring(y0: float, y1: float, h0: float, h1: float) -> Ring:
    return ((y0, h0), (y1, h0), (y1, h1), (y0, h1))


def circle_ring(y: float, h: float, radius: float) -> Ring:
    turn = np.arange(CIRCLE_POINTS) * (2.0 * math.pi / CIRCLE_POINTS)
    return tuple((float(y + radius * math.cos(a)), float(h + radius * math.sin(a))) for a in turn)

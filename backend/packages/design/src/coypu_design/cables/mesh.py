"""The meshes of the cables in 3D (T-282, contract 4), in project coordinates (E, N, H), wound
counter-clockwise seen from outside.

- `trough`: the concrete channel with its lid, a swept solid; `pole`: the poles of an aerial stretch. Both are
  above the ground, so the app always shows them.
- `trench`: the trench's volume from its bottom to the surface; `pipe`: the pipes under a track or
in a trench.
- `cable`: each cable as a thin tube along its place in the stretch (`section.places`), and `cable_lines` as
  polylines the app draws one pixel wide, so that a cable is seen from any distance. A cable reaches the
  objects at its two ends by a straight lead; the lead is drawn only: its length is what the slack stands for.

`DISPLAY_RADIUS_M` is wider than a cable, for the eye; the section draws the true size.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.cables.checks import CableFact, laid_in
from coypu_design.cables.path import RoutePath, Stretch
from coypu_design.cables.schema import AERIAL, DUCT, TRENCH, TROUGH, UNDER_TRACK
from coypu_design.cables.section import Laid, pipe_places, places, side_by_side, trough_profile

DISPLAY_RADIUS_M: Final = 0.04
TUBE_SIDES: Final = 6
POLE_HALF_M: Final = 0.1
LEAD_MAX_M: Final = 50.0
MIN_TURN_COS: Final = 0.25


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


def _thinned(line: np.ndarray, extra: Sequence[np.ndarray] = ()) -> tuple[np.ndarray, list[np.ndarray]]:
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
    line, _none = _thinned(line)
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


def _circle(radius: float, across: float = 0.0) -> list[tuple[float, float]]:
    """A profile round the line's own height, clockwise seen from behind with left to the left (`sweep`)."""
    turn = -np.arange(TUBE_SIDES) * (2.0 * math.pi / TUBE_SIDES)
    return [(across + radius * math.cos(a), radius * math.sin(a)) for a in turn]


def _clockwise(profile: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    ring = np.asarray(profile, dtype=np.float64)
    x, y = ring[:, 0], ring[:, 1]
    area = float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))
    return [tuple(point) for point in (ring if area < 0.0 else ring[::-1])]


def _surface_line(stretch: Stretch) -> np.ndarray:
    line, (surface,) = _thinned(stretch.line, (stretch.surface,))
    return np.column_stack([line[:, :2], surface])


def _poles(stretch: Stretch) -> Mesh:
    spacing, length = stretch.values["pole_spacing_m"], stretch.length
    count = math.floor(length / spacing) + 1
    along = stretch.start + np.arange(count) * spacing
    boxes = []
    square = _clockwise(
        [
            (-POLE_HALF_M, -POLE_HALF_M),
            (POLE_HALF_M, -POLE_HALF_M),
            (POLE_HALF_M, POLE_HALF_M),
            (-POLE_HALF_M, POLE_HALF_M),
        ]
    )
    for at in along:
        top = np.array([np.interp(at, stretch.chainage, stretch.line[:, k]) for k in range(3)])
        foot = float(np.interp(at, stretch.chainage, stretch.surface))
        top[2] = foot + stretch.values["height_m"]  # the first pole stands where the line still rises
        corners = [top[:2] + np.array(corner) for corner in square[::-1]]
        for k in range(4):
            a, b = corners[k], corners[(k + 1) % 4]
            edge = b - a
            out = np.array([edge[1], -edge[0], 0.0]) / np.linalg.norm(edge)
            quad = np.array([[*a, foot], [*b, foot], [*b, top[2]], [*a, top[2]]])
            boxes.append(Mesh(quad, np.tile(out, (4, 1)), np.array([0, 1, 2, 0, 2, 3])))
    return join(boxes)


def route_meshes(path: RoutePath) -> dict[str, Mesh]:
    """A route's solids by kind (see the module), the kinds it has none of left out."""
    found: dict[str, list[Mesh]] = {}
    for stretch in path.stretches:
        v, form = stretch.values, stretch.form
        surface = _surface_line(stretch)
        if form == TROUGH:
            half = v["width_m"] / 2.0
            channel = sweep(surface, _clockwise(trough_profile(v)))
            lid = [(-half, -v["lid_m"]), (half, -v["lid_m"]), (half, 0.0), (-half, 0.0)]
            found.setdefault("trough", []).extend([channel, sweep(surface, _clockwise(lid))])
        if form in (TRENCH, DUCT):
            found.setdefault("trench", []).append(sweep(surface, _trench_box(v)))
        if form in (DUCT, UNDER_TRACK):
            radius = v["pipe_diameter_m"] / 2.0
            pipes = [sweep(stretch.line, _circle(radius, at), smooth=True) for at in pipe_places(v)]
            found.setdefault("pipe", []).extend(pipes)
        if form == AERIAL:
            found.setdefault("pole", []).append(_poles(stretch))
    return {kind: joined for kind, meshes in found.items() if len((joined := join(meshes)).vertices)}


def _trench_box(values: Mapping[str, float]) -> list[tuple[float, float]]:
    half, depth = values["width_m"] / 2.0, values["depth_m"]
    return _clockwise([(-half, -depth), (half, -depth), (half, 0.0), (-half, 0.0)])


def trench_solid(path: RoutePath) -> Mesh | None:
    """The open trenches of a route as closed boxes, one to a stretch, whose volume is what is dug out
    (T-291); None for a route with no trench."""
    held = [stretch for stretch in path.stretches if stretch.form in (TRENCH, DUCT)]
    joined = join([sweep(_surface_line(s), _trench_box(s.values), capped=True) for s in held])
    return joined if len(joined.vertices) else None


def cable_line(
    path: RoutePath,
    fact: CableFact,
    cables: Sequence[CableFact],
    ends: Mapping[str, np.ndarray] | None = None,
) -> np.ndarray:
    """A cable's line (n, 3) from its first end to its second: its place beside the other cables of each
    stretch, and a straight lead to the objects it joins (`ends`, by id) within `LEAD_MAX_M`."""
    lo, hi = sorted((fact.run.start, fact.run.end))
    pieces: list[np.ndarray] = []
    for stretch in path.stretches:
        held = laid_in(stretch, cables, fact.cable.route_id)
        if fact.id not in {item.id for item in held}:
            continue
        order = side_by_side([Laid(item.id, item.cable.system) for item in held])
        across = places(stretch.form, stretch.values, order)[[item.id for item in order].index(fact.id)]
        line, (along,) = _thinned(stretch.line, (stretch.chainage,))
        if len(line) < 2:
            continue
        moved = line.copy()
        moved[:, :2] -= across * left_of(line)
        a, b = max(lo, stretch.start), min(hi, stretch.end)
        inside = (along > a + 1e-6) & (along < b - 1e-6)
        ends_at = [np.array([np.interp(at, along, moved[:, k]) for k in range(3)]) for at in (a, b)]
        pieces.append(np.vstack([ends_at[0], moved[inside], ends_at[1]]))
    if not pieces:
        return np.zeros((0, 3))
    line = np.vstack(pieces)
    if fact.run.end < fact.run.start:
        line = line[::-1]
    ends = ends or {}
    first, last = ends.get(fact.cable.from_id), ends.get(fact.cable.to_id)
    if first is not None and np.linalg.norm(first[:2] - line[0, :2]) <= LEAD_MAX_M:
        line = np.vstack([first, line])
    if last is not None and np.linalg.norm(last[:2] - line[-1, :2]) <= LEAD_MAX_M:
        line = np.vstack([line, last])
    return _thinned(line)[0]


def cable_tube(line: np.ndarray) -> Mesh:
    return sweep(line, _circle(DISPLAY_RADIUS_M), smooth=True) if len(line) >= 2 else join([])

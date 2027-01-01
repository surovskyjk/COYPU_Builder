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
from typing import Final

import numpy as np

from coypu_design.cables.checks import CableFact, laid_in
from coypu_design.cables.path import RoutePath, Stretch
from coypu_design.cables.schema import AERIAL, DUCT, TRENCH, TROUGH, UNDER_TRACK
from coypu_design.cables.section import Laid, pipe_places, places, side_by_side, trough_profile
from coypu_design.trenches import Mesh as Mesh
from coypu_design.trenches import clockwise, round_profile, thinned
from coypu_design.trenches import join as join
from coypu_design.trenches import left_of as left_of
from coypu_design.trenches import sweep as sweep

DISPLAY_RADIUS_M: Final = 0.04
POLE_HALF_M: Final = 0.1
LEAD_MAX_M: Final = 50.0


def _surface_line(stretch: Stretch) -> np.ndarray:
    line, (surface,) = thinned(stretch.line, (stretch.surface,))
    return np.column_stack([line[:, :2], surface])


def _poles(stretch: Stretch) -> Mesh:
    spacing, length = stretch.values["pole_spacing_m"], stretch.length
    count = math.floor(length / spacing) + 1
    along = stretch.start + np.arange(count) * spacing
    boxes = []
    square = clockwise(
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
            channel = sweep(surface, clockwise(trough_profile(v)))
            lid = [(-half, -v["lid_m"]), (half, -v["lid_m"]), (half, 0.0), (-half, 0.0)]
            found.setdefault("trough", []).extend([channel, sweep(surface, clockwise(lid))])
        if form in (TRENCH, DUCT):
            found.setdefault("trench", []).append(sweep(surface, _trench_box(v)))
        if form in (DUCT, UNDER_TRACK):
            radius = v["pipe_diameter_m"] / 2.0
            pipes = [sweep(stretch.line, round_profile(radius, at), smooth=True) for at in pipe_places(v)]
            found.setdefault("pipe", []).extend(pipes)
        if form == AERIAL:
            found.setdefault("pole", []).append(_poles(stretch))
    return {kind: joined for kind, meshes in found.items() if len((joined := join(meshes)).vertices)}


def _trench_box(values: Mapping[str, float]) -> list[tuple[float, float]]:
    half, depth = values["width_m"] / 2.0, values["depth_m"]
    return clockwise([(-half, -depth), (half, -depth), (half, 0.0), (-half, 0.0)])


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
        line, (along,) = thinned(stretch.line, (stretch.chainage,))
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
    return thinned(line)[0]


def cable_tube(line: np.ndarray) -> Mesh:
    return sweep(line, round_profile(DISPLAY_RADIUS_M), smooth=True) if len(line) >= 2 else join([])

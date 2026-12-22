"""What a plan sheet draws of the structures T-257 adds, in their track's `(s, y)` (y left positive).

`structure_plan_parts` gives `(kind, lines, parts)` triples, as `coypu_drafting.view.PlanStructure` holds
them: `lines` are polylines along the track and `parts` point sets whose convex hulls are drawn.

- **Noise wall** (`noise_wall`): its face as a line through its rows, and a square part per post.
- **Tunnel portal** (`portal`): per headwall, its footprint (`headwall_thickness_m` out from its station,
  `headwall_width_m` across) and a part per wing wall, splayed out by `wing_splay_deg` from each end.
- **Cut-and-cover** (`box`): the box's outer faces as two lines along its crown stations.
- **Underpass** (`box`): its box from end to end, `clear_width_m` plus its walls wide, at its skew, and a part
  per wing wall at each corner of each face.

A retaining wall, a bridge and a bored tunnel's lining are drawn by the server as before (`deck`, `pier`,
`tunnel`, `wall`); this gives nothing for them.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

import numpy as np

from coypu_design.structures.family import WING_LENGTH, WING_SPLAY, StructureFamily
from coypu_design.structures.layout import Layout
from coypu_design.structures.schema import CUT_AND_COVER, NOISE, TUNNEL, UNDERPASS, WALL
from coypu_kernel.geometry.alignment import Alignment

PlanParts = tuple[tuple[str, tuple[np.ndarray, ...], tuple[np.ndarray, ...]], ...]


def _oriented(start: np.ndarray, way: np.ndarray, length: float, thickness: float) -> np.ndarray:
    """A rectangle in (s, y) from `start` along the unit `way` for `length`, `thickness` wide about it."""
    normal = np.array([-way[1], way[0]]) * 0.5 * thickness
    end = start + length * way
    return np.array([start - normal, end - normal, end + normal, start + normal], dtype=np.float64)


def _noise_wall(params: Mapping[str, float], layout: Layout) -> PlanParts:
    if len(layout.wall) < 2:
        return ()
    line = np.array([[row.station, row.offset] for row in layout.wall], dtype=np.float64)
    side = 1.0 if params["side"] > 0 else -1.0
    middle = layout.wall[0].offset + side * 0.5 * params["thickness_m"]
    half = 0.5 * params["post_width_m"]
    posts = tuple(
        np.array(
            [
                (s - half, middle - half),
                (s + half, middle - half),
                (s + half, middle + half),
                (s - half, middle + half),
            ]
        )
        for s, _foot, _top in layout.posts
    )
    return (("noise_wall", (line,), posts),)


def _portals(params: Mapping[str, float], layout: Layout) -> PlanParts:
    if not layout.headwalls:
        return ()
    width = params["headwall_width_m"]
    thick = params["headwall_thickness_m"]
    wing = float(params.get(WING_LENGTH, 0.0))
    splay = math.radians(float(params.get(WING_SPLAY, 0.0)))
    parts: list[np.ndarray] = []
    for station, outward in layout.headwalls:
        face = station + outward * thick
        parts.append(
            np.array(
                [(station, -0.5 * width), (face, -0.5 * width), (face, 0.5 * width), (station, 0.5 * width)]
            )
        )
        if wing <= 0.0:
            continue
        for sign in (1.0, -1.0):
            start = np.array([face, sign * (0.5 * width - 0.5 * thick)])
            way = np.array([outward * math.cos(splay), sign * math.sin(splay)])
            parts.append(_oriented(start, way, wing, thick))
    return (("portal", (), tuple(parts)),)


def _box(params: Mapping[str, float], layout: Layout) -> PlanParts:
    crown = np.array([s for s, _h in layout.crown], dtype=np.float64)
    if len(crown) < 2:
        return ()
    outer = 0.5 * params["inner_width_m"] + params["wall_thickness_m"]
    lines = tuple(np.column_stack([crown, np.full(len(crown), y)]) for y in (-outer, outer))
    return (("box", lines, ()),)


def _underpass(params: Mapping[str, float], alignment: Alignment, layout: Layout) -> PlanParts:
    culvert = layout.culvert
    if culvert is None:
        return ()
    heading = float(alignment.horizontal.heading(np.array([culvert.station]))[0])
    along = np.array([math.cos(heading), math.sin(heading)])
    left = np.array([-math.sin(heading), math.cos(heading)])
    direction = np.asarray(culvert.direction, dtype=np.float64)
    d = np.array([direction @ along, direction @ left])
    perp = np.array([-d[1], d[0]])
    centre = np.array([culvert.station, 0.0])
    half = 0.5 * params["clear_width_m"]
    wall = params["wall_thickness_m"]
    outer = half + wall

    def at(u: float, w: float) -> np.ndarray:
        return centre + u * d + w * perp

    parts = [
        np.array(
            [
                at(culvert.u_right, -outer),
                at(culvert.u_left, -outer),
                at(culvert.u_left, outer),
                at(culvert.u_right, outer),
            ]
        )
    ]
    wing = float(params.get(WING_LENGTH, 0.0))
    splay = math.radians(float(params.get(WING_SPLAY, 0.0)))
    if wing > 0.0:
        for u, outward in ((culvert.u_right, -1.0), (culvert.u_left, 1.0)):
            for sign in (1.0, -1.0):
                way = outward * math.cos(splay) * d + sign * math.sin(splay) * perp
                parts.append(_oriented(at(u, sign * (half + 0.5 * wall)), way, wing, wall))
    return (("box", (), tuple(parts)),)


def structure_plan_parts(
    family: StructureFamily, params: Mapping[str, float], alignment: Alignment, layout: Layout
) -> PlanParts:
    """The plan geometry of a structure laid out by `layout` (the module docstring)."""
    if family.kind == WALL and family.form == NOISE:
        return _noise_wall(params, layout)
    if family.kind == TUNNEL:
        box = _box(params, layout) if family.form == CUT_AND_COVER else ()
        return (*box, *_portals(params, layout))
    if family.form == UNDERPASS:
        return _underpass(params, alignment, layout)
    return ()

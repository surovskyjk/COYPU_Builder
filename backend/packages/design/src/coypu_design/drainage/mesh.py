"""The meshes of the drainage in 3D (T-330, contract 5), in project coordinates (E, N, H), wound
counter-clockwise seen from outside. Each solid has a kind the app gives a material, and the id of its node or
link, so that a click finds it:

- `ditch`, `lining`: an open ditch's own face, bare or lined; `channel` and `cover`: a channel and its cover;
- `trench`: what is dug for a pipe or a drain, from its bed to the surface; `pipe`, `drain`: the pipe itself;
- `manhole`, `inlet`: a shaft from its floor to its top, with its `cover` or its `grating`; `soakaway`;
- `outfall`: a headwall, its outer face at the node, with the pipe's opening as a dark `bore`;
- `flow`: a narrow strip on the bottom of a ditch or a channel, the section's own ditches among them;
- `arrow`: flat arrows in the direction of flow, one every `ARROW_STEP_M`.

Where a level is not known there is no solid.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.drainage.levels import Forms, LaidLink, Layout, PlacedNode
from coypu_design.drainage.network import OPEN_KINDS
from coypu_design.drainage.part import PIPES, SHAFTS, crown, outer_diameter, shaft_plan, underside
from coypu_design.drainage.schema import CHANNEL, DITCH, HEADWALL, INLET, OUTFALL, SOAKAWAY
from coypu_design.trenches import Mesh, clockwise, join, left_of, round_profile, sweep, thinned

PIPE_SIDES: Final = 14
SHAFT_SIDES: Final = 24
SKIN_M: Final = 0.04
"""How thick a bare ditch's face is drawn."""
FLOW_WIDTH_M: Final = 0.25
FLOW_LIFT_M: Final = 0.03
ARROW_STEP_M: Final = 25.0
MAX_ARROWS: Final = 500
"""The most arrows on one link: a longer one has them farther apart."""
ARROW_LENGTH_M: Final = 1.6
ARROW_WIDTH_M: Final = 1.0
ARROW_LIFT_M: Final = 0.08
COVER_RISE_M: Final = 0.02
"""How far a shaft's cover stands over its top, so that the ground does not hide it."""


@dataclass(frozen=True, eq=False)
class Solid:
    """One mesh of a node or a link."""

    kind: str
    id: str
    mesh: Mesh


def loft(rings: np.ndarray) -> Mesh:
    """A tube through rings (n, k, 3) of the same corners, each clockwise as `trenches.sweep` takes a
    profile, with flat faces and open ends."""
    n, count = rings.shape[:2]
    vertices, normals, index = [], [], []
    for k in range(count):
        a, b = rings[:, k], rings[:, (k + 1) % count]
        step = np.gradient(a, axis=0)
        out = np.cross(step, b - a)
        out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)
        first = 2 * k * n
        vertices.extend((a, b))
        normals.extend((out, out))
        i = np.arange(n - 1)
        p, q = first + i, first + n + i
        index.append(np.stack([p, p + 1, q, q, p + 1, q + 1], axis=1).reshape(-1))
    return Mesh(np.vstack(vertices), np.vstack(normals), np.concatenate(index))


def _prism(corners: np.ndarray, low: float, high: float, *, smooth: bool = False) -> Mesh:
    """A closed upright prism on the plan corners (k, 2), counter-clockwise seen from above."""
    count = len(corners)
    after = np.roll(corners, -1, axis=0)
    edge = after - corners
    flat = np.column_stack([edge[:, 1], -edge[:, 0]]) / np.linalg.norm(edge, axis=1, keepdims=True)
    middle = corners.mean(axis=0)
    turned = (corners - middle) / np.linalg.norm(corners - middle, axis=1, keepdims=True)
    first, last = (turned, np.roll(turned, -1, axis=0)) if smooth else (flat, flat)
    meshes = []
    for k in range(count):
        a, b = corners[k], after[k]
        quad = np.array([[*a, low], [*b, low], [*b, high], [*a, high]])
        normal = np.array([[*first[k], 0.0], [*last[k], 0.0], [*last[k], 0.0], [*first[k], 0.0]])
        meshes.append(Mesh(quad, normal, np.array([0, 1, 2, 0, 2, 3])))
    fan = np.stack([np.zeros(count - 2), np.arange(1, count - 1), np.arange(2, count)], axis=1).astype(
        np.int64
    )
    for height, up, order in ((high, 1.0, fan), (low, -1.0, fan[:, ::-1])):
        cap = np.column_stack([corners, np.full(count, height)])
        meshes.append(Mesh(cap, np.tile([0.0, 0.0, up], (count, 1)), order.reshape(-1)))
    return join(meshes)


def _circle(centre: np.ndarray, radius: float) -> np.ndarray:
    turn = np.arange(SHAFT_SIDES) * (2.0 * math.pi / SHAFT_SIDES)
    return centre + radius * np.column_stack([np.cos(turn), np.sin(turn)])


def _box(centre: np.ndarray, ahead: np.ndarray, length: float, width: float) -> np.ndarray:
    """The corners of a box about `centre`, `length` along `ahead` and `width` across it."""
    left = np.array([-ahead[1], ahead[0]])
    u, v = 0.5 * length * ahead, 0.5 * width * left
    return np.array([centre - u - v, centre + u - v, centre + u + v, centre - u + v])


def ditch_profile(values: Mapping[str, float]) -> list[tuple[float, float]]:
    """A ditch's open profile from its left edge to its right one, (left, up) from its invert."""
    half, depth = 0.5 * values["bottom_width_m"], values["depth_m"]
    left, right = half + depth * values["slope_left"], half + depth * values["slope_right"]
    bottom = [(half, 0.0), (-half, 0.0)] if half > 0.0 else [(0.0, 0.0)]
    return [(left, depth), *bottom, (-right, depth)]


def ditch_ring(values: Mapping[str, float]) -> list[tuple[float, float]]:
    """The body of a ditch's lining, or the thin face of a bare one, as a closed profile."""
    inner = ditch_profile(values)
    thick = values.get("lining_m", 0.0) or SKIN_M
    return [*inner, *((x, z - thick) for x, z in reversed(inner))]


def channel_ring(values: Mapping[str, float]) -> list[tuple[float, float]]:
    """A channel's U as a closed profile, (left, up) from its invert."""
    half, height, base = 0.5 * values["inner_width_m"], values["inner_depth_m"], values["base_m"]
    out = half + values["wall_m"]
    ring = [(out, height), (out, -base), (-out, -base), (-out, height)]
    return [*ring, (-half, height), (-half, 0.0), (half, 0.0), (half, height)]


def cover_ring(values: Mapping[str, float]) -> list[tuple[float, float]]:
    """The cover on a channel, on top of its walls."""
    out, low = 0.5 * values["inner_width_m"] + values["wall_m"], values["inner_depth_m"]
    high = low + values["cover_m"]
    return [(out, low), (-out, low), (-out, high), (out, high)]


def _lifted(line: np.ndarray, lift: float) -> np.ndarray:
    return line + np.array([0.0, 0.0, lift])


def _trench(laid: LaidLink) -> Mesh | None:
    """What is dug for a pipe or a drain; None where the surface is not known."""
    line, (surface,) = thinned(laid.line, (laid.surface,))
    if len(line) < 2 or not np.isfinite(surface).all():
        return None
    low = line[:, 2] - underside(laid.form, laid.values)
    high = np.maximum(surface, line[:, 2] + crown(laid.form, laid.values))
    half = 0.5 * laid.values["trench_width_m"] * left_of(line)
    right, left = line[:, :2] - half, line[:, :2] + half
    corners = ((right, low), (right, high), (left, high), (left, low))
    return loft(np.stack([np.column_stack([plan, height]) for plan, height in corners], axis=1))


def _strip(line: np.ndarray) -> Mesh:
    """The flat strip of the flow on a line, seen from above."""
    line, _none = thinned(line)
    if len(line) < 2:
        return join([])
    side = 0.5 * FLOW_WIDTH_M * left_of(line)
    points = np.vstack(
        [np.column_stack([line[:, :2] + side, line[:, 2]]), np.column_stack([line[:, :2] - side, line[:, 2]])]
    )
    n = len(line)
    i = np.arange(n - 1)
    faces = np.stack([i, n + i, i + 1, i + 1, n + i, n + i + 1], axis=1)
    return Mesh(points, np.tile([0.0, 0.0, 1.0], (2 * n, 1)), faces.reshape(-1))


def _arrows(laid: LaidLink, lift: float) -> Mesh:
    """The arrows of a link, at its middle and every `ARROW_STEP_M` from there."""
    length = laid.length or 0.0
    if length < ARROW_LENGTH_M:
        return join([])
    apart = max(ARROW_STEP_M, length / MAX_ARROWS)
    count = max(1, min(MAX_ARROWS, int(length // apart)))
    meshes = []
    for at in (np.arange(count) - (count - 1) / 2.0) * apart + length / 2.0:
        tail, _s = laid.at(float(at) - ARROW_LENGTH_M / 2.0)
        tip, _s = laid.at(float(at) + ARROW_LENGTH_M / 2.0)
        ahead = tip - tail
        across = np.array([-ahead[1], ahead[0], 0.0])
        across *= 0.5 * ARROW_WIDTH_M / max(float(np.linalg.norm(across)), 1e-9)
        notch = tail + 0.3 * ahead
        corners = np.array([tip, tail + across, notch, tail - across]) + np.array([0.0, 0.0, lift])
        up = np.tile([0.0, 0.0, 1.0], (4, 1))
        meshes.append(Mesh(corners, up, np.array([0, 1, 2, 0, 2, 3])))
    return join(meshes)


def link_solids(link_id: str, laid: LaidLink) -> list[Solid]:
    """The solids of a link; none while its levels are not known."""
    if len(laid.line) < 2 or not np.isfinite(laid.line).all():
        return []
    v, form = laid.values, laid.form
    found: list[tuple[str, Mesh | None]] = []
    if form == DITCH and laid.link.kind == DITCH:
        kind = "lining" if v.get("lining_m", 0.0) > 0.0 else "ditch"
        found.append((kind, sweep(laid.line, clockwise(ditch_ring(v)))))
    elif form == CHANNEL:
        found.append(("channel", sweep(laid.line, clockwise(channel_ring(v)))))
        if v.get("cover_m", 0.0) > 0.0:
            found.append(("cover", sweep(laid.line, clockwise(cover_ring(v)), capped=True)))
    elif form in PIPES:
        found.append(("trench", _trench(laid)))
        profile = round_profile(0.5 * outer_diameter(v), sides=PIPE_SIDES)
        middle = _lifted(laid.line, 0.5 * v["inner_diameter_m"])
        found.append((form, sweep(middle, profile, smooth=True)))
    lift = ARROW_LIFT_M + crown(form, v) if form in PIPES else ARROW_LIFT_M
    if laid.link.kind in OPEN_KINDS:
        found.append(("flow", _strip(_lifted(laid.line, FLOW_LIFT_M))))
    found.append(("arrow", _arrows(laid, lift)))
    return [Solid(kind, link_id, mesh) for kind, mesh in found if mesh is not None and len(mesh.vertices)]


def ahead_at(node_id: str, layout: Layout) -> tuple[np.ndarray, LaidLink | None]:
    """The plan direction of flow at a node: that of the first link that runs into it, else of the first that
    leaves it, with the link; east and None for a node without one."""
    leaving = None
    for _id, laid in sorted(layout.links.items()):
        if len(laid.line) < 2:
            continue
        if laid.link.to_id == node_id:
            return _unit(laid.line[-1, :2] - laid.line[-2, :2]), laid
        if leaving is None and laid.link.from_id == node_id:
            leaving = laid
    if leaving is None:
        return np.array([1.0, 0.0]), None
    return _unit(leaving.line[1, :2] - leaving.line[0, :2]), leaving


def _unit(step: np.ndarray) -> np.ndarray:
    size = float(np.linalg.norm(step))
    return step / size if size > 0.0 else np.array([1.0, 0.0])


def _shaft(
    placed: PlacedNode, form: str, v: Mapping[str, float], ahead: np.ndarray
) -> list[tuple[str, Mesh]]:
    if placed.place is None or placed.invert is None or placed.top is None or placed.top <= placed.invert:
        return []
    width, length, is_round = shaft_plan(v)
    centre = np.array(placed.place)
    low = placed.invert - v["sump_m"] - v["base_m"]
    plan = _circle(centre, 0.5 * width) if is_round else _box(centre, ahead, length, width)
    lid = centre + 0.86 * (plan - centre)
    cover = _prism(lid, placed.top - v["cover_m"], placed.top + COVER_RISE_M, smooth=is_round)
    return [
        (form, _prism(plan, low, placed.top, smooth=is_round)),
        ("grating" if form == INLET else "cover", cover),
    ]


def _headwall(
    placed: PlacedNode, v: Mapping[str, float], ahead: np.ndarray, laid: LaidLink | None
) -> list[tuple[str, Mesh]]:
    """A headwall, its outer face at the node and its foot its own thickness below the invert."""
    if placed.place is None or placed.invert is None or HEADWALL[0] not in v:
        return []
    width, height, thick = (v[name] for name in HEADWALL)
    centre = np.array(placed.place)
    foot = placed.invert - thick
    found = [
        ("outfall", _prism(_box(centre - 0.5 * thick * ahead, ahead, thick, width), foot, foot + height))
    ]
    if laid is not None and laid.form in PIPES and laid.link.to_id and np.isfinite(laid.line[-1, 2]):
        radius = 0.5 * laid.values["inner_diameter_m"]
        turn = np.arange(PIPE_SIDES) * (2.0 * math.pi / PIPE_SIDES)
        left = np.array([-ahead[1], ahead[0], 0.0])
        face = np.array([*(centre + 0.01 * ahead), laid.line[-1, 2] + radius])
        ring = face + radius * (np.cos(turn)[:, None] * left + np.sin(turn)[:, None] * [0.0, 0.0, 1.0])
        fan = np.stack(
            [np.zeros(PIPE_SIDES - 2), np.arange(1, PIPE_SIDES - 1), np.arange(2, PIPE_SIDES)], axis=1
        ).astype(np.int64)
        normal = np.tile([ahead[0], ahead[1], 0.0], (PIPE_SIDES, 1))
        found.append(("bore", Mesh(ring, normal, fan.reshape(-1))))
    return found


def node_solids(
    node_id: str, placed: PlacedNode, form: str, values: Mapping[str, float], layout: Layout
) -> list[Solid]:
    """The solids of a node; none for a joint, and while its levels are not known."""
    if not form:
        return []
    ahead, laid = ahead_at(node_id, layout)
    found: list[tuple[str, Mesh]] = []
    if form in SHAFTS:
        found = _shaft(placed, form, values, ahead)
    elif form == OUTFALL:
        found = _headwall(placed, values, ahead, laid)
    elif form == SOAKAWAY and placed.place is not None and placed.invert is not None:
        plan = _box(np.array(placed.place), ahead, values["length_m"], values["width_m"])
        found = [(SOAKAWAY, _prism(plan, placed.invert - values["depth_m"], placed.invert))]
    return [Solid(kind, node_id, mesh) for kind, mesh in found if len(mesh.vertices)]


def solids(layout: Layout, forms: Forms, nodes: Sequence[str] | None = None) -> list[Solid]:
    """The solids of a network, its links first; `nodes` names the nodes to draw (all of them when None)."""
    out: list[Solid] = []
    for link_id, laid in layout.links.items():
        out.extend(link_solids(link_id, laid))
    for node_id in layout.nodes if nodes is None else nodes:
        form, values = forms.get(node_id, ("", {}))
        out.extend(node_solids(node_id, layout.nodes[node_id], form, values, layout))
    return out

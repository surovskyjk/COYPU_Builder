"""What a cross-section cuts of the drainage (T-330, contract 5), as closed rings `(y, H)` in the section's
plane, y left positive, back to front.

A link is cut where its plan line meets the section's line; one that lies in the section's plane over more
than `LENGTHWISE_M`, such as a pipe square under the track, is drawn lengthwise. A shaft, a soakaway or a
headwall is cut where the plane passes through it. The section's own ditches are lines of the section already.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.drainage.levels import Forms, LaidLink, Layout, PlacedNode
from coypu_design.drainage.mesh import ahead_at, channel_ring, cover_ring, ditch_profile, ditch_ring
from coypu_design.drainage.part import PIPES, SHAFTS, crown, outer_diameter, shaft_plan, underside
from coypu_design.drainage.schema import CHANNEL, DITCH, DRAIN, HEADWALL, INLET, OUTFALL, SOAKAWAY
from coypu_design.earthworks import section_line
from coypu_design.trenches import Ring, box_ring, circle_ring, crossings
from coypu_kernel.geometry.alignment import Alignment

REACH_M: Final = 60.0
"""A part farther than this from the axis is not in the section."""
IN_PLANE_M: Final = 0.5
LENGTHWISE_M: Final = 1.0
MATERIALS: Final[Mapping[str, str]] = {
    "ditch": "water",
    "lining": "concrete",
    "channel": "concrete",
    "cover": "concrete",
    "trench": "backfill",
    "filter": "gravel",
    "surround": "sand",
    "pipe": "pipe",
    "bore": "water",
    "shaft": "concrete",
    "soakaway": "gravel",
    "headwall": "concrete",
}


@dataclass(frozen=True)
class DrainagePart:
    """A closed ring of a node or a link cut by a section: `part` is a key of `MATERIALS`."""

    id: str
    part: str
    ring: Ring

    @property
    def material(self) -> str:
        return MATERIALS[self.part]


def _link_rings(laid: LaidLink, y: float, low: float, surface: float, sense: float) -> list[tuple[str, Ring]]:
    """The rings of a link cut square at the offset `y`, its invert at `low`."""
    v, form = laid.values, laid.form

    def placed(profile: list[tuple[float, float]]) -> Ring:
        return tuple((y + sense * x, low + z) for x, z in profile)

    if form == DITCH and laid.link.kind == DITCH:
        found = [("ditch", placed(ditch_profile(v)))]
        if v.get("lining_m", 0.0) > 0.0:
            found.append(("lining", placed(ditch_ring(v))))
        return found
    if form == CHANNEL:
        found = [("channel", placed(channel_ring(v)))]
        if v.get("cover_m", 0.0) > 0.0:
            found.append(("cover", placed(cover_ring(v))))
        return found
    if form not in PIPES:
        return []
    half, bed = 0.5 * v["trench_width_m"], low - underside(form, v)
    over = low + crown(form, v) + v["surround_m"]
    found = []
    if math.isfinite(surface) and surface > low + crown(form, v):
        found.append(("trench", box_ring(y - half, y + half, bed, surface)))
        over = min(over, surface)
        if form == DRAIN:
            over = max(over, surface - v.get("filter_top_m", 0.0))
    found.append(("filter" if form == DRAIN else "surround", box_ring(y - half, y + half, bed, over)))
    middle = low + 0.5 * v["inner_diameter_m"]
    found.append(("pipe", circle_ring(y, middle, 0.5 * outer_diameter(v))))
    found.append(("bore", circle_ring(y, middle, 0.5 * v["inner_diameter_m"])))
    return found


def _band(y: np.ndarray, low: np.ndarray, high: np.ndarray) -> Ring:
    """The ring between two lines over the same offsets."""
    under = [(float(a), float(b)) for a, b in zip(y, low, strict=True)]
    over = [(float(a), float(b)) for a, b in zip(y, high, strict=True)]
    return (*under, *reversed(over))


def _lengthwise(laid: LaidLink, y: np.ndarray, rows: slice) -> list[tuple[str, Ring]]:
    """The rings of a link that lies in the section's plane."""
    v, form = laid.values, laid.form
    y, line, surface = y[rows], laid.line[rows, 2], laid.surface[rows]
    if form not in PIPES:
        depth = v.get("depth_m", v.get("inner_depth_m", 0.0))
        part = "channel" if form == CHANNEL else "ditch"
        return [(part, _band(y, line, line + depth))] if depth > 0.0 else []
    found = []
    if np.isfinite(surface).all():
        found.append(
            ("trench", _band(y, line - underside(form, v), np.maximum(surface, line + crown(form, v))))
        )
    found.append(("pipe", _band(y, line - v["wall_m"], line + crown(form, v))))
    found.append(("bore", _band(y, line, line + v["inner_diameter_m"])))
    return found


def _node_rings(
    placed: PlacedNode, form: str, v: Mapping[str, float], y: float, far: float, turn: float
) -> list[tuple[str, Ring]]:
    """The rings of a node whose place is `far` before the plane at the offset `y`; `turn` is the angle of its
    flow to the section's direction."""
    if placed.invert is None:
        return []

    def across(length: float, width: float) -> float:
        """Half the width of a box, turned by `turn`, where the plane cuts it; 0 where it misses."""
        cos, sin = abs(math.cos(turn)), abs(math.sin(turn))
        if abs(far) > 0.5 * (length * cos + width * sin):
            return 0.0
        return 0.5 * min(width / max(cos, 1e-9), length / max(sin, 1e-9))

    if form in SHAFTS and placed.top is not None and placed.top > placed.invert:
        width, length, is_round = shaft_plan(v)
        half = math.sqrt(max((0.5 * width) ** 2 - far**2, 0.0)) if is_round else across(length, width)
        if half <= v["wall_m"]:
            return []
        floor, inner = placed.invert - v["sump_m"], half - v["wall_m"]
        lid = placed.top - v["cover_m"]
        found = [("shaft", box_ring(y - half, y + half, floor - v["base_m"], placed.top))]
        if lid > floor:
            found.append(("bore", box_ring(y - inner, y + inner, floor, lid)))
        if form == INLET or v["cover_m"] > 0.0:
            found.append(("cover", box_ring(y - inner, y + inner, max(lid, floor), placed.top)))
        return found
    if form == SOAKAWAY:
        half = across(v["length_m"], v["width_m"])
        low = placed.invert - v["depth_m"]
        return [("soakaway", box_ring(y - half, y + half, low, placed.invert))] if half > 0.0 else []
    if form == OUTFALL and HEADWALL[0] in v:
        width, height, thick = (v[name] for name in HEADWALL)
        half = across(thick, width)
        foot = placed.invert - thick
        return [("headwall", box_ring(y - half, y + half, foot, foot + height))] if half > 0.0 else []
    return []


def parts_at(layout: Layout, forms: Forms, alignment: Alignment, station: float) -> tuple[DrainagePart, ...]:
    """What the section of a design at `station` cuts of a network laid out."""
    e, n, ae, an, _level = (float(v[0]) for v in section_line(alignment, np.array([station])))
    centre, across, ahead = np.array([e, n]), np.array([ae, an]), np.array([an, -ae])
    out: list[DrainagePart] = []
    for link_id, laid in layout.links.items():
        if len(laid.line) < 2 or not laid.form or not np.isfinite(laid.line[:, 2]).all():
            continue
        rel = laid.line[:, :2] - centre
        far, side = rel @ ahead, rel @ across
        inside = np.flatnonzero((np.abs(far) <= IN_PLANE_M) & (np.abs(side) <= REACH_M))
        if len(inside) > 1 and np.ptp(side[inside]) > LENGTHWISE_M:
            rows = slice(int(inside[0]), int(inside[-1]) + 1)
            out.extend(DrainagePart(link_id, part, ring) for part, ring in _lengthwise(laid, side, rows))
            continue
        for k, t, y, sense in crossings(laid.line, centre, across, ahead):
            if abs(y) > REACH_M:
                continue
            low = float(laid.line[k, 2] + t * (laid.line[k + 1, 2] - laid.line[k, 2]))
            surface = float(laid.surface[k] + t * (laid.surface[k + 1] - laid.surface[k]))
            out.extend(DrainagePart(link_id, *held) for held in _link_rings(laid, y, low, surface, sense))
    for node_id, placed in layout.nodes.items():
        form, values = forms.get(node_id, ("", {}))
        if not form or placed.place is None:
            continue
        rel = np.array(placed.place) - centre
        far, y = float(rel @ ahead), float(rel @ across)
        if abs(y) > REACH_M or abs(far) > REACH_M:
            continue
        flow, _link = ahead_at(node_id, layout)
        turn = math.acos(min(max(float(flow @ ahead), -1.0), 1.0))
        out.extend(DrainagePart(node_id, *held) for held in _node_rings(placed, form, values, y, far, turn))
    return tuple(out)

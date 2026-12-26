"""The points near a cross-section, and the point under the pointer (T-314).

Both work on every point of the cloud, not only on those a view has loaded, and give coordinates in the
project's float64: a tile is read only when its bounds can hold an answer.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import numpy as np

from coypu_io_gis.pointcloud.store import TileStore

FRONT_SHARE = 0.01  # the points this share of the distance behind the nearest one belong to what it is on
FRONT_M = 0.05  # and at least this far behind it


@dataclass(frozen=True, eq=False)
class SectionPoints:
    """The points of a slab across the track, seen along it."""

    offset: np.ndarray  # f8 (n,): metres to the left
    height: np.ndarray  # f8 (n,): the project's heights
    along: np.ndarray  # f8 (n,): metres before (-) or after the section
    colour: np.ndarray  # u1 (n, 4): r, g, b, class
    intensity: np.ndarray  # u2 (n,)
    found: int  # the points in the slab, before any limit


def _spans(
    low: np.ndarray, high: np.ndarray, at: np.ndarray, axis: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """The least and the greatest coordinate along the unit vector `axis`, from `at`, of each box."""
    centre = (low + high) * 0.5 - at
    middle = centre @ axis
    reach = ((high - low) * 0.5) @ np.abs(axis)
    return middle - reach, middle + reach


def section_points(
    clouds: Iterable[tuple[TileStore, frozenset[int]]],
    at: Sequence[float],
    tangent: Sequence[float],
    *,
    half_width: float,
    distance: float,
    heights: tuple[float, float],
    limit: int,
) -> SectionPoints:
    """The points within `distance` of the upright plane through `at` (E, N) across `tangent` (a direction in
    plan), up to `half_width` to each side, with a height in `heights`. Each cloud comes with the classes to
    leave out. Over `limit` points, an even choice of them is returned, and `found` says how many there
    are."""
    t = np.array([tangent[0], tangent[1], 0.0], dtype=np.float64)
    t /= np.linalg.norm(t)
    left = np.array([-t[1], t[0], 0.0])
    origin = np.array([at[0], at[1], 0.0])
    parts: list[tuple[np.ndarray, ...]] = []
    for store, hidden in clouds:
        low, high = store.bounds()
        a0, a1 = _spans(low, high, origin, t)
        o0, o1 = _spans(low, high, origin, left)
        near = (a0 <= distance) & (a1 >= -distance) & (o0 <= half_width) & (o1 >= -half_width)
        near &= (low[:, 2] <= heights[1]) & (high[:, 2] >= heights[0])
        for index in np.flatnonzero(near):
            points = store.read(int(index))
            local = points.xyz - origin
            along, offset = local @ t, local @ left
            keep = (np.abs(along) <= distance) & (np.abs(offset) <= half_width)
            keep &= (points.xyz[:, 2] >= heights[0]) & (points.xyz[:, 2] <= heights[1])
            if hidden:
                keep &= ~np.isin(points.colour[:, 3], list(hidden))
            if keep.any():
                parts.append(
                    (
                        offset[keep],
                        points.xyz[keep, 2],
                        along[keep],
                        points.colour[keep],
                        points.intensity[keep],
                    )
                )
    if not parts:
        none = np.zeros(0)
        return SectionPoints(none, none, none, np.zeros((0, 4), np.uint8), np.zeros(0, np.uint16), 0)
    columns = [np.concatenate(column) for column in zip(*parts, strict=True)]
    found = len(columns[0])
    if found > limit:
        chosen = np.linspace(0, found - 1, limit).astype(np.int64)
        columns = [column[chosen] for column in columns]
    return SectionPoints(*columns, found)


@dataclass(frozen=True)
class PickedPoint:
    """The point a ray meets."""

    cloud: int  # the index of its cloud among those asked
    xyz: tuple[float, float, float]
    cls: int
    colour: tuple[int, int, int]
    intensity: int
    t: float  # metres along the ray


def pick_point(
    clouds: Sequence[tuple[TileStore, frozenset[int]]],
    origin: Sequence[float],
    direction: Sequence[float],
    *,
    aperture: float,
    reach: float,
) -> PickedPoint | None:
    """The point the ray meets: of the points within `aperture` (metres aside per metre along the ray) and
    `reach` metres, those of the nearest surface, and of these the one nearest to the ray. None when there is
    none. Coordinates are the project's (E, N, H)."""
    o = np.asarray(origin, dtype=np.float64)
    d = np.asarray(direction, dtype=np.float64)
    d = d / np.linalg.norm(d)
    tiles: list[tuple[float, int, int]] = []
    for which, (store, _hidden) in enumerate(clouds):
        low, high = store.bounds()
        centre = (low + high) * 0.5 - o
        radius = np.linalg.norm(high - low, axis=1) * 0.5
        t = centre @ d
        aside = np.linalg.norm(centre - t[:, None] * d, axis=1)
        far = np.minimum(t + radius, reach)
        for index in np.flatnonzero((far > 0.0) & (t - radius <= reach) & (aside <= radius + aperture * far)):
            tiles.append((max(0.0, float(t[index] - radius[index])), which, int(index)))
    tiles.sort()
    nearest = np.inf
    held: list[tuple[np.ndarray, np.ndarray, int, int, np.ndarray]] = []
    for entry, which, index in tiles:
        if entry > nearest + max(FRONT_M, FRONT_SHARE * nearest):
            break
        store, hidden = clouds[which]
        points = store.read(index)
        local = points.xyz - o
        t = local @ d
        square = np.einsum("ij,ij->i", local, local) - t * t
        keep = (t > 0.0) & (t <= reach) & (square <= (aperture * t) ** 2)
        if hidden:
            keep &= ~np.isin(points.colour[:, 3], list(hidden))
        chosen = np.flatnonzero(keep)
        if len(chosen):
            nearest = min(nearest, float(t[chosen].min()))
            held.append((t[chosen], square[chosen], which, index, chosen))
    best: tuple[float, float, int, int, int] | None = None
    limit = nearest + max(FRONT_M, FRONT_SHARE * nearest) if held else 0.0
    for t, square, which, index, chosen in held:
        angle = np.where(t <= limit, square / (t * t), np.inf)
        at = int(np.argmin(angle))
        if np.isfinite(angle[at]) and (best is None or angle[at] < best[0]):
            best = (float(angle[at]), float(t[at]), which, index, int(chosen[at]))
    if best is None:
        return None
    _angle, along, which, index, row = best
    points = clouds[which][0].read(index)
    e, n, h = (float(value) for value in points.xyz[row])
    r, g, b, cls = (int(value) for value in points.colour[row])
    return PickedPoint(which, (e, n, h), cls, (r, g, b), int(points.intensity[row]), along)

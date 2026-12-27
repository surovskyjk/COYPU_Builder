"""The distance of convex solids from a design's gauge outline, anywhere along the track (T-292).

`Solids` holds the solids the gauge check's rectangle test left (`BoxArrays.solid`), and works out all their
corners' track coordinates in one call of `lrs.frames`. From these it has each solid's `floor`: along any
direction across the track, the solid lies no nearer to a convex part of the outline than their extents along
that direction lie apart. The floor is lowered by `_bend`, what a track's curvature and cant can move a point
between two corners. A solid whose floor is the clearance is cut nowhere, and the search for the least
distance of one that is cut ends once it has come down to its floor.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Final

import numpy as np

from coypu_design.checks.objects import Planes, Projector, cut_solid
from coypu_design.checks.solids import refined
from coypu_kernel.lrs import frames

if TYPE_CHECKING:
    from coypu_design.checks.clearance import _Outline

CHECKPOINT_EVERY: Final = 256  # sections cut between two checks for a cancel
CORNER_INSET_M: Final = 1e-5  # a solid's end is cut this far inside it, where it still has a section
SAME_STATION_M: Final = 1e-4  # corners this close along the track are cut once
CORNER_STEPS: Final = 3
PROFILE_CURVATURE: Final = 1e-3  # 1/m: no vertical curve is sharper
DIRECTIONS: Final = 16


class Solids:
    """The distances of solids from the outline of one design. `floor[k]` is at most the least distance of
    solid `k`, and `stations(k)` are those of its corners."""

    def __init__(
        self,
        axis: Projector,
        outline: _Outline,
        clearance: float,
        solids: Sequence[np.ndarray],
        checkpoint: Callable[[], None],
    ) -> None:
        self.alignment = axis.alignment
        self.outline = outline
        self.clearance = clearance
        self.solids = solids
        self.checkpoint = checkpoint
        self.cut = 0
        corners = np.concatenate(solids)
        self._starts = np.cumsum([0, *(len(item) for item in solids)])
        s = axis.project(corners[:, :2])[0]
        for _step in range(CORNER_STEPS):  # a corner high above a graded track lies off its foot's plane
            fr = frames(self.alignment, s)
            s = np.clip(s + ((corners - fr.origin) * fr.tangent).sum(axis=1), axis.start, axis.end)
        fr = frames(self.alignment, s)
        rel = corners - fr.origin
        self._s = s
        self._yz = np.stack([(rel * fr.left).sum(axis=1), (rel * fr.up).sum(axis=1)], axis=1)
        self.floor = self._floors(np.abs(fr.curvature), fr.roll)

    def _over(self, values: np.ndarray, reduce: np.ufunc) -> np.ndarray:
        """`reduce` over the corners of each solid."""
        return reduce.reduceat(values, self._starts[:-1], axis=0)

    def _bend(self, kappa: np.ndarray, roll: np.ndarray) -> np.ndarray:
        """How far a point of each solid may lie from where its corners put it in the track's frame."""
        length = self._over(self._s, np.maximum) - self._over(self._s, np.minimum)
        turned = self._over(roll, np.maximum) - self._over(roll, np.minimum)
        reach = self._over(np.abs(self._yz).max(axis=1), np.maximum)
        return length * length / 8.0 * (kappa + PROFILE_CURVATURE) + reach * turned

    def _floors(self, kappa: np.ndarray, roll: np.ndarray) -> np.ndarray:
        kappa = self._over(kappa, np.maximum)
        widths = self.outline.widths(kappa)
        angles = 2.0 * np.pi * np.arange(DIRECTIONS) / DIRECTIONS
        floor = np.full(len(self.solids), np.inf)
        for part in self.outline.parts:
            points = self.outline.outline[part]
            edges = np.roll(points, -1, axis=0) - points
            sides = np.stack([edges[:, 1], -edges[:, 0]], axis=1)
            sides = sides / np.linalg.norm(sides, axis=1)[:, None]
            across = np.concatenate([sides, np.column_stack([np.cos(angles), np.sin(angles)])])
            nearest = self._over(self._yz @ across.T, np.minimum)
            grown = np.sign(points[:, 0])[:, None] * across[:, 0][None, :]
            reach = ((points @ across.T)[None] + widths[:, None, None] * grown[None]).max(axis=1)
            floor = np.minimum(floor, (nearest - reach).max(axis=1))
        return floor - self._bend(kappa, roll)

    def stations(self, k: int) -> np.ndarray:
        """The stations whose planes square to the track hold a solid's corners, each once, the first and the
        last a hair inside the solid."""
        s = np.sort(self._s[self._starts[k] : self._starts[k + 1]])
        s = s[np.concatenate([[True], np.diff(s) > SAME_STATION_M])]
        if len(s) > 1:
            s[0] += CORNER_INSET_M
            s[-1] -= CORNER_INSET_M
        return s

    def distances(self, k: int, planes: Planes, kappa: np.ndarray, at: np.ndarray) -> np.ndarray:
        """`_Outline.distances` of a solid's section at each plane of `at` (inf where the plane misses it)."""
        out = np.full((len(at), 1 + len(self.outline.parts)), np.inf)
        for i, station in enumerate(at):
            self.cut += 1
            if self.cut % CHECKPOINT_EVERY == 0:
                self.checkpoint()
            polygon = cut_solid(self.solids[k], planes, int(station))
            if polygon is not None:
                out[i] = self.outline.distances(polygon, float(kappa[station]))
        return out

    def _at(self, k: int, stations: np.ndarray) -> np.ndarray:
        fr = frames(self.alignment, stations)
        return self.distances(k, Planes.of_frames(fr), fr.curvature, np.arange(len(stations)))

    def between(self, k: int, stations: np.ndarray, values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The stations between the regular ones (`stations`, with their `values`) where a solid lies within
        the clearance, and its distance at each: at its corners, and where the distance is least."""
        own = self.stations(k)
        found = self._at(k, own)
        more = refined(
            np.concatenate([stations, own]),
            np.concatenate([values, found]),
            lambda s: self._at(k, np.array([s]))[0],
            self.clearance,
            float(self.floor[k]),
        )
        own = np.concatenate([own, [s for s, _value in more]])
        found = np.concatenate([found[:, 0], [value for _s, value in more]])
        keep = found < self.clearance
        return own[keep], found[keep]

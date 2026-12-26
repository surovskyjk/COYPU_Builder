"""The outlines of a region's ballast beds between a few evaluated sections (T-320).

A track mesh wants an outline at every ring, a metre or less apart, and an evaluated section costs far more
than its share of a mesh. From ring to ring the outline runs straight nearly everywhere: it bends only where
the track or its cant does, where a value along the track does, or where the other track does. So the sections
are evaluated at nodes, which all these places are, and `NODE_M` apart between them. A stretch whose own nodes
do not lie on one line gets nodes `FINE_M` apart, and what is still not straight there is evaluated ring by
ring. Both beds of a double track read the same nodes."""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import count
from threading import Lock
from typing import Final

import numpy as np

from coypu_design.quantities.measures_track import laid_slots
from coypu_design.sections.evaluate import CorridorDesign, Work, line_keys, place_sections, transition_at
from coypu_design.sections.schema import AreaDef
from coypu_design.sections.sweep import key_stations
from coypu_kernel.lrs import project_xy

NODE_M: Final = 10.0
FINE_M: Final = 1.0
STRAIGHT_M: Final = 3e-4
"""How far a node may lie off the line between its neighbours in a stretch that is read as straight."""
BLOCK_M: Final = 2000.0
"""How much of the track the sections are evaluated for at a time, when its first ring is asked for."""
STEP_M: Final = 1e-3
"""A value may jump at a key station; this far from it the section is that of its side."""
_SAME_M: Final = 1e-6

BALLAST: Final = "ballast"


@dataclass(frozen=True, eq=False)
class _Nodes:
    station: np.ndarray  # (n,) ascending
    shape: np.ndarray  # (n, 2k) the offsets, then the heights over the profile elevation; NaN where not laid
    laid: np.ndarray  # (n,) which points a row holds, one number per set of them
    straight: np.ndarray  # (n - 1,) whether the outlines between a node and the next one run straight


class BedShapes:
    """The outlines of the ballast areas of region `region` of a `bare` design: `areas` in the section's
    order, their points one after another."""

    def __init__(self, design: CorridorDesign, region: int) -> None:
        self.design = design
        self.region = region
        section = design.regions[region].section
        self.areas = tuple(area for area in section.areas if is_ballast(area))
        self._blocks: dict[int, _Nodes] = {}
        self._keys: np.ndarray | None = None
        self._feet: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        self._laid: dict[tuple, int] = {}
        self._numbers = count()
        self._lock = Lock()

    def columns(self, area: AreaDef) -> slice:
        first = 0
        for item in self.areas:
            if item is area or item == area:
                return slice(first, first + len(area.points))
            first += len(item.points)
        raise KeyError(area.code)

    def at(self, stations: np.ndarray, area: AreaDef) -> tuple[np.ndarray, np.ndarray]:
        """The offsets and the heights of the outline of `area` at `stations`, which lie in the region."""
        columns = self.columns(area)
        if line_keys(self.design):  # a line the points aim at may bend anywhere
            shape = self.evaluated(stations)[0]
        else:
            shape = np.empty((len(stations), 2 * self._size))
            held = self.design.regions[self.region]
            last = math.ceil((held.station_to - held.station_from) / BLOCK_M - _SAME_M) - 1
            blocks = ((stations - held.station_from) // BLOCK_M).astype(np.int64)
            blocks = np.minimum(blocks, max(last, 0))  # the region's end belongs to the block before it
            bent = np.zeros(len(stations), dtype=bool)
            for block in np.unique(blocks).tolist():
                rows = np.nonzero(blocks == block)[0]
                shape[rows], bent[rows] = _between(self._block(block), stations[rows])
            if bent.any():
                shape[bent] = self.evaluated(stations[bent])[0]
        level = self.design.alignment.vertical.elevation(stations)
        return shape[:, : self._size][:, columns], shape[:, self._size :][:, columns] + level[:, None]

    def evaluated(self, stations: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The `_Nodes.shape` and `laid` of the evaluated sections at `stations`."""
        held = self.design.regions[self.region]
        order = np.argsort(stations, kind="stable")
        at = stations[order]
        share = np.array([transition_at(held, float(s)) for s in at])
        placed = place_sections(self.design, Work(at, np.full(len(at), self.region), share))[2]
        offset, height = np.full((2, len(at), self._size), np.nan)
        laid = np.full(len(at), -1)
        for group in placed:
            rows = order[group.rows]
            found: list[list[int]] = []
            for area in self.areas:
                slots = laid_slots(group.code, group.missing, area.points, area.code)
                found.append(slots)
                if slots:  # an outline with points left out stands on its last one
                    slots = slots + [slots[-1]] * (len(area.points) - len(slots))
                    columns = np.arange(self._size)[self.columns(area)]
                    offset[np.ix_(rows, columns)] = group.points[:, slots, 0]
                    height[np.ix_(rows, columns)] = group.points[:, slots, 1]
            laid[rows] = self._laid.setdefault((group.code, repr(found)), next(self._numbers))
        height -= self.design.alignment.vertical.elevation(stations)[:, None]
        shape = np.concatenate([offset, height], axis=1)
        return shape, 2 * laid + np.isfinite(shape).all(axis=1)

    def feet(self, role: str, stations: np.ndarray, places: np.ndarray) -> np.ndarray:
        """The stations of the design beside `places`, which lie at `stations` of the track of `role`."""
        alignment = self.design.alignment
        with self._lock:
            held = self._feet.get(role)
            if held is None:
                held = self._feet[role] = self._feet_of(role)
        line = alignment.horizontal
        first, last = line.stations[0], line.station_end
        seed = np.interp(stations, *held)
        heading = line.heading(seed)
        ahead = np.column_stack([np.cos(heading), np.sin(heading)])
        gap = line.point(seed) - places
        slope = 1.0 + line.curvature(seed) * (gap[:, 1] * ahead[:, 0] - gap[:, 0] * ahead[:, 1])
        step = (gap * ahead).sum(axis=1) / np.where(np.abs(slope) < 1e-3, 1e-3, slope)
        found = np.clip(seed - step, first, last)
        far = np.nonzero(np.abs(step) > 0.05)[0]  # past the track's end, or not the track of `role`
        if len(far):
            found[far] = project_xy(alignment, places[far])[0]
        return found

    def _feet_of(self, role: str) -> tuple[np.ndarray, np.ndarray]:
        bound = self.design.regions[self.region].binding(role)
        line = self.design.targets[str(bound)].horizontal
        ends = np.append(line.stations, line.station_end)
        nodes = np.unique(np.concatenate([np.arange(ends[0], ends[-1], NODE_M), ends]))
        return nodes, project_xy(self.design.alignment, line.point(nodes))[0]

    @property
    def _size(self) -> int:
        return sum(len(area.points) for area in self.areas)

    def _key_stations(self) -> np.ndarray:
        """Where an outline may bend or jump: the sweep's key stations, and those of the other tracks."""
        alignment = self.design.alignment
        found = [key_stations(self.design)]
        for target in self.design.targets.values():
            line = target.horizontal
            own = [line.stations, [line.station_end], target.vertical.key_stations()]
            at = np.concatenate([*own, target.cant.key_stations()])
            at = np.unique(np.clip(at, line.stations[0], line.station_end))
            found.append(project_xy(alignment, line.point(at))[0])
        return np.unique(np.concatenate(found))

    def _block(self, block: int) -> _Nodes:
        with self._lock:
            held = self._blocks.get(block)
            if held is None:
                if self._keys is None:
                    self._keys = self._key_stations()
                held = self._blocks[block] = self._read(block, self._keys)
            return held

    def _read(self, block: int, keys: np.ndarray) -> _Nodes:
        region = self.design.regions[self.region]
        a = region.station_from + block * BLOCK_M
        b = min(a + BLOCK_M, region.station_to)
        ends = np.concatenate([[a], keys[(keys > a + _SAME_M) & (keys < b - _SAME_M)], [b]])
        ends = ends[np.append(True, np.diff(ends) > _SAME_M)]
        station = _divided(ends, NODE_M)
        shape, laid = self.evaluated(station)
        fixed = np.isin(station, ends)
        bent = _bent(station, shape, laid, fixed)
        if not bent.any():
            return _Nodes(station, shape, laid, np.ones(len(station) - 1, dtype=bool))
        more = []
        for i in np.nonzero(bent)[0].tolist():
            lo, hi = station[i], station[i + 1]
            inside = [lo + STEP_M] if fixed[i] else [lo]
            inside.append(hi - STEP_M if fixed[i + 1] else hi)
            if inside[1] - inside[0] > STEP_M:
                more.append(_divided(np.array(inside), FINE_M))
        new = np.setdiff1d(np.concatenate([*more, []]), station)
        new_shape, new_laid = self.evaluated(new)
        joined = np.concatenate([station, new])
        order = np.argsort(joined, kind="stable")
        fine = np.concatenate([np.zeros(len(station), dtype=bool), np.ones(len(new), dtype=bool)])[order]
        station = joined[order]
        shape, laid = np.concatenate([shape, new_shape])[order], np.concatenate([laid, new_laid])[order]
        # beside a key station the value may jump: the nodes there bound the jump and are not looked at
        beside = np.zeros(len(station), dtype=bool)
        close = np.diff(station) <= 1.5 * STEP_M
        beside[1:] |= close
        beside[:-1] |= close
        bent = _bent(station, shape, laid, ~fine | beside)
        bent |= close & (_apart(shape, laid) > STRAIGHT_M)
        return _Nodes(station, shape, laid, ~bent)


def is_ballast(area: AreaDef) -> bool:
    return area.code.split("_", 1)[0] == BALLAST


def _divided(ends: np.ndarray, step: float) -> np.ndarray:
    """`ends` with every stretch between two of them divided evenly, at least in two, no part over `step`."""
    parts = [
        np.linspace(a, b, max(2, math.ceil((b - a) / step - 1e-9)) + 1)[:-1]
        for a, b in zip(ends[:-1].tolist(), ends[1:].tolist(), strict=True)
    ]
    return np.concatenate([*parts, ends[-1:]])


def _apart(shape: np.ndarray, laid: np.ndarray) -> np.ndarray:
    """(n - 1,) the most a point moves from a row to the next, infinite where they hold other points."""
    return np.where(laid[1:] == laid[:-1], _largest(shape[1:] - shape[:-1]), np.inf)


def _bent(station: np.ndarray, shape: np.ndarray, laid: np.ndarray, ends: np.ndarray) -> np.ndarray:
    """(n - 1,) whether the outlines between a node and the next do not run straight, as a node of the two
    that is none of the `ends` shows: it lies off the line between its neighbours."""
    off = np.zeros(len(station))
    share = ((station[1:-1] - station[:-2]) / (station[2:] - station[:-2]))[:, None]
    middle = shape[:-2] + share * (shape[2:] - shape[:-2])
    off[1:-1] = _largest(shape[1:-1] - middle)
    off[ends] = 0.0
    changes = laid[1:] != laid[:-1]
    bent = (off[1:] > STRAIGHT_M) | (off[:-1] > STRAIGHT_M)
    return bent | changes


def _largest(moved: np.ndarray) -> np.ndarray:
    """(n,) the largest number of each row, less the points that are not there."""
    size = np.abs(moved)
    return np.where(np.isfinite(size), size, 0.0).max(axis=1, initial=0.0)


def _between(nodes: _Nodes, stations: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The shapes at `stations`, and which of them lie where the nodes do not run straight."""
    after = np.clip(np.searchsorted(nodes.station, stations, side="right"), 1, len(nodes.station) - 1)
    lo, hi = nodes.station[after - 1], nodes.station[after]
    share = (stations - lo) / (hi - lo)
    on = np.where(share <= 0.0, after - 1, np.where(share >= 1.0, after, -1))
    shape = nodes.shape[after - 1] + share[:, None] * (nodes.shape[after] - nodes.shape[after - 1])
    exact = on >= 0
    shape[exact] = nodes.shape[on[exact]]
    return shape, ~exact & ~nodes.straight[after - 1]


_SHAPES_LOCK: Final = Lock()


def shapes_of(design: CorridorDesign, region: int) -> BedShapes:
    """The shapes of a region of a `bare` design, one for all the designs of the same regions and tracks; for
    those that aim at lines, one for each design."""
    kept = vars(design) if line_keys(design) else vars(design.kept)
    with _SHAPES_LOCK:
        held = kept.setdefault("bed_shapes", {})
        if region not in held:
            held[region] = BedShapes(design if line_keys(design) else design.kept.design, region)
        return held[region]

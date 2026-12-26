"""The space the sleepers take in a ballast bed (T-322).

A sleeper is the body the app draws: its type's shape, at the section's sizes, on the track plane of the track
it carries. Only the part of it inside the bed's outline counts, so a sleeper that stands out of the bed, or
past its end, takes less than its whole volume.

The drawn body is coarser than a real sleeper: a concrete one is drawn at its full height between the rail
seats, where a real one is waisted. So its volume is, in this order (`_volume`):
- `sleeper_volume`, in cubic metres, where the section gives it;
- its mass, the section's `sleeper_mass`, over the density of its material, for a concrete or a steel
  sleeper. Steel is a thin shell that the ballast fills, so only the steel itself is taken off;
- the drawn body's.
The part of it inside the bed is the same share of that volume as of the drawn body's.

The shapes are those of the client's `sleeper_meshes.gd`, with no fastening: the steel trough is drawn as its
outside, and the steel Y as two beams.

Where a sleeper's size, mass or volume, or the spacing, changes along the track (T-320), each section has its
own (`VaryingSpace`).

A body is cut across the track into slices. In a slice its sides are straight from the foot to the top, so
the part of it between two heights is known exactly, and the bed's outline gives the heights."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Final

import numpy as np

from coypu_design.quantities.rules import FROM_DRAWN, FROM_MASS, FROM_SECTION
from coypu_design.sections.evaluate import CorridorDesign, CrossSection, role_targets
from coypu_design.sections.schema import SLEEPER_VOLUME
from coypu_design.track.types import SIZE_PARAMETERS, TrackRange

SLEEPER_MASS: Final = "sleeper_mass"
"""A section's mass of one sleeper (kg)."""
CONCRETE_KG_M3: Final = 2450.0
"""Concrete with its reinforcement."""
STEEL_KG_M3: Final = 7850.0
SPACING: Final = "sleeper_spacing"
DENSITIES: Final[Mapping[str, float]] = {
    "concrete_mono": CONCRETE_KG_M3,
    "concrete_twin": CONCRETE_KG_M3,
    "slab_block": CONCRETE_KG_M3,
    "steel_trough": STEEL_KG_M3,
    "steel_y": STEEL_KG_M3,
}
"""The density of each sleeper type's material. A timber has none here: it varies with the wood."""
SLICE_M: Final = 0.02
"""No slice of a body is wider."""
VARYING: Final = (*SIZE_PARAMETERS, SLEEPER_MASS, SLEEPER_VOLUME)
"""The numbers a sleeper's space reads that may change along the track. The types may not."""
SIZE_STEP_M: Final = 1e-4
"""A size that changes along the track is taken to the nearest step, so a long table needs few bodies."""
OUTLINE_DECIMALS: Final = 9
"""An outline's corners are taken to so many decimals of a metre."""
LIFT_M: Final = 0.006
_MIDDLE_M: Final = 0.008
_SHOULDER_M: Final = 0.022
_SEAT_LEAN: Final = 40.0
_SEAT_HALF_M: Final = 0.19
_MAIN: Final = 4
_TARGET: Final = 8
_TARGET_COLUMNS: Final = 5

Node = tuple[float, float, float, float]
"""A cut of a body: its place across the track, its top's height above the rail seat, and the half widths of
its foot and of its top along the track."""


@dataclass(frozen=True, eq=False)
class Slices:
    """A body cut across the track, (m,) each: the middle of a slice, its width, its foot's and its top's
    height above the rail seat, and the half widths there along the track."""

    x: np.ndarray
    width: np.ndarray
    foot: np.ndarray
    top: np.ndarray
    foot_half: np.ndarray
    top_half: np.ndarray

    def between(self, low: np.ndarray, high: np.ndarray) -> np.ndarray:
        """The volume of each slice between two heights, (..., m)."""
        a, b = np.maximum(low, self.foot), np.minimum(high, self.top)
        rise = np.where(self.top > self.foot, self.top - self.foot, 1.0)
        middle = self.foot_half + (self.top_half - self.foot_half) * ((a + b) / 2.0 - self.foot) / rise
        return np.where(b > a, 2.0 * middle * (b - a) * self.width, 0.0)

    @property
    def volume(self) -> float:
        return float(self.between(np.full(len(self.x), -np.inf), np.full(len(self.x), np.inf)).sum())


def body(track: TrackRange, rail_centre: float) -> Slices:
    """The drawn sleeper of a track range, with its rails' centres `rail_centre` from the axis."""
    return _body(
        track.sleeper_type,
        track.sleeper_length_m,
        track.sleeper_width_m,
        track.sleeper_height_m,
        rail_centre,
    )


@lru_cache(maxsize=64)
def _body(kind: str, length: float, width: float, height: float, seat_at: float) -> Slices:
    end, foot = length / 2.0, width / 2.0
    parts: list[tuple[float, list[Node]]] = []  # each with the height of its foot
    if kind == "concrete_mono":
        seat = min(seat_at, end - 0.15)
        outer, inner = min(seat + _SEAT_HALF_M, end - 0.05), seat - _SEAT_HALF_M
        top = 0.36 * width
        half = [
            (max(inner - 0.2, 0.05), _MIDDLE_M, foot, 0.29 * width),
            (inner - 0.05, _SHOULDER_M, foot, top),
            (inner, (inner - seat) / _SEAT_LEAN, foot, top),
            (outer, (outer - seat) / _SEAT_LEAN, foot, top),
            (min(outer + 0.05, end - 0.01), _SHOULDER_M, foot, top),
            (end, _MIDDLE_M, foot, top),
        ]
        parts.append((-height, _both(half)))
    elif kind == "concrete_twin":
        half_m = max(end - seat_at, 0.12)
        parts.extend(_blocks(seat_at, half_m, foot, height, (0.03, 0.03)))
        bar = seat_at - half_m
        if bar > 0.0:
            parts.append((-0.07, [(x, LIFT_M + 0.004, 0.03, 0.026) for x in (-bar, bar)]))
    elif kind == "slab_block":
        half_m = min(end, 2.0 * seat_at - 0.05) - seat_at
        parts.extend(_blocks(seat_at, half_m, foot, height, (0.03, 0.02)))
    elif kind == "steel_trough":
        half = [(end - 0.1, LIFT_M, foot, 0.3 * width), (end, -0.7 * height, foot, 0.42 * width)]
        parts.append((-height, _both(half)))
    elif kind == "steel_y":
        parts.append((-height, [(x, LIFT_M, 0.14, 0.14) for x in (-end, end)]))  # two beams, each 0.14 wide
    else:
        parts.append((-height, [(x, LIFT_M, foot, foot - 0.006) for x in (-end, end)]))
    cut = [_sliced(bottom, nodes) for bottom, nodes in parts]
    return Slices(*(np.concatenate(columns) for columns in zip(*cut, strict=True)))


def _both(half: Sequence[Node]) -> list[Node]:
    return [(-x, *rest) for x, *rest in reversed(half)] + list(half)  # type: ignore[misc]


def _blocks(
    seat: float, half: float, foot: float, height: float, taper: tuple[float, float]
) -> list[tuple[float, list[Node]]]:
    """Two blocks whose tops are drawn in by `taper`, across the track and along it."""
    found = []
    for middle in (-seat, seat):
        a, b = middle - half, middle + half
        nodes = [
            (a, -height, foot, foot),
            (a + taper[0], LIFT_M, foot, foot - taper[1]),
            (b - taper[0], LIFT_M, foot, foot - taper[1]),
            (b, -height, foot, foot),
        ]
        found.append((-height, nodes))
    return found


def _sliced(bottom: float, nodes: Sequence[Node]) -> tuple[np.ndarray, ...]:
    x = np.array([node[0] for node in nodes])
    edges = [x[:1]]
    for a, b in zip(x[:-1], x[1:], strict=True):
        edges.append(np.linspace(a, b, max(2, math.ceil((b - a) / SLICE_M) + 1))[1:])
    cut = np.concatenate(edges)
    middle = (cut[:-1] + cut[1:]) / 2.0
    top, foot_half, top_half = (np.interp(middle, x, [node[k] for node in nodes]) for k in (1, 2, 3))
    return middle, np.diff(cut), np.full(len(middle), bottom), top, foot_half, top_half


@dataclass(frozen=True)
class SleeperSpace:
    """What the sleepers of one region take of its beds: the space per metre of the section's axis at each of
    its sections, and whose volume it is (`FROM_SECTION`, `FROM_MASS` or `FROM_DRAWN`)."""

    slices: Slices
    spacing_m: float
    factor: float  # the sleeper's volume over the drawn body's
    source: str
    seat_depth_m: float
    frames: tuple[np.ndarray, ...]  # per track, (n, 3): the offset, the height and the roll of its plane

    def of_bed(self, x: np.ndarray, y: np.ndarray, rows: np.ndarray) -> np.ndarray:
        """(m,) the space taken of the beds whose outlines have the corners `x`, `y` (m, k), at the sections
        `rows`, in cubic metres per metre."""
        out = np.zeros(len(rows))
        for frame in self.frames:
            where = frame[rows]
            cos, sin = np.cos(where[:, 2])[:, None], np.sin(where[:, 2])[:, None]
            dx, dy = x - where[:, :1], y - where[:, 1:2]
            u, v = dx * cos + dy * sin, dy * cos - dx * sin + self.seat_depth_m
            out += np.where(
                np.isfinite(where).all(axis=1), self._once(np.nan_to_num(u), np.nan_to_num(v)), 0.0
            )
        return out * self.factor / self.spacing_m

    def _once(self, u: np.ndarray, v: np.ndarray) -> np.ndarray:
        """`_inside` of each outline, to a nanometre. Most sections of a track repeat their bed, and one that
        is repeated is measured once."""
        corners = np.round(np.concatenate([u, v], axis=1), OUTLINE_DECIMALS)
        distinct, row = np.unique(corners, axis=0, return_inverse=True)
        k = u.shape[1]
        return self._inside(distinct[:, :k], distinct[:, k:])[row.reshape(-1)]

    def _inside(self, u: np.ndarray, v: np.ndarray) -> np.ndarray:
        """(m,) the drawn volume inside each outline: a slice crosses an outline at an even number of
        heights, and lies inside it between each two."""
        x = self.slices.x[None, None, :]
        u1, v1 = np.roll(u, -1, axis=1)[:, :, None], np.roll(v, -1, axis=1)[:, :, None]
        u0, v0 = u[:, :, None], v[:, :, None]
        crosses = (u0 <= x) != (u1 <= x)
        run = np.where(crosses, u1 - u0, 1.0)
        at = v0 + (v1 - v0) * (x - u0) / run
        if crosses.sum(axis=1).max() <= 2:  # as every bed that is drawn: no sort is needed
            low = np.where(crosses, at, np.inf).min(axis=1)
            high = np.where(crosses, at, -np.inf).max(axis=1)
            held = np.isfinite(low)
            inside = self.slices.between(np.where(held, low, 0.0), np.where(held, high, 0.0))
            return inside.sum(axis=1)
        at = np.where(crosses, at, np.inf)
        at.sort(axis=1)
        total = np.zeros(len(u))
        for k in range(0, at.shape[1] - 1, 2):
            low, high = at[:, k], at[:, k + 1]
            known = np.isfinite(high)
            if not known.any():
                break
            held = self.slices.between(np.where(known, low, 0.0), np.where(known, high, 0.0))
            total += held.sum(axis=1)
        return total


@dataclass(frozen=True, eq=False)
class VaryingSpace:
    """What the sleepers of one region take where they change along it (T-320): `parts` hold the space of each
    body with one sleeper to a metre, `part` the one of each section, and `per_metre` what a part counts
    there: the sleepers to a metre, times the volume of one where that is given."""

    parts: tuple[SleeperSpace, ...]
    part: np.ndarray  # (n,)
    per_metre: np.ndarray  # (n,)
    source: str

    def of_bed(self, x: np.ndarray, y: np.ndarray, rows: np.ndarray) -> np.ndarray:
        """As `SleeperSpace.of_bed`."""
        out = np.zeros(len(rows))
        held = self.part[rows]
        for index in np.unique(held):
            at = held == index
            out[at] = self.parts[index].of_bed(x[at], y[at], rows[at])
        return out * self.per_metre[rows]


def _volume(kind: str, parameters: Mapping[str, float]) -> tuple[float | None, str]:
    """The volume of a section's sleeper (m³) and whose it is; None for the drawn body's."""
    given, mass = parameters.get(SLEEPER_VOLUME), parameters.get(SLEEPER_MASS)
    if given is not None and given > 0.0:
        return float(given), FROM_SECTION
    if mass is not None and mass > 0.0 and kind in DENSITIES:
        return float(mass) / DENSITIES[kind], FROM_MASS
    return None, FROM_DRAWN


def sleeper_space(
    design: CorridorDesign,
    members: Sequence[CrossSection],
    bindings: Mapping[str, str],
    tracks: Sequence[str | None],
    form: TrackRange,
    parameters: Mapping[str, float],
) -> SleeperSpace | None:
    """What the sleepers of a region take, with its sections `members`, the `tracks` it lays (the roles of its
    bindings, None for its own) and their `form`; None for a track with no sleepers."""
    if not form.has_sleepers:
        return None
    rail_centre = (design.alignment.cant.gauge_mm / 1000.0 + form.rail_head_width_m) / 2.0
    slices = body(form, rail_centre)
    volume, source = _volume(form.sleeper_type, parameters)
    order = role_targets(design)
    prints = np.stack([section.frame for section in members])
    frames = []
    for role in tracks:
        first = _MAIN
        if role is not None:
            first = _TARGET + _TARGET_COLUMNS * order.index(bindings[role])
        frames.append(prints[:, [first, first + 1, first + 3]])
    return SleeperSpace(
        slices=slices,
        spacing_m=form.spacing_m,
        factor=1.0 if volume is None else volume / slices.volume,
        source=source,
        seat_depth_m=form.seat_depth_m,
        frames=tuple(frames),
    )


def space_along(
    space_of: Callable[[Mapping[str, float]], SleeperSpace | None],
    form_of: Callable[[Mapping[str, float]], TrackRange],
    members: Sequence[CrossSection],
    parameters: Mapping[str, float],
) -> SleeperSpace | VaryingSpace | None:
    """What the sleepers of a region take, with the values each of its sections `members` has of the numbers
    that may change along it. `parameters` are the region's own: they give the types, and all the values in a
    transition from the section before. `space_of` and `form_of` give the space and the form of a set of
    parameters."""
    whole = space_of(parameters)
    names = [name for name in VARYING if name in parameters]
    if whole is None or not names:
        return whole
    plain = [parameters[name] for name in names]
    held = np.array(
        [
            [item.parameters.get(name, own) for name, own in zip(names, plain, strict=True)]
            if item.transition >= 1.0
            else plain
            for item in members
        ],
        dtype=np.float64,
    )
    if (held == np.array(plain)).all():
        return whole
    sizes = [k for k, name in enumerate(names) if name in SIZE_PARAMETERS and name != SPACING]
    held[:, sizes] = np.round(held[:, sizes] / SIZE_STEP_M) * SIZE_STEP_M
    rows, row = np.unique(held, axis=0, return_inverse=True)
    parts: dict[tuple[float, ...], tuple[int, SleeperSpace]] = {}
    part, per_metre = np.zeros(len(rows), dtype=np.intp), np.zeros(len(rows))
    for k, values in enumerate(rows.tolist()):
        given = {**parameters, **dict(zip(names, values, strict=True))}
        key = tuple(values[j] for j in sizes)
        if key not in parts:
            found = space_of(given)
            assert found is not None  # the types, which say whether there are sleepers, are the region's
            parts[key] = len(parts), replace(found, spacing_m=1.0, factor=1.0)
        part[k], one = parts[key]
        form = form_of(given)
        volume, _source = _volume(form.sleeper_type, given)
        per_metre[k] = (1.0 if volume is None else volume / one.slices.volume) / form.spacing_m
    row = row.reshape(-1)
    return VaryingSpace(
        tuple(space for _index, space in parts.values()), part[row], per_metre[row], whole.source
    )

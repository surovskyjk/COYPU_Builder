"""The building rules of the ballast bed (T-285), read from the sections of a design's current corridor build:
the depth under the sleeper and the width of the crown. Each limit is `optional`; a design with no build is
reported as the other corridor checks report it (`earthworks._built`), and only where the pack gives a limit.

A section says where its bed lies by its point codes: `rail_head`, `sleeper_bottom` and `ballast_shoulder`
(also `..._l` and `..._r`), each with `_2` for a second track, and the links coded `formation`. Everything is
measured in the track's own plane, through the two rail heads, and the crown beyond the sleepers along itself
(T-320), so cant changes no value.

- **Depth.** Under each rail, from the sleeper's underside to the formation, square to the track plane; the
  value is the lesser of the two rails'. The limit is `ballast.concrete.min_depth` where the section's
  `sleeper_type` is one of `CONCRETE_TYPES`, else `ballast.timber.min_depth`. Without a type the sleeper is
  concrete when its `sleeper_mass` is at least `CONCRETE_KG`: a section that names neither is held to the
  milder of the two limits.
- **Crown.** The width between the two shoulders. A section with a shoulder on one side only (a double track,
  a track beside a platform) is measured from the axis to that shoulder, twice over.

A section without these points, one with no ground and one inside a structure have no bed to check, and break
a run. A run of sections below a limit is one issue, valued at the least of them.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Final

import numpy as np

from coypu_design.checks.clearance import band_speed
from coypu_design.checks.earthworks import FAMILY, FORMATION_CODES, _built
from coypu_design.checks.issues import Issue
from coypu_design.checks.platforms import runs
from coypu_design.checks.registry import Check, Context, register
from coypu_design.earthworks import FLAG_STRUCTURE
from coypu_design.sections.evaluate import CrossSection
from coypu_design.track.types import NONE, SLEEPER_TYPE, type_name

DEPTH_CHECK: Final = "ballast.depth"
CROWN_CHECK: Final = "ballast.crown"
CONCRETE_LIMIT: Final = "ballast.concrete.min_depth"
TIMBER_LIMIT: Final = "ballast.timber.min_depth"
CROWN_LIMIT: Final = "ballast.min_crown"
SLEEPER_MASS: Final = "sleeper_mass"
CONCRETE_KG: Final = 200.0
CONCRETE_TYPES: Final = frozenset({"concrete_mono", "concrete_twin", "slab_block"})
TOLERANCE_M: Final = 5e-4
TRACKS: Final = ("", "_2")
RAIL: Final = "rail_head"
SLEEPER: Final = "sleeper_bottom"
SHOULDER: Final = "ballast_shoulder"


class _Bed:
    """One track of a section in its own plane: `t` across from the axis, `n` up from the top of rail."""

    def __init__(self, section: CrossSection, track: str) -> None:
        self.section = section
        self.track = track
        self.points = np.column_stack([section.offset, section.height])
        rails = self.points[self._named(RAIL)]
        self.ok = len(rails) == 2
        if not self.ok:
            return
        rails = rails[np.argsort(rails[:, 0])]
        span = rails[1] - rails[0]
        self.half_gauge = float(np.linalg.norm(span)) / 2.0
        self.across = span / np.linalg.norm(span)
        self.up = np.array([-self.across[1], self.across[0]])
        self.centre = rails.mean(axis=0)

    def _named(self, code: str) -> np.ndarray:
        names = {code + self.track, f"{code}_l{self.track}", f"{code}_r{self.track}"}
        return np.array([i for i, found in enumerate(self.section.code) if found in names], dtype=np.int64)

    def at(self, index: np.ndarray) -> np.ndarray:
        rel = self.points[index] - self.centre
        return np.column_stack([rel @ self.across, rel @ self.up])

    def depth(self) -> float:
        """The least ballast under the two rails; NaN where the section does not give it."""
        sleeper = self.at(self._named(SLEEPER))
        links = [
            link
            for link, code in zip(self.section.links, self.section.link_code, strict=True)
            if code in FORMATION_CODES
        ]
        if len(sleeper) == 0 or not links:
            return np.nan
        sleeper = sleeper[np.argsort(sleeper[:, 0])]
        ends = self.at(np.asarray(links, dtype=np.int64).ravel()).reshape(-1, 2, 2)
        found: list[float] = []
        for t in (-self.half_gauge, self.half_gauge):
            under = float(np.interp(t, sleeper[:, 0], sleeper[:, 1]))
            levels = [_level_at(a, b, t) for a, b in ends]
            levels = [level for level in levels if level is not None]
            if levels:
                found.append(under - max(levels))
        return min(found) if found else np.nan

    def _reach(self, index: int) -> float:
        """How far out a shoulder lies, signed, along the crown: a crown that lies level beside a canted
        track, or rises to its edge (T-320), leaves the track's plane at the point before."""
        own = self.at(np.array([index]))[0]
        for link in self.section.links:
            if index in link:
                other = self.at(np.array([link[0] if link[1] == index else link[1]]))[0]
                if abs(other[0]) < abs(own[0]):
                    return float(other[0] + np.sign(own[0]) * np.linalg.norm(own - other))
        return float(own[0])

    def crown(self) -> float:
        """The crown's width; NaN where the section has no shoulder."""
        shoulders = np.array([self._reach(index) for index in self._named(SHOULDER)])
        if len(shoulders) == 0:
            return np.nan
        if shoulders.min() < 0.0 < shoulders.max():
            return float(shoulders.max() - shoulders.min())
        return 2.0 * float(np.abs(shoulders).max())


def _level_at(a: np.ndarray, b: np.ndarray, t: float) -> float | None:
    lo, hi = (a, b) if a[0] <= b[0] else (b, a)
    if not lo[0] <= t <= hi[0] or hi[0] - lo[0] <= 0.0:
        return None
    return float(lo[1] + (hi[1] - lo[1]) * (t - lo[0]) / (hi[0] - lo[0]))


def _measured(section: CrossSection, measure: Callable[[_Bed], float]) -> float:
    if section.flags & FLAG_STRUCTURE:
        return np.nan
    values = [measure(bed) for track in TRACKS for bed in (_Bed(section, track),) if bed.ok]
    values = [value for value in values if not np.isnan(value)]
    return min(values) if values else np.nan


def _depth_limit(section: CrossSection) -> str:
    named = type_name(SLEEPER_TYPE, section.parameters.get(SLEEPER_TYPE, 0.0))
    if named is None or named == NONE:
        concrete = float(section.parameters.get(SLEEPER_MASS, 0.0)) >= CONCRETE_KG
    else:
        concrete = named in CONCRETE_TYPES
    return CONCRETE_LIMIT if concrete else TIMBER_LIMIT


def _bed(
    ctx: Context,
    design_id: str,
    check: str,
    names: tuple[str, ...],
    name_of: Callable[[CrossSection], str],
    measure: Callable[[_Bed], float],
) -> Iterator[Issue]:
    mode, speed = ctx.view.mode(design_id), band_speed(ctx, design_id)
    limits = {name: ctx.given(name, mode, speed) for name in names}
    if all(value is None for value in limits.values()):
        return
    corridor = _built(ctx, check, design_id)
    if corridor is None:
        return
    stations = np.asarray(corridor.stations)
    chosen = [name_of(section) for section in corridor.sections]
    values = np.array([_measured(section, measure) for section in corridor.sections], dtype=np.float64)
    for name, limit in limits.items():
        if limit is None:
            continue
        own = np.array([item == name for item in chosen], dtype=bool)
        rule = ctx.rule(name, mode, speed)
        known = np.flatnonzero(own & ~np.isnan(values))
        if known.size:
            near = known[int(np.argmin(values[known]))]
            place = {"design": design_id, "s_from": stations[near]}
            ctx.measured(check, rule, values[near], limit, least=True, unit="m", **place)
        with np.errstate(invalid="ignore"):
            below = (values < limit - TOLERANCE_M) & own
        for first, last in runs(below):
            worst = first + int(np.argmin(values[first : last + 1]))
            yield Issue.make(
                check,
                FAMILY,
                objects=(design_id,),
                s_from=float(stations[first]),
                s_to=float(stations[last]),
                value=float(values[worst]),
                limit=limit,
                unit="m",
                args={"design": design_id, "at": float(stations[worst])},
                rule=rule,
            )


def _depth(ctx: Context, design_id: str) -> Iterator[Issue]:
    names = (CONCRETE_LIMIT, TIMBER_LIMIT)
    yield from _bed(ctx, design_id, DEPTH_CHECK, names, _depth_limit, _Bed.depth)


def _crown(ctx: Context, design_id: str) -> Iterator[Issue]:
    yield from _bed(ctx, design_id, CROWN_CHECK, (CROWN_LIMIT,), lambda _section: CROWN_LIMIT, _Bed.crown)


_READS: Final = frozenset({"alignment_design", "corridor"})
DEPTH = register(
    Check(DEPTH_CHECK, FAMILY, _READS, (CONCRETE_LIMIT, TIMBER_LIMIT), False, _depth, optional=True)
)
CROWN = register(Check(CROWN_CHECK, FAMILY, _READS, (CROWN_LIMIT,), False, _crown, optional=True))

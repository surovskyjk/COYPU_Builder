"""Quantity records (ADR 0027 §1, T-211 contract 1): one record per measured quantity, and a run's result.

A record is the one source the report, the estimate and the IFC quantity sets read. `value` is float64 in SI
units. `track_id`, `s_from` and `s_to` are set for a quantity along a track (a point quantity has
`s_from == s_to`); otherwise they are None. `facts` holds the match facts of T-210, so that a price item
matches without a second lookup.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Final

import numpy as np

COUNT: Final = "count"
DIMENSIONS: Final = ("length", "area", "volume", "mass", COUNT)
"""The dimensions a record may have (ADR 0027 §1): a count is dimensionless."""
_COUNT_TOL: Final = 1e-3


def whole_count(value: float) -> float:
    """A number of things that a length gives, as whole things: a part of one is one more (T-303). A length a
    hair past a whole number of them needs no other one: up to a thousandth of a thing is not counted."""
    return float(math.ceil(value - _COUNT_TOL)) if math.isfinite(value) else value


@dataclass(frozen=True, eq=False)
class Pairs:
    """The per-pair areas of a volume by average end area (T-211 B, contract 6): the stations and the areas of
    a run of sections of one region, in station order, and which consecutive pairs the volume uses. A split
    needs them, so the volume's two parts sum to its pair's volume. They are float64 arrays, and never on
    the wire."""

    stations: np.ndarray  # (n,) float64
    areas: np.ndarray  # (n,) float64, or (n, 2) as `earthworks.swept` gives them
    used: np.ndarray  # (n - 1,) bool: the pairs the volume sums


@dataclass(frozen=True, eq=False)
class Course:
    """How a quantity per length that changes along the track runs (T-320): its rate at stations in order,
    straight between them, in any unit. A split shares the quantity by it. Never on the wire."""

    stations: np.ndarray  # (n,) float64
    rates: np.ndarray  # (n,) float64

    def over(self, lo: float, hi: float, without: Iterable[tuple[float, float, float]] = ()) -> float:
        """The rate's integral over `[lo, hi]`, less the share of each range of `without` inside it."""
        inside = ((max(lo, a), min(hi, b), share) for a, b, share in without)
        gone = (share * self._between(a, b) for a, b, share in inside if b > a)
        return self._between(lo, hi) - math.fsum(gone)

    def _between(self, lo: float, hi: float) -> float:
        s = self.stations
        at = np.concatenate([[lo], s[(s > lo) & (s < hi)], [hi]])
        return float(np.trapezoid(np.interp(at, s, self.rates), at))


@dataclass(frozen=True)
class Quantity:
    """One quantity of one entity: its code, dimension and SI value, where it lies, and its facts. `pairs`
    is set on a volume by average end area and is not compared. `without` holds the ranges a quantity per
    length is not measured over, each `(from, to, share)` with the share of it that is left out (T-297), so
    that a split gives each part its own length. `course` is set where such a quantity changes along the
    track (T-320)."""

    entity_id: str
    lineage: str
    code: str
    dimension: str
    value: float
    track_id: str | None = None
    s_from: float | None = None
    s_to: float | None = None
    status: str | None = None
    stage_id: str | None = None
    wbs_code: str | None = None
    mode: str | None = None
    source: str = ""
    facts: Mapping[str, object] = field(default_factory=dict)
    without: tuple[tuple[float, float, float], ...] = field(default=(), compare=False, repr=False)
    pairs: Pairs | None = field(default=None, compare=False, repr=False)
    course: Course | None = field(default=None, compare=False, repr=False)


REASON_NO_MEASURE: Final = "no_measure"
"""A kind that declares no measure: the entity is not measured at all."""
REASON_NO_GROUND: Final = "no_ground"
"""A pier of a bridge with no ground under it: its height is not known, so it is listed and not measured."""
REASON_NO_TERRAIN: Final = "no_terrain"
"""A design's corridor while a terrain of the project is not available (T-302): no earthworks, no layers."""
REASON_CORRIDOR_MISSING: Final = "corridor_not_built"
"""A design with a section and no corridor built: its layers and earthworks are not measured (T-317)."""
REASON_CORRIDOR_STALE: Final = "corridor_stale"
"""A design changed since its corridor was built, so that corridor is not measured (T-317)."""
CORRIDOR_REASONS: Final = (REASON_NO_TERRAIN, REASON_CORRIDOR_MISSING, REASON_CORRIDOR_STALE)


@dataclass(frozen=True)
class NotMeasured:
    """A thing that is not measured in this run: an entity (its key is its id), or a part of one such as a
    pier (its key names the part). `kind` is the entity's kind, `reason` one of the `REASON_*` codes."""

    key: str
    entity_id: str
    kind: str
    reason: str


@dataclass(frozen=True)
class QuantityResult:
    """The records of one variant at one history position. `records` are sorted by entity, code and station;
    `section_hashes` are the SHA-256 of the sections the corridors read, sorted, and `wbs_template_hash` the
    hash of the active WBS template (None when there is none)."""

    variant_id: str
    history_position: int
    records: tuple[Quantity, ...]
    not_measured: tuple[NotMeasured, ...]
    wbs_template_hash: str | None
    section_hashes: tuple[str, ...]

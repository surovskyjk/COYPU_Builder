"""Quantity records (ADR 0027 §1, T-211 contract 1): one record per measured quantity, and a run's result.

A record is the one source the report, the estimate and the IFC quantity sets read. `value` is float64 in SI
units. `track_id`, `s_from` and `s_to` are set for a quantity along a track (a point quantity has
`s_from == s_to`); otherwise they are None. `facts` holds the match facts of T-210, so that a price item
matches without a second lookup.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Final

DIMENSIONS: Final = ("length", "area", "volume", "mass", "count")
"""The dimensions a record may have (ADR 0027 §1): a count is dimensionless."""


@dataclass(frozen=True)
class Quantity:
    """One quantity of one entity: its code, dimension and SI value, where it lies, and its facts."""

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


@dataclass(frozen=True)
class NotMeasured:
    """An entity that declares no measure in this run, with its kind."""

    entity_id: str
    kind: str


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

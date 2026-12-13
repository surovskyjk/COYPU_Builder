"""Permissible speeds and cant design, as pure values: what COYPU's geometry engine computes per speed tier.

The shared engine (`coypu_engines.geometry_engine`) fills a `dataStorage` dict in COYPU's units. The adapter
in `coypu_io_coypu.engine_adapter` reads it and returns these values in SI units. Stations are metres on the
LandXML `staStart` basis, speeds metres per second, cant and cant deficiency millimetres.

Each tier is one design speed profile: I100, I130 and I150 (the cant deficiency ceilings of COYPU's speed
selector), and K (the 240 mm ceiling of the high speed profile). A tier whose descent did not converge within
the engine's wall-clock budget is still returned, with `converged` False and a warning that names it.
Equivalence to COYPU is claimed only for converged tiers.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

CANT_DESIGN_TIERS = ("I100", "I130", "I150", "K")
"""The tiers the engine designs, in COYPU's order. The profile names are the engine's own."""

CANT_DESIGN_MODES = ("design", "asBuilt")
"""`design` runs COYPU's design loop (`runCalculationLoop`), `asBuilt` the as-built loop."""


@dataclass(frozen=True)
class TierSpeeds:
    """One speed tier's result on the engine's node stations."""

    tier: str
    station_m: np.ndarray  # (n,) absolute metres, the engine's node stations
    speed_ms: np.ndarray  # (n,) permissible speed, metres per second
    cant_mm: np.ndarray  # (n,) cant D, signed as the engine designs it
    cant_deficiency_mm: np.ndarray  # (n,) cant deficiency I of this tier, signed
    converged: bool
    iteration_count: int

    def __post_init__(self) -> None:
        if self.tier not in CANT_DESIGN_TIERS:
            raise ValueError(f"unknown speed tier {self.tier!r}; expected one of {CANT_DESIGN_TIERS}")
        lengths = {
            len(self.station_m),
            len(self.speed_ms),
            len(self.cant_mm),
            len(self.cant_deficiency_mm),
        }
        if len(lengths) != 1:
            raise ValueError(f"tier {self.tier} arrays differ in length: {sorted(lengths)}")


@dataclass(frozen=True)
class CantSpeedResult:
    """The cant design of one alignment: every tier, the mode it was run in, and the warnings it raised."""

    mode: str
    tiers: tuple[TierSpeeds, ...]
    warnings: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.mode not in CANT_DESIGN_MODES:
            raise ValueError(f"unknown cant design mode {self.mode!r}; expected one of {CANT_DESIGN_MODES}")

    def tier(self, name: str) -> TierSpeeds:
        for entry in self.tiers:
            if entry.tier == name:
                return entry
        raise KeyError(f"no result for speed tier {name!r}")

    @property
    def unconverged_tiers(self) -> tuple[str, ...]:
        return tuple(entry.tier for entry in self.tiers if not entry.converged)

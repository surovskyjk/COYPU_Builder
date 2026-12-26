"""The measuring rules a project chooses (T-322, ADR 0027): from which ground a fill is counted, and whether a
ballast bed's volume holds the space its sleepers take.

Both values of a quantity that depends on a rule are always measured, so a rule only chooses which of them is
the record's value; the other stays beside it (`records.Other`). A record names its rule's value in `basis`.
The names are those of the project settings (`coypu_document.settings.CHOICES`)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from coypu_design.sections.sweep import GROUNDS, ORIGINAL_GROUND

INCLUDED: Final = "included"
DEDUCTED: Final = "deducted"
SLEEPERS: Final = (INCLUDED, DEDUCTED)
"""Whether a ballast bed's volume holds its sleepers' space."""
FROM_SECTION: Final = "section"
FROM_MASS: Final = "mass"
FROM_DRAWN: Final = "drawn"
"""Whose volume a deducted sleeper has: the one the section gives (`sleeper_volume`), that of its mass
(`sleeper_mass`) at the density of its type's material, or that of the body the app draws."""


@dataclass(frozen=True)
class MeasureRules:
    fill_from: str = ORIGINAL_GROUND
    ballast_sleepers: str = INCLUDED

    def of(self, basis: str) -> str:
        """The value of the rule `basis` is a value of."""
        return self.fill_from if basis in GROUNDS else self.ballast_sleepers


DEFAULT_RULES: Final = MeasureRules()

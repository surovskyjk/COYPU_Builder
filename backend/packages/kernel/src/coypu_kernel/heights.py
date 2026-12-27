"""The height systems a project and its sources may be in, and the usual difference between two (T-309).

COYPU Builder never moves a height from one system to another: it stores the heights a source gives. This
module only names the systems, so that a file can say which one its heights are in, and says how large the
difference usually is, so that a mixture is noticed. A difference is a range over the country, never a value
to correct with: the national geoid model gives that one.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class HeightSystem:
    """A system's short name, its EPSG code, and the range of its heights over those of the Baltic system
    after adjustment (Bpv) in Czechia and Slovakia, in metres; None where no usual range is known."""

    name: str
    epsg: int
    over_bpv: tuple[float, float] | None


SYSTEMS: Final[tuple[HeightSystem, ...]] = (
    HeightSystem("Bpv", 5705, (0.0, 0.0)),
    HeightSystem("Bpv", 8357, (0.0, 0.0)),
    HeightSystem("EVRF2000", 5730, (0.05, 0.2)),
    HeightSystem("EVRF2007", 5621, (0.05, 0.2)),
    HeightSystem("EVRF2019", 9389, (0.05, 0.2)),
    HeightSystem("EGM96", 5773, (-0.8, 0.8)),
    HeightSystem("EGM2008", 3855, (-0.5, 0.5)),
    HeightSystem("WGS 84", 4979, (42.0, 48.0)),
    HeightSystem("ETRS89", 4937, (42.0, 48.0)),
)
"""EVRF: the differences of the registered transformations between the two systems in the two countries. EGM:
the systems are both close to sea level, and the models agree with levelling within some decimetres. WGS 84
and ETRS89: heights above the ellipsoid, as a satellite receiver gives them before a geoid is applied."""

BY_GRID: Final[dict[int, str]] = {5514: "Bpv", 5513: "Bpv", 2065: "Bpv", 8353: "Bpv"}
"""The system the heights of a project in a national grid are in unless the project names another."""


def of_code(code: str | None) -> HeightSystem | None:
    """The system of an EPSG code (`EPSG:5705`); None for a code that is not in the list."""
    number = (code or "").strip().upper().removeprefix("EPSG:")
    return next((item for item in SYSTEMS if number == str(item.epsg)), None)


def of_name(name: str) -> HeightSystem | None:
    """The system of a name, whatever its case and spaces."""
    wanted = "".join(name.split()).casefold()
    return next((item for item in SYSTEMS if "".join(item.name.split()).casefold() == wanted), None)


def implied(epsg: int | None) -> str | None:
    """The height system a project's grid implies; None when it implies none."""
    return None if epsg is None else BY_GRID.get(epsg)


def usual_difference(source: str, project: str) -> tuple[float, float] | None:
    """The usual range of `source` heights less `project` heights, in metres; None when it is not known."""
    a, b = of_name(source), of_name(project)
    if a is None or b is None or a.over_bpv is None or b.over_bpv is None:
        return None
    return a.over_bpv[0] - b.over_bpv[1], a.over_bpv[1] - b.over_bpv[0]

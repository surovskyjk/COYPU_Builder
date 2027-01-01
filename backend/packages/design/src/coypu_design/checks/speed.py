"""The permitted speed on a curve (ADR 0021 §5, suggestion I2), and the speed a rule pack's band is chosen by.

`permitted_speed` is the closed form `V = sqrt(R·(D + I) / C)`, V in km/h, R in m, the cant D and the cant
deficiency I in mm. `C = 11.8` for a 1500 mm base and scales with it, since D/base is the tilt the cant gives.
It is the same function as the shared COYPU engine's `calculateSpeed` with rounding off (a test in
`backend/tests` keeps them equal), and the alignment checks and the ghost readout both use it, so they never
disagree.

A pack's band is chosen by speed, and the speed on a curve depends on the band's cant deficiency limit. So
`curve_speed` tries every band: the speed a band permits, capped at the band's top speed, holds when it lies
above the band below it. The fastest band that holds gives the speed. A straight (no curvature) runs at the
highest band's top speed.
"""

from __future__ import annotations

import math
from typing import Final

import numpy as np

from coypu_design.rules.pack import RulePack
from coypu_kernel.geometry.alignment import Alignment

BASE_MM: Final = 1500.0
C_AT_BASE: Final = 11.8
DEFICIENCY: Final = "cant_deficiency.max"


def coefficient(base_mm: float = BASE_MM) -> float:
    """`C` for a base width: 11.8 at 1500 mm, in proportion to the base."""
    return C_AT_BASE * base_mm / BASE_MM


def permitted_speed(radius_m: float, cant_mm: float, deficiency_mm: float, base_mm: float = BASE_MM) -> float:
    """The speed in km/h at which a curve of `radius_m` with `cant_mm` of cant leaves `deficiency_mm` of cant
    deficiency: `sqrt(R·(D + I) / C)`. A radius of infinity gives infinity."""
    return math.sqrt(radius_m * (cant_mm + deficiency_mm) / coefficient(base_mm))


def deficiency(speed_kmh: float, radius_m: float, cant_mm: float, base_mm: float = BASE_MM) -> float:
    """The cant deficiency in mm at `speed_kmh`: `I = C·V²/R − D`."""
    return coefficient(base_mm) * speed_kmh**2 / radius_m - cant_mm


def excess(speed_kmh: float, radius_m: float, cant_mm: float, base_mm: float = BASE_MM) -> float:
    """The cant excess in mm at `speed_kmh`: `E = D − C·V²/R`."""
    return cant_mm - coefficient(base_mm) * speed_kmh**2 / radius_m


def deficiency_along(
    alignment: Alignment, stations: np.ndarray, speed_ms: np.ndarray, cant_mm: np.ndarray | None = None
) -> np.ndarray:
    """The cant deficiency in mm of a train at `stations` with `speed_ms`: `deficiency` with the track's own
    curvature and base, and its own cant or `cant_mm`, one value per station. Positive is a deficiency,
    negative an excess; on a straight it is minus the cant. A station beyond the alignment's end takes the
    values of the end."""
    s = np.clip(np.asarray(stations, dtype=np.float64), alignment.station_start, alignment.station_end)
    speed_kmh = np.asarray(speed_ms, dtype=np.float64) * 3.6
    cant = alignment.cant
    curvature = np.abs(alignment.horizontal.curvature(s))
    taken_off = cant.cant(s) if cant_mm is None else cant_mm
    return coefficient(cant.superelevation_base_mm) * speed_kmh**2 * curvature - taken_off


def curve_speed(
    pack: RulePack, mode: str, radius_m: float | None, cant_mm: float, base_mm: float = BASE_MM
) -> float | None:
    """The speed in km/h that chooses the band on a curve of `radius_m` with `cant_mm` of cant, from the
    pack's `cant_deficiency.max`. A straight (`None` or infinite radius) runs at the highest band's top
    speed. None when the pack has bands but no band, and no common limit, gives a cant deficiency for a
    curve; `inf` for a straight in a pack without bands."""
    if radius_m is None or math.isinf(radius_m):
        top = pack.top_speed_kmh
        return math.inf if top is None else top
    if not pack.bands:
        limit = pack.limit(DEFICIENCY, mode, None)
        return None if limit is None else permitted_speed(radius_m, cant_mm, limit, base_mm)
    best: float | None = None
    floor = 0.0
    for band in pack.bands:
        limit = band.limits.get(DEFICIENCY, pack.common.get(DEFICIENCY))
        if limit is not None:
            speed = min(permitted_speed(radius_m, cant_mm, limit, base_mm), band.v_max_kmh)
            if best is None or speed > floor:
                best = speed
        floor = band.v_max_kmh
    return best


def station_speeds(
    pack: RulePack,
    mode: str,
    curvature: np.ndarray,
    cant_mm: np.ndarray,
    base_mm: float = BASE_MM,
) -> np.ndarray:
    """`curve_speed` at each station, from its curvature (1/m, either sign) and its cant. NaN where the speed
    is unknown."""
    radii = np.where(np.abs(curvature) > 0.0, 1.0 / np.maximum(np.abs(curvature), 1e-300), np.inf)
    out = np.empty(len(radii))
    for i, (radius, cant) in enumerate(zip(radii, np.abs(cant_mm), strict=True)):
        speed = curve_speed(pack, mode, None if math.isinf(radius) else float(radius), float(cant), base_mm)
        out[i] = math.nan if speed is None else speed
    return out

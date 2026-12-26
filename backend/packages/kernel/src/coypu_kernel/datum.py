"""The operation between two coordinate systems, one per country for the S-JTSK grids (T-309).

PROJ chooses among several published operations between S-JTSK and WGS 84 (or ETRS89) by the rectangle each is
meant for. The rectangle of the Slovak one covers the south-east of Czechia, up to 49.61° N, so PROJ took
Czech places there by the Slovak operation: 1 m from the Czech one at the southern border, with a step of
0.44 m through any data set that crosses that parallel. Here the operation follows the border instead, drawn
to a few kilometres: PROJ's own choice in the middle of Czechia serves Czechia, and its choice in the middle
of Slovakia serves Slovakia. Every other pair of systems is PROJ's own.

The published operations are good to about 1 m. No operation here is better: COYPU does not fetch the national
grid, so data that must fit closer has to come in the project's own system.
"""

from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING, Final

import numpy as np

if TYPE_CHECKING:
    from pyproj import CRS, Transformer

S_JTSK_GEOGRAPHIC: Final = frozenset({4156, 4818})
MIDDLE_OF_CZECHIA: Final = (15.3, 49.8)
MIDDLE_OF_SLOVAKIA: Final = (19.5, 48.7)
_BORDER: Final = (  # (latitude, longitude): Slovakia lies east of this line
    (48.00, 16.90),
    (48.70, 16.97),
    (48.82, 17.12),
    (48.85, 17.45),
    (48.93, 17.85),
    (49.02, 17.92),
    (49.09, 18.10),
    (49.27, 18.17),
    (49.33, 18.38),
    (49.40, 18.42),
    (49.50, 18.60),
    (49.52, 18.85),
)


def in_slovakia(lon, lat) -> np.ndarray:
    """Whether each point lies on the Slovak side of the border."""
    latitudes, longitudes = zip(*_BORDER, strict=True)
    return np.asarray(lon) > np.interp(np.asarray(lat), latitudes, longitudes)


@lru_cache(maxsize=64)
def transformer(source: str, target: str) -> Transformer | SplitTransformer:
    """The transformation from `source` to `target` (east or longitude first). Its `transform(x, y)` takes and
    gives arrays or numbers."""
    from pyproj import CRS, Transformer  # deferred: pyproj costs about 0.6 s at start-up (ADR 0012)

    a, b = CRS.from_user_input(source), CRS.from_user_input(target)
    plain = Transformer.from_crs(a, b, always_xy=True)
    if _is_s_jtsk(a) == _is_s_jtsk(b):
        return plain
    czech, slovak = (_applied(a, b, plain, place) for place in (MIDDLE_OF_CZECHIA, MIDDLE_OF_SLOVAKIA))
    if czech is None or slovak is None or czech.definition == slovak.definition:
        return plain
    return SplitTransformer(plain, czech, slovak, Transformer.from_crs(a, a.geodetic_crs, always_xy=True))


def _is_s_jtsk(crs: CRS) -> bool:
    base = crs.geodetic_crs
    return base is not None and base.to_epsg() in S_JTSK_GEOGRAPHIC


def _applied(a: CRS, b: CRS, plain: Transformer, lonlat: tuple[float, float]) -> Transformer | None:
    """The one operation `plain` applies at a place: the candidate that gives its result there."""
    from pyproj import Transformer
    from pyproj.transformer import TransformerGroup

    at = Transformer.from_crs(a.geodetic_crs, a, always_xy=True).transform(*lonlat)
    return applied(plain, TransformerGroup(a, b, always_xy=True).transformers, at)


def applied(plain, candidates, at: tuple[float, float]) -> Transformer | None:
    """The candidate that gives the result of `plain` at a point of the source, to a micrometre."""
    if not np.all(np.isfinite(at)):
        return None
    expected = plain.transform(*at)
    for candidate in candidates:
        if np.allclose(candidate.transform(*at), expected, rtol=0.0, atol=1e-6):
            return candidate
    return None


class SplitTransformer:
    """Two operations between one pair of systems, each on its side of the border. Where the chosen one gives
    no result, PROJ's own choice answers."""

    __slots__ = ("plain", "czech", "slovak", "to_lonlat")

    def __init__(self, plain: Transformer, czech: Transformer, slovak: Transformer, to_lonlat: Transformer):
        self.plain, self.czech, self.slovak, self.to_lonlat = plain, czech, slovak, to_lonlat

    def at(self, x: float, y: float) -> Transformer:
        """The operation that serves a point of the source."""
        return self.slovak if bool(in_slovakia(*self.to_lonlat.transform(x, y))) else self.czech

    def transform(self, x, y) -> tuple:
        xs, ys = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
        scalar = xs.ndim == 0 and ys.ndim == 0
        xs, ys = np.broadcast_arrays(np.atleast_1d(xs), np.atleast_1d(ys))
        out = np.empty((2, *xs.shape), dtype=np.float64)
        slovak = in_slovakia(*self.to_lonlat.transform(xs, ys))
        for operation, chosen in ((self.czech, ~slovak), (self.slovak, slovak)):
            if chosen.any():
                out[:, chosen] = operation.transform(xs[chosen], ys[chosen])
        missing = ~np.all(np.isfinite(out), axis=0) & np.isfinite(xs) & np.isfinite(ys)
        if missing.any():
            out[:, missing] = self.plain.transform(xs[missing], ys[missing])
        return (float(out[0, 0]), float(out[1, 0])) if scalar else (out[0], out[1])

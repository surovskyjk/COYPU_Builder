"""How much longer or shorter a length is on the project's map than on the ground (T-309).

A design's coordinates, stations and lengths are map lengths. A length measured on the ground with a tape
differs from them for two reasons, which `map_scale` gives apart and together, in millimetres per kilometre of
ground length:

- the projection: the ellipsoid drawn on a plane, from PROJ's own factors at the point;
- the height: the ground at the height h lies further from the Earth's centre than the ellipsoid, so its
  lengths shrink by R / (R + h) on the way down, with R the ellipsoid's mean radius of curvature there.

The projection's scale is the same in every direction for a conformal projection, as the national grids are;
for another it is the mean, the root of the scale of an area. The height is taken as the height above the
ellipsoid. For a grid whose ellipsoid was laid along the country, as Bessel's was for the Křovák grid, the two
are a few metres apart; for a grid on the world's ellipsoid (UTM) they are about 45 m apart in Central Europe,
which is 7 mm/km.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from coypu_kernel.crs import ProjectCRS

PER_KM = 1e6
"""Millimetres in a kilometre."""


@dataclass(frozen=True)
class MapScale:
    """The differences in mm per km of ground length, positive where the map's length is the longer one."""

    projection: float
    height: float
    combined: float
    radius_m: float

    def ground(self, map_length_m: float) -> float:
        """The length on the ground of a length on the map."""
        return map_length_m / (1.0 + self.combined / PER_KM)


def map_scale(crs: ProjectCRS, e: float, n: float, h: float) -> MapScale | None:
    """The scale at a point of the project's grid; None for a CRS that is no projection, or for a point the
    projection does not reach."""
    from pyproj import Proj, Transformer
    from pyproj.exceptions import ProjError

    source = crs.crs
    if not source.is_projected or source.geodetic_crs is None or source.ellipsoid is None:
        return None
    try:
        geographic = Transformer.from_crs(source, source.geodetic_crs, always_xy=True)
        lon, lat = geographic.transform(e, n)
        if not (math.isfinite(lon) and math.isfinite(lat)):
            return None
        factors = Proj(source).get_factors(lon, lat)
    except ProjError:
        return None
    projection = math.sqrt(factors.areal_scale)
    a, b = source.ellipsoid.semi_major_metre, source.ellipsoid.semi_minor_metre
    flat = 1.0 - (b / a) ** 2
    radius = b / (1.0 - flat * math.sin(math.radians(lat)) ** 2)
    if not (math.isfinite(projection) and radius + h > 0.0):
        return None
    height = radius / (radius + h)
    return MapScale(
        (projection - 1.0) * PER_KM, (height - 1.0) * PER_KM, (projection * height - 1.0) * PER_KM, radius
    )

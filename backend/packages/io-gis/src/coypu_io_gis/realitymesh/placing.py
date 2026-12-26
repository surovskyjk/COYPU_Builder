"""Where a photogrammetric mesh lies (T-319). Its vertices are small numbers near an origin, so one of these
gives the place, in this order:

1. an offset file beside the mesh: `<name>.txt` or `<name>.xyz` with three numbers (east, north, height), or
   `metadata.xml` with an `SRSOrigin` and its `SRS`;
2. the mesh's own coordinates, when its middle lies more than `OWN_MIN_M` from their origin: no mesh is that
   large, so they are a map's;
3. the insertion point and the rotation of the import's settings.

All of it is float64.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from coypu_io_gis.realitymesh.raw import refuse
from coypu_io_gis.sources.registry import CrsTransform, SourcePlace
from coypu_model.sources import ImportSettings

OFFSET, OWN, INSERTION = "offset", "own", "insertion"
OWN_MIN_M = 100_000.0
OFFSET_SUFFIXES = (".txt", ".xyz")
METADATA = "metadata.xml"
MAX_OFFSET_BYTES = 4096
MAX_METADATA_BYTES = 1 << 20
MAX_OFFSET = 1e8
_NUMBER = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?|[+-]?(nan|inf|infinity)", re.IGNORECASE)


@dataclass(frozen=True)
class Offset:
    """What an offset file says: the coordinates of the mesh's origin, and their system when it names one."""

    path: Path
    point: tuple[float, float, float]
    crs: str | None = None


def _three_numbers(text: str, name: str) -> tuple[float, float, float] | None:
    """The numbers of a text that is three numbers and nothing else, or None for any other text."""
    words = [word for word in re.split(r"[\s,;]+", text.strip()) if word]
    if len(words) != 3 or not all(_NUMBER.fullmatch(word) for word in words):
        return None
    values = tuple(float(word) for word in words)
    if not all(math.isfinite(value) and abs(value) <= MAX_OFFSET for value in values):
        raise refuse("realitymesh.bad_offset", name)
    return values  # type: ignore[return-value]


def offset_beside(path: Path) -> Offset | None:
    """The offset file of the mesh at `path`. A `.txt` or `.xyz` of its name that is not three numbers is
    some other file, and is left alone."""
    for suffix in OFFSET_SUFFIXES:
        beside = path.with_suffix(suffix)
        try:
            if beside.stat().st_size > MAX_OFFSET_BYTES or not beside.is_file():
                continue
            text = beside.read_bytes().decode("utf-8-sig", errors="replace")
        except OSError:
            continue
        point = _three_numbers(text, beside.name)
        if point is not None:
            return Offset(beside, point)
    return _metadata(path.with_name(METADATA))


def _metadata(path: Path) -> Offset | None:
    from xml.etree.ElementTree import ParseError

    from defusedxml import DefusedXmlException, ElementTree

    try:
        if not path.is_file():
            return None
        if path.stat().st_size > MAX_METADATA_BYTES:
            raise refuse("realitymesh.bad_offset", path.name)
        root = ElementTree.fromstring(path.read_bytes())
    except OSError:
        return None
    except (ParseError, DefusedXmlException, ValueError):
        raise refuse("realitymesh.bad_offset", path.name) from None
    srs, origin = root.findtext("SRS"), root.findtext("SRSOrigin")
    if origin is None:
        return None
    point = _three_numbers(origin, path.name)
    if point is None:
        raise refuse("realitymesh.bad_offset", path.name)
    if srs is None or not srs.strip():
        return Offset(path, point)
    crs = _projected(srs.strip())
    if crs is None:  # a local system of the program, or a globe's: its origin is no place in the plan
        raise refuse("realitymesh.offset_crs", path.name, crs=srs.strip()[:80])
    return Offset(path, point, crs)


def _projected(text: str) -> str | None:
    from pyproj import CRS
    from pyproj.exceptions import CRSError

    try:
        crs = CRS.from_user_input(text)
    except (CRSError, ValueError):
        return None
    if crs.is_compound:
        crs = crs.sub_crs_list[0]
    if not crs.is_projected:
        return None
    code = crs.to_epsg()
    return f"EPSG:{code}" if code else crs.to_wkt()


def place_of(offset: Offset | None, middle: Sequence[float], unit_m: float = 1.0) -> SourcePlace:
    """How a mesh whose middle is `middle` (up axis third, in the file's units) is placed, and where: its
    origin for an offset, its middle for its own coordinates, and nothing yet for an insertion."""
    if offset is not None:
        return SourcePlace(OFFSET, offset.point, offset.path.name)
    if math.hypot(middle[0], middle[1]) * unit_m > OWN_MIN_M:
        return SourcePlace(OWN, (float(middle[0]), float(middle[1]), float(middle[2])))
    return SourcePlace(INSERTION)


@dataclass(frozen=True)
class Placer:
    """Puts the file's points where they belong: (n, 3) with the third axis up, to E, N, H in the project."""

    how: str
    offset: tuple[float, float, float]
    turn_deg: float
    unit_m: float
    transform: CrsTransform

    def __call__(self, points: np.ndarray) -> np.ndarray:
        if self.how != INSERTION:
            return self.transform(points + np.array(self.offset))
        scaled = points * self.unit_m
        angle = math.radians(self.turn_deg)
        cos, sin = math.cos(angle), math.sin(angle)
        east = self.offset[0] + cos * scaled[:, 0] - sin * scaled[:, 1]
        north = self.offset[1] + sin * scaled[:, 0] + cos * scaled[:, 1]
        placed = np.column_stack([east, north, self.offset[2] + scaled[:, 2]])
        # the insertion point is east, north and height in metres, as the user gave them
        return replace(self.transform, linear_unit_m=1.0, coordinate_order="EN")(placed)


def placer(place: SourcePlace, settings: ImportSettings, transform: CrsTransform, name: str) -> Placer:
    """The placer of a mesh. Raises when it needs an insertion point and the settings give none: a mesh is
    never put at the origin."""
    unit = settings.linear_unit_m
    if place.how == INSERTION:
        if settings.insertion_point is None:
            raise refuse("realitymesh.insertion_required", name)
        return Placer(INSERTION, settings.insertion_point, settings.insertion_rotation_deg, unit, transform)
    offset = place.point if place.how == OFFSET and place.point is not None else (0.0, 0.0, 0.0)
    return Placer(place.how, offset, 0.0, unit, transform)

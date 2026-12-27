"""Where a photogrammetric mesh lies (T-319). Its vertices are small numbers near an origin, so one of these
gives the place, in this order:

1. an offset file beside the mesh: `<name>.txt` or `<name>.xyz` with three numbers (east, north, height), or
   `metadata.xml` with an `SRSOrigin` and its `SRS`, unless that is a local system of the program;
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
from coypu_io_landxml.dialects import resolve_coordinates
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
    """The place `metadata.xml` gives. None for one in a system of the program's own or on a globe: its origin
    is no place in the plan, so the mesh is placed as if the file were not there."""
    found = _read_metadata(path)
    if found is None:
        return None
    point, srs = found
    if srs is None:
        return Offset(path, point)
    crs = _projected(srs)
    return None if crs is None else Offset(path, point, crs)


def local_system(path: Path) -> str | None:
    """The system of the `metadata.xml` beside the mesh at `path` when it is no map's, for a warning."""
    found = _read_metadata(path.with_name(METADATA))
    if found is None or found[1] is None or _projected(found[1]) is not None:
        return None
    return found[1][:80]


def _read_metadata(path: Path) -> tuple[tuple[float, float, float], str | None] | None:
    """The origin and the system of a `metadata.xml`, or None without them."""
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
    return point, (srs or "").strip() or None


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
    origin: tuple[float, float, float]  # E, N, H of the mesh's origin in the import's system
    turn_deg: float
    unit_m: float
    swapped: bool  # the first axis is north: only with an offset file and an explicit order
    transform: CrsTransform

    def __call__(self, points: np.ndarray) -> np.ndarray:
        if self.how == OWN:
            return self.transform(points)
        east, north, up = (points * self.unit_m).T
        if self.swapped:
            east, north = north, east
        angle = math.radians(self.turn_deg)
        cos, sin = math.cos(angle), math.sin(angle)
        e = self.origin[0] + cos * east - sin * north
        n = self.origin[1] + sin * east + cos * north
        if not self.transform.identical:
            e, n = self.transform.project_crs.from_crs(self.transform.source_crs.crs, e, n)
        return np.column_stack([e, n, self.origin[2] + up])


def _origin(
    point: tuple[float, float, float], transform: CrsTransform, order: str
) -> tuple[float, float, float]:
    """A point given for the mesh's origin as E, N, H in metres. The rules of `coypu_io_landxml/dialects.py`
    apply to it alone: the mesh's own numbers are lengths from it, with no order or sign of a map."""
    en = resolve_coordinates(np.array([point[:2]]), transform.source_crs, order, "EN")[0]
    return float(en[0]), float(en[1]), point[2]


def placer(
    place: SourcePlace,
    offset: Offset | None,
    settings: ImportSettings,
    transform: CrsTransform,
    name: str,
) -> Placer:
    """The placer of a mesh. Raises when it needs an insertion point and the settings give none, since a mesh
    is never put at the origin, and when the offset file names another system than the import's."""
    unit = settings.linear_unit_m
    if place.how == INSERTION:
        if settings.insertion_point is None:
            raise refuse("realitymesh.insertion_required", name)
        origin = _origin(settings.insertion_point, transform, "EN")
        return Placer(INSERTION, origin, settings.insertion_rotation_deg, unit, False, transform)
    if offset is None or place.how != OFFSET:
        return Placer(OWN, (0.0, 0.0, 0.0), 0.0, unit, False, transform)
    if offset.crs is not None and not _same_system(offset.crs, transform):
        raise refuse(
            "realitymesh.other_crs",
            offset.path.name,
            crs=offset.crs[:80],
            chosen=transform.effective_crs[:80],
        )
    order = settings.coordinate_order
    return Placer(OFFSET, _origin(offset.point, transform, order), 0.0, unit, order == "NE", transform)


def _same_system(crs: str, transform: CrsTransform) -> bool:
    from pyproj import CRS

    chosen = transform.source_crs.crs
    if chosen.is_compound:
        chosen = chosen.sub_crs_list[0]
    return bool(CRS.from_user_input(crs).equals(chosen, ignore_axis_order=True))


def landing(
    place: SourcePlace,
    offset: Offset | None,
    settings: ImportSettings,
    transform: CrsTransform,
    name: str,
    middle: np.ndarray,
) -> SourcePlace:
    """`place` with its point as E, N, H in metres in the import's system: the mesh's origin, or its middle
    for its own coordinates. An insertion that has no point yet stays without one."""
    if place.how == INSERTION and settings.insertion_point is None:
        return place
    made = placer(place, offset, settings, transform, name)
    if place.how != OWN:
        return replace(place, point=made.origin)
    here = replace(transform, project_crs=transform.source_crs)
    e, n, h = here(np.array([middle], dtype=np.float64))[0].tolist()
    return replace(place, point=(e, n, h))

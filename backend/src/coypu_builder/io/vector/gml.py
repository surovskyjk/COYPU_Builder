"""The GML helpers that the CityGML reader (T-151 B) and the INSPIRE BU reader (T-154 B) share: the XML
parser with DTDs and entities forbidden, the per-feature and total vertex budgets, the coordinates of a
ring, the polygons under an element, and the identifier and xlink checks. Each reader keeps its own
building rules.
"""

from __future__ import annotations

import re
from importlib import import_module
from types import ModuleType
from typing import Any

import numpy as np

from coypu_builder.domain.context import MAX_FEATURE_VERTICES, check_feature_vertices
from coypu_builder.io.vector.features import open_ring
from coypu_builder.io.vector.packed import epsg_code, north_first

ID_LIMIT = 256  # a gml:id longer than this is not a usable key: its feature is skipped and counted (T-154 B)


def id_over_limit(identifier: str) -> bool:
    """True for a gml:id of more than `ID_LIMIT` characters: the readers skip and count it (T-154 B, S6)."""
    return len(identifier) > ID_LIMIT


def xml_modules() -> tuple[ModuleType, ModuleType]:
    from coypu_builder.io.gis.envelope import GisExtraMissing

    try:
        return import_module("defusedxml.ElementTree"), import_module("defusedxml.common")
    except ImportError as exc:
        raise GisExtraMissing(
            "the 'defusedxml' package is not installed; install the optional GIS dependencies with "
            "`uv sync --extra gis`"
        ) from exc


def local_name(tag: Any) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


class Malformed(Exception):
    """A coordinate that is not a number: the polygon it is in is skipped and counted (T-151 B, S8)."""


class Budget:
    """The vertices one building has read so far. Each run of coordinates adds to the sum, and the
    feature limit is checked as soon as the sum passes it, so a building with too many vertices is refused
    while it is read (T-151 B, S1), not after it closes."""

    def __init__(self) -> None:
        self.total = 0

    def add(self, count: int) -> None:
        self.total += count
        check_feature_vertices(self.total)

    def check_text(self, text: str, dimension: int) -> None:
        """Refuses a `posList` text before any of its numbers is made into a float. A value takes at least
        two characters with its separator, so the text holds at most (len + 1) // 2 values; only a text that
        could pass the limit is counted token by token, and it is refused as soon as the limit is passed."""
        if self.total + (len(text) + 1) // 2 // dimension <= MAX_FEATURE_VERTICES:
            return
        tokens = 0
        for _ in re.finditer(r"\S+", text):
            tokens += 1
            check_feature_vertices(self.total + tokens // dimension)


def numbers(text: str | None) -> list[float]:
    try:
        return [float(v) for v in (text or "").split()]
    except ValueError:
        raise Malformed from None


def dimension_of(element: Any, parents: dict[Any, Any], default: int) -> int:
    """The `srsDimension` of an element, or of the nearest ancestor within the feature that declares one; the
    `default` when none does (GML takes the dimension of the CRS, which the reader knows, T-154 B, S3)."""
    node: Any = element
    while node is not None:
        declared = node.get("srsDimension")
        if declared is not None:
            return int(declared) if declared in ("2", "3") else default
        node = parents.get(node)
    return default


def positions(
    ring: Any, budget: Budget, default: int = 3, parents: dict[Any, Any] | None = None
) -> np.ndarray | None:
    """The vertices of a ring element (its posList, or its pos elements), as (n, 3) with z zero for 2D.
    None when the element's coordinates do not form vertices."""
    rows: list[list[float]] = []
    for element in ring.iter():
        name = local_name(element.tag)
        if name == "posList":
            dimension = dimension_of(element, parents or {}, default)
            budget.check_text(element.text or "", dimension)
            values = numbers(element.text)
            if len(values) % dimension:
                return None
            for start in range(0, len(values), dimension):
                chunk = values[start : start + dimension]
                rows.append([chunk[0], chunk[1], chunk[2] if dimension == 3 else 0.0])
            budget.add(len(values) // dimension)
        elif name == "pos":
            values = numbers(element.text)
            if len(values) not in (2, 3):
                return None
            rows.append([values[0], values[1], values[2] if len(values) == 3 else 0.0])
            budget.add(1)
    if not rows:
        return None
    array = np.asarray(rows, dtype=np.float64)
    return array if bool(np.isfinite(array).all()) else None


def rings_of(
    element: Any, budget: Budget, default: int = 3, parents: dict[Any, Any] | None = None
) -> tuple[list[np.ndarray] | None, int]:
    """One polygon's rings, each opened and with at least three vertices, exterior first. A degenerate
    exterior gives None, so that the polygon is skipped whole and a hole is never promoted to exterior
    (T-151 B, S2). A degenerate hole is dropped, and counted."""
    rings: list[np.ndarray] = []
    holes_dropped = 0
    for ring_group in element:
        if local_name(ring_group.tag) not in ("exterior", "interior"):
            continue
        ring = positions(ring_group, budget, default, parents)
        opened = open_ring(ring)[0] if ring is not None else np.empty((0, 3), dtype=np.float64)
        if len(opened) < 3:
            if not rings:
                return None, 0
            holes_dropped += 1
            continue
        rings.append(opened)
    if not rings:
        return None, 0
    return rings, holes_dropped


def polygons(
    root: Any, budget: Budget, seen: set[int], default: int = 3
) -> tuple[list[list[np.ndarray]], int, int]:
    """The polygons under an element, each as its rings with the exterior first, in the file's coordinates.
    Also the number of polygons with a malformed number, and the number of degenerate rings that were skipped.
    A polygon already in `seen` is not read again, so nested `lod` elements over one polygon count it once."""
    found: list[list[np.ndarray]] = []
    malformed = 0
    degenerate = 0
    parents = {child: parent for parent in root.iter() for child in parent}
    for element in root.iter():
        if local_name(element.tag) != "Polygon" or id(element) in seen:
            continue
        seen.add(id(element))
        try:
            rings, holes_dropped = rings_of(element, budget, default, parents)
        except Malformed:
            malformed += 1
            continue
        degenerate += holes_dropped
        if rings is None:
            degenerate += 1
            continue
        found.append(rings)
    return found, malformed, degenerate


def id_of(element: Any) -> str | None:
    for name, value in element.attrib.items():
        if name.rsplit("}", 1)[-1] == "id" and value:
            return value
    return None


def linked(element: Any) -> bool:
    """True when the element refers to its geometry by an xlink:href, which the reader does not resolve."""
    return any(name.rsplit("}", 1)[-1] == "href" and bool(value) for name, value in element.attrib.items())


_SHOWN = 80


def declared_crs(srs_names: set[str], messages: list[str]) -> tuple[str | None, str]:
    """The EPSG code the file's `srsName`s give, and the order of its coordinates, "EN" or "NE".

    The file names one CRS or none: more than one, or a name that is not an EPSG code, declares none and adds
    a message. An authority URN or URI of a north-first CRS gives "NE", and the legacy `EPSG:<n>` form gives
    "EN"."""
    if not srs_names:
        messages.append("the file declares no coordinate reference system; none is assumed")
        return None, "EN"
    codes = {epsg_code(name) for name in srs_names}
    if len(codes) > 1:
        messages.append("the file names more than one coordinate reference system; none is assumed")
        return None, "EN"
    if None in codes:
        name = sorted(srs_names)[0]
        messages.append(f"the file names '{name[:_SHOWN]}', which is not an EPSG code; none is assumed")
        return None, "EN"
    declared = next(iter(codes))
    authority = any(name.lower().startswith(("urn:", "http")) for name in srs_names)
    if authority and declared is not None and north_first(declared):
        return declared, "NE"
    return declared, "EN"


def refusal(exc: Exception, common: ModuleType) -> str:
    if isinstance(exc, common.DTDForbidden):
        return "has a DTD, which is refused"
    return "is refused by the XML safety checks"

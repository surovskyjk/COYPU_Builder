"""CityJSON reader (T-151 B): the buildings of a CityJSON file, versions 1.0 to 2.0, as building footprints.

The file is read whole, in a child process when it is large (`coypu_io_gis/jobs.py`, F75). Its `transform`
(scale and
translate) is applied to the vertices. A zero or non-finite scale, or a vertex index the file lacks, refuses
the file or the one object. The CRS comes from `metadata.referenceSystem`; a file that names none gets no
declared CRS, so the import needs one in its settings (the runner refuses it otherwise).

A `Building`, and a `BuildingPart` folded into the `Building` it names as its parent, is one feature keyed by
the CityObject id. Its footprint is its LOD0 surfaces, else its `GroundSurface` semantic surfaces, else the
convex outline of the lowest vertices of each solid, with a counted warning. Its height is the z range of its
geometry, stored as the `height` attribute so that the height chain's attribute rule applies. Boundaries are
walked to a depth fixed by their geometry type, with no recursion on the file's nesting.

The limits are checked before any shapely object is built: the file's vertices, the vertices a building
refers to, and the footprint input, which is capped by `MAX_FOOTPRINT_PARTS` and `MAX_TRIANGULATE_VERTICES` (a
building over either is skipped and counted). A parse in this process checks its deadline between buildings,
a child process does.
A ring with fewer than three vertices is dropped, and a degenerate exterior drops its whole polygon.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

import msgspec
import numpy as np

from coypu_io_gis.vector.features import RawFeature, open_ring, raw_from_shapely, shapely, usable_polygons
from coypu_io_gis.vector.packed import (
    ParsedFile,
    epsg_code,
    inspect_parsed,
    nesting_depth,
    pack_raws,
    parse_once,
    raws_once,
    read_parsed,
)
from coypu_io_mesh import context_mesh
from coypu_io_mesh.context_mesh import footprint_geometry
from coypu_kernel.cancel import CancelToken
from coypu_model.context import check_feature_vertices, check_totals, clean_attributes
from coypu_model.sources import ImportSettings, SourceKind

if TYPE_CHECKING:
    from coypu_io_gis.sources.registry import CrsTransform, ImportedObject, InspectReport

FORMAT_ID = "cityjson"
PARSE_TARGET = "coypu_io_gis.vector.cityjson:parse_file"
MAX_CITYJSON_BYTES = 1 << 30
MAX_NESTING = 64
BOUNDARY_DEPTH = {"MultiSurface": 3, "CompositeSurface": 3, "Solid": 4, "MultiSolid": 5, "CompositeSolid": 5}
BUILDING_TYPES = ("Building", "BuildingPart")
GROUND = "GroundSurface"
_HEAD = 1 << 16
_TYPE_MEMBER = re.compile(rb'"type"\s*:\s*"CityJSON"')
_VERSION = re.compile(r"^(\d+)\.(\d+)(?:\.\d+)?$")
_SHOWN = 80
_decoder = msgspec.json.Decoder()


class _Skip(Exception):
    """A building the reader cannot use, and the reason in the words of the warning."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _load(path: Path) -> Any:
    name = path.name
    size = path.stat().st_size
    if size > MAX_CITYJSON_BYTES:
        raise ValueError(f"'{name}' is {size} bytes, more than the limit of {MAX_CITYJSON_BYTES} bytes")
    try:
        document = _decoder.decode(path.read_bytes())
    except RecursionError:
        raise ValueError(f"'{name}' is nested deeper than {MAX_NESTING} levels") from None
    except msgspec.DecodeError as exc:
        raise ValueError(f"'{name}' is not valid JSON: {exc}") from None
    if nesting_depth(document) > MAX_NESTING:
        raise ValueError(f"'{name}' is nested deeper than {MAX_NESTING} levels")
    return document


def _version(document: dict[str, Any], name: str) -> None:
    text = document.get("version")
    match = _VERSION.match(text) if isinstance(text, str) else None
    if match is None:
        raise ValueError(f"'{name}' names no CityJSON version")
    version = (int(match.group(1)), int(match.group(2)))
    if not (1, 0) <= version <= (2, 0):
        raise ValueError(f"'{name}' is CityJSON version {text}, and only versions 1.0 to 2.0 are read")


def _declared_crs(document: dict[str, Any], messages: list[str]) -> str | None:
    metadata = document.get("metadata")
    reference = metadata.get("referenceSystem") if isinstance(metadata, dict) else None
    if reference is None:
        messages.append("the file declares no coordinate reference system; none is assumed")
        return None
    text = str(reference)
    code = epsg_code(text)
    if code is not None:
        return code
    messages.append(f"the file declares '{text[:_SHOWN]}', which is not an EPSG code; none is assumed")
    return None


def _triple(value: Any, what: str, name: str) -> np.ndarray:
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError(f"'{name}' has a transform whose {what} is not three numbers")
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in value):
        raise ValueError(f"'{name}' has a transform whose {what} is not three numbers")
    try:
        array = np.asarray(value, dtype=np.float64)
    except OverflowError:
        raise ValueError(f"'{name}' has a transform whose {what} overflows") from None
    if not bool(np.isfinite(array).all()):
        raise ValueError(f"'{name}' has a transform whose {what} is not finite")
    return array


def _vertices(document: dict[str, Any], name: str) -> np.ndarray:
    raw = document.get("vertices")
    if not isinstance(raw, list):
        raise ValueError(f"'{name}' has no vertices list")
    if not raw:
        values = np.empty((0, 3), dtype=np.float64)
    else:
        try:
            values = np.asarray(raw, dtype=np.float64)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f"'{name}' has vertices that are not triples of numbers") from None
        if values.ndim != 2 or values.shape[1] != 3:
            raise ValueError(f"'{name}' has vertices that are not triples of numbers")
        if not bool(np.isfinite(values).all()):
            raise ValueError(f"'{name}' has vertices that are not finite")
    transform = document.get("transform")
    if transform is not None:
        if not isinstance(transform, dict):
            raise ValueError(f"'{name}' has a transform that is not an object")
        scale = _triple(transform.get("scale"), "scale", name)
        translate = _triple(transform.get("translate"), "translate", name)
        if bool((scale == 0).any()):
            raise ValueError(f"'{name}' has a transform with a zero scale")
        values = values * scale + translate
    return values


def _flatten(nodes: Any, levels: int, what: str) -> list[Any]:
    """The items `levels` list levels down, iteratively: a shell's surfaces, a solid's shells' surfaces,
    and so on. The depth comes from the geometry type, never from the file, so a nested file
    cannot recurse."""
    frontier: list[Any] = [nodes]
    for _ in range(levels):
        following: list[Any] = []
        for node in frontier:
            if not isinstance(node, list):
                raise _Skip(f"has {what} that are not nested lists")
            following.extend(node)
        frontier = following
    return frontier


def _surfaces(boundaries: Any, depth: int, count: int) -> list[list[list[int]]]:
    """Each surface as its rings, each ring as its vertex indices. Every index must name a vertex of the
    file."""
    surfaces: list[list[list[int]]] = []
    for surface in _flatten(boundaries, depth - 2, "boundaries"):
        if not isinstance(surface, list):
            raise _Skip("has boundaries that are not nested lists")
        rings: list[list[int]] = []
        for ring in surface:
            if not isinstance(ring, list):
                raise _Skip("has boundaries that are not nested lists")
            for index in ring:
                if isinstance(index, bool) or not isinstance(index, int):
                    raise _Skip("has a vertex index that is not an integer")
                if not 0 <= index < count:
                    raise _Skip("refers to a vertex the file lacks")
            rings.append(ring)
        surfaces.append(rings)
    return surfaces


def _ground_flags(geometry: dict[str, Any], depth: int, surfaces: int) -> list[bool] | None:
    """Which surfaces are GroundSurface semantic surfaces. Malformed semantics are ignored, not fatal
    (T-151 D9): the building then takes the convex fallback."""
    semantics = geometry.get("semantics")
    if not isinstance(semantics, dict):
        return None
    definitions = semantics.get("surfaces")
    values = semantics.get("values")
    if not isinstance(definitions, list) or not isinstance(values, list):
        return None
    ground = {
        index
        for index, definition in enumerate(definitions)
        if isinstance(definition, dict) and definition.get("type") == GROUND
    }
    try:
        flat = _flatten(values, depth - 2, "semantic values")
    except _Skip:
        return None
    if len(flat) != surfaces:
        return None
    return [isinstance(value, int) and not isinstance(value, bool) and value in ground for value in flat]


def _is_lod0(geometry: dict[str, Any]) -> bool:
    """LOD0 is `lod` 0, written as an integer, a float or a string (T-151 B, D10)."""
    lod = geometry.get("lod")
    if isinstance(lod, bool):
        return False
    if isinstance(lod, (int, float)):
        return lod == 0
    return isinstance(lod, str) and lod.strip() in ("0", "0.0")


def _rings_xy(rings: Sequence[Sequence[int]], world: np.ndarray) -> list[np.ndarray]:
    """The rings of one surface, each opened and with at least three vertices. A degenerate exterior
    gives none, so that the surface's holes are never promoted to its exterior (T-151 B, S2)."""
    found: list[np.ndarray] = []
    for index, ring in enumerate(rings):
        opened = open_ring(world[np.asarray(ring, dtype=np.int64), :2])[0]
        if len(opened) < 3:
            if index == 0:
                return []
            continue
        found.append(opened)
    return found


class _Tally:
    """Counted warnings of one parse: a building skipped for a reason, or a footprint that is not the
    file's."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.skipped: dict[str, int] = {}
        self.convex = 0
        self.degenerate = 0
        self.other_geometry = 0
        self.other_objects = 0

    def skip(self, reason: str) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + 1

    def messages(self) -> list[str]:
        name = self.name
        found = [
            f"{count} CityObject(s) of '{name}' skipped: a building {reason}"
            for reason, count in self.skipped.items()
        ]
        if self.convex:
            found.append(
                f"{self.convex} building(s) of '{name}' have neither LOD0 nor GroundSurface geometry; their "
                "footprint is the convex outline of their lowest vertices"
            )
        if self.degenerate:
            found.append(f"{self.degenerate} polygon(s) of '{name}' with a degenerate ring are skipped")
        if self.other_geometry:
            found.append(
                f"{self.other_geometry} geometry object(s) of '{name}' of a type the reader does not keep "
                "were skipped"
            )
        if self.other_objects:
            found.append(
                f"{self.other_objects} CityObject(s) of '{name}' of other types are not buildings and are "
                "not read"
            )
        return found


def _building(
    owner_id: str,
    owner: dict[str, Any],
    members: list[dict[str, Any]],
    world: np.ndarray,
    tally: _Tally,
    token: CancelToken,
) -> RawFeature:
    """One building: its footprint from the geometry of its own object and its parts, and its height. Raises
    `_Skip` for a building with no footprint, a vertex the file lacks, or a footprint over the input cap.
    Raises
    the vertex-limit refusal before any footprint is built."""
    walked: list[tuple[dict[str, Any], int, list[list[list[int]]]]] = []
    for geometry in members:
        kind = geometry.get("type")
        if kind not in BOUNDARY_DEPTH:
            tally.other_geometry += 1
            continue
        depth = BOUNDARY_DEPTH[kind]
        walked.append((geometry, depth, _surfaces(geometry.get("boundaries"), depth, len(world))))
    check_feature_vertices(
        sum(len(ring) for _, _, surfaces in walked for surface in surfaces for ring in surface)
    )
    lod0: list[list[np.ndarray]] = []
    ground: list[list[np.ndarray]] = []
    lowest_points: list[np.ndarray] = []
    heights: list[float] = []
    for geometry, depth, surfaces in walked:
        used = np.asarray(sorted({index for surface in surfaces for ring in surface for index in ring}))
        if not len(used):
            continue
        if _is_lod0(geometry):
            lod0.extend(_rings_xy(rings, world) for rings in surfaces)
            continue
        heights.extend(float(z) for z in world[used, 2])
        flags = _ground_flags(geometry, depth, len(surfaces))
        if flags is not None and any(flags):
            ground.extend(
                _rings_xy(rings, world) for rings, flagged in zip(surfaces, flags, strict=True) if flagged
            )
            continue
        solid = world[used]
        lowest_points.append(solid[solid[:, 2] == solid[:, 2].min(), :2])
    polygons = lod0 or ground
    if not polygons:
        polygons = _convex_outlines(lowest_points)
        if polygons:
            tally.convex += 1
    if len(polygons) > context_mesh.MAX_FOOTPRINT_PARTS:
        raise _Skip(
            f"has a footprint of more than MAX_FOOTPRINT_PARTS = {context_mesh.MAX_FOOTPRINT_PARTS} polygons"
        )
    if sum(len(ring) + 1 for rings in polygons for ring in rings) > context_mesh.MAX_TRIANGULATE_VERTICES:
        raise _Skip(
            "has a footprint of more than MAX_TRIANGULATE_VERTICES = "
            f"{context_mesh.MAX_TRIANGULATE_VERTICES} coordinates"
        )
    kept, dropped = usable_polygons(polygons)
    tally.degenerate += dropped
    if not kept:
        raise _Skip("has no footprint that is a valid polygon")
    try:
        shape = footprint_geometry(kept, token)
    except Exception:  # GEOS refuses this footprint: the building alone is skipped and counted
        raise _Skip("has a footprint that GEOS could not build") from None
    if shape is None:
        raise _Skip("has no footprint that is a valid polygon")
    own = owner.get("attributes")
    attributes = (
        {key: value for key, value in own.items() if key != "height"} if isinstance(own, dict) else {}
    )
    if heights:
        attributes = {"height": float(max(heights) - min(heights)), **attributes}
    cleaned, _ = clean_attributes(attributes)
    raw = raw_from_shapely(owner_id, shape, cleaned)
    if raw is None:
        raise _Skip("has no footprint that is a valid polygon")
    return raw


def _convex_outlines(point_sets: list[np.ndarray]) -> list[list[np.ndarray]]:
    """The convex outline of each set of points that spans an area, as one open ring per polygon."""
    shp = shapely()
    outlines: list[list[np.ndarray]] = []
    for points in point_sets:
        if len(points) < 3:
            continue
        hull = shp.MultiPoint(points).convex_hull
        if hull.geom_type == "Polygon":
            outlines.append([open_ring(np.asarray(hull.exterior.coords, dtype=np.float64))[0]])
    return outlines


def _groups(objects: dict[str, Any], tally: _Tally) -> dict[str, list[str]]:
    """Each building's id and the ids of its parts: a BuildingPart whose parent is a Building folds into
    it."""
    owners: dict[str, list[str]] = {}
    for key, obj in objects.items():
        if not isinstance(obj, dict):
            tally.skip("is not a CityObject object")
            continue
        kind = obj.get("type")
        if kind not in BUILDING_TYPES:
            tally.other_objects += 1
            continue
        parents = obj.get("parents") if kind == "BuildingPart" else None
        parent = parents[0] if isinstance(parents, list) and parents and isinstance(parents[0], str) else None
        owner = parent if parent is not None and isinstance(objects.get(parent), dict) else None
        if owner is not None and objects[owner].get("type") == "Building":
            owners.setdefault(owner, []).append(key)
        else:
            owners.setdefault(key, [])
    return owners


def parse_file(path: Path, *, token: CancelToken | None = None) -> ParsedFile:
    """The buildings of a CityJSON file as raw footprints in the file's own coordinates, with the warnings.

    A module-level function, so a large file is parsed in a child process (`coypu_io_gis/jobs.py`). It checks
    `token` between buildings (T-163)."""
    from coypu_io_gis import jobs  # deferred (ADR 0012)

    path = Path(path)
    name = path.name
    token = jobs.default_token(name) if token is None else token
    jobs.check_deadline(token)  # the start: refused before the file is read
    document = _load(path)
    if not isinstance(document, dict) or document.get("type") != "CityJSON":
        raise ValueError(f"'{name}' is not a CityJSON file")
    _version(document, name)
    messages: list[str] = []
    declared = _declared_crs(document, messages)
    world = _vertices(document, name)
    check_totals(0, len(world))
    objects = document.get("CityObjects")
    if not isinstance(objects, dict):
        raise ValueError(f"'{name}' has no CityObjects")
    tally = _Tally(name)
    raws: list[RawFeature] = []
    vertices = 0
    for owner_id, part_ids in _groups(objects, tally).items():
        jobs.check_deadline(token)
        owner = objects[owner_id]
        members = [owner, *(objects[part] for part in part_ids)]
        geometries = [g for obj in members for g in (obj.get("geometry") or []) if isinstance(g, dict)]
        try:
            raw = _building(owner_id, owner, geometries, world, tally, token)
        except _Skip as skip:
            tally.skip(skip.reason)
            continue
        count = sum(len(ring) for polygon in raw.polygons for ring in polygon)
        check_feature_vertices(count)
        raws.append(raw)
        vertices += count
        check_totals(len(raws), vertices)
    messages.extend(tally.messages())
    counts = {"polygon": len(raws)} if raws else {}
    return ParsedFile(declared_crs=declared, packed=pack_raws(raws), messages=tuple(messages), counts=counts)


class CityJsonReader:
    """Building footprints from a CityJSON file. It reads buildings only, and the user's import settings give
    the
    CRS where the file declares none. Its coordinates are read in the order "EN" unless the import chooses
    another, and the reader warns when the file's coordinates fit their CRS only the other way round."""

    format_id = FORMAT_ID
    READING_VERSION = 1  # what this reader makes of a file; bump it when that changes (T-181)
    kinds = frozenset({SourceKind.BUILDINGS})
    suffixes = (".json",)
    native_order = "EN"
    attribute_scheme = "none"

    def sniff(self, path: Path) -> bool:
        try:
            with Path(path).open("rb") as handle:
                head = handle.read(_HEAD)
        except OSError:
            return False
        return _TYPE_MEMBER.search(head) is not None

    def inspect(self, path: Path) -> InspectReport:
        source = Path(path)
        parsed = parse_once(FORMAT_ID, source, PARSE_TARGET, MAX_CITYJSON_BYTES)
        return inspect_parsed(
            FORMAT_ID, parsed, raws_once(FORMAT_ID, source, PARSE_TARGET, MAX_CITYJSON_BYTES)
        )

    def read(
        self, path: Path, settings: ImportSettings, transform: CrsTransform, clip_polygon: object | None
    ) -> list[ImportedObject]:
        source = Path(path)
        parsed = parse_once(FORMAT_ID, source, PARSE_TARGET, MAX_CITYJSON_BYTES)
        return read_parsed(
            raws_once(FORMAT_ID, source, PARSE_TARGET, MAX_CITYJSON_BYTES),
            transform,
            clip_polygon,
            axis_order=parsed.axis_order,
            name=source.name,
        )

"""The terrain of an IFC export (ADR 0024 §9, T-225 contract 6).

Each tile of the terrain inside the corridor is one `IfcGeographicElement` (`TERRAIN`), contained in the
site, at
path `terrain/<i>/<j>`. Its body is a `IfcTriangulatedFaceSet` in tile-local float64 coordinates: the
placement
sits at the least corner of the tile's vertices, and the vertices are relative to it. The clipping runs in the
server, which has the terrain stack and the gis extra; this module receives the tiles as data
(`TerrainTileInfo`,
in absolute project coordinates) and writes them. Its coordinates are model coordinates (ADR 0024 §2): metres
relative to the Project Base Point, z up."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Final

import numpy as np

from coypu_io_ifc.errors import refuse
from coypu_io_ifc.view import TerrainTileInfo

DEFAULT_BUFFER_M: Final = 50.0
"""The corridor buffer of the terrain when the export names none (T-225 contract 6)."""
MAX_BUFFER_M: Final = 5000.0
"""The largest buffer the export accepts, as the corridor envelope does."""
CONTAINS_PATH: Final = "rel/contains/terrain"
TERRAIN_NAME: Final = "Terrain"
TERRAIN_TYPE: Final = "TERRAIN"
BODY_CONTEXT: Final = "Body"


def buffer_ok(buffer_m: float) -> bool:
    """True when `buffer_m` is a buffer the export accepts: above zero and at most `MAX_BUFFER_M`."""
    return 0.0 < buffer_m <= MAX_BUFFER_M


def write(skeleton: Any, tiles: Sequence[TerrainTileInfo], origin: tuple[float, float, float]) -> int:
    """Writes one `IfcGeographicElement` per tile, all contained in the site. `origin` is the Project Base
    Point,
    subtracted from the absolute coordinates. Returns the number of tiles written; a tile with no triangles is
    not written."""
    tiles = [tile for tile in tiles if len(tile.triangles)]
    if not tiles:
        return 0
    file = skeleton.file
    body = _body_context(file)
    base = np.asarray(origin, dtype=np.float64)
    elements = [
        _tile_element(skeleton, tile, base, body) for tile in sorted(tiles, key=lambda t: (t.iy, t.ix))
    ]
    file.create_entity(
        "IfcRelContainedInSpatialStructure",
        GlobalId=skeleton.gid(CONTAINS_PATH),
        RelatingStructure=skeleton.site,
        RelatedElements=elements,
    )
    return len(elements)


def _body_context(file: Any) -> Any:
    for context in file.by_type("IfcGeometricRepresentationSubContext"):
        if context.ContextIdentifier == BODY_CONTEXT:
            return context
    raise refuse("ifc.no_body_context")


def _tile_element(skeleton: Any, tile: TerrainTileInfo, base: np.ndarray, body: Any) -> Any:
    file = skeleton.file
    model = np.asarray(tile.vertices, dtype=np.float64) - base
    anchor = model.min(axis=0)
    local = model - anchor
    faces = file.create_entity(
        "IfcTriangulatedFaceSet",
        Coordinates=file.create_entity("IfcCartesianPointList3D", CoordList=local.tolist()),
        CoordIndex=(np.asarray(tile.triangles, dtype=np.int64) + 1).tolist(),
        Closed=False,
    )
    shape = file.create_entity(
        "IfcShapeRepresentation",
        ContextOfItems=body,
        RepresentationIdentifier=BODY_CONTEXT,
        RepresentationType="Tessellation",
        Items=[faces],
    )
    placement = file.create_entity(
        "IfcLocalPlacement",
        RelativePlacement=file.create_entity(
            "IfcAxis2Placement3D",
            Location=file.create_entity("IfcCartesianPoint", Coordinates=anchor.tolist()),
        ),
    )
    return file.create_entity(
        "IfcGeographicElement",
        GlobalId=skeleton.gid(f"terrain/{tile.ix}/{tile.iy}"),
        Name=TERRAIN_NAME,
        ObjectPlacement=placement,
        Representation=file.create_entity("IfcProductDefinitionShape", Representations=[shape]),
        PredefinedType=TERRAIN_TYPE,
    )

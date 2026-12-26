"""The wire types and methods of the photogrammetric meshes (T-319, `docs/data-contracts/reality-meshes.md`).

`realitymesh.*` reads the display tiles this computer keeps of the project's `reality_mesh` sources.
Everything is placed: positions are Godot axes relative to the base point (x = E - E0, y = H - H0,
z = -(N - N0)), a tile's from its own float64 origin.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import BlobSpec, ErrorCode, MethodSpec, Stability

Vec3 = tuple[float, float, float]
Box = tuple[float, float, float, float, float, float]


class RealityMeshDTO(msgspec.Struct, frozen=True):
    id: str  # the object's GUID
    source_id: str
    name: str  # the file's name, without its extension
    key: str  # names its display tiles; another key means other tiles
    triangles: int
    pictures: tuple[tuple[int, int], ...]  # the width and the height of each picture of the file, in pixels
    bounds: Box  # Godot axes, relative to the base point: min x, y, z, max x, y, z
    shown: bool  # the source's eye
    opacity: float  # 0..1, the source's
    ready: bool  # False when `realitymesh.tiles` has to make the display tiles first


class RealityMeshListResult(msgspec.Struct, frozen=True):
    meshes: tuple[RealityMeshDTO, ...]


class RealityMeshTilesParams(msgspec.Struct, frozen=True):
    mesh_id: str
    job_id: str | None = None  # making the tiles again runs as a job, which `job.cancel` ends


class RealityMeshTilesResult(msgspec.Struct, frozen=True):
    mesh_id: str
    key: str
    tiles: int
    triangles: int  # of the finest tiles together: the mesh's own


class RealityMeshTileParams(msgspec.Struct, frozen=True):
    mesh_id: str
    tile: int
    key: str = ""  # the tiles the caller knows: refused when the mesh has others now; "" takes any


class RealityMeshTileResult(msgspec.Struct, frozen=True):
    mesh_id: str
    tile: int
    vertices: int
    triangles: int
    origin: Vec3  # float64


class RealityMeshPickParams(msgspec.Struct, frozen=True):
    origin: Vec3  # E, N, H in the project's coordinates, float64: the eye
    direction: Vec3  # E, N, H; of any length
    reach_m: float = 5000.0


class PickedSurfaceDTO(msgspec.Struct, frozen=True):
    mesh_id: str
    source_id: str
    e: float  # float64, the project's coordinates
    n: float
    h: float
    distance_m: float


class RealityMeshPickResult(msgspec.Struct, frozen=True):
    point: PickedSurfaceDTO | None


_READ_ERRORS = (ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND)

REALITYMESH_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="realitymesh.list",
        summary=(
            "The photogrammetric meshes of the project: one per file of each `reality_mesh` source, with its "
            "number of triangles, its pictures, its bounds and whether its display tiles are made."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=RealityMeshListResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="realitymesh.tiles",
        summary=(
            "The tree of a mesh's display tiles, the coarsest first. A tile is drawn instead of those below "
            "it. The tiles are kept in this computer's cache; when they are missing they are made again from "
            "the source's files, which takes a while and runs as a job."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=RealityMeshTilesParams,
        result=RealityMeshTilesResult,
        blobs=(
            BlobSpec(
                "origins", "<f8", "(n, 3)", "Each tile's origin, Godot axes relative to the base point."
            ),
            BlobSpec(
                "boxes",
                "<f4",
                "(n, 6)",
                "The bounds of a tile and every tile below it from its origin: min x, y, z, max x, y, z.",
            ),
            BlobSpec(
                "steps",
                "<f4",
                "(n,)",
                "How far a vertex may lie from its place in the mesh, metres; 0 for the mesh itself.",
            ),
            BlobSpec("triangles", "<i4", "(n,)", "The triangles of each tile."),
            BlobSpec("pixels", "<i4", "(n,)", "The pixels of each tile's picture."),
            BlobSpec("parents", "<i4", "(n,)", "The tile above, always listed earlier; -1 for the first."),
        ),
        errors=(*_READ_ERRORS, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="realitymesh.tile",
        summary="The triangles and the picture of one display tile, relative to the tile's origin.",
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=RealityMeshTileParams,
        result=RealityMeshTileResult,
        blobs=(
            BlobSpec("xyz", "<f4", "(n, 3)", "The vertices from the tile's origin, Godot axes, metres."),
            BlobSpec("normals", "<f4", "(n, 3)", "Unit normals, Godot axes."),
            BlobSpec("uvs", "<f4", "(n, 2)", "From the picture's top left corner, right and down, 0..1."),
            BlobSpec("indices", "<i4", "(3 t,)", "Three vertices a triangle, clockwise seen from outside."),
            BlobSpec("picture", "|u1", "(k,)", "The picture, a JPEG."),
        ),
        errors=(*_READ_ERRORS, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="realitymesh.pick",
        summary=(
            "The first point of the shown meshes' surfaces that a ray meets, with its own coordinates. The "
            "meshes themselves are searched, not only the tiles a view has loaded; one whose display tiles "
            "are not made yet is left out."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=RealityMeshPickParams,
        result=RealityMeshPickResult,
        errors=(*_READ_ERRORS, ErrorCode.BUSY),
    ),
)

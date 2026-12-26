"""Point clouds on the wire (T-314, docs/data-contracts/point-clouds.md): the clouds of the project, the tree
of a cloud's display tiles, one tile, the points at a cross-section, and the point under the pointer.

`POINTCLOUD_METHODS` joins the method table through `messages.FEATURE_METHODS`. All of them read: they change
no project. This module imports `spec.py` only.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import BlobSpec, ErrorCode, MethodSpec, Stability

_READ_ERRORS = (ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND)


class CloudClassDTO(msgspec.Struct, frozen=True):
    code: int  # the classification code, 0 to 255
    points: int


class CloudDTO(msgspec.Struct, frozen=True):
    """One cloud: one file of a `pointcloud` source."""

    id: str  # the object's id: what the other methods take as `cloud_id`
    source_id: str
    name: str  # the file's name without its extension
    key: str  # names the display tiles: it changes with the content and with the import settings
    points: int
    classes: tuple[CloudClassDTO, ...]  # by code
    colour: bool  # the points have a colour of their own
    intensity: tuple[float, float]  # the intensities 2 % and 98 % of the points are below; 0, 0 for none
    height: tuple[float, float]  # the lowest and the highest point, in the project's heights
    bounds: tuple[float, float, float, float, float, float]
    # min x, y, z, max x, y, z in Godot axes, relative to the base point
    shown: bool
    ready: bool  # the display tiles are in this computer's cache


class PointCloudListResult(msgspec.Struct, frozen=True):
    clouds: tuple[CloudDTO, ...]  # in the order of their sources


class PointCloudTilesParams(msgspec.Struct, frozen=True):
    cloud_id: str
    job_id: str | None = None


class PointCloudTilesResult(msgspec.Struct, frozen=True):
    cloud_id: str
    key: str
    tiles: int
    points: int
    started_revision: int = 0


class PointCloudTileParams(msgspec.Struct, frozen=True):
    cloud_id: str
    tile: int  # its index in `pointcloud.tiles`
    key: str = ""  # the key the tree came with; a tile of another key is refused, so a client lists again


class PointCloudTileResult(msgspec.Struct, frozen=True):
    cloud_id: str
    tile: int
    count: int
    origin: tuple[float, float, float]  # Godot axes relative to the base point, float64


class PointCloudSectionParams(msgspec.Struct, frozen=True):
    alignment_id: str  # an imported alignment or a design
    station: float
    distance_m: float = 0.25  # the points this close to the section, before and after it
    half_width_m: float = 25.0
    height_range_m: float = 30.0  # the points this far above and below the track's height
    limit: int = 20_000  # the most points returned
    hidden_classes: tuple[int, ...] = ()


class PointCloudSectionResult(msgspec.Struct, frozen=True):
    station: float
    datum: float  # the height the blob's heights are above
    count: int  # the points returned
    found: int  # the points there are; more than `count` when the limit thinned them
    pending: int  # the shown clouds whose display tiles are not made yet: their points are missing


class PointCloudPickParams(msgspec.Struct, frozen=True):
    origin: tuple[float, float, float]  # E, N, H in the project's coordinates
    direction: tuple[float, float, float]  # E, N, H; any length but 0
    aperture: float = 0.01  # how far aside a point may be, in metres per metre along the ray
    reach_m: float = 2000.0  # how far along the ray, for example to the ground behind
    hidden_classes: tuple[int, ...] = ()


class PickedPointDTO(msgspec.Struct, frozen=True):
    """A point of a cloud with its own coordinates, float64."""

    cloud_id: str
    source_id: str
    e: float
    n: float
    h: float
    distance_m: float  # along the ray
    class_code: int
    colour: tuple[int, int, int]
    intensity: int


class PointCloudPickResult(msgspec.Struct, frozen=True):
    point: PickedPointDTO | None  # None: no point there


_ATTRIBUTES = "Red, green, blue (0 to 255) and the classification code."
_INTENSITY = "The intensity as two bytes, the low one first, then two zero bytes."

POINTCLOUD_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="pointcloud.list",
        summary=(
            "The point clouds of the project: one per file of each `pointcloud` source, with its number of "
            "points, its classes and their counts, its bounds and whether its display tiles are made."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=PointCloudListResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="pointcloud.tiles",
        summary=(
            "The tree of a cloud's display tiles, coarse tiles first. Each point is in one tile, so a tile "
            "is drawn together with those above it. The tiles are kept in this computer's cache; when they "
            "are missing they are made again from the source's file, which takes a while and runs as a job."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=PointCloudTilesParams,
        result=PointCloudTilesResult,
        blobs=(
            BlobSpec(
                "origins", "<f8", "(n, 3)", "Each tile's origin, Godot axes relative to the base point."
            ),
            BlobSpec(
                "boxes", "<f4", "(n, 6)", "Each tile's bounds from its origin: min x, y, z, max x, y, z."
            ),
            BlobSpec(
                "node_boxes", "<f4", "(n, 6)", "The bounds of the tile and every tile below it, the same way."
            ),
            BlobSpec("spacings", "<f4", "(n,)", "The distance between neighbouring points, metres, about."),
            BlobSpec("counts", "<i4", "(n,)", "The points of each tile."),
            BlobSpec("parents", "<i4", "(n,)", "The tile above, always listed earlier; -1 for none."),
        ),
        errors=(*_READ_ERRORS, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="pointcloud.tile",
        summary="The points of one display tile, relative to the tile's origin.",
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=PointCloudTileParams,
        result=PointCloudTileResult,
        blobs=(
            BlobSpec("xyz", "<f4", "(n, 3)", "The points from the tile's origin, Godot axes, metres."),
            BlobSpec("colour", "|u1", "(n, 4)", _ATTRIBUTES),
            BlobSpec("intensity", "|u1", "(n, 4)", _INTENSITY),
        ),
        errors=(*_READ_ERRORS, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="pointcloud.section",
        summary=(
            "The points of the shown clouds close to a cross-section of an alignment, seen along the track: "
            "each as its offset (left positive) and its height. Every point of the scan is searched. Clouds "
            "whose display tiles are not made yet are left out and counted in `pending`."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=PointCloudSectionParams,
        result=PointCloudSectionResult,
        blobs=(
            BlobSpec(
                "points",
                "<f4",
                "(n, 3)",
                "Offset, height above `datum`, and the way along the track from the section, metres.",
            ),
            BlobSpec("colour", "|u1", "(n, 4)", _ATTRIBUTES),
            BlobSpec("intensity", "|u1", "(n, 4)", _INTENSITY),
        ),
        errors=(*_READ_ERRORS, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="pointcloud.pick",
        summary=(
            "The scan's point that a ray meets: of the points close to the ray, those of the nearest "
            "surface, and of these the one nearest to the ray, with its own coordinates. Every point of the "
            "shown clouds is searched, not only those a view has loaded."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=PointCloudPickParams,
        result=PointCloudPickResult,
        errors=(*_READ_ERRORS, ErrorCode.BUSY),
    ),
)

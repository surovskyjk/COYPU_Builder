"""The interoperability wire messages (ADR 0028 §6, T-228): the glTF scene export. `INTEROP_METHODS` joins the
method
table through `messages.FEATURE_METHODS`. The export is a job, and its handler lives in `gltf_views.py`. This
module
imports `spec.py` only."""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import ErrorCode, MethodSpec, Stability


class GltfExtentDTO(msgspec.Struct, frozen=True):
    """The area to export: a box (min E, min N, max E, max N) or a polygon of (E, N) pairs, in the project
    CRS.
    Exactly one of the two is given; a polygon needs the backend's `gis` extra."""

    box: tuple[float, float, float, float] | None = None
    polygon: tuple[tuple[float, float], ...] | None = None


class GltfCameraDTO(msgspec.Struct, frozen=True):
    """A camera in the client's axes, metres relative to the base point. `rotation` is a unit quaternion (x,
    y,
    z, w); the camera looks down its -Z axis."""

    name: str
    position: tuple[float, float, float]
    rotation: tuple[float, float, float, float]
    yfov_deg: float
    near: float
    far: float


class GltfSunDTO(msgspec.Struct, frozen=True):
    """The sun as a directional light (KHR_lights_punctual). `direction` points from the scene toward the sun,
    in the
    client's axes; `colour` is linear RGB."""

    direction: tuple[float, float, float]
    illuminance_lux: float
    colour: tuple[float, float, float] = (1.0, 1.0, 1.0)


class GltfExportParams(msgspec.Struct, frozen=True):
    path: str  # absolute output file outside the repository, ending in .glb (ADR 0010)
    variant: str | None = None  # the variant to export; null is the preferred one
    extent: GltfExtentDTO | None = None  # null: the variant's alignments' bounding box plus 200 m
    layers: tuple[str, ...] | None = (
        None  # null: every layer this version writes (terrain only with `terrain`)
    )
    terrain: bool = False  # the terrain tiles touching the extent, at the finest level
    cameras: tuple[GltfCameraDTO, ...] = ()
    sun: GltfSunDTO | None = None
    overwrite: bool = False  # True replaces an existing file
    job_id: str | None = None  # names the request for `job.cancel` and `job.progress` (T-163)


class GltfCountDTO(msgspec.Struct, frozen=True):
    reason: str
    count: int


class GltfExportResult(msgspec.Struct, frozen=True):
    path: str
    bytes: int
    nodes: int
    meshes: int
    primitives: int
    triangles: int
    materials: int
    cameras: int
    lights: int
    layers: tuple[str, ...]
    skipped: tuple[GltfCountDTO, ...] = ()  # what the export left out, by reason


_EXPORT_ERRORS = (
    ErrorCode.BAD_PARAMS,
    ErrorCode.NO_SESSION,
    ErrorCode.NO_PROJECT,
    ErrorCode.NOT_FOUND,
    ErrorCode.BUSY,
    ErrorCode.INTERNAL,
    ErrorCode.READ_ONLY,
)

INTEROP_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="gltf.export",
        summary=(
            "Write one binary glTF (GLB) of a variant's scene: the terrain at the finest level inside the "
            "extent "
            "(with `terrain`), the track meshes, the junction meshes and the placed objects, one node per "
            "entity "
            "with its id, IFC GlobalId, kind, status, stage, WBS code and lineage in its extras, shared "
            "meshes for "
            "repeated items, and optional cameras and a sun. Axes are the client's (x = E - E0, y = H - H0, "
            "z = -(N - N0), metres); the asset holds the CRS, the base point, the revision and the exporter. "
            "`path` must be absolute, outside the repository, end in .glb, and an existing file is "
            "replaced only "
            "when `overwrite` is true. The file is written beside its target and renamed on success. It "
            "writes "
            "nothing to the document."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=GltfExportParams,
        result=GltfExportResult,
        effects=("file_write",),
        errors=_EXPORT_ERRORS,
    ),
)
"""The interop methods (T-228). `gltf.export` is a job: its handler waits on the worker thread under the
request's
job token (ADR 0013 §8)."""

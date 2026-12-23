"""The interoperability wire messages (ADR 0028 §3 and §6): the glTF scene export (T-228) and the history
written as a build recipe (T-231 B). `INTEROP_METHODS` joins the method table through
`messages.FEATURE_METHODS`. The export is a job, and its handler lives in `gltf_views.py`; the recipe's
handler lives in `recipes/export_recipe.py`. This module imports `spec.py` only."""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import ErrorCode, ExportIssueDTO, MethodSpec, Stability


class GltfAlongDTO(msgspec.Struct, frozen=True):
    """A stretch of an alignment (T-291): the box around it, widened by `margin_m`."""

    alignment_id: str  # a design of the variant
    station_from: float | None = None  # absolute metres; null is the alignment's start
    station_to: float | None = None  # null is its end
    margin_m: float = 200.0  # 0 to 5000


class GltfExtentDTO(msgspec.Struct, frozen=True):
    """The area to export: a box (min E, min N, max E, max N) or a polygon of (E, N) pairs, in the project
    CRS, or a stretch of an alignment. Exactly one of the three is given; a polygon needs the backend's `gis`
    extra."""

    box: tuple[float, float, float, float] | None = None
    polygon: tuple[tuple[float, float], ...] | None = None
    along: GltfAlongDTO | None = None


class GltfCameraDTO(msgspec.Struct, frozen=True):
    """A camera in the client's axes, metres relative to the base point. `rotation` is a unit quaternion (x,
    y, z, w); the camera looks down its -Z axis."""

    name: str
    position: tuple[float, float, float]
    rotation: tuple[float, float, float, float]
    yfov_deg: float
    near: float
    far: float


class GltfSunDTO(msgspec.Struct, frozen=True):
    """The sun as a directional light (KHR_lights_punctual). `direction` points from the scene toward the sun,
    in the client's axes; `colour` is linear RGB."""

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
    issues: tuple[ExportIssueDTO, ...] = ()  # the same as sentences, with the entities (T-291)


_EXPORT_ERRORS = (
    ErrorCode.BAD_PARAMS,
    ErrorCode.NO_SESSION,
    ErrorCode.NO_PROJECT,
    ErrorCode.NOT_FOUND,
    ErrorCode.BUSY,
    ErrorCode.INTERNAL,
    ErrorCode.READ_ONLY,
)


class HistoryExportRecipeParams(msgspec.Struct, frozen=True):
    path: str  # absolute recipe file outside the repository, ending in .yaml or .yml (ADR 0010)
    overwrite: bool = False  # True replaces an existing recipe file


class HistoryExportRecipeResult(msgspec.Struct, frozen=True):
    path: str
    entries: int  # the history entries written, 1 to the cursor
    steps: (
        int  # the steps of the recipe: one per entry, and a variant's activation where the entries change it
    )
    files: tuple[str, ...] = ()  # the files written beside the recipe, relative to its folder
    literal_ids: int = (
        0  # ids an earlier step made that stay literal: only a build with the app's seed has them
    )


_RECIPE_ERRORS = (
    ErrorCode.BAD_PARAMS,
    ErrorCode.NO_SESSION,
    ErrorCode.NO_PROJECT,
    ErrorCode.BUSY,
    ErrorCode.INTERNAL,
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
    MethodSpec(
        name="history.export_recipe",
        summary=(
            "Write the applied history (entries 1 to the cursor) as a build recipe `coypu/build/1` (ADR 0028 "
            "§3): each entry one step with its stored params, the variant activated before an entry made in "
            "another one, and an id an earlier entry made written as that step's symbol (`$s<seq>`; "
            "`$s<seq>#<n>` for the n-th id of a step that made several, which needs the app's seed; "
            "`$variant/$row` for a variant's copy of a row; `$base` for the Base variant). The files "
            "an import read and the definitions a command took as text are written beside the recipe under "
            "`files/<sha256>.<ext>` and named with `{file: ...}`. An untracked entry refuses the export with "
            "`recipe.untracked_entry`. `path` must be absolute, outside the repository, end in .yaml or "
            ".yml, and an existing file is replaced only when `overwrite` is true. It writes nothing to the "
            "document."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=HistoryExportRecipeParams,
        result=HistoryExportRecipeResult,
        effects=("file_write",),
        errors=_RECIPE_ERRORS,
    ),
)
"""The interop methods (T-228, T-231 B). `gltf.export` is a job: its handler waits on the worker thread under
the request's job token (ADR 0013 §8). `history.export_recipe` reads the journal on a worker thread."""

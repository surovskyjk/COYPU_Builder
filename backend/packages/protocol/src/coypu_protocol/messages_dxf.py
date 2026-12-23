"""The DXF exchange beyond the base-map import and the sheets (T-283): the preview of a drawing before it is
attached, the state of the attached files, the model written as one DXF, and a drawn line made a design.

`DXF_METHODS` joins the method table through `messages.FEATURE_METHODS`. Coordinates are in the project CRS
(E, N, metres). This module imports `spec.py` only.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import BlobSpec, ErrorCode, ExportObjectDTO, MethodSpec, Stability

# --- the model as one DXF ---


class ModelDxfLayerDTO(msgspec.Struct, frozen=True):
    """A layer of the model file. `key` says what it holds; the name and the colour are the user's."""

    key: str
    name: str
    colour: str  # "#rrggbb"
    on: bool = True  # False leaves the content out


class ModelDxfLayersParams(msgspec.Struct, frozen=True):
    language: str = "en"  # "en" or "cs": the language of the default names


class ModelDxfLayersResult(msgspec.Struct, frozen=True):
    layers: tuple[ModelDxfLayerDTO, ...]


class ModelDxfExportParams(msgspec.Struct, frozen=True):
    path: str  # absolute, outside the repository, ending in .dxf
    dimension: str = "2d"  # "2d": every height 0; "3d": true heights
    variant: str | None = None  # null: the active variant
    alignment_id: str | None = None  # one design with what stands on it; null: the whole variant
    station_from: float | None = None  # with `alignment_id`: its range, absolute metres
    station_to: float | None = None
    layers: tuple[ModelDxfLayerDTO, ...] | None = None  # null: the defaults of `export.model_dxf_layers`
    tolerance_m: float = 0.002  # the chord tolerance of transitions and offset lines, 0.0005 to 0.1
    stationing_m: float = 100.0  # the spacing of the station texts
    contour_interval_m: float = 1.0  # the contours, where their layer is on
    margin_m: float = 50.0  # the ground beyond the alignments that contours and triangles cover
    language: str = "en"  # the decimal sign of the texts and the default layer names
    overwrite: bool = False
    time: str | None = None  # ISO 8601: fixes the file's dates; null is now
    job_id: str | None = None  # names the request for `job.cancel` and `job.progress`


class ModelDxfWrittenDTO(msgspec.Struct, frozen=True):
    key: str  # a layer key; a corridor's break lines are `corridor`
    name: str
    entities: int


class ModelDxfLeftOutDTO(msgspec.Struct, frozen=True):
    """What the file does not hold and why: `key` is a message key, `name` the entity's where it has one."""

    key: str
    message: str
    name: str = ""
    count: int = 1
    args: dict[str, str | int | float] = msgspec.field(default_factory=dict)
    objects: tuple[ExportObjectDTO, ...] = ()  # the entities, the first 100 of them (T-291)


class ModelDxfExportResult(msgspec.Struct, frozen=True):
    path: str
    bytes: int
    entities: int
    written: tuple[ModelDxfWrittenDTO, ...]
    left_out: tuple[ModelDxfLeftOutDTO, ...]


# --- the attached drawings ---


class DxfPreviewParams(msgspec.Struct, frozen=True):
    path: str  # absolute
    horizontal_crs: str | None = None  # null: the project's
    coordinate_order: str = "auto"
    drawing_unit_m: float | None = None  # null: the drawing's own unit
    placement: tuple[float, float, float, float] | None = None  # the drawing's move, `settings.placement`


class DxfPreviewLayerDTO(msgspec.Struct, frozen=True):
    name: str
    colour: tuple[int, int, int]
    entities: int  # the lines, points and texts read from it, blocks expanded
    lines: int
    points: int
    texts: int


class DxfPreviewResult(msgspec.Struct, frozen=True):
    """The drawing as it would be placed. The picture's lines are thinned to `lines_drawn` of `lines`;
    `distance_m` is the gap between the drawing's box and the designs' box, null without a design."""

    unit: str  # "millimetres", "metres"… or "unknown"
    layers: tuple[DxfPreviewLayerDTO, ...]
    extent: tuple[float, float, float, float]  # E0, N0, E1, N1 in the project CRS
    origin: tuple[float, float]  # what the blobs' positions are relative to
    lines: int
    lines_drawn: int
    distance_m: float | None = None
    height_from_file: bool = False  # some height in the file is not zero


class DxfFileDTO(msgspec.Struct, frozen=True):
    source_id: str
    path: str
    state: str  # "same", "changed", "missing", or "unknown" where a saved project kept the name only


class DxfFilesParams(msgspec.Struct, frozen=True):
    pass


class DxfFilesResult(msgspec.Struct, frozen=True):
    files: tuple[DxfFileDTO, ...]


class DxfPlacementParams(msgspec.Struct, frozen=True):
    """One or two pairs, each E, N of a point as the drawing shows it now and E, N of where it belongs."""

    source_id: str
    pairs: tuple[tuple[float, float, float, float], ...]
    keep_size: bool = False  # true: shift and turn only
    snap_m: float = 0.0  # each first point goes to the drawing's nearest vertex within this distance


class DxfPlacementResult(msgspec.Struct, frozen=True):
    """`placement` is what `settings.placement` takes: the source's own move and then the new one. The shift
    is that of the first point, the turn is counter-clockwise."""

    placement: tuple[float, float, float, float]
    shift_m: float
    turn_deg: float
    scale: float
    snapped: tuple[tuple[float, float], ...]  # the first points, as they were used
    error_m: float  # how far the second points are missed, 0 unless `keep_size`


# --- a drawn line as a design ---


class DxfLineElementDTO(msgspec.Struct, frozen=True):
    kind: str  # "line" or "arc"
    length_m: float
    radius_m: float | None = None  # positive to the left, negative to the right


class DxfLineAtParams(msgspec.Struct, frozen=True):
    """The base-map line nearest a point, or the line `key` of `source_id`, and how it reads as a design."""

    e: float | None = None
    n: float | None = None
    radius_m: float = 5.0
    source_id: str | None = None
    key: str | None = None
    tolerance_m: float = 0.02  # how far a fitted element may lie from the line's vertices, 0.001 to 1


class DxfLineAtResult(msgspec.Struct, frozen=True):
    found: bool
    source_id: str = ""
    key: str = ""
    layer: str = ""
    length_m: float = 0.0
    elements: tuple[DxfLineElementDTO, ...] = ()
    pis: int = 0
    deviation_m: float = 0.0  # the largest distance between the line and the design's axis
    points: tuple[tuple[float, float, float], ...] = ()  # the design's axis, E, N, H, for a ghost
    problem: str = ""  # a message key when the line cannot be a design
    problem_text: str = ""
    problem_args: dict[str, str | int | float] = msgspec.field(default_factory=dict)


class DesignFromLineParams(msgspec.Struct, frozen=True):
    source_id: str
    key: str
    name: str = ""  # empty: the line's layer
    tolerance_m: float = 0.02
    reverse: bool = False  # True runs the stations from the line's end
    station_start: float = 0.0
    template: str | None = None  # the design template; null is the project's


class DesignFromLineResult(msgspec.Struct, frozen=True):
    design_id: str
    revision: int
    elements: tuple[DxfLineElementDTO, ...]
    pis: int
    deviation_m: float


_READ = (ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND)

DXF_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="export.model_dxf_layers",
        summary=(
            "The layers a model DXF can hold (`export.model_dxf`), each with its key, its default name in "
            "`language` and its colour; `on` is false for the ground, which is written only when asked."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ModelDxfLayersParams,
        result=ModelDxfLayersResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.BAD_PARAMS),
    ),
    MethodSpec(
        name="export.model_dxf",
        summary=(
            "Write the model as one DXF release 2018 in true coordinates, with no sheet: the alignments as "
            "lines, arcs and transitions in chords within `tolerance_m`, their station texts, rails and "
            "track centre lines, corridor break lines and earthwork toes, structure outlines, junctions, the "
            "objects as blocks with attributes (NAME, TYPE, STATION, TRACK, ID), names, and the ground's "
            "contours or triangles where their layers are on. `layers` names, colours and switches the "
            "layers. The reply counts what was written by layer and names what was left out. A job; a cancel "
            "leaves no file. It changes nothing in the document."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ModelDxfExportParams,
        result=ModelDxfExportResult,
        effects=("file_write",),
        errors=(*_READ, ErrorCode.BUSY, ErrorCode.INTERNAL),
    ),
    MethodSpec(
        name="dxf.preview",
        summary=(
            "Read a DXF drawing as a base-map import would place it, without importing it: its layers with "
            "their entity counts and colours, its unit, its extent in the project CRS, and thinned lines for "
            "a small plan picture, with the axes of the active variant's designs."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=DxfPreviewParams,
        result=DxfPreviewResult,
        blobs=(
            BlobSpec("xy", "<f4", "(n, 2)", "The drawing's thinned lines, E and N relative to `origin`."),
            BlobSpec("counts", "<i4", "(lines_drawn,)", "The vertices of each line."),
            BlobSpec("layer", "<i4", "(lines_drawn,)", "The index in `layers` of each line."),
            BlobSpec("design_xy", "<f4", "(m, 2)", "The designs' axes, E and N relative to `origin`."),
            BlobSpec("design_counts", "<i4", "(designs,)", "The vertices of each design's axis."),
        ),
        errors=(*_READ, ErrorCode.CRS_REQUIRED, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="dxf.files",
        summary=(
            "The files of the project's DXF sources and whether each is as it was imported: `same`, "
            "`changed` (its content differs) or `missing`."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=DxfFilesParams,
        result=DxfFilesResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="dxf.placement",
        summary=(
            "The move of an attached drawing by one or two picked point pairs: a shift, or a shift, a turn "
            "and a scale. The reply's `placement` goes into the settings of an `import.run` with "
            "`reimport_of`, which moves the drawing. It changes nothing."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=DxfPlacementParams,
        result=DxfPlacementResult,
        errors=(*_READ, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="dxf.line_at",
        summary=(
            "The drawn line nearest a point (within `radius_m`), or the line `key` of `source_id`, read as "
            "straights and arcs within `tolerance_m`: its elements, its number of PIs, the largest deviation "
            "of the design from the line, and the axis for a ghost. Changes nothing."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=DxfLineAtParams,
        result=DxfLineAtResult,
        errors=(*_READ, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="design.from_line",
        summary=(
            "Make a design from a drawn line of a base map: its straights and arcs become PIs and radii "
            "within `tolerance_m`. The profile runs level or along the ground between its ends, as a design "
            "drawn through points gets it. One history entry; undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DesignFromLineParams,
        result=DesignFromLineResult,
        errors=(*_READ, ErrorCode.READ_ONLY, ErrorCode.BUSY),
    ),
)

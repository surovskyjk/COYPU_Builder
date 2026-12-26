"""The drawings' wire messages (T-215 B, ADR 0023 §2 and §9, contracts 15 and 16): the sheet sets and sheets
of a variant, their viewports, the definitions (`drawing.templates`, `drawing.import_definition`), the
composed sheet (`drawing.compose`) and the bundled font (`drawing.font`). `DRAWINGS_METHODS` joins the method
table through `messages.FEATURE_METHODS`. This module imports `spec.py` only.

Paper measures are millimetres from the paper's bottom-left corner; a `drawing.compose` answer sends them as
float32 (contract 16). A null member of a `*.set` method leaves that member as it is.
"""

from __future__ import annotations

from typing import Any

import msgspec

from coypu_protocol.spec import BlobSpec, ErrorCode, MethodSpec, Stability

# --- sheet sets and sheets ----------------------------------------------------------------------------------


class SheetSetCreateParams(msgspec.Struct, frozen=True):
    name: str  # 1 to 200 characters after trimming
    variant: str | None = None  # the variant it is made in; null is the active variant
    fields: dict[str, str] | None = None  # the set's user fields, by key


class SheetSetSetParams(msgspec.Struct, frozen=True):
    sheet_set_id: str
    name: str | None = None
    fields: dict[str, str] | None = None  # replaces the whole mapping when given


class SheetSetTitleBlockParams(msgspec.Struct, frozen=True):
    """The title-block values a set gives its sheets (T-263, contract 1), by field key: each given key is set,
    an empty value clears it, and a key not given is kept. A sheet's own value wins over the set's. Not
    `sheet.code`, which is each sheet's own; `sheet.date` (the date of issue of a sheet with no revision row)
    is an ISO date, YYYY-MM-DD."""

    sheet_set_id: str
    title_block: dict[str, str]


class SheetSetDeleteParams(msgspec.Struct, frozen=True):
    sheet_set_id: str  # its sheets are deleted with it, in the same command


class SheetSetListParams(msgspec.Struct, frozen=True):
    variant: str | None = None


class SheetSetIdResult(msgspec.Struct, frozen=True):
    sheet_set_id: str


class SheetSetDeleteResult(msgspec.Struct, frozen=True):
    sheet_set_id: str
    sheets: int  # the sheets deleted with it


class SheetSummaryDTO(msgspec.Struct, frozen=True):
    id: str
    number: int
    title: str
    position: int  # from 0, in the set's order
    template: str  # the SHA-256 of the sheet's template
    template_name: str  # the template's name
    viewports: int
    stale: bool  # no composition of the sheet's current content is cached (contract 17)


class SheetSetDTO(msgspec.Struct, frozen=True):
    id: str
    name: str
    fields: dict[str, str]
    sheets: tuple[SheetSummaryDTO, ...]


class SheetSetListResult(msgspec.Struct, frozen=True):
    sets: tuple[SheetSetDTO, ...]


class SheetCreateParams(msgspec.Struct, frozen=True):
    sheet_set_id: str
    title: str  # 1 to 200 characters
    template: str  # a built-in name (`a1_landscape`, ...) or the SHA-256 of a `sheet/1` the project holds
    style: str  # a built-in name (`neutral`, `neutral_cs`) or the SHA-256 of a `drawing_style/1`
    number: int | None = None  # the next number of the set when null; a taken one is refused
    fields: dict[str, str] | None = None
    position: int | None = None  # the place in the set, from 0; the last when null


class RevisionDTO(msgspec.Struct, frozen=True):
    rev: str  # up to 16 characters
    date: str  # an ISO date, YYYY-MM-DD
    description: str = ""
    by: str = ""


class MarkDTO(msgspec.Struct, frozen=True):
    """A mark drawn on the sheet itself, in paper millimetres (T-284): a revision cloud, a detail callout or a
    note with a leader."""

    id: str  # unique in the sheet, 1 to 64 characters
    kind: str  # "cloud", "callout" or "note"
    at: tuple[float, float]  # where its text stands
    rect: tuple[float, float, float, float] | None = None  # what a cloud or a callout encloses: x, y, w, h
    point: tuple[float, float] | None = None  # what a note points at
    text: str = ""  # the cloud's revision (empty: the sheet's latest), the callout's name, the note
    shape: str = "rect"  # a callout's shape, "rect" or "circle"
    target_sheet: str | None = None  # the sheet a callout names, and a viewport of it
    target_viewport: str | None = None


class SheetUpdateParams(msgspec.Struct, frozen=True):
    sheet_id: str
    title: str | None = None
    number: int | None = None
    template: str | None = None  # as `sheet.create`
    style: str | None = None
    fields: dict[str, str] | None = None
    revisions: tuple[RevisionDTO, ...] | None = None  # replaces the revision rows when given
    marks: tuple[MarkDTO, ...] | None = None  # replaces the clouds, callouts and notes when given (T-284)


class SheetIdParams(msgspec.Struct, frozen=True):
    sheet_id: str


class SheetReorderParams(msgspec.Struct, frozen=True):
    sheet_set_id: str
    sheet_ids: tuple[str, ...]  # every sheet of the set, in the new order


class SheetIdResult(msgspec.Struct, frozen=True):
    sheet_id: str
    number: int | None = None


class SheetReorderResult(msgspec.Struct, frozen=True):
    sheet_set_id: str
    sheet_ids: tuple[str, ...]


# --- viewports ----------------------------------------------------------------------------------------------


class TargetDTO(msgspec.Struct, frozen=True):
    """A viewport's target. `kind` is `alignment_range` (alignment_id, s_from, s_to), `world_box` (e0, n0, e1,
    n1), `stations` (alignment_id, stations) or `none`."""

    kind: str
    alignment_id: str | None = None
    s_from: float | None = None
    s_to: float | None = None
    stations: tuple[float, ...] | None = None
    e0: float | None = None
    n0: float | None = None
    e1: float | None = None
    n1: float | None = None


class StageFilterDTO(msgspec.Struct, frozen=True):
    stage_id: str
    mode: str  # `only` or `up_to`


class AnchorDTO(msgspec.Struct, frozen=True):
    """A dimension's anchor: `kind` is `track` (track_id, s, y, h) or `world` (e, n, h)."""

    kind: str
    track_id: str | None = None
    s: float | None = None
    y: float | None = None
    e: float | None = None
    n: float | None = None
    h: float | None = None


class DimensionDTO(msgspec.Struct, frozen=True):
    id: str
    kind: str  # linear_horizontal, linear_vertical, linear_aligned, radius, angle, offset or station
    points: tuple[AnchorDTO, ...]
    offset_mm: float
    text: str | None = None


class LabelOverrideDTO(msgspec.Struct, frozen=True):
    offset_mm: tuple[float, float] | None = None
    rotation_rad: float | None = None
    hidden: bool = False


class ViewportDTO(msgspec.Struct, frozen=True):
    kind: str  # plan, profile, cross_section, detail, schematic, wiring_scheme, legend or notes
    rect: tuple[float, float, float, float]  # x, y, w, h in paper millimetres
    scale_n: int
    vertical_n: int | None = None
    target: TargetDTO = msgspec.field(default_factory=lambda: TargetDTO(kind="none"))
    orientation: str | float = "along_alignment"  # along_alignment, north_up or an angle in degrees
    layers: tuple[str, ...] = ()
    statuses: tuple[str, ...] = ()
    stage: StageFilterDTO | None = None
    dimensions: tuple[DimensionDTO, ...] = ()
    label_overrides: dict[str, LabelOverrideDTO] = msgspec.field(default_factory=dict)
    options: dict[str, Any] = msgspec.field(default_factory=dict)
    id: str = (
        ""  # the sheet names a viewport's id: `viewport.add` ignores this and replies with the id it made
    )


class SheetDTO(msgspec.Struct, frozen=True):
    id: str
    variant_id: str
    sheet_set_id: str
    position: int
    number: int
    title: str
    template: str
    style: str
    fields: dict[str, str]
    revisions: tuple[RevisionDTO, ...]
    viewports: tuple[ViewportDTO, ...]
    next_viewport: int
    marks: tuple[MarkDTO, ...] = ()


class ViewportAddParams(msgspec.Struct, frozen=True):
    sheet_id: str
    viewport: ViewportDTO


class ViewportIdResult(msgspec.Struct, frozen=True):
    sheet_id: str
    viewport_id: str


class ViewportSetParams(msgspec.Struct, frozen=True):
    """A partial change: a null member is left as it is. `clear_stage` and `clear_vertical` remove the stage
    filter or the vertical scale, which a null cannot name."""

    sheet_id: str
    viewport_id: str
    kind: str | None = None
    rect: tuple[float, float, float, float] | None = None
    scale_n: int | None = None
    vertical_n: int | None = None
    clear_vertical: bool = False
    target: TargetDTO | None = None
    orientation: str | float | None = None
    layers: tuple[str, ...] | None = None
    statuses: tuple[str, ...] | None = None
    stage: StageFilterDTO | None = None
    clear_stage: bool = False
    dimensions: tuple[DimensionDTO, ...] | None = None
    label_overrides: dict[str, LabelOverrideDTO] | None = None
    options: dict[str, Any] | None = None


class ViewportDeleteParams(msgspec.Struct, frozen=True):
    sheet_id: str
    viewport_id: str


# --- definitions --------------------------------------------------------------------------------------------


class UserFieldDTO(msgspec.Struct, frozen=True):
    key: str
    label: str


class TemplateDTO(msgspec.Struct, frozen=True):
    hash: str
    kind: str  # sheet, drawing_style or drawing_set
    name: str
    builtin: bool  # the hash of a built-in definition of the catalogue
    paper: str | None = None  # the paper size, for a sheet: `A1 landscape`, or `297 x 1189 mm`
    user_fields: tuple[UserFieldDTO, ...] = ()
    layers: tuple[str, ...] = ()  # the layers, for a style, in drawing order
    # The language a built-in style or set writes its labels and titles in, `en` or `cs` (T-315); else null.
    language: str | None = None


class DrawingTemplatesResult(msgspec.Struct, frozen=True):
    templates: tuple[TemplateDTO, ...]


class DrawingImportParams(msgspec.Struct, frozen=True):
    text: str  # a `coypu/sheet/1`, `coypu/drawing_style/1` or `coypu/drawing_set/1` file


class DrawingImportResult(msgspec.Struct, frozen=True):
    hash: str
    kind: str
    name: str
    builtin: bool


class DrawingComposeParams(msgspec.Struct, frozen=True):
    sheet_id: str
    job_id: str | None = None  # names the request for `job.cancel` and `job.progress` (T-163)


class LayerDTO(msgspec.Struct, frozen=True):
    name: str
    pen: str
    protect: bool
    plot: bool
    max_n: int | None = None


class PenDTO(msgspec.Struct, frozen=True):
    name: str
    width_mm: float
    colour: str
    linetype: str | None = None
    cap: str = "butt"
    join: str = "miter"


class ViewportInfoDTO(msgspec.Struct, frozen=True):
    id: str
    kind: str
    rect: tuple[float, float, float, float]
    scale_n: int
    vertical_n: int | None = None


class PathDTO(msgspec.Struct, frozen=True):
    """A polyline or a filled polygon. Its points are the next `count` rows of blob `points`."""

    layer: str
    colour: str
    width_mm: float
    viewport: str | None  # the viewport the path is clipped to; null on the paper
    closed: bool
    filled: bool
    count: int
    key: str | None = None


class TextDTO(msgspec.Struct, frozen=True):
    text: str
    origin: tuple[float, float]  # the start of the baseline, from `text_origin`
    em_mm: float
    rotation: float
    face: str
    colour: str
    viewport: str | None = None
    key: str | None = None
    anchor: tuple[float, float] | None = None  # a placed label's request anchor


class ImageDTO(msgspec.Struct, frozen=True):
    viewport: str | None
    quad: tuple[float, float, float, float, float, float, float, float]  # four corners, paper mm
    blob: str  # the PNG bytes, in blob `image_<index>`


class UnplacedDTO(msgspec.Struct, frozen=True):
    key: str | None
    viewport_id: str
    text: str


class DrawingIssueDTO(msgspec.Struct, frozen=True):
    """A keyed drawing issue (ADR 0019 §2): `message` is the English of `key` with `args`, from the drawing
    keys' table (T-254)."""

    key: str
    message: str
    args: dict[str, str | int | float] = msgspec.field(default_factory=dict)
    viewport_id: str | None = None


class DrawingComposeResult(msgspec.Struct, frozen=True):
    sheet_id: str
    digest: str  # the composed sheet's SHA-256 (contract 3)
    content_key: str  # the content the composition was made from (contract 17)
    cached: bool  # the answer came from the cache
    paper: tuple[float, float]
    layers: tuple[LayerDTO, ...]
    pens: tuple[PenDTO, ...]
    viewports: tuple[ViewportInfoDTO, ...]
    paths: tuple[PathDTO, ...]
    texts: tuple[TextDTO, ...]
    images: tuple[ImageDTO, ...]
    unplaced: tuple[UnplacedDTO, ...]
    issues: tuple[DrawingIssueDTO, ...]


class DrawingFontParams(msgspec.Struct, frozen=True):
    face: str  # `regular` or `bold`


class DrawingFontResult(msgspec.Struct, frozen=True):
    family: str
    face: str


class DrawingPickParams(msgspec.Struct, frozen=True):
    sheet_id: str
    viewport_id: str
    x_mm: float  # paper millimetres from the paper's bottom-left corner
    y_mm: float
    snap: bool = True
    radius_mm: float = 2.0  # the snap radius on paper, > 0


class DrawingPickResult(msgspec.Struct, frozen=True):
    anchor: AnchorDTO  # a `track` anchor when a track axis lies within 20 mm of paper, else a `world` one
    snapped: str  # `key_point`, `vertex`, `line` or `none`
    paper: tuple[float, float]  # the snapped paper point (the click when nothing was snapped)


# --- T-220: drawing sets and the export ---------------------------------------------------------------------


class DrawingGenerateSetParams(msgspec.Struct, frozen=True):
    drawing_set: str  # a built-in set's name (`default`) or the SHA-256 of a held `drawing_set/1`
    alignment: str  # the design the set draws
    s_from: float  # absolute stations, metres
    s_to: float
    name: str | None = None  # the set's name; null is the definition's name
    variant: str | None = None  # the variant the set is made in; null is the active variant
    replace: str | None = None  # a set of the variant to regenerate: its sheets keep their codes (T-263)
    # True adds an index sheet after the cover: the list of the sheets, the project data and a key plan
    # (T-284). Null adds one when the set replaced has one.
    index_sheet: bool | None = None


class DrawingGenerateSetResult(msgspec.Struct, frozen=True):
    sheet_set_id: str
    sheet_ids: tuple[str, ...]  # in the set's order
    issues: tuple[DrawingIssueDTO, ...]  # what the plan met (a strip cut, a detail cut, no sections)


class DrawingExportParams(msgspec.Struct, frozen=True):
    path: str  # absolute, outside the repository, in an existing folder
    format: str  # "pdf", "dxf", "svg" or "png"
    sheet_ids: tuple[str, ...] = ()  # the sheets in this order; empty takes the sheets of `sheet_set_id`
    sheet_set_id: str | None = None
    overwrite: bool = False  # True replaces existing files
    time: str | None = None  # ISO 8601: fixes every date in the files; null is now
    job_id: str | None = None  # names the request for `job.cancel` and `job.progress` (T-163)
    dpi: int = 300  # the resolution of a PNG: 150, 300 or 600 dots per inch (T-284)


class DrawingExportIssueDTO(msgspec.Struct, frozen=True):
    """An issue of one exported sheet, keyed as `DrawingIssueDTO` is, with its English `message` (T-254)."""

    sheet_id: str
    key: str
    message: str
    args: dict[str, str | int | float] = msgspec.field(default_factory=dict)


class DrawingExportResult(msgspec.Struct, frozen=True):
    files: tuple[str, ...]  # every file written: the target, the SVG per sheet, the DXF's images
    sheets: int
    unplaced: int  # the labels the sheets could not place, over all sheets
    issues: tuple[DrawingExportIssueDTO, ...]


_WRITE_ERRORS = (
    ErrorCode.NO_SESSION,
    ErrorCode.NO_PROJECT,
    ErrorCode.BAD_PARAMS,
    ErrorCode.NOT_FOUND,
    ErrorCode.READ_ONLY,
    ErrorCode.INTERNAL,
)
_READ_ERRORS = (ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND)

DRAWINGS_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="sheet_set.create",
        summary=(
            "Make a sheet set in a variant (the active one when `variant` is null): its name and its user "
            "fields. One history entry; undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=SheetSetCreateParams,
        result=SheetSetIdResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="sheet_set.set",
        summary="Change a sheet set's name or its user fields. One history entry; undoable.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=SheetSetSetParams,
        result=SheetSetIdResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="sheet_set.set_title_block",
        summary=(
            "Fill a sheet set's title block once for all its sheets (T-263): each field of `title_block` is "
            "set, an empty value clears it, and a field not given is kept. A sheet's own value wins over the "
            "set's, and an empty one takes the set's. `sheet.code` is refused "
            "(`sheet_set.title_block_code`), and `sheet.date` must be an ISO date. One history entry; "
            "undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=SheetSetTitleBlockParams,
        result=SheetSetIdResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="sheet_set.delete",
        summary=(
            "Delete a sheet set and its sheets in the same command. One history entry; undoable (the sheets "
            "come back with it)."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=SheetSetDeleteParams,
        result=SheetSetDeleteResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="sheet_set.list",
        summary=(
            "List the sheet sets of a variant with their sheets: id, number, title, position, template, "
            "viewport "
            "count, and `stale` when no composition of the sheet's current content is cached."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=SheetSetListParams,
        result=SheetSetListResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="sheet.create",
        summary=(
            "Make a sheet in a set. Its template and style are a built-in name or the hash of a definition "
            "the "
            "project holds; a built-in one is embedded by hash when first used. The number defaults to the "
            "next "
            "in the set and a taken one is refused with `sheet.number_taken`. One history entry; undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=SheetCreateParams,
        result=SheetIdResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="sheet.set",
        summary=(
            "Change a sheet's title, number, template, style, title-block fields or revision rows. One "
            "history "
            "entry; undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=SheetUpdateParams,
        result=SheetIdResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="sheet.delete",
        summary="Delete a sheet and its viewports. One history entry; undoable.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=SheetIdParams,
        result=SheetIdResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="sheet.reorder",
        summary=(
            "Give a set's sheets a new order: `sheet_ids` must name every sheet of the set. The positions "
            "are "
            "rewritten. One history entry; undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=SheetReorderParams,
        result=SheetReorderResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="sheet.get",
        summary="A sheet's record with its viewports.",
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=SheetIdParams,
        result=SheetDTO,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="viewport.add",
        summary=(
            "Add a viewport to a sheet; it takes the next id `v<n>` of the sheet. One history entry; "
            "undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ViewportAddParams,
        result=ViewportIdResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="viewport.set",
        summary=(
            "Change members of a viewport, partially (see `ViewportSetParams`). One history entry; undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ViewportSetParams,
        result=ViewportIdResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="viewport.delete",
        summary="Delete a viewport of a sheet. One history entry; undoable.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ViewportDeleteParams,
        result=ViewportIdResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="drawing.templates",
        summary=(
            "The built-in and the embedded definitions: each `sheet/1`, `drawing_style/1` and "
            "`drawing_set/1` by "
            "hash, with its name, whether it is built in, its paper, its user fields (a template) or its "
            "layers "
            "(a style)."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=DrawingTemplatesResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.INTERNAL),
    ),
    MethodSpec(
        name="drawing.import_definition",
        summary=(
            "Import one of the three definition kinds, by its `schema`. It is stored by the SHA-256 of its "
            "text, so "
            "a changed built-in imports under a new hash. A refusal names the key, the line and the "
            "column. One "
            "history entry, when the hash is new; undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DrawingImportParams,
        result=DrawingImportResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="drawing.compose",
        summary=(
            "Compose a sheet into paper millimetres: the frame, the title block, the viewports, the labels "
            "and the "
            "annotation, with every dash, hatch and symbol already expanded, so a client draws only lines, "
            "polygons, "
            "texts and images. The answer comes from the cache when the sheet's content is unchanged "
            "(`cached`). A "
            "newer request for the same sheet cancels this one. A sheet over 2 million points is refused "
            "with "
            "`drawing.too_large`."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=DrawingComposeParams,
        result=DrawingComposeResult,
        blobs=(
            BlobSpec(
                "points",
                "<f4",
                "(n, 2)",
                "Paper points in millimetres, the points of each path in `paths` in order, `count` rows "
                "each.",
            ),
            BlobSpec(
                "image_<i>",
                "|u1",
                "(bytes,)",
                "The PNG bytes of image `i` of `images`, one blob per image.",
            ),
        ),
        errors=(*_READ_ERRORS, ErrorCode.BUSY, ErrorCode.CANCELLED, ErrorCode.DEADLINE, ErrorCode.INTERNAL),
    ),
    MethodSpec(
        name="drawing.font",
        summary=(
            "The bundled font's TrueType bytes (blob `font`, as `|u1`) for a face (`regular` or `bold`). "
            "The SHA-256 "
            "of the bytes is the package file's."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=DrawingFontParams,
        result=DrawingFontResult,
        blobs=(BlobSpec("font", "|u1", "(bytes,)", "The TrueType file of the face, byte for byte."),),
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.INTERNAL),
    ),
    MethodSpec(
        name="drawing.pick",
        summary=(
            "The dimension anchor at a paper position of a plan viewport. The point is snapped within "
            "`radius_mm` to the composed sheet, first to a key point, then to a vertex, then to a line "
            "(`snapped`), and mapped to the model through the viewport's transform. It answers a track "
            "anchor on the nearest track whose axis lies within 20 mm of paper, else a world anchor. It "
            "reads the cached composition only: a sheet whose current composition is not cached (never "
            "composed, or edited since) is refused with `E_NOT_FOUND` (`drawing.pick_not_composed`), and "
            "the client composes it first with `drawing.compose`."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=DrawingPickParams,
        result=DrawingPickResult,
        errors=(*_READ_ERRORS, ErrorCode.INTERNAL),
    ),
    # T-220: drawing sets and the export
    MethodSpec(
        name="drawing.generate_set",
        summary=(
            "Make a sheet set of a track's drawings from a `drawing_set/1` (a built-in name or a held "
            "hash) over `[s_from, s_to]` of the design `alignment`: the cover, the plan strips (and the "
            "stage plans), the profiles, the cross-sections, the details and the schematic the definition "
            "names, numbered and titled as it says. The set and all its sheets are one history entry, so one "
            "undo removes them. The set definition, the templates and the style are embedded by hash. More "
            "than 500 sheets is refused with `drawing.set_too_large`. Sheet codes are unique in the variant: "
            "a prefix another set uses continues after its highest number, and `replace` regenerates a set "
            "in place, its sheets keeping their codes and the set its title block (T-263)."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DrawingGenerateSetParams,
        result=DrawingGenerateSetResult,
        errors=(*_WRITE_ERRORS, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="drawing.export",
        summary=(
            "Write sheets (`sheet_ids`, or every sheet of `sheet_set_id`) as one PDF, one DXF release 2018 "
            "at true scale, or one SVG per sheet (ADR 0023 §9). `path` is absolute, outside the repository "
            "and in an existing folder; every file the writer would make (the SVG per sheet, the DXF's "
            "images) is checked before anything is written, and an existing one is refused unless "
            "`overwrite`. A job: progress phases `composing` and `writing`, the cache serving current "
            "compositions; a cancel leaves no file. `time` fixes every date in the files. It changes "
            "nothing in the document."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=DrawingExportParams,
        result=DrawingExportResult,
        effects=("file_write",),
        errors=(*_READ_ERRORS, ErrorCode.BUSY, ErrorCode.INTERNAL),
    ),
)
"""The drawings' method table (T-215 B), joined to the registry through `messages.FEATURE_METHODS`."""

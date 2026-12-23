"""The place labels' wire messages (T-275): the commands that change a label (`label.add`, `label.set`,
`label.delete`), the list of the active variant's labels with their places, and two reads of the names the
project itself carries: `label.model` (the designs with their kilometres, the structures, the platforms, the
crossings and the junctions) and `label.names` (the named features of the context data). `LABEL_METHODS` joins
the method table through `messages.FEATURE_METHODS`. This module imports `spec.py` only.

Every `position` and the points of `label.model` are float64 in Godot axes relative to the base point, so the
client places a label with `Origin.local_of` and computes no station (ADR 0004, ADR 0026 §3).
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import BlobSpec, ErrorCode, MethodSpec, Stability

_WRITE_ERRORS = (
    ErrorCode.NO_SESSION,
    ErrorCode.NO_PROJECT,
    ErrorCode.BAD_PARAMS,
    ErrorCode.NOT_FOUND,
    ErrorCode.INTERNAL,
)
_READ_ERRORS = (ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT)


class LabelTrackAnchorDTO(msgspec.Struct, frozen=True, tag="lrs", tag_field="kind"):
    """A label on a design of its variant: the station `s` (absolute metres), the offset `y` (left positive)
    and the height `z` above the top of rail. It follows the design through every edit."""

    alignment_id: str
    s: float
    y: float = 0.0
    z: float = 0.0


class LabelWorldAnchorDTO(msgspec.Struct, frozen=True, tag="world", tag_field="kind"):
    """A label at a place in the project CRS. With `height_ref` "ground" the height is the bare ground's when
    the command runs, and `h` is used only where no terrain lies; with "absolute" it is `h`."""

    e: float
    n: float
    h: float = 0.0
    height_ref: str = "absolute"  # "absolute" or "ground"


LabelAnchorDTO = LabelTrackAnchorDTO | LabelWorldAnchorDTO


class PlaceLabelDTO(msgspec.Struct, frozen=True):
    """A place label. `text` and `detail` are one line each of at most 80 characters."""

    text: str
    anchor: LabelAnchorDTO
    detail: str = ""  # the second line; "" is none
    category: str = "place"  # place, station, stop, structure, road, water or note
    height_m: float = 8.0  # the label above its anchor, 0 to 500
    colour: str | None = None  # "#rrggbb"; null is the category's
    importance: int = 2  # 1, 2 or 3: 3 is seen from farthest and wins its place on the screen
    layer: str = ""


class LabelAddParams(msgspec.Struct, frozen=True):
    label: PlaceLabelDTO


class LabelSetParams(msgspec.Struct, frozen=True):
    id: str
    label: PlaceLabelDTO


class LabelIdParams(msgspec.Struct, frozen=True):
    id: str


class LabelRevisionResult(msgspec.Struct, frozen=True):
    id: str
    revision: int  # the revision the command made


class LabelEntryDTO(msgspec.Struct, frozen=True):
    """A stored label and the place of its anchor; `position` is null while its design is gone."""

    id: str
    label: PlaceLabelDTO
    position: tuple[float, float, float] | None
    flags: tuple[str, ...] = ()  # "placement.station_outside", "placement.alignment_missing"


class LabelListResult(msgspec.Struct, frozen=True):
    revision: int
    labels: tuple[LabelEntryDTO, ...]  # by id


class ModelTrackDTO(msgspec.Struct, frozen=True):
    """A design or an imported alignment: its name, and its rows `first` to `first + count - 1` in the blobs,
    one at every whole 100 m of its stations."""

    id: str
    name: str
    first: int
    count: int
    design: bool  # false: an imported alignment


class ModelPlaceDTO(msgspec.Struct, frozen=True):
    """A thing of the model with a name of its own. `kind` is structure, platform, crossing or junction, `id`
    its entity's, and `station` its station on the design `alignment_id`. A structure that has only its
    family's name has an empty `name`; `structure_kind` is its family's kind, such as bridge."""

    id: str
    kind: str
    name: str
    alignment_id: str
    station: float
    position: tuple[float, float, float]
    structure_kind: str = ""


class LabelModelResult(msgspec.Struct, frozen=True):
    revision: int
    tracks: tuple[ModelTrackDTO, ...]
    places: tuple[ModelPlaceDTO, ...]


class ContextNameDTO(msgspec.Struct, frozen=True):
    """A named feature of the context data (`id` its object's GUID), its place on the bare ground."""

    id: str
    kind: str  # "buildings" or "water"
    name: str
    position: tuple[float, float, float]


class LabelNamesResult(msgspec.Struct, frozen=True):
    names: tuple[ContextNameDTO, ...]
    truncated: bool = False  # more names than the reply holds


LABEL_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="label.add",
        summary=(
            "Add a place label, a name shown in the 3D view, to the active variant. On a design it follows "
            "the design through every edit; at a place in the world its height is given or read from "
            "the ground. Returns its id and the revision. One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=LabelAddParams,
        result=LabelRevisionResult,
        errors=(*_WRITE_ERRORS, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="label.set",
        summary="Replace a place label, checked as `label.add` checks it. One history entry.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=LabelSetParams,
        result=LabelRevisionResult,
        errors=(*_WRITE_ERRORS, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="label.delete",
        summary="Delete a place label. One history entry; undo restores its row byte for byte.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=LabelIdParams,
        result=LabelRevisionResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="label.list",
        summary=(
            "List the active variant's place labels, each with the place of its anchor (float64, Godot axes "
            "relative to the base point). A label whose design was deleted is kept, flagged, with no place."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=LabelListResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="label.model",
        summary=(
            "The names the model itself carries, for the 3D view's labels: the designs and imported "
            "alignments with a row at every whole 100 m, and the structures, platforms, crossings and "
            "junctions of the active variant with their places. A junction's own legs are left out."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=LabelModelResult,
        blobs=(
            BlobSpec("station", "<f8", "(n,)", "The station of each row [m], a whole number of 100 m."),
            BlobSpec(
                "point",
                "<f8",
                "(n, 3)",
                "The track centre at each row, Godot axes relative to the base point [m].",
            ),
        ),
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="label.names",
        summary=(
            "The names of the shown context data (watercourses and buildings), each on the bare ground. A "
            "name that many near features share is given once in about 800 m."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=LabelNamesResult,
        errors=(*_READ_ERRORS, ErrorCode.BUSY),
    ),
)
"""The place labels (T-275): three commands and three reads."""

"""The wire messages of the cables (T-282, ADR 0031): the cable routes with their pieces, the cables in them,
the rule that connects placed objects to a cabinet, and the meshes of the 3D view. `CABLE_METHODS` joins the
method table through `messages.FEATURE_METHODS`. This module imports `spec.py` only.

Stations are absolute metres on a design; a *chainage* is metres along a route, on its cables' line. Offsets
are positive to the left of a design. Lengths, chainages and issues come from the designs, the ground and the
placed objects as they are now: nothing of them is stored (docs/data-contracts/cables.md).
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import BlobSpec, ErrorCode, MessageRef, MethodSpec, Stability

_WRITE_ERRORS = (
    ErrorCode.NO_SESSION,
    ErrorCode.NO_PROJECT,
    ErrorCode.BAD_PARAMS,
    ErrorCode.NOT_FOUND,
    ErrorCode.INTERNAL,
)
_READ_ERRORS = (
    ErrorCode.NO_SESSION,
    ErrorCode.NO_PROJECT,
    ErrorCode.BAD_PARAMS,
    ErrorCode.BUSY,
    ErrorCode.INTERNAL,
)


class CablePieceDTO(msgspec.Struct, frozen=True):
    """A piece of a route. `kind` is `along` (beside a design from `s_from` to `s_to` at `offset`), `cross`
    (across a design at `s_from`, from the offset `y_from` to `y_to`) or `points` (a polyline of `points`).
    `level` is `track` (the surface `surface_z` above the top of rail) or `ground`."""

    kind: str
    type: str  # the SHA-256 or the name of a route type (`cable.list`'s `types`)
    alignment_id: str = ""
    s_from: float = 0.0
    s_to: float = 0.0
    offset: float = 0.0
    y_from: float = 0.0
    y_to: float = 0.0
    points: tuple[tuple[float, float], ...] = ()  # (E, N) in the project CRS
    level: str = "track"
    surface_z: float = -0.7
    parameters: dict[str, float] = msgspec.field(default_factory=dict)  # overrides of the type's values


class CableRouteAddParams(msgspec.Struct, frozen=True):
    pieces: tuple[CablePieceDTO, ...]
    name: str = ""


class CableRouteSetParams(msgspec.Struct, frozen=True):
    id: str
    pieces: tuple[CablePieceDTO, ...] | None = None
    name: str | None = None


class CableSpecDTO(msgspec.Struct, frozen=True):
    """A cable. `from_id` and `to_id` are placed objects of the variant, or empty for an open end; `from_m`
    and `to_m` are chainages that replace an end's own. Its length is the route's between its ends, plus
    `slack_m` at each end, plus `extra_pct` percent."""

    route_id: str
    system: str
    name: str = ""
    type: str = ""  # free text, such as the conductor and its section
    cores: int = 1
    from_id: str = ""
    to_id: str = ""
    from_m: float | None = None
    to_m: float | None = None
    slack_m: float = 2.0
    extra_pct: float = 5.0
    current_a: float = 0.0  # the stated current; nothing is computed from it


class CableAddParams(msgspec.Struct, frozen=True):
    cable: CableSpecDTO


class CableSetParams(msgspec.Struct, frozen=True):
    id: str
    cable: CableSpecDTO


class CableConnectParams(msgspec.Struct, frozen=True):
    """Which objects to connect: `object_ids`, or those of the kind `role` on `alignment_id` between `s_from`
    and `s_to`. `mode` is `each` (one cable to each) or `loop` (through all of them and back)."""

    cabinet_id: str
    route_id: str
    system: str
    object_ids: tuple[str, ...] = ()
    role: str = ""  # signal, lamp, mast, lubricator, cabinet, chamber or object
    alignment_id: str = ""
    s_from: float | None = None
    s_to: float | None = None
    mode: str = "each"
    type: str = ""
    cores: int = 1
    slack_m: float = 2.0
    extra_pct: float = 5.0
    current_a: float = 0.0
    prefix: str = "W"


class CableDeleteParams(msgspec.Struct, frozen=True):
    ids: tuple[str, ...]  # routes and cables; a route takes its cables with it


class CableIdResult(msgspec.Struct, frozen=True):
    id: str
    revision: int


class CableIdsResult(msgspec.Struct, frozen=True):
    ids: tuple[str, ...]
    revision: int


class CableListParams(msgspec.Struct, frozen=True):
    pass


class CableRouteTypeDTO(msgspec.Struct, frozen=True):
    name: str
    sha256: str
    form: str  # trench, duct, trough, under_track or aerial
    description: str
    source: str  # builtin or project
    parameters: dict[str, float]


class CableStretchDTO(msgspec.Struct, frozen=True):
    """A piece as it is laid out: its type's form and name, its two chainages, and whether it has no ground or
    was cut at its design's end."""

    piece: int
    form: str
    type_name: str
    start: float
    end: float
    no_ground: bool = False
    clipped: bool = False


class CableRouteDTO(msgspec.Struct, frozen=True):
    id: str
    guid: str
    name: str
    status: str
    length_m: float
    pieces: tuple[CablePieceDTO, ...]
    stretches: tuple[CableStretchDTO, ...]


class CableDTO(msgspec.Struct, frozen=True):
    """A cable with its run. `lead_from_m` and `lead_to_m` are the plan distances from the route to the
    objects at its ends, which the slack has to cover; None for an open end."""

    id: str
    guid: str
    status: str
    cable: CableSpecDTO
    start: float
    end: float
    route_m: float
    length_m: float
    from_name: str = ""
    to_name: str = ""
    lead_from_m: float | None = None
    lead_to_m: float | None = None


class CableObjectDTO(msgspec.Struct, frozen=True):
    """A placed object a cable can end at, with its role and its station when it stands on a design."""

    id: str
    name: str
    role: str
    alignment_id: str = ""
    station: float | None = None


class CableIssueDTO(msgspec.Struct, frozen=True):
    message: MessageRef
    route_id: str
    cable_id: str = ""
    start: float = 0.0
    end: float = 0.0


class CableListResult(msgspec.Struct, frozen=True):
    revision: int
    systems: tuple[str, ...]
    types: tuple[CableRouteTypeDTO, ...]
    routes: tuple[CableRouteDTO, ...]
    cables: tuple[CableDTO, ...]
    objects: tuple[CableObjectDTO, ...]
    issues: tuple[CableIssueDTO, ...]
    not_checked: tuple[str, ...]  # the limits the active rule packs lack


class CableSceneParams(msgspec.Struct, frozen=True):
    pass


class CableSceneGroup(msgspec.Struct, frozen=True):
    """One mesh of the scene, a route's part in one tile. `kind` is `trough` or `pole` (always shown), or
    `trench`, `pipe`, `cable` or `cable_lines` (the Cables layer); a cable's names its `system`.
    `cable_lines` holds pairs of points, one pixel wide, and has no normals."""

    kind: str
    route_id: str
    origin: tuple[float, float, float]
    vertex_count: int
    index_count: int
    system: str = ""


class CableSceneResult(msgspec.Struct, frozen=True):
    revision: int
    groups: tuple[CableSceneGroup, ...]


CABLE_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="cable.add_route",
        summary=(
            "Add a cable route to the active variant: its pieces in order, each with its type. Every piece "
            "is checked: its design, its range, its type's parameters. One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=CableRouteAddParams,
        result=CableIdResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="cable.set_route",
        summary="Change a cable route's pieces or its name. Its cables follow. One history entry.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=CableRouteSetParams,
        result=CableIdResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="cable.add",
        summary="Add a cable to a route, between two placed objects or two chainages. One history entry.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=CableAddParams,
        result=CableIdResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="cable.set",
        summary="Replace a cable's values; they are checked as `cable.add` checks them. One history entry.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=CableSetParams,
        result=CableIdResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="cable.connect",
        summary=(
            "Connect placed objects to a feeding cabinet through a route: one cable to each, or one loop "
            "through all of them and back. A pair already joined by a cable of the same system on the same "
            "route gets none, so running it again adds nothing. One history entry for all the cables."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=CableConnectParams,
        result=CableIdsResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="cable.delete",
        summary="Delete cable routes and cables; a route takes its cables with it. One history entry.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=CableDeleteParams,
        result=CableIdsResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="cable.list",
        summary=(
            "The active variant's cable routes and cables with their lengths, the route types, the placed "
            "objects a cable can end at, and what the cable checks find against the active rule packs."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=CableListParams,
        result=CableListResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="cable.scene",
        summary=(
            "The meshes of the active variant's cable routes and cables for the 3D view, float32 in Godot "
            "axes relative to each group's origin near it, wound clockwise seen from outside."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=CableSceneParams,
        result=CableSceneResult,
        blobs=(
            BlobSpec("vertices_{i}", "<f4", "(n, 3)", "The points of group i, relative to its origin [m]."),
            BlobSpec("normals_{i}", "<f4", "(n, 3)", "The normals of group i; none for `cable_lines`."),
            BlobSpec("indices_{i}", "<i4", "(m,)", "The triangles of group i; none for `cable_lines`."),
        ),
        errors=_READ_ERRORS,
    ),
)
"""The cables (T-282): six commands, the list and the scene."""

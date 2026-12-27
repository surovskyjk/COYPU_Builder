"""The wire messages of the drainage (T-330, ADR 0033): the parts, the nodes, the links that carry water from
one to another, the systems they make, and the meshes of the 3D view. `DRAINAGE_METHODS` joins the method
table through `messages.FEATURE_METHODS`. This module imports `spec.py` only.

Stations are absolute metres on a design and offsets are positive to its left. A level is a rule
(`DrainageLevelDTO`); heights, lengths, gradients in ‰ and depths come from the designs, their corridors and
the ground as they are now, and nothing of them is stored (docs/data-contracts/drainage.md).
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


class DrainageLevelDTO(msgspec.Struct, frozen=True):
    """A level as a rule: `value` metres over what `from` names. An invert's is `absolute`, `track` (the
    design's own level at the node's station) or `ditch` (the bottom of the section's ditch on the node's
    side); a top's `surface` (the finished ground), `absolute` or `track`. An outfall's invert given over the
    track is kept as `absolute`. `drainage.preview` alone also takes an invert over the `surface`, and answers
    it as the `absolute` one that a new node takes."""

    basis: str = msgspec.field(name="from")
    value: float = 0.0


class DrainageNodeSpecDTO(msgspec.Struct, frozen=True):
    """A node: at the station `s` and the offset `y` of the design `alignment_id`, or without one at the plan
    point (`e`, `n`), which it then needs. `id` names it for the links of the same request: any text for a new
    node. In `drainage.set_node` it is not read."""

    kind: str  # manhole, inlet, soakaway, outfall or joint
    id: str = ""
    name: str = ""
    part: str = ""  # the SHA-256 or the name of a part (`drainage.list`'s `parts`); empty for a joint
    parameters: dict[str, float] = msgspec.field(default_factory=dict)  # overrides of the part's values
    alignment_id: str = ""
    s: float = 0.0
    y: float = 0.0
    e: float | None = None
    n: float | None = None
    invert: DrainageLevelDTO = DrainageLevelDTO("absolute")
    top: DrainageLevelDTO = DrainageLevelDTO("surface")
    receives: str = ""  # an outfall: what it runs into, free text


class DrainageLinkSpecDTO(msgspec.Struct, frozen=True):
    """A link, in the direction of flow from `from_id` to `to_id`: nodes of the variant or of the same
    request. One with a line of its own is at most 10 km long. `course` is `straight` or `along` (beside the
    design both nodes stand on); empty for the kind's own."""

    kind: str  # section_ditch, ditch, channel, drain, pipe or culvert
    from_id: str
    to_id: str
    id: str = ""  # in `drainage.preview`: the link it stands for, or any text for a new one
    name: str = ""
    part: str = ""  # as a node's; empty for a section_ditch and a culvert
    parameters: dict[str, float] = msgspec.field(default_factory=dict)
    course: str = ""
    points: tuple[tuple[float, float], ...] = ()  # (E, N), for a straight ditch or channel only
    drop_from_m: float = 0.0  # how far each end lies above its node's invert
    drop_to_m: float = 0.0
    side: str = ""  # section_ditch: L or R
    structure_id: str = ""  # culvert: the structure whose barrel it is


class DrainageAddPathParams(msgspec.Struct, frozen=True):
    nodes: tuple[DrainageNodeSpecDTO, ...] = ()
    links: tuple[DrainageLinkSpecDTO, ...] = ()


class DrainageAddPathResult(msgspec.Struct, frozen=True):
    """`node_ids` and `link_ids` are the new ids, in the order of the request."""

    node_ids: tuple[str, ...]
    link_ids: tuple[str, ...]
    revision: int


class DrainageSetNodeParams(msgspec.Struct, frozen=True):
    id: str
    node: DrainageNodeSpecDTO


class DrainageSetLinkParams(msgspec.Struct, frozen=True):
    id: str
    link: DrainageLinkSpecDTO


class DrainagePlacedDTO(msgspec.Struct, frozen=True):
    """Where `drainage.insert_node` put its node, as the history keeps it: its place and its invert, and how
    many of the link's own points lie before and after it."""

    invert: DrainageLevelDTO
    alignment_id: str = ""
    s: float = 0.0
    y: float = 0.0
    e: float | None = None
    n: float | None = None
    points_before: int = 0
    points_after: int = 0


class DrainageInsertNodeParams(msgspec.Struct, frozen=True):
    """Split a link at its point nearest to the plan point (`e`, `n`), half a metre from its ends at least, or
    `at_m` metres of plan length from its upstream end. Of `node`, the place and the invert are not read: they
    are the link's own there, and the invert is a level of the kind both nodes beside it have. `placed` is
    what the command writes into the history: given, the link is split there and no corridor is read."""

    link_id: str
    node: DrainageNodeSpecDTO
    at_m: float | None = None
    e: float | None = None
    n: float | None = None
    placed: DrainagePlacedDTO | None = None


class DrainageInsertNodeResult(msgspec.Struct, frozen=True):
    """`link_id` is the new link, downstream of the new node; the one that was split keeps its id."""

    node_id: str
    link_id: str
    revision: int


class DrainageFoundDitchDTO(msgspec.Struct, frozen=True):
    """A stretch of a section's ditch in the direction of flow: the station and the offset of both ends."""

    side: str
    s_from: float
    y_from: float
    s_to: float
    y_to: float


class DrainageFromSectionsParams(msgspec.Struct, frozen=True):
    """`ditches` is what the command writes into the history, the stretches it found: given, they are taken
    as they are, no corridor is read, and `side`, `s_from` and `s_to` are not used."""

    alignment_id: str
    side: str = ""  # L, R, or empty for both
    s_from: float | None = None
    s_to: float | None = None
    ditches: tuple[DrainageFoundDitchDTO, ...] | None = None


class DrainageDeleteParams(msgspec.Struct, frozen=True):
    """A node that links use is refused, unless those links are in `ids` too or `join` makes one link of the
    one that runs into it and the one that leaves it."""

    ids: tuple[str, ...]
    join: bool = False


class DrainageIdResult(msgspec.Struct, frozen=True):
    id: str
    revision: int


class DrainageIdsResult(msgspec.Struct, frozen=True):
    ids: tuple[str, ...]
    revision: int


class DrainageDeleteResult(msgspec.Struct, frozen=True):
    """`ids` are the rows that are gone. `straightened` are the joined links that no longer pass through the
    place of the node that went: a pipe has no corner between two nodes."""

    ids: tuple[str, ...]
    revision: int
    straightened: tuple[str, ...] = ()


class DrainageListParams(msgspec.Struct, frozen=True):
    """`ditch_ends` asks for the ends of the corridors' ditches also in a variant without drainage, which the
    drawing tool needs for the first path. Without it such a variant is answered at once."""

    ditch_ends: bool = False


class DrainagePartDTO(msgspec.Struct, frozen=True):
    name: str
    title: str
    sha256: str
    form: str  # ditch, channel, pipe, drain, manhole, inlet, soakaway or outfall
    description: str
    source: str  # builtin or project
    parameters: dict[str, float]


class DrainageNodeDTO(msgspec.Struct, frozen=True):
    """A node as it stands now. A value that is not known is None, and `reason` says why: `lost_track`,
    `no_corridor` or `no_ditch`. `datum` is its design's own level at its station."""

    id: str
    guid: str
    status: str
    node: DrainageNodeSpecDTO
    e: float | None = None
    n: float | None = None
    datum: float | None = None
    invert: float | None = None
    top: float | None = None
    surface: float | None = None
    depth: float | None = None
    reason: str = ""


class DrainageLinkDTO(msgspec.Struct, frozen=True):
    """A link as it lies now: its length in plan, the invert at both ends, its fall in ‰ (negative where it
    rises in the direction of flow), and the least and the greatest depth of its bottom below the surface; a
    section's ditch is measured from its lower edge. `reason` as a node's, or `no_culvert`."""

    id: str
    guid: str
    status: str
    link: DrainageLinkSpecDTO
    length_m: float | None = None
    invert_from: float | None = None
    invert_to: float | None = None
    gradient: float | None = None
    depth_min: float | None = None
    depth_max: float | None = None
    reason: str = ""


class DrainageSystemDTO(msgspec.Struct, frozen=True):
    """Links joined by nodes. `outlets` are its outfalls and soakaways that a link runs into."""

    nodes: tuple[str, ...]
    links: tuple[str, ...]
    outlets: tuple[str, ...]


class DrainageDitchEndDTO(msgspec.Struct, frozen=True):
    """An end or a low or high point of a ditch a current corridor has, for the drawing tool to snap to."""

    alignment_id: str
    side: str
    s: float
    y: float
    e: float
    n: float
    invert: float


class DrainageIssueDTO(msgspec.Struct, frozen=True):
    message: MessageRef
    node_id: str = ""
    link_id: str = ""
    alignment_id: str = ""
    s_from: float | None = None
    s_to: float | None = None


class DrainageListResult(msgspec.Struct, frozen=True):
    revision: int
    parts: tuple[DrainagePartDTO, ...]
    nodes: tuple[DrainageNodeDTO, ...]
    links: tuple[DrainageLinkDTO, ...]
    systems: tuple[DrainageSystemDTO, ...]
    ditch_ends: tuple[DrainageDitchEndDTO, ...]
    issues: tuple[DrainageIssueDTO, ...]
    not_checked: tuple[str, ...]  # the checks that had no ground to read


class DrainageSceneParams(msgspec.Struct, frozen=True):
    pass


class DrainageSceneElement(msgspec.Struct, frozen=True):
    """The node or the link that owns `index_count` indices of its group, from `first_index` on."""

    id: str
    first_index: int
    index_count: int


class DrainageSceneGroup(msgspec.Struct, frozen=True):
    """The meshes of one kind in one tile. `ditch`, `lining`, `channel`, `cover`, `grating`, `outfall`, `bore`
    and `flow` lie open to view; `trench`, `pipe`, `drain`, `manhole`, `inlet`, `soakaway` and `arrow` belong
    to the Drainage layer."""

    kind: str
    origin: tuple[float, float, float]
    vertex_count: int
    index_count: int
    elements: tuple[DrainageSceneElement, ...]


class DrainageSceneResult(msgspec.Struct, frozen=True):
    revision: int
    groups: tuple[DrainageSceneGroup, ...]


class DrainagePreviewParams(msgspec.Struct, frozen=True):
    """Nodes and links as they would be, over the network as it is: an `id` of the variant replaces that one,
    any other is new. The links of the network at a node given here are answered too."""

    nodes: tuple[DrainageNodeSpecDTO, ...] = ()
    links: tuple[DrainageLinkSpecDTO, ...] = ()
    seq: int = 0


class DrainagePreviewResult(msgspec.Struct, frozen=True):
    """The rows of what the preview changes, as `drainage.list` gives them, and its meshes, as
    `drainage.scene` does. `error` says why there is none."""

    seq: int
    superseded: bool = False
    nodes: tuple[DrainageNodeDTO, ...] = ()
    links: tuple[DrainageLinkDTO, ...] = ()
    groups: tuple[DrainageSceneGroup, ...] = ()
    error: MessageRef | None = None


_MESH_BLOBS = (
    BlobSpec("vertices_{i}", "<f4", "(n, 3)", "The points of group i, relative to its origin [m]."),
    BlobSpec("normals_{i}", "<f4", "(n, 3)", "The normals of group i."),
    BlobSpec("indices_{i}", "<i4", "(m,)", "The triangles of group i, element by element."),
)

DRAINAGE_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="drainage.add_path",
        summary=(
            "Add nodes to the active variant and links between them or between nodes it has. The parts they "
            "name are kept in the project. One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DrainageAddPathParams,
        result=DrainageAddPathResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="drainage.set_node",
        summary="Replace a node's values, checked as `drainage.add_path` checks them. One history entry.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DrainageSetNodeParams,
        result=DrainageIdResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="drainage.set_link",
        summary="Replace a link's values, checked as `drainage.add_path` checks them. One history entry.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DrainageSetLinkParams,
        result=DrainageIdResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="drainage.insert_node",
        summary=(
            "Split a link by a new node on it, at the link's own place and level there, so that no line and "
            "no level changes. One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DrainageInsertNodeParams,
        result=DrainageInsertNodeResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="drainage.from_sections",
        summary=(
            "Take the ditches a design's current corridor has into the network: a link for each stretch "
            "between a high and a low point, with a joint at each. A stretch the network has already is left "
            "out, so running it again adds nothing. One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DrainageFromSectionsParams,
        result=DrainageIdsResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="drainage.delete",
        summary=(
            "Delete nodes and links. A node that links use is refused, unless they are deleted with it or "
            "`join` makes one link of its two. One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DrainageDeleteParams,
        result=DrainageDeleteResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="drainage.list",
        summary=(
            "The active variant's drainage: nodes with their levels, links with length, gradient and depths, "
            "the parts, the systems with their outlets, and what the checks find."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=DrainageListParams,
        result=DrainageListResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="drainage.scene",
        summary=(
            "The meshes of the active variant's drainage for the 3D view, float32 in Godot axes relative to "
            "each group's origin near it, wound clockwise seen from outside."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=DrainageSceneParams,
        result=DrainageSceneResult,
        blobs=_MESH_BLOBS,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="drainage.preview",
        summary=(
            "The ghost of nodes and links as they would be, with their rows and meshes. A preview that a "
            "newer one supersedes is answered `superseded`."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=DrainagePreviewParams,
        result=DrainagePreviewResult,
        blobs=_MESH_BLOBS,
        errors=_READ_ERRORS,
    ),
)
"""The drainage (T-330): six commands, the list, the scene and the preview."""

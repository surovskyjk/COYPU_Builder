"""The review topics' wire messages (T-229 A, ADR 0028 §5): the topic list and its detail, the snapshots, the
commands that change a topic (`review.create`, `review.update`, `review.comment`, `review.delete`), and the
internal `review.attach_snapshot` that sends a PNG in parts, and the BCF 3.0 exchange (T-229 B):
`review.import_bcf` and the job `review.export_bcf`. `REVIEW_METHODS` joins the method table through
`messages.FEATURE_METHODS`. This module imports `spec.py` only.

A snapshot's PNG travels as the one binary blob `png` of a request (`review.attach_snapshot`) or of a result
(`review.snapshot`); the topic's JSON carries its SHA-256 only.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import BlobSpec, ErrorCode, IdResult, MethodSpec, Stability

_WRITE_ERRORS = (
    ErrorCode.NO_SESSION,
    ErrorCode.NO_PROJECT,
    ErrorCode.BAD_PARAMS,
    ErrorCode.NOT_FOUND,
    ErrorCode.INTERNAL,
)
_READ_ERRORS = (ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND)


class CameraDTO(msgspec.Struct, frozen=True):
    """A camera in world coordinates (E, N, H) of the project CRS. `direction` and `up` are unit vectors (they
    are normalised on the way in). `field_of_view` (degrees, vertical) is set for a perspective camera,
    `view_to_world_scale` for an orthogonal one."""

    kind: str  # "perspective" or "orthogonal"
    position: tuple[float, float, float]
    direction: tuple[float, float, float]
    up: tuple[float, float, float]
    field_of_view: float | None = None
    view_to_world_scale: float | None = None


class ViewpointInDTO(msgspec.Struct, frozen=True):
    """A viewpoint a command adds. `selected` and `visible` are entity ids. `snapshot` is the SHA-256 of a PNG
    that `review.attach_snapshot` has sent and no command has named yet, or that a topic already holds."""

    camera: CameraDTO
    selected: tuple[str, ...] = ()
    visible: tuple[str, ...] = ()
    snapshot: str | None = None


class ViewpointDTO(msgspec.Struct, frozen=True):
    guid: str
    camera: CameraDTO
    selected: tuple[str, ...]
    visible: tuple[str, ...]
    snapshot: str | None  # the SHA-256 of its PNG, or None


class CommentDTO(msgspec.Struct, frozen=True):
    guid: str
    author: str
    date: str
    text: str
    viewpoint: str | None  # the GUID of a viewpoint of the topic, or None


class ReviewTopicDTO(msgspec.Struct, frozen=True):
    """One topic, complete. Snapshots are named by their SHA-256; their bytes come from `review.snapshot`."""

    id: str  # the entity id
    guid: str  # the BCF topic GUID
    title: str
    topic_type: str
    status: str
    priority: str
    labels: tuple[str, ...]
    description: str
    assignee: str | None
    due_date: str | None
    stage: str
    author: str
    created: str
    modified_author: str
    modified: str
    components: tuple[str, ...]  # entity ids
    unresolved_global_ids: tuple[str, ...]  # IFC GlobalIds not found in the project
    pin: tuple[float, float, float] | None  # [E, N, H] in the project CRS
    viewpoints: tuple[ViewpointDTO, ...]
    comments: tuple[CommentDTO, ...]
    origin: str  # "app", "vr" or "bcf"
    related_issue: str | None  # a check issue id, or null


class ReviewTopicSummaryDTO(msgspec.Struct, frozen=True):
    """A topic without its viewpoints' detail: what the list shows."""

    id: str
    guid: str
    title: str
    topic_type: str
    status: str
    priority: str
    labels: tuple[str, ...]
    assignee: str | None
    modified: str
    origin: str
    viewpoints: int  # how many viewpoints the topic holds
    comments: int  # how many comments
    related_issue: str | None


class ReviewListParams(msgspec.Struct, frozen=True):
    status: str | None = None  # only topics with this status
    label: str | None = None  # only topics with this label
    component: str | None = None  # only topics that name this entity id as a component


class ReviewListResult(msgspec.Struct, frozen=True):
    topics: tuple[ReviewTopicSummaryDTO, ...]  # newest first


class ReviewGetParams(msgspec.Struct, frozen=True):
    id: str


class ReviewSnapshotParams(msgspec.Struct, frozen=True):
    sha256: str


class ReviewSnapshotResult(msgspec.Struct, frozen=True):
    sha256: str
    size: int  # the PNG's bytes, which the blob `png` carries


class ReviewCreateParams(msgspec.Struct, frozen=True):
    title: str  # 1 to 300 characters after trimming
    topic_type: str = "Issue"
    status: str = "Open"
    priority: str = "Normal"
    labels: tuple[str, ...] = ()
    description: str = ""
    assignee: str | None = None
    due_date: str | None = None
    stage: str = ""
    pin: tuple[float, float, float] | None = None
    viewpoint: ViewpointInDTO | None = None
    components: tuple[str, ...] = ()  # entity ids
    origin: str = "app"  # "app" or "vr"
    related_issue: str | None = None
    author: str | None = None  # the user's name, from the client's setting; "unknown" when absent


class ReviewFields(msgspec.Struct, frozen=True):
    """The fields `review.update` may change. A field that is absent keeps its value; a field sent as null
    clears it when it is optional (`assignee`, `due_date`, `pin`), and is refused under
    `review.field_required` otherwise. `modified` and `modified_author` are set by the server."""

    title: str | None | msgspec.UnsetType = msgspec.UNSET
    topic_type: str | None | msgspec.UnsetType = msgspec.UNSET
    status: str | None | msgspec.UnsetType = msgspec.UNSET
    priority: str | None | msgspec.UnsetType = msgspec.UNSET
    labels: tuple[str, ...] | None | msgspec.UnsetType = msgspec.UNSET
    description: str | None | msgspec.UnsetType = msgspec.UNSET
    assignee: str | None | msgspec.UnsetType = msgspec.UNSET
    due_date: str | None | msgspec.UnsetType = msgspec.UNSET
    stage: str | None | msgspec.UnsetType = msgspec.UNSET
    pin: tuple[float, float, float] | None | msgspec.UnsetType = msgspec.UNSET


class ReviewUpdateParams(msgspec.Struct, frozen=True):
    id: str
    fields: ReviewFields
    author: str | None = None


class ReviewCommentParams(msgspec.Struct, frozen=True):
    id: str
    text: str  # 1 to 10,000 characters
    viewpoint: ViewpointInDTO | None = None
    author: str | None = None


class ReviewCommentResult(msgspec.Struct, frozen=True):
    id: str  # the topic
    comment: str  # the new comment's GUID


class ReviewDeleteParams(msgspec.Struct, frozen=True):
    ids: tuple[str, ...]


class ReviewDeleteResult(msgspec.Struct, frozen=True):
    removed: int


class ReviewAttachParams(msgspec.Struct, frozen=True):
    """One part of a PNG. `png` is the part's bytes: the request's blob, which the connection hands to the
    handler under this name. Parts run from 0 in order, at most 32 of them, each at most 512 KiB; the whole
    PNG is at most 15 MiB, so that `review.snapshot` answers within the client's 16 MiB inbound buffer."""

    upload_id: str
    part: int
    parts: int
    png: bytes = b""


class ReviewAttachResult(msgspec.Struct, frozen=True):
    """Empty until the last part; then the SHA-256 of the whole PNG, which a command may name."""

    sha256: str | None = None


class ReviewImportBcfParams(msgspec.Struct, frozen=True):
    """A BCF 3.0 archive to merge into the project's topics (T-229 B)."""

    path: str  # an existing BCF 3.0 archive (a zip file, usually .bcf or .bcfzip)


class ReviewImportBcfResult(msgspec.Struct, frozen=True):
    """What one import did. A topic is `updated` when any of its fields, comments or viewpoints changed."""

    topics_added: int  # topics whose GUID the project did not know: added with the origin `bcf`
    topics_updated: int
    topics_unchanged: int
    comments_added: int
    viewpoints_added: int
    unresolved_components: int  # component GlobalIds of the archive that name no entity of the project
    snapshots_dropped: int  # snapshots not a PNG of at most 15 MiB: their viewpoints are kept without one


class ReviewExportBcfParams(msgspec.Struct, frozen=True):
    """A BCF 3.0 archive to write (T-229 B, ADR 0010): the chosen topics, and check issues as topics."""

    path: str  # absolute output file outside the repository, ending in .bcf or .bcfzip
    topics: tuple[str, ...] | None = None  # review topic ids; null writes every topic, () none
    issues: tuple[str, ...] | None = None  # issue ids of the newest check run, each written as a topic
    include_open_issues: bool = False  # also every open (not accepted) issue of the newest check run
    overwrite: bool = False  # True replaces an existing file
    job_id: str | None = None  # names the request for `job.cancel` and `job.progress` (T-163)


class ReviewExportBcfResult(msgspec.Struct, frozen=True):
    path: str
    bytes: int
    topics: int  # review topics written
    issue_topics: int  # check issues written as topics
    snapshots: int  # PNG snapshots written


_IMPORT_ERRORS = (*_WRITE_ERRORS, ErrorCode.BUSY, ErrorCode.READ_ONLY)
_EXPORT_ERRORS = (
    ErrorCode.NO_SESSION,
    ErrorCode.NO_PROJECT,
    ErrorCode.BAD_PARAMS,
    ErrorCode.NOT_FOUND,
    ErrorCode.BUSY,
    ErrorCode.INTERNAL,
)


REVIEW_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="review.list",
        summary=(
            "List the review topics, newest first, without their viewpoints' detail. Topics are shared by "
            "every "
            "variant. Optional filters: a status, a label, a component (an entity id)."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ReviewListParams,
        result=ReviewListResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="review.get",
        summary=(
            "One review topic, complete: its fields, components, viewpoints (cameras, selections and "
            "snapshot "
            "digests) and comments. The snapshots' bytes come from `review.snapshot`."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ReviewGetParams,
        result=ReviewTopicDTO,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="review.snapshot",
        summary="The PNG of a snapshot the project holds, by its SHA-256, as the blob `png`.",
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ReviewSnapshotParams,
        result=ReviewSnapshotResult,
        blobs=(BlobSpec("png", "<u1", "(n,)", "The PNG's bytes."),),
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="review.create",
        summary=(
            "Add a review topic, with an optional viewpoint and components. Its id is the new entity id, "
            "and its "
            "GUID is the same UUID. One history entry; undoable. A snapshot is named by the SHA-256 that "
            "`review.attach_snapshot` returned."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ReviewCreateParams,
        result=IdResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="review.update",
        summary=(
            "Change the fields of a review topic that are given. The server sets `modified` and "
            "`modified_author`. One history entry; undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ReviewUpdateParams,
        result=IdResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="review.comment",
        summary=(
            "Add a comment to a review topic, with its viewpoint when one is given. The comment's GUID is "
            "new. "
            "One history entry; undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ReviewCommentParams,
        result=ReviewCommentResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="review.delete",
        summary="Delete review topics by id. One history entry; undoable.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ReviewDeleteParams,
        result=ReviewDeleteResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="review.attach_snapshot",
        summary=(
            "One part of a PNG for a review topic's viewpoint, sent before the command that names it: parts "
            "from 0 in order, at most 32, each one blob `png` of at most 512 KiB. The last part checks the "
            "PNG "
            "(its signature and size) and answers its SHA-256. An upload no command names within 10 "
            "minutes, or "
            "by the end of the session, is dropped. A part out of order or repeated, one too large, or a PNG "
            "that is not one, fails with its key."
        ),
        stability=Stability.INTERNAL,
        mutates=True,  # it changes the session's uploads, so a read-scope connection is refused it
        params=ReviewAttachParams,
        result=ReviewAttachResult,
        blobs=(BlobSpec("png", "<u1", "(n,)", "One part of the PNG, at most 512 KiB."),),
        errors=(ErrorCode.NO_SESSION, ErrorCode.BAD_PARAMS, ErrorCode.INTERNAL),
    ),
    MethodSpec(
        name="review.import_bcf",
        summary=(
            "Merge a BCF 3.0 archive into the review topics, as one history entry: a topic whose GUID is "
            "known takes the archive's fields when its `ModifiedDate` is newer, and its new comments and "
            "viewpoints by GUID; a topic whose GUID is unknown is added with the origin `bcf`. A component "
            "GlobalId is resolved to the entity whose IFC GlobalId it is; one that names none is kept in "
            "`unresolved_global_ids`. Importing the same archive again changes nothing. An archive over its "
            "limits, with a damaged member or with a document type declaration is refused with its key."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ReviewImportBcfParams,
        result=ReviewImportBcfResult,
        errors=_IMPORT_ERRORS,
    ),
    MethodSpec(
        name="review.export_bcf",
        summary=(
            "Write a BCF 3.0 archive of the chosen review topics, and of check issues as topics: each issue "
            "of the newest check run named in `issues`, and with `include_open_issues` every one not "
            "accepted. An issue's topic GUID is a UUID v5 of the issue id, so a second export updates the "
            "same topic; its title is the issue's English sentence, its components the IFC GlobalIds the IFC "
            "export writes, and its viewpoint looks at the issue's station range from 50 m back and 20 m up. "
            "Cameras are in the IFC export's engineering coordinates. `path` must be absolute, outside the "
            "repository, and end in .bcf or .bcfzip; an existing file is replaced only when `overwrite` is "
            "true. The file is written beside its target and renamed on success. It writes nothing to the "
            "document."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ReviewExportBcfParams,
        result=ReviewExportBcfResult,
        effects=("file_write",),
        errors=_EXPORT_ERRORS,
    ),
)

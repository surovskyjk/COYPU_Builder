"""The review topics (T-229 A, ADR 0028 §5): the commands `review.create`, `review.update`, `review.comment`
and `review.delete`, the reads `review.list`, `review.get` and `review.snapshot`, and the internal upload
`review.attach_snapshot` of a PNG in parts.

A topic is an entity row shared by every variant. Each command changes `project.review_topics` (and
`project.review_snapshots`, the snapshots the project holds) and names its entity rows, so `commands.run`
records one history entry and an undo restores the topic byte for byte. A snapshot is named by its SHA-256.
The upload keeps its bytes in the session until a command names the digest; an upload no command names within
`UPLOAD_TTL_S` of its last part, or by the end of the session, is dropped. The clock is `CLOCK`, which a test
replaces.

Each refusal is keyed (`message_keys.MESSAGES`), and every check runs before the project changes.
"""

from __future__ import annotations

import hashlib
import math
import re
import time
import uuid
from collections.abc import Callable, Iterable
from dataclasses import replace
from typing import Any

import msgspec
import numpy as np

from coypu_document import coypub
from coypu_document.recorder import ENTITY
from coypu_kernel.ids import new_id
from coypu_kernel.messages import keyed
from coypu_model.review import CAMERA_KINDS, Camera, Comment, ReviewTopic, Viewpoint
from coypu_protocol.messages import ErrorCode
from coypu_protocol.messages_review import (
    CameraDTO,
    CommentDTO,
    ReviewAttachParams,
    ReviewAttachResult,
    ReviewCommentParams,
    ReviewCommentResult,
    ReviewCreateParams,
    ReviewDeleteParams,
    ReviewDeleteResult,
    ReviewGetParams,
    ReviewListParams,
    ReviewListResult,
    ReviewSnapshotParams,
    ReviewSnapshotResult,
    ReviewTopicDTO,
    ReviewTopicSummaryDTO,
    ReviewUpdateParams,
    ViewpointDTO,
    ViewpointInDTO,
)
from coypu_protocol.spec import IdResult
from coypu_server import handlers
from coypu_server.commands import CommandOutcome, command
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import ProjectState, ReviewUpload, Session

HandlerResult = tuple[dict[str, Any], dict[str, Any]]
CLOCK: Callable[[], float] = time.monotonic
"""The clock of the upload's expiry (seconds). A test replaces it."""
UPLOAD_TTL_S = 600.0  # an upload no command names within this long after its last part is dropped
UPLOAD_PART_BYTES = 512 * 1024
UPLOAD_MAX_PARTS = 32  # 32 parts of at most 512 KiB; a PNG over SNAPSHOT_MAX_BYTES is refused as a whole
# A snapshot is at most 15 MiB: `review.snapshot` answers with it in one frame, and the client's inbound
# buffer is 16 MiB, so a PNG near 16 MiB would not fit.
SNAPSHOT_MAX_BYTES = 15 * 1024 * 1024
# The fields `review.update` cannot clear: a null one is refused under `review.field_required`.
REQUIRED_FIELDS = ("title", "topic_type", "status", "priority", "labels", "description", "stage")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
TITLE_MAX = 300
TEXT_MAX = 10_000
WORD_MAX = 100
LABELS_MAX = 32
NAME_MAX = 200
UNKNOWN_AUTHOR = "unknown"
ORIGINS_MADE_HERE = ("app", "vr")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
# A comment may hold tabs and line breaks (F182, F205: an imported comment keeps them); any other control
# character is refused.
_CONTROL_BUT_TAB_AND_LINE_BREAK = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _refuse(status: ErrorCode, key: str, /, **args: Any) -> ProtocolError:
    return refusal(status, keyed(MESSAGES, key, **args))


def _bad(key: str, **args: Any) -> ProtocolError:
    return _refuse(ErrorCode.BAD_PARAMS, key, **args)


def _line(
    text: str, key: str, *, limit: int, allow_empty: bool = False, multi_line: bool = False, **args: Any
) -> str:
    """Trimmed text of at most `limit` characters with no control character, except tabs and line breaks
    when `multi_line`; refused under `key`."""
    value = text.strip()
    control = _CONTROL_BUT_TAB_AND_LINE_BREAK if multi_line else _CONTROL
    if (not value and not allow_empty) or len(value) > limit or control.search(value):
        raise _bad(key, limit=limit, **args)
    return value


def _description(text: str) -> str:
    """A topic's description, checked with a comment's rule (F215, T-250): tabs and line breaks are kept, as a
    BCF import keeps them, and any other control character is refused with `review.bad_text`. It may be empty,
    and a longer one than `TEXT_MAX` is refused with `review.bad_description`."""
    if _CONTROL_BUT_TAB_AND_LINE_BREAK.search(text.strip()):
        raise _bad("review.bad_text", limit=TEXT_MAX)
    return _line(text, "review.bad_description", limit=TEXT_MAX, allow_empty=True, multi_line=True)


def _entity_id(text: str) -> str:
    try:
        return str(uuid.UUID(text))
    except (ValueError, TypeError, AttributeError):
        raise _bad("review.id_not_entity", text=str(text)) from None


def _sha(text: str | None) -> str | None:
    if text is None:
        return None
    if not _SHA256.fullmatch(text):
        raise _bad("review.sha_not_digest", text=text)
    return text


def _finite(values: Iterable[float], name: str) -> tuple[float, float, float]:
    triple = tuple(float(value) for value in values)
    if len(triple) != 3 or not all(math.isfinite(value) for value in triple):
        raise _bad("review.camera_value", name=name)
    return (triple[0], triple[1], triple[2])


def _unit(values: Iterable[float], name: str) -> tuple[float, float, float]:
    x, y, z = _finite(values, name)
    length = math.sqrt(x * x + y * y + z * z)
    if length == 0.0 or not math.isfinite(length):
        raise _bad("review.camera_zero", name=name)
    return (x / length, y / length, z / length)


def _camera(dto: CameraDTO) -> Camera:
    if dto.kind not in CAMERA_KINDS:
        raise _bad("review.camera_form", kind=dto.kind)
    position = _finite(dto.position, "position")
    direction = _unit(dto.direction, "direction")
    up = _unit(dto.up, "up")
    if dto.kind == "perspective":
        if dto.field_of_view is None or dto.view_to_world_scale is not None:
            raise _bad("review.camera_form", kind="perspective without a field of view")
        if not 0.0 < dto.field_of_view < 180.0 or not math.isfinite(dto.field_of_view):
            raise _bad("review.camera_value", name="field_of_view")
        return Camera(dto.kind, position, direction, up, field_of_view=float(dto.field_of_view))
    if dto.view_to_world_scale is None or dto.field_of_view is not None:
        raise _bad("review.camera_form", kind="orthogonal without a view-to-world scale")
    if not dto.view_to_world_scale > 0.0 or not math.isfinite(dto.view_to_world_scale):
        raise _bad("review.camera_value", name="view_to_world_scale")
    return Camera(dto.kind, position, direction, up, view_to_world_scale=float(dto.view_to_world_scale))


def _pin(values: tuple[float, float, float] | None) -> tuple[float, float, float] | None:
    if values is None:
        return None
    try:
        return _finite(values, "pin")
    except ProtocolError:
        raise _bad("review.bad_pin") from None


def _labels(values: Iterable[str]) -> tuple[str, ...]:
    labels = tuple(_line(label, "review.bad_label", limit=WORD_MAX) for label in values)
    if len(labels) > LABELS_MAX:
        raise _bad("review.bad_labels", limit=LABELS_MAX)
    return tuple(dict.fromkeys(labels))


def _topic(project: ProjectState, topic_id: str) -> ReviewTopic:
    key = _entity_id(topic_id)
    topic = project.review_topics.get(key)
    if topic is None:
        raise _refuse(ErrorCode.NOT_FOUND, "review.unknown_topic", id=key)
    return topic


def _expire(session: Session) -> None:
    """Drops the uploads whose time has run out: each one's time is set by its last part."""
    now = CLOCK()
    for upload_id in [key for key, upload in session.review_uploads.items() if upload.expires <= now]:
        del session.review_uploads[upload_id]


def _viewpoint(dto: ViewpointInDTO) -> Viewpoint:
    return Viewpoint(
        guid=str(new_id()),
        camera=_camera(dto.camera),
        selected=tuple(_entity_id(item) for item in dto.selected),
        visible=tuple(_entity_id(item) for item in dto.visible),
        snapshot=_sha(dto.snapshot),
    )


def _snapshot_plan(
    session: Session, project: ProjectState, digests: Iterable[str]
) -> list[tuple[str, ReviewUpload | None]]:
    """For each digest a command names: None when the project holds its bytes already, else the upload that
    holds them. A digest neither holds is refused, before the project changes."""
    _expire(session)
    plan: list[tuple[str, ReviewUpload | None]] = []
    for digest in dict.fromkeys(digests):
        if digest in project.review_snapshots:
            plan.append((digest, None))
            continue
        upload = next((item for item in session.review_uploads.values() if item.sha256 == digest), None)
        if upload is None or upload.png is None:
            raise _refuse(ErrorCode.NOT_FOUND, "review.snapshot_unknown", sha256=digest)
        plan.append((digest, upload))
    return plan


def _take(session: Session, project: ProjectState, plan: list[tuple[str, ReviewUpload | None]]) -> None:
    """After the checks: the bytes of each upload move into the project, and the upload is gone."""
    for digest, upload in plan:
        if upload is None:
            continue
        project.review_snapshots[digest] = upload.png or b""
        for upload_id in [key for key, item in session.review_uploads.items() if item is upload]:
            del session.review_uploads[upload_id]


def _author(text: str | None) -> str:
    if text is None or not text.strip():
        return UNKNOWN_AUTHOR
    return _line(text, "review.bad_author", limit=NAME_MAX)


def _now() -> str:
    return coypub.now_iso()


def _topic_dto(topic: ReviewTopic) -> ReviewTopicDTO:
    return ReviewTopicDTO(
        id=topic.id,
        guid=topic.guid,
        title=topic.title,
        topic_type=topic.topic_type,
        status=topic.status,
        priority=topic.priority,
        labels=topic.labels,
        description=topic.description,
        assignee=topic.assignee,
        due_date=topic.due_date,
        stage=topic.stage,
        author=topic.author,
        created=topic.created,
        modified_author=topic.modified_author,
        modified=topic.modified,
        components=topic.components,
        unresolved_global_ids=topic.unresolved_global_ids,
        pin=topic.pin,
        viewpoints=tuple(_viewpoint_dto(item) for item in topic.viewpoints),
        comments=tuple(_comment_dto(item) for item in topic.comments),
        origin=topic.origin,
        related_issue=topic.related_issue,
    )


def _viewpoint_dto(viewpoint: Viewpoint) -> ViewpointDTO:
    camera = viewpoint.camera
    return ViewpointDTO(
        guid=viewpoint.guid,
        camera=CameraDTO(
            kind=camera.kind,
            position=camera.position,
            direction=camera.direction,
            up=camera.up,
            field_of_view=camera.field_of_view,
            view_to_world_scale=camera.view_to_world_scale,
        ),
        selected=viewpoint.selected,
        visible=viewpoint.visible,
        snapshot=viewpoint.snapshot,
    )


def _comment_dto(comment: Comment) -> CommentDTO:
    return CommentDTO(
        guid=comment.guid,
        author=comment.author,
        date=comment.date,
        text=comment.text,
        viewpoint=comment.viewpoint,
    )


def _summary(topic: ReviewTopic) -> ReviewTopicSummaryDTO:
    return ReviewTopicSummaryDTO(
        id=topic.id,
        guid=topic.guid,
        title=topic.title,
        topic_type=topic.topic_type,
        status=topic.status,
        priority=topic.priority,
        labels=topic.labels,
        assignee=topic.assignee,
        modified=topic.modified,
        origin=topic.origin,
        viewpoints=len(topic.viewpoints),
        comments=len(topic.comments),
        related_issue=topic.related_issue,
    )


@command("review.create", ReviewCreateParams, lambda req: "Add a review topic")
def _review_create(session: Session, project: ProjectState, req: ReviewCreateParams) -> CommandOutcome:
    title = _line(req.title, "review.bad_title", limit=TITLE_MAX)
    if req.origin not in ORIGINS_MADE_HERE:
        raise _bad("review.origin_made_here", origin=req.origin)
    viewpoint = None if req.viewpoint is None else _viewpoint(req.viewpoint)
    components = tuple(_entity_id(item) for item in req.components)
    plan = _snapshot_plan(
        session, project, [] if viewpoint is None or viewpoint.snapshot is None else [viewpoint.snapshot]
    )
    topic_id = str(new_id())
    author = _author(req.author)
    now = _now()
    topic = ReviewTopic(
        id=topic_id,
        guid=topic_id,
        title=title,
        topic_type=_line(req.topic_type, "review.bad_word", limit=WORD_MAX, field="topic_type"),
        status=_line(req.status, "review.bad_word", limit=WORD_MAX, field="status"),
        priority=_line(req.priority, "review.bad_word", limit=WORD_MAX, field="priority"),
        labels=_labels(req.labels),
        description=_description(req.description),
        assignee=_optional_name(req.assignee),
        due_date=_optional_name(req.due_date),
        stage=_line(req.stage, "review.bad_stage", limit=NAME_MAX, allow_empty=True),
        author=author,
        created=now,
        modified_author=author,
        modified=now,
        components=components,
        unresolved_global_ids=(),
        pin=_pin(req.pin),
        viewpoints=() if viewpoint is None else (viewpoint,),
        comments=(),
        origin=req.origin,
        related_issue=_optional_name(req.related_issue),
    )
    _take(session, project, plan)
    project.review_topics[topic_id] = topic
    return msgspec.to_builtins(IdResult(id=topic_id)), frozenset({(ENTITY, topic_id)})


def _optional_name(text: str | None) -> str | None:
    if text is None or not text.strip():
        return None
    return _line(text, "review.bad_name", limit=NAME_MAX)


@command("review.update", ReviewUpdateParams, lambda req: "Update a review topic")
def _review_update(session: Session, project: ProjectState, req: ReviewUpdateParams) -> CommandOutcome:
    topic = _topic(project, req.id)
    fields = req.fields
    for name in REQUIRED_FIELDS:
        if getattr(fields, name) is None:
            raise _bad("review.field_required", field=name)
    changes: dict[str, Any] = {}
    if fields.title is not msgspec.UNSET:
        changes["title"] = _line(fields.title, "review.bad_title", limit=TITLE_MAX)
    if fields.topic_type is not msgspec.UNSET:
        changes["topic_type"] = _line(
            fields.topic_type, "review.bad_word", limit=WORD_MAX, field="topic_type"
        )
    if fields.status is not msgspec.UNSET:
        changes["status"] = _line(fields.status, "review.bad_word", limit=WORD_MAX, field="status")
    if fields.priority is not msgspec.UNSET:
        changes["priority"] = _line(fields.priority, "review.bad_word", limit=WORD_MAX, field="priority")
    if fields.labels is not msgspec.UNSET:
        changes["labels"] = _labels(fields.labels)
    if fields.description is not msgspec.UNSET:
        changes["description"] = _description(fields.description)
    if fields.assignee is not msgspec.UNSET:
        changes["assignee"] = _optional_name(fields.assignee)
    if fields.due_date is not msgspec.UNSET:
        changes["due_date"] = _optional_name(fields.due_date)
    if fields.stage is not msgspec.UNSET:
        changes["stage"] = _line(fields.stage, "review.bad_stage", limit=NAME_MAX, allow_empty=True)
    if fields.pin is not msgspec.UNSET:
        changes["pin"] = _pin(fields.pin)
    author = _author(req.author)
    updated = replace(topic, **changes, modified=_now(), modified_author=author)
    project.review_topics[topic.id] = updated
    return msgspec.to_builtins(IdResult(id=topic.id)), frozenset({(ENTITY, topic.id)})


@command("review.comment", ReviewCommentParams, lambda req: "Comment on a review topic")
def _review_comment(session: Session, project: ProjectState, req: ReviewCommentParams) -> CommandOutcome:
    topic = _topic(project, req.id)
    text = _line(req.text, "review.bad_text", limit=TEXT_MAX, multi_line=True)
    viewpoint = None if req.viewpoint is None else _viewpoint(req.viewpoint)
    plan = _snapshot_plan(
        session, project, [] if viewpoint is None or viewpoint.snapshot is None else [viewpoint.snapshot]
    )
    comment = Comment(
        guid=str(new_id()),
        author=_author(req.author),
        date=_now(),
        text=text,
        viewpoint=None if viewpoint is None else viewpoint.guid,
    )
    _take(session, project, plan)
    project.review_topics[req.id] = replace(
        topic,
        comments=(*topic.comments, comment),
        viewpoints=topic.viewpoints if viewpoint is None else (*topic.viewpoints, viewpoint),
    )
    result = ReviewCommentResult(id=req.id, comment=comment.guid)
    return msgspec.to_builtins(result), frozenset({(ENTITY, req.id)})


@command("review.delete", ReviewDeleteParams, lambda req: "Delete review topics")
def _review_delete(session: Session, project: ProjectState, req: ReviewDeleteParams) -> CommandOutcome:
    if not req.ids:
        raise _bad("review.no_ids")
    ids = tuple(dict.fromkeys(req.ids))
    for topic_id in ids:
        _topic(project, topic_id)
    for topic_id in ids:
        del project.review_topics[topic_id]
    result = ReviewDeleteResult(removed=len(ids))
    return msgspec.to_builtins(result), frozenset((ENTITY, topic_id) for topic_id in ids)


def _command_handler(method: str) -> Any:
    """The feature map's handler of a command: the shared command path of `handlers.command_handler`."""

    def handle(session: Session, params: dict[str, Any] | None) -> HandlerResult:
        return handlers.command_handler(method)(session, params)

    return handle


handle_review_create = _command_handler("review.create")
handle_review_update = _command_handler("review.update")
handle_review_comment = _command_handler("review.comment")
handle_review_delete = _command_handler("review.delete")


def handle_review_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, ReviewListParams)
    found = []
    for topic in project.review_topics.values():
        if req.status is not None and topic.status != req.status:
            continue
        if req.label is not None and req.label not in topic.labels:
            continue
        if req.component is not None and req.component not in topic.components:
            continue
        found.append(topic)
    found.sort(key=lambda topic: (topic.created, topic.id), reverse=True)
    result = ReviewListResult(topics=tuple(_summary(topic) for topic in found))
    return msgspec.to_builtins(result), {}


def handle_review_get(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, ReviewGetParams)
    return msgspec.to_builtins(_topic_dto(_topic(project, req.id))), {}


def handle_review_snapshot(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, ReviewSnapshotParams)
    digest = _sha(req.sha256) or ""
    data = project.review_snapshots.get(digest)
    if data is None:
        raise _refuse(ErrorCode.NOT_FOUND, "review.snapshot_missing", sha256=digest)
    result = ReviewSnapshotResult(sha256=digest, size=len(data))
    return msgspec.to_builtins(result), {"png": np.frombuffer(data, dtype=np.uint8)}


def _check_part(req: ReviewAttachParams) -> None:
    if not 1 <= req.parts <= UPLOAD_MAX_PARTS or not 0 <= req.part < req.parts:
        raise _bad("review.bad_parts", part=req.part, parts=req.parts, max=UPLOAD_MAX_PARTS)
    if len(req.png) > UPLOAD_PART_BYTES:
        raise _bad("review.part_too_large", part=req.part, size=len(req.png))


def handle_review_attach_snapshot(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """One part of a PNG. The server's connection loop puts the part's bytes into `params["png"]`
    (app.py), so the handler reads them as a param. A refusal of a part that is out of order keeps the upload;
    one that breaks the PNG, its size or the count drops it."""
    handlers._require_hello(session)
    req = handlers._convert(params, ReviewAttachParams)
    _expire(session)
    _check_part(req)
    upload = session.review_uploads.get(req.upload_id)
    if req.part == 0:
        if upload is not None:
            raise _bad("review.part_out_of_order", part=req.part, next=0)
        upload = ReviewUpload(parts=req.parts)
        session.review_uploads[req.upload_id] = upload
    expected = 0 if upload is None else len(upload.chunks)
    if upload is None or upload.sha256 is not None or req.part != expected or req.parts != upload.parts:
        raise _bad("review.part_out_of_order", part=req.part, next=expected)
    upload.chunks.append(req.png)
    upload.expires = CLOCK() + UPLOAD_TTL_S
    if req.part + 1 < req.parts:
        return msgspec.to_builtins(ReviewAttachResult()), {}
    data = b"".join(upload.chunks)
    upload.chunks = []
    if len(data) > SNAPSHOT_MAX_BYTES:
        del session.review_uploads[req.upload_id]
        raise _bad("review.snapshot_too_large", limit=SNAPSHOT_MAX_BYTES)
    if not data.startswith(PNG_SIGNATURE) or data[12:16] != b"IHDR":
        del session.review_uploads[req.upload_id]
        raise _bad("review.not_png")
    digest = hashlib.sha256(data).hexdigest()
    upload.sha256 = digest
    upload.png = data
    return msgspec.to_builtins(ReviewAttachResult(sha256=digest)), {}

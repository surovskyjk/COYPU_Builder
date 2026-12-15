"""The `review_topic` entity rows (T-229 A, ADR 0028 §5, ADR 0014 §5).

A review topic is an `entity` row of the kind `review_topic` with no variant: every variant shows it, and
`variant.compare` does not report it. Its `data` is canonical JSON (sorted keys, no NaN), so the same topic
always gives the same bytes and an undo restores its row byte for byte. The row id is the topic's entity id.

A viewpoint's snapshot is named by its SHA-256 here; the PNG bytes are in `file_body`
(`coypub.review_images`).
"""

from __future__ import annotations

import json
import math
import re
from typing import Any

from coypu_document.message_keys import MESSAGES
from coypu_kernel.messages import MessageError, keyed
from coypu_model.review import CAMERA_KINDS, ORIGINS, Camera, Comment, ReviewTopic, Viewpoint

KIND = "review_topic"
_SHA256 = re.compile(r"[0-9a-f]{64}")
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _refuse(key: str, **args: Any) -> MessageError:
    """The keyed refusal of a row whose data is not a topic: the reader refuses the file with its sentence."""
    return keyed(MESSAGES, key, **args)


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise _refuse("review.not_finite", name=name)
    return float(value)


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str):
        raise _refuse("review.not_text", name=name)
    return value


def _optional_text(value: Any, name: str) -> str | None:
    return None if value is None else _text(value, name)


def _texts(value: Any, name: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise _refuse("review.not_list", name=name)
    return tuple(_text(item, name) for item in value)


def _vector(value: Any, name: str) -> tuple[float, float, float]:
    if not isinstance(value, list) or len(value) != 3:
        raise _refuse("review.not_vector", name=name)
    return (_number(value[0], name), _number(value[1], name), _number(value[2], name))


def _camera_data(camera: Camera) -> dict[str, Any]:
    return {
        "kind": camera.kind,
        "position": list(camera.position),
        "direction": list(camera.direction),
        "up": list(camera.up),
        "field_of_view": camera.field_of_view,
        "view_to_world_scale": camera.view_to_world_scale,
    }


def _camera_of(value: Any) -> Camera:
    if not isinstance(value, dict):
        raise _refuse("review.not_record", what="a camera")
    kind = _text(value.get("kind"), "kind")
    if kind not in CAMERA_KINDS:
        raise _refuse("review.camera_kind", kind=kind)
    field_of_view = value.get("field_of_view")
    scale = value.get("view_to_world_scale")
    return Camera(
        kind=kind,
        position=_vector(value.get("position"), "position"),
        direction=_vector(value.get("direction"), "direction"),
        up=_vector(value.get("up"), "up"),
        field_of_view=None if field_of_view is None else _number(field_of_view, "field_of_view"),
        view_to_world_scale=None if scale is None else _number(scale, "view_to_world_scale"),
    )


def _viewpoint_data(viewpoint: Viewpoint) -> dict[str, Any]:
    return {
        "guid": viewpoint.guid,
        "camera": _camera_data(viewpoint.camera),
        "selected": list(viewpoint.selected),
        "visible": list(viewpoint.visible),
        "snapshot": viewpoint.snapshot,
    }


def _viewpoint_of(value: Any) -> Viewpoint:
    if not isinstance(value, dict):
        raise _refuse("review.not_record", what="a viewpoint")
    snapshot = _optional_text(value.get("snapshot"), "snapshot")
    if snapshot is not None and not _SHA256.fullmatch(snapshot):
        raise _refuse("review.bad_sha")
    return Viewpoint(
        guid=_text(value.get("guid"), "guid"),
        camera=_camera_of(value.get("camera")),
        selected=_texts(value.get("selected"), "selected"),
        visible=_texts(value.get("visible"), "visible"),
        snapshot=snapshot,
    )


def _comment_data(comment: Comment) -> dict[str, Any]:
    return {
        "guid": comment.guid,
        "author": comment.author,
        "date": comment.date,
        "text": comment.text,
        "viewpoint": comment.viewpoint,
    }


def _comment_of(value: Any) -> Comment:
    if not isinstance(value, dict):
        raise _refuse("review.not_record", what="a comment")
    return Comment(
        guid=_text(value.get("guid"), "guid"),
        author=_text(value.get("author"), "author"),
        date=_text(value.get("date"), "date"),
        text=_text(value.get("text"), "text"),
        viewpoint=_optional_text(value.get("viewpoint"), "viewpoint"),
    )


def topic_data(topic: ReviewTopic) -> dict[str, Any]:
    """The JSON record of a topic: every field but its id, which is the row id."""
    return {
        "guid": topic.guid,
        "title": topic.title,
        "topic_type": topic.topic_type,
        "status": topic.status,
        "priority": topic.priority,
        "labels": list(topic.labels),
        "description": topic.description,
        "assignee": topic.assignee,
        "due_date": topic.due_date,
        "stage": topic.stage,
        "author": topic.author,
        "created": topic.created,
        "modified_author": topic.modified_author,
        "modified": topic.modified,
        "components": list(topic.components),
        "unresolved_global_ids": list(topic.unresolved_global_ids),
        "pin": None if topic.pin is None else list(topic.pin),
        "viewpoints": [_viewpoint_data(viewpoint) for viewpoint in topic.viewpoints],
        "comments": [_comment_data(comment) for comment in topic.comments],
        "origin": topic.origin,
        "related_issue": topic.related_issue,
    }


def topic_text(topic: ReviewTopic) -> str:
    return canonical(topic_data(topic))


def topic_of(row_id: str, data: Any) -> ReviewTopic:
    """The topic a row holds. The row id is its entity id; a row whose record does not decode is refused."""
    if not isinstance(data, dict):
        raise _refuse("review.record")
    if not _UUID.fullmatch(row_id):
        raise _refuse("review.bad_id")
    origin = _text(data.get("origin"), "origin")
    if origin not in ORIGINS:
        raise _refuse("review.bad_origin", origin=origin)
    pin = data.get("pin")
    viewpoints = data.get("viewpoints")
    comments = data.get("comments")
    if not isinstance(viewpoints, list) or not isinstance(comments, list):
        raise _refuse("review.lists")
    return ReviewTopic(
        id=row_id,
        guid=_text(data.get("guid"), "guid"),
        title=_text(data.get("title"), "title"),
        topic_type=_text(data.get("topic_type"), "topic_type"),
        status=_text(data.get("status"), "status"),
        priority=_text(data.get("priority"), "priority"),
        labels=_texts(data.get("labels"), "labels"),
        description=_text(data.get("description"), "description"),
        assignee=_optional_text(data.get("assignee"), "assignee"),
        due_date=_optional_text(data.get("due_date"), "due_date"),
        stage=_text(data.get("stage"), "stage"),
        author=_text(data.get("author"), "author"),
        created=_text(data.get("created"), "created"),
        modified_author=_text(data.get("modified_author"), "modified_author"),
        modified=_text(data.get("modified"), "modified"),
        components=_texts(data.get("components"), "components"),
        unresolved_global_ids=_texts(data.get("unresolved_global_ids"), "unresolved_global_ids"),
        pin=None if pin is None else _vector(pin, "pin"),
        viewpoints=tuple(_viewpoint_of(item) for item in viewpoints),
        comments=tuple(_comment_of(item) for item in comments),
        origin=origin,
        related_issue=_optional_text(data.get("related_issue"), "related_issue"),
    )


def snapshot_hashes(topic: ReviewTopic) -> tuple[str, ...]:
    """The SHA-256 of each snapshot the topic names, in its viewpoints' order, without repeats."""
    found = [viewpoint.snapshot for viewpoint in topic.viewpoints if viewpoint.snapshot is not None]
    return tuple(dict.fromkeys(found))

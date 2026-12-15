"""Review topics (ADR 0028 §5, T-229 A): the BCF-shaped review record the document keeps as user data.

A topic is shared by every variant (its row has no variant, as context does). Its viewpoints hold cameras in
float64 world coordinates (E, N, H), the selected and visible components by entity id, and at most one
snapshot by its SHA-256. A comment is an append-only note with its own GUID. Every field is a plain value:
the codec in `coypu_document.review_rows` keeps the record as canonical JSON.
"""

from __future__ import annotations

from dataclasses import dataclass

ORIGINS: tuple[str, ...] = ("app", "vr", "bcf")
"""Where a topic came from (ADR 0028 §5): made in the app, in VR (T-239), or read from a BCF archive."""

CAMERA_KINDS: tuple[str, ...] = ("perspective", "orthogonal")
"""The two camera kinds BCF 3.0 names."""


@dataclass(frozen=True)
class Camera:
    """A camera in world coordinates. `field_of_view` (degrees, vertical) belongs to a perspective camera,
    `view_to_world_scale` to an orthogonal one. `direction` and `up` are unit vectors."""

    kind: str
    position: tuple[float, float, float]
    direction: tuple[float, float, float]
    up: tuple[float, float, float]
    field_of_view: float | None = None
    view_to_world_scale: float | None = None


@dataclass(frozen=True)
class Viewpoint:
    guid: str
    camera: Camera
    selected: tuple[str, ...] = ()  # entity ids
    visible: tuple[str, ...] = ()  # entity ids
    snapshot: str | None = None  # the SHA-256 of the PNG, or None


@dataclass(frozen=True)
class Comment:
    guid: str
    author: str
    date: str
    text: str
    viewpoint: str | None = None  # the GUID of a viewpoint of the same topic, or None


@dataclass(frozen=True)
class ReviewTopic:
    """One review topic. `id` is the entity id (a dashed UUID text); `guid` is the BCF topic GUID, the same
    UUID for a topic made in the app. `assignee` and `due_date` are None when unset; `pin` is [E, N, H] in the
    project CRS, or None; `related_issue` is a check issue id, or None."""

    id: str
    guid: str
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
    components: tuple[str, ...]
    unresolved_global_ids: tuple[str, ...]
    pin: tuple[float, float, float] | None
    viewpoints: tuple[Viewpoint, ...]
    comments: tuple[Comment, ...]
    origin: str
    related_issue: str | None = None

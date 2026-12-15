"""The BCF 3.0 values the reader and the writer hold (ADR 0028 §5, T-229 A). They are BCF's own: a camera in
the file's coordinates, a component by its IFC GlobalId, a snapshot as PNG bytes. The mapping from a review
topic is the server's (T-229 B); this package imports nothing of the model.

Elements the package does not model are kept as raw XML (`extra`), in their order, and written back after the
modelled ones, so a read and a write give the same archive again."""

from __future__ import annotations

from dataclasses import dataclass, field

from coypu_io_bcf.message_keys import MESSAGES
from coypu_kernel.messages import MessageError, keyed

BCF_VERSION = "3.0"
CAMERA_PERSPECTIVE = "perspective"
CAMERA_ORTHOGONAL = "orthogonal"


def fail(key: str, **args: object) -> MessageError:
    """The keyed refusal of this package (ADR 0019): `raise fail("bcf.bad_guid", text=...)`."""
    return keyed(MESSAGES, key, **args)


@dataclass(frozen=True)
class BcfCamera:
    """A camera: `kind` is `perspective` (with `field_of_view`, in degrees, vertical) or `orthogonal` (with
    `view_to_world_scale`). `direction` and `up` are unit vectors; the position is in the file's
    coordinates."""

    kind: str
    position: tuple[float, float, float]
    direction: tuple[float, float, float]
    up: tuple[float, float, float]
    field_of_view: float | None = None
    view_to_world_scale: float | None = None
    extra: tuple[bytes, ...] = field(default=(), repr=False)  # raw XML of the camera's unknown elements


@dataclass(frozen=True)
class BcfViewpoint:
    guid: str
    camera: BcfCamera
    selected: tuple[str, ...] = ()  # IFC GlobalIds of the selected components
    visible: tuple[str, ...] = ()  # IFC GlobalIds of the components the viewpoint shows (its exceptions)
    snapshot: bytes | None = field(default=None, repr=False)  # the PNG, or None
    # Raw XML, kept as read: the `.bcfv` elements the package does not model (clipping planes, bitmaps,
    # lines), the `Components` element's other children, and the markup's `Viewpoints` element's other ones.
    extra: tuple[bytes, ...] = field(default=(), repr=False)
    components_extra: tuple[bytes, ...] = field(default=(), repr=False)
    markup_extra: tuple[bytes, ...] = field(default=(), repr=False)


@dataclass(frozen=True)
class BcfComment:
    guid: str
    date: str
    author: str
    text: str
    viewpoint: str | None = None  # the GUID of a viewpoint of the same topic
    modified: str | None = None
    modified_author: str | None = None
    extra: tuple[bytes, ...] = field(default=(), repr=False)


@dataclass(frozen=True)
class BcfTopic:
    guid: str
    title: str
    topic_type: str
    status: str
    created: str
    created_author: str
    priority: str | None = None
    labels: tuple[str, ...] = ()
    modified: str | None = None
    modified_author: str | None = None
    due_date: str | None = None
    assignee: str | None = None
    stage: str | None = None
    description: str | None = None
    viewpoints: tuple[BcfViewpoint, ...] = ()
    comments: tuple[BcfComment, ...] = ()
    extra: tuple[bytes, ...] = field(default=(), repr=False)  # raw XML of the topic's own unknown elements
    markup_extra: tuple[bytes, ...] = field(default=(), repr=False)  # raw XML of the markup's other elements


@dataclass(frozen=True)
class BcfArchive:
    """A BCF 3.0 archive: its topics, in GUID order, and the bytes of its `documents.xml` when it had one
    (kept as read, never created)."""

    topics: tuple[BcfTopic, ...] = ()
    documents: bytes | None = field(default=None, repr=False)

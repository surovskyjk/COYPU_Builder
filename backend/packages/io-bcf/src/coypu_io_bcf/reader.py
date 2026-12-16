"""Reads a BCF 3.0 archive (ADR 0028 §5, T-229 A). The archive is untrusted: it is opened with `zipfile`, its
members are read by name only, and nothing is extracted to disk.

Before a member is read, its declared size and the archive's total are checked against the limits below. A
member name that is absolute, holds a drive, a backslash or `..`, or repeats is refused with its key. The XML
is parsed with `xml.etree` (expat), whose amplification limits apply; no external entity is resolved, and
XML that declares a document type is refused before it is parsed (F169). A member that `zipfile` cannot read
(a bad CRC, a broken stream) is refused with its key too. The elements the package does not model are kept as
raw XML, as the writer expects them.
"""

from __future__ import annotations

import io
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from coypu_io_bcf.model import (
    BCF_VERSION,
    CAMERA_ORTHOGONAL,
    CAMERA_PERSPECTIVE,
    BcfArchive,
    BcfCamera,
    BcfComment,
    BcfTopic,
    BcfViewpoint,
    fail,
)
from coypu_io_bcf.schema_check import (
    CAMERA_REQUIRED,
    COMMENT_ORDER,
    GUID,
    MARKUP_NAME,
    MARKUP_ORDER,
    TOPIC_ORDER,
    VERSION_MEMBER,
    VIEWPOINTS_ORDER,
    VISINFO_NAME,
    child,
    children,
    local,
    named,
    read_member,
    refuse_doctype,
)

MAX_MEMBER_BYTES = 16 * 1024 * 1024
"""The largest member the reader reads: a snapshot is at most 16 MiB (ADR 0028 §5, T-229 A2)."""
MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
"""The most the members of an archive may declare together: the 200-topic budget of 1 MiB snapshots fits."""
MAX_MEMBERS = 4096
DOCUMENTS_MEMBER = "documents.xml"
_VISINFO_ORDER_KNOWN = ("Components", "PerspectiveCamera", "OrthogonalCamera")
_COMPONENTS_KNOWN = ("Selection", "Visibility")


def _check_name(name: str) -> None:
    if (
        not name
        or name.startswith(("/", "\\"))
        or ":" in name[:2]
        or "\\" in name
        or "\x00" in name
        or ".." in name.split("/")
    ):
        raise fail("bcf.unsafe_name", member=name)


def _raw(element: ET.Element) -> bytes:
    element.tail = None
    return ET.tostring(element, encoding="utf-8")


def _raw_except(element: ET.Element, known: tuple[str, ...]) -> tuple[bytes, ...]:
    return tuple(_raw(item) for item in children(element) if local(item.tag) not in known)


def _parse(data: bytes, member: str) -> ET.Element:
    refuse_doctype(data, member)
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise fail("bcf.xml", member=member, reason=str(exc)) from exc


def _number(text: str | None, member: str) -> float:
    try:
        value = float((text or "").strip())
    except ValueError:
        raise fail("bcf.bad_number", text=text or "", member=member) from None
    if value != value or value in (float("inf"), float("-inf")):
        raise fail("bcf.bad_number", text=text or "", member=member)
    return value


def _text_of(element: ET.Element, name: str, member: str, required: bool = False) -> str | None:
    found = child(element, name)
    if found is None:
        if required:
            raise fail("bcf.xml", member=member, reason=f"the element {name} is missing")
        return None
    return found.text or ""


def _guid(text: str | None, member: str) -> str:
    if text is None or not GUID.fullmatch(text):
        raise fail("bcf.bad_guid", text=text or "")
    return text


def _vector(camera: ET.Element, name: str, member: str) -> tuple[float, float, float]:
    element = child(camera, name)
    if element is None:
        raise fail("bcf.xml", member=member, reason=f"the camera has no {name}")
    x, y, z = (_number(_text_of(element, axis, member, required=True), member) for axis in ("X", "Y", "Z"))
    return (x, y, z)


def _components(root: ET.Element, member: str) -> tuple[tuple[str, ...], tuple[str, ...], tuple[bytes, ...]]:
    components = child(root, "Components")
    if components is None:
        return (), (), ()
    selected = _guids_in(child(components, "Selection"))
    visible = _guids_in(child(components, "Visibility"))
    return selected, visible, _raw_except(components, _COMPONENTS_KNOWN)


def _guids_in(element: ET.Element | None) -> tuple[str, ...]:
    if element is None:
        return ()
    return tuple(item.get("IfcGuid", "") for item in element.iter() if local(item.tag) == "Component")


def _camera(root: ET.Element, member: str) -> BcfCamera:
    found = [name for name in CAMERA_REQUIRED if child(root, name) is not None]
    if len(found) != 1:
        raise fail("bcf.bad_camera", member=member)
    name = found[0]
    element = child(root, name)
    assert element is not None
    kind = CAMERA_PERSPECTIVE if name == "PerspectiveCamera" else CAMERA_ORTHOGONAL
    field_of_view = view_scale = None
    if kind == CAMERA_PERSPECTIVE:
        field_of_view = _number(_text_of(element, "FieldOfView", member, required=True), member)
    else:
        view_scale = _number(_text_of(element, "ViewToWorldScale", member, required=True), member)
    return BcfCamera(
        kind=kind,
        position=_vector(element, "CameraViewPoint", member),
        direction=_vector(element, "CameraDirection", member),
        up=_vector(element, "CameraUpVector", member),
        field_of_view=field_of_view,
        view_to_world_scale=view_scale,
        extra=_raw_except(element, CAMERA_REQUIRED[name]),
    )


class _Reader:
    def __init__(self, archive: zipfile.ZipFile, names: frozenset[str]) -> None:
        self.archive = archive
        self.names = names

    def member(self, name: str) -> bytes:
        _check_name(name)
        return read_member(self.archive, name)

    def viewpoint(self, folder: str, owner: str, element: ET.Element) -> BcfViewpoint:
        guid = _guid(element.get("Guid"), owner)
        view_file = _text_of(element, "Viewpoint", owner, required=True) or ""
        visinfo_name = f"{folder}/{view_file.strip()}"
        _check_name(visinfo_name)
        if visinfo_name not in self.names:
            raise fail("bcf.missing_member", member=visinfo_name, owner=owner)
        root = _parse(self.member(visinfo_name), visinfo_name)
        if local(root.tag) != VISINFO_NAME:
            raise fail("bcf.xml", member=visinfo_name, reason="the root is not VisualizationInfo")
        selected, visible, components_extra = _components(root, visinfo_name)
        snapshot = _text_of(element, "Snapshot", owner)
        snapshot_bytes = None
        if snapshot is not None and snapshot.strip():
            snapshot_name = f"{folder}/{snapshot.strip()}"
            _check_name(snapshot_name)
            if snapshot_name not in self.names:
                raise fail("bcf.missing_member", member=snapshot_name, owner=owner)
            snapshot_bytes = self.member(snapshot_name)
        return BcfViewpoint(
            guid=guid,
            camera=_camera(root, visinfo_name),
            selected=selected,
            visible=visible,
            snapshot=snapshot_bytes,
            extra=_raw_except(root, _VISINFO_ORDER_KNOWN),
            components_extra=components_extra,
            markup_extra=_raw_except(element, VIEWPOINTS_ORDER),
        )

    def comment(self, owner: str, element: ET.Element) -> BcfComment:
        viewpoint = child(element, "Viewpoint")
        viewpoint_guid = None if viewpoint is None else _guid(viewpoint.get("Guid"), owner)
        modified = _text_of(element, "ModifiedDate", owner)
        modified_author = _text_of(element, "ModifiedAuthor", owner)
        return BcfComment(
            guid=_guid(element.get("Guid"), owner),
            date=_text_of(element, "Date", owner, required=True) or "",
            author=_text_of(element, "Author", owner, required=True) or "",
            text=_text_of(element, "Comment", owner) or "",
            viewpoint=viewpoint_guid,
            modified=modified,
            modified_author=modified_author,
            extra=_raw_except(element, COMMENT_ORDER),
        )

    def topic(self, folder: str, member: str) -> BcfTopic:
        root = _parse(self.member(member), member)
        if local(root.tag) != "Markup":
            raise fail("bcf.xml", member=member, reason="the root is not Markup")
        topic = child(root, "Topic")
        if topic is None:
            raise fail("bcf.xml", member=member, reason="there is no Topic element")
        guid = _guid(topic.get("Guid"), member)
        labels = tuple(item.text or "" for item in named(topic, "Labels"))
        viewpoints = tuple(self.viewpoint(folder, member, item) for item in named(root, "Viewpoints"))
        comments = tuple(self.comment(member, item) for item in named(root, "Comment"))
        return BcfTopic(
            guid=guid,
            title=_text_of(topic, "Title", member, required=True) or "",
            topic_type=topic.get("TopicType", ""),
            status=topic.get("TopicStatus", ""),
            created=_text_of(topic, "CreationDate", member, required=True) or "",
            created_author=_text_of(topic, "CreationAuthor", member, required=True) or "",
            priority=_text_of(topic, "Priority", member),
            labels=labels,
            modified=_text_of(topic, "ModifiedDate", member),
            modified_author=_text_of(topic, "ModifiedAuthor", member),
            due_date=_text_of(topic, "DueDate", member),
            assignee=_text_of(topic, "AssignedTo", member),
            stage=_text_of(topic, "Stage", member),
            description=_text_of(topic, "Description", member),
            viewpoints=viewpoints,
            comments=comments,
            extra=_raw_except(topic, TOPIC_ORDER),
            markup_extra=_raw_except(root, MARKUP_ORDER),
        )


def _version(archive: zipfile.ZipFile, names: frozenset[str]) -> None:
    if VERSION_MEMBER not in names:
        raise fail("bcf.missing_version")
    root = _parse(read_member(archive, VERSION_MEMBER), VERSION_MEMBER)
    found = root.get("VersionId")
    if found != BCF_VERSION:
        raise fail("bcf.version_unsupported", found=str(found))


def _limits(infos: list[zipfile.ZipInfo]) -> frozenset[str]:
    if len(infos) > MAX_MEMBERS:
        raise fail("bcf.too_many_members", count=len(infos), limit=MAX_MEMBERS)
    names: set[str] = set()
    total = 0
    for info in infos:
        _check_name(info.filename)
        if info.filename in names:
            raise fail("bcf.duplicate_member", member=info.filename)
        names.add(info.filename)
        if info.file_size > MAX_MEMBER_BYTES:
            raise fail(
                "bcf.member_too_large", member=info.filename, size=info.file_size, limit=MAX_MEMBER_BYTES
            )
        total += info.file_size
        if total > MAX_ARCHIVE_BYTES:
            raise fail("bcf.archive_too_large", size=total, limit=MAX_ARCHIVE_BYTES)
    return frozenset(names)


def _read(archive: zipfile.ZipFile) -> BcfArchive:
    names = _limits(archive.infolist())
    _version(archive, names)
    documents = read_member(archive, DOCUMENTS_MEMBER) if DOCUMENTS_MEMBER in names else None
    if documents is not None:
        refuse_doctype(documents, DOCUMENTS_MEMBER)  # kept as bytes, never parsed, but refused all the same
    reader = _Reader(archive, names)
    topics: list[BcfTopic] = []
    for member in sorted(names):
        folder, _, leaf = member.rpartition("/")
        if leaf == MARKUP_NAME and folder and "/" not in folder:
            topics.append(reader.topic(folder, member))
    topics.sort(key=lambda topic: topic.guid)
    return BcfArchive(topics=tuple(topics), documents=documents)


def read_bcf(path: Path | str) -> BcfArchive:
    """The archive at `path`, as its topics in GUID order. A refusal names its key (`fail`)."""
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise fail("bcf.not_zip", path=str(path)) from exc
    except OSError as exc:
        raise fail("bcf.cannot_read", path=str(path), reason=exc.strerror or str(exc)) from exc
    with archive:
        return _read(archive)


def read_bytes(data: bytes) -> BcfArchive:
    """The archive held in `data`, read the same way as `read_bcf`."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise fail("bcf.not_zip", path="<bytes>") from exc
    with archive:
        return _read(archive)

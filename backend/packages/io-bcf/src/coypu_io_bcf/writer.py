"""Writes a BCF 3.0 archive (ADR 0028 §5, T-229 A). The output is deterministic: topics by GUID, each folder's
members in name order, the elements in the schema order of `schema_check`, the numbers as `repr` of a float
(exact), and every zip entry with the same fixed time, attributes and creating system. The XML members are
deflated and the PNG snapshots stored. Unknown elements the reader kept are written after the modelled ones,
in their order, so a second write gives the same bytes.
"""

from __future__ import annotations

import io
import os
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import IO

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
    EXTENSIONS_MEMBER,
    GUID,
    MARKUP_NAME,
    VERSION_MEMBER,
)

FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
"""The time of every zip entry: the first time a zip file can hold, so no clock is read (ADR 0028 §3)."""
_CREATE_SYSTEM = 3  # Unix, whatever platform writes: the entries are the same on every machine
_FILE_MODE = 0o644
DOCUMENTS_MEMBER = "documents.xml"
STORED_SUFFIX = ".png"
"""Snapshots are stored, not deflated: a PNG is compressed already, and deflating 200 MiB of them again
would take the 200-topic archive past its 5 s budget (ADR 0028 §7) for nothing."""


def _number(value: float, member: str) -> str:
    if value != value or value in (float("inf"), float("-inf")):
        raise fail("bcf.bad_number", text=repr(value), member=member)
    return repr(float(value))


def _guid(text: str, member: str) -> str:
    if not GUID.fullmatch(text):
        raise fail("bcf.bad_guid", text=text)
    return text


def _text(parent: ET.Element, name: str, text: str) -> ET.Element:
    element = ET.SubElement(parent, name)
    element.text = text
    return element


def _raw_into(parent: ET.Element, raw: tuple[bytes, ...]) -> None:
    for item in raw:
        parent.append(ET.fromstring(item))


def _xml(root: ET.Element) -> bytes:
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _vector(parent: ET.Element, name: str, values: tuple[float, float, float], member: str) -> None:
    element = ET.SubElement(parent, name)
    for axis, value in zip(("X", "Y", "Z"), values, strict=True):
        _text(element, axis, _number(value, member))


def _camera(parent: ET.Element, camera: BcfCamera, member: str) -> None:
    if camera.kind == CAMERA_PERSPECTIVE:
        if camera.field_of_view is None:
            raise fail("bcf.bad_value", element="FieldOfView", member=member, text="None")
        name = "PerspectiveCamera"
    elif camera.kind == CAMERA_ORTHOGONAL:
        if camera.view_to_world_scale is None:
            raise fail("bcf.bad_value", element="ViewToWorldScale", member=member, text="None")
        name = "OrthogonalCamera"
    else:
        raise fail("bcf.bad_camera", member=member)
    element = ET.SubElement(parent, name)
    _vector(element, "CameraViewPoint", camera.position, member)
    _vector(element, "CameraDirection", camera.direction, member)
    _vector(element, "CameraUpVector", camera.up, member)
    if camera.kind == CAMERA_PERSPECTIVE:
        _text(element, "FieldOfView", _number(camera.field_of_view or 0.0, member))
    else:
        _text(element, "ViewToWorldScale", _number(camera.view_to_world_scale or 0.0, member))
    _raw_into(element, camera.extra)


def _visinfo(viewpoint: BcfViewpoint, member: str) -> bytes:
    root = ET.Element("VisualizationInfo", {"Guid": viewpoint.guid})
    if viewpoint.selected or viewpoint.visible or viewpoint.components_extra:
        components = ET.SubElement(root, "Components")
        if viewpoint.selected:
            selection = ET.SubElement(components, "Selection")
            for guid in viewpoint.selected:
                ET.SubElement(selection, "Component", {"IfcGuid": guid})
        if viewpoint.visible:
            visibility = ET.SubElement(components, "Visibility", {"DefaultVisibility": "false"})
            exceptions = ET.SubElement(visibility, "Exceptions")
            for guid in viewpoint.visible:
                ET.SubElement(exceptions, "Component", {"IfcGuid": guid})
        _raw_into(components, viewpoint.components_extra)
    _camera(root, viewpoint.camera, member)
    _raw_into(root, viewpoint.extra)
    return _xml(root)


def _comment(comment: BcfComment, member: str) -> ET.Element:
    element = ET.Element("Comment", {"Guid": _guid(comment.guid, member)})
    _text(element, "Date", comment.date)
    _text(element, "Author", comment.author)
    _text(element, "Comment", comment.text)
    if comment.viewpoint is not None:
        ET.SubElement(element, "Viewpoint", {"Guid": _guid(comment.viewpoint, member)})
    if comment.modified is not None:
        _text(element, "ModifiedDate", comment.modified)
    if comment.modified_author is not None:
        _text(element, "ModifiedAuthor", comment.modified_author)
    _raw_into(element, comment.extra)
    return element


def _viewpoints(viewpoint: BcfViewpoint, member: str) -> ET.Element:
    element = ET.Element("Viewpoints", {"Guid": _guid(viewpoint.guid, member)})
    _text(element, "Viewpoint", f"{viewpoint.guid}.bcfv")
    if viewpoint.snapshot is not None:
        _text(element, "Snapshot", f"{viewpoint.guid}.png")
    _raw_into(element, viewpoint.markup_extra)
    return element


def _markup(topic: BcfTopic) -> bytes:
    member = f"{topic.guid}/{MARKUP_NAME}"
    root = ET.Element("Markup")
    head = ET.SubElement(
        root,
        "Topic",
        {"Guid": _guid(topic.guid, member), "TopicType": topic.topic_type, "TopicStatus": topic.status},
    )
    _text(head, "Title", topic.title)
    if topic.priority is not None:
        _text(head, "Priority", topic.priority)
    for label in topic.labels:
        _text(head, "Labels", label)
    _text(head, "CreationDate", topic.created)
    _text(head, "CreationAuthor", topic.created_author)
    if topic.modified is not None:
        _text(head, "ModifiedDate", topic.modified)
    if topic.modified_author is not None:
        _text(head, "ModifiedAuthor", topic.modified_author)
    if topic.due_date is not None:
        _text(head, "DueDate", topic.due_date)
    if topic.assignee is not None:
        _text(head, "AssignedTo", topic.assignee)
    if topic.stage is not None:
        _text(head, "Stage", topic.stage)
    if topic.description is not None:
        _text(head, "Description", topic.description)
    _raw_into(head, topic.extra)
    for comment in topic.comments:
        root.append(_comment(comment, member))
    for viewpoint in topic.viewpoints:
        root.append(_viewpoints(viewpoint, member))
    _raw_into(root, topic.markup_extra)
    return _xml(root)


def _version() -> bytes:
    root = ET.Element("Version", {"VersionId": BCF_VERSION})
    _text(root, "DetailedVersion", BCF_VERSION)
    return _xml(root)


def _extensions(topics: tuple[BcfTopic, ...]) -> bytes:
    topic_types = sorted({topic.topic_type for topic in topics})
    statuses = sorted({topic.status for topic in topics})
    priorities = sorted({topic.priority for topic in topics if topic.priority is not None})
    labels = sorted({label for topic in topics for label in topic.labels})
    root = ET.Element("Extensions")
    for name, values in (
        ("TopicType", topic_types),
        ("TopicStatus", statuses),
        ("Priority", priorities),
        ("TopicLabel", labels),
    ):
        for value in values:
            _text(root, name, value)
    return _xml(root)


def _members(archive: BcfArchive) -> dict[str, bytes]:
    """Every member of the archive, by its name in the zip file."""
    members: dict[str, bytes] = {
        VERSION_MEMBER: _version(),
        EXTENSIONS_MEMBER: _extensions(archive.topics),
    }
    if archive.documents is not None:
        members[DOCUMENTS_MEMBER] = archive.documents
    for topic in sorted(archive.topics, key=lambda item: item.guid):
        folder = topic.guid
        members[f"{folder}/{MARKUP_NAME}"] = _markup(topic)
        for viewpoint in topic.viewpoints:
            name = f"{folder}/{viewpoint.guid}"
            members[f"{name}.bcfv"] = _visinfo(viewpoint, f"{name}.bcfv")
            if viewpoint.snapshot is not None:
                members[f"{name}.png"] = viewpoint.snapshot
    return members


def _zip_into(members: dict[str, bytes], target: Path | IO[bytes]) -> None:
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zipped:
        for name, data in sorted(members.items()):
            info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
            info.compress_type = zipfile.ZIP_STORED if name.endswith(STORED_SUFFIX) else zipfile.ZIP_DEFLATED
            info.create_system = _CREATE_SYSTEM
            info.external_attr = _FILE_MODE << 16
            zipped.writestr(info, data)


def to_bytes(archive: BcfArchive) -> bytes:
    """The archive's zip bytes: the same for the same archive, on every platform."""
    buffer = io.BytesIO()
    _zip_into(_members(archive), buffer)
    return buffer.getvalue()


def write_bcf(archive: BcfArchive, path: Path | str) -> None:
    """Writes the archive to `path` through a temporary file beside it, which then replaces `path`. The bytes
    are those of `to_bytes`, written as they are made: 200 snapshots are not held a second time."""
    target = Path(path)
    members = _members(archive)
    temporary = target.with_name(target.name + ".part")
    try:
        _zip_into(members, temporary)
        os.replace(temporary, target)
    except OSError as exc:
        temporary.unlink(missing_ok=True)
        raise fail("bcf.cannot_write", path=str(path), reason=exc.strerror or str(exc)) from exc

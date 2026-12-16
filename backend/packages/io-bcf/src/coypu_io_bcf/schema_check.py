"""The shape of a BCF 3.0 archive, checked without a schema file (ADR 0028 §5, T-229 A).

The tables below are the element orders and the required elements this package reads and writes, written
from the BCF 3.0 format as it is used. An element a table does not name is not checked, so an archive may
carry extensions the package does not model. `check_archive` reports each problem as a keyed sentence; an
archive with none passes. The reader and the writer take their element names from these tables too.
"""

from __future__ import annotations

import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections.abc import Sequence
from pathlib import Path
from xml.parsers import expat

from coypu_io_bcf.model import BCF_VERSION, fail
from coypu_kernel.messages import MessageError

VERSION_MEMBER = "bcf.version"
EXTENSIONS_MEMBER = "extensions.xml"
MARKUP_NAME = "markup.bcf"
VISINFO_NAME = "VisualizationInfo"

GUID = re.compile(r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}")

MARKUP_ORDER: tuple[str, ...] = ("Topic", "Comment", "Viewpoints")
MARKUP_REQUIRED: tuple[str, ...] = ("Topic",)
TOPIC_ORDER: tuple[str, ...] = (
    "Title",
    "Priority",
    "Labels",
    "CreationDate",
    "CreationAuthor",
    "ModifiedDate",
    "ModifiedAuthor",
    "DueDate",
    "AssignedTo",
    "Stage",
    "Description",
)
TOPIC_REQUIRED: tuple[str, ...] = ("Title", "CreationDate", "CreationAuthor")
COMMENT_ORDER: tuple[str, ...] = ("Date", "Author", "Comment", "Viewpoint", "ModifiedDate", "ModifiedAuthor")
COMMENT_REQUIRED: tuple[str, ...] = ("Date", "Author")
VIEWPOINTS_ORDER: tuple[str, ...] = ("Viewpoint", "Snapshot")
VIEWPOINTS_REQUIRED: tuple[str, ...] = ("Viewpoint",)
VISINFO_ORDER: tuple[str, ...] = ("Components", "PerspectiveCamera", "OrthogonalCamera")
COMPONENTS_ORDER: tuple[str, ...] = ("Selection", "Visibility")
CAMERA_REQUIRED: dict[str, tuple[str, ...]] = {
    "PerspectiveCamera": ("CameraViewPoint", "CameraDirection", "CameraUpVector", "FieldOfView"),
    "OrthogonalCamera": ("CameraViewPoint", "CameraDirection", "CameraUpVector", "ViewToWorldScale"),
}
CAMERA_ORDER: tuple[str, ...] = (
    "CameraViewPoint",
    "CameraDirection",
    "CameraUpVector",
    "FieldOfView",
    "ViewToWorldScale",
)
VECTOR_ORDER: tuple[str, ...] = ("X", "Y", "Z")


DOCTYPE = b"<!DOCTYPE"
READ_ERRORS: tuple[type[BaseException], ...] = (
    zipfile.BadZipFile,
    zlib.error,
    EOFError,
    NotImplementedError,
    RuntimeError,
)
"""What `ZipFile.read` raises on a damaged member: a bad CRC, a broken deflate stream, a member cut short, a
compression it cannot read, or an encrypted member."""


class _Doctype(Exception):
    pass


def _stop_at_doctype(*_args: object) -> None:
    raise _Doctype


def refuse_doctype(data: bytes, member: str) -> None:
    """Refuses XML that declares a document type, before it is parsed into a tree (F169). A BCF file needs
    none, and refusing it keeps every entity declaration out, whatever expat would do with it. The bytes are
    searched first; a pass of expat that stops at the declaration finds one in another encoding."""
    if DOCTYPE in data:
        raise fail("bcf.doctype", member=member)
    parser = expat.ParserCreate()
    parser.StartDoctypeDeclHandler = _stop_at_doctype
    try:
        parser.Parse(data, True)
    except _Doctype:
        raise fail("bcf.doctype", member=member) from None
    except expat.ExpatError:
        return  # not well-formed: the parse that follows refuses it under its own key


def read_member(archive: zipfile.ZipFile, name: str) -> bytes:
    """The bytes of one member; a damaged member is refused with its key, never an unkeyed error (F169)."""
    try:
        return archive.read(name)
    except READ_ERRORS as exc:
        raise fail("bcf.corrupt_member", member=name, reason=str(exc) or type(exc).__name__) from None


def local(tag: object) -> str:
    """The element name without its namespace."""
    return str(tag).rsplit("}", 1)[-1]


def children(element: ET.Element) -> list[ET.Element]:
    return [item for item in element if isinstance(item.tag, str)]


def child(element: ET.Element, name: str) -> ET.Element | None:
    return next((item for item in children(element) if local(item.tag) == name), None)


def named(element: ET.Element, name: str) -> list[ET.Element]:
    return [item for item in children(element) if local(item.tag) == name]


def check_order(
    member: str, element: ET.Element, order: Sequence[str], required: Sequence[str]
) -> list[MessageError]:
    """Each required name is present, and the named children that the order lists come in that order."""
    problems: list[MessageError] = []
    names = [local(item.tag) for item in children(element)]
    for name in required:
        if name not in names:
            problems.append(fail("bcf.schema.element_missing", member=member, element=name))
    ranks = [order.index(name) for name in names if name in order]
    for before, after in zip(ranks, ranks[1:], strict=False):
        if after < before:
            problems.append(fail("bcf.schema.order", member=member, element=order[after]))
            break
    return problems


def _guid_problem(member: str, text: str | None) -> MessageError | None:
    if text is None or not GUID.fullmatch(text):
        return fail("bcf.schema.guid", member=member, text="" if text is None else text)
    return None


def _parse(data: bytes | MessageError, member: str) -> ET.Element | MessageError:
    if isinstance(data, MessageError):
        return data
    try:
        refuse_doctype(data, member)
        return ET.fromstring(data)
    except MessageError as exc:
        return exc
    except ET.ParseError as exc:
        return fail("bcf.schema.xml", member=member, reason=str(exc))


def _read(archive: zipfile.ZipFile, name: str) -> bytes | MessageError:
    try:
        return read_member(archive, name)
    except MessageError as exc:
        return exc


def _check_camera(member: str, camera: ET.Element, kind: str) -> list[MessageError]:
    problems = check_order(member, camera, CAMERA_ORDER, CAMERA_REQUIRED[kind])
    for vector_name in ("CameraViewPoint", "CameraDirection", "CameraUpVector"):
        vector = child(camera, vector_name)
        if vector is not None:
            problems += check_order(member, vector, VECTOR_ORDER, VECTOR_ORDER)
    return problems


def _check_visinfo(member: str, data: bytes | MessageError, guid: str | None) -> list[MessageError]:
    root = _parse(data, member)
    if isinstance(root, MessageError):
        return [root]
    if local(root.tag) != VISINFO_NAME:
        return [fail("bcf.schema.element_missing", member=member, element=VISINFO_NAME)]
    problems: list[MessageError] = []
    problem = _guid_problem(member, root.get("Guid"))
    if problem is not None:
        problems.append(problem)
    cameras = [name for name in CAMERA_REQUIRED if child(root, name) is not None]
    if len(cameras) != 1:
        problems.append(fail("bcf.schema.camera", member=member, count=len(cameras)))
    problems += check_order(member, root, VISINFO_ORDER, ())
    for name in cameras:
        problems += _check_camera(member, child(root, name), name)
    components = child(root, "Components")
    if components is not None:
        problems += check_order(member, components, COMPONENTS_ORDER, ())
    return problems


def _check_topic(archive: zipfile.ZipFile, names: set[str], member: str, folder: str) -> list[MessageError]:
    markup = _parse(_read(archive, member), member)
    if isinstance(markup, MessageError):
        return [markup]
    problems = check_order(member, markup, MARKUP_ORDER, MARKUP_REQUIRED)
    topic = child(markup, "Topic")
    if topic is not None:
        problem = _guid_problem(member, topic.get("Guid"))
        if problem is not None:
            problems.append(problem)
        elif topic.get("Guid") != folder:
            problems.append(fail("bcf.schema.guid_folder", member=member, guid=str(topic.get("Guid"))))
        problems += check_order(member, topic, TOPIC_ORDER, TOPIC_REQUIRED)
    for comment in named(markup, "Comment"):
        problem = _guid_problem(member, comment.get("Guid"))
        if problem is not None:
            problems.append(problem)
        problems += check_order(member, comment, COMMENT_ORDER, COMMENT_REQUIRED)
    for viewpoints in named(markup, "Viewpoints"):
        problem = _guid_problem(member, viewpoints.get("Guid"))
        if problem is not None:
            problems.append(problem)
        problems += check_order(member, viewpoints, VIEWPOINTS_ORDER, VIEWPOINTS_REQUIRED)
        view_file = child(viewpoints, "Viewpoint")
        if view_file is not None and (view_file.text or "").strip():
            view_member = posixpath.join(folder, view_file.text.strip())
            if view_member not in names:
                problems.append(fail("bcf.schema.member_missing", member=view_member, owner=member))
            else:
                problems += _check_visinfo(view_member, _read(archive, view_member), viewpoints.get("Guid"))
        snapshot = child(viewpoints, "Snapshot")
        if snapshot is not None and (snapshot.text or "").strip():
            snap_member = posixpath.join(folder, snapshot.text.strip())
            if snap_member not in names:
                problems.append(fail("bcf.schema.member_missing", member=snap_member, owner=member))
    return problems


def check_archive(path: Path | str) -> tuple[MessageError, ...]:
    """Every problem of the archive at `path`, as keyed sentences. An empty tuple means it passes."""
    try:
        archive = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as exc:
        return (fail("bcf.schema.xml", member=str(path), reason=str(exc)),)
    problems: list[MessageError] = []
    with archive:
        names = set(archive.namelist())
        if VERSION_MEMBER not in names:
            return (fail("bcf.schema.member_missing", member=VERSION_MEMBER, owner="the archive"),)
        version = _parse(_read(archive, VERSION_MEMBER), VERSION_MEMBER)
        if isinstance(version, MessageError):
            problems.append(version)
        elif version.get("VersionId") != BCF_VERSION:
            problems.append(fail("bcf.schema.version", found=str(version.get("VersionId"))))
        if EXTENSIONS_MEMBER in names:
            parsed = _parse(_read(archive, EXTENSIONS_MEMBER), EXTENSIONS_MEMBER)
            if isinstance(parsed, MessageError):
                problems.append(parsed)
        for member in sorted(names):
            folder, _, leaf = member.rpartition("/")
            if leaf == MARKUP_NAME and folder and "/" not in folder:
                problems += _check_topic(archive, names, member, folder)
    return tuple(problems)

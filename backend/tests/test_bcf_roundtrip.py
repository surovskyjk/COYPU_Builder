"""T-229 A (ADR 0028 §5, A2 and A3): the BCF 3.0 package reads and writes its own bytes. Twenty topics with
viewpoints, comments and snapshots write, read and write again byte for byte. Elements the package does not
model survive. The schema check passes on what the package writes and names each of five broken files. The
zip members carry a fixed time. The reader refuses what is over its limits, is not a zip, or names a member
outside the archive."""

from __future__ import annotations

import io
import time
import uuid
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest

from coypu_io_bcf import (
    BcfArchive,
    BcfCamera,
    BcfComment,
    BcfTopic,
    BcfViewpoint,
    check_archive,
    read_bcf,
    read_bytes,
    reader,
    to_bytes,
    write_bcf,
)
from coypu_io_bcf.writer import FIXED_ZIP_TIME
from coypu_kernel.messages import MessageError

TOPICS = 20
RAW_TOPIC = b"<Vendor xmlns:x='urn:example'><x:Note>keep me</x:Note></Vendor>"
RAW_VIEWPOINT = b"<ClippingPlanes><ClippingPlane/></ClippingPlanes>"
RAW_MARKUP = b"<Reference>kept after the comments</Reference>"


def _guid(number: int) -> str:
    return str(uuid.UUID(int=0x5A5A0000 + number))


def _archive() -> BcfArchive:
    topics = []
    for index in range(TOPICS):
        guid = _guid(index)
        viewpoint_guid = _guid(1000 + index)
        camera = BcfCamera(
            kind="perspective",
            position=(1000.25 + index, -2.5, 180.0 / 7.0),
            direction=(0.0, 0.6, -0.8),
            up=(0.0, 0.8, 0.6),
            field_of_view=60.0,
        )
        viewpoint = BcfViewpoint(
            guid=viewpoint_guid,
            camera=camera,
            selected=(f"0YvctVUKr0kugbFTf53O{index:02d}",),
            visible=(f"0YvctVUKr0kugbFTf53P{index:02d}", f"0YvctVUKr0kugbFTf53Q{index:02d}"),
            snapshot=bytes(range(256)) * 4 + index.to_bytes(2, "big"),
            extra=(RAW_VIEWPOINT,) if index == 0 else (),
        )
        comments = (
            BcfComment(
                guid=_guid(2000 + index),
                date="2026-12-01T09:00:00Z",
                author="a@example.test",
                text="Check the cover",
                viewpoint=viewpoint_guid,
            ),
            BcfComment(
                guid=_guid(3000 + index),
                date="2026-12-02T09:00:00Z",
                author="b@example.test",
                text="Done",
                modified="2026-12-03T09:00:00Z",
                modified_author="b@example.test",
            ),
        )
        topics.append(
            BcfTopic(
                guid=guid,
                title=f"Clash {index}",
                topic_type="Issue",
                status="Open",
                created="2026-12-01T08:00:00Z",
                created_author="a@example.test",
                priority="Normal",
                labels=("structure", "cover") if index % 2 else ("cover",),
                modified="2026-12-02T08:00:00Z",
                modified_author="b@example.test",
                due_date="2027-01-15T00:00:00Z",
                assignee="c@example.test",
                stage="Design",
                description=f"Topic {index}, with <markup> & symbols",
                viewpoints=(viewpoint,),
                comments=comments,
                extra=(RAW_TOPIC,) if index == 0 else (),
                markup_extra=(RAW_MARKUP,) if index == 0 else (),
            )
        )
    return BcfArchive(topics=tuple(sorted(topics, key=lambda item: item.guid)))


def _rewrite(source: Path, target: Path, change: Callable[[dict[str, bytes]], None]) -> None:
    """A copy of the zip at `source` with its members changed by `change`, written to `target`."""
    with zipfile.ZipFile(source) as zipped:
        members = {info.filename: zipped.read(info.filename) for info in zipped.infolist()}
    change(members)
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zipped:
        for name, data in members.items():
            zipped.writestr(name, data)


def _markup_name(members: dict[str, bytes]) -> str:
    return next(name for name in members if name.endswith("/markup.bcf"))


def test_twenty_topics_write_read_and_write_again_byte_for_byte(tmp_path):
    archive = read_bytes(to_bytes(_archive()))
    first = to_bytes(archive)
    assert to_bytes(read_bytes(first)) == first
    assert read_bytes(first) == archive
    path = tmp_path / "twenty.bcf"
    write_bcf(archive, path)
    assert path.read_bytes() == first
    assert read_bcf(path) == archive
    assert not (tmp_path / "twenty.bcf.part").exists()


def test_elements_the_package_does_not_model_survive():
    data = to_bytes(_archive())
    with zipfile.ZipFile(io.BytesIO(data)) as zipped:
        written = b"".join(zipped.read(name) for name in zipped.namelist())
    for value in (b"keep me", b"ClippingPlane", b"kept after the comments"):
        assert value in written
    back = read_bytes(data)
    first = next(topic for topic in back.topics if topic.extra)
    assert b"keep me" in first.extra[0]
    assert b"kept after the comments" in first.markup_extra[0]
    assert b"ClippingPlane" in first.viewpoints[0].extra[0]
    assert to_bytes(back) == data


def test_the_schema_check_passes_on_what_the_package_writes(tmp_path):
    path = tmp_path / "good.bcf"
    write_bcf(_archive(), path)
    assert check_archive(path) == ()


BROKEN = [
    (
        "missing required element",
        lambda members: members.__setitem__(
            _markup_name(members),
            members[_markup_name(members)]
            .replace(b"<CreationDate>", b"<CreationDated>", 1)
            .replace(b"</CreationDate>", b"</CreationDated>", 1),
        ),
        "bcf.schema.element_missing",
    ),
    (
        "wrong order",
        lambda members: members.__setitem__(
            _markup_name(members),
            members[_markup_name(members)]
            .replace(b"<Title>", b"<TITLE_MARK>", 1)
            .replace(b"</Title>", b"</TITLE_MARK>", 1)
            .replace(b"<Priority>", b"<Title>", 1)
            .replace(b"</Priority>", b"</Title>", 1)
            .replace(b"<TITLE_MARK>", b"<Priority>", 1)
            .replace(b"</TITLE_MARK>", b"</Priority>", 1),
        ),
        "bcf.schema.order",
    ),
    (
        "bad GUID",
        lambda members: members.__setitem__(
            _markup_name(members),
            members[_markup_name(members)]
            .replace(b'Guid="' + _guid(0).encode(), b'Guid="not-a-guid')
            .replace(_guid(0).encode(), b"not-a-guid"),
        ),
        "bcf.schema.guid",
    ),
    (
        "missing snapshot file",
        lambda members: members.pop(next(name for name in members if name.endswith(".png"))),
        "bcf.schema.member_missing",
    ),
    (
        "wrong version",
        lambda members: members.__setitem__("bcf.version", members["bcf.version"].replace(b"3.0", b"2.1")),
        "bcf.schema.version",
    ),
]


@pytest.mark.parametrize(("label", "change", "key"), BROKEN, ids=[row[0] for row in BROKEN])
def test_the_schema_check_names_each_broken_file(tmp_path, label, change, key):
    good = tmp_path / "good.bcf"
    write_bcf(_archive(), good)
    broken = tmp_path / "broken.bcf"
    _rewrite(good, broken, change)
    problems = check_archive(broken)
    assert problems, label
    assert key in {problem.key for problem in problems}, [problem.key for problem in problems]


def test_the_zip_members_carry_the_fixed_time_whatever_the_clock_says(monkeypatch):
    archive = _archive()
    first = to_bytes(archive)
    monkeypatch.setattr(time, "time", lambda: 4102444800.0)
    monkeypatch.setattr(time, "localtime", lambda *args: time.struct_time((2100, 1, 1, 0, 0, 0, 4, 1, 0)))
    second = to_bytes(archive)
    assert second == first
    with zipfile.ZipFile(io.BytesIO(second)) as zipped:
        assert {info.date_time for info in zipped.infolist()} == {FIXED_ZIP_TIME}


def _zip(entries: list[tuple[str, bytes]]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zipped:
        for name, data in entries:
            zipped.writestr(name, data)
    return buffer.getvalue()


def _zip_named(name: str) -> bytes:
    """A zip whose second member is named `name`. zipfile turns a backslash into a slash when it writes on
    Windows, so the name is written as a placeholder of the same length and then put into the bytes."""
    placeholder = "Q" * len(name)
    data = _zip([("bcf.version", b"<Version VersionId='3.0'/>"), (placeholder, b"x")])
    return data.replace(placeholder.encode(), name.encode())


# A backslash is not listed: on Windows zipfile reads it as a slash, so it never reaches the reader's check.
UNSAFE = ["../escape.xml", "/absolute.xml", "C:drive.xml"]


@pytest.mark.parametrize("name", UNSAFE)
def test_a_member_name_that_leaves_the_archive_is_refused(name):
    with pytest.raises(MessageError) as refused:
        read_bytes(_zip_named(name))
    assert refused.value.key == "bcf.unsafe_name"


@pytest.mark.filterwarnings("ignore:Duplicate name")
def test_a_duplicate_member_is_refused():
    data = _zip([("bcf.version", b"<Version VersionId='3.0'/>"), ("bcf.version", b"<Version/>")])
    with pytest.raises(MessageError) as refused:
        read_bytes(data)
    assert refused.value.key == "bcf.duplicate_member"


def test_the_member_count_limit_is_enforced(monkeypatch):
    data = to_bytes(_archive())
    monkeypatch.setattr(reader, "MAX_MEMBERS", 3)
    with pytest.raises(MessageError) as refused:
        read_bytes(data)
    assert refused.value.key == "bcf.too_many_members"


def test_the_member_size_limit_is_enforced(monkeypatch):
    data = to_bytes(_archive())
    monkeypatch.setattr(reader, "MAX_MEMBER_BYTES", 64)
    with pytest.raises(MessageError) as refused:
        read_bytes(data)
    assert refused.value.key == "bcf.member_too_large"


def test_the_archive_size_limit_is_enforced(monkeypatch):
    data = to_bytes(_archive())
    monkeypatch.setattr(reader, "MAX_ARCHIVE_BYTES", 1024)
    with pytest.raises(MessageError) as refused:
        read_bytes(data)
    assert refused.value.key == "bcf.archive_too_large"


def test_a_file_that_is_not_a_zip_is_refused():
    with pytest.raises(MessageError) as refused:
        read_bytes(b"this is not an archive")
    assert refused.value.key == "bcf.not_zip"

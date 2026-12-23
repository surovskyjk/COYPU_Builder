"""T-229 B, acceptance 6 and 7 (contract B7, ADR 0028 §5), and F169.

An archive edited outside the app (a new comment, a status changed with a newer date, a new topic, a component
GlobalId the project does not know) is merged by `review.import_bcf`: the comment is added once, the status
updated, the topic added with the origin `bcf`, the unknown GlobalId kept, and a second import of the same
archive changes nothing. One undo removes the whole import. An older date never overwrites a newer one.

The reader refuses an archive with a damaged member, and one whose XML declares a document type, with their
keys (F169), directly and through the import. 200 topics with a 1 MiB snapshot each are written and read
within 5 s each.

Every archive here is written by the tests: synthetic topics, comments and generated PNGs.
"""

from __future__ import annotations

import io
import random
import statistics
import struct
import time
import uuid
import zipfile
import zlib
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from coypu_document import coypub
from coypu_io_bcf import (
    BcfArchive,
    BcfCamera,
    BcfComment,
    BcfTopic,
    BcfViewpoint,
    check_archive,
    read_bcf,
    read_bytes,
    to_bytes,
    write_bcf,
)
from coypu_io_ifc.guid import entity_id_of, global_id, global_id_for_path
from coypu_kernel.crs import BasePoint
from coypu_kernel.messages import MessageError
from coypu_server.review_bcf import from_file_camera
from test_design_variants import SIMPLE
from test_document_edits import Wire
from timing_budget import LONG_REPEATS, assert_median_within_budget, measuring

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
CAMERA = {
    "kind": "perspective",
    "position": [-733100.0, -1024700.0, 190.0],
    "direction": [0.0, 1.0, 0.0],
    "up": [0.0, 0.0, 1.0],
    "field_of_view": 50.0,
}
BEFORE = datetime(2026, 12, 1, 8, 0, 0, tzinfo=UTC)
MADE = datetime(2026, 12, 10, 8, 0, 0, tzinfo=UTC)
OUTSIDE = "2026-12-12T15:30:00Z"
EARLIER = "2026-12-05T15:30:00Z"
NEW_TOPIC = "7d5ac1b4-0f6e-4c55-9d3e-2b1f8a6c0e11"
NEW_VIEWPOINT = "7d5ac1b4-0f6e-4c55-9d3e-2b1f8a6c0e12"
NEW_COMMENT = "7d5ac1b4-0f6e-4c55-9d3e-2b1f8a6c0e13"
OUTSIDE_COMMENT = "7D5AC1B4-0F6E-4C55-9D3E-2B1F8A6C0E14"  # upper case: GUIDs are matched as UUIDs
UNKNOWN_GLOBAL_ID = global_id(str(uuid.UUID(int=0xC0FFEE)))
TOPICS_BUDGET = 200
SNAPSHOT_BYTES = 1024 * 1024
BUDGET_S = 5.0


def _png(seed: int) -> bytes:
    """A 2 × 2 RGB PNG whose colour is `seed`."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)
    rows = b"".join(b"\x00" + bytes([seed % 256, 40, 80]) * 2 for _ in range(2))
    return PNG_SIGNATURE + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def _clock(moment: datetime):
    return coypub.use_clock(lambda: moment)


async def _project(wire: Wire) -> tuple[str, str]:
    """A project with one design and one topic made in the app, with a viewpoint and a comment: their ids."""
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    design_id = (await wire.ok("design.create", {**SIMPLE, "name": "Main"}))["design_id"]
    with _clock(MADE):
        topic = await wire.ok(
            "review.create",
            {
                "title": "Cover depth",
                "components": [design_id],
                "viewpoint": {"camera": CAMERA, "selected": [design_id]},
                "author": "a@example.test",
            },
        )
        await wire.ok("review.comment", {"id": topic["id"], "text": "first", "author": "a@example.test"})
    return design_id, topic["id"]


async def _exported(wire: Wire, path: Path) -> BcfArchive:
    await wire.ok("review.export_bcf", {"path": str(path)})
    return read_bcf(path)


def _edited_outside(archive: BcfArchive, topic_guid: str, design_id: str, project_id: str) -> BcfArchive:
    """The archive as another tool leaves it: a comment and a newer status on the app's topic, and a new
    topic whose viewpoint selects the design's IFC part and a GlobalId the project lacks, with a snapshot."""
    (topic,) = [item for item in archive.topics if item.guid == topic_guid]
    comment = BcfComment(guid=OUTSIDE_COMMENT, date=OUTSIDE, author="outside@example.test", text="fixed")
    changed = replace(
        topic,
        status="Closed",
        modified=OUTSIDE,
        modified_author="outside@example.test",
        comments=(*topic.comments, comment),
    )
    part = global_id_for_path(str(uuid.UUID(project_id)), f"part/track/{uuid.UUID(design_id)}")
    viewpoint = BcfViewpoint(
        guid=NEW_VIEWPOINT,
        camera=BcfCamera("perspective", (12.5, -40.0, 3.25), (0.6, 0.8, 0.0), (0.0, 0.0, 1.0), 55.0),
        selected=(part, UNKNOWN_GLOBAL_ID),
        snapshot=_png(7),
    )
    added = BcfTopic(
        guid=NEW_TOPIC,
        title="Drainage\tinlet\nmissing",
        topic_type="Request",
        status="Open",
        created="2026-12-11T10:00:00Z",
        created_author="outside@example.test",
        priority="High",
        labels=("drainage", "drainage"),
        description="Line one\r\nLine two",
        viewpoints=(viewpoint,),
        comments=(
            BcfComment(
                guid=NEW_COMMENT,
                date="2026-12-11T10:05:00Z",
                author="outside@example.test",
                text="see the snapshot",
                viewpoint=NEW_VIEWPOINT,
            ),
        ),
    )
    others = [item for item in archive.topics if item.guid != topic_guid]
    return BcfArchive(topics=tuple(sorted((*others, changed, added), key=lambda item: item.guid)))


async def _get(wire: Wire, topic_id: str) -> dict[str, Any]:
    return await wire.ok("review.get", {"id": topic_id})


async def _history_total(wire: Wire) -> int:
    return (await wire.ok("history.list", {"limit": 1}))["total"]


@pytest.fixture
async def merged(tmp_path):
    """The project, the archive edited outside, and the answer of its first import."""
    wire = Wire()
    design_id, topic_id = await _project(wire)
    exported = await _exported(wire, tmp_path / "out.bcf")
    edited = _edited_outside(exported, topic_id, design_id, wire.project.project_id)
    path = tmp_path / "edited.bcf"
    write_bcf(edited, path)
    before = await _get(wire, topic_id)
    total = await _history_total(wire)
    answer = await wire.ok("review.import_bcf", {"path": str(path)})
    return {
        "wire": wire,
        "design_id": design_id,
        "topic_id": topic_id,
        "path": path,
        "before": before,
        "total": total,
        "answer": answer,
    }


async def test_an_import_adds_the_comment_updates_the_status_and_adds_the_topic(merged):
    wire, answer = merged["wire"], merged["answer"]
    assert answer == {
        "topics_added": 1,
        "topics_updated": 1,
        "topics_unchanged": 0,
        "comments_added": 2,
        "viewpoints_added": 1,
        "unresolved_components": 1,
        "snapshots_dropped": 0,
    }
    topic = await _get(wire, merged["topic_id"])
    assert topic["status"] == "Closed"
    assert (topic["modified"], topic["modified_author"]) == (OUTSIDE, "outside@example.test")
    assert [comment["text"] for comment in topic["comments"]] == ["first", "fixed"]
    assert topic["comments"][1]["guid"] == OUTSIDE_COMMENT.lower()
    assert topic["origin"] == "app"
    assert await _history_total(wire) == merged["total"] + 1


async def test_the_new_topic_has_the_origin_bcf_its_components_and_its_unknown_global_id(merged):
    wire = merged["wire"]
    (summary,) = [item for item in (await wire.ok("review.list"))["topics"] if item["guid"] == NEW_TOPIC]
    topic = await _get(wire, summary["id"])
    assert topic["origin"] == "bcf"
    assert topic["components"] == [merged["design_id"]]
    assert topic["unresolved_global_ids"] == [UNKNOWN_GLOBAL_ID]
    assert (topic["title"], topic["topic_type"], topic["priority"]) == (
        "Drainage inlet missing",
        "Request",
        "High",
    )
    assert topic["labels"] == ["drainage"]
    assert topic["description"] == "Line one\nLine two"
    (viewpoint,) = topic["viewpoints"]
    assert viewpoint["guid"] == NEW_VIEWPOINT and viewpoint["selected"] == [merged["design_id"]]
    expected = from_file_camera(
        BcfCamera("perspective", (12.5, -40.0, 3.25), (0.6, 0.8, 0.0), (0.0, 0.0, 1.0), 55.0),
        wire.project.base_point or BasePoint(0.0, 0.0, 0.0),
    )
    for got, want in zip(viewpoint["camera"]["position"], expected.position, strict=True):
        assert abs(got - want) <= 1e-9
    reply, blobs, _events = await wire.call("review.snapshot", {"sha256": viewpoint["snapshot"]})
    assert reply.type == "res" and blobs["png"].tobytes() == _png(7)
    (comment,) = topic["comments"]
    assert (comment["guid"], comment["viewpoint"]) == (NEW_COMMENT, NEW_VIEWPOINT)


async def test_a_second_import_of_the_same_archive_changes_nothing(merged):
    """Mutant: a merge that duplicates comments."""
    wire = merged["wire"]
    topics = (await wire.ok("review.list"))["topics"]
    full = {item["id"]: await _get(wire, item["id"]) for item in topics}
    revision = wire.project.revision
    total = await _history_total(wire)
    again = await wire.ok("review.import_bcf", {"path": str(merged["path"])})
    assert again["topics_added"] == again["topics_updated"] == again["comments_added"] == 0
    assert again["viewpoints_added"] == 0 and again["topics_unchanged"] == 2
    assert wire.project.revision == revision
    assert await _history_total(wire) == total
    assert {item["id"]: await _get(wire, item["id"]) for item in topics} == full


async def test_one_undo_removes_the_whole_import_and_redo_brings_it_back(merged):
    wire = merged["wire"]
    after = {item["id"]: await _get(wire, item["id"]) for item in (await wire.ok("review.list"))["topics"]}
    await wire.ok("history.undo")
    listed = (await wire.ok("review.list"))["topics"]
    assert [item["id"] for item in listed] == [merged["topic_id"]]
    assert await _get(wire, merged["topic_id"]) == merged["before"]
    await wire.ok("history.redo")
    again = {item["id"]: await _get(wire, item["id"]) for item in (await wire.ok("review.list"))["topics"]}
    assert again == after


async def test_an_older_date_never_overwrites_a_newer_topic(tmp_path):
    """Mutant: an older `modified` overwriting a newer one. The comment is still added: comments merge by
    GUID, whatever the dates."""
    wire = Wire()
    design_id, topic_id = await _project(wire)
    exported = await _exported(wire, tmp_path / "out.bcf")
    edited = _edited_outside(exported, topic_id, design_id, wire.project.project_id)
    older = BcfArchive(
        topics=tuple(
            replace(item, modified=EARLIER) if item.guid == topic_id else item for item in edited.topics
        )
    )
    path = tmp_path / "older.bcf"
    write_bcf(older, path)
    answer = await wire.ok("review.import_bcf", {"path": str(path)})
    topic = await _get(wire, topic_id)
    assert topic["status"] == "Open"
    assert topic["modified"] == MADE.isoformat(timespec="seconds")
    assert [comment["text"] for comment in topic["comments"]] == ["first", "fixed"]
    assert answer["topics_updated"] == 1


async def test_a_snapshot_that_is_not_a_png_is_dropped_and_its_viewpoint_kept(tmp_path):
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    viewpoint = BcfViewpoint(
        guid=NEW_VIEWPOINT,
        camera=BcfCamera("orthogonal", (0.0, 0.0, 10.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0), None, 25.0),
        snapshot=b"\xff\xd8\xff\xe0 not a png",
    )
    topic = BcfTopic(NEW_TOPIC, "Plan", "Issue", "Open", "2026-12-11T10:00:00Z", "o", viewpoints=(viewpoint,))
    path = tmp_path / "jpeg.bcf"
    write_bcf(BcfArchive(topics=(topic,)), path)
    answer = await wire.ok("review.import_bcf", {"path": str(path)})
    assert (answer["topics_added"], answer["snapshots_dropped"]) == (1, 1)
    (summary,) = (await wire.ok("review.list"))["topics"]
    (kept,) = (await _get(wire, summary["id"]))["viewpoints"]
    assert kept["snapshot"] is None and kept["camera"]["view_to_world_scale"] == 25.0


async def test_an_import_refuses_a_missing_file_and_a_camera_it_cannot_hold(tmp_path):
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    reply, _blobs, _events = await wire.call("review.import_bcf", {"path": str(tmp_path / "none.bcf")})
    assert (reply.error.code, reply.error.key) == ("E_NOT_FOUND", "review.bcf_not_found")
    viewpoint = BcfViewpoint(
        guid=NEW_VIEWPOINT,
        camera=BcfCamera("perspective", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 60.0),
    )
    topic = BcfTopic(NEW_TOPIC, "Zero", "Issue", "Open", "2026-12-11T10:00:00Z", "o", viewpoints=(viewpoint,))
    path = tmp_path / "zero.bcf"
    write_bcf(BcfArchive(topics=(topic,)), path)
    reply, _blobs, _events = await wire.call("review.import_bcf", {"path": str(path)})
    assert (reply.error.code, reply.error.key) == ("E_BAD_PARAMS", "bcf_camera.zero_vector")
    assert wire.project.review_topics == {}


# --- F169: untrusted archives ---------------------------------------------------------------------------


def _one_topic(snapshot: bytes | None = None) -> BcfArchive:
    camera = BcfCamera("perspective", (1.0, 2.0, 3.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), 60.0)
    viewpoint = BcfViewpoint(guid=NEW_VIEWPOINT, camera=camera, snapshot=snapshot)
    topic = BcfTopic(NEW_TOPIC, "One", "Issue", "Open", "2026-12-11T10:00:00Z", "o", viewpoints=(viewpoint,))
    return BcfArchive(topics=(topic,))


def _members(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as zipped:
        return {info.filename: zipped.read(info.filename) for info in zipped.infolist()}


def _zip(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as zipped:
        for name, data in members.items():
            zipped.writestr(name, data)
    return buffer.getvalue()


def _flip_inside(data: bytes, member: str) -> bytes:
    """`data` with one byte of `member`'s stored or deflated bytes changed: its CRC no longer holds."""
    with zipfile.ZipFile(io.BytesIO(data)) as zipped:
        info = zipped.getinfo(member)
    name_length, extra_length = struct.unpack("<HH", data[info.header_offset + 26 : info.header_offset + 30])
    start = info.header_offset + 30 + name_length + extra_length
    at = start + info.compress_size // 2
    return data[:at] + bytes([data[at] ^ 0x5A]) + data[at + 1 :]


def test_a_snapshot_with_a_bad_crc_is_refused_with_its_key():
    data = to_bytes(_one_topic(_png(3) * 50))
    member = f"{NEW_TOPIC}/{NEW_VIEWPOINT}.png"
    with pytest.raises(MessageError) as raised:
        read_bytes(_flip_inside(data, member))
    assert raised.value.key == "bcf.corrupt_member"
    assert raised.value.message_args["member"] == member


def test_a_damaged_deflated_markup_is_refused_with_its_key():
    data = to_bytes(_one_topic())
    with pytest.raises(MessageError) as raised:
        read_bytes(_flip_inside(data, f"{NEW_TOPIC}/markup.bcf"))
    assert raised.value.key == "bcf.corrupt_member"


def test_the_schema_check_reports_a_damaged_member(tmp_path):
    path = tmp_path / "damaged.bcf"
    path.write_bytes(_flip_inside(to_bytes(_one_topic()), f"{NEW_TOPIC}/markup.bcf"))
    assert [problem.key for problem in check_archive(path)] == ["bcf.corrupt_member"]


DOCTYPE_MARKUP = (
    b'<?xml version="1.0" encoding="utf-8"?>\n'
    b'<!DOCTYPE Markup [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]>\n'
    b'<Markup><Topic Guid="' + NEW_TOPIC.encode() + b'" TopicType="Issue" TopicStatus="Open">'
    b"<Title>&b;</Title><CreationDate>2026-12-11T10:00:00Z</CreationDate>"
    b"<CreationAuthor>o</CreationAuthor></Topic></Markup>"
)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_a_markup_that_declares_a_document_type_is_refused_before_it_is_parsed(encoding):
    """Mutant: the DOCTYPE accepted. The internal subset is well-formed, so expat alone would expand it; in
    UTF-16 the bytes do not hold `<!DOCTYPE`, and the expat pass finds it."""
    members = _members(to_bytes(_one_topic()))
    text = DOCTYPE_MARKUP.decode("utf-8").replace('encoding="utf-8"', f'encoding="{encoding}"')
    members[f"{NEW_TOPIC}/markup.bcf"] = text.encode(encoding)
    with pytest.raises(MessageError) as raised:
        read_bytes(_zip(members))
    assert raised.value.key == "bcf.doctype"
    assert raised.value.message_args["member"] == f"{NEW_TOPIC}/markup.bcf"


@pytest.mark.parametrize("member", ["bcf.version", "documents.xml", f"{NEW_TOPIC}/{NEW_VIEWPOINT}.bcfv"])
def test_a_document_type_in_any_xml_member_is_refused(member):
    members = _members(to_bytes(_one_topic()))
    original = members.get(member, b'<?xml version="1.0"?><DocumentInfo/>')
    head, _, rest = original.partition(b"?>")
    members[member] = head + b'?><!DOCTYPE x [<!ENTITY e "e">]>' + rest if rest else b"<!DOCTYPE x><x/>"
    with pytest.raises(MessageError) as raised:
        read_bytes(_zip(members))
    assert raised.value.key == "bcf.doctype"


def test_the_schema_check_reports_a_document_type(tmp_path):
    members = _members(to_bytes(_one_topic()))
    members[f"{NEW_TOPIC}/markup.bcf"] = DOCTYPE_MARKUP
    path = tmp_path / "doctype.bcf"
    path.write_bytes(_zip(members))
    assert "bcf.doctype" in [problem.key for problem in check_archive(path)]


async def test_the_import_refuses_both_with_their_keys(tmp_path):
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    damaged = tmp_path / "damaged.bcf"
    damaged.write_bytes(_flip_inside(to_bytes(_one_topic(_png(1) * 20)), f"{NEW_TOPIC}/{NEW_VIEWPOINT}.png"))
    members = _members(to_bytes(_one_topic()))
    members[f"{NEW_TOPIC}/markup.bcf"] = DOCTYPE_MARKUP
    doctype = tmp_path / "doctype.bcf"
    doctype.write_bytes(_zip(members))
    for path, key in ((damaged, "bcf.corrupt_member"), (doctype, "bcf.doctype")):
        reply, _blobs, _events = await wire.call("review.import_bcf", {"path": str(path)})
        assert (reply.type, reply.error.code, reply.error.key) == ("err", "E_BAD_PARAMS", key)
    assert wire.project.review_topics == {}


# --- acceptance 7: 200 topics with a 1 MiB snapshot each, written or read within 5 s ---------------------


def _big_archive() -> BcfArchive:
    block = random.Random(229).randbytes(SNAPSHOT_BYTES - len(PNG_SIGNATURE) - 4)
    camera = BcfCamera("perspective", (1.0, 2.0, 3.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), 60.0)
    topics = []
    for index in range(TOPICS_BUDGET):
        viewpoint = BcfViewpoint(
            guid=str(uuid.UUID(int=(1 << 64) + index)),
            camera=camera,
            snapshot=PNG_SIGNATURE + block + index.to_bytes(4, "big"),
        )
        topics.append(
            BcfTopic(
                str(uuid.UUID(int=index + 1)),
                f"Topic {index}",
                "Issue",
                "Open",
                "2026-12-11T10:00:00Z",
                "o",
                viewpoints=(viewpoint,),
            )
        )
    return BcfArchive(topics=tuple(topics))


DISK_FACTOR = 1.5
"""A write may take this many times a plain write of the same bytes, where the disk alone fills the budget."""


def test_two_hundred_topics_with_a_mebibyte_snapshot_each_write_and_read_within_five_seconds(tmp_path):
    """The write is 200 MiB of stored snapshots, so on a slow disk it is the disk's time: a plain write of the
    same bytes is measured beside each sample, and the budget is never under 1.5 times its median."""
    archive = _big_archive()
    data = to_bytes(archive)
    path = tmp_path / "big.bcf"
    plain = tmp_path / "plain.bin"
    writes: list[float] = []
    plains: list[float] = []
    reads: list[float] = []
    with measuring():
        for _ in range(min(3, LONG_REPEATS)):
            started = time.perf_counter()
            write_bcf(archive, path)
            writes.append((time.perf_counter() - started) * 1000.0)
            started = time.perf_counter()
            plain.write_bytes(data)
            plains.append((time.perf_counter() - started) * 1000.0)
            started = time.perf_counter()
            read = read_bcf(path)
            reads.append((time.perf_counter() - started) * 1000.0)
    assert len(read.topics) == TOPICS_BUDGET
    assert path.stat().st_size >= TOPICS_BUDGET * SNAPSHOT_BYTES
    print(f"200 topics with 1 MiB snapshots: writes {writes} ms, plain writes {plains} ms, reads {reads} ms")
    assert path.read_bytes() == data
    budget_ms = max(BUDGET_S * 1000.0, DISK_FACTOR * statistics.median(plains))
    assert_median_within_budget(writes, budget_ms, "write of 200 topics with 1 MiB snapshots")
    assert_median_within_budget(reads, BUDGET_S * 1000.0, "read of 200 topics with 1 MiB snapshots")


def test_a_disk_error_in_the_middle_of_a_write_keeps_the_file_that_was_there(tmp_path, monkeypatch):
    path = tmp_path / "kept.bcf"
    path.write_bytes(b"the old file")
    written = zipfile.ZipFile.writestr
    calls: list[str] = []

    def full(self: zipfile.ZipFile, info: zipfile.ZipInfo, data: bytes) -> None:
        calls.append(info.filename)
        if len(calls) == 5:
            raise OSError(28, "No space left on device")
        written(self, info, data)

    monkeypatch.setattr(zipfile.ZipFile, "writestr", full)
    with pytest.raises(MessageError) as refused:
        write_bcf(_big_archive(), path)
    assert refused.value.key == "bcf.cannot_write"
    assert len(calls) == 5
    assert path.read_bytes() == b"the old file"
    assert [item.name for item in tmp_path.iterdir()] == ["kept.bcf"]


# --- T-224 B, contract 8: every element of the IFC export resolves on import --------------------------------

ELEMENTS_TOPIC = "7d5ac1b4-0f6e-4c55-9d3e-2b1f8a6c0e21"
ELEMENTS_VIEWPOINT = "7d5ac1b4-0f6e-4c55-9d3e-2b1f8a6c0e22"
ELEMENT_KINDS = (
    "IfcAlignment",
    "IfcCourse",
    "IfcEarthworksCut",
    "IfcRail",
    "IfcBridge",
    "IfcBridgePart",
    "IfcColumn",
    "IfcFooting",
    "IfcSlab",
    "IfcWall",
    "IfcPipeSegment",
    "IfcBuiltElement",
    "IfcElementAssembly",
    "IfcCableSegment",
    "IfcRailwayPart",
)


def test_every_global_id_of_the_ifc_export_resolves_to_its_entity_on_import(tmp_path):
    """Every product of the export that names its entity, of every element kind (a track's parts, corridor
    pieces, a junction, a bridge's parts and elements, a tunnel's lining, a culvert, a wall, objects, an
    assembly's parts, the platform and lineside parts), resolves to that entity, through the wire."""
    ifcopenshell = pytest.importorskip("ifcopenshell")
    element_util = pytest.importorskip("ifcopenshell.util.element")
    from ifc_b_support import build, export_file

    (tmp_path / "model").mkdir()
    built = build(tmp_path / "model", seeded=4)
    try:
        ifc = tmp_path / "elements.ifc"
        export_file(built, ifc)
        model = ifcopenshell.open(str(ifc))
        expected: dict[str, str] = {}
        kinds: set[str] = set()
        for product in model.by_type("IfcProduct"):
            entity = element_util.get_psets(product).get("COYPU_Identity", {}).get("EntityId")
            if product.is_a(
                "IfcAlignment"
            ):  # an alignment's GlobalId is its design's id's, with no identity set
                entity = str(entity_id_of(product.GlobalId))
            if entity is None:
                continue
            expected[product.GlobalId] = str(uuid.UUID(entity))
            kinds.update(kind for kind in ELEMENT_KINDS if product.is_a(kind))
        assert kinds == set(ELEMENT_KINDS)
        camera = BcfCamera("perspective", (1.0, 2.0, 3.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), 60.0)
        viewpoint = BcfViewpoint(guid=ELEMENTS_VIEWPOINT, camera=camera, selected=tuple(sorted(expected)))
        topic = BcfTopic(
            ELEMENTS_TOPIC, "Elements", "Issue", "Open", "2026-12-11T10:00:00Z", "o", viewpoints=(viewpoint,)
        )
        path = tmp_path / "elements.bcf"
        write_bcf(BcfArchive(topics=(topic,)), path)
        answer = built.call("review.import_bcf", {"path": str(path)})
        assert answer["unresolved_components"] == 0
        (summary,) = [
            item for item in built.call("review.list", {})["topics"] if item["guid"] == ELEMENTS_TOPIC
        ]
        imported = built.call("review.get", {"id": summary["id"]})
        assert imported["unresolved_global_ids"] == []
        assert {str(uuid.UUID(item)) for item in imported["components"]} == set(expected.values())
    finally:
        built.close()

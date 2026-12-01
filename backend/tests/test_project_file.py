"""T-145, Part A1: the `.coypub` file, save and open, over a real loopback WebSocket (ADR 0003) and
in-process where a test needs the writer or the reader alone. Every project file lives under `tmp_path`,
never in the repository.
"""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import importlib
import inspect
import json
import math
import pkgutil
import shutil
import sqlite3
import struct
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

import laspy
import msgspec
import numpy as np
import pytest
from websockets.asyncio.client import ClientConnection, connect

from coypu_builder import PROTOCOL_VERSION
from coypu_builder.domain.crs import BasePoint, ProjectCRS
from coypu_builder.domain.geometry import Alignment, HorizontalAlignment, Line
from coypu_builder.domain.geometry.horizontal import HorizontalSegment
from coypu_builder.domain.kinematics import Stop
from coypu_builder.domain.lrs import frames
from coypu_builder.domain.model.trainset import Trainset
from coypu_builder.domain.sources import (
    FileOrigin,
    ImportSettings,
    ObjectRecord,
    ProviderOrigin,
    SourceDataset,
    SourceKind,
)
from coypu_builder.io.catalogue.vehicles import load_catalogue, resolve
from coypu_builder.io.project import codec, coypub, migrations
from coypu_builder.protocol.messages import EVENTS, Envelope, ErrorCode
from coypu_builder.server import app as server_app
from coypu_builder.server import handlers, serve
from coypu_builder.server.codec import decode_frame, encode_frame, unpack_blob
from coypu_builder.server.handlers import _repository_root
from coypu_builder.server.session import ProjectState, SourceEntry
from fixtures.synthetic.kinematics import dwell_run, single_row_run
from fixtures.synthetic.project_samples import assert_same, clothoid_alignment
from fixtures.synthetic.terrain import sample_irregular

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).parent / "fixtures"
KRALUPY_COYPU = FIXTURES / "kralupy" / "kralupy_neratovice_092.coypu"
GOLDEN_FRAMES = ROOT / "shared" / "golden" / "frame_eval.json"
LAS_BOX = (-747000.0, -1026000.0, -745800.0, -1024400.0)
UNAVAILABLE = "'{name}': its files are not in this project file"


class Client:
    """One connection. Events are kept apart, so a test reads each reply, then the events that follow."""

    def __init__(self, ws):
        self.ws = ws
        self.events: list[Envelope] = []

    async def call(self, request_id: str, method: str, params: dict[str, Any] | None = None):
        envelope = Envelope(v=PROTOCOL_VERSION, id=request_id, type="req", method=method, params=params)
        await self.ws.send(encode_frame(envelope))
        while True:
            reply, tail = await self._frame()
            if reply.type == "evt":
                self.events.append(reply)
                continue
            return reply, {ref.name: unpack_blob(tail, ref) for ref in reply.blobs}

    async def event(self) -> Envelope:
        """The next frame, which must be an event."""
        reply, _ = await self._frame()
        assert reply.type == "evt", reply
        return reply

    async def _frame(self):
        async with asyncio.timeout(20):  # a missing reply fails the test, it does not hang it
            return decode_frame(await ClientConnection.recv_unfiltered(self.ws))

    async def new_project(self) -> None:
        assert (await self.call("hello", "session.hello", {"client": "pytest", "client_version": "0"}))[
            0
        ].type == "res"
        reply, _ = await self.call("new", "project.new", {"crs": "EPSG:5514"})
        assert reply.type == "res", reply.error

    async def ok(self, request_id: str, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        reply, _ = await self.call(request_id, method, params)
        assert reply.type == "res", reply.error
        return reply.result


@pytest.fixture
async def server():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield srv
    finally:
        srv.close()
        await srv.wait_closed()


@pytest.fixture
def server_url(server) -> str:
    port = server.sockets[0].getsockname()[1]
    return f"ws://127.0.0.1:{port}"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _strip(project: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in project.items() if k not in ("dirty", "path", "name")}


async def _snapshot(client: Client, alignment_id: str, run_ids: list[str], trainset_ids: list[str]) -> dict:
    """Everything the file must bring back: the project, the alignment's frames, and each run and trainset."""
    frame_reply, frame_blobs = await client.call(
        "f", "alignment.frame_table", {"alignment_id": alignment_id, "spacing_m": 25.0}
    )
    assert frame_reply.type == "res", frame_reply.error
    snapshot: dict[str, Any] = {
        "project": _strip(await client.ok("g", "project.get")),
        "frames": (frame_reply.result, {k: v.tobytes() for k, v in frame_blobs.items()}),
        "runs": await client.ok("r", "run.list"),
        "trainsets": {
            tid: await client.ok("t", "trainset.get", {"trainset_id": tid}) for tid in trainset_ids
        },
    }
    for run_id in run_ids:
        reply, blobs = await client.call("rg", "run.get", {"run_id": run_id, "dt": 0.05})
        assert reply.type == "res", reply.error
        snapshot[f"run:{run_id}"] = (reply.result, {k: v.tobytes() for k, v in blobs.items()})
    return snapshot


async def _kralupy(client: Client, profile_idealised: bool = False) -> dict[str, Any]:
    imported = await client.ok(
        "i", "import.coypu", {"path": str(KRALUPY_COYPU), "profile_idealised": profile_idealised}
    )
    assert imported["warnings"] == []
    return imported


# --- the alignment itself (criterion 2) -----------------------------------------------------------------


def _golden_stations() -> np.ndarray:
    return np.array([row["station"] for row in json.loads(GOLDEN_FRAMES.read_text(encoding="utf-8"))["rows"]])


@pytest.mark.parametrize("which", ["kralupy", "clothoid"])
def test_saved_alignment_frames_are_bit_identical(tmp_path, kralupy, which):
    alignment = kralupy.alignment if which == "kralupy" else clothoid_alignment()
    stations = _golden_stations()
    if which == "clothoid":
        stations = np.linspace(alignment.station_start, alignment.station_end, 400)
    target = tmp_path / f"{which}.coypub"
    document = coypub.ProjectDocument(
        project_id="p",
        name="p",
        created_at="2026-11-27T00:00:00+00:00",
        saved_at=None,
        crs=ProjectCRS("EPSG:5514"),
        base_point=BasePoint(-733000.0, -1024800.0, 200.0),
        alignments={"a": coypub.StoredAlignment(alignment, (), True)},
        runs={},
        trainsets={},
        stops=(),
        sources={},
    )
    coypub.write_document(target, document)
    back = coypub.read_document(target).alignments["a"].alignment
    assert isinstance(back, Alignment)
    original, reopened = frames(alignment, stations), frames(back, stations)
    for field in dataclasses.fields(original):
        a, b = getattr(original, field.name), getattr(reopened, field.name)
        assert np.asarray(a).tobytes() == np.asarray(b).tobytes(), field.name


# --- save and open over the wire ------------------------------------------------------------------------


async def test_project_round_trip_over_the_wire(server_url, tmp_path):
    target = tmp_path / "kralupy.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await _kralupy(client, profile_idealised=True)
        alignment_id = imported["alignments"][0]["alignment_id"]
        run_ids = [run["run_id"] for run in imported["runs"]]
        trainset_ids = [t["trainset_id"] for t in imported["trainsets"]]
        before = await _snapshot(client, alignment_id, run_ids, trainset_ids)
        assert before["project"]["alignments"][0]["profile_idealised"] is True

        saved = await client.ok("s", "project.save", {"path": str(target)})
        assert saved["dirty"] is False and saved["path"] == str(target)
        document = coypub.read_document(target)
        assert document.stops == tuple(
            Stop(
                station_m=s["station_m"],
                dwell_s=s["dwell_s"],
                name=s["name"],
                stop_id=s["stop_id"],
                patterns=tuple(s["patterns"]),
            )
            for s in imported["stops"]
        )
        assert document.created_at and document.saved_at is not None
        await client.ok("n", "project.new", {})
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert opened["warnings"] == []
        assert opened["name"] == "kralupy" and opened["path"] == str(target) and opened["dirty"] is False

        after = await _snapshot(client, alignment_id, run_ids, trainset_ids)
    assert_same(after, before)
    assert after["project"]["alignments"][0]["alignment_id"] == alignment_id


async def test_dirty_follows_mutations(server_url, tmp_path):
    target = tmp_path / "dirty.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        assert (await client.ok("g", "project.get"))["dirty"] is False
        await _kralupy(client)
        assert (await client.ok("g", "project.get"))["dirty"] is True
        assert (await client.ok("s", "project.save", {"path": str(target)}))["dirty"] is False
        await client.ok("r", "run.list")
        await client.ok("g", "project.get")
        assert (await client.ok("g", "project.get"))["dirty"] is False
        await client.ok("t", "catalogue.vehicles")
        assert (await client.ok("g", "project.get"))["dirty"] is False
        await client.ok("c", "trainset.create", {"spec_key": "dmu_br650_cd840", "units": 1})
        assert (await client.ok("g", "project.get"))["dirty"] is True
        await client.ok("s2", "project.save")
        assert (await client.ok("g", "project.get"))["dirty"] is False
        reopened = await client.ok("o", "project.open", {"path": str(target)})
        assert reopened["dirty"] is False


async def test_project_state_event_is_sent_on_change(server_url, tmp_path):
    target = tmp_path / "event.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        created = await client.event()  # the project replaced: sent after the project.new response
        assert created.method == "project.state" and created.result["dirty"] is False
        project_id = created.result["project_id"]

        read_reply, _ = await client.call("g", "project.get")
        assert read_reply.type == "res" and read_reply.result["project_id"] == project_id
        assert (await client.call("p1", "session.ping", {"client_time_ms": 1}))[0].method == "session.ping"
        assert client.events == []  # a read sends no event: the ping's reply came straight after

        imported, _ = await client.call("i", "import.coypu", {"path": str(KRALUPY_COYPU)})
        assert imported.type == "res"
        changed = await client.event()  # after the import's response, and only then
        assert changed.result == {"project_id": project_id, "name": "Untitled", "path": None, "dirty": True}

        await client.call("s", "project.save", {"path": str(target)})
        saved = await client.event()
        assert saved.result == {
            "project_id": project_id,
            "name": "event",
            "path": str(target),
            "dirty": False,
        }

        missing, _ = await client.call("bad", "import.coypu", {"path": str(tmp_path / "missing.coypu")})
        assert missing.type == "err"
        assert (await client.call("p2", "session.ping", {"client_time_ms": 2}))[0].method == "session.ping"
        assert client.events == []  # a refused change sends no event


async def test_save_on_a_never_saved_project_needs_a_path(server_url):
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        before = await client.ok("g", "project.get")
        reply, _ = await client.call("s", "project.save")
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert "has not been saved yet; give a path" in reply.error.message
        assert await client.ok("g2", "project.get") == before


async def test_save_as_names_the_project_after_its_file(server_url, tmp_path):
    target = tmp_path / "Field Trial.COYPUB"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.coypu", {"path": str(KRALUPY_COYPU)})
        saved = await client.ok("s", "project.save", {"path": str(target)})
    assert saved["name"] == "Field Trial"
    assert target.is_file()


# --- atomic save (criterion 5) --------------------------------------------------------------------------


async def test_a_failed_save_leaves_the_old_file_intact(server_url, tmp_path, monkeypatch):
    target = tmp_path / "atomic.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await _kralupy(client)
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("i2", "trainset.create", {"spec_key": "generic_bemu", "units": 1})
        good_bytes = target.read_bytes()
        state_before = await client.ok("g", "project.get")

        real_insert = coypub._insert
        calls = {"n": 0}

        def failing_insert(conn, sql, params):
            calls["n"] += 1
            if calls["n"] == 5:
                raise RuntimeError("disk full (injected)")
            real_insert(conn, sql, params)

        monkeypatch.setattr(coypub, "_insert", failing_insert)
        reply, _ = await client.call("s2", "project.save", {"path": str(target)})
        monkeypatch.setattr(coypub, "_insert", real_insert)

        assert reply.type == "err" and reply.error.code == "E_INTERNAL"
        assert calls["n"] == 5
        assert target.read_bytes() == good_bytes
        assert sorted(p.name for p in tmp_path.iterdir()) == ["atomic.coypub"]
        assert (await client.ok("g", "project.get")) == state_before


# --- refusals (criterion 6, the parts without sources) ---------------------------------------------------


def _write_good(path: Path) -> Path:
    document = coypub.ProjectDocument(
        project_id="p",
        name="good",
        created_at="2026-11-27T00:00:00+00:00",
        saved_at=None,
        crs=ProjectCRS("EPSG:5514"),
        base_point=None,
        alignments={},
        runs={},
        trainsets={},
        stops=(Stop(station_m=10.0, dwell_s=5.0),),
        sources={},
    )
    coypub.write_document(path, document)
    return path


def _edited(good: Path, target: Path, sql: str) -> Path:
    shutil.copyfile(good, target)
    conn = sqlite3.connect(target)
    try:
        conn.execute(sql)
        conn.commit()
    finally:
        conn.close()
    return target


def _flipped(good: Path, target: Path, offset: int, value: int) -> Path:
    data = bytearray(good.read_bytes())
    data[offset] = value
    target.write_bytes(bytes(data))
    return target


def _refused_files(good: Path, folder: Path) -> dict[str, tuple[Path, str]]:
    garbage = folder / "garbage.coypub"
    garbage.write_bytes(b"this is not a database\n" * 200)
    damaged = folder / "damaged.coypub"
    data = bytearray(good.read_bytes())
    data[4096 * 2 : 4096 * 8] = b"\xaa" * (4096 * 6)
    damaged.write_bytes(bytes(data))
    return {
        "not sqlite": (garbage, "is not a COYPU Builder project file (it is not an SQLite database)"),
        "no app": (
            _edited(good, folder / "no_app.coypub", "ALTER TABLE project DROP COLUMN app"),
            "is not a COYPU Builder project file (no app is recorded)",
        ),
        "other app": (
            _edited(good, folder / "other_app.coypub", "UPDATE project SET app = 'someone-else'"),
            "is not a COYPU Builder project file (another application wrote it)",
        ),
        "newer schema": (
            _edited(good, folder / "newer.coypub", "UPDATE project SET schema_version = 2"),
            "was made by a newer COYPU Builder (schema 2, this version reads up to 1)",
        ),
        "failing quick_check": (damaged, "is damaged"),
        "quick_check rows": (
            _flipped(good, folder / "rows.coypub", 4096 + 1, 0xFF),
            "is damaged: SQLite reports '",
        ),
    }


@pytest.fixture
def refused_cases(tmp_path):
    folder = tmp_path / "refused"
    folder.mkdir()
    return _refused_files(_write_good(folder / "good.coypub"), folder)


@pytest.mark.parametrize(
    "case", ["not sqlite", "no app", "other app", "newer schema", "failing quick_check", "quick_check rows"]
)
async def test_refused_files_leave_the_project_unchanged(server_url, refused_cases, case):
    path, fragment = refused_cases[case]
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await _kralupy(client)
        before = await client.ok("g", "project.get")
        reply, _ = await client.call("o", "project.open", {"path": str(path)})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert fragment in reply.error.message, reply.error.message
        assert await client.ok("g", "project.get") == before
        assert path.exists()


async def test_a_refused_open_sends_no_project_state_event(server_url, refused_cases):
    path, _ = refused_cases["newer schema"]
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.event()  # the project.new event
        reply, _ = await client.call("o", "project.open", {"path": str(path)})
        assert reply.type == "err"
        assert (await client.call("p", "session.ping", {"client_time_ms": 3}))[0].method == "session.ping"
        assert client.events == []


def _folder_named_like_a_file(tmp: Path) -> str:
    (tmp / "a_folder.coypub").mkdir()
    return str(tmp / "a_folder.coypub")


@pytest.mark.parametrize(
    ("target", "fragment"),
    [
        (lambda tmp: "relative.coypub", "path must be absolute"),
        (lambda tmp: str(tmp / "notes.txt"), "must end in .coypub"),
        (lambda tmp: str(tmp / "no_such_folder" / "x.coypub"), "no such folder"),
        (_folder_named_like_a_file, "is a folder"),
        (lambda tmp: str(_repository_root() / "project_refusal_test.coypub"), "outside the repository"),
    ],
    ids=["relative", "suffix", "missing-folder", "folder", "inside-repository"],
)
async def test_save_refuses_a_bad_target_and_keeps_the_project(server_url, tmp_path, target, fragment):
    target = target(tmp_path)
    code = "E_BAD_PARAMS"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.coypu", {"path": str(KRALUPY_COYPU)})
        before = await client.ok("g", "project.get")
        try:
            reply, _ = await client.call("s", "project.save", {"path": target})
            assert (reply.type, reply.error.code) == ("err", code)
            assert fragment in reply.error.message, reply.error.message
            assert await client.ok("g", "project.get") == before
            assert not (_repository_root() / "project_refusal_test.coypub").exists()
        finally:
            (_repository_root() / "project_refusal_test.coypub").unlink(missing_ok=True)


async def test_open_refuses_a_relative_path_and_a_missing_file(server_url, tmp_path):
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        before = await client.ok("g", "project.get")
        relative, _ = await client.call("o1", "project.open", {"path": "relative.coypub"})
        assert (relative.type, relative.error.code) == ("err", "E_BAD_PARAMS")
        assert "path must be absolute" in relative.error.message
        missing, _ = await client.call("o2", "project.open", {"path": str(tmp_path / "gone.coypub")})
        assert (missing.type, missing.error.code) == ("err", "E_NOT_FOUND")
        assert await client.ok("g2", "project.get") == before


# --- migrations (criterion 7) ----------------------------------------------------------------------------


def test_migration_chain_runs_in_order(tmp_path, monkeypatch):
    target = _write_good(tmp_path / "v1.coypub")
    before = _sha(target)
    seen: list[tuple[str, int]] = []

    def step_one(conn):
        seen.append(("one", conn.execute("SELECT schema_version FROM project").fetchone()[0]))
        conn.execute("CREATE TABLE migrated (step INTEGER)")

    def step_two(conn):
        seen.append(("two", conn.execute("SELECT schema_version FROM project").fetchone()[0]))
        conn.execute("INSERT INTO migrated VALUES (2)")

    monkeypatch.setitem(migrations.MIGRATIONS, 1, step_one)
    monkeypatch.setitem(migrations.MIGRATIONS, 2, step_two)
    monkeypatch.setattr(migrations, "CURRENT_SCHEMA_VERSION", 3)
    document = coypub.read_document(target)
    assert seen == [("one", 1), ("two", 2)]
    assert document.stops == (Stop(station_m=10.0, dwell_s=5.0),)
    assert _sha(target) == before


def test_a_missing_migration_step_refuses_the_file(tmp_path, monkeypatch):
    target = _write_good(tmp_path / "v1.coypub")
    monkeypatch.setattr(migrations, "CURRENT_SCHEMA_VERSION", 2)
    with pytest.raises(coypub.ProjectFileError, match="cannot be upgraded"):
        coypub.read_document(target)


# --- sources, the A1 stopgap -----------------------------------------------------------------------------


def _write_las(path: Path, points: np.ndarray) -> Path:
    header = laspy.LasHeader(point_format=6, version="1.4")
    header.scales = [1e-6] * 3
    header.offsets = [float(np.round(points[:, 0].mean())), float(np.round(points[:, 1].mean())), 150.0]
    las = laspy.LasData(header)
    las.x, las.y, las.z = points[:, 0], points[:, 1], points[:, 2]
    las.write(path)
    return path


async def test_a_source_opens_unavailable_with_its_warning_and_is_kept(server_url, tmp_path):
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    target = tmp_path / "with_terrain.coypub"
    notice = UNAVAILABLE.format(name="terrain")
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok(
            "i",
            "import.run",
            {
                "paths": [str(las)],
                "kind": "terrain",
                "settings": {"horizontal_crs": "EPSG:5514"},
                "name": "terrain",
            },
        )
        assert imported["source_id"]
        listed = await client.ok("l", "source.list")
        assert listed["sources"][0]["available"] is True
        await client.ok("s", "project.save", {"path": str(target)})

        await client.ok("n", "project.new", {})
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert opened["warnings"] == [notice]
        listed = await client.ok("l2", "source.list")
        assert [s["available"] for s in listed["sources"]] == [False]
        source_id = listed["sources"][0]["id"]
        record = await client.ok("sg", "source.get", {"source_id": source_id})
        assert record["warnings"] == [notice]
        tiles = await client.ok("tiles", "terrain.tiles", {"level": 0})
        assert tiles["tiles"] == []

        await client.ok("s2", "project.save")
        reopened = await client.ok("o2", "project.open", {"path": str(target)})
        assert reopened["warnings"] == [notice]
        record = await client.ok("sg2", "source.get", {"source_id": source_id})
        assert record["warnings"] == [notice]  # kept once, however often the file is saved and opened


# --- review fixes (T-145, A1) ------------------------------------------------------------------------------


def _document(**changes) -> coypub.ProjectDocument:
    base = dict(
        project_id="p-1",
        name="sample",
        created_at="2020-01-02T03:04:05+00:00",
        saved_at=None,
        crs=ProjectCRS("EPSG:5514"),
        base_point=BasePoint(-733000.0, -1024800.0, 200.0),
        alignments={"a1": coypub.StoredAlignment(clothoid_alignment(), ("a warning",), True)},
        runs={},
        trainsets={},
        stops=(Stop(station_m=1200.0, dwell_s=20.0, name="Halt", stop_id="h1", patterns=("p1",)),),
        sources={},
    )
    base.update(changes)
    return coypub.ProjectDocument(**base)


def _doc_file(folder: Path, name: str = "sample.coypub", **changes) -> Path:
    path = folder / name
    coypub.write_document(path, _document(**changes))
    return path


def _source_dataset(origin, name: str = "terrain") -> SourceDataset:
    return SourceDataset(
        id="s1",
        kind=SourceKind.TERRAIN,
        name=name,
        format_id="synthetic",
        origin=origin,
        settings=ImportSettings(),
        declared_crs="EPSG:5514",
        effective_crs="EPSG:5514",
        transformation="none",
        transformation_accuracy_m=None,
        licence="CC0",
        attribution="test",
        imported_at="2026-11-27T00:00:00+00:00",
        tool_version="0.1.0",
        objects=(ObjectRecord("k1", "o1", "h1"),),
    )


def _with_source(origin) -> dict:
    return {"sources": {"s1": coypub.StoredSource(_source_dataset(origin))}}


# S1: an unusable provider id is refused as damage, and never jams the session.


async def test_an_unusable_provider_id_refuses_the_file_and_the_session_carries_on(server_url, tmp_path):
    bad = _doc_file(tmp_path, "bad_provider.coypub", **_with_source(ProviderOrigin("bad id", "{}", ())))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("o", "project.open", {"path": str(bad)})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert "is damaged in table 'source_dataset': a provider id is not usable" in reply.error.message
        assert (await client.call("n", "project.new", {}))[0].type == "res"
        assert (await client.call("n2", "project.new", {}))[0].type == "res"


def test_releasing_pins_skips_an_unusable_provider_id():
    project = ProjectState(
        project_id="p", sources={"s1": SourceEntry(_source_dataset(ProviderOrigin("bad id", "{}", ())), {})}
    )
    handlers.release_provider_pins(project)  # must not raise


# S2: whatever a crafted row does, the file is refused with a plain reason and the project stays as it was.

_DEEP = "[" * 5000 + "]" * 5000
_CRAFTED = [
    ("shape past 2^63", "UPDATE blob SET shape = '[9223372036854775808]'", "an array's bytes do not match"),
    ("shape whose product wraps", "UPDATE blob SET shape = '[4294967296, 4294967296]'", "bytes do not match"),
    ("shape with booleans", "UPDATE blob SET shape = '[true, true]'", "an array has no valid shape"),
    (
        "entity with a number for its geometry",
        'UPDATE entity SET data = \'{"alignment": 5, "warnings": [], "profile_idealised": false}\' '
        "WHERE kind = 'alignment'",
        "without a type tag",
    ),
    (
        "entity without its geometry",
        "UPDATE entity SET data = '{}' WHERE kind = 'alignment'",
        "a required field is missing",
    ),
    (
        "deep JSON in an entity",
        f"UPDATE entity SET data = '{_DEEP}' WHERE kind = 'stops'",
        "nests too deeply",
    ),
    ("deep JSON in a blob shape", f"UPDATE blob SET shape = '{_DEEP}'", "nests too deeply"),
    ("deep JSON in a source", f"UPDATE source_dataset SET data = '{_DEEP}'", "nests too deeply"),
    (
        "invalid coordinate system",
        "UPDATE project SET crs = 'NOT A CRS secret-token-123'",
        "the coordinate system is not valid",
    ),
]


@pytest.mark.parametrize(("label", "sql", "fragment"), _CRAFTED, ids=[c[0] for c in _CRAFTED])
async def test_a_crafted_row_is_refused_with_a_plain_reason(server_url, tmp_path, label, sql, fragment):
    good = _doc_file(tmp_path, "good.coypub", **_with_source(FileOrigin(("terrain.xyz",), ("ab",))))
    crafted = _edited(good, tmp_path / "crafted.coypub", sql)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        before = await client.ok("g", "project.get")
        reply, _ = await client.call("o", "project.open", {"path": str(crafted)})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS"), reply.error
        assert "is damaged in table '" in reply.error.message, reply.error.message
        assert fragment in reply.error.message, reply.error.message
        assert "secret-token" not in reply.error.message and "[[[" not in reply.error.message
        assert await client.ok("g2", "project.get") == before


def test_a_crafted_row_never_escapes_the_reader_as_an_unexpected_exception(tmp_path):
    good = _doc_file(tmp_path, "good.coypub", **_with_source(FileOrigin(("terrain.xyz",), ("ab",))))
    for index, (_label, sql, _fragment) in enumerate(_CRAFTED):
        crafted = _edited(good, tmp_path / f"c{index}.coypub", sql)
        with pytest.raises(coypub.ProjectFileError):
            coypub.read_document(crafted)


# CI fix: the nesting limit is a scan of the text, so the refusal does not depend on the interpreter's
# recursion limit (Python 3.13 raises RecursionError at different depths on Windows and Linux).


def _nested(depth: int) -> str:
    return "[" * depth + "]" * depth


def _json_depth(value: Any) -> int:
    if isinstance(value, dict):
        return 1 + max((_json_depth(v) for v in value.values()), default=0)
    if isinstance(value, list):
        return 1 + max((_json_depth(v) for v in value), default=0)
    return 0


def test_a_depth_of_64_is_read_and_65_is_refused(tmp_path):
    limit = coypub.MAX_JSON_DEPTH
    assert limit == 64
    assert not coypub._json_too_deep(_nested(limit))
    assert coypub._json_too_deep(_nested(limit + 1))
    mixed = '{"a":[' * 32 + "1" + "]}" * 32  # objects and arrays both count: 64 levels
    assert not coypub._json_too_deep(mixed)
    assert coypub._json_too_deep('{"a":[' * 33 + "1" + "]}" * 33)
    assert _json_depth(coypub._parse_json("n", "entity", _nested(limit))) == limit
    with pytest.raises(coypub.ProjectFileError) as refused:
        coypub._parse_json("n", "entity", _nested(limit + 1))
    assert str(refused.value) == "'n' is damaged in table 'entity': the data nests too deeply"


def test_brackets_inside_strings_do_not_count():
    assert not coypub._json_too_deep('{"a": "' + "[" * 200 + '"}')
    assert not coypub._json_too_deep('{"a": "[[[\\"[[["}')  # the escaped quote does not end the string
    escaped = '["\\"' + "[" * 70 + '"]'  # if the escaped quote ended the string, the 70 brackets would count
    assert not coypub._json_too_deep(escaped)
    assert isinstance(json.loads(escaped), list)
    # the escaped backslash is followed by a real closing quote, so the 64 brackets after it are counted
    closed_string = '["\\\\"' + "[" * 64 + "]" * 65
    assert coypub._json_too_deep(closed_string)


_DEEP_CASES = [case for case in _CRAFTED if case[2] == "nests too deeply"]


@pytest.mark.parametrize(("label", "sql", "fragment"), _DEEP_CASES, ids=[c[0] for c in _DEEP_CASES])
def test_deep_crafted_rows_are_refused_before_json_loads(tmp_path, monkeypatch, label, sql, fragment):
    good = _doc_file(tmp_path, "good.coypub", **_with_source(FileOrigin(("terrain.xyz",), ("ab",))))
    crafted = _edited(good, tmp_path / "deep.coypub", sql)
    real_loads = json.loads
    needle = "[" * (coypub.MAX_JSON_DEPTH + 1)

    def guarded_loads(text, *args, **kwargs):
        seen = text.decode() if isinstance(text, bytes | bytearray) else text
        assert needle not in seen, "json.loads was given a row deeper than the limit"
        return real_loads(text, *args, **kwargs)

    monkeypatch.setattr(coypub.json, "loads", guarded_loads)
    with pytest.raises(coypub.ProjectFileError) as refused:
        coypub.read_document(crafted)
    assert "is damaged in table '" in str(refused.value)
    assert fragment in str(refused.value), str(refused.value)


async def test_the_deepest_saved_row_is_well_under_the_limit(server_url, tmp_path):
    target = tmp_path / "depth.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await _kralupy(client, profile_idealised=True)
        await client.ok("s", "project.save", {"path": str(target)})
    deepest = 0
    rows = 0
    conn = sqlite3.connect(target)
    try:
        for table in coypub.REQUIRED_TABLES:
            for values in conn.execute(f"SELECT * FROM {table}"):
                for value in values:
                    if isinstance(value, str) and value[:1] in ("[", "{"):
                        try:
                            parsed = json.loads(value)
                        except ValueError:
                            continue
                        rows += 1
                        deepest = max(deepest, _json_depth(parsed))
    finally:
        conn.close()
    print(f"\ndeepest saved JSON row: depth {deepest} over {rows} rows")
    assert rows > 0
    assert deepest < 16
    assert deepest < coypub.MAX_JSON_DEPTH
    assert coypub.read_document(target).stops


# S3: the registry check finds every element type of the domain, and every stored array dtype is in the set.


def test_every_horizontal_segment_in_the_domain_is_registered():
    import coypu_builder.domain.geometry as geometry

    found = []
    for info in pkgutil.iter_modules(geometry.__path__):
        module = importlib.import_module(f"{geometry.__name__}.{info.name}")
        for _name, cls in inspect.getmembers(module, inspect.isclass):
            if cls.__module__ != module.__name__ or not dataclasses.is_dataclass(cls):
                continue
            fields = {f.name for f in dataclasses.fields(cls)}
            if hasattr(cls, "kind") and "heading_start" in fields:
                found.append(cls)
    assert found, "the domain has no horizontal segments?"
    assert set(found) <= set(codec.PROTOCOLS[HorizontalSegment]), [c.__name__ for c in found]


def test_every_array_stored_for_the_samples_has_a_dtype_in_the_closed_set(kralupy, tram_alignments):
    samples = [
        kralupy.alignment,
        clothoid_alignment(),
        *tram_alignments.values(),
        dwell_run(),
        single_row_run(),
    ]
    for value in samples:
        _encoded, blobs = codec.encode(value, prefix="x/")
        assert blobs, type(value).__name__
        for blob_id, arr in blobs.items():
            assert arr.dtype.newbyteorder("<").str in codec.ARRAY_DTYPES, (blob_id, arr.dtype)


def test_an_element_class_outside_the_registry_is_refused_by_the_encoder():
    @dataclasses.dataclass(frozen=True)
    class NewElement(Line):
        pass

    with pytest.raises(TypeError, match="cannot store"):
        codec.encode(NewElement(0.0, 0.0, 0.0, 10.0))
    with pytest.raises(TypeError, match="cannot store"):
        codec.encode(HorizontalAlignment((NewElement(0.0, 0.0, 0.0, 10.0),)))


# S4: the wire round trip keeps an alignment's warnings, and the reader keeps the times.


_COYPU_STYLE_SAMPLE = """<?xml version="1.0" encoding="utf-8"?>
<LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2" version="1.2">
  <Units><Metric linearUnit="meter"/></Units>
  <CoordinateSystem name="UTM 33N" desc="EPSG:32633"/>
  <Application name="COYPU" version="2.0"/>
  <Alignments name="A">
    <Alignment name="A" length="257.0796" staStart="100.0000">
      <CoordGeom name="A">
        <Line staStart="100.0000" length="100.0000">
          <Start>5500000.0000 450000.0000</Start>
          <End>5500100.0000 450000.0000</End>
        </Line>
        <Curve staStart="200.0000" length="157.0796" radius="100.0000" rot="cw" crvType="arc">
          <Start>5500100.0000 450000.0000</Start>
          <Center>5500100.0000 450100.0000</Center>
          <End>5500200.0000 450100.0000</End>
        </Curve>
      </CoordGeom>
      <Profile name="A">
        <ProfAlign name="A">
          <PVI>100.0000 300.0000</PVI>
          <CircCurve length="50.0000" radius="5000.0000">200.0000 301.0000</CircCurve>
          <PVI>357.0796 301.0000</PVI>
        </ProfAlign>
      </Profile>
      <Cant name="A" gauge="1435" rotationPoint="insideRail" equilibriumConstant="11.8" speed="120.0">
        <CantStation station="100.0000" appliedCant="0.0" speed="120.0"/>
        <CantStation station="200.0000" appliedCant="120.0" speed="120.0"/>
        <CantStation station="357.0796" appliedCant="120.0" speed="120.0"/>
      </Cant>
    </Alignment>
  </Alignments>
</LandXML>
"""

# COYPU's sample with the Curve's start moved 1 m off the Line's end: a continuity gap, so a warning.
_GAP_LANDXML = _COYPU_STYLE_SAMPLE.replace(
    "<Start>5500100.0000 450000.0000</Start>", "<Start>5500101.0000 450000.0000</Start>"
)


async def test_alignment_warnings_survive_the_round_trip(server_url, tmp_path):
    gap_file = tmp_path / "gap.xml"
    gap_file.write_text(_GAP_LANDXML, encoding="utf-8")
    target = tmp_path / "warned.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok(
            "i", "import.landxml", {"path": str(gap_file), "crs": "EPSG:32633", "profile_idealised": True}
        )
        before = await client.ok("g", "project.get")
        assert before["alignments"][0]["warnings"], "the gap sample must carry a warning"
        assert before["alignments"][0]["profile_idealised"] is True
        assert imported["alignments"][0]["warnings"] == before["alignments"][0]["warnings"]
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
        await client.ok("o", "project.open", {"path": str(target)})
        assert _strip(await client.ok("g2", "project.get")) == _strip(before)
        document = coypub.read_document(target)
        assert document.alignments[before["alignments"][0]["alignment_id"]].warnings == tuple(
            before["alignments"][0]["warnings"]
        )


def test_the_reader_keeps_the_times_and_the_stops(tmp_path):
    path = _doc_file(tmp_path, "times.coypub")
    document = coypub.read_document(path)
    assert document.created_at == "2020-01-02T03:04:05+00:00"
    assert document.saved_at is not None
    assert datetime.fromisoformat(document.saved_at).tzinfo is not None
    assert document.stops == (
        Stop(station_m=1200.0, dwell_s=20.0, name="Halt", stop_id="h1", patterns=("p1",)),
    )
    assert document.alignments["a1"].warnings == ("a warning",)
    assert document.alignments["a1"].profile_idealised is True


async def test_created_at_is_kept_across_a_reopen_and_a_save(server_url, tmp_path):
    target = _doc_file(tmp_path, "kept.coypub")
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(target)})
        await client.ok("s", "project.save")
    assert coypub.read_document(target).created_at == "2020-01-02T03:04:05+00:00"


# S5: the file is copied into memory only to migrate it, and every reader connection is configured.


def test_a_current_file_is_read_without_a_copy(tmp_path, monkeypatch):
    target = _doc_file(tmp_path, "current.coypub")

    def no_copy(source):
        raise AssertionError("a current file is not copied into memory")

    monkeypatch.setattr(coypub, "_copy_to_memory", no_copy)
    assert coypub.read_document(target).project_id == "p-1"


def test_an_older_file_is_copied_and_every_reader_connection_is_configured(tmp_path, monkeypatch):
    target = _doc_file(tmp_path, "older.coypub")
    seen: list[sqlite3.Connection] = []
    original = coypub.configure_reader
    monkeypatch.setattr(coypub, "configure_reader", lambda conn: (seen.append(conn), original(conn)))
    coypub.read_document(target)
    assert len(seen) == 1
    monkeypatch.setitem(migrations.MIGRATIONS, 1, lambda conn: None)
    monkeypatch.setattr(migrations, "CURRENT_SCHEMA_VERSION", 2)
    seen.clear()
    coypub.read_document(target)
    assert len(seen) == 2  # the file's connection and the memory copy


def test_configure_reader_turns_off_the_trusted_schema_and_sets_defensive_mode():
    conn = sqlite3.connect(":memory:")
    try:
        coypub.configure_reader(conn)
        assert conn.execute("PRAGMA trusted_schema").fetchone()[0] == 0
        assert conn.getconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE) is True
    finally:
        conn.close()


# S6: a save to the stored path runs the folder and repository checks before it writes.


async def test_a_plain_save_checks_the_stored_path_before_it_writes(server_url, tmp_path):
    folder = tmp_path / "later"
    folder.mkdir()
    target = folder / "p.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.coypu", {"path": str(KRALUPY_COYPU)})
        await client.ok("s", "project.save", {"path": str(target)})
        shutil.rmtree(folder)
        before = await client.ok("g", "project.get")
        reply, _ = await client.call("s2", "project.save")
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert "no such folder" in reply.error.message, reply.error.message
        assert await client.ok("g2", "project.get") == before


async def test_a_plain_save_refuses_a_stored_path_inside_the_repository(server_url, tmp_path, monkeypatch):
    target = _doc_file(tmp_path, "inside.coypub")
    monkeypatch.setattr(handlers, "_repository_root", lambda: tmp_path)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(target)})
        before = await client.ok("g", "project.get")
        reply, _ = await client.call("s", "project.save")
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert "outside the repository" in reply.error.message, reply.error.message
        assert await client.ok("g2", "project.get") == before


# N1: a mutating method that fails after it changed the project still marks it dirty.


async def test_a_failed_mutation_that_changed_the_project_marks_it_dirty(server_url, tmp_path, monkeypatch):
    target = tmp_path / "partial.coypub"

    def half_done(session, params):
        trainset = Trainset.from_spec(resolve(load_catalogue(), "dmu_br650_cd840"))
        session.project.trainsets[trainset.id] = trainset
        raise handlers.ProtocolError(ErrorCode.BAD_PARAMS, "stopped half way")

    monkeypatch.setitem(handlers.DISPATCH, "trainset.create", half_done)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("s", "project.save", {"path": str(target)})
        assert (await client.ok("g", "project.get"))["dirty"] is False
        reply, _ = await client.call("t", "trainset.create", {"spec_key": "dmu_br650_cd840"})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert (await client.ok("g2", "project.get"))["dirty"] is True


async def test_a_failed_mutation_that_changed_nothing_leaves_the_project_clean(
    server_url, tmp_path, monkeypatch
):
    target = tmp_path / "untouched.coypub"

    def refused(session, params):
        raise handlers.ProtocolError(ErrorCode.BAD_PARAMS, "refused before any change")

    monkeypatch.setitem(handlers.DISPATCH, "trainset.create", refused)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("s", "project.save", {"path": str(target)})
        reply, _ = await client.call("t", "trainset.create", {"spec_key": "dmu_br650_cd840"})
        assert reply.type == "err"
        assert (await client.ok("g", "project.get"))["dirty"] is False


# N2: a target held by another program is retried, then refused without the temporary path.


def test_the_retry_window_is_about_one_second():
    assert 0.9 <= sum(coypub._REPLACE_RETRY_DELAYS_S) <= 1.1
    assert len(coypub._REPLACE_RETRY_DELAYS_S) == 3


async def test_a_locked_target_is_retried_then_refused(server_url, tmp_path, monkeypatch):
    target = tmp_path / "locked.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.coypu", {"path": str(KRALUPY_COYPU)})
        await client.ok("s", "project.save", {"path": str(target)})
        good = target.read_bytes()
        monkeypatch.setattr(coypub, "_REPLACE_RETRY_DELAYS_S", (0.0, 0.0, 0.0))
        real_replace = coypub.os.replace
        calls: list[str] = []

        def locked(source, destination):
            calls.append(str(destination))
            raise PermissionError(13, "in use")

        monkeypatch.setattr(coypub.os, "replace", locked)
        try:
            reply, _ = await client.call("s2", "project.save", {"path": str(target)})
        finally:
            monkeypatch.setattr(coypub.os, "replace", real_replace)
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert reply.error.message == "could not save 'locked.coypub': the file is in use by another program"
        assert ".tmp-" not in reply.error.message
        assert len(calls) == 4  # the first try and three retries
        assert target.read_bytes() == good
        assert sorted(p.name for p in tmp_path.iterdir()) == ["locked.coypub"]


# N3: the repository's .gitignore keeps the project files out of commits.


@pytest.mark.parametrize("name", ["x.coypub", "x.coypub.tmp-abc123def456", "x.coypub-journal"])
def test_gitignore_covers_the_project_files(name):
    if shutil.which("git") is None:
        pytest.skip("git is not on PATH")
    root = _repository_root()
    result = subprocess.run(["git", "check-ignore", "-q", name], cwd=root, capture_output=True, check=False)
    assert result.returncode == 0, f"{name} is not ignored"


# N4: NaN is refused wherever it is stored; ±Infinity is a domain value and stays allowed.


def _rewrite_with(good: Path, target: Path, action) -> Path:
    shutil.copyfile(good, target)
    conn = sqlite3.connect(target)
    try:
        action(conn)
        conn.commit()
    finally:
        conn.close()
    return target


def _nan_blobs(conn: sqlite3.Connection) -> None:
    for blob_id, data in conn.execute("SELECT id, data FROM blob WHERE dtype = '<f8'").fetchall():
        conn.execute(
            "UPDATE blob SET data = ? WHERE id = ?", (struct.pack("<d", math.nan) * (len(data) // 8), blob_id)
        )


_NAN_CASES = [
    (
        "NaN in the base point",
        'UPDATE project SET base_point = \'{"easting": NaN, "northing": 0.0, "height": 0.0}\'',
        "a number is not finite",
    ),
    (
        "Infinity in the base point",
        'UPDATE project SET base_point = \'{"easting": Infinity, "northing": 0.0, "height": 0.0}\'',
        "the base point is not finite",
    ),
    (
        "NaN in a stop",
        'UPDATE entity SET data = \'[{"$type": "Stop", "station_m": NaN, "dwell_s": 1.0, "name": "", '
        '"stop_id": "", "patterns": []}]\' WHERE kind = \'stops\'',
        "a number is not finite",
    ),
    ("NaN in an array", _nan_blobs, "an array holds NaN"),
]


@pytest.mark.parametrize(("label", "action", "fragment"), _NAN_CASES, ids=[c[0] for c in _NAN_CASES])
def test_nan_is_refused_wherever_it_is_stored(tmp_path, label, action, fragment):
    good = _doc_file(tmp_path, "good.coypub")
    crafted = tmp_path / "nan.coypub"
    if callable(action):
        _rewrite_with(good, crafted, action)
    else:
        _edited(good, crafted, action)
    with pytest.raises(coypub.ProjectFileError, match=fragment):
        coypub.read_document(crafted)


def test_infinity_is_allowed_in_domain_values(tmp_path):
    path = _doc_file(tmp_path, "inf.coypub", stops=(Stop(station_m=1200.0, dwell_s=math.inf),))
    assert coypub.read_document(path).stops[0].dwell_s == math.inf


# N5: wording.


def test_a_sqlite_file_without_the_project_table_is_not_a_project(tmp_path):
    path = tmp_path / "other.coypub"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE notes (x)")
    conn.commit()
    conn.close()
    with pytest.raises(
        coypub.ProjectFileError, match=r"is not a COYPU Builder project file \(it has no project table\)"
    ):
        coypub.read_document(path)


# N6: the event frame is the registered event, and the shared helpers are where the tests import them from.


def test_the_event_frame_is_the_registered_project_state_event():
    event = handlers.project_state_event(ProjectState(project_id="p", name="x", path=None, dirty=True))
    envelope, _tail = decode_frame(server_app._event_frame(event))
    spec = EVENTS[0]
    assert (envelope.type, envelope.method, envelope.id) == ("evt", spec.name, "")
    assert set(envelope.result) == {field.name for field in msgspec.structs.fields(spec.payload)}

"""Shared helpers of the T-145 project-file tests: a wire client, the LAS writer, the snapshot of a project,
and the document builders. test_project_file.py and test_project_sources.py both use them."""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
from typing import Any

import laspy
import numpy as np
from websockets.asyncio.client import ClientConnection

from coypu_document import coypub
from coypu_kernel.crs import BasePoint, ProjectCRS
from coypu_kinematics.run import Stop
from coypu_model.sources import ImportSettings, ObjectRecord, SourceDataset, SourceKind
from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import decode_frame, encode_frame, unpack_blob
from coypu_protocol.messages import Envelope
from fixtures.synthetic.project_samples import clothoid_alignment

FIXTURES = Path(__file__).resolve().parents[1]
KRALUPY_COYPU = FIXTURES / "kralupy" / "kralupy_neratovice_092.coypu"
LAS_BOX = (-747000.0, -1026000.0, -745800.0, -1024400.0)
UNAVAILABLE = "'{name}': its files are not in this project file"


class Client:
    """One connection. Events are kept apart, so a test reads each reply, then the events that follow."""

    timeout = 20  # seconds a reply may take; a test that imports many files raises it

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
        async with asyncio.timeout(self.timeout):  # a missing reply fails the test, it does not hang it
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


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _strip(project: dict[str, Any]) -> dict[str, Any]:
    """The project's content, without what a save or an open changes by itself: the file's identity, its dirty
    flag, the session's epoch, which an open raises and the file does not hold (F72), and the saved revision,
    which a save sets to the revision it writes (T-166 B1)."""
    return {k: v for k, v in project.items() if k not in ("dirty", "path", "name", "epoch", "saved_revision")}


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
    # The file's own overlapping vertical curves are named (T-309), and nothing else.
    assert all("vertical curves shortened" in line for line in imported["warnings"])
    return imported


def _write_las(path: Path, points: np.ndarray, *, scale: float = 1e-6) -> Path:
    """A LAS file of `points`. The int32 coordinates span about 2 147 m at scale 1e-6 around their offset;
    a survey wider than that needs a coarser `scale` (1e-3 covers 2 147 km at 1 mm)."""
    header = laspy.LasHeader(point_format=6, version="1.4")
    header.scales = [scale] * 3
    header.offsets = [float(np.round(points[:, 0].mean())), float(np.round(points[:, 1].mean())), 150.0]
    las = laspy.LasData(header)
    las.x, las.y, las.z = points[:, 0], points[:, 1], points[:, 2]
    las.write(path)
    return path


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

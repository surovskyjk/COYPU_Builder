"""Writes the synthetic project the history and variants capture opens (T-182): `history_variants.coypub`.

The project is built through the backend's own protocol, on a server started in this process, from the public
Kralupy fixture (`backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu`):

- the Kralupy import and a design derived from its alignment, then a few design edits;
- three construction stages; the design is in the second one, its status is "modified" and it has a few
  properties;
- a second variant, "Option B", with a note and one edit of its copy of the design;
- the last two edits undone, so the History tab shows redo entries.

The import entry is then marked untracked in the saved file, as a change from before T-166 B2 is, so the
History tab shows the untracked marker. No protocol method makes an untracked entry any more. Run through the
backend's environment:

    uv run --directory backend python -X utf8 ../tools/write_history_sample.py <out_dir>

The output folder must lie outside the repository; the script refuses one inside it.
"""

from __future__ import annotations

import argparse
import asyncio
import sqlite3
import sys
from pathlib import Path
from typing import Any

from websockets.asyncio.client import connect

from coypu_document import history
from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import decode_frame, encode_frame
from coypu_protocol.messages import Envelope
from coypu_server.app import serve

REPOSITORY = Path(__file__).resolve().parents[1]
KRALUPY = REPOSITORY / "backend" / "tests" / "fixtures" / "kralupy" / "kralupy_neratovice_092.coypu"
SAMPLE = "history_variants.coypub"
EDITS = 4
UNDONE = 2
STAGES = ("Preparation", "Track works", "Finishing")
TIMEOUT_S = 120.0


class SampleError(RuntimeError):
    """A request the sample needs was refused."""


class Wire:
    """One connection: a request and its reply; events are skipped."""

    def __init__(self, ws: Any) -> None:
        self.ws = ws
        self.count = 0

    async def ok(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self.count += 1
        request_id = f"r{self.count}"
        envelope = Envelope(v=PROTOCOL_VERSION, id=request_id, type="req", method=method, params=params)
        await self.ws.send(encode_frame(envelope))
        async with asyncio.timeout(TIMEOUT_S):
            while True:
                reply, _ = decode_frame(await self.ws.recv())
                if reply.type == "evt" or reply.id != request_id:
                    continue
                if reply.type != "res":
                    raise SampleError(f"{method} was refused: {reply.error}")
                return reply.result


def _edit(design: dict[str, Any], index: int) -> dict[str, Any]:
    """The `index`th edit: a VPI's height or a curve's cant, in turn; both keep a derived design feasible."""
    if index % 2 == 0:
        vpi = 1 + index % (len(design["vpis"]) - 2)
        return {"kind": "move_vpi", "index": vpi, "height": design["vpis"][vpi]["height"] + 0.1}
    curves = [position for position, pi in enumerate(design["pis"]) if pi["radius"] is not None]
    return {"kind": "set_cant", "pi_index": curves[index % len(curves)], "cant_mm": float(40 + 10 * index)}


async def _edit_design(wire: Wire, design_id: str, index: int) -> None:
    design = await wire.ok("design.get", {"design_id": design_id})
    await wire.ok("design.edit", {"design_id": design_id, "edit": _edit(design, index)})


async def build(url: str, path: Path) -> None:
    async with connect(url, max_size=None) as ws:
        wire = Wire(ws)
        await wire.ok("session.hello", {"client": "write_history_sample", "client_version": "0"})
        await wire.ok("project.new", {"crs": "EPSG:5514"})
        await wire.ok("import.coypu", {"path": str(KRALUPY)})
        alignment_id = (await wire.ok("project.get"))["alignments"][0]["alignment_id"]
        derived = await wire.ok("design.derive", {"alignment_id": alignment_id})
        if not derived["stored"]:
            raise SampleError(f"the derived design was not stored: {derived['report']}")
        design_id = derived["design_id"]
        stage_ids = [(await wire.ok("stage.create", {"name": name}))["id"] for name in STAGES]
        await wire.ok("entity.set_stage", {"ids": [design_id], "stage_id": stage_ids[1]})
        await wire.ok("entity.set_status", {"ids": [design_id], "status": "modified"})
        props = {
            "classification": {"code": "TR-12", "system": "Synthetic"},
            "user": {"width_m": 6.5, "fenced": True},
        }
        await wire.ok("entity.set_props", {"id": design_id, "props": props})
        base = (await wire.ok("variant.list"))["active"]
        other = (await wire.ok("variant.create", {"name": "Option B", "parent_id": base}))["id"]
        await wire.ok("variant.set_note", {"id": other, "note": "A higher vertical profile in the middle."})
        await wire.ok("variant.activate", {"id": other})
        copies = [
            alignment["alignment_id"]
            for alignment in (await wire.ok("project.get"))["alignments"]
            if alignment.get("design")
        ]
        await _edit_design(wire, copies[0], 0)
        await wire.ok("variant.activate", {"id": base})
        for index in range(EDITS):
            await _edit_design(wire, design_id, index + 1)
        for _ in range(UNDONE):
            await wire.ok("history.undo")
        await wire.ok("project.save", {"path": str(path)})


def mark_first_untracked(path: Path) -> None:
    """Marks the journal's first entry (the import) untracked, as an entry from before T-166 B2 is."""
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            "UPDATE history SET change_set = ? WHERE seq = 1", (history.untracked_change_set("import.coypu"),)
        )
        conn.commit()
    finally:
        conn.close()


async def write(out_dir: Path) -> Path:
    path = out_dir / SAMPLE
    server = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        port = server.sockets[0].getsockname()[1]
        await build(f"ws://127.0.0.1:{port}", path)
    finally:
        server.close()
        await server.wait_closed()
    mark_first_untracked(path)
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the synthetic history and variants project.")
    parser.add_argument("out_dir", type=Path, help="the folder to write into; created when missing")
    args = parser.parse_args(argv)
    out_dir = args.out_dir.resolve()
    if out_dir.is_relative_to(REPOSITORY):
        print("write_history_sample: the output folder must lie outside the repository", file=sys.stderr)
        return 2
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        path = asyncio.run(write(out_dir))
    except SampleError as error:
        print(f"write_history_sample: {error}", file=sys.stderr)
        return 1
    print(f"write_history_sample: wrote {path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

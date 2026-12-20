"""In-process helpers of the placement tests (T-191): a session that calls the handlers directly, the Kralupy
project with a design derived from its alignment, and the dump of every table a save writes, the
`definition` table included, for the byte-for-byte checks of undo and redo."""

from __future__ import annotations

import inspect
import sqlite3
from pathlib import Path
from typing import Any

import numpy as np

from coypu_server.app import _handler_of
from coypu_server.errors import ProtocolError
from coypu_server.session import Session
from fixtures.synthetic.project_wire import KRALUPY_COYPU

TABLES = ("entity", "blob", "variant", "source_dataset", "source_file", "definition")


async def call(session: Session, method: str, params: dict[str, Any] | None = None):
    """The reply and blobs of one handler, awaited when it is a coroutine. The handler is found as the server
    finds it, in `DISPATCH` and then in the feature map (T-251 contract 5); a method neither names raises
    `KeyError`. A refusal raises `ProtocolError`."""
    handler = _handler_of(method)
    if handler is None:
        raise KeyError(method)
    outcome = handler(session, params)
    if inspect.isawaitable(outcome):
        outcome = await outcome
    return outcome


async def ok(session: Session, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    reply, _blobs = await call(session, method, params)
    return reply


async def refused(session: Session, method: str, params: dict[str, Any] | None = None) -> ProtocolError:
    try:
        await call(session, method, params)
    except ProtocolError as exc:
        return exc
    raise AssertionError(f"{method} was not refused")


def dump(path: Path) -> dict[str, list]:
    """The rows of each table a save writes, sorted, as the file holds them."""
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        found: dict[str, list] = {}
        for table in TABLES:
            names = ", ".join(row[1] for row in conn.execute(f"PRAGMA table_info({table})"))
            found[table] = sorted(conn.execute(f"SELECT {names} FROM {table}").fetchall(), key=repr)
        return found
    finally:
        conn.close()


async def saved(session: Session, path: Path) -> dict[str, list]:
    await ok(session, "project.save", {"path": str(path)})
    return dump(path)


async def kralupy(path: Path) -> tuple[Session, str]:
    """A session on the Kralupy project, saved at `path`, with a design derived from its alignment. Returns
    the session and the design's id."""
    session = Session(session_id="placement", expected_token=None, hello_received=True)
    await ok(session, "project.new", {"crs": "EPSG:5514"})
    await ok(session, "import.coypu", {"path": str(KRALUPY_COYPU), "profile_idealised": False})
    alignment_id = (await ok(session, "project.get"))["alignments"][0]["alignment_id"]
    derived = await ok(session, "design.derive", {"alignment_id": alignment_id})
    assert derived["stored"] is True, derived["report"]
    await ok(session, "project.save", {"path": str(path)})
    return session, derived["design_id"]


BEND_PIS = (
    (0.0, 0.0, None),
    (1000.0, 0.0, 2000.0),  # a left curve of R 2000
    (2000.0, 500.0, 2000.0),  # a right curve of R 2000: its curvature is negative
    (3000.0, 500.0, 500.0),  # a left curve of R 500
    (3700.0, 1200.0, None),
)
"""A synthetic plan in local metres: straights, a left and a right curve of |R| 2000 and a left one of
R 500."""


def bend_design():
    """The synthetic plan as a design, flat at 200 m, and its evaluation."""
    from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, evaluate_full
    from coypu_kernel.modes import Mode

    design = AlignmentDesign(
        id="bend",
        name="Bend",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=tuple(PI(e, n, radius) for e, n, radius in BEND_PIS),
        vpis=(VPI(0.0, 200.0), VPI(3000.0, 200.0)),
    )
    return design, evaluate_full(design)


async def bend_session(origin: tuple[float, float] = (-740000.0, -1040000.0)) -> tuple[Session, str]:
    """A new project in EPSG:5514 with the synthetic plan as a design, moved to `origin`, which is also the
    project's base point."""
    session = Session(session_id="bend", expected_token=None, hello_received=True)
    e0, n0 = origin
    await ok(
        session,
        "project.new",
        {"crs": "EPSG:5514", "base_point": {"easting": e0, "northing": n0, "height": 200.0}},
    )
    created = await ok(
        session,
        "design.create",
        {
            "name": "Bend",
            "pis": [{"e": e0 + e, "n": n0 + n, "radius": radius} for e, n, radius in BEND_PIS],
            "vpis": [{"station": 0.0, "height": 200.0}, {"station": 3000.0, "height": 200.0}],
        },
    )
    return session, created["design_id"]


def rows_of(blobs: dict[str, np.ndarray]) -> np.ndarray:
    return np.asarray(blobs["transforms"], dtype=np.float64).reshape(-1, 3, 4)


def instance_rows(reply: dict, blobs: dict[str, np.ndarray]) -> np.ndarray:
    """The rows of an `object.instances` reply in the base-point frame, float64 (n, 3, 4): each group's rows
    are relative to its `origin` (T-233), so the origin is added to their translations."""
    rows = rows_of(blobs).copy()
    for group in reply["groups"]:
        first, count = group["first"], group["count"]
        rows[first : first + count, :, 3] += np.asarray(group["origin"], dtype=np.float64)
    return rows

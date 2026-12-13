"""In-process helpers of the junction tests (T-187): the Kralupy project with its derived design, its T-178
parallel track at 4.0 m and a synthetic straight design crossing it, and the calls the tests repeat."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np

from coypu_kernel.lrs import to_xyz
from coypu_server import junction_core
from coypu_server.session import Session
from fixtures.synthetic.placement import dump, kralupy, ok

STRAIGHT_STATION = 2000.0
"""A station on Kralupy's long straight (about 1088 to 3471)."""
SPACING_M = 4.0
HEAVY_CROSSING_DEG = math.degrees(math.atan(1.0 / 9.0))  # 1:9
TRAM_CROSSING_DEG = 60.0
CROSSING_HALF_LENGTH_M = 300.0


async def kralupy_tracks(path: Path) -> tuple[Session, str, str]:
    """Kralupy saved at `path`, its design, and a parallel track 4.0 m to its left (T-178)."""
    session, design = await kralupy(path)
    parallel = await ok(
        session,
        "design.add_parallel",
        {"reference_id": design, "side": 1, "rule": {"d": SPACING_M}, "name": "Parallel"},
    )
    await ok(session, "project.save", {"path": str(path)})
    return session, design, parallel["design_id"]


def point_on(session: Session, design_id: str, station: float, y: float = 0.0) -> tuple[float, float, float]:
    project = session.project
    assert project is not None
    entry = project.design_entry(design_id)
    assert entry is not None
    alignment = junction_core.evaluation(project, entry).alignment
    e, n, h = to_xyz(alignment, np.array([station]), y)[0]
    return float(e), float(n), float(h)


def station_end(session: Session, design_id: str) -> float:
    project = session.project
    assert project is not None
    entry = project.design_entry(design_id)
    assert entry is not None
    return float(junction_core.evaluation(project, entry).alignment.station_end)


def heading_on(session: Session, design_id: str, station: float) -> float:
    project = session.project
    assert project is not None
    entry = project.design_entry(design_id)
    assert entry is not None
    alignment = junction_core.evaluation(project, entry).alignment
    return float(alignment.horizontal.heading(np.array([station]))[0])


async def crossing_design(
    session: Session,
    main: str,
    station: float,
    angle_deg: float,
    *,
    mode: str = "heavy_rail",
    half_length: float = CROSSING_HALF_LENGTH_M,
) -> str:
    """A straight, level design crossing `main` at `station` at `angle_deg`, through its track centre."""
    e, n, h = point_on(session, main, station)
    heading = heading_on(session, main, station) + math.radians(angle_deg)
    de, dn = half_length * math.cos(heading), half_length * math.sin(heading)
    created = await ok(
        session,
        "design.create",
        {
            "name": "Crossing",
            "mode": mode,
            "pis": [{"e": e - de, "n": n - dn}, {"e": e + de, "n": n + dn}],
            "vpis": [{"station": 0.0, "height": h}, {"station": 2.0 * half_length, "height": h}],
        },
    )
    return created["design_id"]


async def place(session: Session, family: str, main: str, station: float, **placement: Any) -> dict[str, Any]:
    return await ok(
        session,
        "junction.place",
        {"family": family, "placement": {"main": main, "station": station, **placement}},
    )


async def save_dump(session: Session, path: Path) -> dict[str, list]:
    await ok(session, "project.save", {"path": str(path)})
    return dump(path)


def leg_ids(session: Session, junction_id: str) -> dict[str, str]:
    project = session.project
    assert project is not None
    _row, record = junction_core.row_of(project, junction_id)
    return record.leg_map()

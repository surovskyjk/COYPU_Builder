"""A small station placed only by the shipped layout rules, for the tests that run a pack's checks on it
(T-304)."""

from __future__ import annotations

import math
from typing import Any

from coypu_server.inproc import InProcessSession

E0, N0 = -740000.0, -1040000.0
BEND_M = 900.0
TURN = 0.2
STATION = (50.0, 640.0)
PLATFORM = (200.0, 300.0)
CROSSING = 750.0


def new_session(*packs: str) -> InProcessSession:
    """An empty project with the bundled `packs` active."""
    session = InProcessSession()
    session.new_project(crs="EPSG:5514", base_point=(E0, N0, 200.0))
    folders = {pack["name"]: pack["path"] for pack in session.call("catalogue.bundled_packs", {})["packs"]}
    for name in packs:
        session.call("catalogue.import_pack", {"path": folders[name], "activate": True})
    return session


def track(session: InProcessSession, name: str, mode: str, north: float, radius: float, kmh: float) -> str:
    """A straight of `BEND_M`, level to 820 m and climbing 8 per mille from there, then a left curve about one
    centre for every `north`, so that parallel tracks stay parallel."""
    corner = BEND_M - north * math.tan(TURN / 2.0)
    end = (corner + 400.0 * math.cos(TURN), north + 400.0 * math.sin(TURN))
    pis = [
        {"e": E0, "n": N0 + north},
        {"e": E0 + corner, "n": N0 + north, "radius": radius - north},
        {"e": E0 + end[0], "n": N0 + end[1]},
    ]
    vpis = [{"station": s, "height": h} for s, h in ((0.0, 200.0), (820.0, 200.0), (1250.0, 203.44))]
    made = session.call("design.create", {"name": name, "mode": mode, "pis": pis, "vpis": vpis})
    session.call("design.set_line_speed", {"design_id": made["design_id"], "line_speed_kmh": kmh})
    return made["design_id"]


def road(session: InProcessSession, e: float) -> str:
    pis = [{"e": E0 + e, "n": N0 - 200.0}, {"e": E0 + e, "n": N0 + 200.0}]
    vpis = [{"station": 0.0, "height": 200.0}, {"station": 400.0, "height": 200.0}]
    made = session.call("design.create", {"name": "Road", "mode": "road_service", "pis": pis, "vpis": vpis})
    return made["design_id"]


def place(
    session: InProcessSession, rule: str, tracks: list[tuple[str, float, float]], side: int, **more: Any
):
    """Run `rule` along `tracks`; its answer, which must name something placed."""
    ranges = [{"design": design, "s_from": a, "s_to": b} for design, a, b in tracks]
    spec = {"kind": "rule", "rule": rule, "inputs": {"tracks": ranges, "side": side, **more}}
    made = session.call("generator.create", {"kind": "rule", "ref": "", "spec": spec})
    assert made["created"] > 0, (rule, made["not_placed"])
    return made

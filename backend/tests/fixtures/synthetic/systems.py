"""Helpers of the systems-by-rule tests (T-197): the example rule packs made active, a rule generator made
over tracks, its objects by slot key, and independent measures of a wire and of the span rule that do not call
the engine.

Every design here is synthetic, in local metres moved to a base point; Kralupy comes from `placement.kralupy`.
"""

from __future__ import annotations

import math
from importlib import resources
from typing import Any

import numpy as np

from coypu_design.rules import load_pack
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames
from coypu_server import placement_views
from coypu_server.session import Session
from fixtures.synthetic.placement import ok

ORIGIN = (-740000.0, -1040000.0)


async def activate(session: Session, mode: str) -> dict[str, Any]:
    """Make the example pack of `mode` the active one; returns its `rules.list` entry."""
    packs = (await ok(session, "rules.list"))["packs"]
    pack = next(item for item in packs if item["source"] == "builtin" and mode in item["modes"])
    await ok(session, "rules.set_active", {"mode": mode, "hash": pack["hash"]})
    return pack


def rule_params(
    rule: str,
    tracks: list[tuple[str, float, float]],
    *,
    side: int = 1,
    road: str | None = None,
    parameters: dict[str, float] | None = None,
) -> dict[str, Any]:
    inputs: dict[str, Any] = {
        "tracks": [{"design": design, "s_from": s_from, "s_to": s_to} for design, s_from, s_to in tracks],
        "side": side,
    }
    if road is not None:
        inputs["road"] = road
    params: dict[str, Any] = {
        "kind": "rule",
        "ref": "",
        "spec": {"kind": "rule", "rule": rule, "inputs": inputs},
    }
    if parameters is not None:
        params["parameters"] = parameters
    return params


def objects(session: Session, generator_id: str) -> dict[str, dict[str, Any]]:
    """The generator's objects by slot key, as `object.list` sends them."""
    reply, _ = placement_views.handle_object_list(session, {"generator": generator_id})
    return {item["slot"]: item for item in reply["objects"]}


def by_role(found: dict[str, dict[str, Any]], role: str) -> list[dict[str, Any]]:
    """The objects of one role (`mast@...`), in the order of their k."""
    chosen = [item for key, item in found.items() if key.startswith(f"{role}@")]
    return sorted(chosen, key=lambda item: int(item["slot"].split(":")[1]))


def level_point(alignment: Alignment, s: float, y: float, z: float) -> np.ndarray:
    """Where a level LRS anchor stands: the track centre moved `y` across in plan, `z` up."""
    fr = frames(alignment, np.array([s]))
    heading = float(fr.heading[0])
    origin = fr.origin[0]
    return np.array([origin[0] - y * math.sin(heading), origin[1] + y * math.cos(heading), origin[2] + z])


def wire_ends(alignment: Alignment, wire: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    """A wire object's two ends, from its anchor and parameters: the anchor's level point, then `length`
    ahead in plan along the turned heading and `rise` up."""
    place = wire["placement"]
    start = level_point(alignment, place["s"], place["y"], place["z"])
    heading = float(frames(alignment, np.array([place["s"]])).heading[0]) + place["heading_offset"]
    length, rise = wire["parameters"]["length"], wire["parameters"]["rise"]
    end = start + np.array([length * math.cos(heading), length * math.sin(heading), rise])
    return start, end


def max_curvature(alignment: Alignment, a: float, b: float) -> float:
    """The largest |κ| over `[a, b]`, from the kernel's curvature at the window's ends and at every element
    boundary inside it (a chain whose curvature is continuous and monotone along each element)."""
    bounds = np.asarray(alignment.horizontal.stations, dtype=np.float64)
    inside = bounds[(bounds > a) & (bounds < b)]
    points = np.concatenate([[a, b], inside])
    return float(np.max(np.abs(alignment.horizontal.curvature(points))))


def remarch(alignment: Alignment, s_from: float, s_to: float, limits: dict[str, float]) -> list[float]:
    """The span march re-done independently: at each support the fixed point of `L = bound(L)` from the
    maximum span, to 1e-9 (bisected where the iteration swings), cut at the range's end, the last two spans
    split evenly when the last is short."""
    budget = limits["max_offset"] - limits["stagger"]
    end = alignment.station_end

    def bound(s: float, length: float) -> float:
        kappa = max_curvature(alignment, s, min(s + length, end))
        if kappa == 0.0:
            return limits["max_span"]
        return min(limits["max_span"], math.sqrt(8.0 * budget / kappa))

    stations = [s_from]
    s = s_from
    while True:
        length = limits["max_span"]
        for _ in range(64):
            following = bound(s, length)
            if abs(following - length) <= 1e-9:
                length = min(length, following)
                break
            length = following
        else:  # it swings about a jump of the window's curvature: the largest span within its bound, bisected
            low, high = bound(s, limits["max_span"]), limits["max_span"]
            while high - low > 1e-9:
                middle = 0.5 * (low + high)
                low, high = (middle, high) if middle <= bound(s, middle) else (low, middle)
            length = low
        if s + length >= s_to:
            stations.append(s_to)
            break
        s += length
        stations.append(s)
    if len(stations) >= 3 and stations[-1] - stations[-2] < limits["min_span"]:
        total = s_to - stations[-3]
        stations[-2] = stations[-3] + 0.5 * total
    return stations


def pack_limits(pack_text: str) -> dict[str, float]:
    """The catenary group of a pack, by short name."""
    pack = load_pack(pack_text, source="pack")
    return {
        "stagger": pack.common["catenary.stagger_m"],
        "max_offset": pack.common["catenary.max_offset_m"],
        "max_span": pack.common["catenary.max_span_m"],
        "min_span": pack.common["catenary.min_span_m"],
    }


def example_pack_text(name: str) -> str:
    return (resources.files("coypu_design.rules") / "catalogue" / name).read_bytes().decode("utf-8")


async def design(
    session: Session,
    name: str,
    pis: list[tuple[float, float, float | None]],
    mode: str,
    height: float = 200.0,
) -> str:
    """A design from PIs in local metres (moved to `ORIGIN`), flat at `height`."""
    e0, n0 = ORIGIN
    length = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pis, pis[1:], strict=False))
    created = await ok(
        session,
        "design.create",
        {
            "name": name,
            "mode": mode,
            "pis": [{"e": e0 + e, "n": n0 + n, "radius": radius} for e, n, radius in pis],
            "vpis": [{"station": 0.0, "height": height}, {"station": 0.5 * length, "height": height}],
        },
    )
    return created["design_id"]


async def new_project() -> Session:
    session = Session(session_id="systems", expected_token=None, hello_received=True)
    e0, n0 = ORIGIN
    await ok(
        session,
        "project.new",
        {"crs": "EPSG:5514", "base_point": {"easting": e0, "northing": n0, "height": 200.0}},
    )
    return session

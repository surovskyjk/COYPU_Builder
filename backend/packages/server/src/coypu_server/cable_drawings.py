"""What the drawings read of the cables (T-282, contracts 5 and 6): the lines of the plan, the parts a section
cuts and the network of the wiring scheme, as the values of `coypu_drafting.view`. The rows are read on the
event loop; the routes are laid out on the composer's worker thread, when a view first asks for them."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial

import numpy as np

from coypu_design.cables.cable import SYSTEMS
from coypu_drafting.view import PlanCable
from coypu_drafting.wiring_layout import WiringFeed, WiringNetwork, WiringNode
from coypu_server.cable_scene import CableNetwork
from coypu_server.cable_views import section_cables


def plan_cables(network: CableNetwork) -> tuple[PlanCable, ...]:
    """The lines of every route: one for each system over the chainages its cables take, or the route's own
    when it holds no cable."""
    facts = network.facts()
    found = []
    for row, record in network.rows:
        path = network.paths[row.id]
        if path.length <= 0.0:
            continue
        own = [fact for fact in facts if fact.cable.route_id == row.id]
        spans: list[tuple[str, float, float, int]] = []
        for system in SYSTEMS:
            runs = [sorted((f.run.start, f.run.end)) for f in own if f.cable.system == system]
            runs = [run for run in runs if run[1] > run[0]]
            if runs:
                spans.append((system, min(r[0] for r in runs), max(r[1] for r in runs), _most(runs)))
        for system, start, end, count in spans or [("", 0.0, path.length, 0)]:
            line = path.between(start, end)
            steps = np.linalg.norm(np.diff(line, axis=0), axis=1)
            chainage = start + np.concatenate([[0.0], np.cumsum(steps)])
            found.append(
                PlanCable(
                    route_id=row.id,
                    lineage=row.lineage,
                    name=record.name,
                    status=row.status or "new",
                    stage=row.stage_id,
                    system=system,
                    line=line[:, :2],
                    chainage=chainage,
                    count=count,
                )
            )
    return tuple(found)


def _most(runs: list[list[float]]) -> int:
    """The most runs that lie side by side anywhere."""
    events = sorted([(run[0], 1) for run in runs] + [(run[1], -1) for run in runs])
    level = most = 0
    for _at, step in events:
        level += step
        most = max(most, level)
    return most


def wiring_of(network: CableNetwork) -> WiringNetwork | None:
    """The cabinets, consumers and cables of the variant; None without a cable."""
    facts = network.facts()
    if not facts:
        return None
    ends = {end for fact in facts for end in (fact.cable.from_id, fact.cable.to_id)}
    nodes = tuple(
        WiringNode(item.id, item.title, item.role, item.station, item.alignment_id)
        for item in network.objects.values()
        if item.id in ends
    )
    feeds = tuple(
        WiringFeed(
            id=fact.id,
            name=fact.cable.name,
            system=fact.cable.system,
            from_id=fact.cable.from_id,
            to_id=fact.cable.to_id,
            type=fact.cable.type,
            cores=fact.cable.cores,
            length_m=fact.run.length_m,
        )
        for fact in facts
    )
    return WiringNetwork(nodes, feeds, SYSTEMS)


SectionCables = Callable[[float], tuple[tuple[str, str, np.ndarray], ...]]


def section_of(network: CableNetwork | None, alignment_id: str) -> SectionCables | None:
    """The cables a section of a design draws, by station (`SectionTrack.cables`)."""
    if network is None or not network.rows or alignment_id not in network.alignments:
        return None
    return partial(_section_parts, network, alignment_id)


def _section_parts(
    network: CableNetwork, alignment_id: str, station: float
) -> tuple[tuple[str, str, np.ndarray], ...]:
    return tuple(
        (part.part, part.system, np.asarray(part.polygon, dtype=np.float64))
        for part in section_cables(network, alignment_id, station)
    )

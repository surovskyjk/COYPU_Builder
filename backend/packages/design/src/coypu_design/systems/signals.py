"""Signals by rule (T-197 contract item 6, Part B): a `signal_post` before the toe of each facing route of the
derived network's turnouts (T-187), `approach_distance_m` back from the toe along its track.

**Which routes.** Points face a train that enters a turnout at its toe. A `turnout` node of the derived
network lists its routes from the toe (`toe -> main far side`, `toe -> leg`; a symmetrical turnout
`toe -> each leg`), so every route of a turnout node enters it facing the points. The routes that enter by one
toe in one direction share one signal, which shows the way for each of them: a turnout has one, and a
crossover's or a scissors' turnouts one each (T-297). A diamond (`crossing`) has no points, and a slip's
routes are not listed by their facing direction, so neither is signalled; a buffer stop or a connection is no
junction to signal.

**Which turnouts.** A route is signalled when its toe lies on one of the spec's track ranges: its design is a
range's design and its station lies in `[s_from, s_to]`. The ranges pick the turnouts; the signal itself may
fall outside the range, on the same design.

**Where.** The route enters the node by a link end, `(link, "start" | "end")`; that link runs on the toe's
design, and the train runs along it towards the node, in the direction `σ` (+1 towards increasing stations).
The signal stands at `s_toe − σ·approach_distance_m`, measured along the design, never as a chord. It stands
on the rule's side of the track as the approaching driver sees it, `offset` across (`y = σ·side·offset`), and
is turned by π when the train runs towards decreasing stations, so its local +x points along the travel. A
signal that would fall before its design's start (or past its end, against the stations) is not placed:
`rule.signal_before_start {design, station, start, end}`. It is never moved onto another design.

Slot key: `signal@<node>:<k>`, `k` the index of the first of those routes in the node's, so it survives a
re-solve that keeps the node's id (T-187 derives node ids from the junction's id and role).

**Signal types (T-261).** A rule that names a `signal_type` (`main` or `shunting`) reads that type's approach
limit, `signals.<type>.approach_distance_m`, in place of `signals.approach_distance_m`, so a main signal and a
shunting signal stand at their own distances before the same toe. Each is its own rule and its own generator.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from coypu_design.systems import layout
from coypu_design.systems.engine import Context, NotPlaced, ObjectSpec, RuleRun, check_tracks, slot
from coypu_design.systems.layout import RuleError
from coypu_model.anchor import LrsAnchor
from coypu_model.network import JunctionKind, Link, Network, Node

ROLE: Final = "signal"
TOLERANCE_M: Final = 1e-9
BEFORE: Final = "before"
AFTER: Final = "after"


@dataclass(frozen=True)
class Approach:
    """Where a route enters its turnout: the toe's design and station, and the direction `σ` the train runs
    in towards the toe (+1 towards increasing stations)."""

    design: str
    s_toe: float
    sigma: int


def approach_of(node: Node, entry: tuple[str, str], links: Mapping[str, Link]) -> Approach | None:
    """The approach of a route that enters `node` by `entry`. When the toe has no link behind it (a turnout at
    its track's start), T-187 names the side as `(design, "before" | "after")`: the station is then read from
    the link that leaves the node on that design."""
    target, end = entry
    link = links.get(target)
    if link is not None:
        s_toe = link.s_end if end == "end" else link.s_start
        s_other = link.s_start if end == "end" else link.s_end
        return Approach(link.alignment_id, s_toe, 1 if s_toe >= s_other else -1)
    if end not in (BEFORE, AFTER):
        return None
    for other in links.values():
        if other.alignment_id != target:
            continue
        if other.start_node == node.id:
            return Approach(target, other.s_start, 1 if end == BEFORE else -1)
        if other.end_node == node.id:
            return Approach(target, other.s_end, 1 if end == BEFORE else -1)
    return None


def facing_routes(node: Node) -> tuple[tuple[tuple[str, str], tuple[str, str]], ...]:
    """The routes of `node` that enter it facing the points: every route of a turnout, none of anything
    else."""
    junction = node.junction
    if junction is None or junction.kind is not JunctionKind.TURNOUT:
        return ()
    routes = junction.properties.get("routes", ())
    return tuple(routes)  # type: ignore[arg-type]


def _on_range(context: Context, approach: Approach) -> bool:
    return any(
        track.design == approach.design
        and track.s_from - TOLERANCE_M <= approach.s_toe <= track.s_to + TOLERANCE_M
        for track in context.inputs.spec.tracks
    )


def station_of(approach: Approach, distance: float) -> float:
    """The signal's station: `distance` back from the toe along the track, against the travel."""
    return approach.s_toe - approach.sigma * distance


def run(context: Context) -> RuleRun:
    check_tracks(context)
    network = context.inputs.network
    if not isinstance(network, Network):
        raise RuleError(layout.INPUTS, "the signals rule reads the derived network of its mode, and has none")
    spec = context.inputs.spec
    distance = context.limits[layout.approach_limit(context.rule)]
    offset = context.parameters["offset"]
    ref = context.rule.places[ROLE]
    links = {link.id: link for link in network.links}
    slots: dict[str, ObjectSpec] = {}
    not_placed: list[NotPlaced] = []
    served: set[tuple[str, float, int]] = set()  # the toes and directions that have their signal
    for node in sorted(network.nodes, key=lambda item: item.id):
        for k, route in enumerate(facing_routes(node)):
            approach = approach_of(node, route[0], links)
            if approach is None or not _on_range(context, approach):
                continue
            toe = (approach.design, round(approach.s_toe, 6), approach.sigma)
            if toe in served:
                continue
            served.add(toe)
            key = slot("signal", node.id, k)
            alignment = context.alignment(approach.design)
            station = station_of(approach, distance)
            start, end = alignment.station_start, alignment.station_end
            if not start - TOLERANCE_M <= station <= end + TOLERANCE_M:
                not_placed.append(
                    NotPlaced(
                        key,
                        layout.SIGNAL_BEFORE_START,
                        f"the signal of route {k} at '{node.id}' would stand at {station:.3f} m, before the "
                        f"start of its track '{approach.design}', which runs from {start:.3f} to {end:.3f} m",
                        {"design": approach.design, "station": station, "start": start, "end": end},
                    )
                )
                continue
            station = min(max(station, start), end)
            turn = 0.0 if approach.sigma > 0 else math.pi
            anchor = LrsAnchor(approach.design, station, approach.sigma * spec.side * offset, 0.0, turn)
            slots[key] = ObjectSpec(ROLE, ref, anchor)
    return RuleRun(slots, not_placed)

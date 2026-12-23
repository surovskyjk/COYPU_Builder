"""A cable in its route (T-282, contracts 2 and 3): its system, its range and its length, and the rule that
connects placed objects to a feeding cabinet."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Final

from coypu_design.cables.path import RoutePath

SYSTEMS: Final = (
    "power_mv",
    "power_lv",
    "traction_feeder",
    "return",
    "lighting",
    "heating",
    "earthing",
    "signalling",
    "telecom",
)
"""Every system, in the order cables lie side by side in a trench: power on one side, control on the other."""
CONTROL: Final = frozenset({"signalling", "telecom"})
"""The systems a power cable is kept away from (`checks`)."""
EACH: Final = "each"
LOOP: Final = "loop"
CONNECT_MODES: Final = (EACH, LOOP)


@dataclass(frozen=True)
class Cable:
    """A cable as its row holds it. `from_id` and `to_id` name placed objects, or are empty. `from_m` and
    `to_m` are chainages on the route that replace an end's own (None: the object's, or the route's end)."""

    name: str
    system: str
    route_id: str
    type: str = ""
    cores: int = 1
    from_id: str = ""
    to_id: str = ""
    from_m: float | None = None
    to_m: float | None = None
    slack_m: float = 0.0
    extra_pct: float = 0.0
    current_a: float = 0.0


@dataclass(frozen=True)
class CableRun:
    """Where a cable runs on its route: its two chainages and its length with its slack."""

    start: float
    end: float
    route_m: float
    length_m: float


def _end(path: RoutePath, chosen: float | None, at: tuple[float, float] | None, default: float) -> float:
    if chosen is not None:
        return min(max(float(chosen), 0.0), path.length)
    return default if at is None else path.nearest(*at)[0]


def run_of(
    cable: Cable, path: RoutePath, start: tuple[float, float] | None, end: tuple[float, float] | None
) -> CableRun:
    """The run of a cable whose ends stand at the plan points `start` and `end` (None: no object). Its length
    is the route's between its two chainages, plus the slack at each end, plus `extra_pct` percent of both."""
    lo = _end(path, cable.from_m, start, 0.0)
    hi = _end(path, cable.to_m, end, path.length)
    route_m = abs(hi - lo)
    return CableRun(lo, hi, route_m, (route_m + 2.0 * cable.slack_m) * (1.0 + cable.extra_pct / 100.0))


@dataclass(frozen=True)
class Consumer:
    id: str
    chainage: float


def connections(
    cabinet: str,
    consumers: Sequence[Consumer],
    held: Collection[tuple[str, str]],
    mode: str = EACH,
) -> tuple[tuple[str, str], ...]:
    """The cables that connect `consumers` to `cabinet` (contract 3), as pairs (from, to) in the order of the
    consumers' chainages, ties by id: one from the cabinet to each (`each`), or a loop from the cabinet
    through all of them and back (`loop`). A pair in `held`, in either direction, is left out, so the rule
    run again on the same objects makes nothing."""
    order = [c.id for c in sorted(consumers, key=lambda c: (c.chainage, c.id)) if c.id != cabinet]
    order = list(dict.fromkeys(order))
    if not order:
        return ()
    if mode == LOOP and len(order) > 1:
        ring = [cabinet, *order, cabinet]
        wanted = list(zip(ring[:-1], ring[1:], strict=True))
    else:
        wanted = [(cabinet, item) for item in order]
    known = {frozenset(pair) for pair in held}
    return tuple(pair for pair in wanted if frozenset(pair) not in known)

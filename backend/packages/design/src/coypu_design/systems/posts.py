"""Kilometre and hectometre posts by rule (T-261 contract item 4): a post at every round station of a track's
range, on the rule's side, with the station on its board.

**Where.** A kilometre post stands at every station that is a multiple of `kilometre_every` (1000 m unless the
rule or the generator sets it) within the range, ends included to 1e-6 m; a hectometre post at every other
multiple of `hectometre_every` (100 m by default), when the rule places hectometre posts. Stations are the
design's absolute stations. Each post stands `offset` from the track centre on the rule's side, anchored on
the track; on the left it faces along the track, on the right it is turned by π, so its local +y points away
from the track, as a platform's does.

**The board.** Each post carries its station in kilometres as its text (`ObjectSpec.text`): `3` for a
kilometre post at 3000 m and `3.1` for a hectometre post at 3100 m, with no trailing zero. A post takes the
parameter `station` (its station in metres) when its definition declares it.

Slot keys: `kilometre@<design>:<m>` and `hectometre@<design>:<m>`, `m` the post's station in whole metres, so
an edit that lengthens the track keeps every post before the change.
"""

from __future__ import annotations

import math
from typing import Final

from coypu_design.systems import layout
from coypu_design.systems.engine import LEFT, Context, ObjectSpec, RuleRun, check_tracks, slot
from coypu_design.systems.layout import RuleError
from coypu_model.anchor import LrsAnchor

KILOMETRE: Final = "kilometre"
HECTOMETRE: Final = "hectometre"
KILOMETRE_EVERY_M: Final = 1000.0
HECTOMETRE_EVERY_M: Final = 100.0
TOLERANCE_M: Final = 1e-6
MAX_POSTS: Final = 100_000


def board_text(station: float) -> str:
    """A post's board: its station in kilometres, to the metre, with no trailing zero (`3`, `3.1`, `3.25`)."""
    text = f"{station / 1000.0:.3f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def multiples(s_from: float, s_to: float, every: float) -> list[float]:
    """The multiples of `every` in `[s_from, s_to]`, ends included to 1e-6 m."""
    first = math.ceil((s_from - TOLERANCE_M) / every)
    last = math.floor((s_to + TOLERANCE_M) / every)
    if last - first + 1 > MAX_POSTS:
        raise RuleError(layout.INPUTS, f"a rule places at most {MAX_POSTS} posts", limit=MAX_POSTS)
    return [k * every for k in range(first, last + 1)]


def _every(context: Context, name: str, default: float) -> float:
    value = context.parameters.get(name, default)
    if not value > 0.0:
        raise RuleError(layout.PARAMETER, f"{name} must be positive", parameter=name)
    return value


def run(context: Context) -> RuleRun:
    check_tracks(context)
    spec = context.inputs.spec
    offset = context.parameters["offset"]
    km_every = _every(context, "kilometre_every", KILOMETRE_EVERY_M)
    hm_every = _every(context, "hectometre_every", HECTOMETRE_EVERY_M)
    turn = 0.0 if spec.side == LEFT else math.pi
    slots: dict[str, ObjectSpec] = {}
    places = context.rule.places
    for track in spec.tracks:
        kilometres = multiples(track.s_from, track.s_to, km_every)
        roles = [(KILOMETRE, kilometres)]
        if HECTOMETRE in places:
            held = {round(s, 6) for s in kilometres}
            every = multiples(track.s_from, track.s_to, hm_every)
            roles.append((HECTOMETRE, [s for s in every if round(s, 6) not in held]))
        for role, stations in roles:
            for station in stations:
                s = min(max(station, track.s_from), track.s_to)
                anchor = LrsAnchor(track.design, s, spec.side * offset, 0.0, turn)
                key = slot(role, track.design, round(station))
                parameters = context.passed(role, {"station": station})
                slots[key] = ObjectSpec(role, places[role], anchor, parameters, board_text(station))
    return RuleRun(slots)

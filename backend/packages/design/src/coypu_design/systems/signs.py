"""Signs by rule (T-287): speed boards and their warning boards from a design's speed profile, gradient boards
from its vertical profile, and station name boards at both ends of its platforms.

**Directions.** Every board but a station name stands once for each direction of travel `σ`, `up` along rising
stations (+1) and `down` against them (-1): on the rule's side of the track as that direction's driver sees it
(`y = σ·side·offset`), and turned by π for `down`, so its face, which looks towards its own -x (T-273), meets
the train. Its height is its item's own, from the top of rail.

**Speed boards.** The profile (`speeds.speed_profile`) is rounded down to `speed_step` (5 km/h unless set). A
section faster than both its neighbours and shorter than `shortest_section` takes the faster neighbour's
speed. A `speed` board stands at every station within the range where the speed changes, for each direction,
and shows the speed beyond it. Where the speed falls by at least `warning_drop` (any fall unless set) a
`warning` board stands `warning_distance` before it, measured along the track against the travel, with the
same speed. It may stand outside the range, on the same design; off the design it is not placed.

**Gradient boards.** A `gradient` board stands at every vertex of the vertical profile within the range where
the gradient changes, with the gradient beyond it in per mille, positive when it climbs in the direction of
travel, and the length to the next change, or to the design's end, in whole metres. With `gradient_from`, a
direction whose gradient beyond the vertex is less than that, up or down, gets no board there.

**Station names.** Each platform on a track of the range gets a `station_name` board at both ends: on the
platform, `name_inset` (0.5 m unless set) in from its back, the first facing the trains that come along rising
stations, the second those against them. It keeps off the pack's safe strip along the edge, and a platform too
narrow for that gets none (T-304). Its text is the spec's `station_name`, else the platform's own name.

**What a definition is passed.** The rule's `texts` name the text parameter each text goes to (`text`, and
`length_text` for a gradient's length, unless the file says otherwise). A definition that has a number
parameter named `speed` [m/s], `gradient` [a ratio, signed as above] or `length` [m] is passed it too.

Slot keys: `speed@<design>:<up|down>:<k>`, `warning@<design>:<up|down>:<k>` (`k` of the board it announces),
`gradient@<design>:<up|down>:<k>`, `k` along the rising stations of all the design's ranges, and
`station_name@<design>:<k>:<start|end>`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Final

from coypu_design.message_keys import MESSAGES
from coypu_design.systems import layout
from coypu_design.systems.engine import Context, NotPlaced, ObjectSpec, RuleRun, check_tracks, slot
from coypu_design.systems.free_space import foot_along, off_the_strip
from coypu_design.systems.layout import RuleError
from coypu_design.systems.speeds import SpeedSection, merged
from coypu_kernel.messages import render
from coypu_model.anchor import LrsAnchor

SPEED: Final = "speed"
WARNING: Final = "warning"
GRADIENT: Final = "gradient"
STATION_NAME: Final = "station_name"
DIRECTIONS: Final = (("up", 1), ("down", -1))
KMH: Final = 3.6
SPEED_STEP_KMH: Final = 5.0
NAME_INSET_M: Final = 0.5
TOLERANCE_M: Final = 1e-6
ROUNDING: Final = 1e-6
SAME_GRADE: Final = 1e-6
GRADE_ROUNDING: Final = 1e-9


def refuse(key: str, **args: str | int | float) -> RuleError:
    return RuleError(key, render(MESSAGES, key, args), **args)


def number_text(value: float) -> str:
    """A number as a sign shows it: to one decimal, with no trailing zero (`80`, `12.5`)."""
    text = f"{value:.1f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def gradient_text(grade: float, *, signed: bool = True) -> str:
    """A gradient in per mille to one decimal: `+12.5` for a climb, `-8` for a fall, or without the sign."""
    text = number_text(1000.0 * grade if signed else abs(1000.0 * grade))
    return f"+{text}" if signed and text != "0" and not text.startswith("-") else text


def rounded(
    sections: tuple[SpeedSection, ...], step_kmh: float, shortest_m: float = 0.0
) -> tuple[SpeedSection, ...]:
    """The profile rounded down to `step_kmh`, with each section shorter than `shortest_m` and faster than
    its neighbours lowered to the faster of them. A speed below one step is rounded down to whole km/h."""

    def down(kmh: float) -> float:
        found = math.floor(kmh / step_kmh + ROUNDING) * step_kmh
        return found if found > 0.0 else float(math.floor(kmh + ROUNDING))

    found = list(merged([replace(item, kmh=down(item.kmh)) for item in sections]))
    while True:
        peaks = [
            k
            for k in range(1, len(found) - 1)
            if found[k].s_to - found[k].s_from < shortest_m - TOLERANCE_M
            and found[k].kmh > max(found[k - 1].kmh, found[k + 1].kmh)
        ]
        if not peaks:
            return tuple(found)
        k = min(peaks, key=lambda index: found[index].s_to - found[index].s_from)
        found[k] = replace(found[k], kmh=max(found[k - 1].kmh, found[k + 1].kmh))
        found = list(merged(found))


@dataclass
class _Boards:
    """The boards of a run as they are placed."""

    context: Context
    slots: dict[str, ObjectSpec] = field(default_factory=dict)
    not_placed: list[NotPlaced] = field(default_factory=list)

    def wants(self, role: str) -> bool:
        roles = self.context.inputs.spec.roles
        return role in self.context.rule.places and (not roles or role in roles)

    def skip(self, key: str, reason: str, **args: str | int | float) -> None:
        self.not_placed.append(NotPlaced(key, reason, render(MESSAGES, reason, args), args))

    def place(
        self,
        key: str,
        role: str,
        anchor: LrsAnchor,
        texts: Mapping[str, str],
        numbers: Mapping[str, float],
    ) -> None:
        """One board: `texts` by their name in the rule's `texts`, `numbers` by the parameter's name."""
        alignment = self.context.alignment(anchor.alignment_id)
        start, end = alignment.station_start, alignment.station_end
        if not start - TOLERANCE_M <= anchor.s <= end + TOLERANCE_M:
            self.skip(
                key, layout.SIGN_OUTSIDE, design=anchor.alignment_id, station=anchor.s, start=start, end=end
            )
            return
        written: dict[str, float | str] = {}
        takes = self.context.inputs.role_texts.get(role)
        for name, text in texts.items():
            parameter = self.context.rule.texts[name].parameter
            if takes is not None and parameter not in takes:
                if name == "gradient_length":
                    continue  # a gradient board need not show the length
                raise refuse(layout.SIGN_PARAMETER, role=role, parameter=parameter)
            if takes is not None and len(text) > takes[parameter]:
                self.skip(key, layout.SIGN_TEXT, text=text, parameter=parameter, characters=takes[parameter])
                return
            written[parameter] = text
        for name, value in self.context.passed(role, numbers):
            if name not in (takes or {}):
                written.setdefault(name, value)
        station = min(max(anchor.s, start), end)
        self.slots[key] = ObjectSpec(
            role, self.context.rule.places[role], replace(anchor, s=station), tuple(sorted(written.items()))
        )

    def facing(self, design: str, station: float, sigma: int) -> LrsAnchor:
        """The anchor of a board beside the track for the trains of direction `sigma`."""
        across = sigma * self.context.inputs.spec.side * self.context.parameters["offset"]
        return LrsAnchor(design, station, across, 0.0, 0.0 if sigma > 0 else math.pi)

    def text_of(self, name: str, kmh: float) -> str:
        return number_text(kmh / self.context.rule.texts[name].divide)


def _ranges(context: Context) -> dict[str, list[tuple[float, float]]]:
    """Each design's ranges in station order: a place in two of them is one place."""
    found: dict[str, list[tuple[float, float]]] = {}
    for track in context.inputs.spec.tracks:
        found.setdefault(track.design, []).append((track.s_from, track.s_to))
    return {design: sorted(ranges) for design, ranges in found.items()}


def _within(station: float, ranges: list[tuple[float, float]]) -> bool:
    return any(a - TOLERANCE_M <= station <= b + TOLERANCE_M for a, b in ranges)


def _speeds(boards: _Boards, design: str, ranges: list[tuple[float, float]]) -> None:
    context = boards.context
    step = context.parameters.get("speed_step", SPEED_STEP_KMH / KMH) * KMH
    if not step > 0.0:
        raise RuleError(layout.PARAMETER, "speed_step must be positive", parameter="speed_step")
    profile = context.inputs.speeds.get(design, ())
    if not profile or any(math.isinf(item.kmh) for item in profile):
        raise refuse(layout.SIGN_NO_SPEED, design=design)
    drop = context.parameters.get("warning_drop", 0.0) * KMH
    distance = context.parameters["warning_distance"]
    sections = rounded(profile, step, context.parameters.get("shortest_section", 0.0))
    changes = [(a, b) for a, b in zip(sections, sections[1:], strict=False) if _within(b.s_from, ranges)]
    for k, (before, after) in enumerate(changes):
        for way, sigma in DIRECTIONS:
            old, new = (before.kmh, after.kmh) if sigma > 0 else (after.kmh, before.kmh)
            station = after.s_from
            numbers = {"speed": new / KMH}
            if boards.wants(SPEED):
                anchor = boards.facing(design, station, sigma)
                texts = {SPEED: boards.text_of(SPEED, new)}
                boards.place(slot(SPEED, design, way, k), SPEED, anchor, texts, numbers)
            if boards.wants(WARNING) and new < old and old - new >= drop - ROUNDING:
                anchor = boards.facing(design, station - sigma * distance, sigma)
                texts = {WARNING: boards.text_of(WARNING, new)}
                boards.place(slot(WARNING, design, way, k), WARNING, anchor, texts, numbers)


def _gradients(boards: _Boards, design: str, ranges: list[tuple[float, float]]) -> None:
    alignment = boards.context.alignment(design)
    stations, grades = alignment.vertical.pvi_stations, alignment.vertical.grades
    changes = [k for k in range(1, len(grades)) if abs(grades[k] - grades[k - 1]) > SAME_GRADE]
    edges = [alignment.station_start, *(float(stations[k]) for k in changes), alignment.station_end]
    signed = boards.context.rule.texts[GRADIENT].signed
    inside = [i for i, k in enumerate(changes) if _within(float(stations[k]), ranges)]
    least = boards.context.parameters.get("gradient_from", 0.0) - GRADE_ROUNDING
    for number, i in enumerate(inside):
        k = changes[i]
        for way, sigma in DIRECTIONS:
            grade = sigma * float(grades[k if sigma > 0 else k - 1])
            if abs(grade) < least:
                continue
            length = edges[i + 2] - edges[i + 1] if sigma > 0 else edges[i + 1] - edges[i]
            boards.place(
                slot(GRADIENT, design, way, number),
                GRADIENT,
                boards.facing(design, float(stations[k]), sigma),
                {GRADIENT: gradient_text(grade, signed=signed), "gradient_length": f"{length:.0f}"},
                {"gradient": grade, "length": length, "direction": 1.0 if grade >= 0.0 else -1.0},
            )


def _names(boards: _Boards, design: str, ranges: list[tuple[float, float]]) -> None:
    context = boards.context
    inset = context.parameters.get("name_inset", NAME_INSET_M)
    platforms = sorted(
        (item for item in context.inputs.spans if item.design == design),
        key=lambda item: (item.s_from, item.y_edge),
    )
    on = [item for item in platforms if any(item.s_from <= b and item.s_to >= a for a, b in ranges)]
    for k, item in enumerate(on):
        name = context.inputs.spec.station_name or item.name
        outward = 1.0 if item.y_back >= item.y_edge else -1.0
        across = item.y_back - outward * min(inset, abs(item.y_back - item.y_edge))
        place = off_the_strip(context, STATION_NAME, item.y_edge, item.y_back, across)
        shape = context.inputs.shapes.get(STATION_NAME)
        within = foot_along(context, STATION_NAME)
        ends = (("start", item.s_from + within, 0.0), ("end", item.s_to - within, math.pi))
        for end, station, turn in ends:
            key = slot(STATION_NAME, design, k, end)
            if not name:
                boards.skip(key, layout.SIGN_NO_NAME, design=design, station=station)
                continue
            if place is None:
                needed = context.inputs.beside.strip + shape.beside[3] - shape.beside[2]
                width = abs(item.y_back - item.y_edge)
                boards.not_placed.append(
                    NotPlaced(
                        key,
                        layout.PLATFORM_TOO_NARROW,
                        f"the platform is {width:.2f} m wide and the board needs {needed:.2f} m",
                        {"width": width, "needed": needed},
                    )
                )
                continue
            anchor = LrsAnchor(design, station, place, item.z, turn)
            boards.place(key, STATION_NAME, anchor, {STATION_NAME: name}, {"floor_level": 0.0})


def run(context: Context) -> RuleRun:
    check_tracks(context)
    boards = _Boards(context)
    for design, ranges in _ranges(context).items():
        if boards.wants(SPEED) or boards.wants(WARNING):
            _speeds(boards, design, ranges)
        if boards.wants(GRADIENT):
            _gradients(boards, design, ranges)
        if boards.wants(STATION_NAME):
            _names(boards, design, ranges)
    return RuleRun(boards.slots, boards.not_placed)

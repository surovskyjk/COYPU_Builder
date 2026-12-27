"""Whether what a layout rule reads beside its tracks changed since it ran (T-317, F482).

A run stamps its generator with a digest of each surrounding its rule reads (`GeneratorRecord.around`):

- `track`: the other tracks of the rule's mode within `NEAR_M` of its own, by their offset at every
  `STEP_M` of its ranges, for the rules that keep their objects clear of the next track;
- `platform`: the platforms beside its ranges, by their corners on its tracks, for the rules that keep off
  them;
- `structure`: the structures on its tracks, for a rule that avoids objects.

`outdated` names the digests that are not today's. The digests hold geometry only and no id, so a copied
variant's rules are as up to date as the first's. A row written before T-317 holds none and is never out of
date: nothing says what its run read. `rerun_outdated` runs every such rule of the active variant again in one
command.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import replace
from typing import Any, Final

import msgspec
import numpy as np

from coypu_design.systems import free_space, layout
from coypu_design.systems.engine import RuleSpec
from coypu_design.systems.layout import Layout
from coypu_document.design_tables import DesignRow
from coypu_document.placement_rows import GeneratorRecord
from coypu_document.recorder import RowKey
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import project_xy
from coypu_protocol import messages as wire
from coypu_server import placement_commands as placement
from coypu_server import rule_generators
from coypu_server.placement_scene import alignment_of
from coypu_server.session import ProjectState

TRACK, PLATFORM, STRUCTURE = "track", "platform", "structure"
NEAR_M: Final = free_space.FAR_M
STEP_M: Final = 5.0
ROUND: Final = 3
"""Decimals of the digests' offsets and stations: a millimetre."""


def reads(rule: Layout, spec: RuleSpec) -> tuple[str, ...]:
    """The surroundings a run of `rule` reads."""
    found = set()
    if rule.kind in free_space.WAYSIDE:
        found |= {TRACK, PLATFORM}
    if rule.kind == layout.CATENARY:
        found.add(PLATFORM)
    if spec.avoid:
        found |= {PLATFORM, STRUCTURE}
    return tuple(sorted(found))


def around(project: ProjectState, rule: Layout, spec: RuleSpec) -> tuple[tuple[str, str], ...]:
    """The digest of each surrounding the rule reads, as the project is now."""
    readers = {TRACK: _tracks, PLATFORM: _platforms, STRUCTURE: _structures}
    return tuple((name, _digest(readers[name](project, rule, spec))) for name in reads(rule, spec))


def _digest(value: Any) -> str:
    text = json.dumps(value, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(text.encode("ascii")).hexdigest()[:16]


def _round(value: float) -> float:
    return round(float(value), ROUND) + 0.0


def _variant_designs(project: ProjectState, spec: RuleSpec, mode: str | None = None) -> list[str]:
    """The designs beside the spec's: those of its variant (of `mode`, when given)."""
    entries = project.alignment_designs()
    variant = next((entries[design].variant_id for design in spec.designs() if design in entries), None)
    return [
        design
        for design, entry in entries.items()
        if entry.variant_id == variant and (mode is None or str(entry.design.mode) == mode)
    ]


def _tracks(project: ProjectState, rule: Layout, spec: RuleSpec) -> list[Any]:
    found = []
    others = [
        (design, alignment)
        for design in _variant_designs(project, spec, rule.mode)
        if (alignment := alignment_of(project, design)) is not None
    ]
    for index, track in enumerate(spec.tracks):
        own = alignment_of(project, track.design)
        if own is None:
            continue
        count = max(2, math.ceil((track.s_to - track.s_from) / STEP_M) + 1)
        points = own.horizontal.point(np.linspace(track.s_from, track.s_to, count))
        for design, alignment in others:
            if design != track.design:
                near = _near(alignment, points)
                if near:
                    found.append([index, near])
    return sorted(found)


def _near(alignment: Alignment, points: np.ndarray) -> list[list[float]]:
    """The points within `NEAR_M` of the axis, each with its number and its offset from it."""
    h = alignment.horizontal
    ends = np.append(np.arange(alignment.station_start, alignment.station_end, 25.0), alignment.station_end)
    line = h.point(ends)
    low, high = line.min(axis=0) - NEAR_M - 25.0, line.max(axis=0) + NEAR_M + 25.0
    rows = np.nonzero(((points > low) & (points < high)).all(axis=1))[0]
    if len(rows) == 0:
        return []
    s, y = project_xy(alignment, points[rows])
    inside = (s > alignment.station_start) & (s < alignment.station_end) & (np.abs(y) <= NEAR_M)
    return [[int(row), _round(value)] for row, value in zip(rows[inside], y[inside], strict=True)]


def _platforms(project: ProjectState, rule: Layout, spec: RuleSpec) -> list[Any]:
    found = []
    for item in rule_generators.platform_spans(project, _variant_designs(project, spec)):
        alignment = alignment_of(project, item.design)
        if alignment is None:
            continue
        stations = np.clip(
            [item.s_from, item.s_from, item.s_to, item.s_to], alignment.station_start, alignment.station_end
        )
        heading = alignment.horizontal.heading(stations)
        across = np.array([item.y_edge, item.y_back] * 2)
        left = np.column_stack([-np.sin(heading), np.cos(heading)])
        corners = alignment.horizontal.point(stations) + across[:, None] * left
        for index, track in enumerate(spec.tracks):
            own = alignment_of(project, track.design)
            if own is None:
                continue
            s, y = project_xy(own, corners)
            if s.min() < track.s_to and s.max() > track.s_from and np.abs(y).min() <= NEAR_M:
                found.append([index, [[_round(a), _round(b)] for a, b in zip(s, y, strict=True)]])
    return sorted(found)


def _structures(project: ProjectState, rule: Layout, spec: RuleSpec) -> list[Any]:
    designs = spec.designs()
    return sorted(
        [designs.index(item.design), *map(_round, (item.s_from, item.s_to, item.y_from, item.y_to))]
        for item in rule_generators.structure_obstacles(project, designs)
    )


def _rule_of(project: ProjectState, record: GeneratorRecord) -> Layout | None:
    held = project.definitions.get(record.ref)
    if held is None or held.kind != rule_generators.DEFINITION_KIND or not isinstance(record.spec, RuleSpec):
        return None
    return rule_generators.parsed(held)


def stamped(project: ProjectState, record: GeneratorRecord) -> GeneratorRecord:
    """The record of a rule that has just run, with the surroundings it read."""
    rule = _rule_of(project, record)
    if rule is None:
        return record
    assert isinstance(record.spec, RuleSpec)
    return replace(record, around=around(project, rule, record.spec))


def outdated(project: ProjectState, row: DesignRow, record: GeneratorRecord) -> tuple[str, ...]:
    """What changed beside the rule's tracks since it ran, sorted; empty when nothing the rule reads did."""
    if not record.around:
        return ()
    held = project.rule_outdated.get(row.id)
    key = (project.revision, row.data)
    if held is not None and held[0] == key:
        return held[1]
    rule = _rule_of(project, record)
    assert isinstance(record.spec, RuleSpec)
    now = {} if rule is None else dict(around(project, rule, record.spec))
    found = tuple(name for name, digest in record.around if name in now and now[name] != digest)
    project.rule_outdated[row.id] = (key, found)
    return found


def rerun_outdated(project: ProjectState) -> tuple[dict[str, Any], frozenset[RowKey]]:
    """`generator.rerun_outdated`: each rule of the active variant that is out of date runs again, the ones
    that read the platforms last. A rule that refuses keeps its objects and says why."""
    ran: list[wire.GeneratorRerunItemDTO] = []
    keys: set[RowKey] = set()
    variant = project.active_variant_id()
    for row, record in rule_generators._rule_generators(project):
        reasons = outdated(project, row, record) if row.variant_id == variant else ()
        if not reasons:
            continue
        before = {item.slot: held.data for held, item in placement.outputs_of(project, row.id)}
        keys |= rule_generators.rerun(project, row, record)
        after = {item.slot: held.data for held, item in placement.outputs_of(project, row.id)}
        now = placement.generator_row(project, row.id)[1]
        # a run stamps the row anew, so the digests that were out of date stay only where the rule refused
        refusal = next((flag for flag in now.flags if flag.startswith("rule.")), "rule.refused")
        refused = "" if now.around != record.around else refusal
        ran.append(
            wire.GeneratorRerunItemDTO(
                generator_id=row.id,
                name=record.name,
                reasons=reasons,
                created=len(after.keys() - before.keys()),
                updated=sum(1 for slot in after.keys() & before.keys() if after[slot] != before[slot]),
                deleted=len(before.keys() - after.keys()),
                refused=refused,
            )
        )
    reply = wire.GeneratorRerunResult(revision=project.revision, ran=tuple(ran))
    return msgspec.to_builtins(reply), frozenset(keys)

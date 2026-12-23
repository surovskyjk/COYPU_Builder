"""Junctions follow the designs they sit on (T-187, ADR 0020 §3): the legs a solve writes, the regeneration
every design command runs in its own history entry, the locks of generated legs and the designs that continue
from a leg's end.

**Legs.** A junction's legs are alignment designs of its variant, each holding `generated {junction, role}`. A
solve writes them by leg key: a kept key keeps its design id and is rewritten only when its design changed, a
new key makes a new design, and a key the solve no longer gives drops its design.

**Regeneration.** A command that changes designs calls `propagate` with their spans once it has stored them.
The junctions on a changed design are solved again at their placement mapped through its span (`remap`); a
success rewrites the legs and keeps the junction `ok`, a failure keeps the last good legs and flags the
junction with the solver's key. A changed leg moves the designs that continue from it, and a changed leg or
continuation regenerates the tracks derived from it (T-178); the junctions on those follow in turn. The order
is topological over a static graph (designs to the junctions on them, junctions to their legs, legs to their
continuations, designs to the tracks derived from them); a cycle refuses the command with `junction.cycle`.

**Locks.** A generated leg is the junction's: every edit of it, and its deletion, is refused with
`design.locked_by_junction`, naming the junction. A new design may continue from a leg's end
(`design.create {continues}`), with its first PI on that end within 1 mm.

**Continuations.** When a leg changes, each design continuing from it is moved rigidly with the leg's end: its
first two PIs are carried by the end's translation and the rotation of its heading, its first VPI by the
end's rise, the rest stay. A continuation that can no longer be built there, or that no longer starts at the
leg's end, keeps its design and is flagged `design.continues_not_anchored`.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace

import numpy as np

from coypu_design.alignment.alignment_design import (
    AlignmentDesign,
    EditSpan,
    Infeasible,
    LockedEdit,
    evaluate_full,
)
from coypu_design.junctions import JunctionInfeasible, leg_keys, remap
from coypu_document import coypub, junction_rows
from coypu_document.coypub import StoredDesign
from coypu_document.design_codec import Continues, Generated, RegionRecord
from coypu_document.design_tables import DesignRow, status_after_edit
from coypu_document.junction_rows import FLAGGED, JUNCTION_KIND, OK, JunctionRecord
from coypu_document.recorder import ENTITY, RowKey
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.ids import new_id
from coypu_protocol import messages as wire
from coypu_server import (
    design_commands,
    junction_core,
    junction_messages,
    placement_commands,
    structure_commands,
)
from coypu_server.commands import SpanChange
from coypu_server.design_cache import evaluation_of
from coypu_server.junction_core import Solved
from coypu_server.session import DesignEntry, ProjectState

ANCHOR_TOLERANCE_M = 1e-3
"""How far a continuation's first PI may lie from its leg's end."""
NOT_ANCHORED = "design.continues_not_anchored"


@dataclass
class Applied:
    """What a junction write or a propagation changed: the row groups, the spans of the designs it moved,
    and the warnings to report."""

    keys: set[RowKey] = field(default_factory=set)
    spans: list[SpanChange] = field(default_factory=list)
    warnings: list[wire.MessageRef] = field(default_factory=list)

    def add(self, other: Applied) -> None:
        self.keys |= other.keys
        self.spans.extend(other.spans)
        self.warnings.extend(other.warnings)


# --- locks ------------------------------------------------------------------------------------------------


def refuse_locked(entry: DesignEntry) -> None:
    """A generated leg is its junction's: it is not edited or deleted on its own."""
    if entry.generated is not None:
        raise junction_core.refused("design.locked_by_junction", (entry.generated.junction, entry.row.id))


# --- legs -------------------------------------------------------------------------------------------------


def _end_pose(alignment: Alignment, end: str) -> tuple[np.ndarray, float]:
    h = alignment.horizontal
    station = h.station_start if end == "start" else h.station_end
    return h.point(station)[0].astype(np.float64), float(h.heading(station)[0])


def _span(design_id: str, before: Alignment | None, after: Alignment) -> SpanChange:
    """The whole design as one span: a regenerated leg or a moved continuation is remapped over its length."""
    start = after.station_start if before is None else before.station_start
    end = after.station_end if before is None else before.station_end
    return SpanChange(
        design_id, (start, end), (after.station_start, after.station_end), after.station_end - end
    )


def _regions_after(entry: DesignEntry, span: SpanChange, after: Alignment) -> tuple[RegionRecord, ...]:
    """A leg's or a continuation's section regions moved through its span, as `design.edit` moves a design's
    (T-179)."""
    return design_commands.follow_regions(entry.section_regions, span, after.station_start, after.station_end)


def _stations_after(
    entry: DesignEntry, span: SpanChange, after: Alignment
) -> tuple[tuple[float, float], ...]:
    """A leg's or a continuation's station ranges moved the same way (T-285)."""
    return design_commands.follow_ranges(entry.station_ranges, span, after.station_start, after.station_end)


def drop_design(project: ProjectState, design_id: str) -> set[RowKey]:
    """A leg removed with its junction or by a new solve: the objects and the structures on it are kept and
    flagged, as `design.delete` keeps them (T-191, T-195)."""
    project.design.pop(design_id, None)
    project.decoded_designs.pop(design_id, None)
    project.evaluations.drop(design_id)
    keys = {(ENTITY, design_id)} | placement_commands.detach_design(project, design_id)
    return keys | structure_commands.detach_design(project, design_id)


def write_legs(
    project: ProjectState, junction_id: str, old_legs: Mapping[str, str], solved: Solved, variant_id: str
) -> tuple[tuple[tuple[str, str], ...], Applied, dict[str, tuple[Alignment, Alignment]]]:
    """Store a solve's legs (module docstring). Returns the legs by key, what changed, and the alignments
    before and after of each leg that was rewritten."""
    applied = Applied()
    moved: dict[str, tuple[Alignment, Alignment]] = {}
    legs: list[tuple[str, str]] = []
    for key, leg in zip(leg_keys(solved.solution.legs), solved.solution.legs, strict=True):
        leg_id = old_legs.get(key)
        entry = None if leg_id is None else project.design_entry(leg_id)
        if entry is None or entry.generated is None:
            leg_id = str(new_id())
            design = replace(leg.design, id=leg_id)
            stored = StoredDesign(
                design=design,
                variant_id=variant_id,
                lineage=str(new_id()),
                status="new",
                generated=Generated(junction_id, key),
            )
            design_commands._store(project, coypub.alignment_design_row(leg_id, stored), stored)
            applied.keys.add((ENTITY, leg_id))
        else:
            assert leg_id is not None
            design = replace(leg.design, id=leg_id)
            if design != entry.design:
                before = junction_core.evaluation(project, entry).alignment
                status = status_after_edit(entry.status) or entry.status
                after = evaluation_of(project.evaluations, leg_id, design).alignment
                span = _span(leg_id, before, after)
                regions = _regions_after(entry, span, after)
                stations = _stations_after(entry, span, after)
                design_commands.store_entry(
                    project, entry, design, status, regions=regions, station_ranges=stations
                )
                applied.keys.add((ENTITY, leg_id))
                applied.spans.append(span)
                moved[leg_id] = (before, after)
        legs.append((key, leg_id))
    kept = {leg_id for _key, leg_id in legs}
    for _key, leg_id in sorted(old_legs.items()):
        if leg_id not in kept and project.design_entry(leg_id) is not None:
            applied.keys |= detach_continuations(project, leg_id, applied)
            applied.keys |= drop_design(project, leg_id)
    return tuple(sorted(legs)), applied, moved


def record_of_solve(
    family_hash: str, turnout_hash: str | None, junction_id: str, solved: Solved, legs
) -> JunctionRecord:
    solution = solved.solution
    return JunctionRecord(
        family_hash=family_hash,
        placement=solved.placement,
        status=OK,
        reason=None,
        legs=legs,
        node_ids=tuple(f"{junction_id}/{node.role}" for node in solution.nodes),
        extent=tuple((track, float(lo), float(hi)) for track, lo, hi in junction_core.design_extent(solved)),
        turnout_hash=turnout_hash,
    )


def put_junction(project: ProjectState, row: DesignRow, record: JunctionRecord) -> set[RowKey]:
    data = junction_rows.junction_text(record)
    if row.data == data and project.design.get(row.id) == row:
        return set()
    project.design[row.id] = replace(row, data=data)
    return {(ENTITY, row.id)}


def new_junction_row(project: ProjectState) -> DesignRow:
    return DesignRow(
        id=str(new_id()),
        kind=JUNCTION_KIND,
        parent=None,
        data="",
        variant_id=project.active_variant_id(),
        lineage=str(new_id()),
        status="new",
    )


def write_solved(
    project: ProjectState, row: DesignRow, record: JunctionRecord | None, solved: Solved
) -> tuple[JunctionRecord, Applied, dict[str, tuple[Alignment, Alignment]]]:
    """A junction row written from a successful solve, with its legs."""
    old_legs = {} if record is None else record.leg_map()
    legs, applied, moved = write_legs(project, row.id, old_legs, solved, row.variant_id)
    turnout = None if solved.turnout is None else solved.turnout.sha256
    new_record = record_of_solve(solved.family.sha256, turnout, row.id, solved, legs)
    applied.keys |= put_junction(project, row, new_record)
    applied.warnings.extend(
        junction_messages.message_ref(key, values) for key, values in solved.solution.warnings
    )
    return new_record, applied, moved


def flag(project: ProjectState, row: DesignRow, record: JunctionRecord, key: str, values: tuple) -> Applied:
    """The junction kept with its last good legs, flagged with the key of why it could not be solved."""
    flagged = replace(record, status=FLAGGED, reason=(key, tuple(values)))
    applied = Applied(keys=put_junction(project, row, flagged))
    applied.warnings.append(junction_messages.message_ref(key, values))
    return applied


# --- continuations ----------------------------------------------------------------------------------------


def continuations_of(project: ProjectState, leg_id: str) -> list[DesignEntry]:
    found = [
        entry
        for entry in project.alignment_designs().values()
        if entry.continues is not None and entry.continues.leg == leg_id
    ]
    return sorted(found, key=lambda entry: entry.row.id)


def detach_continuations(project: ProjectState, leg_id: str, applied: Applied) -> set[RowKey]:
    """The designs continuing from a leg that goes: kept as they are, without their `continues` record."""
    keys: set[RowKey] = set()
    for entry in continuations_of(project, leg_id):
        design_commands.store_entry(project, entry, entry.design, entry.status, continues=None)
        keys.add((ENTITY, entry.row.id))
        applied.warnings.append(
            junction_messages.message_ref("junction.continuation_detached", (entry.row.id,))
        )
    return keys


def continues_of(project: ProjectState, design: AlignmentDesign, dto: wire.ContinuesDTO) -> Continues:
    """The `continues` record of a new design: refused unless it names a leg of the active variant and the
    design's first PI is on that leg's end within 1 mm."""
    entry = project.design_entry(dto.leg)
    if entry is None or entry.generated is None or entry.variant_id != project.active_variant_id():
        raise junction_core.refused("design.continues_unknown_leg", (dto.leg,))
    if dto.end not in ("start", "end"):
        raise junction_core.refused("design.continues_unknown_leg", (dto.leg,))
    continues = Continues(dto.leg, dto.end)
    distance = anchor_distance(project, design, continues)
    if not distance <= ANCHOR_TOLERANCE_M:
        raise junction_core.refused("design.continues_not_at_leg_end", (dto.leg, distance))
    return continues


def track_deleted(project: ProjectState, design_id: str) -> set[RowKey]:
    """The junctions on a design that is deleted: kept with their last good legs, flagged
    `junction.track_missing`, so an undo finds them as they were."""
    keys: set[RowKey] = set()
    for _junction_id, (row, record) in junction_core.rows(project).items():
        if design_id in record.tracks():
            keys |= flag(project, row, record, "junction.track_missing", (design_id,)).keys
    return keys


def anchor_distance(project: ProjectState, design: AlignmentDesign, continues: Continues) -> float:
    """How far `design`'s first PI lies from the leg end it continues from; inf when that is not a leg."""
    entry = project.design_entry(continues.leg)
    if entry is None or entry.generated is None or continues.end not in ("start", "end"):
        return math.inf
    point, _heading = _end_pose(junction_core.evaluation(project, entry).alignment, continues.end)
    first = design.pis[0]
    return float(math.hypot(first.e - point[0], first.n - point[1]))


def _end_height(alignment: Alignment, end: str) -> float:
    station = alignment.station_start if end == "start" else alignment.station_end
    return float(alignment.vertical.elevation(station)[0])


def _carried(design: AlignmentDesign, before: Alignment, after: Alignment, end: str) -> AlignmentDesign:
    p0, h0 = _end_pose(before, end)
    p1, h1 = _end_pose(after, end)
    turn = h1 - h0
    c, s = math.cos(turn), math.sin(turn)

    def moved(e: float, n: float) -> tuple[float, float]:
        de, dn = e - p0[0], n - p0[1]
        return float(p1[0] + c * de - s * dn), float(p1[1] + s * de + c * dn)

    pis = list(design.pis)
    for index in range(min(2, len(pis))):
        e, n = moved(pis[index].e, pis[index].n)
        pis[index] = replace(pis[index], e=e, n=n)
    if len(pis) > 0:
        e, n = float(p1[0]), float(p1[1])
        pis[0] = replace(pis[0], e=e, n=n)
    vpis = list(design.vpis)
    if vpis:
        rise = _end_height(after, end) - _end_height(before, end)
        vpis[0] = replace(vpis[0], height=vpis[0].height + rise)
    return replace(design, pis=tuple(pis), vpis=tuple(vpis))


def _starts_at(design: AlignmentDesign, point: np.ndarray) -> bool:
    return bool(design.pis) and math.hypot(design.pis[0].e - point[0], design.pis[0].n - point[1]) <= (
        ANCHOR_TOLERANCE_M
    )


def carry_continuation(
    project: ProjectState, entry: DesignEntry, before: Alignment, after: Alignment
) -> tuple[Applied, Alignment | None]:
    """A continuation moved with its leg's end; flagged when it cannot be built there."""
    assert entry.continues is not None
    applied = Applied()
    design = _carried(entry.design, before, after, entry.continues.end)
    status = status_after_edit(entry.status) or entry.status
    try:
        if not _starts_at(design, _end_pose(after, entry.continues.end)[0]):
            raise ValueError("the carried design does not start at the leg end")
        evaluation = evaluate_full(design)
    except (Infeasible, LockedEdit, IndexError, ValueError):
        flagged = replace(entry.continues, flag=NOT_ANCHORED)
        if flagged != entry.continues:
            design_commands.store_entry(project, entry, entry.design, entry.status, continues=flagged)
            applied.keys.add((ENTITY, entry.row.id))
        applied.warnings.append(junction_messages.message_ref(NOT_ANCHORED, (entry.continues.leg,)))
        return applied, None
    old = junction_core.evaluation(project, entry).alignment
    continues = replace(entry.continues, flag=None)
    span = _span(entry.row.id, old, evaluation.alignment)
    regions = _regions_after(entry, span, evaluation.alignment)
    key = design_commands.store_entry(
        project,
        entry,
        design,
        status,
        continues=continues,
        regions=regions,
        station_ranges=_stations_after(entry, span, evaluation.alignment),
    )
    project.evaluations.put(entry.row.id, key, evaluation)
    applied.keys.add((ENTITY, entry.row.id))
    applied.spans.append(span)
    return applied, evaluation.alignment


# --- propagation ------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Graph:
    junctions: dict[str, tuple[DesignRow, JunctionRecord]]
    successors: dict[str, tuple[str, ...]]  # "d:<design>" or "j:<junction>" -> its successors


def _graph(project: ProjectState, extra: Mapping[str, tuple[DesignRow, JunctionRecord]] = {}) -> _Graph:
    junctions = dict(junction_core.rows(project))
    junctions.update(extra)
    successors: dict[str, set[str]] = {}
    for junction_id, (_row, record) in junctions.items():
        for track in record.tracks():
            successors.setdefault(f"d:{track}", set()).add(f"j:{junction_id}")
        successors.setdefault(f"j:{junction_id}", set()).update(f"d:{leg}" for _key, leg in record.legs)
    variant = project.active_variant_id()
    designs = {k: v for k, v in project.alignment_designs().items() if v.variant_id == variant}
    for design_id, entry in designs.items():
        if entry.continues is not None:
            successors.setdefault(f"d:{entry.continues.leg}", set()).add(f"d:{design_id}")
        if entry.derived is not None:
            reference = design_commands.reference_of(project, entry)
            if reference is not None:
                successors.setdefault(f"d:{reference.row.id}", set()).add(f"d:{design_id}")
    return _Graph(junctions, {node: tuple(sorted(items)) for node, items in successors.items()})


def _order(graph: _Graph, starts: Iterable[str]) -> list[str]:
    """The nodes reachable from `starts`, in topological order. Raises `junction.cycle` naming a junction
    on a cycle."""
    reachable: set[str] = set()
    stack = list(starts)
    while stack:
        node = stack.pop()
        if node in reachable:
            continue
        reachable.add(node)
        stack.extend(graph.successors.get(node, ()))
    indegree = dict.fromkeys(reachable, 0)
    for node in reachable:
        for succ in graph.successors.get(node, ()):
            indegree[succ] += 1
    ready = sorted(node for node, count in indegree.items() if count == 0)
    order: list[str] = []
    while ready:
        node = ready.pop(0)
        order.append(node)
        for succ in graph.successors.get(node, ()):
            indegree[succ] -= 1
            if indegree[succ] == 0:
                ready.append(succ)
        ready.sort()
    if len(order) != len(reachable):
        stuck = sorted(node for node, count in indegree.items() if count > 0 and node.startswith("j:"))
        name = stuck[0][2:] if stuck else ""
        raise junction_core.refused("junction.cycle", (name,))
    return order


def check_acyclic(project: ProjectState, junction_id: str, row: DesignRow, record: JunctionRecord) -> None:
    """Refuse a junction that would depend on its own legs (placed on a design continuing from them)."""
    _order(_graph(project, {junction_id: (row, record)}), [f"j:{junction_id}"])


def regenerate_junction(
    project: ProjectState, row: DesignRow, record: JunctionRecord, spans: Mapping[str, SpanChange]
) -> tuple[Applied, dict[str, tuple[Alignment, Alignment]]]:
    """One junction solved again after its tracks changed (module docstring)."""
    placement = record.placement
    span = spans.get(placement.main)
    if span is not None:
        placement = remap(placement, EditSpan(span.alignment_id, span.before, span.after, span.delta))
    moved_record = replace(record, placement=placement)
    try:
        solved = junction_core.solve_record(project, row.id, moved_record)
    except JunctionInfeasible as exc:
        return flag(project, row, moved_record, exc.key, exc.message_args), {}
    _record, applied, moved = write_solved(project, row, moved_record, solved)
    return applied, moved


def propagate(project: ProjectState, spans: Sequence[SpanChange]) -> Applied:
    """Every junction, leg, continuation and derived track downstream of the designs `spans` changed, in one
    pass in topological order (module docstring). Call it after those designs are stored."""
    applied = Applied()
    if not spans:
        return applied
    graph = _graph(project)
    changed: dict[str, SpanChange] = {span.alignment_id: span for span in spans}
    moved_legs: dict[str, tuple[Alignment, Alignment]] = {}
    for node in _order(graph, [f"d:{span.alignment_id}" for span in spans]):
        kind, ident = node[:1], node[2:]
        if kind == "j":
            row, record = graph.junctions[ident]
            if not any(track in changed for track in record.tracks()):
                continue
            current = project.design.get(ident)
            if current is None:
                continue
            done, moved = regenerate_junction(
                project, current, junction_rows.junction_of(current.data), changed
            )
            applied.add(done)
            moved_legs.update(moved)
            for span in done.spans:
                changed[span.alignment_id] = span
            continue
        if ident in changed and ident not in moved_legs:
            continue  # stored by the command, or by the junction that owns it
        entry = project.design_entry(ident)
        if entry is None:
            continue
        if entry.continues is not None and entry.continues.leg in moved_legs:
            before, after = moved_legs[entry.continues.leg]
            done, alignment = carry_continuation(project, entry, before, after)
            applied.add(done)
            for span in done.spans:
                changed[span.alignment_id] = span
            if alignment is not None:
                applied.add(_derived(project, ident, changed))
        elif ident in moved_legs:
            applied.add(_derived(project, ident, changed))
    return applied


def _derived(project: ProjectState, design_id: str, changed: dict[str, SpanChange]) -> Applied:
    """The tracks derived from a design the propagation moved, rebuilt and stored (T-178)."""
    applied = Applied()
    entry = project.design_entry(design_id)
    if entry is None:
        return applied
    evaluation = junction_core.evaluation(project, entry)
    updates = design_commands.regenerated(project, entry, evaluation)
    applied.keys |= design_commands.store_updates(project, updates)
    for update in updates:
        span = design_commands.span_change(update.entry.row.id, update.result)
        applied.spans.append(span)
        changed[span.alignment_id] = span
    return applied

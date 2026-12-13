"""Junctions in the session (T-187, ADR 0020): the families a project can place, its junction rows, and the
solve that the ghost, the commit and every regeneration share.

**Families.** The built-in synthetic catalogue is `coypu_design.junctions/catalogue`, read once through
`importlib.resources`. A project keeps the text of every family it places in its `definition` table (kind
`junction`), so a stored junction is solved from the project's own text, never from an installed catalogue.

**Tracks.** Every track is keyed by the document's own design id, the row key, never by the `Design.id` of an
evaluated design: a derived parallel track (T-178) carries its reference's id in its design.

**Symmetrical turnouts.** One sits where its main track ends, within 1 mm: its toe at the track's end station
in its direction. The station is snapped to that end, and the track is solved with a straight continuation
past its end, so the legs leave the end with its heading. Anywhere else it is refused with
`junction.symmetrical_not_at_track_end` (architect decision on T-186's findings).

**Junctions on legs.** A junction may sit on another junction's generated leg only beyond the part of the leg
that junction occupies: for a turnout, from the leg's start to the end of its last crossing's wing rails; for
any other kind, the whole leg. Inside it, the placement is refused with `junction.inside_junction`.
"""

from __future__ import annotations

import math
import threading
from collections.abc import Mapping
from dataclasses import dataclass, replace
from importlib import resources
from typing import Final

import numpy as np

from coypu_design.alignment.alignment_design import Evaluation
from coypu_design.junctions import (
    FamilyError,
    JunctionFamily,
    JunctionInfeasible,
    JunctionPlacement,
    JunctionSolution,
    leg_keys,
    load_family,
    solve,
)
from coypu_design.junctions.family import CROSSING_KINDS, CROSSOVER_KINDS, SYMMETRICAL_TURNOUT, TURNOUT_KINDS
from coypu_document import junction_rows
from coypu_document.definitions import DefinitionRecord, record_of
from coypu_document.design_tables import DesignRow
from coypu_document.junction_rows import JunctionRecord
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.lrs import project_xy
from coypu_protocol.messages import ErrorCode
from coypu_server import junction_messages
from coypu_server.design_cache import evaluation_of
from coypu_server.errors import ProtocolError
from coypu_server.session import DesignEntry, ProjectState

BUILTIN: Final = "builtin"
PROJECT: Final = "project"
SCHEMA_VERSION: Final = "1"
END_TOLERANCE_M: Final = 1e-3
"""How far a symmetrical turnout's toe may lie from its main track's end (decision on T-186's findings)."""
LEG_NEAR_M: Final = 2.0
"""A crossing nose within this of a leg's centre line belongs to that leg."""
_EXTENSION_MARGIN_M: Final = 1.0


# --- refusals ---------------------------------------------------------------------------------------------


def refused(key: str, values: tuple = (), code: ErrorCode = ErrorCode.BAD_PARAMS) -> ProtocolError:
    args = junction_messages.named(key, values)
    return ProtocolError(code, junction_messages.sentence(key, args), key=key, args=args)


def refusal_of(exc: FamilyError | JunctionInfeasible) -> ProtocolError:
    code = ErrorCode.NOT_FOUND if exc.key in ("junction.track_missing", "junction.unknown_family") else None
    return refused(exc.key, exc.message_args, code or ErrorCode.BAD_PARAMS)


# --- families ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class FamilyEntry:
    record: DefinitionRecord
    family: JunctionFamily
    source: str

    @property
    def sha256(self) -> str:
        return self.record.sha256


def entry_of(text: str, source: str, origin: str) -> FamilyEntry:
    """A family from its text: loaded (`FamilyError` with its key otherwise) and keyed by its SHA-256."""
    family = load_family(text, source=source)
    record = record_of(junction_rows.FAMILY_KIND, family.name, SCHEMA_VERSION, text)
    return FamilyEntry(record, family, origin)


_LOCK = threading.Lock()
_BUILTIN: dict[str, FamilyEntry] | None = None


def builtin() -> dict[str, FamilyEntry]:
    """The built-in synthetic families by SHA-256, in the order of their files' names."""
    global _BUILTIN
    with _LOCK:
        if _BUILTIN is None:
            folder = resources.files("coypu_design.junctions") / "catalogue"
            found: dict[str, FamilyEntry] = {}
            for path in sorted(folder.iterdir(), key=lambda item: item.name):
                if path.name.endswith(".yaml"):
                    entry = entry_of(path.read_bytes().decode("utf-8"), path.name, BUILTIN)
                    found[entry.sha256] = entry
            _BUILTIN = found
        return _BUILTIN


def project_families(project: ProjectState) -> dict[str, FamilyEntry]:
    """The families the project holds, by SHA-256, each parsed once."""
    found: dict[str, FamilyEntry] = {}
    for sha, record in sorted(project.definitions.items()):
        if record.kind != junction_rows.FAMILY_KIND:
            continue

        def build(record: DefinitionRecord = record) -> FamilyEntry:
            return FamilyEntry(record, load_family(record.text, source=record.name), PROJECT)

        found[sha] = project.junctions.family(sha, build)
    return found


def family_by_hash(project: ProjectState, sha256: str, *, catalogue: bool = True) -> FamilyEntry | None:
    """A family by its hash: the project's own first, then (unless `catalogue` is False) the built-in one."""
    own = project_families(project).get(sha256)
    if own is not None or not catalogue:
        return own
    return builtin().get(sha256)


def _is_sha256(text: str) -> bool:
    return len(text) == 64 and all(c in "0123456789abcdef" for c in text)


def family_by_name(project: ProjectState, name: str) -> FamilyEntry | None:
    own = sorted(
        (entry for entry in project_families(project).values() if entry.family.name == name),
        key=lambda entry: entry.sha256,
    )
    if own:
        return own[0]
    for entry in builtin().values():
        if entry.family.name == name:
            return entry
    return None


def resolve(project: ProjectState, ref: str) -> FamilyEntry:
    """The family a request names, by SHA-256 or by name; refused with `junction.unknown_family`."""
    found = family_by_hash(project, ref) if _is_sha256(ref) else family_by_name(project, ref)
    if found is None:
        raise refused("junction.unknown_family", (ref,), ErrorCode.NOT_FOUND)
    return found


def turnout_for(project: ProjectState, family: FamilyEntry) -> FamilyEntry | None:
    """The turnout family a crossover or a scissors names, or None for any other kind."""
    if family.family.kind not in CROSSOVER_KINDS or family.family.turnout is None:
        return None
    return family_by_name(project, family.family.turnout)


# --- the project's junctions ------------------------------------------------------------------------------


def rows(project: ProjectState) -> dict[str, tuple[DesignRow, JunctionRecord]]:
    """The junctions of the active variant, by id."""
    variant = project.active_variant_id()
    return {
        row_id: (row, junction_rows.junction_of(row.data))
        for row_id, row in sorted(project.design.items())
        if row.kind == junction_rows.JUNCTION_KIND and row.variant_id == variant
    }


def row_of(project: ProjectState, junction_id: str) -> tuple[DesignRow, JunctionRecord]:
    row = project.design.get(junction_id)
    if (
        row is None
        or row.kind != junction_rows.JUNCTION_KIND
        or row.variant_id != project.active_variant_id()
    ):
        raise refused("junction.unknown", (junction_id,), ErrorCode.NOT_FOUND)
    return row, junction_rows.junction_of(row.data)


def active_designs(project: ProjectState) -> dict[str, DesignEntry]:
    variant = project.active_variant_id()
    return {k: v for k, v in project.alignment_designs().items() if v.variant_id == variant}


def evaluation(project: ProjectState, entry: DesignEntry) -> Evaluation:
    """A design's evaluation, looked up by the content key its entry holds before any is computed."""
    held = project.evaluations.get(entry.row.id, entry.key)
    return held if held is not None else evaluation_of(project.evaluations, entry.row.id, entry.design)


# --- solving ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Solved:
    """A solve: the solution (its legs' designs still named by their keys), the placement it was solved at,
    the main track's alignment as solved (continued past its end for a symmetrical turnout), and the
    families."""

    solution: JunctionSolution
    placement: JunctionPlacement
    main: Alignment
    family: FamilyEntry
    turnout: FamilyEntry | None
    tracks: Mapping[str, Alignment]


def _continued(alignment: Alignment, length: float, at_end: bool) -> Alignment:
    """`alignment` with a straight of `length` past its end (or before its start), on its heading there."""
    h = alignment.horizontal
    if at_end:
        point = h.point(h.station_end)[0]
        heading = float(h.heading(h.station_end)[0])
        segment = Line(float(point[0]), float(point[1]), heading, length)
        segments = (*h.segments, segment)
        bounds = None if h.station_bounds is None else np.append(h.stations, h.station_end + length)
        start = h.station_start
    else:
        point = h.point(h.station_start)[0]
        heading = float(h.heading(h.station_start)[0])
        x0 = float(point[0]) - length * math.cos(heading)
        y0 = float(point[1]) - length * math.sin(heading)
        segments = (Line(x0, y0, heading, length), *h.segments)
        bounds = None if h.station_bounds is None else np.insert(h.stations, 0, h.station_start - length)
        start = h.station_start - length
    horizontal = HorizontalAlignment(segments, station_start=start, station_bounds=bounds)
    return replace(alignment, horizontal=horizontal)


def _symmetrical(
    placement: JunctionPlacement, alignment: Alignment, family: JunctionFamily
) -> tuple[JunctionPlacement, Alignment]:
    """A symmetrical turnout's placement snapped to its main track's end, and the track continued past it."""
    at_end = placement.direction > 0
    track_end = alignment.station_end if at_end else alignment.station_start
    if not abs(placement.station - track_end) <= END_TOLERANCE_M:
        raise JunctionInfeasible("junction.symmetrical_not_at_track_end", (placement.station, track_end))
    assert family.a_m is not None and family.b_m is not None
    length = family.a_m + family.b_m + _EXTENSION_MARGIN_M
    return replace(placement, station=track_end), _continued(alignment, length, at_end)


def _cache_key(family: FamilyEntry, turnout: FamilyEntry | None, placement, entries) -> tuple:
    keys = tuple((track, entries[track].key) for track in (placement.main, placement.second) if track)
    return (family.sha256, None if turnout is None else turnout.sha256, placement, keys)


def solve_placement(
    project: ProjectState,
    family: FamilyEntry,
    turnout: FamilyEntry | None,
    placement: JunctionPlacement,
    *,
    junction_id: str | None = None,
) -> Solved:
    """Solve a junction on the designs of the active variant. Raises `JunctionInfeasible` with its key."""
    entries = active_designs(project)
    if placement.main not in entries:
        raise JunctionInfeasible("junction.track_missing", (placement.main,))
    needs_second = family.family.kind in CROSSOVER_KINDS | CROSSING_KINDS
    if needs_second and (placement.second is None or placement.second not in entries):
        raise JunctionInfeasible("junction.track_missing", (placement.second,))
    if not needs_second and placement.second is not None:
        placement = replace(placement, second=None)
    key = _cache_key(family, turnout, placement, entries)
    _check_station_on_leg(project, entries, placement, junction_id)

    def build() -> Solved:
        main = evaluation(project, entries[placement.main]).alignment
        solved_at = placement
        if family.family.kind == SYMMETRICAL_TURNOUT and placement.kind == SYMMETRICAL_TURNOUT:
            solved_at, main = _symmetrical(placement, main, family.family)
        tracks: dict[str, Alignment] = {placement.main: main}
        if placement.second is not None:
            tracks[placement.second] = evaluation(project, entries[placement.second]).alignment
        solution = solve(
            family.family,
            solved_at,
            tracks,
            turnout_family=None if turnout is None else turnout.family,
        )
        return Solved(solution, solved_at, main, family, turnout, tracks)

    solved = project.junctions.solution(key, build)
    _check_on_legs(project, entries, solved, junction_id)
    return solved


def solve_record(project: ProjectState, junction_id: str, record: JunctionRecord) -> Solved:
    """A stored junction solved again from the project's own family texts."""
    family = family_by_hash(project, record.family_hash)
    if family is None:
        raise JunctionInfeasible("junction.unknown_family", (record.family_hash,))
    turnout = None
    if record.turnout_hash is not None:
        turnout = family_by_hash(project, record.turnout_hash)
        if turnout is None:
            raise JunctionInfeasible("junction.unknown_family", (record.turnout_hash,))
    return solve_placement(project, family, turnout, record.placement, junction_id=junction_id)


def named_legs(solution: JunctionSolution, leg_ids: Mapping[str, str]) -> JunctionSolution:
    """The solution with each leg's design named by its design id in the document (`leg_ids` by leg key)."""
    keys = leg_keys(solution.legs)
    legs = tuple(
        replace(leg, design=replace(leg.design, id=leg_ids[key])) if key in leg_ids else leg
        for key, leg in zip(keys, solution.legs, strict=True)
    )
    return replace(solution, legs=legs)


# --- junctions on legs ------------------------------------------------------------------------------------


def occupied_on_leg(project: ProjectState, owner_id: str, leg_id: str) -> tuple[float, float]:
    """The stations of a generated leg that its junction occupies (module docstring): the whole leg, or for a
    turnout from its start to the end of the wing rails of its last crossing on the leg."""
    entry = project.design_entry(leg_id)
    assert entry is not None
    leg = evaluation(project, entry).alignment
    whole = (leg.station_start, leg.station_end)
    row = project.design.get(owner_id)
    if row is None:
        return whole
    record = junction_rows.junction_of(row.data)
    if record.placement.kind not in TURNOUT_KINDS:
        return whole
    try:
        owner = solve_record(project, owner_id, record)
    except JunctionInfeasible:
        return whole
    noses = np.asarray(owner.solution.components.noses, dtype=np.float64).reshape(-1, 2)
    if len(noses) == 0:
        return whole
    h = owner.main.horizontal
    xy = h.point(noses[:, 0])
    heading = h.heading(noses[:, 0])
    xy = xy + noses[:, 1:2] * np.column_stack([-np.sin(heading), np.cos(heading)])
    stations, offsets = project_xy(leg, xy)
    near = np.abs(offsets) <= LEG_NEAR_M
    if not np.any(near):
        return whole
    rail = owner.family.family.rail
    reach = 0.0 if rail is None or rail.check_length_m is None else rail.check_length_m / 2.0
    return (leg.station_start, min(float(np.max(stations[near])) + reach, leg.station_end))


def _check_station_on_leg(
    project: ProjectState,
    entries: Mapping[str, DesignEntry],
    placement: JunctionPlacement,
    junction_id: str | None,
) -> None:
    """A placement whose station lies inside the part of a leg its junction occupies, refused before the
    solve, so the refusal names the junction rather than the leg's geometry there."""
    entry = entries[placement.main]
    if entry.generated is None or entry.generated.junction == junction_id:
        return
    start, end = occupied_on_leg(project, entry.generated.junction, placement.main)
    if start <= placement.station <= end:
        raise JunctionInfeasible("junction.inside_junction", (entry.generated.junction, placement.station))


def _check_on_legs(
    project: ProjectState, entries: Mapping[str, DesignEntry], solved: Solved, junction_id: str | None
) -> None:
    for track, lo, hi in solved.solution.extent:
        entry = entries.get(track)
        if entry is None or entry.generated is None or entry.generated.junction == junction_id:
            continue
        start, end = occupied_on_leg(project, entry.generated.junction, track)
        if lo < end and hi > start:
            station = solved.placement.station if track == solved.placement.main else lo
            raise JunctionInfeasible("junction.inside_junction", (entry.generated.junction, station))


# --- the track mesh ---------------------------------------------------------------------------------------


def excluded_on(project: ProjectState, design_id: str) -> tuple[tuple[float, float], ...]:
    """The station ranges of a design whose rails and sleepers are a junction's: the extent of every junction
    on it (a flagged one keeps its last good extent), and a generated leg as a whole, since its junction's
    rails run to the leg's end."""
    entry = project.design_entry(design_id)
    if entry is None:
        return ()
    ranges: list[tuple[float, float]] = []
    for row in project.design.values():
        if row.kind != junction_rows.JUNCTION_KIND or row.variant_id != entry.variant_id:
            continue
        record = junction_rows.junction_of(row.data)
        ranges.extend((lo, hi) for track, lo, hi in record.extent if track == design_id)
    if entry.generated is not None:
        leg = evaluation(project, entry).alignment
        ranges.append((leg.station_start, leg.station_end))
    return tuple(sorted(ranges))

"""What the document gives a sheet's tables and its key plan (T-284, contracts 2 and 3).

`table_records` reads the rows of the document's table sources (`coypu_drafting.tables.DOCUMENT_SOURCES`) that
the sheet's table viewports name, on the event loop, as plain values: the variant's junctions, structures,
objects, summed quantities and the land parcels its corridors cross. Stations are absolute, `track` is a
design id, and a row marked `coded` holds codes the table writes in the style's words.

The quantities are those the project holds computed (`quantities.compute`), summed at the WBS level the
viewport asks for; a table never computes them. `quantities_identity` names the held result, which joins the
content key of a sheet that lists it, because computing quantities changes no row.

`index_scoped` says whether a sheet lists its set (a table of the `sheets`, or a key plan). Such a sheet's
content key holds the other sheets' rows, so renaming, adding or moving one composes the index anew.
`sheet_extras` reads what an index lists of a sheet beside its number and title.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, Final

import numpy as np

from coypu_design.junctions.family import CROSSING_KINDS, CROSSOVER_KINDS, TURNOUT_KINDS
from coypu_design.quantities.group import group
from coypu_document.sheet_rows import SheetRecord
from coypu_drafting.compose import SCALE_KINDS
from coypu_drafting.tables import DOCUMENT_SOURCES
from coypu_model.anchor import LrsAnchor
from coypu_server.errors import ProtocolError
from coypu_server.session import ProjectState

TABLE_VIEW: Final = "table"
KEY_PLAN_VIEW: Final = "key_plan"
SHEETS_SOURCE: Final = "sheets"
UNITS: Final[Mapping[str, str]] = {"length": "m", "area": "m²", "volume": "m³", "mass": "kg", "count": "pcs"}

TableRows = dict[tuple[str, str], tuple[Mapping[str, Any], ...]]


def _tables(record: SheetRecord) -> set[tuple[str, str]]:
    """The (source, WBS level) pairs of a sheet's table viewports."""
    found = set()
    for viewport in record.viewports:
        if viewport.kind == TABLE_VIEW:
            options = dict(viewport.options)
            found.add((str(options.get("source") or ""), str(options.get("wbs_level") or "")))
    return found


def index_scoped(record: SheetRecord) -> bool:
    """Whether the sheet lists its set: a table of its sheets, or a key plan."""
    return any(viewport.kind == KEY_PLAN_VIEW for viewport in record.viewports) or any(
        source == SHEETS_SOURCE for source, _level in _tables(record)
    )


def lists_document(record: SheetRecord) -> bool:
    return any(source in DOCUMENT_SOURCES for source, _level in _tables(record))


def quantities_identity(project: ProjectState, variant_id: str, record: SheetRecord) -> str:
    """The held quantity result a table of the sheet reads, or "" when it lists none."""
    if not any(source == "quantities" for source, _level in _tables(record)):
        return ""
    result = _held_quantities(project, variant_id)
    if result is None:
        return "none"
    counts = f"{len(result.records)}:{len(result.not_measured)}"
    return f"{result.history_position}:{result.wbs_template_hash}:{counts}"


def _held_quantities(project: ProjectState, variant_id: str) -> Any | None:
    from coypu_server.quantity_jobs import _newest

    return _newest(project, variant_id)[0]


def paper_name(paper: Any) -> str:
    """A sheet's paper as an index lists it: `A1`, or the size in millimetres of a paper of no series."""
    return str(paper.size).replace(" x ", " × ")


def sheet_extras(record: SheetRecord, paper: str) -> dict[str, Any]:
    """The members of a `SheetInfo` an index lists: its scales, paper, latest revision and date. The date of a
    sheet with no revision row is its field `sheet.date`, as its title block takes it."""
    scales = []
    for viewport in record.viewports:
        if viewport.kind in SCALE_KINDS:
            pair = (viewport.scale_n, viewport.vertical_n if viewport.kind == "profile" else None)
            if pair not in scales:
                scales.append(pair)
    latest = record.revisions[-1] if record.revisions else None
    return {
        "scales": tuple(scales),
        "paper": paper,
        "revision": "" if latest is None else latest.rev,
        "date": record.fields.get("sheet.date", "") if latest is None else latest.date,
    }


def table_records(project: ProjectState, variant_id: str, record: SheetRecord) -> TableRows:
    """The rows of every document source the sheet's tables name, by (source, WBS level)."""
    readers = {
        "junctions": _junctions,
        "structures": _structures,
        "objects": _objects,
        "cadastre_parcels": _parcels,
    }
    found: TableRows = {}
    for source, level in sorted(_tables(record)):
        if source == "quantities":
            found[(source, level)] = _quantities(project, variant_id, level)
        elif source in readers:
            found[(source, level)] = readers[source](project, variant_id)
    return found


def _heading(alignment: Any, station: float) -> float:
    return float(np.asarray(alignment.horizontal.heading(np.array([station], dtype=np.float64)))[0])


def _junction_angle(solved: Any) -> float | None:
    """The crossing angle in degrees: a turnout's own, a crossover's turnouts', or the angle between the two
    tracks a crossing lies on, read at the node both pass."""
    family = solved.family.family
    if family.kind in TURNOUT_KINDS:
        return math.degrees(family.alpha)
    if family.kind in CROSSOVER_KINDS:
        return None if solved.turnout is None else math.degrees(solved.turnout.family.alpha)
    if family.kind not in CROSSING_KINDS:
        return None
    for node in solved.solution.nodes:
        on = {track: station for track, station in node.on if track in solved.tracks}
        if len(on) < 2:
            continue
        (first, s_first), (second, s_second) = list(on.items())[:2]
        turn = _heading(solved.tracks[first], s_first) - _heading(solved.tracks[second], s_second)
        angle = abs(math.degrees(math.atan2(math.sin(turn), math.cos(turn))))
        return min(angle, 180.0 - angle)
    return None


def _junctions(project: ProjectState, variant_id: str) -> tuple[Mapping[str, Any], ...]:
    """The variant's solved junctions by track and station. A junction is named by its family."""
    from coypu_design.junctions.solve import JunctionInfeasible
    from coypu_server import junction_core

    found = []
    for junction_id, (_row, record) in sorted(junction_core.rows(project, variant_id).items()):
        try:
            solved = junction_core.solve_record(project, junction_id, record)
        except (JunctionInfeasible, ProtocolError):
            continue
        family = solved.family.family
        found.append(
            {
                "name": family.name,
                "type": str(family.kind),
                "track": record.placement.main,
                "station": float(record.placement.station),
                "angle": _junction_angle(solved),
                "hand": str(record.placement.hand) if family.kind in TURNOUT_KINDS else None,
                "coded": True,
            }
        )
    return tuple(sorted(found, key=lambda row: (row["track"], row["station"])))


def _structures(project: ProjectState, variant_id: str) -> tuple[Mapping[str, Any], ...]:
    """The variant's shown structures by track and station, each with its family's kind (`model` for an
    imported model)."""
    from coypu_document import migrations
    from coypu_server.structure_scene import is_shown, placed, structures_of

    found = []
    for _row_id, design in sorted(project.design.items()):
        if design.kind != migrations.ALIGNMENT_DESIGN_KIND or design.variant_id != variant_id:
            continue
        for _row, record in structures_of(project, design.id, variant_id):
            if not is_shown(record):
                continue
            both = placed(project, record)
            found.append(
                {
                    "name": record.name,
                    "type": "model" if both is None else str(both[0].family.kind),
                    "track": design.id,
                    "station_from": float(record.s_from),
                    "station_to": float(record.s_to),
                    "length": float(record.s_to - record.s_from),
                    "coded": True,
                }
            )
    return tuple(sorted(found, key=lambda row: (row["track"], row["station_from"], row["name"])))


def _objects(project: ProjectState, variant_id: str) -> tuple[Mapping[str, Any], ...]:
    """The variant's placed objects by track and station; one placed in the world has neither."""
    from coypu_server.placement_scene import Library, objects_of

    library = Library(project)
    found = []
    for _row, record in objects_of(project, variant_id):
        item = library.record(record.ref)
        anchor = record.placement if isinstance(record.placement, LrsAnchor) else None
        found.append(
            {
                "name": record.name,
                "type": "" if item is None else item.name,
                "track": None if anchor is None else str(anchor.alignment_id),
                "station": None if anchor is None else float(anchor.s),
                "offset": None if anchor is None else float(anchor.y),
            }
        )
    return tuple(
        sorted(found, key=lambda row: (row["track"] is None, row["track"] or "", row["station"] or 0.0))
    )


def _quantities(project: ProjectState, variant_id: str, level: str) -> tuple[Mapping[str, Any], ...]:
    """The held quantities summed by WBS code, cut to `level` (every level when it is no whole number above
    0): one row for each quantity of each code, named by the node of the code. First, a row for each
    measuring rule the quantities follow, in words (T-322), and one for each design whose corridor is not
    measured, with its name and the reason in place of a quantity (T-317)."""
    result = _held_quantities(project, variant_id)
    if result is None:
        return ()
    from coypu_server.quantity_jobs import unmeasured_corridors

    depth = int(level) if level.isascii() and level.isdigit() and int(level) > 0 else None
    grouping = group(result.records, ("wbs" if depth is None else ("wbs", depth),), variant_id=variant_id)
    names = {node.code: node.name for node in project.wbs}
    followed = dict.fromkeys(record.basis for record in result.records if record.basis)
    rules = (result.rules.fill_from, result.rules.ballast_sleepers)
    found: list[dict[str, Any]] = [
        {"wbs": "", "item": f"rule_{basis}", "quantity": None, "unit": "", "coded": True}
        for basis in rules
        if basis in followed
    ]
    found += [
        {"wbs": name, "item": reason, "quantity": None, "unit": "", "coded": True}
        for name, reason in unmeasured_corridors(project, result)
    ]
    for item in grouping.groups:
        code = item.labels[0]
        for total in item.sums:
            found.append(
                {
                    "wbs": f"{code} {names[code]}" if names.get(code) else code,
                    "item": total.code,
                    "quantity": total.value,
                    "unit": UNITS.get(total.dimension, total.dimension),
                    "coded": True,
                }
            )
    return tuple(found)


def _parcels(project: ProjectState, variant_id: str) -> tuple[Mapping[str, Any], ...]:
    """The parcels the variant's built corridors cross, with the area within the footprint."""
    from coypu_server.parcel_checks import project_crossings

    return tuple(
        {"zone": crossing.zone, "parcel": crossing.number, "area": crossing.area_m2}
        for crossing in project_crossings(project, variant_id)
    )

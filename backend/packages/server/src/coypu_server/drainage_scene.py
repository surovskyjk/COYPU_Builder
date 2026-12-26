"""The drainage in the session (T-330, ADR 0033): the parts, the rows of a variant, and the network laid out
on the designs, the corridors, the structures and the ground as they are now.

A part is found by its SHA-256 or its name: the project's own parts first, then the built-in ones, which are
package data of `coypu_design.drainage` (`catalogue/*.yaml`). The project keeps the text of every part a row
names, so it opens and lays out the same with no catalogue installed.

What the network reads of a corridor (its finished ground and its two ditches) is kept by design until the
corridor is built anew, so that a preview does not read a thousand sections for each move of the mouse.
"""

from __future__ import annotations

import functools
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from importlib import resources
from typing import Any, Final

import numpy as np

from coypu_design.drainage.checks import DrainageIssue, DrainageView, StructureRange, check
from coypu_design.drainage.levels import Barrel, Finished, Layout, Site, lay_out
from coypu_design.drainage.network import CULVERT, LEFT, RIGHT, Link, Node
from coypu_design.drainage.part import Part, load_part, resolve
from coypu_design.drainage.schema import KIND
from coypu_design.drainage.section_ditch import DitchLine, ditch_line
from coypu_design.sections.evaluate import WALL
from coypu_design.sections.targets import corridor_heights
from coypu_design.structures.earthworks import clearances
from coypu_document import drainage_rows
from coypu_document.definitions import DefinitionRecord, record_of
from coypu_document.design_tables import DesignRow
from coypu_document.drainage_rows import LINK_KIND, NODE_KIND, LinkRecord, NodeRecord
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.messages import MessageError, keyed
from coypu_protocol.spec import ErrorCode
from coypu_server import sections, structure_scene, structure_views
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.placement_scene import alignment_of
from coypu_server.session import ProjectState

Heights = Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]
SCHEMA_VERSION: Final = "1"
BUILTIN: Final = "builtin"
PROJECT: Final = "project"


def refuse(code: ErrorCode, key: str, **args: Any) -> ProtocolError:
    return refusal(code, keyed(MESSAGES, key, **args))


# --- the parts --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PartEntry:
    record: DefinitionRecord
    part: Part
    source: str


def entry_of(text: str, source: str, name: str) -> PartEntry:
    """A part from its text; a keyed `MessageError` for one that cannot be used."""
    found = load_part(text, source=name)
    return PartEntry(record_of(KIND, found.name, SCHEMA_VERSION, text), found, source)


@functools.cache
def builtin_parts() -> tuple[PartEntry, ...]:
    folder = resources.files("coypu_design.drainage").joinpath("catalogue")
    files = sorted((item for item in folder.iterdir() if item.name.endswith(".yaml")), key=lambda i: i.name)
    return tuple(entry_of(item.read_bytes().decode("utf-8"), BUILTIN, item.name) for item in files)


@functools.lru_cache(maxsize=256)
def _project_part(sha256: str, text: str, name: str) -> PartEntry | None:
    try:
        return entry_of(text, PROJECT, name)
    except MessageError:
        return None


def parts_of(project: ProjectState) -> tuple[PartEntry, ...]:
    """The project's own parts, by SHA-256, then the built-in ones, by name."""
    builtin = {entry.record.sha256 for entry in builtin_parts()}
    own = [
        _project_part(sha, record.text, record.name)
        for sha, record in sorted(project.definitions.items())
        if record.kind == KIND and sha not in builtin
    ]
    return (*(entry for entry in own if entry is not None), *builtin_parts())


def part_by_ref(project: ProjectState, ref: str) -> PartEntry:
    listed = parts_of(project)
    for entry in listed:
        if entry.record.sha256 == ref:
            return entry
    for entry in listed:
        if entry.part.name == ref:
            return entry
    raise refuse(ErrorCode.NOT_FOUND, "drainage.unknown_part", ref=ref)


# --- the rows ---------------------------------------------------------------------------------------------


@functools.lru_cache(maxsize=8192)
def _node(data: str) -> NodeRecord:
    return drainage_rows.node_of(data)


@functools.lru_cache(maxsize=8192)
def _link(data: str) -> LinkRecord:
    return drainage_rows.link_of(data)


def _rows(project: ProjectState, kind: str, variant_id: str | None) -> list[DesignRow]:
    variant = project.active_variant_id() if variant_id is None else variant_id
    return [
        row for _id, row in sorted(project.design.items()) if row.kind == kind and row.variant_id == variant
    ]


def nodes_of(project: ProjectState, variant_id: str | None = None) -> list[tuple[DesignRow, NodeRecord]]:
    """The nodes of a variant (the active one by default), by id."""
    return [(row, _node(row.data)) for row in _rows(project, NODE_KIND, variant_id)]


def links_of(project: ProjectState, variant_id: str | None = None) -> list[tuple[DesignRow, LinkRecord]]:
    return [(row, _link(row.data)) for row in _rows(project, LINK_KIND, variant_id)]


def row_of(project: ProjectState, row_id: str, kinds: Sequence[str]) -> DesignRow:
    """A node's or a link's row of the active variant; refused with `drainage.unknown`."""
    row = project.design.get(row_id)
    if row is None or row.kind not in kinds or row.variant_id != project.active_variant_id():
        raise refuse(ErrorCode.NOT_FOUND, "drainage.unknown", id=row_id)
    return row


def has_drainage(project: ProjectState, variant_id: str | None = None) -> bool:
    variant = project.active_variant_id() if variant_id is None else variant_id
    return any(
        row.kind in drainage_rows.DRAINAGE_KINDS and row.variant_id == variant
        for row in project.design.values()
    )


# --- what the network lies on -------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class CorridorRead:
    """What the drainage reads of a built corridor: its finished ground and its left and right ditch."""

    corridor: Any
    alignment: Alignment
    finished: Finished
    ditches: tuple[DitchLine, DitchLine]


def _read(corridor: Any, alignment: Alignment) -> CorridorRead:
    built = corridor.sections
    heights = corridor_heights(built, alignment)
    edges = [
        (section.centre[0] + y * section.across[0], section.centre[1] + y * section.across[1])
        for section in built
        if len(section.offset)
        for y in (float(np.nanmin(section.offset)), float(np.nanmax(section.offset)))
    ]
    plan = np.array(edges, dtype=np.float64).reshape(-1, 2)
    box = (0.0, 0.0, -1.0, -1.0) if not len(plan) else (*plan.min(axis=0), *plan.max(axis=0))
    finished = Finished(lambda e, n: heights(e, n)[0], tuple(float(v) for v in box))  # type: ignore[arg-type]
    return CorridorRead(corridor, alignment, finished, (ditch_line(built, LEFT), ditch_line(built, RIGHT)))


def corridor_reads(project: ProjectState, variant_id: str | None = None) -> dict[str, CorridorRead]:
    """What the drainage reads of every current corridor of a variant, by design id."""
    kept = project.drainage_corridors
    found = {}
    for design_id in sorted(project.corridors):
        build = sections.current(project, design_id, variant_id)
        alignment = None if build is None else alignment_of(project, design_id)
        if build is None or alignment is None:
            kept.pop(design_id, None)
            continue
        held = kept.get(design_id)
        if held is None or held.corridor is not build.corridor or held.alignment is not alignment:
            held = kept[design_id] = _read(build.corridor, alignment)
        found[design_id] = held
    return found


def _barrels(
    project: ProjectState, links: Iterable[Link], heights: Heights | None, variant_id: str | None
) -> dict[str, Barrel]:
    """The barrels of the structures the culvert links name, those that can be laid out."""
    wanted = {link.structure_id for link in links if link.kind == CULVERT and link.structure_id}
    found = {}
    for row, record in structure_scene.structures_of(project, None, variant_id) if wanted else ():
        if row.id not in wanted:
            continue
        placed = structure_views.placed_one(project, row, record, heights)
        layout = None if placed is None else structure_views.layout_of(placed, heights)
        culvert = None if layout is None else layout.culvert
        if culvert is not None and np.isfinite(culvert.invert_h):
            ends = (culvert.end(culvert.u_left), culvert.end(culvert.u_right))
            found[row.id] = Barrel(ends, (culvert.invert_h, culvert.invert_h))
    return found


def _structure_ranges(
    project: ProjectState, reads: Mapping[str, CorridorRead], variant_id: str | None
) -> tuple[StructureRange, ...]:
    """What the structures of a variant take of their designs, for `drainage.cut_by_structure`."""
    found = []
    for row, record in structure_scene.structures_of(project, None, variant_id):
        if not structure_scene.is_shown(record):
            continue
        try:
            both = structure_scene.placed(project, record)
        except ProtocolError:
            continue
        if both is None:
            continue
        family = both[0].family
        for taken in clearances(family, both[1], record.s_from, record.s_to):
            side, face = "", None
            if taken.effect == WALL:
                side = LEFT if taken.side > 0 else RIGHT
                read = reads.get(record.alignment_id)
                face = None if read is None else _face(read, taken.station_from, taken.station_to, side)
            found.append(
                StructureRange(
                    row.id,
                    record.name,
                    WALL if side else family.kind,
                    record.alignment_id,
                    taken.station_from,
                    taken.station_to,
                    side,
                    face,
                )
            )
    return tuple(found)


def _face(read: CorridorRead, lo: float, hi: float, side: str) -> tuple[np.ndarray, np.ndarray] | None:
    """The stations and the offsets of a retaining wall's face, as the corridor's sections have it."""
    which = 0 if side == LEFT else 1
    rows = [
        (section.station, float(section.daylight_offset[which]))
        for section in read.corridor.sections
        if lo <= section.station <= hi and np.isfinite(section.daylight_offset[which])
    ]
    return None if not rows else (np.array(rows)[:, 0], np.array(rows)[:, 1])


# --- the network ------------------------------------------------------------------------------------------


@dataclass(eq=False)
class DrainageNetwork:
    """The drainage of a variant taken on the event loop. It is laid out on first use, which a worker thread
    may do."""

    nodes: dict[str, Node]
    links: dict[str, Link]
    parts: Mapping[str, Part]
    site: Site
    names: Mapping[str, str] = field(default_factory=dict)
    structures: tuple[StructureRange, ...] = ()
    _layout: Layout | None = None

    @functools.cached_property
    def forms(self) -> dict[str, tuple[str, dict[str, float]]]:
        """The form and the values of each element's part; one whose part cannot be read has none."""
        found = {}
        for held in (self.nodes, self.links):
            for key, item in held.items():
                part = self.parts.get(item.part)
                if part is None:
                    continue
                try:
                    found[key] = (part.form, resolve(part, dict(item.parameters)))
                except MessageError:
                    continue
        return found

    @property
    def layout(self) -> Layout:
        if self._layout is None:
            self._layout = lay_out(self.nodes, self.links, self.forms, self.site)
        return self._layout

    def view(self) -> DrainageView:
        """What the checks read, the network laid out."""
        return DrainageView(
            self.nodes, self.links, self.layout, self.site.alignments, self.names, self.structures
        )

    def issues(self) -> tuple[DrainageIssue, ...]:
        return check(self.view())


def network_of(
    project: ProjectState,
    heights: Heights | None,
    variant_id: str | None = None,
    *,
    also: Sequence[str] = (),
    checked: bool = False,
    nodes: Mapping[str, Node] | None = None,
    links: Mapping[str, Link] | None = None,
) -> DrainageNetwork:
    """The drainage of a variant (the active one by default), ready to be laid out. `nodes` and `links`
    replace those of the rows or add to them; `also` names designs to read beside the nodes'; `checked` takes
    what the checks need besides, every design a structure stands on among it."""
    held_nodes = {row.id: record.node for row, record in nodes_of(project, variant_id)} | dict(nodes or {})
    held_links = {row.id: record.link for row, record in links_of(project, variant_id)} | dict(links or {})
    reads = corridor_reads(project, variant_id)
    structures = _structure_ranges(project, reads, variant_id) if checked else ()
    designs = {node.alignment_id for node in held_nodes.values() if node.alignment_id}
    designs |= {*also, *(item.alignment_id for item in structures)}
    alignments, names = {}, {}
    for design_id in sorted(designs):
        entry = project.design_entry(design_id)
        alignment = None if entry is None else alignment_of(project, design_id)
        if entry is not None and alignment is not None:
            alignments[design_id], names[design_id] = alignment, entry.design.name
    site = Site(
        alignments=alignments,
        ditches={design: read.ditches for design, read in reads.items()},
        finished={design: read.finished for design, read in reads.items()},
        ground=None if heights is None else (lambda e, n: heights(e, n)[0]),
        barrels=_barrels(project, held_links.values(), heights, variant_id),
    )
    parts = {entry.record.sha256: entry.part for entry in parts_of(project)}
    return DrainageNetwork(held_nodes, held_links, parts, site, names, structures)


def narrowed(network: DrainageNetwork, nodes: Iterable[str], links: Iterable[str]) -> DrainageNetwork:
    """The part of a network a preview answers: the links named, those at the nodes named, and the nodes at
    either end of them."""
    moved = set(nodes)
    kept = set(links) | {
        key for key, link in network.links.items() if link.from_id in moved or link.to_id in moved
    }
    ends = {end for key in kept for end in (network.links[key].from_id, network.links[key].to_id)}
    return replace(
        network,
        nodes={key: node for key, node in network.nodes.items() if key in moved | ends},
        links={key: link for key, link in network.links.items() if key in kept},
        _layout=None,
    )

"""The drainage commands (T-330, ADR 0033): `drainage.add_path`, `drainage.set_node`, `drainage.set_link`,
`drainage.insert_node`, `drainage.from_sections` and `drainage.delete`, each one history entry, and the follow
every design command runs in its own entry.

Nodes and links are design rows of the active variant (`drainage_rows`). A command names the rows it touched
and the part texts it added to the project, so an undo restores them byte for byte. No height and no length is
stored: `drainage_views` works them out.

A corridor is a result that no step of a recipe makes (ADR 0028). So `drainage.from_sections` and
`drainage.insert_node` write what they read of one into their own history step (`commands.JOURNAL_KEY`), and
take it from there when the step runs again.

Follow (ADR 0022 §6): a design edit remaps the stations of the nodes on the design through its span. A node
whose design is deleted, or that no longer lies on it, is kept, and the checks report it.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import replace
from typing import Any, Final

import msgspec
import numpy as np

from coypu_design.drainage.levels import (
    MAX_LINK_M,
    LaidLink,
    PlacedNode,
    Site,
    away_from,
    place_node,
    place_nodes,
    plan_length,
    surely_within,
)
from coypu_design.drainage.network import (
    ABSOLUTE,
    ALONG,
    BENT_KINDS,
    COURSES,
    CULVERT,
    DEFAULT_COURSE,
    DITCH_LEVEL,
    INVERT_BASES,
    JOINT,
    LINK_KINDS,
    NODE_KINDS,
    OUTFALL,
    OWN_KINDS,
    SECTION_DITCH,
    SIDES,
    STRAIGHT,
    SURFACE,
    TOP_BASES,
    TRACK,
    Level,
    Link,
    Node,
)
from coypu_design.drainage.part import resolve
from coypu_design.drainage.schema import DITCH
from coypu_design.drainage.section_ditch import stretches
from coypu_design.placement import follow
from coypu_design.structures.schema import CULVERT as CULVERT_KIND
from coypu_document import drainage_rows
from coypu_document.design_tables import DesignRow, status_after_edit
from coypu_document.drainage_rows import DRAINAGE_KINDS, LINK_KIND, NODE_KIND, LinkRecord, NodeRecord
from coypu_document.recorder import DEFINITION, ENTITY, RowKey
from coypu_document.structure_rows import STRUCTURE_KIND, structure_of
from coypu_kernel.ids import new_id
from coypu_kernel.lrs import project_xy
from coypu_kernel.messages import MessageError
from coypu_protocol import messages_drainage as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import handlers, structure_scene
from coypu_server.commands import JOURNAL_KEY, CommandOutcome, SpanChange, command
from coypu_server.drainage_scene import (
    PartEntry,
    corridor_reads,
    links_of,
    narrowed,
    network_of,
    nodes_of,
    part_by_ref,
    refuse,
    row_of,
)
from coypu_server.message_keys import refusal
from coypu_server.placement_scene import alignment_of
from coypu_server.session import ProjectState, Session

NEW: Final = "new"
MAX_ELEMENTS: Final = 2000
MAX_POINTS: Final = 10_000
MAX_NAME: Final = 200
RANGE_EPS_M: Final = 1e-6
SAME_PLACE_M: Final = 1e-3
LEAST_INSERT_M: Final = 0.5
"""How near an end of a link a click puts a node on it."""
CORNER_M: Final = 0.05
"""How far beside a joined link the node that went may have stood: farther away, the line lost a corner."""
FAR_M: Final = 1e8
PREFIX: Final[Mapping[str, str]] = {
    "manhole": "MH",
    "inlet": "IN",
    "soakaway": "SO",
    OUTFALL: "OF",
    JOINT: "J",
    SECTION_DITCH: "SD",
    "ditch": "DT",
    "channel": "CH",
    "drain": "DR",
    "pipe": "P",
    CULVERT: "CU",
}
"""What the names given to unnamed elements start with, by their kind."""


def _finite(name: str, value: float, low: float = -FAR_M) -> float:
    number = float(value)
    if not math.isfinite(number) or not low <= number <= FAR_M:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.bad_number", name=name)
    return number


def _text(text: str) -> str:
    held = text.strip()
    if len(held) > MAX_NAME or any(ord(char) < 32 for char in held):
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.bad_name", limit=MAX_NAME)
    return held


class Names:
    """The names of the variant's elements, and the next free number of each kind."""

    def __init__(self, project: ProjectState) -> None:
        held = [record.node.name for _row, record in nodes_of(project)]
        held += [record.link.name for _row, record in links_of(project)]
        self._last: dict[str, int] = {}
        for prefix in PREFIX.values():
            numbers = [name[len(prefix) :] for name in held if name.startswith(prefix)]
            self._last[prefix] = max((int(n) for n in numbers if n.isdecimal()), default=0)

    def of(self, given: str, kind: str, held: str = "") -> str:
        """The name `given`, else the one `held`, else the next of the kind."""
        name = _text(given) or held
        if name:
            return name
        prefix = PREFIX[kind]
        self._last[prefix] += 1
        return f"{prefix}{self._last[prefix]}"


# --- the checked values -------------------------------------------------------------------------------------


def _part(
    project: ProjectState, raw: wire.DrainageNodeSpecDTO | wire.DrainageLinkSpecDTO, forms: tuple[str, ...]
) -> tuple[PartEntry | None, tuple[tuple[str, float], ...]]:
    """The part of an element whose kind takes one of `forms`, and its overrides."""
    if not raw.part:
        if raw.parameters:
            raise refuse(ErrorCode.BAD_PARAMS, "drainage.part_needed", kind=raw.kind)
        return None, ()
    entry = part_by_ref(project, raw.part)
    if entry.part.form not in forms:
        raise refuse(
            ErrorCode.BAD_PARAMS,
            "drainage.wrong_part",
            kind=raw.kind,
            part=entry.part.name,
            form=entry.part.form,
        )
    parameters = tuple(sorted((str(name), float(value)) for name, value in raw.parameters.items()))
    try:
        resolve(entry.part, dict(parameters))
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc
    return entry, parameters


def _on_design(project: ProjectState, design_id: str, station: float) -> None:
    """The design is one of the active variant and reaches the station."""
    entry = project.design_entry(design_id)
    alignment = None
    if entry is not None and entry.variant_id == project.active_variant_id():
        alignment = alignment_of(project, design_id)
    if alignment is None:
        raise refuse(ErrorCode.NOT_FOUND, "drainage.no_track", id=design_id)
    if not alignment.station_start - RANGE_EPS_M <= station <= alignment.station_end + RANGE_EPS_M:
        raise refuse(
            ErrorCode.BAD_PARAMS,
            "drainage.station_outside",
            station=station,
            start=alignment.station_start,
            end=alignment.station_end,
        )


def _level(raw: wire.DrainageLevelDTO, name: str, known: tuple[str, ...], on_design: bool) -> Level:
    if raw.basis not in known:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.bad_level", level=raw.basis, name=name)
    if raw.basis in (TRACK, DITCH_LEVEL) and not on_design:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.level_needs_track", level=raw.basis)
    return Level(raw.basis, _finite(name, raw.value))


def _outfall_level(project: ProjectState, node: Node) -> Node:
    """An outfall's level holds where its stream lies, so one given over the track is kept as the height it
    has now (ADR 0033 §2)."""
    if node.kind != OUTFALL or node.invert.basis != TRACK:
        return node
    alignment = alignment_of(project, node.alignment_id)
    assert alignment is not None  # `_on_design` found it
    level = place_node(node, Site({node.alignment_id: alignment})).invert
    assert level is not None
    return replace(node, invert=Level(ABSOLUTE, level))


def checked_node(
    project: ProjectState, raw: wire.DrainageNodeSpecDTO, name: str, inverts: tuple[str, ...] = INVERT_BASES
) -> tuple[Node, PartEntry | None]:
    """A node from its values, each checked; refused with a keyed error. `inverts` are the bases its invert
    may have."""
    if raw.kind not in NODE_KINDS:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.bad_kind", kind=raw.kind)
    entry, parameters = _part(project, raw, () if raw.kind == JOINT else (raw.kind,))
    if entry is None and raw.kind != JOINT:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.part_needed", kind=raw.kind)
    on_design = bool(raw.alignment_id)
    invert = _level(raw.invert, "invert", inverts, on_design)
    if on_design:
        place = {key: _finite(key, getattr(raw, key)) for key in ("s", "y")}
        _on_design(project, raw.alignment_id, raw.s)
    elif raw.e is None or raw.n is None:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.no_place", name=name)
    else:
        place = {"e": _finite("e", raw.e), "n": _finite("n", raw.n)}
    node = Node(
        name=name,
        kind=raw.kind,
        part="" if entry is None else entry.record.sha256,
        parameters=parameters,
        alignment_id=raw.alignment_id,
        **place,
        invert=invert,
        top=_level(raw.top, "top", TOP_BASES, on_design),
        receives=_text(raw.receives) if raw.kind == OUTFALL else "",
    )
    return _outfall_level(project, node), entry


def _on_one_track(a: Node, b: Node) -> bool:
    return bool(a.alignment_id) and a.alignment_id == b.alignment_id


def _designs(project: ProjectState, a: Node, b: Node) -> Site:
    """The designs two nodes stand on."""
    held = {design: alignment_of(project, design) for design in {a.alignment_id, b.alignment_id} if design}
    return Site({design: alignment for design, alignment in held.items() if alignment is not None})


def _stood(project: ProjectState, a: Node, b: Node) -> tuple[PlacedNode, PlacedNode, Site]:
    """Two nodes in their places, and the designs they stand on."""
    site = _designs(project, a, b)
    placed = place_nodes({"a": a, "b": b}, site)
    return placed["a"], placed["b"], site


def refuse_long(project: ProjectState, link: Link, a: Node, b: Node) -> None:
    """A link longer than `MAX_LINK_M` is a slip of its places, and no view could draw it. Each step of a
    drag asks, so the link is laid out for it only where it may be that long."""
    if surely_within(link, a, b, _designs(project, a, b), MAX_LINK_M):
        return
    length = plan_length(link, *_stood(project, a, b))
    if length is not None and not length <= MAX_LINK_M:
        raise refuse(
            ErrorCode.BAD_PARAMS, "drainage.link_too_long", name=link.name, length=length, limit=MAX_LINK_M
        )


def _joined(project: ProjectState, link: Link, a: Node, b: Node) -> Link:
    """The link when its two nodes can hold it; refused otherwise."""
    if (link.kind == SECTION_DITCH or link.course == ALONG) and not _on_one_track(a, b):
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.not_on_one_track", name=link.name)
    if link.kind == SECTION_DITCH and abs(a.s - b.s) <= RANGE_EPS_M:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.same_station", name=link.name)
    refuse_long(project, link, a, b)
    return link


def _points(raw: wire.DrainageLinkSpecDTO, course: str) -> tuple[tuple[float, float], ...]:
    if not raw.points:
        return ()
    if raw.kind not in BENT_KINDS or course != STRAIGHT:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.no_points", kind=raw.kind)
    if len(raw.points) > MAX_POINTS:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.too_many_points", limit=MAX_POINTS)
    return tuple((_finite("points", e), _finite("points", n)) for e, n in raw.points)


def _culvert_of(project: ProjectState, structure_id: str) -> str:
    row = project.design.get(structure_id)
    if row is not None and row.kind == STRUCTURE_KIND and row.variant_id == project.active_variant_id():
        entry = structure_scene.family_of(project, structure_of(row.data))
        if entry is not None and entry.family.kind == CULVERT_KIND:
            return structure_id
    raise refuse(ErrorCode.NOT_FOUND, "drainage.unknown_culvert", id=structure_id)


def checked_link(
    project: ProjectState, raw: wire.DrainageLinkSpecDTO, name: str, nodes: Mapping[str, Node]
) -> tuple[Link, PartEntry | None]:
    """A link from its values, each checked, between two of `nodes`; refused with a keyed error."""
    if raw.kind not in LINK_KINDS:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.bad_kind", kind=raw.kind)
    for end in (raw.from_id, raw.to_id):
        if end not in nodes:
            raise refuse(ErrorCode.NOT_FOUND, "drainage.unknown_node", id=end)
    if raw.from_id == raw.to_id:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.same_ends")
    a, b = nodes[raw.from_id], nodes[raw.to_id]
    course = raw.course
    if not course:
        beside = DEFAULT_COURSE[raw.kind] == ALONG and _on_one_track(a, b) and not raw.points
        course = ALONG if beside or raw.kind == SECTION_DITCH else STRAIGHT
    if course not in COURSES or (raw.kind == SECTION_DITCH and course != ALONG):
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.bad_course", course=raw.course)
    forms = {SECTION_DITCH: (DITCH,), CULVERT: ()}.get(raw.kind, (raw.kind,))
    entry, parameters = _part(project, raw, forms)
    if entry is None and raw.kind in OWN_KINDS:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.part_needed", kind=raw.kind)
    side = ""
    if raw.kind == SECTION_DITCH:
        side = raw.side
        if side not in SIDES:
            raise refuse(ErrorCode.BAD_PARAMS, "drainage.bad_side", side=side)
    own = raw.kind in OWN_KINDS
    link = Link(
        name=name,
        kind=raw.kind,
        from_id=raw.from_id,
        to_id=raw.to_id,
        part="" if entry is None else entry.record.sha256,
        parameters=parameters,
        course=course,
        points=_points(raw, course),
        drop_from_m=_finite("drop_from_m", raw.drop_from_m, 0.0) if own else 0.0,
        drop_to_m=_finite("drop_to_m", raw.drop_to_m, 0.0) if own else 0.0,
        side=side,
        structure_id=_culvert_of(project, raw.structure_id) if raw.kind == CULVERT else "",
    )
    return _joined(project, link, a, b), entry


# --- rows -------------------------------------------------------------------------------------------------


def _embed(project: ProjectState, entry: PartEntry | None) -> set[RowKey]:
    if entry is None or entry.record.sha256 in project.definitions:
        return set()
    project.definitions[entry.record.sha256] = entry.record
    return {(DEFINITION, entry.record.sha256)}


def _new_row(project: ProjectState, item: Node | Link, row_id: str | None = None) -> RowKey:
    guid = str(new_id())
    if isinstance(item, Node):
        kind, data = NODE_KIND, drainage_rows.node_text(NodeRecord(guid, item))
    else:
        kind, data = LINK_KIND, drainage_rows.link_text(LinkRecord(guid, item))
    row = DesignRow(
        id=row_id or str(new_id()),
        kind=kind,
        parent=None,
        data=data,
        variant_id=project.active_variant_id(),
        lineage=str(new_id()),
        status=NEW,
    )
    project.design[row.id] = row
    return ENTITY, row.id


def _put(project: ProjectState, row: DesignRow, item: Node | Link) -> set[RowKey]:
    if isinstance(item, Node):
        data = drainage_rows.node_text(replace(drainage_rows.node_of(row.data), node=item))
    else:
        data = drainage_rows.link_text(replace(drainage_rows.link_of(row.data), link=item))
    if row.data == data:
        return set()
    project.design[row.id] = replace(row, data=data, status=status_after_edit(row.status))
    return {(ENTITY, row.id)}


def _nodes(project: ProjectState) -> dict[str, Node]:
    return {row.id: record.node for row, record in nodes_of(project)}


def _links(project: ProjectState) -> dict[str, Link]:
    return {row.id: record.link for row, record in links_of(project)}


def _id_result(project: ProjectState, row_id: str) -> dict[str, Any]:
    return msgspec.to_builtins(wire.DrainageIdResult(id=row_id, revision=project.revision))


def _ids_result(project: ProjectState, ids: Iterable[str]) -> dict[str, Any]:
    return msgspec.to_builtins(wire.DrainageIdsResult(ids=tuple(ids), revision=project.revision))


# --- the commands -------------------------------------------------------------------------------------------


@command("drainage.add_path", wire.DrainageAddPathParams, lambda req: "Add drainage")
def _add_path(session: Session, project: ProjectState, req: wire.DrainageAddPathParams) -> CommandOutcome:
    """Everything is checked before the first row is added."""
    count = len(req.nodes) + len(req.links)
    if not 0 < count <= MAX_ELEMENTS:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.element_count", limit=MAX_ELEMENTS)
    names, nodes = Names(project), _nodes(project)
    ids: dict[str, str] = {}
    new_nodes, new_links, entries = [], [], []
    for raw in req.nodes:
        if raw.id and (raw.id in nodes or raw.id in ids):
            raise refuse(ErrorCode.BAD_PARAMS, "drainage.id_taken", id=raw.id)
        node, entry = checked_node(project, raw, names.of(raw.name, raw.kind) if raw.kind in PREFIX else "")
        row_id = str(new_id())
        if raw.id:
            ids[raw.id] = row_id
        new_nodes.append((row_id, node))
        entries.append(entry)
    known = nodes | dict(new_nodes)
    for raw in req.links:
        ends = {name: ids.get(getattr(raw, name), getattr(raw, name)) for name in ("from_id", "to_id")}
        raw = msgspec.structs.replace(raw, **ends)
        name = names.of(raw.name, raw.kind) if raw.kind in PREFIX else ""
        link, entry = checked_link(project, raw, name, known)
        new_links.append((str(new_id()), link))
        entries.append(entry)
    keys: set[RowKey] = set()
    for entry in entries:
        keys |= _embed(project, entry)
    keys |= {_new_row(project, item, row_id) for row_id, item in (*new_nodes, *new_links)}
    result = wire.DrainageAddPathResult(
        node_ids=tuple(row_id for row_id, _node in new_nodes),
        link_ids=tuple(row_id for row_id, _link in new_links),
        revision=project.revision,
    )
    return msgspec.to_builtins(result), frozenset(keys)


@command("drainage.set_node", wire.DrainageSetNodeParams, lambda req: "Change a drainage node")
def _set_node(session: Session, project: ProjectState, req: wire.DrainageSetNodeParams) -> CommandOutcome:
    row = row_of(project, req.id, (NODE_KIND,))
    held = drainage_rows.node_of(row.data).node
    node, entry = checked_node(project, req.node, _text(req.node.name) or held.name)
    nodes = _nodes(project) | {row.id: node}
    for link in _links(project).values():
        if row.id in (link.from_id, link.to_id) and link.from_id in nodes and link.to_id in nodes:
            _joined(project, link, nodes[link.from_id], nodes[link.to_id])
    keys = _embed(project, entry) | _put(project, row, node)
    return _id_result(project, row.id), frozenset(keys)


@command("drainage.set_link", wire.DrainageSetLinkParams, lambda req: "Change a drainage link")
def _set_link(session: Session, project: ProjectState, req: wire.DrainageSetLinkParams) -> CommandOutcome:
    row = row_of(project, req.id, (LINK_KIND,))
    held = drainage_rows.link_of(row.data).link
    link, entry = checked_link(project, req.link, _text(req.link.name) or held.name, _nodes(project))
    keys = _embed(project, entry) | _put(project, row, link)
    return _id_result(project, row.id), frozenset(keys)


# --- insert a node -----------------------------------------------------------------------------------------


def _level_between(laid: LaidLink, node: Node, height: float, bases: set[str], site: Site) -> Level:
    """The level of a node on a link at `height`, of the kind both its neighbours have, so that one change
    moves all three alike; over the track where they differ."""
    if laid.link.kind == SECTION_DITCH:
        return Level(DITCH_LEVEL)
    if bases == {ABSOLUTE}:
        return Level(ABSOLUTE, height)
    if bases == {DITCH_LEVEL}:
        bottom = place_node(replace(node, invert=Level(DITCH_LEVEL)), site).invert
        if bottom is not None:
            return Level(DITCH_LEVEL, height - bottom)
    datum = place_node(node, site).datum
    assert datum is not None  # the node stands on its design
    return Level(TRACK, height - datum)


def _node_on(
    project: ProjectState, laid: LaidLink, ends: tuple[PlacedNode, PlacedNode], at_m: float, site: Site
) -> dict[str, Any]:
    """The place and the invert of a node on a laid link: on the design both its ends stand on where it lies
    beside it, else at the plan point. A link that follows the design has its stations, so its node stays
    there even where the laid line's chord leaves a tight curve."""
    point, station = laid.at(at_m)
    a, b = ends[0].node, ends[1].node
    design = a.alignment_id if _on_one_track(a, b) else ""
    alignment = alignment_of(project, design) if design else None
    if alignment is not None:
        foot, offset = project_xy(alignment, point[None, :2])
        s, y = float(foot[0]), float(offset[0])
        if math.isfinite(station):
            s = station
            y = a.y + (s - a.s) / (b.s - a.s) * (b.y - a.y) if laid.link.kind != SECTION_DITCH else y
        node = Node("", JOINT, alignment_id=design, s=s, y=y)
        placed = place_node(node, Site({design: alignment}))
        follows = math.isfinite(station)
        if placed.place is not None and (follows or math.dist(placed.place, point[:2]) < SAME_PLACE_M):
            bases = {a.invert.basis, b.invert.basis}
            level = _level_between(laid, node, float(point[2]), bases, site)
            invert = wire.DrainageLevelDTO(level.basis, level.value)
            return {"alignment_id": design, "s": s, "y": y, "invert": invert}
    level = wire.DrainageLevelDTO(ABSOLUTE, float(point[2]))
    return {"alignment_id": "", "e": float(point[0]), "n": float(point[1]), "invert": level}


def _split(laid: LaidLink, start: tuple[float, float], at_m: float) -> tuple[int, int]:
    """How many of a link's own points lie before and after a cut at `at_m`; one at the cut is the node."""
    places = np.array([start, *laid.link.points])
    at = np.cumsum(np.linalg.norm(np.diff(places, axis=0), axis=1))
    return int(np.sum(at < at_m - SAME_PLACE_M)), int(np.sum(at > at_m + SAME_PLACE_M))


def _placed(
    project: ProjectState, link_id: str, link: Link, req: wire.DrainageInsertNodeParams
) -> wire.DrainagePlacedDTO:
    """Where a node goes on a link as it lies now: at the request's distance, or nearest to its point."""
    network = narrowed(network_of(project, None), (), (link_id,))
    laid = network.layout.links.get(link_id)
    if laid is None or laid.length is None or laid.invert_from is None:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.cannot_split", name=link.name)
    if req.at_m is not None:
        at_m = _finite("at_m", req.at_m)
    elif req.e is not None and req.n is not None:
        end = min(LEAST_INSERT_M, 0.5 * laid.length)
        at_m = laid.nearest(_finite("e", req.e), _finite("n", req.n))
        at_m = min(max(at_m, end), laid.length - end)
    else:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.where_on_link", name=link.name)
    if not SAME_PLACE_M < at_m < laid.length - SAME_PLACE_M:
        raise refuse(
            ErrorCode.BAD_PARAMS, "drainage.off_the_link", name=link.name, at=at_m, length=laid.length
        )
    a, b = (network.layout.nodes[end] for end in (link.from_id, link.to_id))
    place = _node_on(project, laid, (a, b), at_m, network.site)
    before, after = _split(laid, a.place, at_m) if a.place is not None else (0, 0)
    return wire.DrainagePlacedDTO(**place, points_before=before, points_after=after)


@command("drainage.insert_node", wire.DrainageInsertNodeParams, lambda req: "Insert a drainage node")
def _insert_node(
    session: Session, project: ProjectState, req: wire.DrainageInsertNodeParams
) -> CommandOutcome:
    row = row_of(project, req.link_id, (LINK_KIND,))
    link = drainage_rows.link_of(row.data).link
    if link.kind == CULVERT:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.cannot_split", name=link.name)
    placed = _placed(project, row.id, link, req) if req.placed is None else req.placed
    names = Names(project)
    place = {name: getattr(placed, name) for name in ("alignment_id", "s", "y", "e", "n", "invert")}
    raw = msgspec.structs.replace(req.node, **place)
    node, entry = checked_node(project, raw, names.of(raw.name, raw.kind) if raw.kind in PREFIX else "")
    count = len(link.points)
    before = link.points[: max(0, min(placed.points_before, count))]
    after = link.points[count - max(0, min(placed.points_after, count - len(before))) :]
    if not node.alignment_id:
        link = replace(link, course=STRAIGHT)
    nodes = _nodes(project)
    if link.from_id in nodes and link.to_id in nodes:
        _joined(project, replace(link, points=before), nodes[link.from_id], node)
        _joined(project, replace(link, points=after), node, nodes[link.to_id])
    keys = _embed(project, entry)
    node_key = _new_row(project, node)
    down = replace(link, name=names.of("", link.kind), from_id=node_key[1], points=after, drop_from_m=0.0)
    link_key = _new_row(project, down)
    keys |= _put(project, row, replace(link, to_id=node_key[1], points=before, drop_to_m=0.0))
    result = wire.DrainageInsertNodeResult(node_key[1], link_key[1], project.revision)
    journal = {"placed": msgspec.to_builtins(placed)}
    return msgspec.to_builtins(result) | {JOURNAL_KEY: journal}, frozenset({*keys, node_key, link_key})


# --- the ditches of the sections ----------------------------------------------------------------------------


def _held_ditches(
    nodes: Mapping[str, Node], links: Mapping[str, Link], design: str, side: str
) -> list[tuple[float, float]]:
    """The station ranges of a design's ditch the network has on one side."""
    return [
        (nodes[link.from_id].s, nodes[link.to_id].s)
        for link in links.values()
        if link.kind == SECTION_DITCH
        and link.side == side
        and link.from_id in nodes
        and link.to_id in nodes
        and nodes[link.from_id].alignment_id == design
    ]


def _found_ditches(
    project: ProjectState,
    req: wire.DrainageFromSectionsParams,
    track: str,
    held: Mapping[str, list[tuple[float, float]]],
) -> list[wire.DrainageFoundDitchDTO]:
    """The stretches of ditch the design's corridor has and the network has not."""
    if req.side not in ("", *SIDES):
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.bad_side", side=req.side)
    limits = [None if v is None else _finite("s_from", v) for v in (req.s_from, req.s_to)]
    read = corridor_reads(project).get(req.alignment_id)
    if read is None:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.build_corridor", track=track)
    out = []
    seen = False
    for side, line in zip(SIDES, read.ditches, strict=True):
        if req.side not in ("", side):
            continue
        seen = seen or bool(line.runs())
        for stretch in stretches(line, held[side], *limits):
            upper, lower = line.at(stretch.upper), line.at(stretch.lower)
            assert upper is not None and lower is not None  # `stretches` gives only stations with a ditch
            out.append(wire.DrainageFoundDitchDTO(side, stretch.upper, upper[0], stretch.lower, lower[0]))
    if not seen:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.no_section_ditch", track=track)
    return out


def _given_ditches(
    project: ProjectState,
    req: wire.DrainageFromSectionsParams,
    held: Mapping[str, list[tuple[float, float]]],
) -> list[wire.DrainageFoundDitchDTO]:
    """The stretches a history step names, each checked, less those the network has."""
    out = []
    taken = {side: list(ranges) for side, ranges in held.items()}
    for ditch in req.ditches or ():
        if ditch.side not in SIDES:
            raise refuse(ErrorCode.BAD_PARAMS, "drainage.bad_side", side=ditch.side)
        for name in ("s_from", "y_from", "s_to", "y_to"):
            _finite(name, getattr(ditch, name))
        for station in (ditch.s_from, ditch.s_to):
            _on_design(project, req.alignment_id, station)
        lo, hi = sorted((ditch.s_from, ditch.s_to))
        if hi - lo <= RANGE_EPS_M:
            raise refuse(ErrorCode.BAD_PARAMS, "drainage.same_station", name=PREFIX[SECTION_DITCH])
        if any(min(pair) < hi and max(pair) > lo for pair in taken[ditch.side]):
            continue
        taken[ditch.side].append((lo, hi))
        out.append(ditch)
    return out


@command(
    "drainage.from_sections",
    wire.DrainageFromSectionsParams,
    lambda req: "Take the sections' ditches into the drainage",
)
def _from_sections(
    session: Session, project: ProjectState, req: wire.DrainageFromSectionsParams
) -> CommandOutcome:
    entry = project.design_entry(req.alignment_id)
    if entry is None or entry.variant_id != project.active_variant_id():
        raise refuse(ErrorCode.NOT_FOUND, "drainage.no_track", id=req.alignment_id)
    nodes, links, names = _nodes(project), _links(project), Names(project)
    held = {side: _held_ditches(nodes, links, req.alignment_id, side) for side in SIDES}
    if req.ditches is None:
        ditches = _found_ditches(project, req, entry.design.name, held)
    else:
        ditches = _given_ditches(project, req, held)
    joints: dict[str, dict[float, str]] = {side: {} for side in SIDES}
    for key, node in sorted(nodes.items()):
        if node.alignment_id == req.alignment_id and node.invert.basis == DITCH_LEVEL:
            joints[node.side][node.s] = key
    keys: set[RowKey] = set()
    ids: list[str] = []
    for ditch in ditches:
        at, ends = joints[ditch.side], []
        for station, offset in ((ditch.s_from, ditch.y_from), (ditch.s_to, ditch.y_to)):
            found = next((key for s, key in at.items() if abs(s - station) <= SAME_PLACE_M), None)
            if found is None:
                node = Node(
                    names.of("", JOINT),
                    JOINT,
                    alignment_id=req.alignment_id,
                    s=station,
                    y=offset,
                    invert=Level(DITCH_LEVEL),
                    top=Level(SURFACE),
                )
                row_key = _new_row(project, node)
                keys.add(row_key)
                found = at[station] = row_key[1]
                ids.append(found)
            ends.append(found)
        name = names.of("", SECTION_DITCH)
        row_key = _new_row(project, Link(name, SECTION_DITCH, *ends, course=ALONG, side=ditch.side))
        keys.add(row_key)
        ids.append(row_key[1])
    journal = {"ditches": [msgspec.to_builtins(ditch) for ditch in ditches]}
    return _ids_result(project, ids) | {JOURNAL_KEY: journal}, frozenset(keys)


# --- delete ------------------------------------------------------------------------------------------------


def _merged(node: Node, place: tuple[float, float] | None, up: Link, down: Link) -> Link:
    """The one link of the two at a node that goes. A corner of a ditch drawn through points stays one."""
    alike = ("kind", "part", "parameters", "course", "side", "structure_id")
    if any(getattr(up, name) != getattr(down, name) for name in alike) or up.from_id == down.to_id:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.cannot_join", name=node.name)
    points = (*up.points, *down.points)
    if up.kind in BENT_KINDS and up.course == STRAIGHT and place is not None:
        points = (*up.points, place, *down.points)
    return replace(up, to_id=down.to_id, points=points, drop_to_m=down.drop_to_m)


@command("drainage.delete", wire.DrainageDeleteParams, lambda req: "Delete drainage")
def _delete(session: Session, project: ProjectState, req: wire.DrainageDeleteParams) -> CommandOutcome:
    if not req.ids:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.nothing_to_delete")
    ids = [row_of(project, row_id, tuple(DRAINAGE_KINDS)).id for row_id in dict.fromkeys(req.ids)]
    nodes, before = _nodes(project), _links(project)
    links = {key: link for key, link in before.items() if key not in ids}
    places: Mapping[str, PlacedNode] = network_of(project, None).layout.nodes if req.join else {}
    passed: dict[str, list[tuple[float, float]]] = {}  # the places of the nodes that went, by joined link
    for node_id in (key for key in ids if key in nodes):
        into = [key for key, link in links.items() if link.to_id == node_id]
        out = [key for key, link in links.items() if link.from_id == node_id]
        if not into and not out:
            continue
        if not req.join:
            raise refuse(ErrorCode.BAD_PARAMS, "drainage.node_in_use", name=nodes[node_id].name)
        if len(into) != 1 or len(out) != 1:
            raise refuse(ErrorCode.BAD_PARAMS, "drainage.cannot_join", name=nodes[node_id].name)
        place = places[node_id].place
        links[into[0]] = _merged(nodes[node_id], place, links[into[0]], links.pop(out[0]))
        went = [] if place is None else [place]
        passed[into[0]] = passed.get(into[0], []) + passed.pop(out[0], []) + went
        ids.append(out[0])
    remaining = {key: node for key, node in nodes.items() if key not in ids}
    changed = {key: link for key, link in links.items() if link != before[key]}
    straightened = []
    for key, link in changed.items():
        a, b = remaining[link.from_id], remaining[link.to_id]
        _joined(project, link, a, b)
        stood = _stood(project, a, b)
        if any((away_from(link, *stood, place) or 0.0) > CORNER_M for place in passed[key]):
            straightened.append(key)
    keys: set[RowKey] = set()
    for key, link in changed.items():
        keys |= _put(project, project.design[key], link)
    for row_id in ids:
        project.design.pop(row_id, None)
    result = wire.DrainageDeleteResult(tuple(ids), project.revision, tuple(straightened))
    return msgspec.to_builtins(result), frozenset({*keys, *((ENTITY, row_id) for row_id in ids)})


# --- follow -----------------------------------------------------------------------------------------------


def _moved(project: ProjectState, change: SpanChange) -> Iterator[tuple[DesignRow, Node]]:
    span = follow.Span(change.alignment_id, change.before, change.delta)
    for _id, row in sorted(project.design.items()):
        if row.kind != NODE_KIND:
            continue
        node = drainage_rows.node_of(row.data).node
        if node.alignment_id == change.alignment_id:
            yield row, replace(node, s=follow.remap(node.s, span))


def follow_spans(project: ProjectState, spans: Iterable[SpanChange]) -> set[RowKey]:
    """Every node on an edited design, its station remapped through the edit. Its links follow it. Call it
    after the designs are stored."""
    keys: set[RowKey] = set()
    for change in tuple(spans):
        for row, node in list(_moved(project, change)):
            keys |= _put(project, row, node)
    return keys


def _command_handler(method: str) -> Any:
    """The feature map's handler of a command: the shared command path of `handlers.command_handler`."""

    def handle(session: Session, params: dict[str, Any] | None) -> Any:
        return handlers.command_handler(method)(session, params)

    return handle


handle_drainage_add_path = _command_handler("drainage.add_path")
handle_drainage_set_node = _command_handler("drainage.set_node")
handle_drainage_set_link = _command_handler("drainage.set_link")
handle_drainage_insert_node = _command_handler("drainage.insert_node")
handle_drainage_from_sections = _command_handler("drainage.from_sections")
handle_drainage_delete = _command_handler("drainage.delete")

"""The quantity engine's view of a session (T-211 B, ADR 0027 §1): `QuantityView` over the session's document
and caches.

`snapshot(project, heights)` takes every fact the engine reads on the event loop, at the document's current
history position, so that `quantities.compute` can run the engine in a worker thread while the session goes on
editing (the same detached view `checks.run` takes). The facts are plain data: the entities and their WBS
(T-210's effective WBS), the track designs with their stations, the built corridors, the placed objects, the
solved junctions (`junction_core`, cached by the junction cache) and the laid-out structures
(`structure_views`,
on the terrain's bare ground when there is one).

A structure's layout needs the terrain, so `heights` is the bare ground of the terrain stack current when the
request was ordered, or None without terrain (the layout then has no ground, as the structure views give it).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final

from coypu_design.cables.measures import Measure, measures_of
from coypu_design.cables.path import ALONG
from coypu_design.junctions import JunctionInfeasible
from coypu_design.placement import errors as placement_errors
from coypu_design.placement.assembly import Assembly, is_sha256, load_any
from coypu_design.placement.item import Item
from coypu_design.quantities.rules import DEFAULT_RULES, MeasureRules
from coypu_design.quantities.view import (
    CableFact,
    CorridorFact,
    EntityFact,
    JunctionFact,
    ObjectFact,
    StructureFact,
    TrackFact,
)
from coypu_design.wbs.template import WbsTemplate
from coypu_document import junction_rows, placement_rows
from coypu_document import settings as project_settings
from coypu_document.migrations import ALIGNMENT_DESIGN_KIND
from coypu_document.placement_rows import OBJECT_KIND
from coypu_model.anchor import LrsAnchor
from coypu_server import junction_core, structure_views, wbs_views
from coypu_server import sections as corridor_sections
from coypu_server.cable_scene import network_of
from coypu_server.design_commands import active_entry
from coypu_server.placement_catalogue import builtin, builtin_by_name, shipped
from coypu_server.session import ProjectState
from coypu_server.structure_scene import Heights

ITEM_KINDS: Final = ("item", "assembly")


def _text(value: object) -> str:
    """A mode, kind or enum as its wire text."""
    return str(getattr(value, "value", value))


def _is_generated(row: Any) -> bool:
    stored = wbs_views._stored(row)
    return stored is not None and stored.generated is not None


def entity_facts(project: ProjectState) -> tuple[EntityFact, ...]:
    variant = project.active_variant_id()
    nodes = {node.id: node.code for node in project.wbs}
    definitions = wbs_views._Definitions(project)
    found: list[EntityFact] = []
    for row in project.design.values():
        if row.variant_id != variant:
            continue
        subject = wbs_views._subject(project, row, nodes, definitions)
        found.append(
            EntityFact(
                entity_id=row.id,
                kind=row.kind,
                lineage=row.lineage,
                status=row.status,
                stage_id=row.stage_id,
                wbs_id=subject.wbs_id,
                generated=row.kind == ALIGNMENT_DESIGN_KIND and _is_generated(row),
            )
        )
    return tuple(found)


def track_facts(project: ProjectState) -> tuple[TrackFact, ...]:
    variant = project.active_variant_id()
    found: list[TrackFact] = []
    for row in project.design.values():
        if row.variant_id != variant or row.kind != ALIGNMENT_DESIGN_KIND or _is_generated(row):
            continue
        entry = active_entry(project, row.id)
        if entry is None:
            continue
        alignment = corridor_sections.design_alignment(project, entry)
        found.append(
            TrackFact(
                entity_id=row.id,
                mode=_text(entry.design.mode),
                station_from=float(alignment.station_start),
                station_to=float(alignment.station_end),
                junctions=junction_core.excluded_on(project, row.id),
            )
        )
    return tuple(found)


def corridor_facts(project: ProjectState, tracks: Sequence[TrackFact]) -> dict[str, CorridorFact]:
    found: dict[str, CorridorFact] = {}
    for track in tracks:
        entry = active_entry(project, track.entity_id)
        if entry is None:
            continue
        build = corridor_sections.current(project, track.entity_id)
        if build is None:
            continue
        design = corridor_sections.corridor_design(project, entry)
        found[track.entity_id] = CorridorFact(
            entity_id=track.entity_id, design=design, corridor=build.corridor
        )
    return found


def object_facts(project: ProjectState) -> tuple[ObjectFact, ...]:
    variant = project.active_variant_id()
    found: list[ObjectFact] = []
    for row in project.design.values():
        if row.variant_id != variant or row.kind != OBJECT_KIND:
            continue
        record = placement_rows.record_of(row)
        assert isinstance(record, placement_rows.ObjectRecord)
        placement = record.placement
        anchored = isinstance(placement, LrsAnchor)
        found.append(
            ObjectFact(
                entity_id=row.id,
                ref=record.ref,
                parameters=dict(record.parameters),
                track_id=placement.alignment_id if anchored else None,
                station=float(placement.s) if anchored else None,
            )
        )
    return tuple(found)


def junction_facts(project: ProjectState) -> tuple[JunctionFact, ...]:
    """The solved junctions of the active variant. A junction flagged by its mode, or refused by the solver,
    has no geometry and no measure."""
    found: list[JunctionFact] = []
    for junction_id, (_row, record) in junction_core.rows(project).items():
        if record.status == junction_rows.FLAGGED:
            continue
        try:
            solved = junction_core.solve_record(project, junction_id, record)
        except JunctionInfeasible:
            continue
        family = solved.family.family
        found.append(
            JunctionFact(
                entity_id=junction_id,
                family_name=family.name,
                junction_kind=_text(family.kind),
                mode=_text(family.mode),
                track_id=solved.placement.main,
                station=float(solved.placement.station),
                main=solved.main,
                components=solved.solution.components,
                extent=record.extent,
            )
        )
    return tuple(found)


def structure_facts(project: ProjectState, heights: Heights | None) -> tuple[StructureFact, ...]:
    """The shown structures of the active variant with their layouts (T-195)."""
    found: list[StructureFact] = []
    for alignment_id, entry in junction_core.active_designs(project).items():
        for item in structure_views.placed_on(project, alignment_id, heights):
            layout = structure_views.layout_of(item, heights)
            if layout is None:
                continue
            found.append(
                StructureFact(
                    entity_id=item.row.id,
                    family=item.entry.family,
                    track_id=alignment_id,
                    mode=_text(entry.design.mode),
                    s_from=float(item.record.s_from),
                    s_to=float(item.record.s_to),
                    params=dict(item.params),
                    layout=layout,
                )
            )
    return tuple(sorted(found, key=lambda fact: fact.entity_id))


def cable_facts(project: ProjectState, heights: Heights | None) -> tuple[CableFact, ...]:
    """The pieces of the variant's cable routes and its cables, laid out and measured (T-282)."""
    network = network_of(project, heights)
    if not network.rows:
        return ()
    found: list[CableFact] = []
    for route_id, path in network.paths.items():
        for stretch in path.stretches:
            piece = stretch.piece
            along = bool(piece.alignment_id)
            ends = sorted((piece.s_from, piece.s_to if piece.kind == ALONG else piece.s_from))
            found.append(
                CableFact(
                    entity_id=route_id,
                    source=stretch.type.name,
                    measures=measures_of(stretch),
                    attributes={"form": stretch.form, "route_type": stretch.type.name},
                    track_id=piece.alignment_id if along else None,
                    s_from=float(ends[0]) if along else None,
                    s_to=float(ends[1]) if along else None,
                )
            )
    for fact in network.facts():
        cable = fact.cable
        found.append(
            CableFact(
                entity_id=fact.id,
                source=cable.system,
                measures=(Measure(f"laid.{cable.system}.length", "length", fact.run.length_m),),
                attributes={"system": cable.system, "cable_type": cable.type, "cores": cable.cores},
            )
        )
    return tuple(found)


def measure_rules(project: ProjectState) -> MeasureRules:
    """The project's measuring rules (T-322): its settings, else their defaults."""
    settings = project.settings
    return MeasureRules(
        project_settings.choice(settings, project_settings.FILL_FROM),
        project_settings.choice(settings, project_settings.BALLAST_SLEEPERS),
    )


def definitions_of(project: ProjectState) -> tuple[dict[str, Item | Assembly], dict[tuple[str, str], str]]:
    """The project's own items and assemblies parsed, by SHA-256, and the SHA-256 of each by its kind and name
    (the first, by SHA-256, when two share one)."""
    parsed: dict[str, Item | Assembly] = {}
    names: dict[tuple[str, str], str] = {}
    for held in sorted(project.definitions.values(), key=lambda held: held.sha256):
        if held.kind not in ITEM_KINDS:
            continue
        parsed[held.sha256] = load_any(held.text, source=held.name, shipped=shipped())
        names.setdefault((held.kind, held.name), held.sha256)
    return parsed, names


@dataclass(frozen=True, eq=False)
class DocumentView:
    """The engine's facts of one variant, taken at one history position (see the module)."""

    history: int
    nodes: Mapping[str, str]
    template: WbsTemplate | None
    entity_list: tuple[EntityFact, ...]
    track_list: tuple[TrackFact, ...]
    corridor_map: Mapping[str, CorridorFact]
    object_list: tuple[ObjectFact, ...]
    junction_list: tuple[JunctionFact, ...]
    structure_list: tuple[StructureFact, ...]
    cable_list: tuple[CableFact, ...] = ()
    parsed: Mapping[str, Item | Assembly] = field(default_factory=dict)
    names: Mapping[tuple[str, str], str] = field(default_factory=dict)
    rules: MeasureRules = DEFAULT_RULES

    @property
    def history_position(self) -> int:
        return self.history

    @property
    def wbs_nodes(self) -> dict[str, str]:
        return dict(self.nodes)

    @property
    def wbs_template(self) -> WbsTemplate | None:
        return self.template

    @property
    def measure_rules(self) -> MeasureRules:
        return self.rules

    def entities(self) -> Sequence[EntityFact]:
        return self.entity_list

    def tracks(self) -> Sequence[TrackFact]:
        return self.track_list

    def corridor(self, entity_id: str) -> CorridorFact | None:
        return self.corridor_map.get(entity_id)

    def objects(self) -> Sequence[ObjectFact]:
        return self.object_list

    def junctions(self) -> Sequence[JunctionFact]:
        return self.junction_list

    def structures(self) -> Sequence[StructureFact]:
        return self.structure_list

    def cables(self) -> Sequence[CableFact]:
        return self.cable_list

    def definition(self, sha256: str) -> Item | Assembly:
        if sha256 in self.parsed:
            return self.parsed[sha256]
        if sha256 in builtin():
            return builtin()[sha256].definition
        raise KeyError(sha256)

    def resolve(self, kind: str, ref: str) -> tuple[str, Item | Assembly]:
        if is_sha256(ref):
            return ref, self.definition(ref)
        own = self.names.get((kind, ref))
        if own is not None:
            return own, self.definition(own)
        entry = builtin_by_name(kind, ref)
        if entry is None:
            raise placement_errors.PlacementError(
                placement_errors.MISSING_PART, f"no {kind} is named '{ref}'", ref=ref, kind=kind
            )
        return entry.record.sha256, entry.definition


def snapshot(project: ProjectState, heights: Heights | None = None) -> DocumentView:
    """The engine's view of the project's active variant, taken now (call it on the event loop)."""
    tracks = track_facts(project)
    parsed, names = definitions_of(project)
    return DocumentView(
        history=project.history_cursor,
        nodes={node.id: node.code for node in project.wbs},
        template=wbs_views._active(project),
        entity_list=entity_facts(project),
        track_list=tracks,
        corridor_map=corridor_facts(project, tracks),
        object_list=object_facts(project),
        junction_list=junction_facts(project),
        structure_list=structure_facts(project, heights),
        cable_list=cable_facts(project, heights),
        parsed=parsed,
        names=names,
        rules=measure_rules(project),
    )


__all__ = ["DocumentView", "snapshot"]

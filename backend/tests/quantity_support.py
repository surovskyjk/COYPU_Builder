"""The test side of the quantity engine (T-211 Part A): the Kralupy model built in process, and a
`QuantityView` over its project. The server's view is Part B; this file reads the project's own rows, so
Part A's tests do not wait for it.

The model follows `tests/fixtures/recipes/kralupy_smoke`: the open Kralupy LandXML, a derived track, a section
assignment (a single-track section, then a double-track one bound to the other track), a synthetic ground over
the track, and a generator array of catenary masts. Nothing here comes from a survey: the ground is the
repository's synthetic terrain, and the sections are the synthetic built-in examples.
"""

from __future__ import annotations

import csv
import hashlib
import itertools
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

import numpy as np

from coypu_design.corridor import plan_centreline
from coypu_design.placement import errors as placement_errors
from coypu_design.placement.assembly import Assembly, is_sha256, load_any
from coypu_design.placement.item import Item
from coypu_design.quantities.rules import DEFAULT_RULES, MeasureRules
from coypu_design.quantities.view import (
    CorridorFact,
    EntityFact,
    JunctionFact,
    ObjectFact,
    StructureFact,
    TrackFact,
)
from coypu_design.sections.evaluate import CorridorDesign
from coypu_design.sections.sweep import sweep
from coypu_document import placement_rows
from coypu_document.design_tables import DesignRow
from coypu_document.migrations import ALIGNMENT_DESIGN_KIND
from coypu_document.placement_rows import OBJECT_KIND
from coypu_model.anchor import LrsAnchor
from coypu_server import junction_core, quantity_view, wbs_views
from coypu_server import sections as corridor_sections
from coypu_server.design_commands import active_entry
from coypu_server.inproc import InProcessSession
from coypu_server.placement_catalogue import builtin, builtin_by_name
from coypu_server.quantity_view import measure_rules
from coypu_server.sections import builtin_sections, design_alignment
from coypu_server.session import ProjectState
from e2e.steps import write_synthetic_ground
from test_sections import LOADER, straight, whole

FIXTURES = Path(__file__).resolve().parent / "fixtures"
KRALUPY_XML = FIXTURES / "kralupy" / "kralupy_neratovice_092.xml"
CRS = "EPSG:5514"
SECTION_SINGLE = "heavy_rail_ballasted_single"
SECTION_DOUBLE = "heavy_rail_ballasted_double"
CORRIDOR_SPACING_M = 5.0
CATENARY_S_FROM = 3900.0
CATENARY_S_TO = 6200.0
CATENARY_SPACING_M = 50.0
SINGLE_TO = 9000.0
DOUBLE_TO = 17000.0
# A parallel track (T-244) on the reference's left, over a partial extent of the reference's stations.
PARALLEL_SPACING_M = 4.0
PARALLEL_FROM_M = 4000.0
PARALLEL_TO_M = 12200.0


def section_sha(name: str) -> str:
    """The SHA-256 of a built-in section's file bytes, by the file's stem."""
    for listed in builtin_sections():
        if listed.name == f"{name}.yaml" and listed.text is not None:
            return hashlib.sha256(listed.text.encode("utf-8")).hexdigest()
    raise KeyError(name)


@dataclass
class Model:
    """A built model: its session (closed with `close`), its track, the track's design, and the parallel
    track derived from the design (T-244) with its own section and corridor."""

    session: InProcessSession
    track_id: str
    design_id: str
    parallel_id: str

    @property
    def project(self) -> ProjectState:
        project = self.session.project
        assert project is not None
        return project

    def view(self, heights: Any = None) -> ServerView:
        return ServerView(self.project, heights)

    def call(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        return self.session.call(method, params)

    def close(self) -> None:
        self.session.close()


def build_kralupy(
    tmp_path: Path,
    *,
    catenary: str | None = "catenary_mast_h",
    catenary_to: float = CATENARY_S_TO,
    double: bool = True,
) -> Model:
    """The Kralupy model. Its design has the regions: the single-track section from 1 000 m to 9 000 m, then
    (when `double`) the double-track section to 17 000 m, bound to the track itself. A parallel track 4 m to
    the left, over the reference's stations 4 000 m to 12 000 m, carries the single-track section over its own
    extent. When `catenary` names an item or assembly, a generator array of it runs from 3 900 m to
    `catenary_to` at 50 m on the design. Both corridors are swept at 5 m."""
    session = InProcessSession()
    session.new_project(crs=CRS)
    track = session.call("import.landxml", {"path": str(KRALUPY_XML)})["alignments"][0]["alignment_id"]
    design = session.call("design.derive", {"alignment_id": track})["design_id"]
    parallel = session.call(
        "design.add_parallel",
        {
            "reference_id": design,
            "side": 1,
            "rule": {"d": PARALLEL_SPACING_M},
            "extent": {"station_from": PARALLEL_FROM_M, "station_to": PARALLEL_TO_M},
        },
    )["design_id"]
    project = session.project
    assert project is not None
    plans = []
    for design_id in (design, parallel):
        entry = active_entry(project, design_id)
        assert entry is not None
        plans.append(plan_centreline(design_alignment(project, entry)))
    plan = np.vstack(plans)
    bbox = (
        float(plan[:, 0].min()),
        float(plan[:, 1].min()),
        float(plan[:, 0].max()),
        float(plan[:, 1].max()),
    )
    ground = write_synthetic_ground(tmp_path / "synthetic_ground.xml", bbox)
    session.call(
        "import.run",
        {
            "path": str(ground),
            "kind": "terrain",
            "format_id": "landxml-surface",
            "settings": {"horizontal_crs": CRS},
            "name": "synthetic ground",
            "attribution": "synthetic test terrain",
            "licence": "CC0",
        },
    )
    regions: list[dict[str, Any]] = [
        {
            "station_from": 1000.0,
            "station_to": SINGLE_TO if double else DOUBLE_TO,
            "section_ref": section_sha(SECTION_SINGLE),
            "bindings": {},
            "parameter_overrides": {},
        }
    ]
    if double:
        regions.append(
            {
                "station_from": SINGLE_TO,
                "station_to": DOUBLE_TO,
                "section_ref": section_sha(SECTION_DOUBLE),
                "bindings": {"other_track": track},
                "parameter_overrides": {},
            }
        )
    session.call("section.assign", {"design_id": design, "regions": regions})
    parallel_entry = active_entry(project, parallel)
    assert parallel_entry is not None
    parallel_alignment = design_alignment(project, parallel_entry)
    session.call(
        "section.assign",
        {
            "design_id": parallel,
            "regions": [
                {
                    "station_from": float(parallel_alignment.station_start),
                    "station_to": float(parallel_alignment.station_end),
                    "section_ref": section_sha(SECTION_SINGLE),
                    "bindings": {},
                    "parameter_overrides": {},
                }
            ],
        },
    )
    if catenary is not None:
        session.call(
            "generator.create",
            {
                "kind": "array",
                "ref": catenary,
                "spec": {
                    "kind": "array",
                    "alignment": design,
                    "s_from": CATENARY_S_FROM,
                    "s_to": catenary_to,
                    "spacing": CATENARY_SPACING_M,
                },
                "parameters": {},
                "name": "catenary",
            },
        )
    session.call("corridor.build", {"design_id": design, "spacing_m": CORRIDOR_SPACING_M})
    session.call("corridor.build", {"design_id": parallel, "spacing_m": CORRIDOR_SPACING_M})
    session.settle()
    return Model(session, track, design, parallel)


def _is_generated(row: DesignRow) -> bool:
    stored = wbs_views._stored(row)
    return stored is not None and stored.generated is not None


class ServerView:
    """A `QuantityView` over the active variant of one project, read the way the server reads it: the
    effective WBS facts of `wbs_views`, the current corridors of `sections.current`, and the object rows of
    `placement_rows`."""

    def __init__(self, project: ProjectState, heights: Any = None) -> None:
        self._project = project
        self._heights = heights
        self._variant = project.active_variant_id()
        self._rows = [row for row in project.design.values() if row.variant_id == self._variant]
        self._nodes = {node.id: node.code for node in project.wbs}
        self._definitions = wbs_views._Definitions(project)
        self._parsed: dict[str, Item | Assembly] = {}

    @property
    def history_position(self) -> int:
        return self._project.history_cursor

    @property
    def wbs_nodes(self) -> dict[str, str]:
        return dict(self._nodes)

    @property
    def wbs_template(self) -> Any:
        return wbs_views._active(self._project)

    @property
    def measure_rules(self) -> MeasureRules:
        return measure_rules(self._project)

    def entities(self) -> list[EntityFact]:
        found: list[EntityFact] = []
        for row in self._rows:
            subject = wbs_views._subject(self._project, row, self._nodes, self._definitions)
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
        return found

    def tracks(self) -> list[TrackFact]:
        found: list[TrackFact] = []
        for row in self._rows:
            if row.kind != ALIGNMENT_DESIGN_KIND or _is_generated(row):
                continue
            entry = active_entry(self._project, row.id)
            if entry is None:
                continue
            alignment = design_alignment(self._project, entry)
            stored = wbs_views._stored(row)
            assert stored is not None
            found.append(
                TrackFact(
                    entity_id=row.id,
                    mode=str(stored.design.mode),
                    station_from=float(alignment.station_start),
                    station_to=float(alignment.station_end),
                    junctions=junction_core.excluded_on(self._project, row.id),
                )
            )
        return found

    def corridor(self, entity_id: str) -> CorridorFact | None:
        entry = active_entry(self._project, entity_id)
        if entry is None:
            return None
        build = corridor_sections.current(self._project, entity_id)
        if build is None:
            return None
        design = corridor_sections.corridor_design(self._project, entry)
        return CorridorFact(entity_id=entity_id, design=design, corridor=build.corridor)

    def junctions(self) -> list[JunctionFact]:
        return list(quantity_view.junction_facts(self._project))

    def structures(self) -> list[StructureFact]:
        return list(quantity_view.structure_facts(self._project, self._heights))

    def cables(self) -> list:
        return list(quantity_view.cable_facts(self._project, self._heights))

    def objects(self) -> list[ObjectFact]:
        found: list[ObjectFact] = []
        for row in self._rows:
            if row.kind != OBJECT_KIND:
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
        return found

    def definition(self, sha256: str) -> Item | Assembly:
        if sha256 not in self._parsed:
            held = self._project.definitions.get(sha256)
            if held is not None:
                self._parsed[sha256] = load_any(held.text, source=held.name)
            elif sha256 in builtin():
                self._parsed[sha256] = builtin()[sha256].definition
            else:
                raise KeyError(sha256)
        return self._parsed[sha256]

    def resolve(self, kind: str, ref: str) -> tuple[str, Item | Assembly]:
        if is_sha256(ref):
            return ref, self.definition(ref)
        own = sorted(
            (held for held in self._project.definitions.values() if held.name == ref and held.kind == kind),
            key=lambda held: held.sha256,
        )
        if own:
            return own[0].sha256, self.definition(own[0].sha256)
        entry = builtin_by_name(kind, ref)
        if entry is None:
            raise placement_errors.PlacementError(
                placement_errors.MISSING_PART, f"no {kind} is named '{ref}'", ref=ref, kind=kind
            )
        return entry.record.sha256, entry.definition


SLAB_SECTION = """\
schema: coypu/section/1
name: synthetic_slab
mode: heavy_rail
parameters:
  depth: 0.5 m
components:
  - id: ballast
    side: both
    plane: level
    points:
      - {code: ballast_shoulder, dx: 1 m, dy: 0 m}
      - {code: ballast_toe, dx: 1 m, dy: -depth}
areas:
  - code: ballast
    points: [ballast_shoulder, ballast_toe, ballast_toe, ballast_shoulder]
quantities:
  rail_length: 2 * length
  sleepers: length / 0.6 m
daylight:
  from: ballast_toe
  max_reach_m: 60
  sample_spacing_m: 0.5
  topsoil_depth: 0.2 m
  cut: {slope: "1:1.5"}
  fill: {slope: "1:1.5"}
"""
# A synthetic section: a 2 m wide, 0.5 m deep ballast rectangle (1 m half-width on each side), and two
# quantities. Its numbers are round examples, not a standard.

SLAB_TRACK = "design-1"
SLAB_LENGTH_M = 1000.0
SLAB_GROUND_M = 190.0


def exported_totals(path: Path) -> dict[str, float]:
    """The value of each quantity code in the CSV report `path`, from its table of the whole project."""
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    start = lines.index("Quantity code,Dimension,Unit,Quantity,Records") + 1
    return {row[0]: float(row[3]) for row in csv.reader(itertools.takewhile(bool, lines[start:]))}


def flat_ground(e, n):  # type: ignore[no-untyped-def]
    return np.full(len(e), SLAB_GROUND_M), np.zeros(len(e), dtype=np.int16)


def item_definition(name: str) -> Item | Assembly:
    """A catalogue item or assembly loaded from the placement catalogue by its file stem."""
    text = (
        resources.files("coypu_design.placement")
        .joinpath("catalogue", f"{name}.yaml")
        .read_text(encoding="utf-8")
    )
    return load_any(text, source=f"{name}.yaml")


@dataclass
class SyntheticView:
    """A `QuantityView` over facts a test writes down: the protocol's own shape, without a project."""

    entity_facts: tuple[EntityFact, ...] = ()
    track_facts: tuple[TrackFact, ...] = ()
    corridor_facts: dict[str, CorridorFact] = field(default_factory=dict)
    object_facts: tuple[ObjectFact, ...] = ()
    junction_facts: tuple[JunctionFact, ...] = ()
    structure_facts: tuple[StructureFact, ...] = ()
    items: dict[str, Item | Assembly] = field(default_factory=dict)
    nodes: dict[str, str] = field(default_factory=dict)
    template: Any = None
    position: int = 1
    rules: MeasureRules = DEFAULT_RULES

    @property
    def history_position(self) -> int:
        return self.position

    @property
    def wbs_nodes(self) -> dict[str, str]:
        return dict(self.nodes)

    @property
    def wbs_template(self) -> Any:
        return self.template

    @property
    def measure_rules(self) -> MeasureRules:
        return self.rules

    def entities(self) -> list[EntityFact]:
        return list(self.entity_facts)

    def tracks(self) -> list[TrackFact]:
        return list(self.track_facts)

    def corridor(self, entity_id: str) -> CorridorFact | None:
        return self.corridor_facts.get(entity_id)

    def objects(self) -> list[ObjectFact]:
        return list(self.object_facts)

    def junctions(self) -> list[JunctionFact]:
        return list(self.junction_facts)

    def structures(self) -> list[StructureFact]:
        return list(self.structure_facts)

    def cables(self) -> list:
        return []

    def definition(self, sha256: str) -> Item | Assembly:
        if sha256 not in self.items:
            raise KeyError(sha256)
        return self.items[sha256]

    def resolve(self, kind: str, ref: str) -> tuple[str, Item | Assembly]:
        for sha256, definition in self.items.items():
            if sha256 == ref or definition.name == ref:
                return sha256, definition
        raise placement_errors.PlacementError(
            placement_errors.MISSING_PART, f"no {kind} is named '{ref}'", ref=ref, kind=kind
        )


def slab_view(
    section_text: str = SLAB_SECTION,
    *,
    length: float = SLAB_LENGTH_M,
    spacing_m: float = 10.0,
    objects: tuple[ObjectFact, ...] = (),
    items: dict[str, Item | Assembly] | None = None,
) -> SyntheticView:
    """A view of one straight track of `length` metres, with `section_text` over all of it, its corridor
    swept at `spacing_m` on flat ground, and the given objects."""
    alignment = straight(length, 200.0)
    section = LOADER.load(section_text, source="slab.yaml")
    design = CorridorDesign(alignment, (whole(alignment, section),), heights=flat_ground)
    corridor = sweep(design, spacing_m=spacing_m)
    entities = [EntityFact(SLAB_TRACK, "alignment_design", "base", None, None, None, False)]
    entities.extend(EntityFact(item.entity_id, "object", "base", None, None, None, False) for item in objects)
    return SyntheticView(
        entity_facts=tuple(entities),
        track_facts=(TrackFact(SLAB_TRACK, "heavy_rail", alignment.station_start, alignment.station_end),),
        corridor_facts={SLAB_TRACK: CorridorFact(SLAB_TRACK, design, corridor)},
        object_facts=objects,
        items=items or {},
    )

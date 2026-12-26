"""The rule packs and the checks as the server serves them (T-189, ADR 0021).

- The built-in packs are `coypu_design.rules`' package data, read through `importlib.resources`. A project's
  own packs are in its `definition` table, by hash. A loaded pack is kept by hash: the hash names the text.
- `SessionView` is the `DocumentView` the checks read: the designs of the active variant, taken on the event
  loop, and their evaluations from the session's cache, which a worker thread may read too. Its objects
  (T-203) are built by `check_objects` on the event loop; a full run takes them detached when the view is
  made. It holds the project's imported alignments too, with the kink threshold of the project's settings,
  for the check of heading kinks (T-256).
- The rule packs bundled in `coypu_design/packs/` are read here too (T-285), and an active pack is read as it
  stands on the project's date (`rules.date`).
- `live` runs the span-local checks after a design command's commit, on the command's spans, and gives the
  reply's `checks`. After a placement, generator or structure command (T-203) the span is also each touched
  object's station ranges, before and after the command, on every design it comes near.

This module imports nothing of `commands`, so `commands.run` can call it.
"""

from __future__ import annotations

import datetime
import logging
import math
import threading
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources
from importlib.resources.abc import Traversable
from typing import TYPE_CHECKING, Any, Final

import msgspec

from coypu_design.alignment.alignment_design import AlignmentDesign, Evaluation, Infeasible
from coypu_design.cables.checks import CableView
from coypu_design.checks import CheckObject, CheckResult, Issue, JunctionExtent
from coypu_design.checks import run as run_checks
from coypu_design.checks.cables import FAMILY as CABLE_FAMILY
from coypu_design.checks.drainage import FAMILY as DRAINAGE_FAMILY
from coypu_design.checks.objects import CrossingRecord, WidthSpan, prefetch
from coypu_design.drainage.checks import DrainageView
from coypu_design.message_keys import MESSAGES as DESIGN_MESSAGES
from coypu_design.rules import CATALOGUE, RulePack, load_pack, pack_hash
from coypu_design.sections.sweep import Corridor
from coypu_document import coypub, definitions, migrations
from coypu_document import settings as project_settings
from coypu_document.recorder import ENTITY, RowKey
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.messages import render
from coypu_params import DefinitionError
from coypu_protocol import messages as wire
from coypu_server import check_objects, crossing_records, junction_core
from coypu_server.design_cache import evaluation_of
from coypu_server.session import DesignEntry, ProjectState

if TYPE_CHECKING:
    from coypu_server.cable_scene import CableNetwork
    from coypu_server.drainage_scene import DrainageNetwork

LOG = logging.getLogger(__name__)
RULES_PACKAGE: Final = "coypu_design.rules"
DEFINITION_KIND: Final = "rules"
DEFINITION_VERSION: Final = "1"
SUFFIXES: Final = (".yaml", ".yml")
BUILTIN: Final = "builtin"
BUNDLED: Final = "bundled"
PROJECT: Final = "project"
BUNDLED_PACKAGE: Final = "coypu_design"
BUNDLED_FOLDER: Final = "packs"
RULES_FOLDER: Final = "rules"

_PACKS: dict[str, RulePack] = {}
_PACKS_LOCK = threading.Lock()


# --- the packs --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class CataloguePack:
    """One pack file shipped with the application: its text and hash, and the loaded pack or the error."""

    file: str
    text: str
    hash: str
    pack: RulePack | None
    error: str | None


@lru_cache(maxsize=1)
def builtin_packs() -> tuple[CataloguePack, ...]:
    """The example packs shipped in `coypu_design.rules/catalogue`, by file name."""
    return _pack_files(resources.files(RULES_PACKAGE) / CATALOGUE)


@lru_cache(maxsize=1)
def bundled_packs() -> tuple[CataloguePack, ...]:
    """The rule packs of the catalogue packs bundled in `coypu_design/packs/` (T-285), by folder name."""
    root = resources.files(BUNDLED_PACKAGE) / BUNDLED_FOLDER
    if not root.is_dir():
        return ()
    folders = sorted((entry for entry in root.iterdir() if entry.is_dir()), key=lambda entry: entry.name)
    rules = [folder / RULES_FOLDER for folder in folders]
    return tuple(pack for folder in rules if folder.is_dir() for pack in _pack_files(folder))


def _pack_files(folder: Traversable) -> tuple[CataloguePack, ...]:
    found: list[CataloguePack] = []
    for item in sorted(folder.iterdir(), key=lambda entry: entry.name):
        if not item.name.endswith(SUFFIXES):
            continue
        text = item.read_bytes().decode("utf-8")
        try:
            pack = load_pack(text, source=item.name)
        except DefinitionError as error:
            found.append(CataloguePack(item.name, text, pack_hash(text), None, str(error)))
            continue
        _remember(pack)
        found.append(CataloguePack(item.name, text, pack.hash, pack, None))
    return tuple(found)


def _remember(pack: RulePack) -> None:
    with _PACKS_LOCK:
        _PACKS[pack.hash] = pack


def builtin_by_hash(digest: str) -> CataloguePack | None:
    return next((item for item in builtin_packs() if item.hash == digest and item.pack is not None), None)


def shipped_by_hash(digest: str) -> CataloguePack | None:
    """The built-in or bundled pack with this hash, or None."""
    shipped = (*builtin_packs(), *bundled_packs())
    return next((item for item in shipped if item.hash == digest and item.pack is not None), None)


def definition_record(pack: RulePack, text: str) -> definitions.DefinitionRecord:
    return definitions.record_of(DEFINITION_KIND, pack.name, DEFINITION_VERSION, text)


def store_pack(project: ProjectState, pack: RulePack, text: str) -> None:
    """Write a pack's text into the project's `definition` table (ADR 0014 §4), once per hash."""
    if project.working is None:
        raise ValueError("the project has no working copy")
    definitions.write_definition(project.working.open(), definition_record(pack, text))
    _remember(pack)


def pack_by_hash(project: ProjectState, digest: str) -> RulePack | None:
    """The pack with this hash: the one loaded already, a built-in or bundled one, or the project's stored
    text."""
    with _PACKS_LOCK:
        found = _PACKS.get(digest)
    if found is not None:
        return found
    shipped = shipped_by_hash(digest)
    if shipped is not None:
        return shipped.pack
    if project.working is None:
        return None
    for record in definitions.read_definitions(project.working.open(), DEFINITION_KIND):
        if record.sha256 != digest:
            continue
        try:
            pack = load_pack(record.text, source=record.name)
        except DefinitionError:
            return None
        _remember(pack)
        return pack
    return None


def rules_day(project: ProjectState) -> datetime.date:
    """The date the project's packs are read at: its own, else today."""
    return project_settings.rules_date(project.settings, datetime.date.today())


def active_packs(project: ProjectState) -> dict[str, RulePack]:
    """The active pack of each mode that has one, as it stands on the project's date (T-285)."""
    day = rules_day(project)
    found: dict[str, RulePack] = {}
    for mode, digest in project.rules.active:
        pack = pack_by_hash(project, digest)
        if pack is not None and mode in pack.modes:
            found[mode] = pack.at(day)
    return found


# --- the document view ------------------------------------------------------------------------------------


def active_designs(project: ProjectState) -> dict[str, DesignEntry]:
    """The alignment designs of the active variant, by id (as `design_commands.active_designs`)."""
    variant_id = project.active_variant_id()
    return {
        design_id: entry
        for design_id, entry in sorted(project.alignment_designs().items())
        if entry.variant_id == variant_id
    }


@dataclass
class SessionView:
    """The designs of the active variant as the checks read them. The entries are taken on the event loop;
    the evaluations come from the session's cache, so a worker thread can read them."""

    project: ProjectState
    entries: Mapping[str, DesignEntry]
    references: Mapping[str, str]
    revision: int
    _evaluations: dict[str, Evaluation | None] = field(default_factory=dict)
    snapshot: tuple[CheckObject, ...] | None = None
    corridor_snapshot: dict[str, Corridor | None] | None = None
    corridor_reasons: dict[str, str] | None = None  # why a design has no current corridor (T-317)
    junction_extents: tuple[JunctionExtent, ...] = ()
    imports: Mapping[str, Alignment] = field(default_factory=dict)  # the imported alignments, by id (T-256)
    kink_deg: float | None = None  # the project's kink threshold; None for the default (T-256)
    crossing_records: tuple[CrossingRecord, ...] = ()  # the level crossings placed by rule (T-285)
    widths: Mapping[str, tuple[WidthSpan, ...]] = field(default_factory=dict)  # the roads' widths (T-285)
    cable_network: CableNetwork | None = None  # the cables a full run checks (T-317)
    drainage_network: DrainageNetwork | None = None  # the drainage a full run checks (T-330)

    def design_ids(self) -> Sequence[str]:
        return list(self.entries)

    def design(self, design_id: str) -> AlignmentDesign:
        return self.entries[design_id].design

    def evaluation(self, design_id: str) -> Evaluation | None:
        if design_id not in self._evaluations:
            entry = self.entries.get(design_id)
            try:
                found = (
                    None
                    if entry is None
                    else evaluation_of(self.project.evaluations, design_id, entry.design)
                )
            except Infeasible:
                found = None
            self._evaluations[design_id] = found
        return self._evaluations[design_id]

    def mode(self, design_id: str) -> str:
        return str(self.entries[design_id].design.mode)

    def reference(self, design_id: str) -> str | None:
        return self.references.get(design_id)

    def line_speed_kmh(self, design_id: str) -> float | None:
        """The design's own line speed (T-190), or None: the speed the pack permits then applies."""
        entry = self.entries.get(design_id)
        return None if entry is None else entry.line_speed_kmh

    def category(self, design_id: str) -> str:
        """The design's track category (T-285), or empty."""
        entry = self.entries.get(design_id)
        return "" if entry is None or entry.category is None else entry.category

    def station_ranges(self, design_id: str) -> Sequence[tuple[float, float]]:
        """The design's station ranges (T-285), in order."""
        entry = self.entries.get(design_id)
        return () if entry is None else entry.station_ranges

    def crossings(self) -> Sequence[CrossingRecord]:
        """The level crossings placed by rule, taken with the view (T-285)."""
        return self.crossing_records

    def road_widths(self, design_id: str) -> Sequence[WidthSpan]:
        """The carriageway widths of a road with sections, taken with the view (T-285)."""
        return self.widths.get(design_id, ())

    def objects(self) -> Sequence[CheckObject]:
        """The objects the gauge and clash checks read (T-203): the detached ones taken with the view, else
        built now from the project, which is only done on the event loop."""
        if self.snapshot is None:
            self.snapshot = check_objects.objects(self.project, self)
        return self.snapshot

    def corridor(self, design_id: str) -> Corridor | None:
        """The design's current corridor (T-203 Part B): the one a full run took on the event loop, else
        the one the project holds now; None when it has none, or it is stale."""
        if self.corridor_snapshot is not None:
            return self.corridor_snapshot.get(design_id)
        return current_corridor(self.project, design_id)

    def corridor_reason(self, design_id: str) -> str:
        """Why the design has no current corridor (T-317), taken with the view as `corridor` is."""
        if self.corridor_reasons is not None:
            return self.corridor_reasons.get(design_id, "")
        entry = self.entries.get(design_id)
        return "" if entry is None else corridor_reason(self.project, entry)

    def cables(self) -> CableView | None:
        """The cables of the variant as the checks read them, laid out here (T-317); None in a live run."""
        return None if self.cable_network is None else self.cable_network.view()

    def drainage(self) -> DrainageView | None:
        """The drainage of the variant as the checks read it, laid out here (T-330); None in a live run."""
        return None if self.drainage_network is None else self.drainage_network.view()

    def junctions(self) -> Sequence[JunctionExtent]:
        """The junctions' extents on their tracks, taken with the view (T-203 Part B)."""
        return self.junction_extents

    def status(self, design_id: str) -> str:
        """The design's status as its entry, taken with the view, holds it (T-252)."""
        entry = self.entries.get(design_id)
        return "" if entry is None else entry.status

    def junction_leg(self, design_id: str) -> str | None:
        """The junction whose generated leg the design is (T-187), or None (T-252)."""
        entry = self.entries.get(design_id)
        return None if entry is None or entry.generated is None else entry.generated.junction

    def continues_from(self, design_id: str) -> str | None:
        """The generated leg the design continues from (T-187), or None (T-252)."""
        entry = self.entries.get(design_id)
        return None if entry is None or entry.continues is None else entry.continues.leg

    def bound_by(self, design_id: str) -> str | None:
        """The first design, by id, whose regions bind this one as a target, when this one has no regions
        of its own (T-261); None otherwise."""
        entry = self.entries.get(design_id)
        if entry is None or entry.section_regions:
            return None
        for owner_id, owner in self.entries.items():
            if owner_id == design_id:
                continue
            for region in owner.section_regions:
                if any(bound == design_id for _role, bound in region.bindings):
                    return owner_id
        return None


def current_corridor(project: ProjectState, design_id: str) -> Corridor | None:
    """The corridor of a design from its current build (T-179), or None. The sections module imports
    `commands`, which imports this one, so it is imported here, where it is called."""
    from coypu_server import sections as corridor_sections  # noqa: PLC0415  (a cycle through `commands`)

    build = corridor_sections.current(project, design_id)
    return None if build is None else build.corridor


def corridor_reason(project: ProjectState, entry: DesignEntry) -> str:
    from coypu_server import sections as corridor_sections  # noqa: PLC0415  (a cycle through `commands`)

    return corridor_sections.corridor_reason(project, entry)


def corridor_signature(project: ProjectState) -> tuple[tuple[str, object], ...]:
    """Each active design with its current corridor build (the build object itself, or None): a full run is
    kept while these are the same objects, since a new build or a stale one changes the earthworks checks."""
    return tuple((design_id, _build_of(project, design_id)) for design_id in sorted(active_designs(project)))


def _build_of(project: ProjectState, design_id: str) -> object:
    from coypu_server import sections as corridor_sections  # noqa: PLC0415  (a cycle through `commands`)

    return corridor_sections.current(project, design_id)


def junction_extents(project: ProjectState) -> tuple[JunctionExtent, ...]:
    """The extents of the active variant's junctions on each track, as their records hold them (T-187), each
    with its family's kind (T-265), "" when the project does not hold the family."""
    found: list[JunctionExtent] = []
    for junction_id, (_row, record) in junction_core.rows(project).items():
        family = junction_core.family_by_hash(project, record.family_hash)
        kind = "" if family is None else family.family.kind
        for track, lo, hi in record.extent:
            found.append(JunctionExtent(junction_id, track, float(lo), float(hi), kind))
    return tuple(found)


def session_view(project: ProjectState, *, detached: bool = False) -> SessionView:
    """The view of the project as it is now: call it on the event loop. A `detached` view takes its objects
    and its corridors now, with station ranges of their own, for a run on a worker thread."""
    entries = active_designs(project)
    by_lineage = {entry.lineage: design_id for design_id, entry in entries.items()}
    references: dict[str, str] = {}
    for design_id, entry in entries.items():
        if entry.derived is None:
            continue
        reference = by_lineage.get(entry.derived.reference)
        if reference is not None and reference != design_id:
            references[design_id] = reference
    view = SessionView(
        project,
        entries,
        references,
        project.revision,
        junction_extents=junction_extents(project),
        imports={alignment_id: entry.alignment for alignment_id, entry in project.alignments.items()},
        kink_deg=project_settings.kink_deg(project.settings),
        crossing_records=crossing_records.crossing_records(project),
    )
    if detached:
        view.snapshot = check_objects.detached(check_objects.objects(project, view), view)
        view.widths = crossing_records.road_widths(project, tuple(entries))
        view.corridor_snapshot = {design_id: current_corridor(project, design_id) for design_id in entries}
        view.corridor_reasons = {key: corridor_reason(project, entry) for key, entry in entries.items()}
    return view


# --- the wire form ----------------------------------------------------------------------------------------

_MESSAGES: Final[Mapping[str, str]] = {
    "radius.min": "the radius at PI {pi} is {value:.1f} m, below the limit of {limit:g} m",
    "cant.max": "the cant at PI {pi} is {value:g} mm, above the limit of {limit:g} mm",
    "cant_deficiency.max": (
        "the cant deficiency at PI {pi} is {value:.1f} mm at {speed_kmh:g} km/h, "
        "above the limit of {limit:g} mm"
    ),
    "cant_excess.max": (
        "the cant excess at PI {pi} is {value:.1f} mm at {speed_kmh:g} km/h, above the limit of {limit:g} mm"
    ),
    "cant_ramp.max_gradient": (
        "the cant ramp {ramp} of PI {pi} rises {value:.2f} ‰, above the limit of {limit:g} ‰"
    ),
    "gradient.max": (
        "the grade from VPI {vpi} to VPI {vpi_next} is {value:.1f} ‰, above the limit of {limit:g} ‰"
    ),
    "vertical_radius.min": (
        "the vertical radius at VPI {vpi} is {value:.0f} m, below the limit of {limit:g} m"
    ),
    "element_length.min_curve": (
        "the arc of PI {pi} is {value:.2f} m long, shorter than the limit of {limit:g} m"
    ),
    "element_length.min_straight": (
        "the straight from PI {pi} to PI {pi_next} is {value:.2f} m long, "
        "shorter than the limit of {limit:g} m"
    ),
    "track_spacing.min": "the spacing to '{other}' falls to {value:.3f} m, below the limit of {limit:g} m",
    "clearance.gauge": (
        "an object comes within {value:.3f} m of the gauge outline (negative inside), below the clearance of "
        "{limit:g} m"
    ),
    "clash.objects": "two objects overlap by {value:.3f} m, more than the tolerance of {limit:g} m",
    "earthworks.cut_slope": (
        "the cut slope at {at:.1f} m rises {value:.3f} m per m of run, steeper than the limit of {limit:g}"
    ),
    "earthworks.fill_slope": (
        "the fill slope at {at:.1f} m rises {value:.3f} m per m of run, steeper than the limit of {limit:g}"
    ),
    "earthworks.formation": (
        "the formation at {at:.1f} m is {value:.2f} m wide, narrower than the limit of {limit:g} m"
    ),
    "drainage.gradient": (
        "the formation or side drain is flat for {value:.1f} m, below {gradient_min:g} ‰ throughout, "
        "longer than the limit of {limit:g} m"
    ),
    "earthworks.double_track": (
        "the other track at {at:.1f} m is {value:.3f} m from where the section's spacing of {declared:.3f} m "
        "puts it, more than {limit:g} m"
    ),
    "earthworks.target_missing": (
        "the section line misses the target '{target}' of region {region} over {value:.1f} m"
    ),
    "junction.spacing": (
        "junction '{first}' and junction '{second}' are {value:.2f} m apart, "
        "closer than the limit of {limit:g} m"
    ),
    "junction.in_transition": "junction '{junction}' lies {value:.1f} m in a {kind}",
    "junction.street_crossing_overlap": (
        "street crossing '{crossing}' overlaps junction '{junction}' by {value:.2f} m on this track"
    ),
    "alignment.heading_kink": (
        "the heading jumps by {value:.3f}° at {at:.3f} m between two imported elements, above the kink "
        "threshold of {limit:g}°"
    ),
    "track_spacing.station_min": (
        "the spacing to '{other}' in the station falls to {value:.3f} m, below the limit of {limit:g} m"
    ),
    "radius.station.min": "the radius in the station is {value:.1f} m, below the limit of {limit:g} m",
    "radius.at_platform.min": "the radius along a platform is {value:.1f} m, below the limit of {limit:g} m",
    "gradient.station.max": "the grade in the station is {value:.2f} ‰, above the limit of {limit:g} ‰",
    "gradient.at_platform.max": "the grade along a platform is {value:.2f} ‰, above the limit of {limit:g} ‰",
    "platform.edge_height": (
        "the platform edge at {at:.1f} m is {value:.3f} m above the top of rail, outside the limit of "
        "{limit:g} m"
    ),
    "platform.edge_offset": (
        "the platform edge at {at:.1f} m is {value:.3f} m from the track axis, below the limit of {limit:g} m"
    ),
    "ballast.depth": (
        "the ballast under the sleeper at {at:.1f} m is {value:.3f} m thick, below the limit of {limit:g} m"
    ),
    "ballast.crown": (
        "the ballast crown at {at:.1f} m is {value:.3f} m wide, below the limit of {limit:g} m"
    ),
    "track.welded_radius": (
        "the radius at {at:.1f} m is {radius} m, below the least radius of {limit:g} m for welded rail on "
        "the section's sleepers"
    ),
    "track.welded_radius.anchor_1": (
        "the radius at {at:.1f} m is {radius} m, below {limit:g} m: welded rail needs an anchor on every "
        "sleeper there"
    ),
    "track.welded_radius.anchor_2": (
        "the radius at {at:.1f} m is {radius} m, below {limit:g} m: welded rail needs an anchor on every "
        "second sleeper there"
    ),
    "track.welded_radius.anchor_3": (
        "the radius at {at:.1f} m is {radius} m, below {limit:g} m: welded rail needs an anchor on every "
        "third sleeper there"
    ),
    "track.welded_radius.other_sleepers": (
        "the least radii of region {region} belong to {came}; check them for {now}"
    ),
    "free_space.obstacle": (
        "an object at {at:.1f} m stands {value:.3f} m from the track axis, inside the free space of "
        "{limit:g} m"
    ),
    "platform.safe_strip": (
        "an object on the platform at {at:.1f} m stands {value:.3f} m from its edge, inside the safe strip "
        "of {limit:g} m"
    ),
    "track_end.buffer_stop": "the track ends at {at:.1f} m without a buffer stop",
    "crossing.speed": (
        "the road '{road}' crosses the rail at {at:.1f} m at grade, where the line speed of {value:g} km/h "
        "is above the limit of {limit:g} km/h for a level crossing"
    ),
    "crossing.protection": (
        "the crossing with '{road}' at {at:.1f} m has neither lights nor barriers, and the line speed of "
        "{value:g} km/h is above the limit of {limit:g} km/h for that"
    ),
    "crossing.angle": (
        "the road '{road}' crosses the rail at {at:.1f} m under {value:.2f}°, below the limit of {limit:g}°"
    ),
    "crossing.road_width": (
        "the road '{road}' is {value:.2f} m wide on the crossing at {at:.1f} m, narrower than the limit of "
        "{limit:g} m"
    ),
    "crossing.road_gradient": (
        "the road '{road}' has a grade of {value:.2f} ‰ within {reach:g} m of the crossing at {at:.1f} m, "
        "above the limit of {limit:g} ‰"
    ),
    "crossing.equipment_distance": (
        "an object of the crossing with '{road}' at {at:.1f} m stands {value:.3f} m from the track axis, "
        "below the limit of {limit:g} m"
    ),
}
UNWIDENED: Final = "; the pack gives no gauge widening, so the outline is not widened on curves"
"""Added to a gauge infringement's sentence when the pack has no `gauge.widening` (T-203 contract item 2)."""


def message_of(issue: Issue) -> str:
    """The English sentence of an issue."""
    if issue.family in (CABLE_FAMILY, DRAINAGE_FAMILY):
        values = {**issue.args, "value": issue.value, "limit": issue.limit}
        return render(DESIGN_MESSAGES, issue.check, values)
    template = _MESSAGES.get(issue.key.removeprefix("check.")) or _MESSAGES.get(issue.check)
    limited = issue.limit is not None or (template is not None and "{limit" not in template)
    if template is not None and issue.value is not None and limited:
        try:
            words = _welded_words(issue) if issue.check == "track.welded_radius" else {}
            text = template.format(value=issue.value, limit=issue.limit, **issue.args, **words)
        except (KeyError, ValueError, TypeError):
            pass
        else:
            unwidened = issue.check == "clearance.gauge" and not issue.args.get("widened")
            return text + UNWIDENED if unwidened else text
    shown = "unbounded" if issue.value is None else f"{issue.value:g} {issue.unit}"
    if issue.limit is None:
        return f"{issue.check}: {shown}"
    return f"{issue.check}: {shown} against the limit of {issue.limit:g} {issue.unit}"


_SLEEPERS: Final[Mapping[str, str]] = {
    "concrete_mono": "concrete sleepers",
    "concrete_twin": "twin-block sleepers",
    "timber": "timber sleepers",
    "steel_trough": "steel trough sleepers",
    "steel_y": "steel Y sleepers",
    "slab_block": "blocks in a slab",
}
_RAILS: Final[Mapping[str, str]] = {
    "rail_heavy": "the heavy rail",
    "rail_medium": "the medium rail",
    "rail_light": "the light rail",
    "rail_grooved": "the grooved rail",
}


def _welded_words(issue: Issue) -> dict[str, str]:
    """The words of the welded rail check: the radius with the decimals that tell it from its limit, and the
    sleepers a section came with and lays now."""
    if issue.limit is not None:
        decimals = next((d for d in range(3) if float(f"{issue.value:.{d}f}") != issue.limit), 3)
        return {"radius": f"{issue.value:.{decimals}f}"}
    args = issue.args

    def laid(prefix: str) -> str:
        sleeper, rail = _SLEEPERS.get(args[f"{prefix}sleeper"]), _RAILS.get(args[f"{prefix}rail"])
        return f"{sleeper or 'no sleepers'} {args[f'{prefix}spacing_mm']:g} mm apart with {rail or 'no rail'}"

    return {"came": laid("own_"), "now": laid("")}


def _args(args: Mapping[str, Any]) -> dict[str, str | int | float]:
    out: dict[str, str | int | float] = {}
    for name, value in args.items():
        if isinstance(value, bool):
            out[name] = int(value)
        elif isinstance(value, (str, int)):
            out[name] = value
        elif isinstance(value, float) and math.isfinite(value):
            out[name] = value
    return out


def issue_dto(issue: Issue, notes: Mapping[str, coypub.IssueNote]) -> wire.CheckIssueDTO:
    note = notes.get(coypub.issue_note_row_id(issue.id))
    return wire.CheckIssueDTO(
        id=issue.id,
        check=issue.check,
        family=issue.family,
        severity=issue.severity,
        key=issue.key,
        objects=issue.objects,
        unit=issue.unit,
        args=_args(issue.args),
        message=message_of(issue),
        s_from=issue.s_from,
        s_to=issue.s_to,
        value=issue.value,
        limit=issue.limit,
        note="" if note is None else note.text,
        accepted=False if note is None else note.accepted,
        rule=issue.rule,
        source=issue.source,
        typical=issue.typical,
        source_note=issue.source_note,
    )


def not_checked_dtos(result: CheckResult) -> tuple[wire.NotCheckedDTO, ...]:
    return tuple(
        wire.NotCheckedDTO(
            check=item.check, limit=item.limit, reason=item.reason, objects=item.objects, mode=item.mode
        )
        for item in result.not_checked
    )


# --- the live checks --------------------------------------------------------------------------------------


OBJECT_COMMANDS: Final = ("object.", "generator.", "structure.")
"""The commands whose span is the station ranges of the objects they touched (T-203)."""


def live_span(
    project: ProjectState,
    spans: Iterable[Any],
    keys: Iterable[RowKey],
    view: SessionView | None = None,
    *,
    objects: bool = False,
) -> tuple[tuple[str, float, float], ...]:
    """The span of a design command: each changed span after the edit, and the whole of each other design of
    the active variant the command touched (one it created, derived or detached). With `objects` (a
    placement, generator or structure command), also each touched object's station range on every design it
    comes near, as it was before the command and as it is after, merged per design."""
    designs = active_designs(project)
    keys = tuple(keys)
    before = check_objects.previous(project) if objects else {}
    if view is None:
        view = SessionView(project, designs, {}, project.revision)
    ranges: list[tuple[str, float, float]] = []
    covered: set[str] = set()
    for span in spans:
        if span.alignment_id in designs:
            ranges.append((span.alignment_id, float(span.after[0]), float(span.after[1])))
            covered.add(span.alignment_id)
    for group, identity in keys:
        if group != ENTITY or identity in covered or identity not in designs:
            continue
        if designs[identity].row.kind != migrations.ALIGNMENT_DESIGN_KIND:
            continue
        evaluation = view.evaluation(identity)
        if evaluation is not None:
            alignment = evaluation.alignment
            ranges.append((identity, float(alignment.station_start), float(alignment.station_end)))
    if objects:
        ranges.extend(_object_ranges(view, keys, before, designs))
    return tuple(ranges)


def _object_ranges(
    view: SessionView,
    keys: Sequence[RowKey],
    before: Mapping[str, CheckObject],
    designs: Mapping[str, DesignEntry],
) -> list[tuple[str, float, float]]:
    touched = {identity for group, identity in keys if group == ENTITY and identity not in designs}
    if not touched:
        return []
    now = {obj.id: obj for obj in view.objects() if obj.id in touched}
    both = [obj for identity in sorted(touched) for obj in (before.get(identity), now.get(identity)) if obj]
    for design_id in view.design_ids():
        prefetch(both, design_id)  # one projection per design for every touched object
    found: dict[str, list[tuple[float, float]]] = {}
    for identity in sorted(touched):
        for obj in (before.get(identity), now.get(identity)):
            if obj is None:
                continue
            for design_id in view.design_ids():
                if design_id in obj.stations:
                    found.setdefault(design_id, []).append(obj.stations[design_id])
    out: list[tuple[str, float, float]] = []
    for design_id in view.design_ids():
        for a, b in _merged(found.get(design_id, [])):
            out.append((design_id, a, b))
    return out


def _merged(ranges: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for a, b in sorted(ranges):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((float(a), float(b)))
    return out


def live_result(
    project: ProjectState, spans: Iterable[Any], keys: Iterable[RowKey], *, objects: bool = False
) -> CheckResult:
    view = session_view(project)
    span = live_span(project, spans, keys, view, objects=objects)
    return run_checks(view, active_packs(project), span, memo=project.check_memo)


def live(
    project: ProjectState, spans: Iterable[Any], keys: Iterable[RowKey], *, objects: bool = False
) -> dict[str, Any] | None:
    """The reply's `checks` after a design command's commit: the live checks on its span, and the span. A
    failure of the checks never fails the command, which is recorded already: it is logged and the reply
    carries none."""
    try:
        result = live_result(project, spans, keys, objects=objects)
    except Exception:
        LOG.exception("the live checks failed")
        return None
    dto = wire.ChecksDTO(
        issues_in_span=tuple(issue_dto(issue, project.issue_notes) for issue in result.issues),
        not_checked=not_checked_dtos(result),
        ranges=tuple(
            wire.CheckRangeDTO(design_id=design_id, s_from=a, s_to=b) for design_id, a, b in result.span or ()
        ),
    )
    return msgspec.to_builtins(dto)

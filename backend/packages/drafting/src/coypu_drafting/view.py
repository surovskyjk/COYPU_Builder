"""The view registry and the records a view composer reads and returns (ADR 0023 §4; contract A10).

A view kind is served by one `ViewComposer`, registered by `register_view(kind, composer)`. A composer
reads the `DrawingView` (the document, seen through the server's session) and returns a `ViewContent`. The
composer of the sheet calls each one with a `ComposeContext`. A sheet annotator
(`register_sheet_annotator`) draws what spans the sheet (a north arrow, a scale bar); it runs before the label
placement, so its items are obstacles for the labels, and they are drawn after the labels (T-216 B). A view
whose frame is not the plain one (a plan oriented along its alignment, which must know
its range's chord) registers a frame resolver with `register_frame` (T-216 A, contract A2).

The plan members of the `DrawingView` (T-216 A) are values taken on the event loop: a kernel alignment, the
sections of a corridor, the solved rails of a junction, the placed objects and the structures, the terrain's
heights. The composer reads them on a worker thread and keeps no reference to the live document.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final, Protocol

import numpy as np

from coypu_drafting.annotate.labels import LabelRequest
from coypu_drafting.model import (
    Angle,
    Box,
    DrawingIssue,
    Image,
    LegendEntries,
    Path,
    Sheet,
    Symbol,
    Target,
    Text,
    UnplacedLabel,
    Viewport,
    ViewportFrame,
    WorldBox,
)
from coypu_drafting.transform import ViewTransform
from coypu_drafting.wiring_layout import WiringNetwork
from coypu_kernel.cancel import CancelToken

if TYPE_CHECKING:
    from coypu_design.alignment.alignment_design import ChainageBreak, Evaluation
    from coypu_design.alignment.bands import Bands
    from coypu_design.analysis.contours import Heights
    from coypu_design.junctions.components import JunctionComponents
    from coypu_design.placement.item import DrawingMember
    from coypu_design.sections.evaluate import CorridorDesign, CrossSection
    from coypu_drafting.definitions import DrawingStyle, SheetTemplate
    from coypu_drafting.text import FontMetrics
    from coypu_kernel.geometry.alignment import Alignment

PaperItem = Path | Text | Symbol | Image


@dataclass(frozen=True)
class ViewportInfo:
    """A viewport of a sheet in a set layout: its kind, its alignment and its station range."""

    id: str
    kind: str
    alignment_id: str | None
    range: tuple[float, float] | None


@dataclass(frozen=True)
class SheetInfo:
    """A sheet of a set layout: its id, its number, its title, its index (from 1), its viewports, and its
    code (`sheet.code`, `D-001`; empty for a sheet that has none, T-263).

    The members after the code are what an index sheet lists (T-284): the (scale, vertical scale) pairs of its
    scaled viewports, its paper (`A1`), its latest revision's mark and its date (ISO), and its plan viewports,
    whose frames the key plan draws."""

    id: str
    number: int
    title: str
    index: int
    viewports: tuple[ViewportInfo, ...]
    code: str = ""
    scales: tuple[tuple[int, int | None], ...] = ()
    paper: str = ""
    revision: str = ""
    date: str = ""
    plans: tuple[Viewport, ...] = ()

    @property
    def label(self) -> str:
        """How another sheet names this one: its code, else its number."""
        return self.code or str(self.number)


@dataclass(frozen=True)
class DetailInfo:
    """A detail viewport of a set (T-218 B, contract B8), as its parent's callout reads it: its parent
    viewport (`parent_sheet_id`, `parent_viewport_id`), its own sheet (id and number) and viewport, its label,
    its base (`plan` or `cross_section`), its target (a `WorldBox` for a plan detail, a `Stations` with one
    station for a section detail) and its scale."""

    parent_sheet_id: str
    parent_viewport_id: str
    sheet_id: str
    sheet_number: int
    viewport_id: str
    label: str
    base: str
    target: Target
    scale_n: int


@dataclass(frozen=True)
class SetLayout:
    """A sheet set as the composer reads it: its id, its name, its user fields and its sheets in order.
    `details` lists the set's detail viewports by parent (T-218 B), so a parent's composition key changes with
    them."""

    sheet_set_id: str
    name: str
    fields: Mapping[str, str]
    sheets: tuple[SheetInfo, ...]
    details: tuple[DetailInfo, ...] = ()

    def details_of(self, sheet_id: str, viewport_id: str) -> tuple[DetailInfo, ...]:
        """The details whose parent is the viewport `viewport_id` of the sheet `sheet_id`, in set order."""
        return tuple(
            detail
            for detail in self.details
            if detail.parent_sheet_id == sheet_id and detail.parent_viewport_id == viewport_id
        )


@dataclass(frozen=True, eq=False)
class PlanTrack:
    """A track design as the plan reads it: its kernel alignment, its lineage (the key of its pieces), its
    gauge, and its status and stage (D51, D52)."""

    id: str
    lineage: str
    status: str
    stage: str | None
    alignment: Alignment
    gauge_mm: float
    evaluation: Evaluation | None = None
    """The design's evaluation, which the curve data reads (the bands' rows, T-216 B); None for a track with
    no design behind it, whose rows are read from its elements."""
    name: str = ""
    """The design's name, which an issue names it by (T-263); empty names it by its id."""


@dataclass(frozen=True, eq=False)
class PlanCorridor:
    """A corridor of a design: its swept sections in station order, with the design's lineage, status and
    stage."""

    id: str
    lineage: str
    status: str
    stage: str | None
    sections: tuple[CrossSection, ...]


@dataclass(frozen=True, eq=False)
class PlanJunction:
    """A solved junction: its main track as solved, its rails by role and its bearers, in the main track's
    (s, y) (the solver's frame), with the junction's lineage, status and stage."""

    id: str
    lineage: str
    status: str
    stage: str | None
    main: Alignment
    components: JunctionComponents


@dataclass(frozen=True, eq=False)
class PlanObject:
    """A placed object: its plan position (E, N) in metres, its heading (radians, from +E
    counter-clockwise), its item's `drawing` member, and the plan points of its mesh (n, 2), empty when it has
    none."""

    id: str
    lineage: str
    status: str
    stage: str | None
    position: tuple[float, float]
    heading: float
    drawing: DrawingMember
    outline: np.ndarray
    name: str = ""
    item: str = ""
    parameters: Mapping[str, float] = field(default_factory=dict)
    """The object's name, its item's name and its parameters, which its label template reads (T-216 B)."""


@dataclass(frozen=True, eq=False)
class PlanStructure:
    """A structure's plan geometry in its track's (s, y): `kind` is `deck`, `tunnel`, `wall` or `pier`, or
    since T-257 `noise_wall`, `portal` (headwalls and wing walls) or `box` (a cut-and-cover box's or an
    underpass's outline); `lines` are polylines along the track (decks, tunnel edges, walls), and `parts` are
    point sets whose convex hulls are drawn (piers, abutments, posts, portal walls and underpass boxes).
    `outline` is the structure's closed footprint in (s, y) when its lines do not bound it (a wall's face and
    its thickness, T-263); None takes the ring between its two lines (a deck, a tunnel, a cut-and-cover
    box)."""

    id: str
    lineage: str
    status: str
    stage: str | None
    kind: str
    track: Alignment
    lines: tuple[np.ndarray, ...]
    parts: tuple[np.ndarray, ...]
    outline: np.ndarray | None = None


@dataclass(frozen=True, eq=False)
class PlanCable:
    """The cables of one system in a route (T-282), or the route itself when it holds none (`system` empty):
    its line in plan (n, 2) with the chainage of each point, and how many cables run there at most."""

    route_id: str
    lineage: str
    name: str
    status: str
    stage: str | None
    system: str
    line: np.ndarray
    chainage: np.ndarray
    count: int = 0


@dataclass(frozen=True, eq=False)
class PlanTerrain:
    """The terrain of the project: its heights (E, N) -> H and the cell size of its finest source, in
    metres."""

    heights: Heights
    cell_m: float


@dataclass(frozen=True, eq=False)
class PlanImagery:
    """An imagery source drawn under a plan (T-259): a PNG of the box (RGBA for an overlay such as the
    cadastral map), the style layer it goes on, and the attribution to print. `png` None: the source could
    not be drawn (a failed service, or the sheet's time ran out)."""

    png: bytes | None
    layer: str
    attribution: str


@dataclass(frozen=True, eq=False)
class PlanRecordText:
    """A base-map text in model space: its style layer, anchor (E, N), string and rotation [degrees
    counter-clockwise from east]."""

    layer: str
    anchor: tuple[float, float]
    text: str
    rotation_deg: float


@dataclass(frozen=True, eq=False)
class PlanRecords:
    """A base-map source's records in a box (T-259): its lines (style layer and (n, 2) E, N points) and texts,
    and the attribution to print. `colours` holds each line's own colour as `#rrggbb` (T-283), or is empty."""

    lines: tuple[tuple[str, np.ndarray], ...]
    texts: tuple[PlanRecordText, ...]
    attribution: str
    colours: tuple[str, ...] = ()


# --- the cross-section members (T-218 A) ---


@dataclass(frozen=True)
class SectionStructure:
    """A structure on a track as the cross-section view reads it (T-218 A): its kind (`bridge`, `tunnel`,
    `culvert`, `wall` or `model`), its name, its range on the track, and the range it clears of earthworks
    (a bridge's or a tunnel's; None for the others). `outline` (T-257) gives, for a station and the section
    there, the `(plan kind, closed (offset, height) ring)` pairs the section draws of it in
    `structure.<plan kind>` (`coypu_design.structures.outline`); None for a structure it does not draw.
    `deck_top` (T-269) gives a bridge's deck top at a station where the bridge removes the earthworks, else
    None (`coypu_design.structures.outline.deck_top_at`); None for a structure without a deck."""

    id: str
    kind: str
    name: str
    station_from: float
    station_to: float
    cleared: tuple[float, float] | None = None
    outline: Callable[[float, Any], tuple[tuple[str, np.ndarray], ...]] | None = None
    deck_top: Callable[[float], float | None] | None = None


@dataclass(frozen=True, eq=False)
class SectionTrack:
    """A track's corridor as the cross-section view reads it (T-218 A): the design's lineage, status and
    stage, the corridor design its sections are evaluated on (its alignment, regions and ground), the
    structures on it, and the sections of its current sweep (`cached`, in station order; empty when the sweep
    cache is cold or stale). A section is read from the sweep by its station; a station the sweep does not
    hold is evaluated on `design`, as `corridor.section` evaluates it."""

    id: str
    lineage: str
    status: str
    stage: str | None
    design: CorridorDesign
    structures: tuple[SectionStructure, ...] = ()
    cached: tuple[CrossSection, ...] = ()
    cables: Callable[[float], tuple[tuple[str, str, np.ndarray], ...]] | None = None
    """T-282: what a section at a station cuts of the cables: the part, a cable's system and the closed
    (offset, height) ring of each (`coypu_design.cables.section`); None when no route comes near."""


@dataclass(frozen=True, eq=False)
class ProfileStructure:
    """A structure on a profile (T-217): its kind (`bridge` or `tunnel`), its name, its station range and its
    line in (station, height) from s0 to s1: a bridge's deck soffit, a tunnel's crown."""

    id: str
    lineage: str
    status: str
    stage: str | None
    kind: str
    name: str
    s0: float
    s1: float
    line: np.ndarray


# --- the network and platform members (T-218 B) ---


@dataclass(frozen=True, eq=False)
class NetworkTrack:
    """A track of the derived network (T-218 B): its design id, lineage and name, its kernel alignment and its
    chainage breaks (a junction's chainage is read on its main track)."""

    id: str
    lineage: str
    name: str
    alignment: Alignment
    breaks: tuple[ChainageBreak, ...] = ()


@dataclass(frozen=True)
class NetworkNode:
    """A node of the derived network: its id, its kind (`turnout`, `crossing`, `slip`, `intersection`,
    `buffer_stop`, `connection`, or empty), its plan position (E, N) and the junction it belongs to."""

    id: str
    kind: str
    position: tuple[float, float]
    junction: str | None = None


@dataclass(frozen=True)
class NetworkLink:
    """A link of the derived network: its id, its track (a design id), its end nodes and its station range."""

    id: str
    track: str
    start_node: str
    end_node: str
    s_start: float
    s_end: float


@dataclass(frozen=True)
class NetworkJunction:
    """A junction of the network: its id, its main track and its station there (the junction's station)."""

    id: str
    track: str
    station: float


@dataclass(frozen=True, eq=False)
class SchematicNetwork:
    """The derived network of one mode (ADR 0020 §4), as values: its tracks, nodes, links and junctions."""

    mode: str
    tracks: tuple[NetworkTrack, ...]
    nodes: tuple[NetworkNode, ...]
    links: tuple[NetworkLink, ...]
    junctions: tuple[NetworkJunction, ...] = ()


@dataclass(frozen=True)
class SchematicPlatform:
    """A platform (T-197): its id, its name, the track it stands beside, its station range there and its side
    of that track (`left` or `right`, seen towards increasing station)."""

    id: str
    name: str
    track: str
    s_from: float
    s_to: float
    side: str


HEIGHT_SYSTEM_FIELD: Final = "project.height_system"
"""The field of `DrawingView.project_fields` that names the system of the project's heights (T-309): a datum
is labelled with it."""


class DrawingView(Protocol):
    """What a composition reads from the document. Each view task adds the members it reads."""

    def project_fields(self) -> Mapping[str, str]:
        """The project's values by field name; `HEIGHT_SYSTEM_FIELD` is there when the project names one."""
        ...

    def variant_fields(self, variant_id: str) -> Mapping[str, str]: ...

    def set_layout(self, sheet_set_id: str) -> SetLayout: ...

    def chainage_breaks(self, alignment_id: str) -> tuple[ChainageBreak, ...]: ...

    def stage_order(self) -> tuple[str, ...]: ...

    def plan_tracks(self) -> tuple[PlanTrack, ...]: ...

    def plan_corridors(self) -> tuple[PlanCorridor, ...]: ...

    def plan_junctions(self) -> tuple[PlanJunction, ...]: ...

    def plan_objects(self) -> tuple[PlanObject, ...]: ...

    def plan_structures(self) -> tuple[PlanStructure, ...]: ...

    def plan_terrain(self) -> PlanTerrain | None: ...

    # T-282: the cable members (a section's cables are its track's, `SectionTrack.cables`).
    def plan_cables(self) -> tuple[PlanCable, ...]: ...

    def wiring(self) -> WiringNetwork | None:
        """The cabinets, consumers and cables of the sheet's variant; None without a cable."""
        ...

    def plan_context(self, kinds: tuple[str, ...], box: Box) -> tuple[tuple[str, np.ndarray], ...]: ...

    def plan_basemap(self, box: Box, width_px: int, height_px: int) -> bytes | None: ...

    # T-259: the sources a plan draws beneath its design (`base_map_sources`, `basemap_records`).
    def plan_imagery(self, source_id: str, box: Box, width_px: int, height_px: int) -> PlanImagery | None:
        """An imagery source over the box at print resolution; None for a source the project does not hold
        as imagery."""
        ...

    def plan_records(
        self, source_id: str, box: Box, layers: Collection[str] | None = None
    ) -> PlanRecords | None:
        """A base-map source's records that meet the box, those of the drawing layers `layers` only when
        given; None for a source the project does not hold as a base map."""
        ...

    def drawing_layers(self) -> tuple[tuple[str, str], ...]:
        """The style layers the attached drawings are drawn on (T-283), each with the name its drawing gives
        the layer: `basemap.dxf.<name>`."""
        ...

    def section_track(self, alignment_id: str) -> SectionTrack | None: ...

    # T-217: the profile members.
    def profile_track(self, alignment_id: str) -> PlanTrack | None:
        """The design whose profile is drawn: its kernel alignment (the vertical evaluation), its lineage and
        its status; None for an alignment the variant does not hold."""
        ...

    def profile_bands(self, alignment_id: str, s_from: float, s_to: float) -> Bands | None:
        """The bands over [s_from, s_to], the rows `alignment.bands` sends (T-175), the ground under each tick
        included; None when they cannot be read."""
        ...

    def profile_ground(self, alignment_id: str, stations: np.ndarray) -> np.ndarray | None:
        """The ground under the centreline at `stations`, NaN where there is none; None without terrain."""
        ...

    def profile_structures(self, alignment_id: str) -> tuple[ProfileStructure, ...]: ...

    # T-218 B: the network and platform members.
    def schematic_network(self, mode: str) -> SchematicNetwork | None:
        """The derived network of the sheet's variant in `mode`; None when it cannot be read."""
        ...

    def schematic_platforms(self) -> tuple[SchematicPlatform, ...]:
        """The platforms of the sheet's variant."""
        ...

    # T-220: the set members.
    def crs_bounds(self) -> Box | None:
        """The box (E0, N0, E1, N1) of the variant's tracks in the project CRS, which the DXF's local regions
        sit beside (`layout_regions`); None without a track."""
        ...

    def stage_names(self) -> Mapping[str, str]:
        """The name of each construction stage by its id (a set's `{stage}`)."""
        ...

    # T-284: the records of a table viewport.
    def table_records(self, source: str, level: str) -> tuple[Mapping[str, Any], ...]:
        """The rows of a document source (`tables.DOCUMENT_SOURCES`) by column name, stations absolute and
        `track` a design id; `level` is the WBS level the quantities are summed to. A row with `coded` has
        its `type`, `hand` and `item` as codes, which the table names in the style's words."""
        ...


@dataclass(frozen=True, eq=False)
class ViewContent:
    """What a view composer returns: its model items (paths and images, in model metres), their bounds, its
    paper items, its label requests, the protected segments (its labels may not cross them, each a 2 by 2
    array), the shapes every label of the sheet avoids (convex polygons or segments, such as a dimension's
    lines and text; T-216 B) and its issues. `unplaced` holds the texts the view itself left out (a profile's
    band texts, T-217; a cross-section's point table, T-218 A), which the composer reports with the labels it
    could not place."""

    model_items: tuple[Path | Image, ...] = ()
    model_bounds: Box | None = None
    paper_items: tuple[PaperItem, ...] = ()
    label_requests: tuple[LabelRequest, ...] = ()
    protected: tuple[np.ndarray, ...] = ()
    issues: tuple[DrawingIssue, ...] = ()
    obstacles: tuple[np.ndarray, ...] = ()
    unplaced: tuple[UnplacedLabel, ...] = ()


@dataclass(frozen=True, eq=False)
class ComposeContext:
    """What a view composer may read: the transform of its viewport, the sheet, its template and style, the
    font metrics, the cancel token, the viewports composed before it, the set layout and the field values."""

    transform: ViewTransform
    sheet: Sheet
    template: SheetTemplate
    style: DrawingStyle
    metrics: FontMetrics
    cancel: CancelToken | None
    earlier: tuple[tuple[str, ViewContent], ...]
    layout: SetLayout
    values: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, eq=False)
class SheetContext:
    """What a sheet annotator reads: the sheet, its template and style, the viewport frames and their
    contents. `legend` is what the sheet's own viewports show (T-258), and `set_legend` what the other sheets
    of its set show, which a set's cover lists (None where the caller did not gather them)."""

    view: DrawingView
    sheet: Sheet
    template: SheetTemplate
    style: DrawingStyle
    metrics: FontMetrics
    frames: tuple[ViewportFrame, ...]
    contents: tuple[tuple[str, ViewContent], ...]
    layout: SetLayout
    legend: LegendEntries = field(default_factory=LegendEntries)
    set_legend: LegendEntries | None = None


class ViewComposer(Protocol):
    def compose(self, view: DrawingView, viewport: Viewport, ctx: ComposeContext) -> ViewContent: ...


FrameResolver = Callable[[DrawingView, Viewport], tuple[ViewportFrame, tuple[DrawingIssue, ...]]]
StyledFrameResolver = Callable[
    [DrawingView, Viewport, "DrawingStyle"], tuple[ViewportFrame, tuple[DrawingIssue, ...]]
]
SheetAnnotator = Callable[[SheetContext], tuple[Sequence[PaperItem], Sequence[DrawingIssue]]]

_VIEWS: dict[str, ViewComposer] = {}
_FRAMES: dict[str, FrameResolver] = {}
_STYLED_FRAMES: dict[str, StyledFrameResolver] = {}
_ANNOTATORS: list[SheetAnnotator] = []


def register_view(kind: str, composer: ViewComposer) -> None:
    """Register the composer of a view kind. A later registration replaces an earlier one."""
    _VIEWS[kind] = composer


def unregister_view(kind: str) -> None:
    _VIEWS.pop(kind, None)


def view_composer(kind: str) -> ViewComposer | None:
    return _VIEWS.get(kind)


def registered_kinds() -> tuple[str, ...]:
    return tuple(sorted(_VIEWS))


def register_frame(kind: str, resolver: FrameResolver) -> None:
    """Register how the frame of a view kind is resolved from its viewport (T-216 A). A kind without one has
    the plain frame of `viewport_placement`."""
    _FRAMES[kind] = resolver


def unregister_frame(kind: str) -> None:
    _FRAMES.pop(kind, None)


def frame_resolver(kind: str) -> FrameResolver | None:
    return _FRAMES.get(kind)


def register_styled_frame(kind: str, resolver: StyledFrameResolver) -> None:
    """Register a frame resolver that reads the sheet's style besides the viewport (T-217: a profile's model
    region is what its band rows, whose heights the style gives, leave of the frame). It is tried before a
    plain one."""
    _STYLED_FRAMES[kind] = resolver


def unregister_styled_frame(kind: str) -> None:
    _STYLED_FRAMES.pop(kind, None)


def styled_frame_resolver(kind: str) -> StyledFrameResolver | None:
    return _STYLED_FRAMES.get(kind)


def register_sheet_annotator(annotator: SheetAnnotator) -> None:
    _ANNOTATORS.append(annotator)


def unregister_sheet_annotator(annotator: SheetAnnotator) -> None:
    _ANNOTATORS.remove(annotator)


def sheet_annotators() -> tuple[SheetAnnotator, ...]:
    return tuple(_ANNOTATORS)


def viewport_placement(viewport: Viewport) -> tuple[tuple[float, float], float]:
    """The model origin and the rotation of a viewport's transform. A world box is centred in its frame; an
    angle orientation turns the model."""
    origin = (0.0, 0.0)
    if isinstance(viewport.target, WorldBox):
        target = viewport.target
        origin = ((target.e0 + target.e1) / 2.0, (target.n0 + target.n1) / 2.0)
    rotation = 0.0
    if isinstance(viewport.orientation, Angle):
        rotation = math.radians(viewport.orientation.degrees)
    return origin, rotation

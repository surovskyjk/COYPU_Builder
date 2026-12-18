"""Shared helpers of the profile view tests (T-217): a synthetic design with vertical curves, a transition
curve and cant, a synthetic ground, a stub document view with the profile members, and profile viewports. Not
a test module: the tests import it as `profile_support`."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence

import numpy as np

from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    ChainageBreak,
    CurveCant,
    Evaluation,
    TransitionSpec,
    evaluate_full,
)
from coypu_design.alignment.bands import Bands, compute_bands
from coypu_design.earthworks import section_line
from coypu_drafting.compose import compose_sheet
from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.model import AlignmentRange, Angle, ComposedSheet, Path, Sheet, Text, Viewport
from coypu_drafting.transform import ViewTransform
from coypu_drafting.view import PlanTrack, ProfileStructure, SetLayout, SheetInfo, ViewportInfo
from coypu_kernel.modes import Mode
from drafting_support import SET_ID, definitions, metrics, sheet

TRACK = "trk"
RECT = (25.0, 150.0, 800.0, 430.0)
"""A profile viewport inside the A1 template's drawing area: a profile area of 760 by 324 mm."""
LINEAGE = "lin-trk"
VPIS = (
    VPI(0.0, 200.0),
    VPI(500.0, 205.0, 8000.0),
    VPI(1200.0, 198.0, 10000.0),
    VPI(2000.0, 202.0, 6000.0),
    VPI(3000.0, 200.0),
)
"""Grades of +10, −10, +5 and −2 ‰; curves of R 8000, 10 000 and 6000 m."""


def neutral_style() -> DrawingStyle:
    catalogue = definitions()
    return catalogue.style(catalogue.builtin["neutral"])


def czech_style() -> DrawingStyle:
    catalogue = definitions()
    return catalogue.style(catalogue.builtin["neutral_cs"])


def profile_design(
    *,
    breaks: tuple[ChainageBreak, ...] = (),
    vpis: tuple[VPI, ...] = VPIS,
    radius: float = 1000.0,
    deflection_deg: float = -20.0,
    cant_mm: float = 100.0,
) -> tuple[AlignmentDesign, Evaluation]:
    """About 3 km: a straight, a curve of `radius` with 80 m clothoids (turning right for a negative
    deflection) carrying `cant_mm`, and a straight; the VPIs of `VPIS`."""
    turn = math.radians(deflection_deg)
    leg = 1600.0
    pis = (
        PI(0.0, 0.0, None),
        PI(leg, 0.0, radius, TransitionSpec("clothoid", 80.0), TransitionSpec("clothoid", 80.0)),
        PI(leg + leg * math.cos(turn), leg * math.sin(turn), None),
    )
    design = AlignmentDesign(
        id=TRACK,
        name=TRACK,
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=pis,
        vpis=vpis,
        cant=(CurveCant(1, cant_mm),) if cant_mm else (),
        chainage_breaks=breaks,
    )
    evaluation = evaluate_full(design)
    end = float(evaluation.alignment.station_end)
    if vpis[-1].station > end:
        last = vpis[-1]
        trimmed = (*vpis[:-1], VPI(end, last.height, last.radius, last.kind))
        design = AlignmentDesign(
            id=TRACK,
            name=TRACK,
            mode=Mode.HEAVY_RAIL,
            station_start=0.0,
            pis=pis,
            vpis=trimmed,
            cant=design.cant,
            chainage_breaks=breaks,
        )
        evaluation = evaluate_full(design)
    return design, evaluation


def wavy_ground(e: np.ndarray, n: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """A synthetic ground (E, N) -> H that crosses the design line many times."""
    e = np.asarray(e, dtype=np.float64)
    heights = 201.0 + 4.0 * np.sin(e / 90.0) + 0.002 * np.asarray(n, dtype=np.float64)
    return heights, np.zeros(heights.shape, dtype=np.int16)


def holed_ground(e: np.ndarray, n: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """`wavy_ground` with no ground between E 680 and E 760 (stations 680 to 760 on the first straight)."""
    heights, source = wavy_ground(e, n)
    e = np.asarray(e, dtype=np.float64)
    heights = np.where((e > 680.0) & (e < 760.0), np.nan, heights)
    return heights, source


Heights = Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]


def track_of(evaluation: Evaluation, status: str = "new") -> PlanTrack:
    return PlanTrack(
        id=TRACK,
        lineage=LINEAGE,
        status=status,
        stage=None,
        alignment=evaluation.alignment,
        gauge_mm=1435.0,
        evaluation=evaluation,
    )


class ProfileView:
    """A stub document with a design, its ground, its structures and a set layout made from sheets. Its
    profile members read the same functions the server's snapshot reads (`compute_bands`, the centreline's
    ground)."""

    def __init__(
        self,
        evaluation: Evaluation,
        *,
        heights: Heights | None = wavy_ground,
        structures: Sequence[ProfileStructure] = (),
        sheets: Sequence[Sheet] = (),
    ) -> None:
        self.evaluation = evaluation
        self.track = track_of(evaluation)
        self.heights = heights
        self.structures = tuple(structures)
        self.bands_calls: list[tuple[float, float]] = []
        infos = []
        for index, item in enumerate(sheets, start=1):
            viewports = []
            for viewport in item.viewports:
                target = viewport.target
                if isinstance(target, AlignmentRange):
                    span = (target.s_from, target.s_to)
                    viewports.append(ViewportInfo(viewport.id, viewport.kind, target.alignment_id, span))
                else:
                    viewports.append(ViewportInfo(viewport.id, viewport.kind, None, None))
            infos.append(SheetInfo(item.id, item.number, item.title, index, tuple(viewports)))
        self._layout = SetLayout(sheet_set_id=SET_ID, name="Set one", fields={}, sheets=tuple(infos))

    def project_fields(self) -> Mapping[str, str]:
        return {"project.name": "Synthetic project"}

    def variant_fields(self, variant_id: str) -> Mapping[str, str]:
        return {"variant.name": "Synthetic variant"}

    def set_layout(self, sheet_set_id: str) -> SetLayout:
        return self._layout

    def chainage_breaks(self, alignment_id: str) -> tuple[ChainageBreak, ...]:
        return tuple(self.evaluation.design.chainage_breaks) if alignment_id == TRACK else ()

    def stage_order(self) -> tuple[str, ...]:
        return ()

    def profile_track(self, alignment_id: str) -> PlanTrack | None:
        return self.track if alignment_id == TRACK else None

    def profile_bands(self, alignment_id: str, s_from: float, s_to: float) -> Bands | None:
        if alignment_id != TRACK:
            return None
        self.bands_calls.append((s_from, s_to))
        return compute_bands(self.evaluation.alignment, self.evaluation, s_from, s_to, self.heights)

    def profile_ground(self, alignment_id: str, stations: np.ndarray) -> np.ndarray | None:
        if alignment_id != TRACK or self.heights is None:
            return None
        line = section_line(self.evaluation.alignment, np.asarray(stations, dtype=np.float64))
        e, n = line[0], line[1]
        return np.asarray(self.heights(e, n)[0], dtype=np.float64)

    def profile_structures(self, alignment_id: str) -> tuple[ProfileStructure, ...]:
        return self.structures if alignment_id == TRACK else ()


def profile_vp(
    identifier: str = "p1",
    *,
    s_from: float = 0.0,
    s_to: float = 700.0,
    rect: tuple[float, float, float, float] = RECT,
    scale_n: int = 1000,
    vertical_n: int = 100,
    options: Mapping | None = None,
    dimensions: tuple = (),
    track_id: str = TRACK,
) -> Viewport:
    return Viewport(
        id=identifier,
        kind="profile",
        rect=rect,
        scale_n=scale_n,
        vertical_n=vertical_n,
        target=AlignmentRange(track_id, s_from, s_to),
        orientation=Angle(0.0),
        dimensions=dimensions,
        options=dict(options or {}),
    )


def compose(view: ProfileView, item: Sheet) -> ComposedSheet:
    return compose_sheet(view, item, definitions(), metrics())


def compose_one(view: ProfileView, viewport: Viewport, **kwargs) -> ComposedSheet:
    return compose(view, sheet(viewports=(viewport,), **kwargs))


def transform_of(composed: ComposedSheet, viewport_id: str = "p1") -> ViewTransform:
    frame = next(v.frame for v in composed.viewports if v.frame.viewport_id == viewport_id)
    return ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)


def model_paths(composed: ComposedSheet, layer: str, viewport_id: str = "p1") -> list[Path]:
    viewport = next(v for v in composed.viewports if v.frame.viewport_id == viewport_id)
    return [item for item in viewport.model_items if isinstance(item, Path) and item.layer == layer]


def label_text(composed: ComposedSheet, key: str) -> str | None:
    """The text of a label by its key, placed or left out."""
    for item in composed.paper_items:
        if isinstance(item, Text) and item.key == key:
            return item.text
    for item in composed.unplaced:
        if item.key == key:
            return item.text
    return None


def texts(composed: ComposedSheet, prefix: str) -> list[Text]:
    return [
        item
        for item in composed.paper_items
        if isinstance(item, Text) and item.key is not None and item.key.startswith(prefix)
    ]


def issue_keys(composed: ComposedSheet) -> list[str]:
    return [issue.key for issue in composed.issues]

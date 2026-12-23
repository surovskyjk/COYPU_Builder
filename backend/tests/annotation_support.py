"""Shared helpers of the plan annotation tests (T-216 B): synthetic track designs, a stub document view with
plan members and a set layout, plan viewports, and the placement invariants of criterion 10 checked with the
test's own separating-axis test. Not a test module: the tests import it as `annotation_support`."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

import numpy as np

from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    ChainageBreak,
    Evaluation,
    TransitionSpec,
    evaluate_full,
)
from coypu_design.placement.item import DrawingMember
from coypu_drafting.compose import compose_sheet
from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.model import (
    AlignmentRange,
    ComposedSheet,
    Dimension,
    Path,
    Sheet,
    Text,
    Viewport,
)
from coypu_drafting.text import text_box
from coypu_drafting.transform import ViewTransform
from coypu_drafting.view import PlanObject, PlanTrack, SetLayout, SheetInfo, ViewportInfo
from coypu_kernel.modes import Mode
from drafting_support import SET_ID, definitions, metrics, sheet

GAUGE_MM = 1435.0
LEADER_START_MM = 0.05
"""A leader is checked from this far along it, as the placement leaves a path through its anchor."""
LABEL_PREFIXES = (
    "chainage:",
    "key_point:",
    "key_point_group:",
    "element:",
    "object:",
    "match_line:",
    "dim:",
)


def neutral_style() -> DrawingStyle:
    catalogue = definitions()
    return catalogue.style(catalogue.builtin["neutral"])


def bend_design(
    *,
    design_id: str = "trk",
    station_start: float = 0.0,
    origin: tuple[float, float] = (1000.0, 2000.0),
    radius: float = 400.0,
    deflection_deg: float = 30.0,
    transition_m: float = 60.0,
    leg_m: float = 600.0,
    breaks: tuple[ChainageBreak, ...] = (),
) -> tuple[AlignmentDesign, Evaluation]:
    """A straight, a curve of `radius` with clothoid transitions, and a straight: one PI deflected by
    `deflection_deg` to the left (a negative value turns right)."""
    e0, n0 = origin
    turn = math.radians(deflection_deg)
    pis = (
        PI(e0, n0, None),
        PI(
            e0 + leg_m,
            n0,
            radius,
            TransitionSpec("clothoid", transition_m),
            TransitionSpec("clothoid", transition_m),
        ),
        PI(e0 + leg_m + leg_m * math.cos(turn), n0 + leg_m * math.sin(turn), None),
    )
    design = AlignmentDesign(
        id=design_id,
        name=design_id,
        mode=Mode.HEAVY_RAIL,
        station_start=station_start,
        pis=pis,
        vpis=(VPI(station_start, 200.0), VPI(station_start + leg_m, 200.0)),
        chainage_breaks=breaks,
    )
    return design, evaluate_full(design)


def plan_track(
    evaluation: Evaluation, track_id: str = "trk", *, with_evaluation: bool = True, status: str = "new"
) -> PlanTrack:
    return PlanTrack(
        id=track_id,
        lineage=f"lin-{track_id}",
        status=status,
        stage=None,
        alignment=evaluation.alignment,
        gauge_mm=GAUGE_MM,
        evaluation=evaluation if with_evaluation else None,
    )


def labelled_object(
    object_id: str,
    position: tuple[float, float],
    *,
    label: str = "{name}",
    symbol: str | None = "mast",
    name: str | None = None,
    parameters: Mapping[str, float] | None = None,
) -> PlanObject:
    return PlanObject(
        id=object_id,
        lineage=f"lin-{object_id}",
        status="new",
        stage=None,
        position=position,
        heading=0.0,
        drawing=DrawingMember(plan_symbol=symbol, layer="object", label=label),
        outline=np.empty((0, 2)),
        name=name if name is not None else object_id.upper(),
        item="mast_item",
        parameters=dict(parameters or {}),
    )


class AnnotationView:
    """A stub document with plan tracks, objects, chainage breaks and a set layout made from sheets."""

    def __init__(
        self,
        tracks: Sequence[PlanTrack] = (),
        *,
        objects: Sequence[PlanObject] = (),
        breaks: Mapping[str, tuple[ChainageBreak, ...]] | None = None,
        sheets: Sequence[Sheet] = (),
    ) -> None:
        self._tracks = tuple(tracks)
        self._objects = tuple(objects)
        self._breaks = dict(breaks or {})
        infos = []
        for index, item in enumerate(sheets, start=1):
            viewports = []
            for viewport in item.viewports:
                target = viewport.target
                if isinstance(target, AlignmentRange):
                    viewports.append(
                        ViewportInfo(
                            viewport.id, viewport.kind, target.alignment_id, (target.s_from, target.s_to)
                        )
                    )
                else:
                    viewports.append(ViewportInfo(viewport.id, viewport.kind, None, None))
            code = item.fields.get("sheet.code", "")
            infos.append(SheetInfo(item.id, item.number, item.title, index, tuple(viewports), code=code))
        self._layout = SetLayout(sheet_set_id=SET_ID, name="Set one", fields={}, sheets=tuple(infos))

    def project_fields(self) -> Mapping[str, str]:
        return {"project.name": "Synthetic project"}

    def variant_fields(self, variant_id: str) -> Mapping[str, str]:
        return {"variant.name": "Synthetic variant"}

    def set_layout(self, sheet_set_id: str) -> SetLayout:
        return self._layout

    def chainage_breaks(self, alignment_id: str) -> tuple[ChainageBreak, ...]:
        return self._breaks.get(alignment_id, ())

    def stage_order(self) -> tuple[str, ...]:
        return ()

    def plan_tracks(self) -> tuple[PlanTrack, ...]:
        return self._tracks

    def plan_corridors(self) -> tuple:
        return ()

    def plan_junctions(self) -> tuple:
        return ()

    def plan_objects(self) -> tuple[PlanObject, ...]:
        return self._objects

    def plan_cables(self) -> tuple:
        return ()

    def plan_structures(self) -> tuple:
        return ()

    def plan_terrain(self) -> None:
        return None

    def plan_context(self, kinds, box) -> tuple:
        return ()

    def plan_basemap(self, box, width_px, height_px) -> None:
        return None


def plan_vp(
    identifier: str = "v1",
    *,
    track_id: str = "trk",
    s_from: float = 100.0,
    s_to: float = 900.0,
    rect: tuple[float, float, float, float] = (30.0, 160.0, 780.0, 400.0),
    scale_n: int = 1000,
    orientation="along_alignment",
    dimensions: tuple[Dimension, ...] = (),
    target=None,
) -> Viewport:
    return Viewport(
        id=identifier,
        kind="plan",
        rect=rect,
        scale_n=scale_n,
        vertical_n=None,
        target=target if target is not None else AlignmentRange(track_id, s_from, s_to),
        orientation=orientation,
        dimensions=dimensions,
    )


def compose(view: AnnotationView, item: Sheet) -> ComposedSheet:
    return compose_sheet(view, item, definitions(), metrics())


def one_sheet(viewports: tuple[Viewport, ...], **kwargs) -> Sheet:
    return sheet(viewports=viewports, **kwargs)


def transform_of(composed: ComposedSheet, viewport_id: str) -> ViewTransform:
    frame = next(v.frame for v in composed.viewports if v.frame.viewport_id == viewport_id)
    return ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)


# --- the test's own geometry -------------------------------------------------------------------------


def _axes(points: np.ndarray) -> list[np.ndarray]:
    if len(points) == 2:
        direction = points[1] - points[0]
        length = float(np.hypot(*direction))
        if length == 0.0:
            return []
        direction = direction / length
        return [direction, np.array([-direction[1], direction[0]])]
    out = []
    for index in range(len(points)):
        edge = points[(index + 1) % len(points)] - points[index]
        length = float(np.hypot(*edge))
        if length > 0.0:
            out.append(np.array([-edge[1], edge[0]]) / length)
    return out


def sat_overlap(first: np.ndarray, second: np.ndarray, eps: float = 1e-9) -> bool:
    """Whether two convex shapes (polygons, or segments as two points) share an area deeper than `eps`:
    no axis of either separates them by more than -eps."""
    a = np.asarray(first, dtype=np.float64)
    b = np.asarray(second, dtype=np.float64)
    for axis in _axes(a) + _axes(b):
        pa, pb = a @ axis, b @ axis
        if min(pa.max() - pb.min(), pb.max() - pa.min()) <= eps:
            return False
    return True


def inside_rect(points: np.ndarray, rect: tuple[float, float, float, float], eps: float = 1e-9) -> bool:
    x, y, w, h = rect
    return bool(
        np.all(points[:, 0] >= x - eps)
        and np.all(points[:, 0] <= x + w + eps)
        and np.all(points[:, 1] >= y - eps)
        and np.all(points[:, 1] <= y + h + eps)
    )


def label_viewport(key: str) -> str:
    return key.split(":")[1]


def placed_labels(composed: ComposedSheet) -> list[Text]:
    return [
        item
        for item in composed.paper_items
        if isinstance(item, Text)
        and item.key is not None
        and item.key.startswith(LABEL_PREFIXES)
        and item.label_anchor is not None
    ]


def leaders(composed: ComposedSheet) -> list[Path]:
    return [
        item
        for item in composed.paper_items
        if isinstance(item, Path) and item.key is not None and item.key.endswith(":leader")
    ]


def protected_segments(composed: ComposedSheet, style: DrawingStyle) -> dict[str, list[np.ndarray]]:
    """Each viewport's protected segments on paper: its model paths on `protect` layers, mapped by the
    viewport's transform, and its chainage, key-point and match-line ticks."""
    out: dict[str, list[np.ndarray]] = {}
    for viewport in composed.viewports:
        frame = viewport.frame
        transform = ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)
        segments: list[np.ndarray] = []
        for item in viewport.model_items:
            if isinstance(item, Path) and style.layer(item.layer).protect:
                points = transform.to_paper(item.points)
                if item.closed:
                    points = np.vstack([points, points[:1]])
                segments.extend(points[i : i + 2] for i in range(len(points) - 1))
        for item in composed.paper_items:
            if (
                isinstance(item, Path)
                and item.key is not None
                and item.key.startswith(("chainage:", "key_point:", "match_line:"))
                and label_viewport(item.key) == frame.viewport_id
                and not item.key.endswith(":leader")
            ):
                segments.extend(item.points[i : i + 2] for i in range(len(item.points) - 1))
        out[frame.viewport_id] = segments
    return out


def _near(segments: np.ndarray, low: np.ndarray, high: np.ndarray) -> np.ndarray:
    """The segments (n, 2, 2) whose bounding boxes meet the box from `low` to `high`."""
    if len(segments) == 0:
        return segments
    seg_low, seg_high = segments.min(axis=1), segments.max(axis=1)
    keep = np.all(seg_high >= low, axis=1) & np.all(seg_low <= high, axis=1)
    return segments[keep]


def check_placement(composed: ComposedSheet, style: DrawingStyle) -> int:
    """Criterion 10 on a composed sheet: no two label boxes overlap, no label box or leader crosses a
    protected path of its viewport, no leader crosses another label's box, and every label lies in its frame.
    Returns the number of labels checked."""
    font = metrics()
    labels = placed_labels(composed)
    frames = {v.frame.viewport_id: v.frame for v in composed.viewports}
    boxes = [np.array(text_box(text, font), dtype=np.float64) for text in labels]
    protected = {
        viewport_id: np.array(segments, dtype=np.float64).reshape(-1, 2, 2)
        for viewport_id, segments in protected_segments(composed, style).items()
    }
    for index, (text, box) in enumerate(zip(labels, boxes, strict=True)):
        viewport_id = label_viewport(text.key or "")
        assert inside_rect(box, frames[viewport_id].rect), text.key
        for other_text, other in zip(labels[index + 1 :], boxes[index + 1 :], strict=True):
            assert not sat_overlap(box, other), (text.key, other_text.key)
        for segment in _near(protected[viewport_id], box.min(axis=0), box.max(axis=0)):
            assert not sat_overlap(box, segment), (text.key, segment)
    by_key = {text.key: box for text, box in zip(labels, boxes, strict=True)}
    for leader in leaders(composed):
        key = (leader.key or "")[: -len(":leader")]
        start, end = leader.points[0], leader.points[1]
        length = float(np.hypot(*(end - start)))
        trimmed = np.array([start + (end - start) * LEADER_START_MM / length, end])
        for segment in _near(protected[label_viewport(key)], trimmed.min(axis=0), trimmed.max(axis=0)):
            assert not sat_overlap(trimmed, segment), (key, segment)
        for other_key, box in by_key.items():
            if other_key != key:
                assert not sat_overlap(trimmed, box), (key, other_key)
    return len(labels)

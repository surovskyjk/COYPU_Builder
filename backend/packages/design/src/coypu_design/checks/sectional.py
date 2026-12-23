"""The gauge outline and the object cuts at one station, in the cross-section's own plane (T-203 Part B).

The cross-section view draws what the backend gives it, and computes no geometry (ADR 0001). This module gives
the mode's structure gauge at a station, widened on a curve as the gauge check widens it, and each object's
cut at that station, both in the section's `(offset, height)` coordinates the section points use: the offset
across the track, left positive, and the absolute height. A point of a track frame `(y, z)` is mapped through
the frame's own vectors, so the outline is tilted by the cant exactly as the section's points are: nothing
here applies cant itself.

An object's cut is infringing when its section comes within the pack's `clearance.min` of the outline, or
enters it, as the gauge check decides it (`clearance.gauge`), and it is not meant to stand on this track."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from coypu_design.checks.clearance import (
    CLEARANCE,
    _Outline,
    band_speed,
    near_objects,
    profile_sections,
)
from coypu_design.checks.objects import Planes, cut_solid, signed_distance
from coypu_design.checks.registry import Context
from coypu_kernel.lrs import frames


@dataclass(frozen=True)
class SectionCut:
    """An object's cut at the station: its id, its polygon in the section's plane, and whether it
    infringes."""

    id: str
    polygon: tuple[tuple[float, float], ...]
    infringes: bool


@dataclass(frozen=True)
class SectionGauge:
    """The gauge outline at the station (widened, in the section's plane) and the cuts of the objects
    there."""

    outline: tuple[tuple[float, float], ...]
    cuts: tuple[SectionCut, ...]


def _to_section(origin: np.ndarray, left: np.ndarray, up: np.ndarray, points: np.ndarray) -> np.ndarray:
    """The section's `(offset, height)` of each `(y, z)` point of a track frame at one station: `y` along
    `left` and `z` along `up` from the frame's origin, the offset measured along the horizontal part of
    `left`."""
    across = np.array([left[0], left[1], 0.0])
    norm = float(np.hypot(across[0], across[1]))
    across = across / norm if norm > 0.0 else np.array([1.0, 0.0, 0.0])
    y, z = points[:, 0], points[:, 1]
    offset = y * float(left @ across) + z * float(up @ across)
    height = float(origin[2]) + y * float(left[2]) + z * float(up[2])
    return np.stack([offset, height], axis=1)


def gauge_section(ctx: Context, design_id: str, station: float) -> SectionGauge:
    """The gauge and the object cuts at `station` on a design, in its section's plane. Nothing (no outline,
    no cut) where the design has no evaluation or its mode's pack names no gauge there."""
    ev = ctx.view.evaluation(design_id)
    mode = ctx.view.mode(design_id)
    pack = ctx.pack(mode)
    if ev is None or pack is None:
        return SectionGauge((), ())
    speed = band_speed(ctx, design_id)
    points = pack.gauge(mode, speed)
    if points is None:
        return SectionGauge((), ())
    clearance = pack.limit(CLEARANCE, mode, speed)
    outline = _Outline(np.asarray(points, dtype=np.float64), pack.widening_of(mode, speed))
    fr = frames(ev.alignment, np.array([station], dtype=np.float64))
    planes = Planes.of_frames(fr)
    origin, left, up = planes.origin[0], planes.left[0], planes.up[0]
    kappa = float(fr.curvature[0])
    widened = outline.at(kappa)
    gauge = _to_section(origin, left, up, widened)
    cuts: list[SectionCut] = []
    at = np.array([station], dtype=np.float64)
    for obj in near_objects(ctx, design_id, [(station, station)]):
        polygons: list[np.ndarray] = []
        if obj.boxes:
            for index in range(len(obj.arrays)):
                found = cut_solid(obj.arrays.solid(index), planes, 0)
                if found is not None:
                    polygons.append(found)
        elif obj.profile is not None:
            index, sections = profile_sections(ctx, obj.profile, design_id, at, planes)
            if index.size:
                polygons.append(sections[0])
        for polygon in polygons:
            infringes = (
                clearance is not None
                and obj.on_track != design_id
                and signed_distance(polygon, widened) < clearance
            )
            cut = _to_section(origin, left, up, np.asarray(polygon, dtype=np.float64))
            cuts.append(SectionCut(obj.id, tuple((float(a), float(b)) for a, b in cut), bool(infringes)))
    return SectionGauge(tuple((float(a), float(b)) for a, b in gauge), tuple(cuts))

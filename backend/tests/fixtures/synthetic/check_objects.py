"""Helpers of the gauge and clash check tests (T-203): synthetic tracks, upright boxes placed beside them from
the track's plan geometry (never from its canted frame, so a test sees what the cant does), and a view over
them. Every pack value here is a round example.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from importlib import resources

import numpy as np

from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    CurveCant,
    Evaluation,
    TransitionSpec,
    evaluate_full,
)
from coypu_design.checks import Box, CheckObject, StaticView, SweptProfile
from coypu_design.checks.objects import with_stations
from coypu_design.rules import RulePack, load_pack
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames
from coypu_kernel.modes import Mode

RADIUS = 300.0
TRANSITION = 80.0
ARC_STATION = 1000.0  # inside the arc of `curve()`
MAST = (0.3, 0.3, 6.0)


def example_text() -> str:
    """The text of the example heavy rail pack as shipped."""
    return (
        resources.files("coypu_design.rules")
        .joinpath("catalogue/example_heavy_rail.yaml")
        .read_bytes()
        .decode("utf-8")
    )


def example_pack() -> RulePack:
    """The example heavy rail pack as shipped (its outline, clearance 0.1 m, widening, tolerance 0.01 m)."""
    return load_pack(example_text())


def curve(
    cant_mm: float = 0.0, design_id: str = "d", deflection_deg: float = 60.0, tail_m: float = 1000.0
) -> Evaluation:
    """1000 m east, a left curve of `RADIUS` between clothoids, then `tail_m` on: canted by `cant_mm`."""
    turn = math.radians(deflection_deg)
    p1 = (1000.0, 0.0)
    p2 = (p1[0] + tail_m * math.cos(turn), tail_m * math.sin(turn))
    spiral = TransitionSpec("clothoid", TRANSITION)
    cant = (CurveCant(1, cant_mm),) if cant_mm else ()
    design = AlignmentDesign(
        design_id,
        design_id,
        Mode.HEAVY_RAIL,
        0.0,
        (PI(0.0, 0.0, None), PI(*p1, RADIUS, spiral, spiral), PI(*p2, None)),
        (VPI(0.0, 100.0), VPI(1.0, 100.0)),
        cant=cant,
    )
    return evaluate_full(design)


def straight(design_id: str = "d", length: float = 2000.0, n: float = 0.0) -> Evaluation:
    design = AlignmentDesign(
        design_id,
        design_id,
        Mode.HEAVY_RAIL,
        0.0,
        (PI(0.0, n, None), PI(length, n, None)),
        (VPI(0.0, 100.0), VPI(1.0, 100.0)),
    )
    return evaluate_full(design)


def plan_frame(alignment: Alignment, s: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The axis point at `s` at the height of the top of rail with no cant, its tangent and its horizontal
    left normal, from the plan geometry and the profile."""
    h = alignment.horizontal
    p = h.point(np.array([s]))[0]
    theta = float(h.heading(np.array([s]))[0])
    height = float(frames(alignment, np.array([s])).origin[0, 2])
    tangent = np.array([math.cos(theta), math.sin(theta), 0.0])
    left = np.array([-math.sin(theta), math.cos(theta), 0.0])
    return np.array([p[0], p[1], height]), tangent, left


def upright(
    object_id: str,
    alignment: Alignment,
    s: float,
    face: float,
    *,
    size: Sequence[float] = MAST,
    base: float = 0.0,
    group: str | None = None,
    contacts: Iterable[str] = (),
    category: str = "catenary_mast",
    along: float = 0.0,
) -> CheckObject:
    """A vertical box beside a track at `s`: its face towards the track at the offset `face` (left positive,
    so its body lies beyond it), its bottom `base` above the top of rail, square to the track in plan."""
    origin, tangent, left = plan_frame(alignment, s)
    sx, sy, sz = size
    across = face + math.copysign(sy / 2.0, face)
    centre = origin + tangent * along + left * across + np.array([0.0, 0.0, base + sz / 2.0])
    box = Box(_vec(centre), (_vec(tangent), _vec(left), (0.0, 0.0, 1.0)), (sx / 2.0, sy / 2.0, sz / 2.0))
    return CheckObject(
        object_id, f"guid-{object_id}", "placed", category, group, frozenset(contacts), boxes=(box,)
    )


def boxed(
    object_id: str,
    centre: Sequence[float],
    axes: Sequence[Sequence[float]],
    half: Sequence[float],
    **fields: object,
) -> CheckObject:
    box = Box(_vec(centre), tuple(_vec(axis) for axis in axes), _vec(half))  # type: ignore[arg-type]
    return CheckObject(object_id, f"guid-{object_id}", "placed", "test", boxes=(box,), **fields)  # type: ignore[arg-type]


def platform(
    object_id: str, design_id: str, s_from: float, s_to: float, edge: float, height: float = 0.5
) -> CheckObject:
    """A platform on the left: its edge at `edge` from the axis, its top `height` above the top of rail, 3 m
    wide and 1 m deep."""
    polygon = ((edge, height - 1.0), (edge + 3.0, height - 1.0), (edge + 3.0, height), (edge, height))
    return CheckObject(
        object_id,
        f"guid-{object_id}",
        "platform",
        "platform",
        profile=SweptProfile(design_id, s_from, s_to, polygon),
    )


def view(evaluations: Mapping[str, Evaluation], objects: Sequence[CheckObject]) -> StaticView:
    alignments = {design_id: ev.alignment for design_id, ev in evaluations.items()}
    return StaticView(evaluations, objects=with_stations(objects, alignments, sorted(evaluations)))


CORRIDOR_NOT_BUILT = "checks.corridor_not_built"


def without_corridor(not_checked) -> tuple:
    """The not-checked entries that are not for a missing corridor build (T-203 Part B): a test of the
    alignment or object checks reads those, and the earthworks checks report the missing build on every design
    without one."""
    return tuple(entry for entry in not_checked if entry[1] != CORRIDOR_NOT_BUILT)


def of(result, check: str) -> list:
    return [issue for issue in result.issues if issue.check == check]


def _vec(values: Iterable[float]) -> tuple[float, float, float]:
    a, b, c = (float(value) for value in values)
    return (a, b, c)

"""Synthetic alignments with heading kinks, element lengths off their station spans, and the pair whose kink
makes two curves overlap (T-256). Each is built from one designed alignment of two curves, so its kink-free
copy is exact: a derivation of it reproduces it to 1e-6 m.

The design lies in Křovák coordinates (negative E and N), so a LandXML written from it reads back in
EPSG:5514. A kink is made by turning everything after an element joint about the joint by a small angle, so
the positions stay continuous and only the heading jumps. The joints used are where an exit spiral meets the
next straight: a LandXML reader takes a straight's heading from its own end points, so the kink survives a
round trip through a file.
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, TransitionSpec, evaluate
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.cant import CantProfile
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.vertical import VerticalAlignment
from coypu_kernel.modes import Mode

E0, N0 = -746000.0, -1025000.0
TURN_DEG = 20.0
RADIUS_M = 600.0
SPIRAL_M = 80.0
GAP_M = 350.0
CLOSE_GAP_M = 295.0
FIRST_EXIT_JOINT = 4
"""The joint of the first curve's exit spiral and the straight between the curves."""
SECOND_EXIT_JOINT = 8
"""The joint of the second curve's exit spiral and the last straight."""
OFF_ELEMENTS = (2, 3, 6)
"""The elements whose station spans are shorter than their lengths in `lengths_off`."""
OFF_M = 0.0008


def two_curves(gap_m: float = GAP_M, name: str = "Kinks") -> AlignmentDesign:
    """A straight, a left curve, a straight, a right curve and a straight: each curve R 600 m with 80 m
    clothoids, the two PIs `gap_m` apart."""
    turn = math.radians(TURN_DEG)
    p1 = np.array([E0 + 1000.0, N0])
    p2 = p1 + gap_m * np.array([math.cos(turn), math.sin(turn)])
    p3 = p2 + np.array([1000.0, 0.0])
    spiral = TransitionSpec("clothoid", SPIRAL_M)
    return AlignmentDesign(
        id="kinks",
        name=name,
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=(
            PI(E0, N0, None),
            PI(float(p1[0]), float(p1[1]), RADIUS_M, spiral, spiral),
            PI(float(p2[0]), float(p2[1]), RADIUS_M, spiral, spiral),
            PI(float(p3[0]), float(p3[1]), None),
        ),
        vpis=(VPI(0.0, 200.0), VPI(1100.0, 204.0, 20000.0), VPI(2200.0, 201.0)),
    )


def clean(gap_m: float = GAP_M) -> Alignment:
    """The evaluated design: an alignment with no kink."""
    return evaluate(two_curves(gap_m))


def turned_after(horizontal: HorizontalAlignment, joint: int, angle_deg: float) -> HorizontalAlignment:
    """`horizontal` with every element from `joint` on turned by `angle_deg` about the joint's point: the same
    stations, a heading jump of `angle_deg` at the joint, and no gap."""
    angle = math.radians(angle_deg)
    c, s = math.cos(angle), math.sin(angle)
    segments = list(horizontal.segments)
    pivot = np.asarray(segments[joint].start, dtype=np.float64)
    turned = segments[:joint]
    for segment in segments[joint:]:
        d = np.asarray(segment.start, dtype=np.float64) - pivot
        start = pivot + np.array([c * d[0] - s * d[1], s * d[0] + c * d[1]])
        turned.append(
            replace(
                segment,
                start_x=float(start[0]),
                start_y=float(start[1]),
                heading_start=float(segment.heading_start + angle),
            )
        )
    return HorizontalAlignment(tuple(turned), station_bounds=horizontal.stations.copy())


def with_kinks(alignment: Alignment, kinks: tuple[tuple[int, float], ...]) -> Alignment:
    """`alignment` with a kink of each `(joint, angle_deg)`, its profile and cant kept."""
    horizontal = alignment.horizontal
    for joint, angle_deg in kinks:
        horizontal = turned_after(horizontal, joint, angle_deg)
    return Alignment(horizontal, alignment.vertical, alignment.cant, name=alignment.name, mode=alignment.mode)


def two_kinks() -> Alignment:
    """Acceptance 1: a kink of 0.5° after the first curve and one of 0.02° after the second."""
    return with_kinks(clean(), ((FIRST_EXIT_JOINT, 0.5), (SECOND_EXIT_JOINT, 0.02)))


def overlapping() -> Alignment:
    """Acceptance 4 (F327): the curves 295 m apart and a 0.5° kink between them. Without the kink the pair
    derives; with it, the tangents meet so that the two curves overlap."""
    return with_kinks(clean(CLOSE_GAP_M), ((FIRST_EXIT_JOINT, 0.5),))


def lengths_off(elements: tuple[int, ...] = OFF_ELEMENTS, off_m: float = OFF_M) -> Alignment:
    """Acceptance 3 (F325): the clean alignment whose station spans of `elements` are each `off_m` shorter
    than the elements' lengths, as in a file whose lengths and stations disagree by under a millimetre. The
    stations then drift from the geometry by up to 2.4 mm. The profile is flat at 200 m."""
    horizontal = clean().horizontal
    spans = np.diff(horizontal.stations)
    for index in elements:
        spans[index] -= off_m
    bounds = horizontal.stations[0] + np.concatenate([[0.0], np.cumsum(spans)])
    stretched = HorizontalAlignment(horizontal.segments, station_bounds=bounds)
    s0, s1 = float(bounds[0]), float(bounds[-1])
    return Alignment(
        stretched,
        VerticalAlignment.constant(200.0, s0, s1),
        CantProfile.zero(s0, s1),
        name="Lengths off",
        mode=Mode.HEAVY_RAIL,
    )

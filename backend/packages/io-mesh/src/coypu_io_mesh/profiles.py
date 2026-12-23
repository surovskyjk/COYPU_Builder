"""Rail and ballast cross-section profiles: 2-D polylines `(y, z)` in the track plane, exactly the LRS offsets
of `coypu_kernel/lrs.py` (`y` left-positive, `z` along the plane normal `up`). `z = 0` is the track plane
itself (rail head top, where `frames().origin` sits). These are simplified silhouettes for rendering, not
engineering cross-sections -- see `docs/data-contracts/track-mesh.md`.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

DEFAULT_RAIL_HEIGHT_M = 0.172
"""Roughly a UIC60 rail's height; the silhouette below is not a UIC60 profile."""

_HEAD_HALF_WIDTH_M = 0.036
_WEB_HALF_WIDTH_M = 0.008
_FOOT_HALF_WIDTH_M = 0.075
_HEAD_DEPTH_M = 0.035
_FOOT_DEPTH_M = 0.02

RAIL_HEAD_WIDTH_M = 2.0 * _HEAD_HALF_WIDTH_M


@dataclass(frozen=True)
class Profile:
    name: str
    points: np.ndarray  # (k, 2) float64, (y, z)
    closed: bool
    round: bool = False
    """Shaded round over its corners, with one normal per point (the track's rails and ballast). Otherwise a
    corner that turns by more than `sweep.CREASE_DEG` is sharp: its two edges have flat faces (T-300)."""


def _rail_silhouette(rail_height_m: float) -> np.ndarray:
    """A 10-point head/web/foot silhouette, base (head top) at `z=0`, foot at `z=-rail_height_m`. A simple
    (non-self-intersecting), counter-clockwise ring -- `sweep.py`'s vertex normals are correct for either
    winding, but its triangle indices assume counter-clockwise, so this ordering is load-bearing."""
    web_depth = rail_height_m - _HEAD_DEPTH_M - _FOOT_DEPTH_M
    if web_depth <= 0.0:
        raise ValueError(f"rail_height_m={rail_height_m} too small for the fixed head/foot depths")
    z_web = -(_HEAD_DEPTH_M + web_depth)
    z_base = -rail_height_m
    # Points 0 and 1 are the two head-top corners (this order matters: callers average them to get the
    # head's own y-centre). The rest run counter-clockwise (+y/-z plotted as a standard x/y plane) down the
    # left side, across the foot, and up the right side, so `sweep.py`'s outward-normal winding comes out
    # right without a separate correction.
    return np.array(
        [
            (_HEAD_HALF_WIDTH_M, 0.0),
            (-_HEAD_HALF_WIDTH_M, 0.0),
            (-_HEAD_HALF_WIDTH_M, -_HEAD_DEPTH_M),
            (-_WEB_HALF_WIDTH_M, z_web),
            (-_FOOT_HALF_WIDTH_M, z_web),
            (-_FOOT_HALF_WIDTH_M, z_base),
            (_FOOT_HALF_WIDTH_M, z_base),
            (_FOOT_HALF_WIDTH_M, z_web),
            (_WEB_HALF_WIDTH_M, z_web),
            (_HEAD_HALF_WIDTH_M, -_HEAD_DEPTH_M),
        ],
        dtype=np.float64,
    )


def rail_profile(gauge_mm: float, rail_height_m: float = DEFAULT_RAIL_HEIGHT_M) -> tuple[Profile, Profile]:
    """Two rail profiles, head centres at `y = ±(gauge + rail_head_width)/2` so the two rail heads are
    `gauge` apart at their inner (gauge-side) edges. Head top at `z=0` (the track plane), foot at
    `z=-rail_height_m`."""
    silhouette = _rail_silhouette(rail_height_m)
    center = (gauge_mm / 1000.0 + RAIL_HEAD_WIDTH_M) / 2.0
    left = silhouette + np.array([center, 0.0])
    right = silhouette + np.array([-center, 0.0])
    return (
        Profile("rail_left", left, closed=True, round=True),
        Profile("rail_right", right, closed=True, round=True),
    )


_WEB_HALF_M = 0.008
_CORNER_RUN_M = 0.01
_CORNER_DROP_M = 0.008
_GROOVE_WIDTH_M = 0.04
_GROOVE_DEPTH_M = 0.045
_LIP_WIDTH_M = 0.016
_LIP_DROP_M = 0.002
_GROOVED_HEAD_DEPTH_M = 0.055
GROOVED = "rail_grooved"


def _flat_bottom(height: float, head_width: float, foot_width: float) -> np.ndarray:
    """A flat-bottom rail about its head's centre: a bevelled head, its underside sloping into the web, and a
    tapered foot. 14 points, counter-clockwise; points 0 and 1 are the ends of the running surface, and the
    closing edge is a bevel, so the perimeter coordinate runs over the head from 0."""
    head, foot = head_width / 2.0, foot_width / 2.0
    under = -0.22 * height
    side = [
        (-(head - _CORNER_RUN_M), 0.0),
        (-head, -_CORNER_DROP_M),
        (-head, under),
        (-_WEB_HALF_M, under - 0.07 * height),
        (-_WEB_HALF_M, -0.83 * height),
        (-foot, -0.93 * height),
        (-foot, -height),
    ]
    other = [(-y, z) for y, z in reversed(side)]
    return np.array([other[-1], *side, *other[:-1]], dtype=np.float64)


def _grooved(height: float, head_width: float, foot_width: float) -> np.ndarray:
    """A grooved street rail for the left side, about its running head's centre: the running head, the groove
    on its gauge side (towards `-y`) and the lip beyond it. 18 points, counter-clockwise, points 0 and 1 the
    ends of the running surface."""
    head, foot = head_width / 2.0, foot_width / 2.0
    top = head - _CORNER_RUN_M
    lip = head + _GROOVE_WIDTH_M
    web_top = -(_GROOVE_DEPTH_M + 0.03)
    return np.array(
        [
            (top, 0.0),
            (-top, 0.0),
            (-head, -_CORNER_DROP_M),
            (-head, -_GROOVE_DEPTH_M),
            (-lip, -_GROOVE_DEPTH_M),
            (-lip, -_LIP_DROP_M),
            (-lip - _LIP_WIDTH_M, -_LIP_DROP_M),
            (-lip - _LIP_WIDTH_M, -_GROOVED_HEAD_DEPTH_M),
            (-_WEB_HALF_M, web_top),
            (-_WEB_HALF_M, -0.85 * height),
            (-foot, -0.93 * height),
            (-foot, -height),
            (foot, -height),
            (foot, -0.93 * height),
            (_WEB_HALF_M, -0.85 * height),
            (_WEB_HALF_M, web_top),
            (head, -_GROOVED_HEAD_DEPTH_M),
            (head, -_CORNER_DROP_M),
        ],
        dtype=np.float64,
    )


def _mirrored(points: np.ndarray) -> np.ndarray:
    """The outline mirrored across its centre, still counter-clockwise and still starting with the two ends of
    its running surface."""
    flipped = points[::-1] * np.array([-1.0, 1.0])
    return np.roll(flipped, 2, axis=0)


def rail_centre_m(gauge_mm: float, head_width_m: float) -> float:
    """The distance of each rail's centre from the track's axis: the two heads are `gauge_mm` apart at their
    inner edges, whatever their width."""
    return (gauge_mm / 1000.0 + head_width_m) / 2.0


def typed_rail_profile(
    gauge_mm: float, kind: str, height_m: float, head_width_m: float, foot_width_m: float
) -> tuple[Profile, Profile]:
    """The two rails of a rail type (T-279, `coypu_design.track.types.RAIL_PROFILES`) with its sizes: head top
    at `z = 0` and foot at `z = -height_m`, the heads `gauge_mm` apart. A size too small for the outline is
    raised to the least it can be drawn with; it is a drawing, not a rolled section."""
    height = max(height_m, 0.1)
    head = max(head_width_m, 0.03)
    foot = max(foot_width_m, 2.0 * _WEB_HALF_M + 0.01)
    left = _grooved(height, head, foot) if kind == GROOVED else _flat_bottom(height, head, foot)
    centre = rail_centre_m(gauge_mm, head)
    return (
        Profile("rail_left", left + np.array([centre, 0.0]), closed=True, round=True),
        Profile("rail_right", _mirrored(left) + np.array([-centre, 0.0]), closed=True, round=True),
    )


def ballast_profile(
    gauge_mm: float,
    shoulder_m: float = 0.4,
    depth_m: float = 0.5,
    side_slope: float = 1.5,
    top_depth_m: float = DEFAULT_RAIL_HEIGHT_M,
) -> Profile:
    """A trapezoidal prism below the track plane. Top half-width is half the gauge plus `shoulder_m`; the
    bottom widens by `side_slope` (horizontal run per metre of depth) over `depth_m`. Top is at
    `z=-top_depth_m`, the rail base level by default, which keeps the ballast from overlapping the rail
    silhouettes above it; a range of T-279 puts it below its sleepers' rail seats (see track-mesh.md)."""
    top_half_width = gauge_mm / 2000.0 + shoulder_m
    bottom_half_width = top_half_width + side_slope * depth_m
    top_z = -top_depth_m
    bottom_z = top_z - depth_m
    points = np.array(
        [
            (top_half_width, top_z),
            (-top_half_width, top_z),
            (-bottom_half_width, bottom_z),
            (bottom_half_width, bottom_z),
        ],
        dtype=np.float64,
    )
    return Profile("ballast", points, closed=True, round=True)

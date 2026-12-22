"""What a section's points and daylight can aim at besides the terrain stack (T-260, ADR 0018 §9).

**Lines.** A point's horizontal or level target is a line the section line crosses: an alignment
(`AlignmentLine`: the crossing, and the level of its profile there) or a set of polylines (`PolylineLine`: a
DXF base map's lines in 3D, or a GeoJSON source's lines in plan, with no level). `crossing` answers, per
section line, the signed offset of the crossing nearest the axis on one side (left positive) and its level,
NaN where the line is not crossed on that side within `LINE_REACH_M`, or has no level there.

**Surfaces.** A region may daylight to one surface (`daylight_surface`): the stack, one terrain source (the
server hands that source's surface), or another corridor's finished surface (`corridor_heights`): its `top`
links and its daylight links, read across each section and joined linearly between sections by station.

Pure numpy and the kernel.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.sections.evaluate import (
    DAYLIGHT_CODES,
    TOP_CODE,
    WALL_CODE,
    CrossSection,
    Heights,
    _envelope,
)
from coypu_design.sections.evaluate import STACK as STACK
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import project_xy

LINE_REACH_M: Final = 500.0
"""How far either side of the axis a point looks for its target line."""
_ITERATIONS: Final = 30
_TOL_M: Final = 1e-9
_SEGMENT_BLOCK: Final = 4096
_TOL_PROJECT_M: Final = 1e-6  # a point whose projection is this far along the tangent lies beyond the ends
SURFACE_CODES: Final = frozenset({TOP_CODE, WALL_CODE, *DAYLIGHT_CODES})
"""The link codes of a corridor's finished surface: what another corridor's daylight runs to."""


@dataclass(frozen=True, eq=False)
class AlignmentLine:
    """An alignment as a target line: crossed once, whatever the side, and its level is its profile's."""

    alignment: Alignment

    def crossing(self, centre: np.ndarray, across: np.ndarray, side: int) -> tuple[np.ndarray, np.ndarray]:
        c = np.asarray(centre, dtype=np.float64).reshape(-1, 2)
        normal = np.asarray(across, dtype=np.float64).reshape(-1, 2)
        if not len(c):
            return np.empty(0), np.empty(0)
        tangent = np.column_stack([normal[:, 1], -normal[:, 0]])
        h = self.alignment.horizontal
        lo, hi = h.stations[0], h.station_end
        t, _ = project_xy(self.alignment, c)
        for _ in range(_ITERATIONS):
            p = h.point(t)
            g = h.heading(t)
            f = ((p - c) * tangent).sum(axis=1)
            df = np.cos(g) * tangent[:, 0] + np.sin(g) * tangent[:, 1]
            df = np.where(np.abs(df) < 1e-6, 1e-6, df)
            step = f / df
            t = np.clip(t - step, lo, hi)
            if np.all(np.abs(step) < _TOL_M):
                break
        p = h.point(t)
        offset = ((p - c) * normal).sum(axis=1)
        miss = (np.abs(((p - c) * tangent).sum(axis=1)) > 1e-6) | (np.abs(offset) > LINE_REACH_M)
        level = self.alignment.vertical.elevation(t)
        return np.where(miss, np.nan, offset), np.where(miss, np.nan, level)


@dataclass(frozen=True, eq=False)
class PolylineLine:
    """Polylines as a target line: each an (n, 3) array of E, N, H, the H NaN where the source has no level;
    one of fewer than two points is no line. The crossing on a side is the one nearest the axis on that
    side."""

    lines: tuple[np.ndarray, ...]

    def __post_init__(self) -> None:
        starts, ends = [], []
        for line in self.lines:
            pts = np.asarray(line, dtype=np.float64).reshape(-1, 3)
            if len(pts) < 2:
                continue
            starts.append(pts[:-1])
            ends.append(pts[1:])
        a = np.concatenate(starts) if starts else np.empty((0, 3))
        b = np.concatenate(ends) if ends else np.empty((0, 3))
        object.__setattr__(self, "_a", a)
        object.__setattr__(self, "_b", b)

    def crossing(self, centre: np.ndarray, across: np.ndarray, side: int) -> tuple[np.ndarray, np.ndarray]:
        c = np.asarray(centre, dtype=np.float64).reshape(-1, 2)
        d = np.asarray(across, dtype=np.float64).reshape(-1, 2)
        n = len(c)
        best = np.full(n, np.inf)
        offset = np.full(n, np.nan)
        level = np.full(n, np.nan)
        a_all, b_all = self._a, self._b  # type: ignore[attr-defined]
        if not n or not len(a_all):
            return offset, level
        reach = LINE_REACH_M
        lo = c.min(axis=0) - reach
        hi = c.max(axis=0) + reach
        near = (
            (np.maximum(a_all[:, 0], b_all[:, 0]) >= lo[0])
            & (np.minimum(a_all[:, 0], b_all[:, 0]) <= hi[0])
            & (np.maximum(a_all[:, 1], b_all[:, 1]) >= lo[1])
            & (np.minimum(a_all[:, 1], b_all[:, 1]) <= hi[1])
        )
        a_near, b_near = a_all[near], b_all[near]
        for start in range(0, len(a_near), _SEGMENT_BLOCK):
            a = a_near[start : start + _SEGMENT_BLOCK]
            b = b_near[start : start + _SEGMENT_BLOCK]
            e = b[:, :2] - a[:, :2]  # (m, 2)
            w = a[None, :, :2] - c[:, None, :]  # (n, m, 2)
            denom = d[:, None, 0] * e[None, :, 1] - d[:, None, 1] * e[None, :, 0]
            with np.errstate(divide="ignore", invalid="ignore"):
                t = (w[..., 0] * e[None, :, 1] - w[..., 1] * e[None, :, 0]) / denom
                u = (w[..., 0] * d[:, None, 1] - w[..., 1] * d[:, None, 0]) / denom
            ok = np.isfinite(t) & (u >= 0.0) & (u <= 1.0) & (side * t > 0.0) & (np.abs(t) <= reach)
            dist = np.where(ok, np.abs(t), np.inf)
            k = np.argmin(dist, axis=1)
            rows = np.arange(n)
            found = dist[rows, k]
            better = found < best
            if better.any():
                best[better] = found[better]
                offset[better] = t[rows, k][better]
                uk = u[rows, k]
                level[better] = (a[k, 2] + uk * (b[k, 2] - a[k, 2]))[better]
        return offset, level


def corridor_heights(sections: Sequence[CrossSection], alignment: Alignment) -> Heights:
    """The finished surface of a built corridor as heights at plan points: each point is projected onto the
    corridor's alignment, and the surface is read across the two sections around its station, at its offset,
    and joined linearly by station. NaN outside the corridor's stations or beyond its surface's edges."""
    stations = np.array([s.station for s in sections], dtype=np.float64)
    profiles = [_surface_profile(section) for section in sections]

    def heights(e: np.ndarray, n: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        e_flat = np.asarray(e, dtype=np.float64).reshape(-1)
        n_flat = np.asarray(n, dtype=np.float64).reshape(-1)
        out = np.full(e_flat.shape, np.nan)
        if len(stations) < 2 or not len(e_flat):
            return out, np.full(e_flat.shape, -1, dtype=np.int16)
        q = np.column_stack([e_flat, n_flat])
        s, y = project_xy(alignment, q)
        heading = alignment.horizontal.heading(s)
        along = (
            (q - alignment.horizontal.point(s)) * np.column_stack([np.cos(heading), np.sin(heading)])
        ).sum(axis=1)
        inside = (s >= stations[0]) & (s <= stations[-1]) & (np.abs(along) <= _TOL_PROJECT_M)
        k = np.clip(np.searchsorted(stations, s, side="right") - 1, 0, len(stations) - 2)
        for index in np.unique(k[inside]):
            rows = np.nonzero(inside & (k == index))[0]
            h0 = _read(profiles[index], y[rows])
            h1 = _read(profiles[index + 1], y[rows])
            span = stations[index + 1] - stations[index]
            f = (s[rows] - stations[index]) / span if span > 0.0 else np.zeros(len(rows))
            out[rows] = (1.0 - f) * h0 + f * h1
        return out, np.where(np.isfinite(out), 0, -1).astype(np.int16)

    return heights


def _surface_profile(section: CrossSection) -> tuple[np.ndarray, np.ndarray]:
    """The upper envelope of a section's finished-surface links, as (offset, height) breaks."""
    ids = [j for j, code in enumerate(section.link_code) if code in SURFACE_CODES]
    if not ids:
        return np.empty(0), np.empty(0)
    links = np.asarray(section.links, dtype=np.int64).reshape(-1, 2)[ids]
    offset = np.asarray(section.offset, dtype=np.float64)
    height = np.asarray(section.height, dtype=np.float64)
    x0, x1 = offset[links[:, 0]], offset[links[:, 1]]
    h0, h1 = height[links[:, 0]], height[links[:, 1]]
    keep = np.isfinite(x0) & np.isfinite(x1) & np.isfinite(h0) & np.isfinite(h1)
    if not keep.any():
        return np.empty(0), np.empty(0)
    xs, hs = _envelope(x0[keep][None, :], h0[keep][None, :], x1[keep][None, :], h1[keep][None, :])
    finite = np.isfinite(xs[0]) & np.isfinite(hs[0])
    return xs[0][finite], hs[0][finite]


def _read(profile: tuple[np.ndarray, np.ndarray], y: np.ndarray) -> np.ndarray:
    xs, hs = profile
    if len(xs) < 2:
        return np.full(len(y), np.nan)
    out = np.interp(y, xs, hs)
    return np.where((y >= xs[0]) & (y <= xs[-1]), out, np.nan)

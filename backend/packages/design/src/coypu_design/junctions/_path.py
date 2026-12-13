"""A chain of straights and arcs in plan, in closed form: the shape of every generated leg and of each track
over a junction's extent.

A path starts at (x0, y0) with heading h0 and is a sequence of pieces (length, curvature), curvature signed
(positive turns left). A point at arc length u is found by the chord of its piece: an arc turning Δ = κℓ has
the chord ℓ·sin(Δ/2)/(Δ/2) at the heading h + Δ/2, which is exact and stays accurate as κ goes to zero.
Projection is closed form per piece. `vertices` gives the PIs whose evaluation as an `AlignmentDesign`
reproduces the path.
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Sequence
from typing import Final

import numpy as np

from coypu_design.alignment.pi_solver import DEFLECTION_EPS_RAD
from coypu_kernel.geometry._common import CURVATURE_EPS

LENGTH_EPS_M: Final = 1e-12
"""A piece shorter than this is dropped."""
_RANGE_TOL_M: Final = 1e-9


def _normalised(pieces: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    """Drop empty pieces, make near-straight arcs straight, and merge neighbours of equal curvature."""
    out: list[tuple[float, float]] = []
    for length, curvature in pieces:
        length, curvature = float(length), float(curvature)
        if length <= LENGTH_EPS_M:
            continue
        if abs(curvature) < CURVATURE_EPS or abs(curvature * length) <= DEFLECTION_EPS_RAD:
            curvature = 0.0
        if out and out[-1][1] == curvature:
            out[-1] = (out[-1][0] + length, curvature)
        else:
            out.append((length, curvature))
    return out


def _advance(x: float, y: float, h: float, length: float, curvature: float) -> tuple[float, float, float]:
    turn = curvature * length
    half = turn / 2.0
    chord = length * (math.sin(half) / half if half != 0.0 else 1.0)
    mid = h + half
    return x + chord * math.cos(mid), y + chord * math.sin(mid), h + turn


class Path:
    """A plan chain of straights and arcs, parametrised by arc length u from 0 to `length`."""

    def __init__(self, x0: float, y0: float, h0: float, pieces: Sequence[tuple[float, float]]):
        normal = _normalised(pieces)
        if not normal:
            raise ValueError("a path needs a piece of positive length")
        self.lengths = np.array([p[0] for p in normal], dtype=np.float64)
        self.curvatures = np.array([p[1] for p in normal], dtype=np.float64)
        n = len(normal)
        self.starts = np.empty((n, 2))
        self.headings = np.empty(n)
        x, y, h = float(x0), float(y0), float(h0)
        for i, (length, curvature) in enumerate(normal):
            self.starts[i] = (x, y)
            self.headings[i] = h
            x, y, h = _advance(x, y, h, length, curvature)
        self.end_point = np.array([x, y])
        self.end_heading = h
        self.u0 = np.concatenate([[0.0], np.cumsum(self.lengths)])
        self.length = float(self.u0[-1])
        self._scalar = [
            (
                float(self.u0[i]),
                float(self.lengths[i]),
                float(self.curvatures[i]),
                float(self.starts[i, 0]),
                float(self.starts[i, 1]),
                float(self.headings[i]),
            )
            for i in range(n)
        ]
        self._breaks = [float(v) for v in self.u0[1:-1]]

    @property
    def pieces(self) -> tuple[tuple[float, float], ...]:
        return tuple(zip(self.lengths.tolist(), self.curvatures.tolist(), strict=True))

    def _locate(self, u: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        idx = np.clip(np.searchsorted(self.u0[1:-1], u, side="right"), 0, len(self.lengths) - 1)
        return idx, u - self.u0[idx]

    def point(self, u) -> tuple[np.ndarray, np.ndarray]:
        """(xy (m, 2), heading (m,)) at arc lengths u; beyond the ends the first and last pieces extend."""
        u = np.atleast_1d(np.asarray(u, dtype=np.float64))
        idx, local = self._locate(u)
        kappa = self.curvatures[idx]
        turn = kappa * local
        half = turn / 2.0
        ratio = np.ones_like(half)
        bent = half != 0.0
        ratio[bent] = np.sin(half[bent]) / half[bent]
        chord = local * ratio
        mid = self.headings[idx] + half
        xy = self.starts[idx] + chord[:, None] * np.column_stack([np.cos(mid), np.sin(mid)])
        return xy, self.headings[idx] + turn

    def curvature(self, u) -> np.ndarray:
        u = np.atleast_1d(np.asarray(u, dtype=np.float64))
        return self.curvatures[self._locate(u)[0]]

    def gauge(self, u, offset: float) -> np.ndarray:
        """Points at `offset` left of the path (negative: right) at arc lengths u."""
        xy, heading = self.point(u)
        return xy + offset * np.column_stack([-np.sin(heading), np.cos(heading)])

    def project(self, xy) -> tuple[np.ndarray, np.ndarray]:
        """(u, y) of each point: the arc length of its nearest foot on the path and its offset, left positive.
        The first and last pieces extend beyond the path's ends."""
        q = np.atleast_2d(np.asarray(xy, dtype=np.float64))
        m, n = len(q), len(self.lengths)
        ell = np.empty((m, n))
        off = np.empty((m, n))
        for i in range(n):
            sx, sy = self.starts[i]
            h = self.headings[i]
            kappa = self.curvatures[i]
            dx, dy = q[:, 0] - sx, q[:, 1] - sy
            c, s = math.cos(h), math.sin(h)
            if kappa == 0.0:
                ell[:, i] = dx * c + dy * s
                off[:, i] = c * dy - s * dx
                continue
            r = 1.0 / kappa
            cx, cy = sx - r * s, sy + r * c
            vx, vy = q[:, 0] - cx, q[:, 1] - cy
            rho = np.hypot(vx, vy)
            foot_heading = np.arctan2(vy, vx) + math.copysign(math.pi / 2.0, kappa)
            ell[:, i] = np.remainder(foot_heading - h + math.pi, 2.0 * math.pi) - math.pi
            ell[:, i] /= kappa
            off[:, i] = math.copysign(1.0, kappa) * (abs(r) - rho)
        low = np.full(n, -_RANGE_TOL_M)
        high = self.lengths + _RANGE_TOL_M
        low[0] = -np.inf
        high[-1] = np.inf
        valid = (ell >= low) & (ell <= high)
        score = np.where(valid, np.abs(off), np.inf)
        best = np.argmin(score, axis=1)
        rows = np.arange(m)
        none = ~valid[rows, best]
        if np.any(none):
            clamped = np.clip(ell[none], 0.0, self.lengths)
            dist = np.hypot(clamped - ell[none], off[none])
            best[none] = np.argmin(dist, axis=1)
        return self.u0[best] + ell[rows, best], off[rows, best]

    def point1(self, u: float) -> tuple[float, float, float]:
        """(x, y, heading) at one arc length, as `point` gives it, without arrays."""
        i = bisect.bisect_right(self._breaks, u)
        u0, _, kappa, sx, sy, h = self._scalar[i]
        local = u - u0
        turn = kappa * local
        half = turn / 2.0
        chord = local * (math.sin(half) / half if half != 0.0 else 1.0)
        mid = h + half
        return sx + chord * math.cos(mid), sy + chord * math.sin(mid), h + turn

    def gauge1(self, u: float, offset: float) -> tuple[float, float]:
        x, y, h = self.point1(u)
        return x - offset * math.sin(h), y + offset * math.cos(h)

    def project1(self, px: float, py: float) -> tuple[float, float]:
        """(u, y) of one point, as `project` gives it, without arrays."""
        best: tuple[float, float, float] | None = None
        fallback: tuple[float, float, float] | None = None
        last = len(self._scalar) - 1
        for i, (u0, length, kappa, sx, sy, h) in enumerate(self._scalar):
            c, s = math.cos(h), math.sin(h)
            if kappa == 0.0:
                dx, dy = px - sx, py - sy
                ell = dx * c + dy * s
                off = c * dy - s * dx
            else:
                r = 1.0 / kappa
                cx, cy = sx - r * s, sy + r * c
                vx, vy = px - cx, py - cy
                foot = math.atan2(vy, vx) + math.copysign(math.pi / 2.0, kappa)
                ell = (math.remainder(foot - h, 2.0 * math.pi)) / kappa
                off = math.copysign(1.0, kappa) * (abs(r) - math.hypot(vx, vy))
            low = -math.inf if i == 0 else -_RANGE_TOL_M
            high = math.inf if i == last else length + _RANGE_TOL_M
            if low <= ell <= high:
                if best is None or abs(off) < best[0]:
                    best = (abs(off), u0 + ell, off)
            else:
                clamped = min(max(ell, 0.0), length)
                dist = math.hypot(clamped - ell, off)
                if fallback is None or dist < fallback[0]:
                    fallback = (dist, u0 + ell, off)
        chosen = best if best is not None else fallback
        assert chosen is not None
        return chosen[1], chosen[2]

    def vertices(self) -> list[tuple[float, float, float | None]]:
        """The PIs (e, n, radius) of the path: its start, the vertex of each arc and its end. A design built
        from them evaluates to the path: each straight is the gap between two vertices less their tangents."""
        out: list[tuple[float, float, float | None]] = [
            (float(self.starts[0, 0]), float(self.starts[0, 1]), None)
        ]
        for i, (length, kappa) in enumerate(self.pieces):
            if kappa == 0.0:
                continue
            tangent = math.tan(abs(kappa * length) / 2.0) / abs(kappa)
            h = self.headings[i]
            sx, sy = self.starts[i]
            out.append(
                (float(sx + tangent * math.cos(h)), float(sy + tangent * math.sin(h)), 1.0 / abs(kappa))
            )
        out.append((float(self.end_point[0]), float(self.end_point[1]), None))
        return out


def root(f, lo: float, hi: float, *, tol: float = 1e-13, steps: int = 200) -> float:
    """A root of f in [lo, hi], where f changes sign: regula falsi (Illinois), each step kept inside the
    bracket, with a bisection whenever the bracket does not shrink by half."""
    flo, fhi = f(lo), f(hi)
    if flo == 0.0:
        return lo
    if fhi == 0.0:
        return hi
    if (flo > 0.0) == (fhi > 0.0):
        raise ValueError("the bracket does not hold a sign change")
    side = 0
    for _ in range(steps):
        width = hi - lo
        x = hi - fhi * (hi - lo) / (fhi - flo)
        if not lo < x < hi:
            x = 0.5 * (lo + hi)
        fx = f(x)
        if fx == 0.0:
            return x
        if (fx > 0.0) == (fhi > 0.0):
            hi, fhi = x, fx
            if side == -1:
                flo /= 2.0
            side = -1
        else:
            lo, flo = x, fx
            if side == 1:
                fhi /= 2.0
            side = 1
        if hi - lo > 0.5 * width:
            mid = 0.5 * (lo + hi)
            fm = f(mid)
            if fm == 0.0:
                return mid
            if (fm > 0.0) == (fhi > 0.0):
                hi, fhi = mid, fm
            else:
                lo, flo = mid, fm
            side = 0
        if hi - lo <= tol * max(1.0, abs(lo), abs(hi)):
            break
    return lo if abs(flo) <= abs(fhi) else hi

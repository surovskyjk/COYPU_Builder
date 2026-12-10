"""Bloss transition: curvature with a 3-4-5 smoothstep profile, positions by composite Gauss–Legendre.

Over the segment, with u the arc length from its start and t = u / L, the curvature is
κ(u) = κ0 + (κ1 − κ0)·(3t² − 2t³) and the heading is θ(u) = θ0 + κ0·u + (κ1 − κ0)·L·(t³ − t⁴/2). The curvature
has zero slope at both ends, so the element joins a straight (κ = 0) or an arc (κ = 1/R) with a continuous
curvature and its derivative. Positions are ∫(cos θ, sin θ) du. The integrand has no closed form, so it is
integrated on panels whose heading change is at most `PANEL_PHASE_RAD`, with 8-point Gauss–Legendre on each.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from coypu_builder.domain.geometry._common import CURVATURE_EPS, s_array
from coypu_builder.domain.geometry.arc import CircularArc
from coypu_builder.domain.geometry.line import Line

PANEL_PHASE_RAD = 0.25
"""Largest heading change (rad) over one quadrature panel."""

_GAUSS_X, _GAUSS_W = np.polynomial.legendre.leggauss(8)
_CHUNK = 2048


@dataclass(frozen=True, slots=True)
class BlossCurve:
    start_x: float
    start_y: float
    heading_start: float
    length: float
    curvature_start: float
    curvature_end: float

    kind = "bloss"

    def __post_init__(self):
        if not (np.isfinite(self.length) and self.length > 0.0):
            raise ValueError("BlossCurve needs a finite positive length")

    @property
    def is_degenerate(self) -> bool:
        return abs(self.curvature_end - self.curvature_start) < CURVATURE_EPS

    @property
    def heading_end(self) -> float:
        return float(self.heading(self.length)[0])

    @property
    def start(self) -> np.ndarray:
        return np.array([self.start_x, self.start_y])

    @property
    def end(self) -> np.ndarray:
        return self.point(self.length)[0]

    def _fallback(self) -> Line | CircularArc:
        if abs(self.curvature_start) < CURVATURE_EPS:
            return Line(self.start_x, self.start_y, self.heading_start, self.length)
        return CircularArc(self.start_x, self.start_y, self.heading_start, self.length, self.curvature_start)

    def _offset(self, u: np.ndarray) -> np.ndarray:
        """θ(u) − θ0 in closed form."""
        t = u / self.length
        return self.curvature_start * u + (self.curvature_end - self.curvature_start) * self.length * (
            t**3 - 0.5 * t**4
        )

    def _panels(self) -> int:
        peak = max(abs(self.curvature_start), abs(self.curvature_end))
        return max(1, int(np.ceil(peak * self.length / PANEL_PHASE_RAD)))

    def _displacement(self, s: np.ndarray) -> np.ndarray:
        panels = self._panels()
        fraction = (np.arange(panels)[:, None] + 0.5 * (_GAUSS_X[None, :] + 1.0)) / panels
        weights = 0.5 * _GAUSS_W[None, :] / panels
        out = np.empty((len(s), 2))
        for lo in range(0, len(s), _CHUNK):
            chunk = s[lo : lo + _CHUNK]
            u = chunk[:, None, None] * fraction[None, :, :]
            theta = self.heading_start + self._offset(u)
            w = chunk[:, None, None] * weights[None, :, :]
            out[lo : lo + _CHUNK, 0] = np.sum(w * np.cos(theta), axis=(1, 2))
            out[lo : lo + _CHUNK, 1] = np.sum(w * np.sin(theta), axis=(1, 2))
        return out

    def point(self, s) -> np.ndarray:
        s = s_array(s)
        if self.is_degenerate:
            return self._fallback().point(s)
        return self._displacement(s) + np.array([self.start_x, self.start_y])

    def heading(self, s) -> np.ndarray:
        s = s_array(s)
        return self.heading_start + self._offset(s)

    def curvature(self, s) -> np.ndarray:
        t = s_array(s) / self.length
        return self.curvature_start + (self.curvature_end - self.curvature_start) * (3.0 * t * t - 2.0 * t**3)

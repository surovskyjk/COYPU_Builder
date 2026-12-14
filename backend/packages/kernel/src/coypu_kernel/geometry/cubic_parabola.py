"""Cubic parabola transition (the railway form), between a straight and an arc of radius R.

In the frame of the straight's tangent the entry is y = x³ / (6·R·X), where X is the transition's length
projected on that tangent. Its arc length L (`length`, the convention of LandXML and of every station in the
domain) and X are related by L = X·∫₀¹ √(1 + q²τ⁴) dτ with q = X / (2R); `projected_length_from_arc` and
`arc_length_from_projected` convert between them, to about 1e-12 m. The arc-end curvature is
(1/R)·(1 + q²)^(−3/2), not 1/R, so the element meets the arc with a small curvature step that
`HorizontalAlignment.discontinuities` reports.

An exit is the mirror image of an entry: its curvature at distance s is the entry's curvature at L − s, and
its geometry is the entry traversed backwards and reflected across the tangent line, placed on the straight's
start point and heading. Positions and headings are closed form in the entry parameter t = x / X. The arc
integral is the hypergeometric closed form ∫₀ᵗ √(1 + q²τ⁴) dτ = t·₂F₁(−½, ¼; 5/4; −q²t⁴), and the inverse
arc-length map is Halley's iteration on that closed form.

The entry's curvature peaks inside the element once q > 1/√5 (`DEFLECTION_LIMIT_Q`, an end deflection above
24.09°). The element is meant for small deflections; past that limit the reader warns.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from coypu_kernel.geometry._common import s_array

DEFLECTION_LIMIT_Q = 1.0 / math.sqrt(5.0)
"""q above which the entry's curvature peaks inside the element: the end deflection atan(q) is then above
24.09°, the usual limit of the cubic parabola. Past it the curvature is no longer monotone along the
element."""

_CHUNK = 4096
_NEWTON_STEPS = 60
_NEWTON_STOP = 1e-9
"""Newton stops after the step that takes the correction below this: convergence is quadratic, so the
error left after that step is of order 1e-18 (well under the 1e-12 m target), and round-off never reaches a
tolerance of 1e-15, which would run every call to the step limit."""


def _arc_unit(t: np.ndarray, q: float) -> np.ndarray:
    """∫₀ᵗ √(1 + q²τ⁴) dτ = t·₂F₁(−½, ¼; 5/4; −q²t⁴) for each t, in chunks of `_CHUNK` values."""
    from scipy.special import hyp2f1  # deferred, as in clothoid.py

    t = np.asarray(t, dtype=np.float64)
    out = np.empty_like(t)
    for lo in range(0, t.size, _CHUNK):
        chunk = t[lo : lo + _CHUNK]
        out[lo : lo + _CHUNK] = chunk * hyp2f1(-0.5, 0.25, 1.25, -(q * q) * chunk**4)
    return out


def _arc_unit_dq(q: float) -> float:
    """∂/∂q of ∫₀¹ √(1 + q²τ⁴) dτ = (q/5)·₂F₁(½, 5/4; 9/4; −q²)."""
    from scipy.special import hyp2f1  # deferred, as in clothoid.py

    return q / 5.0 * float(hyp2f1(0.5, 1.25, 2.25, -(q * q)))


def _check_radius_and_length(length: float, radius: float) -> None:
    if not (math.isfinite(length) and length > 0.0):
        raise ValueError("a cubic parabola needs a finite positive length")
    if not (math.isfinite(radius) and radius > 0.0):
        raise ValueError("a cubic parabola needs a finite positive radius")


def arc_length_from_projected(projected_length: float, radius: float) -> float:
    """Arc length L for a projected length X and the radius R it meets.

    L = X·∫₀¹ √(1 + q²τ⁴) dτ with q = X / (2R).
    """
    _check_radius_and_length(projected_length, radius)
    q = projected_length / (2.0 * radius)
    return float(projected_length * _arc_unit(np.array([1.0]), q)[0])


def projected_length_from_arc(length: float, radius: float) -> float:
    """Projected length X for an arc length L and the radius R it meets (Newton on the closed form)."""
    _check_radius_and_length(length, radius)
    x = float(length)
    for _ in range(_NEWTON_STEPS):
        q = x / (2.0 * radius)
        g = float(_arc_unit(np.array([1.0]), q)[0])
        residual = x * g - length
        slope = g + x * _arc_unit_dq(q) / (2.0 * radius)
        step = residual / slope
        x -= step
        if abs(step) <= _NEWTON_STOP * max(1.0, x):
            break
    return float(x)


@dataclass(frozen=True, slots=True)
class CubicParabola:
    start_x: float
    start_y: float
    heading_start: float
    length: float
    radius: float
    curvature_sign: float
    is_exit: bool = False
    _projected: float = field(init=False, repr=False, compare=False)

    kind = "cubic_parabola"

    def __post_init__(self):
        _check_radius_and_length(self.length, self.radius)
        if self.curvature_sign not in (1.0, -1.0):
            raise ValueError("curvature_sign must be +1 (left) or -1 (right)")
        object.__setattr__(self, "_projected", projected_length_from_arc(self.length, self.radius))

    @property
    def projected_length(self) -> float:
        return self._projected

    @property
    def _q(self) -> float:
        return self._projected / (2.0 * self.radius)

    @property
    def arc_end_curvature(self) -> float:
        """Magnitude of the curvature where the transition meets the arc: (1/R)·(1 + q²)^(−3/2)."""
        return (1.0 / self.radius) * (1.0 + self._q * self._q) ** -1.5

    @property
    def curvature_start(self) -> float:
        return self.curvature_sign * self.arc_end_curvature if self.is_exit else 0.0

    @property
    def curvature_end(self) -> float:
        return 0.0 if self.is_exit else self.curvature_sign * self.arc_end_curvature

    @property
    def heading_end(self) -> float:
        return float(self.heading(self.length)[0])

    @property
    def start(self) -> np.ndarray:
        return np.array([self.start_x, self.start_y])

    @property
    def end(self) -> np.ndarray:
        return self.point(self.length)[0]

    def _t_of_arc(self, u: np.ndarray) -> np.ndarray:
        """Entry parameter t = x / X at entry arc length u: Halley's iteration on X·∫₀ᵗ √(1 + q²τ⁴) dτ = u.

        Halley's step converges cubically, so from the guess t = u / L it takes about three evaluations of the
        hypergeometric function where Newton takes five or six.
        """
        x_proj, q = self._projected, self._q
        t = u / self.length
        if t.size == 0:
            return t
        for _ in range(_NEWTON_STEPS):
            root = np.sqrt(1.0 + q * q * t**4)
            residual = x_proj * _arc_unit(t, q) - u
            slope = x_proj * root
            curvature = x_proj * 2.0 * q * q * t**3 / root
            newton = residual / slope
            step = newton / (1.0 - 0.5 * newton * curvature / slope)
            t = t - step
            if np.max(np.abs(step)) <= _NEWTON_STOP:
                break
        return t

    def _entry_state(self, u: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(x, y, heading) of the signed entry at arc length u, in its own frame from the straight's start."""
        t = self._t_of_arc(u)
        x = self._projected * t
        y = self.curvature_sign * self._projected**2 * t**3 / (6.0 * self.radius)
        heading = self.curvature_sign * np.arctan(self._q * t * t)
        return x, y, heading

    def _entry_curvature(self, u: np.ndarray) -> np.ndarray:
        t = self._t_of_arc(u)
        return self.curvature_sign * (t / self.radius) * (1.0 + self._q * self._q * t**4) ** -1.5

    def _end_state(self) -> tuple[float, float, float]:
        x, y, h = self._entry_state(np.array([self.length]))
        return float(x[0]), float(y[0]), float(h[0])

    def point(self, s) -> np.ndarray:
        s = s_array(s)
        if not self.is_exit:
            x, y, _ = self._entry_state(s)
            angle = self.heading_start
        else:
            ex, ey, _ = self._entry_state(self.length - s)
            lx, ly, lh = self._end_state()
            x, y = ex - lx, -(ey - ly)
            angle = self.heading_start + lh + math.pi
        c, sn = np.cos(angle), np.sin(angle)
        return np.column_stack([self.start_x + c * x - sn * y, self.start_y + sn * x + c * y])

    def heading(self, s) -> np.ndarray:
        s = s_array(s)
        if not self.is_exit:
            _, _, h = self._entry_state(s)
            return self.heading_start + h
        _, _, h = self._entry_state(self.length - s)
        _, _, lh = self._end_state()
        return self.heading_start + lh - h

    def curvature(self, s) -> np.ndarray:
        s = s_array(s)
        return self._entry_curvature(self.length - s if self.is_exit else s)

"""A second method (T-309): geometry worked out without any code of the product, by other formulas.

- Plan: an element is its heading θ(u), and a position is the integral of (cos θ, sin θ) by adaptive Simpson
  quadrature whose panels are added with `math.fsum`. An arc is its chord, 2R·sin(φ/2) at the mean heading.
  The product uses Fresnel integrals, a fixed Gauss rule, a hypergeometric series and the arc's centre.
- A cubic parabola is drawn on its own tangent from y = x³ / (6RX), its arc length by the same quadrature and
  the point of a given arc length by bisection.
- Profile: a vertical curve is the quadratic Bézier curve of its begin, vertex and end (the product uses the
  polynomial of the begin), and `circle_height` is the true circle tangent to both grades.
- Areas and volumes of polygons and prisms are exact fractions.

Angles are radians counter-clockwise from east, curvatures are positive to the left, and a point is
(E, N) or (E, N, H). Nothing here imports a `coypu_` module, which `test_reference.py` checks.
"""

from __future__ import annotations

import cmath
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache

PANEL_TOLERANCE_M = 1e-13
MAX_DEPTH = 40


def integrate(f: Callable[[float], complex], a: float, b: float, tolerance: float = PANEL_TOLERANCE_M):
    """∫ f over [a, b] by adaptive Simpson panels with one Richardson step, their parts added by `fsum`."""
    if a == b:
        return 0.0
    real: list[float] = []
    imag: list[float] = []

    def simpson(fa, fm, fb, h):
        return h / 6.0 * (fa + 4.0 * fm + fb)

    def panel(lo, hi, fa, fm, fb, whole, depth):
        mid = 0.5 * (lo + hi)
        flm, frm = f(0.5 * (lo + mid)), f(0.5 * (mid + hi))
        left, right = simpson(fa, flm, fm, mid - lo), simpson(fm, frm, fb, hi - mid)
        rest = left + right - whole
        if depth >= MAX_DEPTH or abs(rest) <= 15.0 * tolerance:
            value = left + right + rest / 15.0
            real.append(value.real)
            imag.append(value.imag)
            return
        panel(lo, mid, fa, flm, fm, left, depth + 1)
        panel(mid, hi, fm, frm, fb, right, depth + 1)

    pieces = max(1, math.ceil(abs(b - a) / 25.0))
    edges = [a + (b - a) * k / pieces for k in range(pieces + 1)]
    for lo, hi in zip(edges[:-1], edges[1:], strict=True):
        fa, fm, fb = complex(f(lo)), complex(f(0.5 * (lo + hi))), complex(f(hi))
        panel(lo, hi, fa, fm, fb, simpson(fa, fm, fb, hi - lo), 0)
    total = complex(math.fsum(real), math.fsum(imag))
    return total if total.imag else total.real


def bisect(f: Callable[[float], float], lo: float, hi: float) -> float:
    """The root of a rising or falling `f` between `lo` and `hi`, to the last bit."""
    rising = f(hi) >= f(lo)
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if mid in (lo, hi):
            break
        if (f(mid) < 0.0) == rising:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


@dataclass(frozen=True)
class Element:
    """A straight, an arc, a clothoid, a Bloss curve or a cubic parabola of arc length `length`, from
    curvature `k0` to `k1`. A cubic parabola's radius is that of the arc it meets (1/k at its curved end)."""

    kind: str
    length: float
    k0: float = 0.0
    k1: float = 0.0

    def turn(self, u: float) -> float:
        """The heading gained after the arc length u."""
        dk, t = self.k1 - self.k0, u / self.length
        if self.kind == "bloss":
            return self.k0 * u + dk * self.length * t**3 * (1.0 - 0.5 * t)
        if self.kind == "cubic":
            return self._cubic(u)[1]
        return (self.k0 + 0.5 * dk * t) * u

    def curvature(self, u: float) -> float:
        dk, t = self.k1 - self.k0, u / self.length
        if self.kind == "bloss":
            return self.k0 + dk * t * t * (3.0 - 2.0 * t)
        if self.kind == "cubic":
            return self._cubic(u)[2]
        return self.k0 + dk * t

    def step(self, u: float) -> complex:
        """The displacement (E + iN) after the arc length u, for a start heading of zero (east)."""
        if self.kind == "line" or (self.k0 == 0.0 and self.k1 == 0.0):
            return complex(u, 0.0)
        if self.kind == "arc":
            half = 0.5 * self.k0 * u
            return cmath.rect(2.0 / self.k0 * math.sin(half), half)
        if self.kind == "cubic":
            return self._cubic(u)[0]
        return integrate(lambda v: cmath.exp(1j * self.turn(v)), 0.0, u)

    # --- the cubic parabola, drawn on its own tangent -------------------------------------------------------

    def _cubic(self, u: float) -> tuple[complex, float, float]:
        curved = self.k0 if self.k1 == 0.0 else self.k1
        radius, side = 1.0 / abs(curved), math.copysign(1.0, curved)
        span = _projected(self.length, radius)

        def entry(length: float) -> tuple[complex, float, float]:
            x = _cubic_x(length, radius, span)
            slope = x * x / (2.0 * radius * span)
            bend = x / (radius * span) / (1.0 + slope * slope) ** 1.5
            return complex(x, side * x**3 / (6.0 * radius * span)), side * math.atan(slope), side * bend

        if self.k1 != 0.0:
            return entry(u)
        end, end_turn, _ = entry(self.length)
        at, at_turn, bend = entry(self.length - u)
        back = (at - end) * cmath.exp(-1j * (end_turn + math.pi))
        return back.conjugate(), end_turn - at_turn, bend


def _solve(excess: Callable[[float], float], slope: Callable[[float], float], x: float) -> float:
    """Newton's iteration from x, until a step is below 1e-13 m."""
    for _ in range(50):
        move = excess(x) / slope(x)
        x -= move
        if abs(move) < 1e-13:
            break
    return x


@lru_cache(maxsize=4096)
def _cubic_x(length: float, radius: float, span: float) -> float:
    """The abscissa of y = x³ / (6·R·X) after the arc length `length`."""

    def speed(v: float) -> float:
        return math.sqrt(1.0 + (v * v / (2.0 * radius * span)) ** 2)

    return _solve(lambda x: integrate(speed, 0.0, x) - length, speed, length)


@lru_cache(maxsize=256)
def _projected(length: float, radius: float) -> float:
    """The projection X of a cubic parabola of arc length `length` onto its tangent."""

    def arc(span: float) -> float:
        return integrate(lambda x: math.sqrt(1.0 + (x * x / (2.0 * radius * span)) ** 2), 0.0, span)

    return _solve(lambda span: arc(span) - length, lambda span: 1.0, length)


@dataclass(frozen=True)
class Chain:
    """Elements one after another from (e, n) with a start heading, on stations from `station`."""

    e: float
    n: float
    heading: float
    station: float
    elements: tuple[Element, ...]

    def _starts(self) -> list[tuple[float, float, tuple[float, ...], tuple[float, ...]]]:
        """Per joint: its station, its heading, and the parts its E and N are the sums of."""
        return _joints(self)

    @property
    def end(self) -> float:
        return self._starts()[-1][0]

    def joints(self) -> list[float]:
        return [start[0] for start in self._starts()]

    def at(self, station: float) -> tuple[float, float, float, float]:
        """(E, N, heading, curvature) at the station: at a joint, of the element that starts there."""
        starts = self._starts()
        k = max(0, min(len(self.elements), sum(1 for start in starts if start[0] <= station)) - 1)
        s, h, east, north = starts[k]
        element = self.elements[k]
        part = min(max(station - s, 0.0), element.length)
        move = element.step(part) * cmath.exp(1j * h)
        e, n = math.fsum([*east, move.real]), math.fsum([*north, move.imag])
        return e, n, h + element.turn(part), element.curvature(part)

    def nearest(self, e: float, n: float, step: float = 2.0) -> tuple[float, float]:
        """(station, offset to the left) of the nearest point: every `step` is tried, then the foot is found
        by bisection beside each of the best few."""
        grid = _grid(self, step)
        ranked = sorted(range(len(grid)), key=lambda k: math.hypot(grid[k][1] - e, grid[k][2] - n))

        def along(s: float) -> float:
            x, y, h, _ = self.at(s)
            return (x - e) * math.cos(h) + (y - n) * math.sin(h)

        found = []
        for k in ranked[:4]:
            lo, hi = grid[max(0, k - 1)][0], grid[min(len(grid) - 1, k + 1)][0]
            s = bisect(along, lo, hi) if along(lo) < 0.0 < along(hi) else grid[k][0]
            x, y, h, _ = self.at(s)
            found.append((math.hypot(x - e, y - n), s, (n - y) * math.cos(h) - (e - x) * math.sin(h)))
        return min(found)[1:]


@lru_cache(maxsize=32)
def _joints(chain: Chain) -> list[tuple[float, float, tuple[float, ...], tuple[float, ...]]]:
    found = [(chain.station, chain.heading, (chain.e,), (chain.n,))]
    for element in chain.elements:
        s, h, east, north = found[-1]
        move = element.step(element.length) * cmath.exp(1j * h)
        turned = h + element.turn(element.length)
        found.append((s + element.length, turned, (*east, move.real), (*north, move.imag)))
    return found


@lru_cache(maxsize=32)
def _grid(chain: Chain, step: float) -> list[tuple[float, float, float]]:
    count = max(2, math.ceil((chain.end - chain.station) / step))
    stations = [chain.station + (chain.end - chain.station) * k / count for k in range(count + 1)]
    return [(s, *chain.at(s)[:2]) for s in stations]


# --- the profile --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Profile:
    """Vertices (station, height, radius or 0) joined by grades, each radius rounding its vertex."""

    vertices: tuple[tuple[float, float, float], ...]

    def grade(self, k: int) -> float:
        (s0, h0, _), (s1, h1, _) = self.vertices[k], self.vertices[k + 1]
        return (h1 - h0) / (s1 - s0)

    def half(self, k: int) -> float:
        if k in (0, len(self.vertices) - 1):
            return 0.0
        return 0.5 * self.vertices[k][2] * abs(self.grade(k) - self.grade(k - 1))

    def height(self, s: float) -> float:
        """The profile with each curve as the parabola through its tangent points: quadratic Bézier curve."""
        for k in range(1, len(self.vertices) - 1):
            at, top, _ = self.vertices[k]
            half = self.half(k)
            if half and abs(s - at) <= half:
                begin, end = top - self.grade(k - 1) * half, top + self.grade(k) * half
                t = (s - at + half) / (2.0 * half)
                first, second = begin + (top - begin) * t, top + (end - top) * t
                return first + (second - first) * t
        k = next((j for j in range(len(self.vertices) - 1) if s <= self.vertices[j + 1][0]), None)
        k = len(self.vertices) - 2 if k is None else k  # past the last vertex its grade runs on
        return self.vertices[k][1] + self.grade(k) * (s - self.vertices[k][0])

    def circle_height(self, k: int, s: float) -> float:
        """The true circle of vertex k's radius, tangent to the grades either side, at the station s: the
        grade line outside its own tangent points. Its tangent length along the grade is
        R·tan(half the angle)."""
        at, top, radius = self.vertices[k]
        a, b = math.atan(self.grade(k - 1)), math.atan(self.grade(k))
        reach = radius * math.tan(abs(b - a) / 2.0)
        begin, end = at - reach * math.cos(a), at + reach * math.cos(b)
        if s <= begin:
            return top + self.grade(k - 1) * (s - at)
        if s >= end:
            return top + self.grade(k) * (s - at)
        up = math.copysign(1.0, b - a)  # a sag has its centre above
        centre_s = begin - up * radius * math.sin(a)
        centre_h = top - reach * math.sin(a) + up * radius * math.cos(a)
        return centre_h - up * math.sqrt(radius * radius - (s - centre_s) ** 2)


# --- exact fractions ----------------------------------------------------------------------------------------

Exact = tuple[Fraction, Fraction]


def exact(points: Sequence[tuple[float, float]]) -> list[Exact]:
    return [(Fraction(x), Fraction(y)) for x, y in points]


def area_and_moment(points: Sequence[Exact]) -> tuple[Fraction, Fraction]:
    """The signed area of a closed polygon and its first moment ∫ x dA, exactly."""
    area = moment = Fraction(0)
    for (x0, y0), (x1, y1) in zip(points, [*points[1:], points[0]], strict=True):
        cross = x0 * y1 - x1 * y0
        area += cross / 2
        moment += (x0 + x1) * cross / 6
    return area, moment


def swept_volume(points: Sequence[tuple[float, float]], curvature: float, length: float) -> float:
    """The exact volume of a section (offset to the left, height) swept along `length` of an axis of constant
    curvature: a slice at offset y is (1 − κy) as long as the axis (Pappus and Guldin)."""
    area, moment = area_and_moment(exact(points))
    sign = -1 if area < 0 else 1
    return float(sign * (area - Fraction(curvature) * moment) * Fraction(length))
